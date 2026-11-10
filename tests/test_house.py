"""Plan 9.5: the house score, what the factory measured with each model in each role."""

from __future__ import annotations

import json
from pathlib import Path

from loompa.config.store import ConfigStore, default_config, save_config
from loompa.finance.house import MIN_TASKS, house_scores, hub_house_scores, worker_house
from loompa.llm.modelsdev import hub_cache_dir
from loompa.store import Store


def call(
    store: Store, story: str, provider: str, model: str, cost: float = 0.01, factory: str = "f"
) -> None:
    store.record_usage(
        factory=factory,
        story_id=story,
        agent="Worker",
        role="worker",
        provider=provider,
        model=model,
        tier="tier2",
        input_tokens=100,
        output_tokens=10,
        cached_tokens=0,
        cost_usd=cost,
        duration_ms=10,
        cost_source="reported",
    )


def task(store: Store, story: str, n: int, ended_by: str, factory: str = "f") -> None:
    store.emit(
        factory,
        "worker.task",
        story_id=story,
        task=n,
        ended_by=ended_by,
        tool_calls=4,
        duration_s=60,
    )


def test_each_task_counts_for_the_model_that_did_most_of_its_calls_on_any_route():
    """The maker's own id counts under the OpenRouter id of the same model (plan 9.3)."""
    path = hub_cache_dir() / "models_dev.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "openrouter": {
                    "models": {"xiaomi/mimo-v2.6-flash": {"id": "xiaomi/mimo-v2.6-flash"}}
                },
                "xiaomi": {"models": {"mimo-v2.6-flash": {"id": "mimo-v2.6-flash"}}},
            }
        ),
        encoding="utf-8",
    )
    store = Store(":memory:")
    for i in range(MIN_TASKS):  # one story per task: tasks of a story run one after the other
        sid = f"S-{i:03}"
        call(store, sid, "xiaomi", "mimo-v2.6-flash")
        call(store, sid, "openrouter", "xiaomi/mimo-v2.6-flash")
        task(store, sid, 1, "done")
    for i in range(MIN_TASKS):
        sid = f"S-1{i:02}"
        call(store, sid, "openrouter", "z-ai/glm-5.3-flash", cost=0.05)
        task(store, sid, 1, "done" if i < 3 else "limit")
    store.emit("f", "worker.salvaged", story_id="S-107", task=1)  # a limit-ended task it saved
    scores = {s.model: s for s in house_scores(store, "f", default_config()) if s.role == "worker"}
    mimo, glm = scores["xiaomi/mimo-v2.6-flash"], scores["z-ai/glm-5.3-flash"]
    assert mimo.calls == 2 * MIN_TASKS and mimo.tasks == MIN_TASKS and mimo.done_rate == 1.0
    assert glm.tasks == MIN_TASKS and glm.done == 4  # 3 done + 1 salvaged
    assert glm.flagged and not mimo.flagged and mimo.enough
    assert worker_house(list(scores.values()))["z-ai/glm-5.3-flash"]["cost_per_done"] == 0.1


def test_a_flagged_model_is_shown_but_keeps_its_place():
    """The Founder, 20/10: the house record is information only, never the order."""
    from datetime import date

    from loompa.config.schema import ModelCandidate
    from loompa.llm.catalog import Policy, build_proposal, parse_model

    def entry(mid: str, intel: float) -> dict:
        return {
            "id": mid,
            "context_length": 200_000,
            "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
            "pricing": {"prompt": "0.0000001", "completion": "0.0000002"},
            "supported_parameters": ["tools"],
            "benchmarks": {"artificial_analysis": {"intelligence_index": intel}},
        }

    models = [
        parse_model(entry(m, s)) for m, s in (("a/strong", 45), ("b/weak", 40), ("c/third", 38))
    ]
    cfg = default_config()
    cfg.models.clusters_enabled = False
    cfg.models.tiers = {
        "tier2": [ModelCandidate(provider="openrouter", model="old/x")],
        "tier1": [ModelCandidate(provider="openrouter", model="old/y")],
    }
    house = {"a/strong": {"tasks": 20, "done_rate": 0.5, "enough": True, "flagged": True}}
    plain = build_proposal(cfg, models, Policy(tier1_ceiling=5), date(2026, 10, 3))
    weighed = build_proposal(cfg, models, Policy(tier1_ceiling=5), date(2026, 10, 3), house=house)
    assert [m["id"] for m in plain.summary["tier2"]] == ["a/strong", "b/weak", "c/third"]
    assert [m["id"] for m in weighed.summary["tier2"]] == ["a/strong", "b/weak", "c/third"]
    strong = weighed.summary["tier2"][0]
    assert strong["house"]["flagged"] and strong["score"] == plain.summary["tier2"][0]["score"]


def factory_with(tmp: Path, slug: str, work: list[tuple[str, str]]) -> Store:
    """A factory registered in the hub, with one Worker task per (model, ended_by)."""
    root = tmp / slug
    config = default_config()
    config.factory.slug = slug
    save_config(root, config)
    ConfigStore().register(root, config)
    store = Store(root / ".loompa" / "state.db")
    for i, (model, ended_by) in enumerate(work):
        sid = f"S-{i:03}"
        call(store, sid, "openrouter", model, factory=slug)
        task(store, sid, 1, ended_by, factory=slug)
    return store


def test_the_house_score_sums_every_factory_of_the_hub(tmp_path: Path):
    """Founder, 04/10: a model's record grows with every factory that used it. Neither factory
    alone has enough tasks to judge; together they do, and the worse model is flagged."""
    half = MIN_TASKS // 2
    glm, mimo = "z-ai/glm-5.3-flash", "xiaomi/mimo-v2.6-flash"
    a = factory_with(tmp_path, "contas", [(mimo, "done")] * half + [(glm, "limit")] * half)
    b = factory_with(tmp_path, "tama", [(mimo, "done")] * half + [(glm, "done")] * half)
    assert not any(s.enough for s in house_scores(a, "contas", default_config()))
    gone = default_config()
    gone.factory.slug = "gone"
    ConfigStore().register(tmp_path / "gone", gone)  # registered, folder deleted: skipped

    scores = {s.model: s for s in hub_house_scores() if s.role == "worker"}
    assert scores[mimo].tasks == MIN_TASKS and scores[mimo].done_rate == 1.0
    assert scores[glm].tasks == MIN_TASKS and scores[glm].done == half
    assert scores[glm].flagged and not scores[mimo].flagged
    a.close()
    b.close()


def test_house_for_falls_back_to_the_factory_alone_without_a_hub():
    from loompa.models_sync import house_for

    store = Store(":memory:")
    for i in range(MIN_TASKS):
        call(store, f"S-{i:03}", "openrouter", "z-ai/glm-5.3-flash")
        task(store, f"S-{i:03}", 1, "done")
    assert house_for(store, "f", default_config())["z-ai/glm-5.3-flash"]["tasks"] == MIN_TASKS


def test_a_step_two_models_shared_credits_each_with_its_share_of_the_calls():
    """The Founder, 20/10: a task that fell from one model to another at a higher tier is not all
    the first one's; a plan, a design round and a report are judged steps too."""
    from loompa.finance.house import house_by_role

    store = Store(":memory:")
    store.emit(
        "f",
        "worker.task",
        story_id="S-1",
        task=1,
        ended_by="done",
        tool_calls=10,
        duration_s=60,
        calls=[
            {"model": "openrouter/a/one", "tier": "tier2", "calls": 3},
            {"model": "openrouter/b/two", "tier": "tier1", "calls": 1},
        ],
    )
    store.emit(
        "f",
        "step.outcome",
        story_id="S-1",
        step="design",
        role="ux",
        ok=False,
        calls=[{"model": "openrouter/a/one", "tier": "tier2", "calls": 5}],
    )
    store.emit(
        "f",
        "step.outcome",
        story_id="S-1",
        step="design",
        role="ux",
        ok=True,
        calls=[{"model": "openrouter/a/one", "tier": "tier2", "calls": 4}],
    )
    roles = house_by_role(house_scores(store, "f", default_config()))
    one, two = roles["worker"]["a/one"], roles["worker"]["b/two"]
    assert (one["tasks"], one["done"], one["tiers"]) == (0.8, 0.8, {"tier2": 0.8})
    assert (two["tasks"], two["tiers"]) == (0.2, {"tier1": 0.2})
    # the steps that ended well at each tier, so the benchmark shows the rate of each tier
    assert one["tiers_done"] == {"tier2": 0.8} and roles["ux"]["a/one"]["tiers_done"] == {"tier2": 1}
    assert roles["ux"]["a/one"]["tasks"] == 2 and roles["ux"]["a/one"]["done_rate"] == 0.5


def test_a_flagged_model_in_use_is_told_to_the_founder_once(tmp_path: Path, monkeypatch):
    """SP-027 (23/10): GLM-5.3-Flash finished 49% of the Worker's tasks against MiMo's 83%, and
    the founder only saw a "▼" on the models screen."""
    from types import SimpleNamespace

    from loompa.comms import audit_executive_text
    from loompa.config.schema import ModelCandidate
    from loompa.finance import house
    from loompa.finance.house import HouseScore, _finish

    scores = _finish(
        [
            HouseScore(
                role="worker", model="z-ai/glm-5.3-flash", tasks=67, done=33, tiers={"tier2": 67}
            ),
            HouseScore(
                role="worker",
                model="xiaomi/mimo-v2.6-pro",
                tasks=195,
                done=162,
                tiers={"tier2": 195},
            ),
        ]
    )
    monkeypatch.setattr(house, "house_scores", lambda *a, **k: scores)
    config = default_config()
    config.models.roles["worker"] = "tier2"
    config.models.tiers["tier2"] = [ModelCandidate(provider="openrouter", model="z-ai/glm-5.3-flash")]
    sent: list = []
    ctx = SimpleNamespace(
        store=Store(tmp_path / "s.db"),
        slug="f",
        config=config,
        inbox=sent.append,
        emit=lambda *a, **k: None,
    )
    assert house.notify_flagged(ctx)
    [msg] = sent
    assert "49%" in msg.context and "83%" in msg.context and "glm-5.3-flash" in msg.context
    assert not audit_executive_text(msg.context) and len(msg.title) <= 60
    assert not house.notify_flagged(ctx)  # once per change
    config.models.tiers["tier2"] = [ModelCandidate(provider="openrouter", model="xiaomi/mimo-v2.6-pro")]
    config.models.tiers["tier1"] = []
    assert not house.notify_flagged(ctx) and len(sent) == 1  # swapped: nothing to tell



def test_a_model_is_compared_only_with_models_on_its_own_tier():
    """SP-028 (24/10): GPT-6.1 Sol, on tier 1 with the hard steps, finished 72% of 46 and was
    flagged against a tier-2 model's 91% of 11; on tier 1 the best did 82% of 176."""
    from loompa.finance.house import HouseScore, _finish

    gpt, mimo, deepseek = _finish(
        [
            HouseScore(role="worker", model="gpt", tasks=46, done=33, tiers={"tier1": 46}),
            HouseScore(role="worker", model="mimo", tasks=176, done=144, tiers={"tier1": 176}),
            HouseScore(role="worker", model="deepseek", tasks=11, done=10, tiers={"tier2": 11}),
        ]
    )
    assert not gpt.flagged and not mimo.flagged and not deepseek.flagged


def test_every_use_of_the_factory_is_priced_a_plans_call_at_its_list_price():
    """Founder, 10/11: 73% of the calls went through a flat plan (cost 0) and measured nothing.
    A plan's call counts at its list price; a maker's or OpenRouter's reported cost as before;
    an old estimate stays out."""
    from loompa.finance.house import call_cost

    assert call_cost({"cost_source": "reported", "cost_usd": 0.02}) == 0.02
    assert call_cost({"cost_source": "table", "cost_usd": 0.01}) == 0.01
    assert call_cost({"cost_source": "subscription", "cost_usd": 0, "list_cost_usd": 0.004}) == 0.004
    assert call_cost({"cost_source": "subscription", "cost_usd": 0, "list_cost_usd": 0}) is None
    assert call_cost({"cost_source": "estimate", "cost_usd": 0.5, "list_cost_usd": 0.3}) is None
    store = Store(":memory:")
    store.record_usage(
        factory="f", story_id="S-1", agent="Worker", role="worker", provider="plan_go",
        model="a/one", tier="tier2", input_tokens=100, output_tokens=10, cached_tokens=0,
        cost_usd=0.0, duration_ms=10, cost_source="subscription", list_cost_usd=0.004,
    )  # fmt: skip
    (one,) = [s for s in house_scores(store, "f", default_config()) if s.role == "worker"]
    assert (one.priced, one.cost_usd, one.tokens) == (1, 0.004, 110)


def test_a_tasks_first_try_is_counted_apart_from_the_retries_a_higher_tier_finishes():
    """10/11: a tier-1 model also finishes the tasks a cheaper one failed; its calls per task are
    read from the tasks it started."""
    store = Store(":memory:")

    def run(story: str, n: int, model: str, tier: str, calls: int, ended: str) -> None:
        store.emit("f", "worker.task", story_id=story, task=n, ended_by=ended, tool_calls=1,
                   duration_s=1, calls=[{"model": f"openrouter/{model}", "tier": tier, "calls": calls}])  # fmt: skip

    run("S-1", 1, "a/cheap", "tier2", 10, "limit")  # started by the cheap one, failed
    run("S-1", 1, "b/dear", "tier1", 40, "done")  # the dear one finishes the hard retry
    run("S-2", 1, "b/dear", "tier1", 12, "done")  # a task the dear one started
    run("S-2", 2, "a/cheap", "tier2", 8, "done")
    w = {s.model: s for s in house_scores(store, "f", default_config()) if s.role == "worker"}
    dear, cheap = w["b/dear"], w["a/cheap"]
    assert (dear.first_calls, dear.first_tasks, dear.first_done) == (12, 1, 1)
    assert (dear.tasks, dear.done) == (2, 2)  # the done rate still counts both
    assert (cheap.first_calls, cheap.first_tasks, cheap.first_done) == (18, 2, 1)
