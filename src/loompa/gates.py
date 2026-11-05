"""How often each automatic check is right, and the checks that lost the right to refuse.

The spec and plan checks read prose with patterns, and in tamagotchi SP-019 (15/10) the spec check
fired seven times and was right none: a capital "A" read as the article, test files read as names
that had gone, test data read as product names. Each false alarm cost a rewrite round. So a check
that reads prose refuses once and lets the writer keep the text with a reason; whether the writer
fixed or kept each problem is recorded (`gate.outcome`), and a rule whose problems are mostly kept
stops refusing (it still shows as a note) until it is fixed. Checks on facts (a file that does
not exist, a test file too many, a factory record) are not rules of this kind.

What counts (ADR-0064 §4, tamagotchi SP-022): the `reuse` rule was demoted on four kept alarms,
all from SF-022 planning on a two-day-old tree, where the tree was wrong and not the rule; and
`registry` looked perfect (60 fired, 0 kept) because it is obeyed even when it errs. So:
- each (story, problem) counts once, its last outcome standing, and a rule is demoted only with
  alarms from `DEMOTE_STORIES` different stories;
- a task a rule made the plan add that ends unfinished or blocked records `stalled`, which
  counts as an error although the alarm was obeyed;
- the founder can put a demoted rule back (`gate.restored`): only outcomes after it count.
"""

from __future__ import annotations

import re
from typing import Any

OUTCOME = "gate.outcome"
RESTORED = "gate.restored"
# a rule refuses until this many of its alarms were seen, from this many stories, and more than
# this share were wrong (kept, or obeyed into a task that stalled)
DEMOTE_AFTER = 4
DEMOTE_STORIES = 3
DEMOTE_SHARE = 0.5
BORN_KEY = "gate_tasks"  # state.extra: the plan problems fixed, for their tasks' outcome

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
    ("test_ceiling", re.compile(r"tests planned: a (?:SIMPLE|small) story")),
    ("whole_page", re.compile(r"compares the whole page")),
)
# rules that read prose, and so may be demoted; the rest check facts
PROSE_RULES = {
    "cut", "edge_uncovered", "stale_name", "library", "missing_file", "reuse", "whole_page",
}  # fmt: skip
# rules that guess from the text of the tests which ones a change will break: demoted on the same
# evidence, an alarm counted wrong when the story never touched the test it named (`record_unneeded`)
GUESS_RULES = {"closed_set", "registry"}


def rule_of(gate: str, problem: str) -> str:
    for rule, pattern in _SPEC_RULES if gate == "spec" else _PLAN_RULES:
        if pattern.search(problem):
            return rule
    return "other"


def record_outcomes(
    ctx: Any, story_id: str, gate: str, before: list[str], after: list[str]
) -> list[str]:
    """One `gate.outcome` per problem of the round that refused: fixed (gone from the next
    version) or kept (still there: the writer disagreed, or could not see how). Returns the
    fixed ones."""
    still = set(after)
    for problem in before:
        ctx.emit(
            OUTCOME,
            story_id=story_id,
            gate=gate,
            rule=rule_of(gate, problem),
            kept=problem in still,
            problem=problem[:300],
        )
    return [p for p in before if p not in still]


_PATH = re.compile(r"(?<![\w/.-])(?:[\w.-]+/)*[\w.-]+\.[a-z]{1,5}\b")


def remember_fixed(state: Any, gate: str, fixed: list[str]) -> None:
    """The problems a plan fixed, with the files they name: a task about those files is one the
    rule made the plan add."""
    born = state.extra.setdefault(BORN_KEY, [])
    for problem in fixed:
        paths = sorted(set(_PATH.findall(problem)))
        if paths and not any(b["problem"] == problem[:300] for b in born):
            rule = rule_of(gate, problem)
            born.append({"gate": gate, "rule": rule, "problem": problem[:300], "paths": paths})


def record_stalled(ctx: Any, state: Any, task_text: str) -> None:
    """A task a rule made the plan add ended unfinished or blocked: the alarm was obeyed and was
    still wrong (tamagotchi S-073, SP-022: `registry` sent T2 to add a module to tests that only
    import it, and the Worker searched 30 times)."""
    named = set(_PATH.findall(task_text))
    for b in state.extra.get(BORN_KEY) or []:
        if b.get("stalled") or not named & set(b.get("paths") or []):
            continue
        b["stalled"] = True
        ctx.emit(
            OUTCOME,
            story_id=state.story_id,
            gate=b["gate"],
            rule=b["rule"],
            kept=False,
            stalled=True,
            problem=b["problem"],
        )


def record_unneeded(ctx: Any, state: Any, story_diff: str) -> int:
    """At the end of the story's build: a test a guessing rule (`GUESS_RULES`) had the plan adapt,
    that the story never changed, was not going to break: the alarm was wrong. tamagotchi SF-057
    (SP-040): the plan was made to adapt eight old tests that "pin the whole list of what
    index.html has" for a new `rel` value; none of them broke, the tasks wrote nothing, and one
    looped. Returns how many were recorded."""
    from loompa.hygiene import added_lines, is_test_path

    changed = set(added_lines(story_diff)) | set(re.findall(r"^--- a/(\S+)", story_diff, re.M))
    n = 0
    for b in state.extra.get(BORN_KEY) or []:
        if b.get("rule") not in GUESS_RULES or b.get("stalled") or b.get("unneeded"):
            continue
        tests = [p for p in b.get("paths") or [] if is_test_path(p)]
        if not tests or any(t in changed for t in tests):
            continue
        b["unneeded"] = True
        ctx.emit(
            OUTCOME,
            story_id=state.story_id,
            gate=b["gate"],
            rule=b["rule"],
            kept=False,
            unneeded=True,
            problem=b["problem"],
        )
        n += 1
    return n


def _restored(store: Any, factory: str) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    for e in store.events_of_type(factory, RESTORED):
        p = e["payload"]
        out[(p.get("gate", ""), p.get("rule", ""))] = int(e.get("id") or 0)
    return out


def precision(store: Any, factory: str) -> dict[tuple[str, str], dict[str, int]]:
    """(gate, rule) -> {"fired", "kept", "stories"} over the factory's recorded outcomes since the
    rule was last restored: each (story, problem) once, by its last outcome; `kept` counts the
    wrong alarms (kept, or obeyed into a stalled task)."""
    since = _restored(store, factory)
    last: dict[tuple[str, str], dict[tuple[str, str], bool]] = {}
    for n, e in enumerate(store.events_of_type(factory, OUTCOME)):
        p = e["payload"]
        key = (p.get("gate", ""), p.get("rule", ""))
        at = int(e.get("id") or 0)
        if key in since and at <= since[key]:
            continue
        story = str(e.get("story_id") or p.get("story_id") or "")
        problem = str(p.get("problem") or f"#{at or n}")  # older events: each one counts
        last.setdefault(key, {})[(story, problem)] = bool(
            p.get("kept") or p.get("stalled") or p.get("unneeded")
        )
    return {
        key: {
            "fired": len(seen),
            "kept": sum(seen.values()),
            "stories": len({story for story, _ in seen}),
        }
        for key, seen in last.items()
    }


def demoted(store: Any, factory: str, gate: str) -> set[str]:
    """The prose rules of `gate` whose alarms were mostly wrong, across enough stories: they no
    longer refuse."""
    return {
        rule
        for (g, rule), row in precision(store, factory).items()
        if g == gate
        and rule in PROSE_RULES | GUESS_RULES
        and row["fired"] >= DEMOTE_AFTER
        and row["stories"] >= DEMOTE_STORIES
        and row["kept"] / row["fired"] > DEMOTE_SHARE
    }


def demoted_rules(store: Any, factory: str) -> list[dict[str, Any]]:
    """Every demoted rule with its numbers, for the founder's panel."""
    rows = precision(store, factory)
    return [
        {"gate": gate, "rule": rule, **rows[(gate, rule)]}
        for gate in ("spec", "plan")
        for rule in sorted(demoted(store, factory, gate))
    ]


def restore(ctx: Any, gate: str, rule: str) -> bool:
    """The founder puts a demoted rule back: it refuses again and its count starts over."""
    if rule not in demoted(ctx.store, ctx.slug, gate):
        return False
    ctx.emit(RESTORED, gate=gate, rule=rule)
    return True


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
