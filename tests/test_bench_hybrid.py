"""Plan 25.9: the benchmark list without Artificial Analysis Pro."""

from __future__ import annotations

import io
import json
import zipfile

import httpx
import pytest
import respx

from loompa.llm import aa_rank, bench_hybrid
from loompa.llm.bench_hybrid import Index, fit, merge, parse_epoch_scicode, parse_tau, parse_tbench

TB = "terminalbench_v4_0"


def model(slug: str, name: str, **evals: float) -> dict:
    return {
        "slug": slug,
        "name": name,
        "model_creator": {"id": "c", "name": "Maker", "slug": "maker"},
        "evaluations": evals,
        "pricing": {"price_1m_blended_3_to_1": 1.0},
    }


def test_the_leaderboards_are_read_from_their_public_pages():
    rows = [
        {
            "metadata": {"model_display": {"label": "Opus 5.5"}, "reasoning_effort": "max"},
            "metrics": {"accuracy": 64.85},
        }
    ]
    payload = json.dumps('{"rows":' + json.dumps(rows) + "}")[1:-1]
    page = f'<script>self.__next_f.push([1,"{payload}"])</script>'
    assert parse_tbench(page) == [("Opus 5.5", "max", 0.6485)]
    table = (
        "<table><tr><th>Rank</th><th>Model</th><th>Released</th><th>Reasoning</th>"
        "<th>Pass^1 Pass^2</th></tr><tr><td>#1</td><td>Qwen 3.8 Max</td><td>Jul 19</td>"
        "<td>xhigh</td><td>55.2%</td></tr></table>"
    )
    assert parse_tau(table) == [("Qwen 3.8 Max", "xhigh", 0.552)]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("scicode_external.csv", "Model version,Score,AA model slug\nx,0.41,glm-5-3\n")
    assert parse_epoch_scicode(buf.getvalue()) == {"glm-5-3": 0.41}


def test_a_leaderboard_name_finds_the_model_and_effort_aa_lists():
    idx = Index([model("a", "Claude Opus 5.5 (Max)"), model("b", "Claude Opus 5.5 (High)")])
    assert idx.find("Opus 5.5", "max")["slug"] == "a"
    assert idx.find("Opus 5.5", "low") is None  # an effort AA did not list is not guessed
    single = Index([model("g", "GLM-5.3-Flash")])
    assert single.find("GLM-5.3-Flash", "none")["slug"] == "g"


def test_a_source_enters_only_while_it_agrees_with_aa():
    agree = fit("tbench", TB, [(x / 10, x / 10 * 0.9 + 0.02) for x in range(10)])
    assert agree.ok and abs(agree(0.5) - 0.47) < 1e-6
    few = fit("tbench", TB, [(0.1, 0.1), (0.2, 0.2), (0.3, 0.3)])
    assert not few.ok  # under 8 models
    noisy = fit("x", TB, [(i, (i * 7) % 5) for i in range(12)])
    assert not noisy.ok


def test_aa_wins_then_a_leaderboard_then_an_index_and_the_index_counts_half():
    snap = [model(f"m{i}", f"Model {i}", **{TB: i / 10, "scicode": i / 20}) for i in range(10)]
    snap.append(model("new", "Brand New", artificial_analysis_intelligence_index=40.0))
    board = [(f"Model {i}", "", i / 10 * 1.1) for i in range(10)] + [("Brand New", "", 0.5)]
    indices = {f"maker/m{i}": {"coding_index": i * 2.0} for i in range(10)}
    indices["maker/new"] = {"coding_index": 9.0}
    data, used = merge(
        snap,
        [],
        tbench=board,
        tau=[],
        scicode={},
        indices=indices,
        or_to_aa=lambda oid, _s: oid.split("/")[1],
        calibration={},
    )
    new = next(m for m in data if m["slug"] == "new")
    assert new["_sources"][TB] == "tbench" and abs(new["evaluations"][TB] - 0.5 / 1.1) < 1e-3
    assert new["_sources"]["scicode"] == "or:coding_index"
    m3 = next(m for m in data if m["slug"] == "m3")
    assert m3["_sources"][TB] == "aa" and m3["evaluations"][TB] == 0.3  # never replaced
    assert {f["source"]: f["used"] for f in used["fits"]}["tbench"]
    entry = next(e for e in aa_rank.parse(data) if e.aa_id.endswith("/new"))
    _s, covered, _f = entry.composite({TB: 0.5, "scicode": 0.5}, {TB: 1.0, "scicode": 1.0})
    # each estimate counts r² of its line: both lines here are exact (r = 1)
    assert covered == 1.0 and entry.evidence == {TB: 1.0, "scicode": 1.0}


@respx.mock
async def test_without_pro_the_list_is_the_hybrid_one_and_the_snapshot_is_kept(tmp_path):
    full = [model(f"m{i}", f"Model {i}", **{TB: i / 10}) for i in range(10)]
    (tmp_path / aa_rank.CACHE_FILE).write_text(json.dumps({"fetched_at": 1.0, "data": full}))
    base = "https://artificialanalysis.ai/api/v2"
    respx.get(base + aa_rank.URL_PATH).respond(403, json={"error": "requires a Pro"})
    free = [dict(full[0], pricing={"price_1m_input_tokens": 2.0, "price_1m_output_tokens": 6.0})]
    respx.get(base + aa_rank.FREE_PATH).respond(json={"data": free, "pagination": {}})
    respx.get(bench_hybrid.TBENCH_URL).respond(text="<html></html>")
    respx.get(bench_hybrid.TAU_URL).respond(500)
    respx.get(bench_hybrid.EPOCH_URL).mock(side_effect=httpx.ConnectError("down"))
    saved = await aa_rank.refresh("k", base, cache_dir=tmp_path, catalog=[])
    assert saved["hybrid"]["snapshot"] and len(saved["data"]) == 10
    assert sorted(saved["hybrid"]["errors"]) == ["epoch: ConnectError", "tau: HTTPStatusError"]
    m0 = next(m for m in saved["data"] if m["slug"] == "m0")
    assert m0["pricing"]["price_1m_blended_3_to_1"] == 3.0  # the free list's new price
    snap = json.loads((tmp_path / aa_rank.SNAPSHOT_FILE).read_text())
    assert len(snap["data"]) == 10 and "hybrid" not in snap
    again = await aa_rank.refresh("k", base, cache_dir=tmp_path, catalog=[])
    assert len(again["data"]) == 10  # the next week starts from the same snapshot


def test_the_line_keeps_aas_spread_instead_of_pulling_to_the_mean():
    """Least squares shrinks an estimate toward the mean by r; the reduced major axis does not:
    a middling model filled from an index scored 4-5 points high with the first (06/11)."""
    pairs = [(x, x / 30 + (0.01 if x % 2 else -0.01)) for x in range(1, 13)]  # 0-1, unclamped
    f = fit("s", TB, [(float(x), y) for x, y in pairs])
    import statistics

    ys = [y for _, y in pairs]
    est = [f(float(x)) for x, _ in pairs]
    assert abs(statistics.stdev(est) - statistics.stdev(ys)) < 1e-6
    assert abs(statistics.fmean(est) - statistics.fmean(ys)) < 1e-6


@pytest.mark.shipped_calibration
def test_without_aas_full_list_the_shipped_lines_and_scale_stand_in():
    """A factory that never had AA's 04/11 list: no AA number to fit against, so the lines and
    each benchmark's best measured number come from bench_calibration.json."""
    ship = bench_hybrid.shipped()
    assert ship[("tbench", TB)].ok and ship[("tbench", TB)].origin == "shipped"
    assert all(f.r >= bench_hybrid.MIN_R for f in ship.values())
    ref = bench_hybrid.reference_best()
    assert set(ref) == set(bench_hybrid.ESTIMATORS) and 0 < ref[TB] <= 1
    free = [
        {**model("x", "Fresh Model"), "evaluations": {"artificial_analysis_intelligence_index": 40}}
    ]
    data, used = merge(
        [], free, tbench=[], tau=[], scicode={}, indices={}, or_to_aa=lambda *_: None
    )
    row = data[0]
    assert row["_sources"][TB] == "aafree:intelligence" and not used["anchored"]
    line = ship[("aafree:intelligence", TB)]
    assert row["evaluations"][TB] == round(line(40.0), 6)
    assert row["_evidence"][TB] == line.evidence


@pytest.mark.shipped_calibration
def test_the_last_resort_fill_uses_the_benchmarks_own_line():
    """The old fill (index / best index) ran 0.07 high on Terminal-Bench and 0.10-0.31 low on
    tau, SciCode and LCR in a backtest on the 04/11 list; the shipped line has no bias there."""
    lines = bench_hybrid.index_fill()
    assert {"terminalbench_v4_0", "lcr", "tau_banking"} <= set(lines)
    ix = "artificial_analysis_intelligence_index"
    e = aa_rank.parse([model("g", "Gap", **{TB: 0.5, ix: 40.0})])[0]
    slope, intercept = lines["lcr"]
    score, covered, filled = e.composite({TB: 0.5, "lcr": 0.5}, {TB: 1.0, "lcr": 1.0, ix: 80.0})
    assert filled == ["lcr"] and covered == 0.5
    assert score == round(0.5 * 50 + 0.5 * (slope * 40 + intercept) * 100, 1)


def test_a_source_that_disagrees_this_week_stays_out_even_with_a_shipped_line():
    snap = [model(f"m{i}", f"Model {i}", **{TB: i / 10}) for i in range(10)]
    noisy = [(f"Model {i}", "", ((i * 7) % 5) / 10) for i in range(10)]
    good = bench_hybrid.Fit("tbench", TB, 26, 0.95, 1.0, 0.0, "shipped")
    _data, used = merge(
        snap,
        [],
        tbench=noisy,
        tau=[],
        scicode={},
        indices={},
        or_to_aa=lambda *_: None,
        calibration={("tbench", TB): good},
    )
    tb = next(f for f in used["fits"] if f["source"] == "tbench")
    assert tb["origin"] == "live" and not tb["used"]
