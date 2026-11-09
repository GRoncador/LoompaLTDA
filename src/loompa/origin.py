"""The request a card came from, kept as it was said and shown to every stage that judges it.

A card's description is the Product Owner's reading of a request, and the reviews called that
reading "the founder's request". tamagotchi SF-010 (14/10): the founder asked to build the
screens approved in SF-003; the card's text grew a new persistence lock nobody asked for, and
each later stage checked against the card, not the request. The words the card came from are
recorded once, when it is filed, never rewritten, and each stage that writes or judges the story
(spec, its review, the plan review, the Inspector) checks its work against them. A request older
than `STALE_DAYS` comes with a warning: the product moved since it was written.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from loompa import cuts
from loompa.store import now_iso

REQUEST_KEY = "request"  # state.extra: {"text", "source", "ref", "at"}
TRIAGE_KEY = "po_triage"  # backlog.TRIAGE_KEY (imported there from here would loop)
STALE_DAYS = 14
_LABEL = {
    "founder": "the founder's words",
    "brainstorm": "the ideas the founder approved in a brainstorm for this card; the other "
    "cards and the direction listed with them are context, not this card's scope",
    "kaizen": "the finding that raised it",
}


# The brainstorm writes the other cards' titles and the whole direction under the card's own
# scope (product_owner.scoped_request); ids cited there are not this card's.
_NOT_THIS_CARD = (
    "\nOther cards of the same brainstorm",
    "\nThe whole brainstorm's direction",
    "\nOther cards of the same talk",
)


def own_request_text(extra: dict[str, Any]) -> str:
    """The founder's request for this card only, without the brainstorm's context about the
    other cards (tamagotchi SX-002, 16/10: an id in that context gave it SX-001's screens)."""
    text = str((extra.get(REQUEST_KEY) or {}).get("text") or "")
    for marker in _NOT_THIS_CARD:
        text = text.split(marker, 1)[0]
    return text


def request_record(text: str, source: str, ref: str = "") -> dict[str, str]:
    return {"text": cuts.cut(text.strip(), 64_000), "source": source, "ref": ref, "at": now_iso()}


def ensure_request(extra: dict[str, Any], *, text: str, source: str) -> None:
    """Record the request a new card comes from, unless its creator already did. A founder's
    card keeps their own words (the triage's `original`), not the Product Owner's rewrite."""
    if extra.get(REQUEST_KEY):
        return
    original = str((extra.get(TRIAGE_KEY) or {}).get("original") or "").strip()
    extra[REQUEST_KEY] = request_record(original or text, source)


def _days_since(iso: str, now: datetime | None = None) -> int:
    try:
        then = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return 0
    then = then if then.tzinfo else then.replace(tzinfo=UTC)
    return max(0, ((now or datetime.now(UTC)) - then).days)


REQUEST_ROOM = 16_000  # the founder's request a reader gets whole (stored up to 64k)


def request_block(extra: dict[str, Any], heading: str = "##", now: datetime | None = None) -> str:
    """The original request as a section for a model, with what to do with it; "" for a card
    filed before requests were recorded."""
    req = extra.get(REQUEST_KEY) or {}
    text = cuts.cut(str(req.get("text") or "").strip(), REQUEST_ROOM, what="the request")
    if not text:
        return ""
    label = _LABEL.get(str(req.get("source") or ""), "what the card was filed from")
    day = str(req.get("at") or "")[:10]
    ref = f", {req['ref']}" if req.get("ref") else ""
    age = _days_since(str(req.get("at") or ""), now)
    stale = (
        f"\nThis request is {age} days old: the product changed since. Check what was delivered "
        "after it (the code, the delivered stories) before relying on any detail it names."
        if age >= STALE_DAYS
        else ""
    )
    return (
        f"{heading} The original request ({label}, {day}{ref}; never rewritten)\n{text}\n"
        f"{stale}\n"
        "Check the work against it, not only against the card's text: name what it asks that is "
        "missing, and what goes beyond it (scope nobody asked for). An assumption the code can "
        "confirm, confirm there; one only the founder can settle is one question, not a guess.\n\n"
    )
