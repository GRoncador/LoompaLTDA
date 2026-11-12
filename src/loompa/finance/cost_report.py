"""Where the money went (`loompa costs`): the cost review of 2026-10-03, kept as a command.

Counted from the `usage` table and the events, never from a model. Only calls whose cost the
provider reported or the price table gave are real; the report says how many there were. The
questions it answers: which role, tier and model spend; whether OpenRouter switching provider
mid-task cost the prompt cache; whether escalating to tier 1 rescues stories; how the effort
experiment's two arms compare; what the cost cap, the language check and the free tier did; and,
for plan 20.18, what the Kaizen cards cost split into product, test and flow, how often each review
sent work back, and how many planted defects the tests caught at each close.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from loompa.store import Store

# The Kaizen classes of plan 20.0, by the card's title (a description quotes the whole rubric):
# the same words as `scripts/linha_de_base_fase20.py`, so the baseline and this report agree.
KAIZEN_TEST_WORDS = re.compile(
    r"\b(test\w*|fixture|mock\w*|helper|suíte|suite|spec de teste|cobertura)\b", re.I
)
KAIZEN_FLOW_WORDS = re.compile(
    r"\b(processo|registro|registros|lição|lições|learnings?|spec|specs|constitui\w*|"
    r"\.loompa|documento|documentos|fábrica|fabrica|encerramento|revisão)\b",
    re.I,
)
# review -> (approved event, rejected event); the Inspector counts FAIL among its verdicts
REVIEWS = {
    "spec": ("spec.approved", "spec.rejected"),
    "plan": ("plan.approved", "plan.rejected"),
    "research": ("research.approved", "research.rejected"),
    "docs": ("docs.approved", "docs.rejected"),
    "compliance": ("compliance.approved", "compliance.rejected"),
}
DONE_STAGES = ("DONE",)
LOST_STAGES = ("CANCELLED",)


def _group(rows: list[dict[str, Any]], key) -> list[dict[str, Any]]:
    total = sum(float(r["cost_usd"] or 0) for r in rows) or 1.0
    groups: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    out = []
    for k, items in groups.items():
        cost = sum(float(r["cost_usd"] or 0) for r in items)
        tokens_in = sum(int(r["input_tokens"] or 0) for r in items)
        cached = sum(int(r["cached_tokens"] or 0) for r in items)
        out.append(
            {
                "key": k,
                "calls": len(items),
                "cost_usd": round(cost, 6),
                "share": round(cost / total, 4),
                "per_call": round(cost / len(items), 6),
                "cache_hit": round(cached / tokens_in, 4) if tokens_in else 0.0,
            }
        )
    return sorted(out, key=lambda g: -g["cost_usd"])


def _provider_switches(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Consecutive calls of one agent on one story and model: did the upstream provider change,
    and what was the cache hit on those calls compared with the ones that stayed?"""
    last: dict[tuple, str] = {}
    acc = {True: [0, 0, 0], False: [0, 0, 0]}  # stayed?: calls, input, cached
    for r in rows:
        if not r.get("served_by"):
            continue
        k = (r["story_id"], r["agent"], r["model"])
        if k in last:
            a = acc[last[k] == r["served_by"]]
            a[0] += 1
            a[1] += int(r["input_tokens"] or 0)
            a[2] += int(r["cached_tokens"] or 0)
        last[k] = r["served_by"]

    def side(a: list[int]) -> dict[str, Any]:
        return {"calls": a[0], "cache_hit": round(a[2] / a[1], 4) if a[1] else 0.0}

    return {"stayed": side(acc[True]), "switched": side(acc[False])}


def _escalations(store: Store, events: list[dict[str, Any]], rows: list[dict[str, Any]]):
    escalated = {e["story_id"] for e in events if e["type"] == "story.escalated" and e["story_id"]}
    spent = defaultdict(float)
    for r in rows:
        if r["story_id"] in escalated and r["tier"] == "tier1":
            spent[r["story_id"]] += float(r["cost_usd"] or 0)
    gave_up_ids = {
        e["story_id"]
        for e in events
        if e["type"] == "story.blocked"
        and e["story_id"] in escalated
        and (e.get("payload") or {}).get("reason") == "persistent_failure"
    }
    stories = []
    for sid in sorted(escalated):
        row = store.get_story(sid) or {}
        stage = str(row.get("stage") or "")
        # one outcome per story: delivered, cancelled, stopped asking for guidance, or still open
        outcome = (
            "done"
            if stage in DONE_STAGES
            else "cancelled"
            if stage in LOST_STAGES
            else "gave_up"
            if sid in gave_up_ids
            else "open"
        )
        stories.append(
            {
                "story_id": sid,
                "title": row.get("title", ""),
                "stage": stage,
                "outcome": outcome,
                "tier1_cost_usd": round(spent[sid], 6),
            }
        )
    done = sum(1 for s in stories if s["outcome"] == "done")
    lost = sum(1 for s in stories if s["outcome"] == "cancelled")
    blocked = sum(1 for s in stories if s["outcome"] == "gave_up")
    settled = done + lost + blocked
    return {
        "stories": stories,
        "done": done,
        "cancelled": lost,
        "gave_up": blocked,
        "rescue_rate": round(done / settled, 4) if settled else None,
        "tier1_cost_usd": round(sum(spent.values()), 6),
    }


def _effort_ab(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    arms: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        p = e.get("payload") or {}
        if e["type"] == "worker.task" and p.get("effort_ab"):
            arms[p["effort_ab"]].append(p)
    out = {}
    for arm, tasks in sorted(arms.items()):
        n = len(tasks)
        out[arm] = {
            "tasks": n,
            "done": round(sum(1 for t in tasks if t.get("ended_by") == "done") / n, 4),
            "raised": round(sum(1 for t in tasks if t.get("raised")) / n, 4),
            "cost_per_task": round(sum(float(t.get("cost_usd") or 0) for t in tasks) / n, 6),
            "tool_calls": round(sum(int(t.get("tool_calls") or 0) for t in tasks) / n, 1),
        }
    return out


def kaizen_class(title: str) -> str:
    """product, test or flow, by the card's title (plan 20.0's heuristic)."""
    if KAIZEN_TEST_WORDS.search(title):
        return "test"
    if KAIZEN_FLOW_WORDS.search(title):
        return "flow"
    return "product"


def _kaizen_split(store: Store, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The window's spend on Kaizen cards, by class (plan 20.18)."""
    out = {k: {"cards": 0, "cost_usd": 0.0} for k in ("product", "test", "flow")}
    spent: dict[str, float] = defaultdict(float)
    for r in rows:
        if r["story_id"]:
            spent[r["story_id"]] += float(r["cost_usd"] or 0)
    for sid, cost in spent.items():
        row = store.get_story(sid) or {}
        if row.get("origin") != "kaizen":
            continue
        cls = out[kaizen_class(str(row.get("title") or ""))]
        cls["cards"] += 1
        cls["cost_usd"] = round(cls["cost_usd"] + cost, 6)
    return out


def review_returns(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each review's rounds approved and sent back in the window (plan 20.18)."""
    count: dict[str, int] = defaultdict(int)
    for e in events:
        count[e["type"]] += 1
    out: dict[str, dict[str, Any]] = {}
    for label, (ok, no) in REVIEWS.items():
        a, r = count[ok], count[no]
        out[label] = {
            "approved": a,
            "returned": r,
            "rate": round(r / (a + r), 4) if a + r else None,
        }
    verdicts = [
        str((e.get("payload") or {}).get("verdict") or "")
        for e in events
        if e["type"] == "inspector.verdict"
    ]
    fail = sum(1 for v in verdicts if v == "FAIL")
    out["inspector"] = {
        "approved": len(verdicts) - fail,
        "returned": fail,
        "rate": round(fail / len(verdicts), 4) if verdicts else None,
    }
    return out


def _mutation_samples(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "sprint_id": (e.get("payload") or {}).get("sprint_id") or "",
            "planted": int((e.get("payload") or {}).get("planted") or 0),
            "caught": int((e.get("payload") or {}).get("caught") or 0),
            "skipped": (e.get("payload") or {}).get("skipped") or "",
        }
        for e in events
        if e["type"] == "quality.mutation_sample"
    ]


def cost_report(store: Store, factory: str, days: int = 7) -> dict[str, Any]:
    end = datetime.now(UTC)
    start = (end - timedelta(days=days)).isoformat()
    rows = store.usage_window(factory, start, end.isoformat())
    events = store.events_between(factory, start, end.isoformat())
    real = [r for r in rows if r.get("cost_source") in ("reported", "table")]
    count = defaultdict(int)
    for e in events:
        count[e["type"]] += 1
    free_fallbacks = sum(
        1
        for e in events
        if e["type"] == "llm.fallthrough" and (e.get("payload") or {}).get("reason") == "free_tier"
    )
    by_story = _group([r for r in rows if r["story_id"]], lambda r: r["story_id"])[:10]
    from loompa.finance.split import split

    for s in by_story:
        row = store.get_story(s["key"]) or {}
        s["title"] = row.get("title", "")
        s["stage"] = str(row.get("stage") or "")
        # per call through an API, apart from each plan's share of its month (ADR-0088)
        s["cost_split"] = split([r for r in rows if r["story_id"] == s["key"]])
    from loompa.store import ORIGIN_LABELS, classify_origin

    return {
        "days": days,
        "calls": len(rows),
        "real_cost_calls": len(real),
        "subscription": {
            "calls": sum(1 for r in rows if r.get("cost_source") == "subscription"),
            "list_cost_usd": round(sum(float(r.get("list_cost_usd") or 0) for r in rows), 6),
            # the quota share at the plan's price (ADR-0088), not the share recorded before 08/11
            "plan_cost_usd": split(rows)["plan_cost_usd"],
            "allowance_usd": round(sum(float(r.get("allowance_usd") or 0) for r in rows), 6),
        },
        "cost_usd": round(sum(float(r["cost_usd"] or 0) for r in rows), 6),
        "split": split(rows),
        "by_origin": _group(rows, lambda r: ORIGIN_LABELS.get(classify_origin(r), classify_origin(r))),
        "by_role": _group(rows, lambda r: r["role"]),
        "by_tier": _group(rows, lambda r: r["tier"]),
        "by_role_tier": _group(rows, lambda r: f"{r['role']} · {r['tier']}"),
        "by_model": _group(
            rows,
            lambda r: (
                r["model"] if r["provider"] == "openrouter" else f"{r['model']} ({r['provider']})"
            ),
        ),
        "by_story": by_story,
        "provider_switches": _provider_switches(rows),
        "escalations": _escalations(store, events, rows),
        "effort_ab": _effort_ab(events),
        "kaizen_split": _kaizen_split(store, rows),
        "review_returns": review_returns(events),
        "mutation_samples": _mutation_samples(events),
        "cost_caps": count["story.cost_cap"],
        "foreign_plans": count["plan.foreign_language"],
        "free_tier_calls": sum(1 for r in rows if r["tier"] == "tier3"),
        "free_tier_fallbacks": free_fallbacks,
        "indicators": indicators(rows, events),
    }


SLOW_CALL_MS = 240_000  # a call past 4 minutes (SP-039: 2% of the calls, 29% of the model time)
CACHE_CAUSES = ("upstream", "rewritten", "expired", "switched")
# the Worker's tools that only look: a round that called nothing else explored (2.6, C6)
LOOK_TOOLS = frozenset(
    {"read_file", "list_dir", "search", "find_symbol", "tests_covering", "branch_diff",
     "search_memory"}
)  # fmt: skip


def _loss(row: dict[str, Any]) -> dict[str, float]:
    try:
        got = json.loads(row.get("cache_loss") or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def cache_losses(rows: list[dict[str, Any]], spend: float) -> dict[str, Any]:
    """What the calls paid at full price for prompt the cache should have served, by cause, as a
    share of the spend (the router's per-call reading, `upstreams.cache_loss`), and how much of
    its prompt a tool loop's first call read from the cache (C2)."""
    lost = dict.fromkeys(CACHE_CAUSES, 0.0)
    first_in = first_cached = 0
    for r in rows:
        loss = _loss(r)
        for cause in CACHE_CAUSES:
            lost[cause] += float(loss.get(cause) or 0)
        if "first" in loss:
            first_in += int(r["input_tokens"] or 0)
            first_cached += int(r["cached_tokens"] or 0)
    return {
        **{cause: round(usd / spend, 4) for cause, usd in lost.items()},
        "first_call_cache": round(first_cached / first_in, 4) if first_in else None,
        "measured_calls": sum(1 for r in rows if r.get("cache_loss")),
    }


def task_tries(events: list[dict[str, Any]], spend: float) -> dict[str, Any]:
    """From the Worker's `worker.task` events: how many task runs there were, what the tries
    after a task's first cost (a "main" pass opens a try; its self-check belongs to it), and what
    the tasks finished on their first try cost."""
    tries: dict[tuple[str, str], list[list[dict[str, Any]]]] = defaultdict(list)
    for e in events:
        if e["type"] != "worker.task":
            continue
        p = e.get("payload") or {}
        key = (str(e.get("story_id") or ""), str(p.get("task")))
        if p.get("label") != "self_check" or not tries[key]:
            tries[key].append([])
        tries[key][-1].append(p)
    runs = sum(len(t) for t in tries.values())
    retried = first_done = 0.0
    for attempts in tries.values():
        for later in attempts[1:]:
            retried += sum(float(p.get("cost_usd") or 0) for p in later)
        if len(attempts) == 1 and attempts[0][-1].get("ended_by") == "done":
            first_done += sum(float(p.get("cost_usd") or 0) for p in attempts[0])
    return {"runs": runs, "retries": round(retried / spend, 4), "first_try_done": first_done}


def first_pass(rows: list[dict[str, Any]], events: list[dict[str, Any]], tasks_first: float,
               spend: float) -> float:  # fmt: skip
    """The share of the spend that went into work done once (cost analysis of November, 3.1): a
    story step's first visit (spec, design, plan, review…, by `story.stage`) and the Worker's
    tasks finished on their first try. Everything else is rework, needed or not."""
    visits: dict[str, list[tuple[str, int]]] = defaultdict(list)  # story -> (time, visit number)
    seen: dict[tuple[str, str], int] = defaultdict(int)
    for e in events:
        if e["type"] == "story.stage" and e.get("story_id"):
            node = str((e.get("payload") or {}).get("node") or "")
            seen[(e["story_id"], node)] += 1
            visits[e["story_id"]].append((str(e.get("created_at") or ""), seen[(e["story_id"], node)]))
    once = 0.0
    for r in rows:
        if not r.get("story_id") or str(r.get("agent") or "").startswith("Worker"):
            continue
        steps = [n for at, n in visits.get(r["story_id"], []) if at <= str(r.get("created_at") or "")]
        if steps and steps[-1] == 1:
            once += float(r["cost_usd"] or 0)
    return round((once + tasks_first) / spend, 4)


def exploration(events: list[dict[str, Any]]) -> float | None:
    """The share of the Worker's model spend in rounds that only looked (read, searched, listed):
    each `llm.call` with the `tool.call`s that follow it on the same story (C6)."""
    rounds: dict[str, list[tuple[float, set[str]]]] = defaultdict(list)
    for e in events:
        story = str(e.get("story_id") or "")
        p = e.get("payload") or {}
        if e["type"] == "llm.call" and p.get("role") == "worker":
            rounds[story].append((float(p.get("cost_usd") or 0), set()))
        elif e["type"] == "tool.call" and rounds[story] and str(e.get("agent") or "").startswith(
            "Worker"
        ):
            rounds[story][-1][1].add(str(p.get("tool") or ""))
    total = sum(c for calls in rounds.values() for c, _ in calls)
    looked = sum(c for calls in rounds.values() for c, tools in calls if tools and tools <= LOOK_TOOLS)
    return round(looked / total, 4) if total else None
RESERVE_PRICE = 2.0  # a model this many times dearer per call than its slot's usual one


def worth(row: dict[str, Any]) -> float:
    """What a call is worth in the indicators: what it paid, or a flat plan's call at the list
    price (it pays nothing per call). Counted by what they paid alone, the plan's calls were left
    out of every share: tamagotchi SP-041/042 showed 2% lost to rewrites while the plan lost 54%
    of its allowance there (08/11)."""
    if row.get("cost_source") == "subscription":
        return float(row.get("list_cost_usd") or 0)
    return float(row.get("cost_usd") or 0)


def indicators(rows: list[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, Any]:
    """The measures of the cost analysis of November (section 6), from the calls and events of
    the window, so each sprint shows whether the fixes moved them. Generic: shares and counts per
    delivery, no threshold calibrated on one factory. A flat plan's calls count at list price
    (`worth`)."""
    spend = sum(worth(r) for r in rows) or 1.0
    # the cache each upstream read back, per model (C1); a plan's calls under the plan's name
    cache = []
    by_upstream: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        where = r.get("served_by") or (
            r.get("provider") if r.get("cost_source") == "subscription" else ""
        )
        if where:
            by_upstream[(r["model"], where)].append(r)
    for (model, upstream), items in by_upstream.items():
        sent = sum(int(i["input_tokens"] or 0) for i in items)
        cache.append(
            {
                "model": model,
                "upstream": upstream,
                "calls": len(items),
                "cache_hit": round(sum(int(i["cached_tokens"] or 0) for i in items) / sent, 4)
                if sent
                else 0.0,
                "cost_usd": round(sum(worth(i) for i in items), 6),
                # what this upstream itself lost, as a share of what was spent on it
                "lost": round(
                    sum(float(_loss(i).get("upstream") or 0) for i in items)
                    / (sum(worth(i) for i in items) or 1.0),
                    4,
                ),
            }
        )
    cache.sort(key=lambda c: -c["cost_usd"])
    # calls that went to a model far dearer per call than the one its role and tier usually use:
    # the reserve (C12; SP-039: Claude Haiku took 12% of the spend as the tier 2 reserve)
    slots: dict[tuple[str, str], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        slots[(r["role"], r["tier"])][r["model"]].append(worth(r))
    reserve = 0.0
    for models in slots.values():
        usual = max(models, key=lambda m: len(models[m]))
        base = sum(models[usual]) / len(models[usual]) if models[usual] else 0.0
        for model, costs in models.items():
            if model != usual and base and sum(costs) / len(costs) > RESERVE_PRICE * base:
                reserve += sum(costs)
    total_ms = sum(int(r["duration_ms"] or 0) for r in rows) or 1
    slow_ms = sum(int(r["duration_ms"] or 0) for r in rows if int(r["duration_ms"] or 0) > SLOW_CALL_MS)
    delivered = {
        e["story_id"]
        for e in events
        if e["type"] == "story.stage" and (e.get("payload") or {}).get("stage") == "DONE"
    }
    per = max(len(delivered), 1)

    def count(kind: str, test=lambda p: True) -> int:
        return sum(1 for e in events if e["type"] == kind and test(e.get("payload") or {}))

    tries = task_tries(events, spend)
    return {
        "deliveries": len(delivered),
        "cache_by_upstream": cache[:12],
        "cache_lost": cache_losses(rows, spend),
        "first_pass": first_pass(rows, events, tries["first_try_done"], spend),
        "exploration": exploration(events),
        "retries_share": tries["retries"],
        "task_runs_per_delivery": round(tries["runs"] / per, 2),
        "reserve_share": round(reserve / spend, 4),
        "slow_time_share": round(slow_ms / total_ms, 4),
        "traceability_returns_per_delivery": round(
            count(
                "worker.dod_incomplete",
                lambda p: any("Traceability" in str(m) for m in p.get("missing") or []),
            )
            / per,
            2,
        ),
        "closed_list_fixes_per_delivery": round(
            count("gate.outcome", lambda p: p.get("rule") in ("closed_set", "registry")) / per, 2
        ),
        "stops_per_delivery": round(
            count(
                "story.blocked",
                lambda p: p.get("reason") not in ("design", "design_questions", "delivery"),
            )
            / per,
            2,
        ),
        "upstreams_left_out_for_cache": count("llm.upstream_avoided", lambda p: p.get("reason") == "cache"),
        "system_changed_in_a_loop": count("llm.system_changed"),
    }
