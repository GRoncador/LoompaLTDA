"""Plan 9.4 revised (04/10): model suggestion from Artificial Analysis alone, per (model, effort)."""

from __future__ import annotations

from loompa.llm.aa_rank import free_offers, parse, rank
from test_engine import factory  # noqa: F401, F811


def entry(slug: str, name: str, price: float, **bench: float) -> dict:
    return {
        "slug": slug,
        "name": name,
        "model_creator": {"slug": "acme"},
        "pricing": {"price_1m_blended_3_to_1": price},
        "evaluations": bench,
        "release_date": "2026-09-01",
    }


RAW = [
    entry("big-max", "Big (Max)", 1.0, terminalbench_v4_0=0.6, scicode=0.6, lcr=0.8),
    entry("big-low", "Big (Low)", 1.0, terminalbench_v4_0=0.3, scicode=0.5, lcr=0.7),
    entry("mid", "Mid", 0.2, terminalbench_v4_0=0.5, scicode=0.55, lcr=0.75),
    entry("cheap", "Cheap", 0.1, terminalbench_v4_0=0.2, scicode=0.3, lcr=0.4),
    entry("pricey", "Pricey (High)", 9.0, terminalbench_v4_0=0.65, scicode=0.65, lcr=0.85),
    entry("noprice", "No price", 0.0, terminalbench_v4_0=0.6, scicode=0.6, lcr=0.8),
    entry("old", "Old", 0.1, terminalbench_hard=0.9, tau2=0.9),  # only the retired suite
]


def test_each_pick_is_a_model_at_an_effort_within_the_ceiling_and_floor():
    entries = parse(RAW)
    assert {e.aa_id: e.effort for e in entries}["acme/big-max"] == "max"
    assert next(e for e in entries if e.aa_id == "acme/noprice").price is None  # 0 = unknown
    r = rank(entries, "engineering", ceiling=1.25, floor_share=0.75)
    assert [p.aa_id for p in r.tier1] == ["acme/big-max", "acme/mid", "acme/cheap"]  # one per base
    assert r.tier1[0].effort == "max" and "acme/pricey" not in [p.aa_id for p in r.tier1]
    assert r.floor == round(r.tier1[0].score * 0.75, 1)
    assert [p.aa_id for p in r.tier2][0] == "acme/mid"  # best score per dollar above the floor
    assert all(p.score >= r.floor for p in r.tier2) and "acme/cheap" not in [
        p.aa_id for p in r.tier2
    ]
    assert [p.aa_id for p in r.unpriced] == ["acme/noprice"]
    assert r.partial == 1  # the model measured only on the retired suite is counted, not ranked


def test_tier3_lists_only_models_a_provider_offers_free():
    entries = parse(RAW)
    free = free_offers(
        entries, [{"id": "acme/mid:free"}, {"id": "acme/unknown:free"}, {"id": "acme/cheap"}]
    )
    assert free == {"acme/mid": ["OpenRouter (acme/mid:free)"]}
    r = rank(entries, "engineering", free=free)
    assert [p.aa_id for p in r.tier3] == ["acme/mid"] and r.tier3[0].free_at


def test_the_single_cluster_mixes_the_three_by_the_factorys_work():
    from loompa.llm.aa_rank import PROFILES, general_weights

    w = general_weights({"engineering": 0.8, "strategy": 0.2})
    assert abs(sum(w.values()) - 1) < 1e-3
    assert w["terminalbench_v4_0"] == round(0.8 * 0.45 + 0.2 * 0.15, 4)
    assert "gpqa" not in w and all(
        "gpqa" not in p for p in PROFILES.values()
    )  # double count of LCR
    r = rank(parse(RAW), "general", mix={"engineering": 1.0})
    assert r.weights == PROFILES["engineering"] and r.mix == {"engineering": 1.0}


def test_a_missing_benchmark_takes_the_models_own_intelligence_index():
    """15/10: spreading a missing benchmark's weight put a model never run on Terminal-Bench
    v4.0 first in the general profile; now the gap is filled with its AA index, scaled."""
    ix = "artificial_analysis_intelligence_index"
    some = dict(terminalbench_v4_0=0.5, scicode=0.6, lcr=0.8, hle=0.4)  # no tau_banking
    entries = parse(
        [
            entry("full", "Full", 0.5, **some, tau_banking=0.4, **{ix: 50}),
            # strong on the easy ones, never on the terminal test: it used to lead
            entry("noterm", "No terminal", 0.5, scicode=0.6, lcr=0.8, tau_banking=0.4, **{ix: 30}),
            entry("gap", "Gap", 0.5, **some, **{ix: 40}),
            entry("noindex", "No index", 0.5, **some),
        ]
    )
    eng = rank(entries, "engineering")
    # 0.55 measured is under the 70% of engineering and general; reasoning profiles keep 60%
    assert [p.aa_id for p in eng.tier1] == ["acme/full", "acme/gap"]
    assert eng.partial == 2  # no terminal test, and a gap with no index to fill it
    gap = eng.tier1[1]
    assert gap.filled == ["tau_banking"] and gap.coverage == 0.85
    # tau_banking (0.15) filled with 40/50 of the best index: 80 points
    assert gap.score == round(0.45 * 100 + 0.25 * 100 + 0.15 * 100 + 0.15 * 80, 1)
    assert "acme/noterm" not in [p.aa_id for p in rank(entries, "general").tier1]
    routine = rank(entries, "routine")  # 0.75 of routine's weight measured: still ranked
    assert "acme/noterm" in [p.aa_id for p in routine.tier1]
    assert next(p for p in routine.tier1 if p.aa_id == "acme/noterm").filled == ["hle"]


def test_a_model_called_enough_here_is_priced_at_the_factorys_own_input_output_ratio():
    """The Founder, 19/10: AA's 3:1 blend against tamagotchi's 12-18:1; only a model with
    MIN_CALLS calls here takes its measured ratio, the others keep AA's."""
    from loompa.llm.aa_rank import MIN_CALLS, price_at_house_mix

    def priced(slug: str) -> dict:
        e = entry(slug, slug.title(), 1.5, terminalbench_v4_0=0.5, scicode=0.5, lcr=0.5)
        e["pricing"].update(price_1m_input_tokens=1.0, price_1m_output_tokens=3.0)
        return e

    entries = parse([priced("used"), priced("rare"), priced("never")])
    usage = {
        "acme/used": (MIN_CALLS, 12_000_000, 1_000_000),
        "other/x": (500, 1, 1),  # a model AA does not rate: ignored
        "acme/rare": (MIN_CALLS - 1, 1_200_000, 100_000),
    }
    assert price_at_house_mix(entries, usage) == 1
    used, rare, never = entries
    assert used.ratio == 12.0 and used.price_aa == 1.5
    assert used.price == round((12 * 1.0 + 3.0) / 13, 3)  # cheaper: input weighs more
    assert rare.ratio is None and rare.price == 1.5 and never.price == 1.5
    # the others show the factory's mean ratio (13.2:1 over all calls) beside, never in the rank
    mean = (12_000_000 + 1 + 1_200_000) / (1_000_000 + 1 + 100_000)
    assert never.price_mix == round((mean * 1.0 + 3.0) / (mean + 1), 3) and used.price_mix is None
    picks = {p.aa_id: p for p in rank(entries, "engineering", ceiling=2.0).tier1}
    assert picks["acme/used"].ratio == 12.0 and picks["acme/used"].price_aa == 1.5
    assert picks["acme/never"].ratio is None and picks["acme/never"].price_aa is None
    assert (
        picks["acme/never"].price == 1.5
        and picks["acme/never"].value_mix > picks["acme/never"].value
    )


async def test_a_weekly_refresh_tells_the_founder_only_when_the_top_picks_change(factory):  # noqa: F811
    import json
    import time

    import respx

    from loompa.config.secrets import Secrets
    from loompa.llm import aa_rank
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    ctx.secrets = Secrets({"ARTIFICIAL_ANALYSIS_API_KEY": "aa-key"})
    url = "https://artificialanalysis.ai/api/v2/data/llms/models"
    with respx.mock:
        respx.get(url).respond(json={"data": RAW})
        assert not await aa_rank.weekly(ctx)  # the first list sets the baseline
        assert not await aa_rank.weekly(ctx)  # fresh cache: nothing asked
        path = aa_rank._cache_path(None)
        cached = json.loads(path.read_text())
        cached["fetched_at"] = time.time() - aa_rank.STALE_S - 1
        path.write_text(json.dumps(cached))
        better = [*RAW, entry("star", "Star", 0.5, terminalbench_v4_0=0.9, scicode=0.9, lcr=0.9)]
        respx.get(url).respond(json={"data": better})
        assert await aa_rank.weekly(ctx)
    note = ctx.store.list_messages(ctx.slug, status="pending")[0]
    assert note.title == "A sugestão de modelos mudou nesta semana" and "Star" in note.context
    assert not note.executive_audit()
    await ctx.aclose()
