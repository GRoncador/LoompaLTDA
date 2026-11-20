"""A reviewer remembers what it sent back (founder, 20/11, app-batucada SF-004).

Every review step (spec, compliance, plan, research, document, the design's own look, the
Inspector's judge) read its material as if for the first time. On the rewrite it did not know what
it had asked for, so it did not check that, and raised a fresh set of points instead: SF-004's spec
came back with 2 missing points, then with 4 others, one of them about a passage the first round
had called well put. A review that moves its target each round never converges, and every round
is a rewrite plus a review (six minutes each there).

`remember` keeps the points a review sent back, per step; `previous_review` gives them to the next
review of the same step with the rule that settles a rewrite; `forget` drops them when the step
passes or starts over from nothing.
"""

from __future__ import annotations

from typing import Any

KEY = "review_memory"

RULE = (
    "This is the rewrite of what you sent back. First check each point above: is it fixed? A point "
    "still open is a reason to send it back again. Raise a new point only when the rewrite "
    "introduced it, or when without it the work cannot be done or would ship a defect; anything "
    "else you notice now and could have raised on the earlier version goes in the notes, not in "
    "the lists that send it back. Do not reverse a judgement you made on a passage that did not "
    "change. Why: a review that finds a different set of points each round never converges, and "
    "each round costs a rewrite and another review."
)


def remember(state: Any, step: str, points: str) -> None:
    text = str(points or "").strip()
    if not text:
        return
    memory = state.extra.setdefault(KEY, {})
    entry = memory.get(step) or {}
    memory[step] = {**entry, "round": int(entry.get("round") or 0) + 1, "points": text}


def settled(state: Any, step: str, lines: list[str]) -> None:
    """Points of the last review answered since from the founder's recorded decisions or a
    technical default: the next review must not raise them again. SF-004 (20/11): the gap "no ar"
    was settled from the founder's own answer, the next review raised it again and it went to the
    founder as a question."""
    if not lines:
        return
    memory = state.extra.setdefault(KEY, {})
    entry = memory.setdefault(step, {"round": 0, "points": ""})
    entry["settled"] = list(dict.fromkeys([*(entry.get("settled") or []), *lines]))


def forget(state: Any, *steps: str) -> None:
    memory = state.extra.get(KEY)
    if not isinstance(memory, dict):
        return
    for step in steps or tuple(memory):
        memory.pop(step, None)
    if not memory:
        state.extra.pop(KEY, None)


def previous_review(state: Any, step: str, what: str) -> str:
    """The block for the next review of `step`, or "" on a first review. Whole, never cut: it is
    the reviewer's own text, and a point left out would be raised again as new."""
    entry = (state.extra.get(KEY) or {}).get(step)
    if not isinstance(entry, dict):
        return ""
    out = ""
    if entry.get("points"):
        out += (
            f"## Your previous review of this {what} (round {entry['round']}; data, your own words)\n"
            f"{entry['points']}\n\n{RULE}\n\n"
        )
    if entry.get("settled"):
        out += (
            "## Points already settled (answered from the founder's recorded decisions or a "
            "technical default; they stand)\n"
            + "\n".join(f"- {s}" for s in entry["settled"])
            + "\n\nDo not raise a settled point again, in any wording, and do not ask the founder "
            "about it: the answer is the founder's own. Check only that the rewrite follows it. "
            "Why: raised again, a point already answered went back to the founder as a question.\n\n"
        )
    return out
