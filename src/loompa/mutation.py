"""Planted defects (plan 20.18): how many of a few deliberate bugs the product's own tests catch.

At a sprint's close the factory takes a throw-away checkout of the main branch, plants one small
defect at a time in the product code (a comparison flipped, a boolean negated, `and` for `or`,
`+ 1` for `- 1`), runs the product's test command and puts the line back. A defect the tests fail
on is caught; one they pass on survived. The share caught is a measure of the tests, not of the
code: a suite five times the product's size (tamagotchi, 13/10) that catches two defects in five
reads text, not behaviour.

It is a sample, chosen with the sprint id as the seed so a rerun plants the same defects. A base
that is already red, or no test command, measures nothing and says so. Everything is in code: no
model call, and never in the dry-run (it runs the product's real tests).
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from loompa.duplication import SKIP_DIRS
from loompa.hygiene import CODE_SUFFIXES, is_test_path

MAX_FILE_LINES = 4_000  # a generated or minified file is not the product's logic
MIN_TIMEOUT_S = 120
MAX_TIMEOUT_S = 600

# (pattern, replacement): one defect per operator, applied to the first match on the line.
# Bare `<` and `>` are left out: generics, arrows and markup make them noise.
OPERATORS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"!=="), "==="),
    (re.compile(r"==="), "!=="),
    (re.compile(r"(?<![=!<>])==(?!=)"), "!="),
    (re.compile(r"(?<![=!])!=(?!=)"), "=="),
    (re.compile(r"<="), ">"),
    (re.compile(r"(?<![=>-])>="), "<"),
    (re.compile(r"&&"), "||"),
    (re.compile(r"\|\|"), "&&"),
    (re.compile(r"\band\b"), "or"),
    (re.compile(r"\bor\b"), "and"),
    (re.compile(r"\btrue\b"), "false"),
    (re.compile(r"\bfalse\b"), "true"),
    (re.compile(r"\bTrue\b"), "False"),
    (re.compile(r"\bFalse\b"), "True"),
    (re.compile(r"\+ 1\b"), "- 1"),
    (re.compile(r"- 1\b"), "+ 1"),
)
_SKIP_LINE = re.compile(r"^(#|//|/\*|\*|import\b|from\b.*\bimport\b|export\s+\*|\"\"\"|''')")
_REQUIRE = re.compile(r"\brequire\s*\(")


@dataclass(frozen=True)
class Mutant:
    path: str
    line: int  # 1-based
    before: str
    after: str


@dataclass
class Sample:
    planted: int = 0
    caught: int = 0
    survived: list[Mutant] = field(default_factory=list)
    skipped: str = ""  # why nothing was measured: "no_tests", "base_red", "no_candidates"

    def as_payload(self) -> dict[str, Any]:
        return {
            "planted": self.planted,
            "caught": self.caught,
            "survived": [asdict(m) for m in self.survived[:10]],
            "skipped": self.skipped,
        }


def _outside_strings(line: str, pos: int) -> bool:
    """A rough test that `pos` is code, not inside a string literal on the same line."""
    before = line[:pos]
    return all(before.count(q) % 2 == 0 for q in ('"', "'", "`"))


def _product_files(root: Path) -> list[str]:
    out: list[str] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in CODE_SUFFIXES:
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        if is_test_path(rel.as_posix()):
            continue
        out.append(rel.as_posix())
    return out


def candidates(root: Path) -> list[Mutant]:
    """Every defect the operators can plant in the product code under `root`."""
    out: list[Mutant] = []
    for rel in _product_files(root):
        try:
            lines = (root / rel).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        if len(lines) > MAX_FILE_LINES:
            continue
        for n, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped or _SKIP_LINE.match(stripped) or _REQUIRE.search(stripped):
                continue
            for pattern, repl in OPERATORS:
                m = pattern.search(line)
                if m and _outside_strings(line, m.start()):
                    after = line[: m.start()] + repl + line[m.end() :]
                    out.append(Mutant(rel, n, line, after))
                    break
    return out


def choose(pool: list[Mutant], size: int, seed: str) -> list[Mutant]:
    """`size` defects, at most one per file while there are files enough, the same for a seed."""
    rng = random.Random(seed)
    shuffled = pool[:]
    rng.shuffle(shuffled)
    picked: list[Mutant] = []
    files: set[str] = set()
    for m in shuffled:
        if len(picked) >= size:
            break
        if m.path not in files:
            picked.append(m)
            files.add(m.path)
    for m in shuffled:  # fewer files than the sample: a second defect per file
        if len(picked) >= size:
            break
        if m not in picked:
            picked.append(m)
    return picked


def _replace_line(path: Path, number: int, text: str) -> str:
    original = path.read_text(encoding="utf-8")
    lines = original.splitlines(keepends=True)
    ending = lines[number - 1][len(lines[number - 1].rstrip("\r\n")) :]
    lines[number - 1] = text + ending
    path.write_text("".join(lines), encoding="utf-8")
    return original


async def run_sample(
    root: Path, command: str, *, size: int, seed: str, budget_s: int = 1800
) -> Sample:
    """Plant up to `size` defects in the checkout at `root`, one at a time, and count the ones the
    test command fails on. `root` must be a throw-away checkout: each file is put back after its
    run, but a crash in between leaves the defect there."""
    from loompa.aci.runner import run_command

    sample = Sample()
    if not command or size <= 0:
        sample.skipped = "no_tests"
        return sample
    started = time.monotonic()
    base = await run_command(command, root, timeout=MAX_TIMEOUT_S)
    if base.returncode != 0 or base.timed_out:
        sample.skipped = "base_red"
        return sample
    timeout = min(MAX_TIMEOUT_S, max(MIN_TIMEOUT_S, 3 * base.duration_ms // 1000))
    picked = choose(candidates(root), size, seed)
    if not picked:
        sample.skipped = "no_candidates"
        return sample
    for m in picked:
        if time.monotonic() - started > budget_s:
            break
        path = root / m.path
        original = _replace_line(path, m.line, m.after)
        try:
            res = await run_command(command, root, timeout=timeout)
        finally:
            path.write_text(original, encoding="utf-8")
        sample.planted += 1
        if res.returncode != 0 or res.timed_out:
            sample.caught += 1
        else:
            sample.survived.append(m)
    return sample


async def sprint_sample(ctx: Any, sprint_id: str) -> Sample | None:
    """The close's sample on the main branch, recorded as `quality.mutation_sample`. None when
    it is off (`quality.mutation_sample: 0`) or in the dry-run."""
    from loompa.lifecycle import Lifecycle

    size = int(getattr(ctx.config.quality, "mutation_sample", 0) or 0)
    if ctx.dry_run or size <= 0 or not Lifecycle(ctx).mutation_on():
        return None  # off, or a phase that buys speed with less rigor (ADR-0069 §3)
    from loompa.onboarding.greenfield import test_command_for
    from loompa.run_contract import ensure_installed

    with ctx.worktrees.base_checkout(ctx.worktrees.default_branch()) as path:
        command = test_command_for(ctx.config.quality.test_command, path)
        if command:
            await ensure_installed(path)
        sample = await run_sample(path, command, size=size, seed=sprint_id)
    ctx.emit("quality.mutation_sample", agent="Master", sprint_id=sprint_id, **sample.as_payload())
    queue_survivors(ctx, sprint_id, sample)
    return sample


def queue_survivors(ctx: Any, sprint_id: str, sample: Sample) -> int:
    """Each defect the tests let through goes to the close's batch of findings, as test debt:
    the Architect judges it against the code and a card reaches the backlog through the Product
    Owner, the founder deciding on it as on any finding. tamagotchi SP-037 (02/11): a flipped
    condition survived and only the report said so. One already queued (the same line) is not
    queued again. Returns how many were queued."""
    known = {
        str(r["title"])
        for r in ctx.store._q("SELECT title FROM learnings WHERE kind = 'tech_debt'", ())
    }
    queued = 0
    for m in sample.survived:
        title = f"Nenhum teste pega um defeito plantado em {m.path}, linha {m.line}"
        if title in known:
            continue
        ctx.store.add_learning(
            story_id=None,
            kind="tech_debt",
            title=title,
            detail=(
                f"A amostra de defeitos plantados do {sprint_id} trocou `{m.before.strip()}` por "
                f"`{m.after.strip()}` em {m.path}, linha {m.line}, e a suíte do produto continuou "
                "verde: o comportamento dessa condição não tem teste que o prove. Um teste que "
                "falhe com a troca fecha a lacuna."
            ),
            lane="batch",
        )
        known.add(title)
        queued += 1
    if queued:
        ctx.emit("kaizen.queued", agent="Master", sprint_id=sprint_id, survivors=queued)
    return queued


CLOSED_LIST_DEBT = 3  # adjustments of one old test by the plan's gate before it is test debt
# The test file each rule's problem names (`plan_check`): "tests/x.test.js pins the whole list of
# what …" and "the plan creates src/y.js, and tests/x.test.js lists its siblings one by one …".
# Reading the first word took "the" for a test: every registry problem counted under it.
_PINNING_TEST = (
    re.compile(r"^(\S+) pins the whole list\b"),
    re.compile(r", and (\S+) lists its siblings\b"),
)


def closed_list_test(problem: str) -> str:
    """The test file a closed-list problem of the plan's gate names, or "" when it names none (a
    product file that lists its siblings, like a service worker's cache list, is not test debt)."""
    for pattern in _PINNING_TEST:
        if (m := pattern.search(problem)) and is_test_path(m.group(1)):
            return m.group(1)
    return ""


def queue_closed_lists(ctx: Any, sprint_id: str) -> int:
    """An old test that pins a whole list, adjusted by the plan's gate this many times, goes to
    the close's findings as test debt, once: rewritten to check what it needs, it stops costing
    every story that adds one item (cost analysis of November, C4: the gate adjusted 257 times
    and stalled 59; 13.5% of the spend). The founder decides on the card, as on any finding."""
    from collections import Counter

    seen: Counter[str] = Counter()
    for e in ctx.store.events_of_type(ctx.slug, "gate.outcome"):
        p = e.get("payload") or {}
        if p.get("rule") in ("closed_set", "registry") and (
            test := closed_list_test(str(p.get("problem") or ""))
        ):
            seen[test] += 1
    known = {
        str(r["title"])
        for r in ctx.store._q("SELECT title FROM learnings WHERE kind = 'tech_debt'", ())
    }
    queued = 0
    for test, times in seen.items():
        title = f"O teste {test} fixa uma lista inteira do produto"
        if times < CLOSED_LIST_DEBT or title in known:
            continue
        ctx.store.add_learning(
            story_id=None,
            kind="tech_debt",
            title=title,
            detail=(
                f"O plano precisou ajustar {test} {times} vezes porque ele compara a lista "
                "completa de valores de um arquivo do produto: cada história que acrescenta um item "
                "quebra esse teste. Reescrito para conferir só o que o comportamento precisa (que "
                "cada item exista, com o que ele deve ter), ele para de custar a cada história."
            ),
            lane="batch",
        )
        queued += 1
    if queued:
        ctx.emit("kaizen.queued", agent="Master", sprint_id=sprint_id, closed_lists=queued)
    return queued
