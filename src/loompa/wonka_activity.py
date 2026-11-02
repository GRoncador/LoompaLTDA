"""What Wonka is doing, read from the events its readings leave (`wonka.started`, `.finished`,
`.failed`): the panel's bar under the header shows it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from loompa.store import Store

TYPES = ("wonka.started", "wonka.finished", "wonka.failed")
RUNNING_MAX = timedelta(minutes=10)  # a reading older than this died with the process
SESSION_MAX = timedelta(minutes=60)  # a session over the recurrent symptoms reads more code
RECENT = timedelta(hours=1)  # a failure or a result stays in the bar this long


def _at(row: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))


def activity_of(store: Store, slug: str, now: datetime | None = None) -> dict[str, Any]:
    """`{"running": [...], "failed": [...], "finished": [...]}`, one entry per story: its latest
    event decides. Each entry: `story_id`, `at` (ISO time) and, by kind, `why`/`error`/`verdict`."""
    now = now or datetime.now(UTC)
    rows = sorted(
        (r for t in TYPES for r in store.events_of_type(slug, t, limit=200)), key=lambda r: r["id"]
    )
    latest: dict[str, dict[str, Any]] = {}
    for r in rows:
        latest[r.get("story_id") or ""] = r
    out: dict[str, list[dict[str, Any]]] = {"running": [], "failed": [], "finished": []}
    for sid, r in latest.items():
        age = now - _at(r)
        p = r["payload"]
        entry = {"story_id": sid, "at": r["created_at"], "id": r["id"]}
        if not sid:
            # a session over the factory's recurrent symptoms (a sprint's close), not a story's
            entry.update(sprint_id=p.get("sprint_id") or "", symptoms=p.get("symptoms") or [])
        if r["type"] == "wonka.started" and age <= (RUNNING_MAX if sid else SESSION_MAX):
            out["running"].append(
                {
                    **entry,
                    "why": p.get("why", ""),
                    "asked": bool(p.get("asked")),
                    "cost_usd": store.review_cost_since(slug, sid, r["created_at"])
                    if sid
                    else round(
                        store.factory_review_cost(slug) - float(p.get("cost_before") or 0), 6
                    ),
                }
            )
        elif r["type"] == "wonka.failed" and age <= RECENT:
            out["failed"].append({**entry, "error": p.get("error", "")})
        elif r["type"] == "wonka.finished" and age <= RECENT:
            out["finished"].append(
                {**entry, "verdict": p.get("verdict"), "recommend": p.get("recommend")}
            )
    return out


STEP_TYPES = ("tool.call", "llm.call")


def details(store: Store, slug: str, event_id: int) -> dict[str, Any] | None:
    """One reading or session of the bar, opened (plan, Wonka flow §4): what it was given (the
    symptoms, or why the story was read), its steps (each tool and file, each model call), and
    its conclusions once it ended. `live` names the panel's live channel of its calls."""
    started = None
    # the id can be the start itself or the end the bar kept: the start is the latest before it
    for r in reversed(store.events_of_type(slug, "wonka.started", limit=400)):
        if r["id"] <= event_id:
            started = r
            break
    if started is None:
        return None
    sid = started.get("story_id") or ""
    p = started["payload"]
    ends = [
        r
        for t in ("wonka.finished", "wonka.failed")
        for r in store.events_of_type(slug, t, limit=400)
        if r["id"] > started["id"] and (r.get("story_id") or "") == sid
    ]
    end = min(ends, key=lambda r: r["id"]) if ends else None
    until = end["created_at"] if end else datetime.now(UTC).isoformat()
    steps = []
    for e in store.events_between(slug, started["created_at"], until):
        if e["type"] not in STEP_TYPES or e.get("agent") != "Wonka":
            continue
        if (e.get("story_id") or "") != sid:
            continue
        q = e["payload"]
        if e["type"] == "tool.call":
            steps.append(
                {
                    "at": e["created_at"],
                    "kind": "tool",
                    "tool": q.get("tool", ""),
                    "target": q.get("path") or q.get("query") or q.get("command") or "",
                    "ok": bool(q.get("ok", True)),
                }
            )
        else:
            steps.append(
                {
                    "at": e["created_at"],
                    "kind": "call",
                    "model": str(q.get("model") or "").removeprefix("openrouter/"),
                    "tokens": int(q.get("output_tokens") or 0),
                }
            )
    out: dict[str, Any] = {
        "id": started["id"],
        "story_id": sid,
        "sprint_id": p.get("sprint_id") or "",
        "at": started["created_at"],
        "why": p.get("why", ""),
        "symptoms": p.get("symptoms") or [],
        "live": sid or p.get("live") or "",
        "steps": steps,
        "state": "running" if end is None else end["type"].removeprefix("wonka."),
        "ended_at": end["created_at"] if end else None,
        "conclusion": None,
    }
    if end is not None and end["type"] == "wonka.failed":
        out["conclusion"] = {"error": end["payload"].get("error", "")}
    elif end is not None:
        q = end["payload"]
        conclusion = {
            "verdict": q.get("verdict"),
            "summary": q.get("summary", ""),
            "items": q.get("items") or [],
        }
        if sid:  # a story's reading: what it concluded is on its `wonka.read`
            read = [
                r
                for r in store.events_of_type(slug, "wonka.read", limit=400)
                if r.get("story_id") == sid and started["id"] < r["id"] <= end["id"]
            ]
            if read:
                conclusion["reading"] = read[-1]["payload"].get("reading") or {}
        out["conclusion"] = conclusion
    return out
