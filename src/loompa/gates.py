"""How often each automatic check is right, and the checks that lost the right to refuse.

The spec and plan checks read prose with patterns, and in tamagotchi SP-019 (15/10) the spec check
fired seven times and was right none: a capital "A" read as the article, test files read as names
that had gone, test data read as product names. Each false alarm cost a rewrite round. So a check
that reads prose refuses once and lets the writer keep the text with a reason; whether the writer
fixed or kept each problem is recorded (`gate.outcome`), and a rule whose problems are mostly kept
stops refusing (it still shows as a note) until it is fixed. Checks on facts (a file that does
not exist, a test file too many, a factory record) are not rules of this kind.
"""

from __future__ import annotations

import re
from typing import Any

OUTCOME = "gate.outcome"
# a rule refuses until this many of its alarms were seen and more than this share were kept
DEMOTE_AFTER = 4
DEMOTE_SHARE = 0.5

_SPEC_RULES = (
    ("cut", re.compile(r"^(?:text|sentence) cut off")),
    ("edge_uncovered", re.compile(r"^edge case with no criterion")),
    ("stale_name", re.compile(r"^criterion \d+ cites")),
    ("off_palette", re.compile(r"^criterion \d+ fixes the colour")),
    ("records", re.compile(r"^criterion \d+ asks for a factory record")),
    ("library", re.compile(r"^library `")),
)
_PLAN_RULES = (
    ("missing_file", re.compile(r"which is not in the repository")),
    ("test_files", re.compile(r"new test files")),
    ("untested_criterion", re.compile(r"^acceptance criterion \d+ (?:has no test|is traced)")),
    ("no_file", re.compile(r"names no file")),
    ("reuse", re.compile(r"^reuse:")),
    ("records", re.compile(r"factory's records|\.loompa/")),
    ("long_test_file", re.compile(r"adds tests to .* already")),
    ("registry", re.compile(r"lists its siblings")),
    ("closed_set", re.compile(r"pins the whole list")),
)
# rules that read prose, and so may be demoted; the rest check facts
PROSE_RULES = {"cut", "edge_uncovered", "stale_name", "library", "missing_file", "reuse"}


def rule_of(gate: str, problem: str) -> str:
    for rule, pattern in _SPEC_RULES if gate == "spec" else _PLAN_RULES:
        if pattern.search(problem):
            return rule
    return "other"


def record_outcomes(
    ctx: Any, story_id: str, gate: str, before: list[str], after: list[str]
) -> None:
    """One `gate.outcome` per problem of the round that refused: fixed (gone from the next
    version) or kept (still there: the writer disagreed, or could not see how)."""
    still = set(after)
    for problem in before:
        ctx.emit(
            OUTCOME,
            story_id=story_id,
            gate=gate,
            rule=rule_of(gate, problem),
            kept=problem in still,
        )


def precision(store: Any, factory: str) -> dict[tuple[str, str], dict[str, int]]:
    """(gate, rule) -> {"fired": n, "kept": k} over the factory's recorded outcomes."""
    out: dict[tuple[str, str], dict[str, int]] = {}
    for e in store.events_of_type(factory, OUTCOME):
        p = e["payload"]
        row = out.setdefault((p.get("gate", ""), p.get("rule", "")), {"fired": 0, "kept": 0})
        row["fired"] += 1
        row["kept"] += 1 if p.get("kept") else 0
    return out


def demoted(store: Any, factory: str, gate: str) -> set[str]:
    """The prose rules of `gate` whose alarms were mostly kept: they no longer refuse."""
    return {
        rule
        for (g, rule), row in precision(store, factory).items()
        if g == gate
        and rule in PROSE_RULES
        and row["fired"] >= DEMOTE_AFTER
        and row["kept"] / row["fired"] > DEMOTE_SHARE
    }


def split(store: Any, factory: str, gate: str, problems: list[str]) -> tuple[list[str], list[str]]:
    """(problems that refuse, problems shown as notes only)."""
    try:
        off = demoted(store, factory, gate)
    except Exception:  # noqa: BLE001 - the bookkeeping never stops a gate
        off = set()
    refuse = [p for p in problems if rule_of(gate, p) not in off]
    return refuse, [p for p in problems if p not in refuse]


CONTEST = (
    " If one of these is wrong (the name exists, the sentence is whole, the value is test data), "
    "keep that part as it is and say why in one line of the notes: the check does not run again "
    "on it, and whether it was right is recorded."
)
