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
