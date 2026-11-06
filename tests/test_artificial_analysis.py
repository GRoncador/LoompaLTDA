"""Plan 9.4, first piece: the Artificial Analysis key, set and tested from the settings screen."""

from __future__ import annotations

import httpx
import respx

from loompa.config.secrets import Secrets
from loompa.config.settings import SettingsPatch, apply_settings, describe_settings
from loompa.config.store import default_config
from loompa.llm.probe import probe_artificial_analysis

FAKE_AA = "aa-test-key-000000000000000000000000000000000001"
URL = "https://artificialanalysis.ai/api/v2/language/models/free"  # the legacy path is 410


def test_the_key_is_saved_shown_masked_and_removed_like_tavilys(tmp_path, hub):
    root = tmp_path / "f"
    root.mkdir()
    cfg = default_config()
    patch = {"tools": {"artificial_analysis": {"api_key": FAKE_AA}}}
    notes = apply_settings(root, cfg, SettingsPatch.model_validate(patch))
    assert notes == ["chave da Artificial Analysis guardada"]
    view = describe_settings(cfg, Secrets.load(root, home=hub.home))
    aa = view["tools"]["artificial_analysis"]
    assert aa["api_key_env"] == "ARTIFICIAL_ANALYSIS_API_KEY" and aa["key"]["configured"]
    assert FAKE_AA not in repr(view)
    clear = {"tools": {"artificial_analysis": {"clear_key": True}}}
    apply_settings(root, cfg, SettingsPatch.model_validate(clear))
    view = describe_settings(cfg, Secrets.load(root, home=hub.home))
    assert not view["tools"]["artificial_analysis"]["key"]["configured"]


@respx.mock
async def test_the_probe_counts_the_rated_models_and_says_a_refused_key_plainly():
    cfg = default_config().tools.artificial_analysis
    route = respx.get(URL).respond(json={"data": [{"slug": "a"}, {"slug": "b"}]})
    ok = await probe_artificial_analysis(cfg, secrets={"ARTIFICIAL_ANALYSIS_API_KEY": FAKE_AA})
    assert ok.ok and ok.detail == "chave válida: 2 modelos na lista"
    assert route.calls[0].request.headers["x-api-key"] == FAKE_AA
    route.respond(401)
    bad = await probe_artificial_analysis(cfg, secrets={"ARTIFICIAL_ANALYSIS_API_KEY": FAKE_AA})
    assert not bad.ok and bad.detail == "chave recusada pela Artificial Analysis"
    route.mock(side_effect=httpx.ConnectError("down"))
    down = await probe_artificial_analysis(cfg, secrets={"ARTIFICIAL_ANALYSIS_API_KEY": FAKE_AA})
    assert not down.ok and FAKE_AA not in down.detail + down.reason
    missing = await probe_artificial_analysis(cfg, secrets={})
    assert not missing.ok and missing.detail == "chave não configurada"


@respx.mock
async def test_the_benchmark_list_needs_pro_and_the_cached_one_stays(tmp_path):
    """Since 04/11 the list with the benchmarks is Pro only: a 403 keeps the cache as it was."""
    import json

    import pytest

    from loompa.llm import aa_rank

    cache = tmp_path / aa_rank.CACHE_FILE
    cache.write_text(json.dumps({"fetched_at": 1.0, "data": [{"slug": "old"}]}))
    respx.get("https://artificialanalysis.ai/api/v2/language/models").respond(
        403, json={"error": "Language models list requires a Pro subscription"}
    )
    with pytest.raises(aa_rank.ProRequired):
        await aa_rank.refresh(FAKE_AA, "https://artificialanalysis.ai/api/v2", cache_dir=tmp_path)
    assert json.loads(cache.read_text())["data"] == [{"slug": "old"}]


@respx.mock
async def test_the_pro_list_is_read_page_by_page_into_the_shape_the_ranking_reads(tmp_path):
    import json

    from loompa.llm import aa_rank

    (tmp_path / aa_rank.CACHE_FILE).write_text(
        json.dumps({"data": [{"slug": "x", "model_creator": {"id": "c1", "slug": "zai"}}]})
    )
    page = {
        "slug": "glm-5-3",
        "model_creator": {"id": "c1", "name": "Z AI"},
        "pricing": {"price_1m_input_tokens": 1.0, "price_1m_output_tokens": 5.0},
        "performance": {"median_output_tokens_per_second": 80.0},
    }
    route = respx.get("https://artificialanalysis.ai/api/v2/language/models")
    route.side_effect = [
        httpx.Response(200, json={"data": [page], "pagination": {"has_more": True}}),
        httpx.Response(
            200, json={"data": [dict(page, slug="b")], "pagination": {"has_more": False}}
        ),
    ]
    saved = await aa_rank.refresh(
        FAKE_AA, "https://artificialanalysis.ai/api/v2", cache_dir=tmp_path
    )
    first = saved["data"][0]
    assert len(saved["data"]) == 2 and route.calls[1].request.url.params["page"] == "2"
    assert first["model_creator"]["slug"] == "zai"
    assert first["median_output_tokens_per_second"] == 80.0
    assert first["pricing"]["price_1m_blended_3_to_1"] == 2.0
