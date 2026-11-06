"""Plan 9.4 revised (04/10): model suggestion from Artificial Analysis alone, per (model, effort)."""

from __future__ import annotations

import pytest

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


def test_tier3_orders_from_floor_free_models_first_then_cheapest():
    entries = parse(RAW)
    free = free_offers(
        entries, [{"id": "acme/mid:free"}, {"id": "acme/unknown:free"}, {"id": "acme/cheap"}]
    )
    assert free == {"acme/mid": ["OpenRouter (acme/mid:free)"]}
    r = rank(entries, "engineering", free=free)
    # Tier 3 ranks from floor (0.0): free models first (at cost 0.0, score-ordered), then cheapest paid models
    assert [p.aa_id for p in r.tier3] == ["acme/mid", "acme/cheap", "acme/big-max", "acme/pricey"]
    assert r.tier3[0].free_at and r.tier3[0].price == 0.0
    assert not r.tier3[1].free_at and r.tier3[1].price == 0.1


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


def test_a_model_called_enough_here_is_priced_and_ranked_at_what_its_calls_cost():
    """The Founder, 20/10: what the factory paid comes first and ranks; AA's 3:1 estimate stays
    beside it on every entry. Only a model with MIN_CALLS calls at the effort its slot sends."""
    from loompa.llm.aa_rank import MIN_CALLS, price_observed

    def priced(slug: str) -> dict:
        e = entry(slug, slug.title(), 1.5, terminalbench_v4_0=0.5, scicode=0.5, lcr=0.5)
        e["pricing"].update(price_1m_input_tokens=1.0, price_1m_output_tokens=3.0)
        return e

    entries = parse([priced("used"), priced("rare"), priced("never"), priced("other-max")])
    usage = {
        "acme/used": (MIN_CALLS, 1_500_000, 500_000, 1.0, 0),  # US$ 0.50 per million
        "other/x": (500, 1, 1, 1.0, 0),  # a model AA does not rate: ignored
        "acme/rare": (MIN_CALLS - 1, 1_200_000, 100_000, 1.0, 0),
        "acme/other-max": (MIN_CALLS, 1_000_000, 0, 1.0, 0),
    }
    efforts = {"acme/used": {""}, "acme/other-max": {"low"}}
    assert price_observed(entries, usage, efforts) == 1
    used, rare, never, other = entries
    assert used.price == 0.5 and used.price_aa == 1.5 and used.observed_calls == MIN_CALLS
    assert rare.price == 1.5 and never.price == 1.5 and not rare.observed_calls
    assert other.price == 1.5  # measured at another effort than AA rated
    picks = {p.aa_id: p for p in rank(entries, "engineering", ceiling=2.0).tier1}
    assert picks["acme/used"].observed and picks["acme/used"].price_aa == 1.5
    assert picks["acme/used"].value == picks["acme/used"].score * 2
    assert not picks["acme/never"].observed and picks["acme/never"].price_aa == 1.5
    assert picks["acme/never"].value == picks["acme/never"].value_aa


def test_a_model_not_used_here_ranks_at_its_prices_in_the_factorys_mix_with_its_cache():
    """The Founder, 20/10: AA's 3:1 ignores the cache and the ratio, and was 4-5x the real cost of
    the models measured here; the estimate at the factory's own mix was within 6% of it."""
    from loompa.llm.aa_rank import (
        MIN_CALLS,
        cache_shares,
        house_mix,
        price_estimated,
        price_observed,
    )

    def priced(slug: str, name: str) -> dict:
        e = entry(slug, name, 1.5, terminalbench_v4_0=0.5, scicode=0.5, lcr=0.5)
        e["pricing"].update(price_1m_input_tokens=1.0, price_1m_output_tokens=3.0)
        return e

    entries = parse(
        [priced("used", "Used"), priced("new", "New"), priced("deep-max", "Deep (Max)")]
    )
    # 1.0M fresh input, 7.0M cached, 2.0M output at the default effort; 0.5/0.5/1.0 at max
    usage = {
        "acme/used": (MIN_CALLS, 8_000_000, 2_000_000, 1.0, 7_000_000),
        "acme/other": (MIN_CALLS, 1_000_000, 1_000_000, 1.0, 500_000),
    }
    efforts = {"acme/used": {""}, "acme/other": {"max"}}
    mix = house_mix(usage, efforts)
    assert mix[""] == (0.1, 0.7, 0.2) and mix["max"] == (0.25, 0.25, 0.5)
    catalog = [
        {"id": "acme/new", "pricing": {"prompt": "0.000001", "input_cache_read": "0.0000001"}}
    ]
    cache = cache_shares(catalog, entries)
    assert cache == {"acme/new": pytest.approx(0.1)}
    price_observed(entries, usage, efforts)
    assert price_estimated(entries, mix, cache) == 3
    used, new, deep = entries
    assert used.price == 0.1 and used.price_est == round(0.1 + 0.7 + 0.6, 3)  # observed ranks
    assert new.price == new.price_est == round(0.1 * 1 + 0.7 * 0.1 + 0.2 * 3, 3) and new.cache_known
    assert new.price_aa == 1.5
    # a model thinking at max takes the mix measured at max, not the factory's average
    assert deep.price == round(0.25 * 1 + 0.25 * 1 + 0.5 * 3, 3) and not deep.cache_known
    assert {p.aa_id: p.basis for p in rank(entries, "engineering", ceiling=5.0).tier1} == {
        "acme/used": "observed",
        "acme/new": "estimate",
        "acme/deep-max": "estimate",
    }


def test_a_new_factory_estimates_at_the_other_factories_mix_before_the_api(tmp_path, monkeypatch):
    """A factory with no calls yet: the hub's mix first; AA's 3:1 only when nothing was measured."""
    import json

    from loompa.config.store import default_config
    from loompa.llm import aa_rank

    e = entry("new", "New", 0.5, terminalbench_v4_0=0.5, scicode=0.5, lcr=0.5)
    e["pricing"].update(price_1m_input_tokens=0.25, price_1m_output_tokens=1.25)
    (tmp_path / aa_rank.CACHE_FILE).write_text(json.dumps({"data": [e]}))
    picks = lambda r: [x for p in r["profiles"] for t in ("tier1", "tier2") for x in p[t]]  # noqa: E731
    monkeypatch.setattr(aa_rank, "hub_mix", lambda days=30: {"*": (0.1, 0.7, 0.2)})
    r = aa_rank.suggest(default_config(), tmp_path, catalog=[], usage={}, hub=True)
    assert r["mix_source"] == "hub" and {x["basis"] for x in picks(r)} == {"estimate"}
    assert picks(r)[0]["price"] == round(0.025 + 0.175 + 0.25, 3)
    monkeypatch.setattr(aa_rank, "hub_mix", lambda days=30: {})
    r = aa_rank.suggest(default_config(), tmp_path, catalog=[], usage={}, hub=True)
    assert r["mix_source"] == "" and {x["basis"] for x in picks(r)} == {"aa"}
    assert picks(r)[0]["price"] == 0.5


def test_every_role_a_model_was_measured_in_reaches_each_profile(tmp_path, monkeypatch):
    """Founder, 27/10: a model with hundreds of Worker tasks showed "—" in the strategy table;
    every judged role goes with the pick, and the profile's own roles say which head the cell."""
    import json

    from loompa.config.store import default_config
    from loompa.llm import aa_rank

    e = entry("used", "Used", 0.5, terminalbench_v4_0=0.5, scicode=0.5, lcr=0.5, hle=0.5, tau_banking=0.5)
    e["pricing"].update(price_1m_input_tokens=0.25, price_1m_output_tokens=1.25)
    (tmp_path / aa_rank.CACHE_FILE).write_text(json.dumps({"data": [e]}))
    monkeypatch.setattr(aa_rank, "hub_mix", lambda days=30: {})
    record = {"tasks": 10, "done_rate": 0.8, "enough": True, "flagged": False,
              "tiers": {"tier2": 10}, "tiers_done": {"tier2": 8}}
    r = aa_rank.suggest(default_config(), tmp_path, catalog=[], usage={}, hub=True,
                        house={"worker": {"acme/used-0731": record}})
    for prof in r["profiles"]:
        pick = next(p for t in ("tier1", "tier2") for p in prof[t] if p["aa_id"] == "acme/used")
        assert pick["house"] is not None, prof["profile"]  # strategy and routine too
        assert pick["house"]["worker"]["approx"] is True
        assert pick["house"]["worker"]["tiers_done"] == {"tier2": 8}
        assert pick["house_roles"] == list(aa_rank.HOUSE_ROLES_OF[prof["profile"]])
