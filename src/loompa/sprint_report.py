"""Sprint report (Plano 8.2): what a sprint did, measured in code. No model.

Everything here is read from what the factory already records: the events and the usage table
inside the sprint's window (from its start to its close, or now while it runs). Per story: the
stages it went through and how long each took, wall-clock and model time, calls, tokens, real
cost, attempts and escalations, blocks, the founder's answers, deliveries and requests for
changes. Then what was not planned (stories that joined mid-sprint, tasks added after the plan,
extra review rounds), what was left for later (cards and findings filed during the sprint) and
the totals, compared with the sprint before.

Sprints that ran before the trace (ADR-0015) have no task origins, task times, cuts or reported
cost: those numbers are `None` and the report says "não medido" instead of showing a zero.
The executive summary that goes on top is the Master's (`MasterAgent.write_sprint_report`).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loompa.comms.executive import pt_money
from loompa.engine.state import KANBAN_COLUMNS, kanban_column
from loompa.finance import split as cost_split
from loompa.sprints import Sprint, SprintBoard, SprintStatus
from loompa.store import Store, now_iso
from loompa.story_loops import rework_in

# A Worker task the plan did not write: who put it in the checklist (ADR-0015 §1).
ORIGIN_LABEL = {
    "plan": "plano",
    "replan": "replanejamento",
    "preflight": "pré-checagem de risco",
    "founder": "ajuste pedido por você",
    "inspector": "correção pedida pelo Inspector",
}
STAGE_LABEL = {
    "BACKLOG": "Backlog",
    "SPEC": "Especificação",
    "PLAN": "Planejamento",
    "DEV": "Desenvolvimento",
    "TEST": "Testes",
    "REVIEW": "Revisão",
    "AWAITING_FOUNDER": "Aguardando decisão",
    "DONE": "Concluída",
    "CANCELLED": "Cancelada",
}
RESULT_LABEL = {
    "delivered": "entregue",
    "split": "dividida em épico",
    "cancelled": "cancelada",
    "resolved": "encerrada como já resolvida",
    "withdrawn": "devolvida ao backlog",
    "retired": "aposentada (coberta por outra entrega ou sem sentido)",
    "waiting": "aguardando decisão",
    "working": "em andamento",
}
ORIGIN_STORY = {
    "epic": "parte de um épico dividido",
    "kaizen": "achado do Kaizen",
    "founder": "pedido seu",
    "brainstorm": "brainstorm",
    "meeting": "reunião",
}
TIMELINE_POINTS = 48
NOT_MEASURED = "não medido"



def _n(count: int, one: str, many: str) -> str:
    """"1 cancelada", "2 canceladas": the report said "1 canceladas" (SP-019)."""
    return f"{count} {one if count == 1 else many}"

def _ts(iso: str) -> datetime:
    dt = datetime.fromisoformat(iso)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _seconds(a: str, b: str) -> float:
    return max(0.0, (_ts(b) - _ts(a)).total_seconds())


ORIGIN_LABEL = {
    "founder": "pedido seu",
    "brainstorm": "brainstorm",
    "kaizen": "achado da fábrica",
    "?": "sem origem",
}
CLOSE_TAIL_MIN = 15  # minutes after the close whose Kaizen cards still belong to the sprint


def _plus_minutes(iso: str, minutes: int) -> str:
    from datetime import timedelta

    return (_ts(iso) + timedelta(minutes=minutes)).isoformat()


def window(sprint: Sprint) -> tuple[str, str]:
    """The sprint's time window: from its start (its creation while it is still planned) to its
    close, or now while it runs."""
    return sprint.started_at or sprint.created_at, sprint.closed_at or now_iso()


def members(sprint: Sprint, events: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """`(all, planned)`: every story that was in the sprint at some point, and the ones it
    started with. A story taken out in a meeting is no longer in `story_ids`; the events keep
    it."""
    planned: list[str] = []
    seen: list[str] = []
    for e in events:
        p = e["payload"]
        if p.get("sprint_id") != sprint.id:
            continue
        if e["type"] == "sprint.started":
            planned = [str(s) for s in p.get("stories") or []]
            seen += planned
        elif e["type"] == "sprint.adjusted":
            seen += [str(s) for s in (p.get("joined") or []) + (p.get("withdrawn") or [])]
    if not planned:  # a sprint started before `sprint.started` carried its stories
        planned = list(sprint.story_ids)
    out = list(dict.fromkeys([*planned, *seen, *sprint.story_ids]))
    return out, planned


def paused_windows(events: list[dict[str, Any]], end: str) -> list[tuple[str, str]]:
    """When the founder held the line: from each `engine.paused` to the next `engine.resumed`
    (a restart comes back paused, so `engine.started` does not end one). Tamagotchi SP-036's
    report gave SF-054 "17h11 of work", ten hours of it the line paused."""
    out: list[tuple[str, str]] = []
    since: str | None = None
    for e in sorted(events, key=lambda e: e["created_at"]):
        if e["type"] == "engine.paused" and since is None:
            since = e["created_at"]
        elif e["type"] == "engine.resumed" and since is not None:
            out.append((since, e["created_at"]))
            since = None
    if since is not None:
        out.append((since, end))
    return out


def overlap(windows: list[tuple[str, str]], start: str | None, end: str | None) -> float:
    """Seconds of `windows` inside `start`..`end`."""
    if not start or not end:
        return 0.0
    return sum(
        _seconds(max(a, start), min(b, end)) for a, b in windows if max(a, start) < min(b, end)
    )


# ----------------------------------------------------------------------- per story


def _stage_times(evs: list[dict[str, Any]], end: str) -> tuple[dict[str, float], list[tuple]]:
    """Seconds in each stage, from the story's stage changes in the window, and the changes
    themselves as `(at, stage)`. The last stage counts until the window's end unless terminal."""
    changes = [(e["created_at"], str(e["payload"].get("stage") or "")) for e in evs]
    changes = [(at, st) for at, st in changes if st]
    times: dict[str, float] = {}
    for i, (at, stage) in enumerate(changes):
        if stage in ("DONE", "CANCELLED"):
            continue
        until = changes[i + 1][0] if i + 1 < len(changes) else end
        times[stage] = times.get(stage, 0.0) + _seconds(at, until)
    return times, changes


def _story(
    store: Store,
    sid: str,
    sprint: Sprint,
    evs: list[dict[str, Any]],
    usage: list[dict[str, Any]],
    *,
    planned: bool,
    end: str,
    traced: bool,
    split_children: set[str],
    split_parents: set[str] = frozenset(),
    slept: list[dict[str, Any]] = (),
    paused: list[tuple[str, str]] = (),
) -> dict[str, Any]:
    row = store.get_story(sid) or {}
    st = row.get("state") or {}
    by_type: dict[str, list[dict[str, Any]]] = {}
    for e in evs:
        by_type.setdefault(e["type"], []).append(e)
    stage_times, changes = _stage_times(by_type.get("story.stage", []), end)
    stage = row.get("stage", "CANCELLED")
    if sid not in sprint.story_ids:
        # tamagotchi SP-005: S-034/S-035 left the sprint and were retired as covered by S-033;
        # read as "returned to the backlog", the summary said the goal was not reached
        result = "retired" if stage == "CANCELLED" else "withdrawn"
    elif sid in split_parents:
        # an epic is done when its parts are: the parts are the deliveries, the epic is not
        # (tamagotchi SP-001 reported "4 de 5 entregues" counting S-002, which has no code)
        result = "split"
    elif stage == "DONE":
        result = "delivered"
    elif stage == "CANCELLED":
        # closed because what it asked already held (ADR-0037 §1): not missing work
        outcome = (st.get("extra") or {}).get("outcome") or {}
        result = "resolved" if outcome.get("kind") == "resolved" else "cancelled"
    elif stage == "AWAITING_FOUNDER":
        result = "waiting"
    else:
        result = "working"
    finished_at = next(
        (at for at, s in reversed(changes) if s in ("DONE", "CANCELLED")),
        None,
    )
    first = evs[0]["created_at"] if evs else None
    last = finished_at or (
        end if result in ("working", "waiting") else (evs[-1]["created_at"] if evs else None)
    )
    retries = [e for e in by_type.get("story.retry", []) if e["payload"].get("tier")]
    recoveries = [e for e in by_type.get("story.retry", []) if e["payload"].get("cause")]
    answers = by_type.get("inbox.answered", [])
    verdicts = [
        str(e["payload"].get("verdict") or "") for e in by_type.get("inspector.verdict", [])
    ]
    changes_asked = max(
        sum(1 for e in answers if e["payload"].get("option") == "changes"),
        len(by_type.get("story.reopened", [])),
    )
    finished = by_type.get("worker.task_finished", [])
    old_tasks = by_type.get("worker.task", [])
    if finished:
        tasks: dict[str, Any] | None = {
            "done": sum(1 for e in finished if e["payload"].get("outcome") == "finished"),
            "runs": len(finished),
            "unfinished": sum(1 for e in finished if e["payload"].get("outcome") == "unfinished"),
            "seconds": round(sum(float(e["payload"].get("duration_s") or 0) for e in finished)),
            "by_origin": dict(
                Counter(
                    str(e["payload"].get("origin") or "plan")
                    for e in finished
                    if e["payload"].get("outcome") == "finished"
                )
            ),
        }
    elif old_tasks:  # before the trace: how many runs and how they ended, nothing about origin
        tasks = {
            "done": sum(1 for e in old_tasks if e["payload"].get("ended_by") == "done"),
            "runs": len(old_tasks),
            "unfinished": sum(1 for e in old_tasks if e["payload"].get("ended_by") != "done"),
            "seconds": None,
            "by_origin": None,
        }
    else:
        tasks = None
    cost = sum(float(u["cost_usd"] or 0) for u in usage)
    # what was spent judging the story (ADR-0074 §6): inside its cost, on a line of its own
    review = sum(float(u["cost_usd"] or 0) for u in usage if u.get("source") == "review")
    # The story's own time: tamagotchi S-017's report said "S-105 took longest, 11h48", the whole
    # sprint, while S-105 waited ~4h for S-103 (a dependency) and ~4h for a Mac asleep on battery,
    # and worked about 1h15 (13/10).
    waited = 0.0
    for e in by_type.get("story.waiting", []):
        resumed = next(
            (
                x["created_at"]
                for x in evs
                if x["created_at"] > e["created_at"]
                and x["type"] == "story.stage"
                and x["payload"].get("node") == "gate_open"
            ),
            last,
        )
        if resumed:
            waited += _seconds(e["created_at"], resumed)
    asleep = sum(
        float(e["payload"].get("minutes") or 0) * 60
        for e in slept
        if sid in (e["payload"].get("running") or [])
        and first
        and last
        and first <= e["created_at"] <= last
    )
    wall = _seconds(first, last) if first and last else 0.0
    founder_wait = stage_times.get("AWAITING_FOUNDER", 0.0)
    held = overlap(list(paused), first, last)
    active = max(0.0, wall - waited - asleep - founder_wait - held)
    if sid in split_children:
        joined_how = ORIGIN_STORY["epic"]
    else:
        joined_how = ORIGIN_STORY.get(str(row.get("origin") or ""), "incluída numa reunião")
    return {
        "id": sid,
        "title": row.get("title", sid),
        "origin": row.get("origin", ""),
        "epic_id": row.get("epic_id", "") or "",
        "epic_fit": row.get("epic_fit", "") or "",
        "kind": st.get("kind", "feature"),
        "complexity": st.get("complexity", ""),
        "planned": planned,
        "joined_how": None if planned else joined_how,
        "stage": stage,
        "result": result,
        "started_at": first,
        "finished_at": finished_at,
        "wall_s": round(wall),
        "active_s": round(active),
        "dependency_wait_s": round(waited),
        "asleep_s": round(asleep),
        "paused_s": round(held),
        "model_s": round(sum(int(u["duration_ms"] or 0) for u in usage) / 1000),
        "stage_s": {k: round(v) for k, v in stage_times.items()},
        "founder_wait_s": round(stage_times.get("AWAITING_FOUNDER", 0.0)),
        "calls": len(usage),
        "input_tokens": sum(int(u["input_tokens"] or 0) for u in usage),
        "output_tokens": sum(int(u["output_tokens"] or 0) for u in usage),
        "cost_usd": round(cost, 6),
        "review_usd": round(review, 6),
        # per call through an API, apart from each plan's share of its month (ADR-0088)
        "cost_split": cost_split.split(usage),
        "retries": len(retries),
        "escalations": len(by_type.get("story.escalated", [])),
        "replans": len(by_type.get("story.replanned", [])),
        "restarts": len(by_type.get("story.restarted", [])),
        "recoveries": len(recoveries),
        "stalls": len(by_type.get("story.stalled", [])),
        "blocks": dict(
            Counter(str(e["payload"].get("reason") or "") for e in by_type.get("story.blocked", []))
        ),
        "founder_answers": len(answers),
        "deliveries": len(by_type.get("story.delivered", [])),
        "changes_asked": changes_asked,
        "review_rounds": len(verdicts),
        "verdicts": verdicts,
        "spec_rejections": len(by_type.get("spec.rejected", [])),
        # every time work was done again, as the story's card counts it (`story_loops`)
        "loops_rework": rework_in(evs),
        "tasks": tasks,
        "cuts": len(by_type.get("llm.cut", [])) if traced else None,
        "unfinished_tasks": len(by_type.get("story.task_unfinished", [])) if traced else None,
    }


# --------------------------------------------------------------------------- report


def lines_changed(root: Path | None, stories: list[dict[str, Any]], store: Store) -> dict[str, int] | None:
    """Lines the delivered stories changed in the product and in its tests, from each merge
    commit against its first parent. The report never says whether the goal was met (a model
    cannot tell that from numbers), but the facts it gives must let nobody claim a "slimmer
    suite" over +594 test lines (tamagotchi S-017, 13/10). None when there is no repository."""
    import subprocess

    from loompa.hygiene import is_test_path

    if root is None or not (Path(root) / ".git").exists():
        return None
    out = {"product_added": 0, "product_removed": 0, "tests_added": 0, "tests_removed": 0}
    seen = False
    for s in stories:
        if s["result"] != "delivered":
            continue
        sha = ((store.get_story(s["id"]) or {}).get("state") or {}).get("merged_sha")
        if not sha:
            continue
        try:
            text = subprocess.run(
                ["git", "diff", "--numstat", f"{sha}^1", sha],
                cwd=root, capture_output=True, text=True, timeout=30,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for line in text.splitlines():
            parts = line.split("\t")
            if len(parts) != 3 or not parts[0].isdigit() or parts[2].startswith(".loompa/"):
                continue
            seen = True
            kind = "tests" if is_test_path(parts[2]) else "product"
            out[f"{kind}_added"] += int(parts[0])
            out[f"{kind}_removed"] += int(parts[1])
    return out if seen else None


def measure(
    store: Store, slug: str, sprint: Sprint, *, previous: bool = True, root: Path | None = None
) -> dict[str, Any]:
    """The measured part of a sprint's report, as plain data (JSON-ready)."""
    start, end = window(sprint)
    events = store.events_between(slug, start, end)
    usage = store.usage_between(slug, start, end)
    traced = any(u["span_id"] for u in usage)  # the trace exists from ADR-0015 on
    held = paused_windows(events, end)
    ids, planned = members(sprint, events)
    in_sprint = set(ids)
    by_story: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        if e["story_id"]:
            by_story.setdefault(e["story_id"], []).append(e)
    usage_by_story: dict[str, list[dict[str, Any]]] = {}
    for u in usage:
        if u["story_id"]:
            usage_by_story.setdefault(u["story_id"], []).append(u)
    split_children = {
        str(c)
        for e in events
        if e["type"] == "story.split"
        for c in e["payload"].get("children") or []
    }
    stories = [
        _story(
            store,
            sid,
            sprint,
            by_story.get(sid, []),
            usage_by_story.get(sid, []),
            planned=sid in planned,
            end=end,
            traced=traced,
            split_children=split_children,
            split_parents={e["story_id"] for e in events if e["type"] == "story.split"},
            slept=[e for e in events if e["type"] == "engine.slept"],
            paused=held,
        )
        for sid in ids
    ]

    # what was not planned
    added_tasks: Counter[str] = Counter()
    for s in stories:
        for origin, n in ((s["tasks"] or {}).get("by_origin") or {}).items():
            if origin != "plan":
                added_tasks[origin] += n
    unplanned = {
        "joined": [
            {"id": s["id"], "title": s["title"], "how": s["joined_how"]}
            for s in stories
            if not s["planned"]
        ],
        "tasks_added": dict(added_tasks) if traced else None,
        "extra_review_rounds": sum(max(0, s["review_rounds"] - 1) for s in stories),
        "spec_rejections": sum(s["spec_rejections"] for s in stories),
        "replans": sum(s["replans"] for s in stories),
        "restarts": sum(s["restarts"] for s in stories),
    }

    # what was left for later: cards filed during the sprint that are not part of it. The
    # Kaizen batch of the last delivery runs right after the close: SP-018's two cards were
    # filed four minutes after it and the report said one (14/10). A few minutes past the close
    # still count, when the sprint is closed.
    tail = (
        store.events_between(slug, end, _plus_minutes(end, CLOSE_TAIL_MIN))
        if sprint.closed_at
        else []
    )
    seen_ids = {e["id"] for e in events}
    kaizen_tail = [
        t
        for t in tail
        if t["id"] not in seen_ids  # the close's own instant is in both windows
        and (
            t["type"] == "kaizen.learning"
            or (t["type"] == "story.created" and t["payload"].get("origin") == "kaizen")
        )
    ]
    created = [
        e
        for e in [*events, *kaizen_tail]
        if e["type"] == "story.created" and e["story_id"] and e["story_id"] not in in_sprint
    ]
    events = [*events, *(t for t in kaizen_tail if t["type"] == "kaizen.learning")]
    left = []
    for e in created:
        row = store.get_story(e["story_id"]) or {}
        left.append(
            {
                "id": e["story_id"],
                "title": row.get("title") or e["payload"].get("title", ""),
                "origin": e["payload"].get("origin") or row.get("origin", ""),
                "stage": row.get("stage", ""),
            }
        )
    findings = Counter(
        str(e["payload"].get("kind") or "") for e in events if e["type"] == "kaizen.learning"
    )
    later = {
        "cards": left,
        "findings": dict(findings),
        "withdrawn": [
            {"id": s["id"], "title": s["title"]} for s in stories if s["result"] == "withdrawn"
        ],
        "retired": [
            {"id": s["id"], "title": s["title"], "reason": _retire_reason(events, s["id"])}
            for s in stories
            if s["result"] == "retired"
        ],
        "duplicates": sum(1 for e in events if e["type"] == "backlog.duplicate"),
    }

    totals = _totals(stories, usage, start, end, sprint)
    # the machine asleep is not the factory working slowly: tamagotchi SP-011's "10h02, +481%"
    # held 7h20 of a Mac asleep on 1% battery (ADR-0036 §10)
    asleep = round(
        sum(
            float(e["payload"].get("minutes") or 0) * 60
            for e in events
            if e["type"] == "engine.slept"
        )
    )
    totals["lines"] = lines_changed(root, stories, store)
    totals["asleep_s"] = min(asleep, totals["duration_s"])
    totals["paused_s"] = round(overlap(held, start, end))
    totals["active_s"] = max(0, totals["duration_s"] - totals["asleep_s"] - totals["paused_s"])
    report: dict[str, Any] = {
        "sprint": {
            "id": sprint.id,
            "goal": sprint.goal,
            "status": sprint.status.value,
            "created_at": sprint.created_at,
            "started_at": sprint.started_at,
            "closed_at": sprint.closed_at,
        },
        "generated_at": now_iso(),
        "measured": {
            "traced": traced,
            "reported_cost_calls": sum(1 for u in usage if u["cost_source"] == "reported"),
            "calls": len(usage),
        },
        "totals": totals,
        "stories": stories,
        "unplanned": unplanned,
        "mix": work_mix(stories),
        "later": later,
        "tests_caught": _mutation_sample(store, slug, sprint.id),
        "documents": documents(events),
        "stage_time": _stage_time(stories),
        "timeline": _timeline(by_story, ids, start, end),
        "previous": None,
    }
    if previous:
        prev = previous_sprint(store, slug, sprint)
        if prev is not None:
            report["previous"] = {
                "id": prev.id,
                "goal": prev.goal,
                "totals": measure(store, slug, prev, previous=False)["totals"],
            }
    return report


def _totals(
    stories: list[dict[str, Any]],
    usage: list[dict[str, Any]],
    start: str,
    end: str,
    sprint: Sprint,
) -> dict[str, Any]:
    results = Counter(s["result"] for s in stories)
    delivered = results.get("delivered", 0)
    story_cost = sum(s["cost_usd"] for s in stories)
    traced = any(u["span_id"] for u in usage)
    tasks = [s["tasks"] for s in stories if s["tasks"]]
    return {
        "stories": len(stories),
        "planned": sum(1 for s in stories if s["planned"]),
        "joined": sum(1 for s in stories if not s["planned"]),
        "delivered": delivered,
        "split": results.get("split", 0),
        "cancelled": results.get("cancelled", 0),
        "withdrawn": results.get("withdrawn", 0),
        "retired": results.get("retired", 0),
        "resolved": results.get("resolved", 0),
        "waiting": results.get("waiting", 0),
        "working": results.get("working", 0),
        "duration_s": round(_seconds(start, end)) if sprint.started_at else 0,
        "wall_s": sum(s["wall_s"] for s in stories),
        "model_s": sum(s["model_s"] for s in stories),
        "founder_wait_s": sum(s["founder_wait_s"] for s in stories),
        "calls": sum(s["calls"] for s in stories),
        "input_tokens": sum(s["input_tokens"] for s in stories),
        "output_tokens": sum(s["output_tokens"] for s in stories),
        "cost_usd": round(story_cost, 6),
        "review_usd": round(sum(s.get("review_usd", 0.0) for s in stories), 6),
        "cost_split": cost_split.merge([s["cost_split"] for s in stories if s.get("cost_split")]),
        # meetings, triage, Kaizen and every other call of the factory in the same window
        "factory_cost_usd": round(sum(float(u["cost_usd"] or 0) for u in usage), 6),
        "cost_per_delivered_usd": round(story_cost / delivered, 6) if delivered else None,
        "retries": sum(s["retries"] for s in stories),
        "escalations": sum(s["escalations"] for s in stories),
        "replans": sum(s["replans"] for s in stories),
        "restarts": sum(s["restarts"] for s in stories),
        "recoveries": sum(s["recoveries"] for s in stories),
        "stalls": sum(s["stalls"] for s in stories),
        "blocks": sum(sum(s["blocks"].values()) for s in stories),
        "founder_answers": sum(s["founder_answers"] for s in stories),
        "deliveries": sum(s["deliveries"] for s in stories),
        "changes_asked": sum(s["changes_asked"] for s in stories),
        "review_rounds": sum(s["review_rounds"] for s in stories),
        # work done again, as each story's card counts it: a spec or plan sent back, a task redone,
        # a review that failed or asked for fixes, changes the founder asked for, a restart. The
        # narrower sum (retries, re-plans, restarts, changes) told SP-048's founder "sem
        # retrabalho" over two review fix rounds, a looped task and two plans sent back
        "rework": sum(
            s.get("loops_rework", s["retries"] + s["replans"] + s["restarts"] + s["changes_asked"])
            for s in stories
        ),
        "tasks_done": sum(t["done"] for t in tasks) if tasks else None,
        "cuts": sum(s["cuts"] or 0 for s in stories) if traced else None,
        "by_origin": drift_by_origin(stories),
    }


def work_mix(stories: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Where the sprint's effort went (ADR-0068 §6): cards of product epics, cards outside any
    (bugs, upkeep, small improvements), and cards with no decision; counted and in US$."""
    out = {k: {"stories": 0, "cost_usd": 0.0} for k in ("epic", "outside", "undecided")}
    for s in stories:
        key = (
            "epic"
            if s.get("epic_id")
            else "outside"
            if s.get("epic_fit") == "outside"
            else "undecided"
        )
        out[key]["stories"] += 1
        out[key]["cost_usd"] = round(out[key]["cost_usd"] + float(s.get("cost_usd") or 0), 6)
    return out


def mix_line(mix: dict[str, dict[str, float]] | None) -> str:
    """The mix for the founder: "Esforço: 6 de épicos (60%), 3 fora de épico (30%), …"."""
    if not mix:
        return ""
    total = sum(v["stories"] for v in mix.values())
    if not total:
        return ""
    labels = (("epic", "de épicos"), ("outside", "fora de épico"), ("undecided", "sem decisão"))
    cost = sum(v["cost_usd"] for v in mix.values())
    parts = [
        f"{int(mix[k]['stories'])} {label} ({round(100 * mix[k]['stories'] / total)}%"
        + (f", {round(100 * mix[k]['cost_usd'] / cost)}% do custo" if cost else "")
        + ")"
        for k, label in labels
        if mix[k]["stories"]
    ]
    return "**Onde foi o esforço:** " + ", ".join(parts) + "."


def drift_by_origin(stories: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """How far each kind of card drifted from what was meant, by where it came from: the
    founder's changes at delivery, the specs the Product Owner sent back and the re-plans. A
    card born in a brainstorm read by the Product Owner, or found by Kaizen, is told apart from
    one the founder wrote, to see which source the factory misreads (the origin's request, 14/10)."""
    out: dict[str, dict[str, int]] = {}
    for s in stories:
        row = out.setdefault(
            s.get("origin") or "?",
            {"stories": 0, "changes_asked": 0, "spec_rejections": 0, "replans": 0},
        )
        row["stories"] += 1
        for k in ("changes_asked", "spec_rejections", "replans"):
            row[k] += int(s.get(k) or 0)
    return out


def _stage_time(stories: list[dict[str, Any]]) -> dict[str, int]:
    out: Counter[str] = Counter()
    for s in stories:
        for stage, secs in s["stage_s"].items():
            out[stage] += secs
    return dict(out)


def _timeline(
    by_story: dict[str, list[dict[str, Any]]], ids: list[str], start: str, end: str
) -> list[dict[str, Any]]:
    """Burn-up: how many of the sprint's stories were in each kanban column over time."""
    if not ids:
        return []
    t0, t1 = _ts(start), _ts(end)
    span = max((t1 - t0).total_seconds(), 1.0)
    changes = {
        sid: [
            (_ts(e["created_at"]), kanban_column(str(e["payload"].get("stage") or "")))
            for e in by_story.get(sid, [])
            if e["type"] == "story.stage" and e["payload"].get("stage")
        ]
        for sid in ids
    }
    points = []
    for i in range(TIMELINE_POINTS + 1):
        at = t0.timestamp() + span * i / TIMELINE_POINTS
        counts = {key: 0 for key, _ in KANBAN_COLUMNS}
        for sid in ids:
            column = "BACKLOG"
            for when, col in changes[sid]:
                if when.timestamp() <= at:
                    column = col
                else:
                    break
            counts[column] = counts.get(column, 0) + 1
        points.append(
            {"at": datetime.fromtimestamp(at, UTC).isoformat(timespec="seconds"), **counts}
        )
    return points


def previous_sprint(store: Store, slug: str, sprint: Sprint) -> Sprint | None:
    """The last finished sprint that started before this one: what it is compared with. Before
    ADR-0018 two sprints could run at the same time, so it may have closed after this began."""
    board = SprintBoard(store, slug)
    begun = sprint.started_at or sprint.created_at
    before = [
        s
        for s in board.sprints()
        if s.id != sprint.id
        and s.status in (SprintStatus.CLOSED, SprintStatus.CANCELLED)
        and s.started_at
        and s.started_at < begun
    ]
    return before[-1] if before else None


def sprints_of(store: Store, slug: str, story_id: str) -> list[str]:
    """Every sprint a story went through (10.8): a restart or a story left over can put it in
    more than one. Read from the sprints themselves, never from a column on the story."""
    return [s.id for s in SprintBoard(store, slug).sprints() if story_id in s.story_ids]


def current_sprints(store: Store, slug: str) -> dict[str, str]:
    """`story -> sprint` for the card marker: the open or running sprint a story is in, else
    the last one it went through."""
    out: dict[str, str] = {}
    for sprint in SprintBoard(store, slug).sprints():  # oldest first: later ones win
        for sid in sprint.story_ids:
            out[sid] = sprint.id
    return out


# -------------------------------------------------------------------------- render


def duration(seconds: float | None) -> str:
    if seconds is None:
        return NOT_MEASURED
    s = int(seconds)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86_400:
        return f"{s // 3600}h{(s % 3600) // 60:02d}"
    return f"{s // 86_400}d {(s % 86_400) // 3600}h"


def _weight(story: dict[str, Any]) -> float:
    split = story.get("cost_split") or {}
    return float(story.get("cost_usd") or 0) + float(split.get("plan_cost_usd") or 0)


def _split_rows(split: dict[str, Any] | None) -> list[tuple[str, str, str]]:
    """The cost of the stories by how it was paid, once a plan served any of it (ADR-0088): per
    call through an API, and each plan's share of its monthly quota and price."""
    if not split or not split.get("plans"):
        return []
    rows = [("  via API (pago por chamada)", usd(split["api_usd"]), "")]
    for p in split["plans"]:
        price = (
            f" ≈ {usd(p['plan_cost_usd'])} dos US$ {p['price_usd']:.0f}/mês" if p["price_usd"] else ""
        )
        rows.append(
            (
                f"  plano {p['label']}",
                f"{cost_split.pct(p['quota_fraction'])} da cota do mês{price} · via API custaria "
                f"{usd(p['list_cost_usd'])}"
                + (f" · {usd(p['extra_usd'])} cobrados além da cota" if p["extra_usd"] else ""),
                "",
            )
        )
    return rows


def _plan_cell(split: dict[str, Any] | None) -> str:
    """A story's plan share beside its cost in the table: "+ 1,2% Go"."""
    return "".join(
        f" + {cost_split.pct(p['quota_fraction'])} {p['label']}"
        for p in (split or {}).get("plans") or []
    )


def _plan_english(split: dict[str, Any] | None) -> str:
    """The same for the summary's model, in English."""
    return "".join(
        f", plus {100 * p['quota_fraction']:.2f}% of the {p['label']} monthly quota "
        f"(about {usd(p['plan_cost_usd'])} of its US$ {p['price_usd']:.0f}/month; "
        f"{usd(p['list_cost_usd'])} at API list price)"
        for p in (split or {}).get("plans") or []
    )


def usd(v: float | None) -> str:
    if v is None:
        return NOT_MEASURED
    return f"US$ {v:.2f}" if v >= 1 else f"US$ {v:.4f}"


def _num(v: float | int | None) -> str:
    return NOT_MEASURED if v is None else f"{v:,}".replace(",", ".")


def _delta(now: float | None, before: float | None, fmt) -> str:
    if now is None or before is None:
        return ""
    if before == 0:
        return f" (antes: {fmt(before)})"
    if now == before:
        return f" (antes: {fmt(before)}, igual)"
    pct = (now - before) / before * 100
    return f" (antes: {fmt(before)}, {'+' if pct >= 0 else ''}{pct:.0f}%)"


def _mutation_sample(store: Store, slug: str, sprint_id: str) -> dict[str, Any] | None:
    """The close's planted-defect sample (plan 20.18): planted and caught, or None."""
    for e in reversed(store.events_of_type(slug, "quality.mutation_sample", limit=200)):
        p = e["payload"]
        if p.get("sprint_id") == sprint_id:
            return {
                "planted": int(p.get("planted") or 0),
                "caught": int(p.get("caught") or 0),
                "skipped": str(p.get("skipped") or ""),
            }
    return None


SAMPLE_SKIPPED = {
    "base_red": "a versão principal já tinha verificações falhando",
    "no_tests": "o produto ainda não tem um comando de testes",
    "no_candidates": "não havia trecho de código onde plantar um defeito",
}


def documents(events: list[dict[str, Any]]) -> dict[str, int]:
    """The direction documents changed in conversations in the sprint's window (ADR-0080 D8):
    edits applied, impact proposals made and taken, and `docs` cards the boundary turned away."""
    edited = [e for e in events if e["type"] == "doc.edited"]
    return {
        "proposed": sum(1 for e in events if e["type"] == "doc.proposed"),
        "applied": len(edited),
        "decisions": sum(1 for e in edited if e["payload"].get("decision")),
        "impact": sum(
            int(e["payload"].get("proposals") or 0) for e in events if e["type"] == "doc.impact"
        ),
        "cards_avoided": sum(
            1
            for e in events
            if e["type"] == "docs.direction_refused"
            or (
                e["type"] == "backlog.triaged"
                and e["payload"].get("reason_code") == "direction_doc"
            )
        ),
    }


def render_markdown(report: dict[str, Any], summary: str = "") -> str:
    """The report as the founder reads it: `.loompa/reports/SP-00X.md`, `loompa sprint report`
    and the Sprints tab show the same content. pt-BR; story ids, no paths or code."""
    sp, t = report["sprint"], report["totals"]
    prev = report.get("previous")
    pt = prev["totals"] if prev else {}
    lines = [f"# Relatório do {sp['id']}", ""]
    if sp["goal"]:
        lines += [f"**Meta:** {sp['goal']}", ""]
    status = {
        "open": "em planejamento",
        "running": "rodando",
        "closed": "encerrado",
        "cancelled": "cancelado",
    }
    period = (
        f"{_day(sp['started_at'])} a {_day(sp['closed_at'])}"
        if sp["closed_at"]
        else f"desde {_day(sp['started_at'] or sp['created_at'])}"
    )
    lines += [f"**Status:** {status.get(sp['status'], sp['status'])} · {period}", ""]
    if summary:
        lines += ["## Resumo executivo", "", summary.strip(), ""]

    lines += ["## Números do sprint", ""]
    compare = f" Comparação com o {prev['id']}." if prev else ""
    lines.append(
        f"{t['delivered']} de {t['stories']} histórias entregues"
        + (f", {_n(t['cancelled'], 'cancelada', 'canceladas')}" if t["cancelled"] else "")
        + (
            f", {_n(t['withdrawn'], 'devolvida', 'devolvidas')} ao backlog"
            if t["withdrawn"]
            else ""
        )
        + (f", {_n(t['retired'], 'aposentada', 'aposentadas')}" if t.get("retired") else "")
        + (f", {t['waiting']} aguardando decisão" if t["waiting"] else "")
        + (f", {t['working']} em andamento" if t["working"] else "")
        + "."
        + compare
    )
    lines.append("")
    if mix := mix_line(report.get("mix")):
        lines += [mix, ""]
    rows = [
        (
            "Duração do sprint",
            duration(t["duration_s"]),
            _delta(t["duration_s"], pt.get("duration_s"), duration),
        ),
        ("Custo das histórias", usd(t["cost_usd"]), _delta(t["cost_usd"], pt.get("cost_usd"), usd)),
        *(
            [("  dos quais pareceres da fábrica", usd(t["review_usd"]), "")]
            if t.get("review_usd")
            else []
        ),
        *_split_rows(t.get("cost_split")),
        (
            "Custo por história entregue",
            usd(t["cost_per_delivered_usd"]) if t["delivered"] else "—",
            _delta(t["cost_per_delivered_usd"], pt.get("cost_per_delivered_usd"), usd),
        ),
        ("Custo total da fábrica no período", usd(t["factory_cost_usd"]), ""),
        ("Consultas aos modelos", _num(t["calls"]), _delta(t["calls"], pt.get("calls"), _num)),
        *(
            [
                (
                    "Tempo com o computador dormindo",
                    duration(t["asleep_s"]),
                    "",
                ),
                (
                    "Tempo ativo (sem o computador dormindo)",
                    duration(t["active_s"]),
                    _delta(t["active_s"], pt.get("active_s"), duration),
                ),
            ]
            if t.get("asleep_s")
            else []
        ),
        ("Tempo de modelo", duration(t["model_s"]), ""),
        ("Tempo das histórias esperando você (somado)", duration(t["founder_wait_s"]), ""),
        (
            "Retrabalho (novas tentativas, replanejamentos, recomeços, ajustes pedidos)",
            _num(t["rework"]),
            _delta(t["rework"], pt.get("rework"), _num),
        ),
        ("Subidas para o modelo mais forte", _num(t["escalations"]), ""),
        ("Bloqueios", _num(t["blocks"]), ""),
        ("Respostas suas", _num(t["founder_answers"]), ""),
        ("Pedidos de ajuste na entrega", _num(t["changes_asked"]), ""),
        *(
            [
                (
                    "Linhas mudadas no produto (entregues)",
                    f"+{ln['product_added']} / −{ln['product_removed']}",
                    "",
                ),
                (
                    "Linhas mudadas nos testes (entregues)",
                    f"+{ln['tests_added']} / −{ln['tests_removed']}",
                    "",
                ),
            ]
            if (ln := t.get("lines"))
            else []
        ),
        ("Tarefas concluídas", _num(t["tasks_done"]), ""),
        ("Respostas cortadas pelo limite", _num(t["cuts"]), ""),
    ]
    lines += ["| Medida | Valor |", "| --- | --- |"]
    lines += [f"| {k} | {v}{d} |" for k, v, d in rows]
    lines.append("")
    origins = t.get("by_origin") or {}
    if len(origins) > 1 or any(
        o["changes_asked"] or o["spec_rejections"] or o["replans"] for o in origins.values()
    ):
        lines += [
            "### Desvio por origem do cartão",
            "",
            "| Origem | Histórias | Ajustes pedidos por você | Specs devolvidas | Replanejamentos |",
            "| --- | --- | --- | --- | --- |",
        ]
        lines += [
            f"| {ORIGIN_LABEL.get(k, k)} | {o['stories']} | {o['changes_asked']} | "
            f"{o['spec_rejections']} | {o['replans']} |"
            for k, o in sorted(origins.items())
        ]
        lines.append("")

    lines += ["## Por história", ""]
    lines += [
        "| História | Resultado | Tempo de trabalho | Modelo | Consultas | Custo | Tentativas | Bloqueios | Tarefas |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in report["stories"]:
        tasks = s["tasks"]
        task_text = (
            (NOT_MEASURED if not report["measured"]["traced"] else "—")
            if tasks is None
            else f"{tasks['done']}"
            + (f" ({tasks['unfinished']} não terminadas)" if tasks["unfinished"] else "")
        )
        tries = s["retries"] + s["restarts"]
        lines.append(
            f"| {s['id']} · {_cell(s['title'])} | {RESULT_LABEL[s['result']]} | "
            f"{duration(s.get('active_s', s['wall_s']))} | {duration(s['model_s'])} | {s['calls']} | "
            f"{usd(s['cost_usd'])}"
            + (f" (parecer {usd(s['review_usd'])})" if s.get("review_usd") else "")
            + _plan_cell(s.get("cost_split"))
            + f" | {tries}"
            + (f" (+{s['escalations']} subida)" if s["escalations"] else "")
            + f" | {sum(s['blocks'].values())} | {task_text} |"
        )
    lines.append("")

    un = report["unplanned"]
    lines += ["## O que não estava previsto", ""]
    said = False
    for j in un["joined"]:
        lines.append(f"- {j['id']} · {j['title']} entrou no meio do sprint ({j['how']}).")
        said = True
    if un["tasks_added"] is None:
        lines.append(f"- Tarefas acrescentadas depois do plano: {NOT_MEASURED} neste sprint.")
    else:
        for origin, n in sorted(un["tasks_added"].items()):
            lines.append(
                f"- {n} tarefa(s) acrescentada(s) depois do plano: {ORIGIN_LABEL.get(origin, origin)}."
            )
            said = True
    for key, label in (
        ("extra_review_rounds", "rodada(s) extra(s) de revisão do Inspector"),
        ("spec_rejections", "especificação(ões) devolvida(s) pelo Product Owner"),
        ("replans", "replanejamento(s)"),
        ("restarts", "história(s) recomeçada(s) do zero"),
    ):
        if un[key]:
            lines.append(f"- {un[key]} {label}.")
            said = True
    if not said and un["tasks_added"] is not None:
        lines.append("- Nada: o sprint andou como foi planejado.")
    lines.append("")

    later = report["later"]
    lines += ["## O que ficou para depois", ""]
    if later["withdrawn"]:
        lines.append(
            "- Devolvidas ao backlog: "
            + ", ".join(f"{w['id']} · {w['title']}" for w in later["withdrawn"])
            + "."
        )
    for r in later.get("retired") or []:
        lines.append(
            f"- {r['id']} · {r['title']}: aposentada"
            + (f" ({r['reason']})" if r["reason"] else "")
            + "."
        )
    if later["cards"]:
        by_origin = Counter(c["origin"] for c in later["cards"])
        lines.append(
            f"- {len(later['cards'])} card(s) novo(s) no backlog durante o sprint: "
            + ", ".join(f"{n} {ORIGIN_STORY.get(o, o)}" for o, n in by_origin.most_common())
            + "."
        )
    if later["findings"]:
        from loompa.agents.kaizen import KIND_LABEL

        lines.append(
            "- Achados do Kaizen: "
            + ", ".join(
                f"{n} {KIND_LABEL.get(k, k).lower()}"
                for k, n in Counter(later["findings"]).most_common()
            )
            + "."
        )
    if later["duplicates"]:
        lines.append(
            f"- {later['duplicates']} achado(s) repetido(s) apontado(s) para cards que já existiam."
        )
    if not (later["withdrawn"] or later["cards"] or later["findings"]):
        lines.append("- Nada novo entrou no backlog.")
    lines.append("")
    caught = report.get("tests_caught")
    if caught:
        lines += ["## Qualidade dos testes", ""]
        if caught["planted"]:
            lines.append(
                f"- Os testes pegaram {caught['caught']} de {caught['planted']} defeitos "
                "plantados de propósito no fechamento."
            )
        else:
            why = SAMPLE_SKIPPED.get(caught["skipped"], "a medição não rodou")
            lines.append(f"- Defeitos plantados: não medido, porque {why}.")
        lines.append("")
    docs = report.get("documents") or {}
    if docs.get("proposed") or docs.get("cards_avoided"):
        lines += ["## Documentos do produto", ""]
        lines.append(
            f"- {_n(docs['applied'], 'edição aplicada', 'edições aplicadas')} na hora, de "
            f"{_n(docs['proposed'], 'proposta', 'propostas')}"
            + (
                f"; {_n(docs['decisions'], 'decisão registrada', 'decisões registradas')}"
                if docs["decisions"]
                else ""
            )
            + "."
        )
        if docs["impact"]:
            lines.append(
                f"- A checagem de impacto sugeriu {_n(docs['impact'], 'mudança', 'mudanças')} a mais."
            )
        if docs["cards_avoided"]:
            lines.append(
                "- "
                + _n(
                    docs["cards_avoided"],
                    "card de documentação evitado",
                    "cards de documentação evitados",
                )
                + ": o pedido virou edição na conversa."
            )
        lines.append("")
    if not report["measured"]["traced"]:
        lines += [
            "_Este sprint rodou antes do rastro da fábrica: a origem e o tempo das tarefas, as "
            "respostas cortadas e o custo informado pelo provedor aparecem como “não medido”._",
            "",
        ]
    factory = report.get("factory") or []
    if factory:  # the factory's own findings of this sprint (8.3): the Fábrica tab has the rest
        lines += ["## Achados da fábrica neste sprint", ""]
        lines += [
            f"- [{f['severity']}] {f['title']}" + (" (novo)" if f.get("new") else "")
            for f in factory
        ]
        lines += ["", "Detalhes e evidências na aba Fábrica do painel.", ""]
    return pt_money("\n".join(lines))  # "US$ 1,61" in pt-BR (finding 89)


def _cell(text: str) -> str:
    return text.replace("|", "/")[:70]


def _day(iso: str | None) -> str:
    if not iso:
        return "—"
    return _ts(iso).astimezone().strftime("%d/%m %H:%M")  # the founder's clock, as the panel


# ------------------------------------------------------------------------- summary


def summary_facts(report: dict[str, Any]) -> str:
    """The report as the Master reads it to write the executive summary (English headings)."""
    t, sp = report["totals"], report["sprint"]
    lines = [
        f"## Sprint {sp['id']} ({sp['status']})",
        f"Goal: {sp['goal'] or '(none)'}",
        f"Stories: {t['stories']} ({t['planned']} planned, {t['joined']} joined mid-sprint); "
        f"delivered {t['delivered']}"
        + (
            f", split into an epic whose parts are counted instead {t['split']}"
            if t.get("split")
            else ""
        )
        + f", cancelled {t['cancelled']}, back to backlog "
        f"{t['withdrawn']}, waiting for the founder's answer {t['waiting']}, still in progress "
        f"{t['working']}"
        + (
            f"; retired on purpose (covered by delivered work or obsolete, NOT missing work) "
            f"{t['retired']}"
            if t.get("retired")
            else ""
        )
        + (
            f"; closed with nothing to deliver because what they asked already held, NOT missing "
            f"work {t['resolved']}"
            if t.get("resolved")
            else ""
        )
        + ".",
        f"Duration: {duration(t['duration_s'])}"
        + (
            f", of which the computer was asleep {duration(t['asleep_s'])} (active "
            f"{duration(t['active_s'])})"
            if t.get("asleep_s")
            else ""
        )
        + (
            f", of which the founder held the line paused {duration(t['paused_s'])} (active "
            f"{duration(t['active_s'])})"
            if t.get("paused_s")
            else ""
        )
        + f". Cost of the stories: {usd(t['cost_usd'])} paid per call"
        + _plan_english(t.get("cost_split"))
        + (f" ({usd(t['cost_per_delivered_usd'])} per delivered story)" if t["delivered"] else "")
        # "Founder waiting time" read as the time the founder waited, and summaries said so
        # ("você esperou 1 minuto por nossas respostas", 14.3)
        + f". Time the stories waited for the founder's answers: "
        f"{duration(t['founder_wait_s'])}.",
        f"Rework: {t['rework']} (retries {t['retries']}, re-plans {t['replans']}, restarts "
        f"{t['restarts']}, changes the founder asked {t['changes_asked']}). Escalations to a "
        f"stronger model: {t['escalations']}. Blocks: {t['blocks']}.",
    ]
    if mix := report.get("mix"):
        lines.append(
            "Effort mix (stories): product epics "
            f"{mix['epic']['stories']}, outside any epic (bugs, upkeep, small improvements) "
            f"{mix['outside']['stories']}, no epic decision {mix['undecided']['stories']}."
        )
    prev = report.get("previous")
    if prev:
        p = prev["totals"]
        lines.append(
            f"Previous sprint {prev['id']}: delivered {p['delivered']} of {p['stories']}, "
            f"duration {duration(p['duration_s'])}, cost {usd(p['cost_usd'])}"
            + (
                f" ({usd(p['cost_per_delivered_usd'])} per delivered story)"
                if p["delivered"]
                else ""
            )
            + f", rework {p['rework']}."
        )
    if ln := t.get("lines"):
        lines.append(
            f"Lines changed by the delivered stories: product +{ln['product_added']}/"
            f"-{ln['product_removed']}, tests +{ln['tests_added']}/-{ln['tests_removed']}."
        )
    lines.append(
        "Whether the goal was met is NOT measured: say what was delivered, never that the goal "
        "was reached or met."
    )
    lines.append("## Stories (time is the story's own working time; waits listed apart)")
    for s in report["stories"]:
        waits = [
            f"waited for other stories {duration(s['dependency_wait_s'])}"
            if s.get("dependency_wait_s")
            else "",
            f"computer asleep {duration(s['asleep_s'])}" if s.get("asleep_s") else "",
            f"line paused {duration(s['paused_s'])}" if s.get("paused_s") else "",
            f"waited for the founder {duration(s['founder_wait_s'])}"
            if s.get("founder_wait_s")
            else "",
        ]
        lines.append(
            f'- {s["id"]} "{s["title"]}": {s["result"]}, '
            f"working time {duration(s.get('active_s', s['wall_s']))}"
            + "".join(f", {w}" for w in waits if w)
            + ", "
            f"{usd(s['cost_usd'])}{_plan_english(s.get('cost_split'))}, retries {s['retries']}, "
            f"blocks {sum(s['blocks'].values())}"
            + ("" if s["planned"] else f", joined mid-sprint ({s['joined_how']})")
        )
    if report["stories"]:
        # measured here, so the summary does not pick them: SP-021's said the costliest was a
        # US$ 0.57 story "restarted as" another, while SF-021 cost US$ 1.21 (ADR-0063 §10)
        # paid per call plus each plan's share of its price: a sprint run on a plan costs US$ 0
        # per call, and its dearest story is the one that took most of the month (ADR-0088)
        top = max(report["stories"], key=_weight)
        long = max(report["stories"], key=lambda s: s.get("active_s", s["wall_s"]))
        lines.append(
            f'Most expensive story: {top["id"]} ({usd(top["cost_usd"])}'
            f'{_plan_english(top.get("cost_split"))}). Longest working time: '
            f'{long["id"]} ({duration(long.get("active_s", long["wall_s"]))}). A title that cites '
            "another story's id does not make one a restart of the other: restarts are only the "
            "ones counted under rework."
        )
    later = report["later"]
    lines.append(
        f"## Left for later\nNew backlog cards: {len(later['cards'])}; Kaizen findings: "
        f"{sum(later['findings'].values())}; back to backlog: {len(later['withdrawn'])}."
        + "".join(
            f'\nRetired (not missing work): {r["id"]} "{r["title"]}"'
            + (f": {r['reason']}" if r["reason"] else "")
            for r in later.get("retired") or []
        )
    )
    return "\n".join(lines)


# What a summary may not deny when the numbers say it happened (SP-010, 06/10: "nenhum retrabalho
# nem espera pelo fundador" over 1h32 of founder wait). A negation word, at most three words, then
# the thing; checked in code because the model had the number in front of it and still wrote it.
_NEGATION = r"\b(?:nenhum|nenhuma|sem|zero|nem|não houve|não teve)\s+(?:[\w,]+\s+){0,3}?"
_DENIALS: tuple[tuple[str, str], ...] = (
    ("founder_wait_s", r"(?:espera|esperas|aguard\w*)"),
    ("blocks", r"(?:bloqueio\w*|travament\w*)"),
    ("rework", r"(?:retrabalho\w*)"),
    ("escalations", r"(?:escalad\w*|escalonament\w*|subidas?)"),
    ("cancelled", r"(?:cancelad\w*|cancelament\w*)"),
)


# "a meta foi atingida", "cumprimos a meta", "goal reached": the report does not measure it, and
# tamagotchi S-017's summary said it over a suite that grew 594 lines in a sprint meant to slim it.
_GOAL_CLAIM = re.compile(
    r"\b(?:meta|objetivo|goal)\b[^.]{0,40}\b(?:atingid\w*|alcançad\w*|cumprid\w*|batid\w*"
    r"|reached|met|achieved)\b"
    r"|\b(?:atingi\w*|alcançam\w*|alcançou|cumpri\w*|bateu|batemos|reached|met|achieved)\b"
    r"[^.]{0,20}\b(?:a\s+)?(?:meta|objetivo|goal)\b",
    re.I,
)


def claims_goal(text: str) -> bool:
    """The summary says the goal was reached, which no number in the report shows."""
    return bool(_GOAL_CLAIM.search(text or ""))


def denies_facts(report: dict[str, Any], text: str) -> list[str]:
    """The measures `text` says did not happen while the report counts them."""
    totals = report.get("totals") or {}
    return [
        key
        for key, word in _DENIALS
        if (totals.get(key) or 0) > 0 and re.search(_NEGATION + word + r"\b", text, re.I)
    ]


def fallback_summary(report: dict[str, Any]) -> str:
    """The executive summary written in code, when no model is available (dry-run) or the one
    it wrote did not pass the audit."""
    t = report["totals"]
    said = [
        f"O {report['sprint']['id']} entregou {t['delivered']} de {t['stories']} histórias"
        + (f" em {duration(t['duration_s'])}" if t["duration_s"] else "")
        + (f", a {usd(t['cost_per_delivered_usd'])} por entrega" if t["delivered"] else "")
        + "."
    ]
    if t.get("asleep_s") and t["asleep_s"] >= 0.1 * (t["duration_s"] or 1):
        said.append(
            f"O computador ficou dormindo {duration(t['asleep_s'])} desse tempo; ativo, foram "
            f"{duration(t['active_s'])}."
        )
    if report["sprint"]["goal"]:
        said.append(f"Meta: {report['sprint']['goal'].strip().rstrip('.')}.")
    if t["joined"]:
        one = t["joined"] == 1
        said.append(
            f"{t['joined']} {'história entrou' if one else 'histórias entraram'} no meio do sprint."
        )
    if t["rework"]:
        said.append(
            f"Houve {t['rework']} {'retrabalho' if t['rework'] == 1 else 'retrabalhos'}"
            + (f", {t['escalations']} com o modelo mais forte" if t["escalations"] else "")
            + "."
        )
    if t["founder_wait_s"]:
        said.append(f"Somadas, as histórias esperaram por você {duration(t['founder_wait_s'])}.")
    prev = report.get("previous")
    if prev and t["delivered"] and prev["totals"].get("cost_per_delivered_usd"):
        before = prev["totals"]["cost_per_delivered_usd"]
        now = t["cost_per_delivered_usd"]
        said.append(
            f"Cada entrega custou {'menos' if now < before else 'mais'} que no {prev['id']} "
            f"({usd(now)} contra {usd(before)})."
        )
    return " ".join(said)


# ---------------------------------------------------------------------------- files


def report_paths(reports_dir: Path, sprint_id: str) -> tuple[Path, Path]:
    return reports_dir / f"{sprint_id}.md", reports_dir / f"{sprint_id}.json"


def save(reports_dir: Path, report: dict[str, Any], summary: str) -> Path:
    """Write the report as markdown and JSON. The folder keeps itself out of the product's
    repository: the report is about the factory's work (cost, time), not part of the product."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    ignore = reports_dir / ".gitignore"
    if not ignore.exists():
        ignore.write_text(
            "# Loompa sprint reports: the factory's own records, never committed\n*\n"
        )
    md, js = report_paths(reports_dir, report["sprint"]["id"])
    summary = pt_money(summary)
    md.write_text(render_markdown(report, summary), encoding="utf-8")
    js.write_text(
        json.dumps({**report, "summary": summary}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return md


def load(reports_dir: Path, sprint_id: str) -> dict[str, Any] | None:
    _, js = report_paths(reports_dir, sprint_id)
    if not js.is_file():
        return None
    try:
        return json.loads(js.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _retire_reason(events: list[dict[str, Any]], sid: str) -> str:
    """Why the meeting retired a story (`backlog.retired`), for the report."""
    for e in reversed(events):
        if e["type"] == "backlog.retired" and e.get("story_id") == sid:
            return str((e.get("payload") or {}).get("reason") or "")[:200]
    return ""
