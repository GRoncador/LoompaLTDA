"""No silent cut (founder's rule, 09/11): a text an agent gets shorter than it is says so, and the
agent can read the whole of it.

Every place that fits a text into a prompt calls `cut`. When the text fits it comes back as it
is. When it does not, it is cut at a line, a mark says how much was left out, and the whole text
is kept under an id the mark names: `read_document("cut-…")` returns it, a window at a time, to
any agent (a tool of every toolbox, and of a one-shot call whose prompt carries a mark).

Before this, each place had its own slice and most said nothing: the Worker's checklist was cut
at 2000 characters in 31 of 35 tamagotchi stories, its reads at 12k in the middle of a line, the
constitution's rules in the middle of a sentence for six roles (audit of 09/11).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

TOOL = "read_document"
READ_CHARS = 32_000  # one `read_document` window
SHORT = 400  # a cut this small gets an inline mark, not a line of its own
_MEMO: dict[str, str] = {}  # id -> text, this process
_MEMO_MAX = 2000
_ID = re.compile(r"cut-[0-9a-f]{12}")

SPEC = {
    "name": TOOL,
    "description": (
        "Read what was left out of a text that reached you cut. Each cut's mark gives the call "
        "for exactly the part you do not have (`id`, `start` and `end`, character offsets): pass "
        "them as given, so you never read again what is already above. Returns up to 32k "
        "characters at a time and says where to go on."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "The id in the cut's mark, e.g. cut-1a2b3c4d5e6f"},
            "start": {"type": "integer", "default": 0},
            "end": {"type": "integer", "description": "Where to stop (default: the end)"},
        },
        "required": ["id"],
    },
}
# said to a one-shot call that got a cut text and the tool to read it
HINT = (
    "\n\nSome material below was cut to fit, and each cut is marked with an id. If a part left "
    f"out matters for your answer, read it with `{TOOL}` before answering; otherwise answer from "
    "what you have.\n"
)


def _dir() -> Path:
    from loompa.config.secrets import hub_home

    return hub_home() / "cuts"


def keep(text: str) -> str:
    """Keep `text` whole and return its id (the same text, the same id)."""
    doc = "cut-" + hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]
    if doc not in _MEMO:
        if len(_MEMO) >= _MEMO_MAX:
            _MEMO.pop(next(iter(_MEMO)))
        _MEMO[doc] = text
        try:
            path = _dir() / f"{doc}.txt"
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        except OSError:  # the memo still serves this process
            pass
    return doc


def whole(doc: str) -> str | None:
    """The text kept under `doc`, or None."""
    if not _ID.fullmatch(doc or ""):
        return None
    if doc in _MEMO:
        return _MEMO[doc]
    try:
        return (_dir() / f"{doc}.txt").read_text(encoding="utf-8")
    except OSError:
        return None


def call(doc: str, start: int = 0, end: int | None = None) -> str:
    """The `read_document` call for one part of a kept text, as a mark writes it."""
    args = f'"{doc}"' + (f", start={start}" if start else "") + (f", end={end}" if end else "")
    return f"{TOOL}({args})"


def read(doc: str, start: int = 0, end: int | None = None) -> str:
    """`read_document`: the part `start`-`end` of a kept text, 32k at a time, saying where to go
    on (itself never silent). The marks give the part that was left out, so nothing already in
    the prompt is read again."""
    text = whole(str(doc or "").strip())
    if text is None:
        return f"error: no document {doc!r}; pass the id exactly as its cut's mark gives it"
    stop = len(text) if end is None or int(end or 0) <= 0 else min(len(text), int(end))
    start = max(0, min(int(start or 0), stop))
    upto = min(stop, start + READ_CHARS)
    if upto < stop:  # end at a line, so the next window starts on one
        nl = text.rfind("\n", start, upto)
        upto = nl + 1 if nl > start + READ_CHARS // 2 else upto
    more = (
        f"\n[… {stop - upto:,} more characters of this part; go on with "
        f"{call(doc, upto, end if stop < len(text) else None)}]"
        if upto < stop
        else ""
    )
    return f"[{doc}: characters {start:,}-{upto:,} of {len(text):,}]\n{text[start:upto]}{more}"


def mark(left: int, doc: str, what: str = "", *, start: int = 0, end: int | None = None) -> str:
    """The mark of a cut: how much was left out and the call that reads exactly that part."""
    of = f" of {what}" if what else ""
    return f"[… {left:,} more characters{of} cut here; read them with {call(doc, start, end)}]"


def cut(text: str, limit: int, *, what: str = "", tail: bool = False) -> str:
    """`text` within `limit` characters, cut at a line and marked, or `text` itself when it fits.
    `tail` keeps the end (a log, a test run's last lines) and marks the start."""
    text = text or ""
    if limit <= 0 or len(text) <= limit:
        return text
    doc = keep(text)
    if tail:
        kept = text[-limit:]
        nl = kept.find("\n")
        if 0 <= nl < len(kept) // 2:
            kept = kept[nl + 1 :]
        of = f" of {what}" if what else ""
        missing = len(text) - len(kept)
        return (
            f"[… the first {missing:,} characters{of} cut here; read them with "
            f"{call(doc, 0, missing)}]\n{kept}"
        )
    kept = text[:limit]
    nl = kept.rfind("\n")
    if nl > limit // 2:
        kept = kept[:nl]
    sep = " " if limit <= SHORT else "\n"
    return f"{kept.rstrip()}{sep}{mark(len(text) - len(kept), doc, what, start=len(kept))}"


def clip(text: str, limit: int) -> str:
    """A short quote of something the reader can open where the message points (a file's line,
    a criterion, a task): marked with "…" when it is longer, never cut silently."""
    text = text or ""
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def cut_list(items: list, limit: int, *, what: str = "items") -> list:
    """The first `limit` of `items`, with a last entry saying how many more there are."""
    if len(items) <= limit:
        return list(items)
    return [*items[:limit], f"… and {len(items) - limit} more {what}"]


def cited(text: str) -> bool:
    """Whether `text` carries a cut's mark (so a one-shot call gets the tool to read it)."""
    return f"{TOOL}(\"cut-" in (text or "")
