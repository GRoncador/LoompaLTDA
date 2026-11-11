"""Code-side gate over a plan before any token is spent reviewing it (ADR-0026).

Four things a plan can carry that the repository already knows are wrong, each one cheap to
measure and expensive to find later: an acceptance criterion the traceability skips or plans no
test for, a task that names no file at all (the plan prompt asks every task to name the files it
touches), a task that asks to *change* a file that does not exist — the plan was written
against a repository that is not this one — and a task that appends new tests to a test file that
is already long (ADR-0030). `test` is the only place any of it surfaces today,
after the whole implementation is written (`inspector._judge`), so the gate runs between `plan`
and `dev` instead.

What is deliberately not checked: a fence path that does not exist yet. A new module in a new
folder is how a feature normally starts, and the Worker creates it; only a task that says it is
changing something already there can be measured against the tree.

The same reading says whether the plan is bigger than the label intake guessed: a STANDARD that
comes back with many tasks across many files is a COMPLEX whose classification happened before
anyone had looked at the code. The plan is the better evidence, so `signals` lets the graph
promote the story the way `node_plan` already lifts autonomy from the plan's own paths.

Problems are model-facing (they travel into the Architect's hand-off and the Product Owner's
prompt) and name paths, so they stay in English and never reach founder-facing text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from loompa import cuts
from loompa.agents.architect import FILE_REF, LEAVE_ALONE, PATH_REF
from loompa.hygiene import is_test_path
from loompa.reuse import reuse_problems
from loompa.risk import RISKY_KINDS, kind_of
from loompa.speckit import NO_TEST_MARK, REVIEW_MARK

_TRACE_LINE = re.compile(
    r"^\s*[-*]\s*(?:Crit[ée]rio|Criterion|Criterio)\s+(\d+)\s*(?:→|->|:)\s*(.*)$",
    re.M | re.I,
)

# A plan bigger than the label it was given. The plan prompt allows 2-8 tasks, so only the top of
# that range counts, and directories in the fence count as one path each.
MAX_TASKS = 6
MAX_FILES = 8


@dataclass(frozen=True)
class PlanReport:
    problems: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)  # demoted checks: shown, never refuse

    @property
    def ok(self) -> bool:
        return not self.problems


def _product(paths: list[str]) -> list[str]:
    return [p for p in paths if not p.startswith(".loompa/")]


_DOC_SUFFIXES = (".md", ".txt", ".rst")


def touches_no_code(files: list[str]) -> bool:
    """Every path the story may edit is a test or a document: what it changes is never run as
    the product (a comment in a test file, a README)."""
    product = _product(files)
    return bool(product) and all(
        is_test_path(p) or is_test_path(f"{p.rstrip('/')}/x") or p.endswith(_DOC_SUFFIXES)
        for p in product
    )


# A criterion about a record (a decision, the spec) rather than about what the product does: its
# proof is the record itself, read in the review, never a test that reads it (ADR-0036 §5).
_RECORD_CRITERION = re.compile(
    r"\b(?:ADR|decis[ãa]o|decis[õo]es|decision|registr\w*|record\w*)\b", re.I
)


# A criterion about the story's own diff, not about what the product does: "the diff touches only
# tests/", "tests/x.test.js stays byte for byte", "the file no longer exists", "no dependency was
# added". Its proof is the diff, read in the review; held to a test, it became a permanent test
# that ran `git status` on src/ and would fail every later story editing the code (tamagotchi
# S-103, 13/10), in the sprint whose goal was cutting tests that pin text.
_DIFF_WORDS = re.compile(r"\b(?:diff|reposit[óo]rio|repository|repositorio|commit)\b", re.I)
_STAYS = re.compile(
    r"\b(?:intact\w*|intocad\w*|inalterad\w*|unchanged|untouched|byte a byte|byte[- ]for[- ]byte"
    r"|como estava|as it was|n[ãa]o existe mais|deixa de existir|no longer exists|removid[oa]s?"
    r"|apagad[oa]s?|deleted|n[ãa]o (?:é|foi|são|foram) (?:alterad|modificad|tocad)\w*"
    r"|nenhum\s+arquivo|no\s+file|sin\s+cambios?|no\s+se\s+modifica\w*|borrad[oa]s?|eliminad[oa]s?)\b",
    re.I,
)
_NO_DEPENDENCY = re.compile(
    r"\b(?:nenhuma\s+depend[êe]ncia|depend[êe]ncia\s+alguma|sem\s+depend[êe]ncia"
    r"|no\s+(?:new\s+)?dependenc\w*|sin\s+dependencias?|ninguna\s+dependencia)",
    re.I,
)


# "npm test ends green and every criterion has a named test": the suite's own verdict, which the
# Inspector runs on every delivery; a test for it is a test that runs the tests (SF-008, 14/10).
_ABOUT_SUITE = re.compile(
    r"\b(?:su[íi]te|suite|npm test|pytest|node --test|comando de teste|test command|cargo test|go test)\b"
    r"[^.]{0,120}\b(?:verde|green|passa\w*|pass(?:es)?|termina sem falha|exit 0|c[óo]digo 0|pasa\w*)\b",
    re.I,
)


def about_the_diff(criterion: str) -> bool:
    """Whether a criterion is about the story's diff rather than about the product's behaviour.
    "Intact" alone is not enough ("the saved game stays intact" is behaviour): it needs a path or
    the diff named with it."""
    if _NO_DEPENDENCY.search(criterion) or _ABOUT_SUITE.search(criterion):
        return True
    if _DIFF_WORDS.search(criterion) and _STAYS.search(criterion):
        return True
    return bool(PATH_REF.search(criterion) and _STAYS.search(criterion))


def criteria_without_test(
    plan_md: str, criteria: list[str], files: list[str] | None = None
) -> list[str]:
    """Traceability holes, read back from the plan the Architect wrote (7.1): a criterion marked
    without a planned test, and a criterion traceability skipped altogether. A criterion traced
    to the diff review (`review: …`) counts only when the story changes no product code:
    tamagotchi S-051 fixed four comments and, held to a test per criterion, added 185 lines of
    tests reading a test file as text (plan 12.1). Or when the criterion is about a record: S-077
    held two "the decision records …" criteria to tests that read the ADRs, which the merge then
    left out of the base, and the base went red (ADR-0036 §5)."""
    if not criteria:
        return []
    seen: dict[int, str] = {int(n): body for n, body in _TRACE_LINE.findall(plan_md)}
    reviewable = touches_no_code(files or [])
    out = []
    for n in range(1, len(criteria) + 1):
        body = seen.get(n)
        if body is None:
            out.append(f"acceptance criterion {n} is missing from the plan's traceability")
        elif NO_TEST_MARK in body or not body.strip():
            out.append(f"acceptance criterion {n} has no test planned for it")
        elif (
            body.strip().lower().startswith(REVIEW_MARK)
            and not reviewable
            and not _RECORD_CRITERION.search(criteria[n - 1])
            and not about_the_diff(criteria[n - 1])
        ):
            out.append(
                f"acceptance criterion {n} is traced to the review, but the story changes "
                "product code: plan a test for it"
            )
    return out


SIMPLE_TESTS_PER_CRITERION = 2
_WHOLE_PAGE = re.compile(
    r"(?:p[áa]gina|tela|page|screen|html|dom)\s+(?:inteir[ao]|tod[ao]|whole|entire|full)"
    r"|(?:whole|entire|full)\s+(?:page|screen|html|dom)"
    r"|(?:snapshot|instantâneo)\s+(?:d[ao]\s+)?(?:p[áa]gina|page|html)",
    re.I,
)


_TEST_WORDS = re.compile(r"\btest|\bteste|compar|snapshot|antes e depois|before and after", re.I)


def simple_test_ceiling(plan_md: str, tasks: list[str], *, simple: bool) -> list[str]:
    """The test proportion (ADR-0030) as a ceiling on a small plan (SIMPLE, or a STANDARD
    bugfix): at most two tests per criterion, and no test that compares the whole page before and
    after. tamagotchi SB-009 (SP-022, finding 47) changed one colour with 385 lines of tests; the
    Inspector pointed at it after the fact, which stopped nothing. SB-011 and SB-007 (SP-023,
    finding 65) were STANDARD bugfixes: 5 and 4 lines of fix, 248 and 274 of tests."""
    if not simple:
        return []
    out = []
    for n, body in _TRACE_LINE.findall(plan_md):
        planned = [t for t in body.split(";") if t.strip() and NO_TEST_MARK not in t]
        if len(planned) > SIMPLE_TESTS_PER_CRITERION:
            out.append(
                f"acceptance criterion {n} has {len(planned)} tests planned: a small story "
                f"(SIMPLE, or a STANDARD bugfix) plans at most {SIMPLE_TESTS_PER_CRITERION} per "
                "criterion"
            )
    for i, t in enumerate(tasks, 1):
        if _WHOLE_PAGE.search(t) and _TEST_WORDS.search(t):
            out.append(
                f"task {i} compares the whole page: a small story tests what its criteria "
                f"change, not a copy of the page before and after ({cuts.clip(t, 80)})"
            )
    return out


def tasks_without_file(tasks: list[str]) -> list[str]:
    """The plan prompt: "the task names the exact files it touches". A task that names none is
    either a process step the engine already does or a task nobody can bound."""
    return [
        f"task {i}: names no file ({cuts.clip(t, 80)})"
        for i, t in enumerate(tasks, 1)
        if not FILE_REF.search(t)
    ]


# Asking to change something that is already there, as opposed to creating it (`_CHANGE` in
# `architect` covers both; here only the first half can be measured against the tree).
_EDIT = re.compile(
    r"\b(?:ajust|alter|mud[ae]|mudar|troc|remov|exclu(?:a|ir)\b|apag|atualiz|edit|corrij|corrig"
    r"|substitu|renome|refator|mov(?:a|er|endo)\b|chang|updat|modif|fix|delet|renam|refactor"
    r"|replac|move|extend)",
    re.I,
)


def edits_of_missing_files(root: Path, tasks: list[str]) -> list[str]:
    """A task that says it changes a file the repository does not have. The plan was written
    against a tree that is not this one, and the Worker would spend its run looking for it
    (`contas` S-049 shape). A task that *creates* a file is not this: only clauses that ask to
    change something already there count, and never one that says to leave a file alone."""
    out = []
    created: set[str] = set()
    # who creates each file, to tell a task that runs before the one creating its file
    # (cost analysis of November, F10: a task that depends on a later one)
    creators: dict[str, int] = {}
    for j, task in enumerate(tasks, 1):
        if _ADD.search(task) or _CREATED.search(task):
            for rel in PATH_REF.findall(task):
                creators.setdefault(rel, j)
    for i, task in enumerate(tasks, 1):
        # A colon introduces what a clause is about ("create X and the two new tests: A and B"),
        # it does not end it: split there, the "create" and its paths fell in different clauses
        # (tamagotchi SB-001, 13/10).
        clauses = re.split(r"(?<=[.;])\s+|\n", task)
        # what this task or an earlier one creates is not missing: S-104's last task cited, in its
        # check, the test file its first task creates (13/10)
        if _ADD.search(task) or _CREATED.search(task):
            created.update(PATH_REF.findall(task))
        for clause in clauses:
            if not _EDIT.search(clause) or LEAVE_ALONE.search(clause):
                continue
            # "create tests/novo.test.js and adjust tests/old.test.js": the new file is created
            # (12.1, S-061: flagged as "changes a missing file", the Worker made an empty stub)
            if _ADD.search(clause):
                continue
            for rel in PATH_REF.findall(clause):
                if rel.startswith(".loompa/") or rel in created or _exists(root, rel, task):
                    continue
                if creators.get(rel, 0) > i:
                    out.append(
                        f"task {i} changes {rel}, which task {creators[rel]} creates later: put "
                        f"task {creators[rel]} first"
                    )
                    continue
                out.append(f"task {i} changes {rel}, which is not in the repository")
    return list(dict.fromkeys(out))


def _exists(root: Path, rel: str, task: str) -> bool:
    """`rel` as the task means it. An import path ("./helpers/falsos.js") is relative to the file
    that imports it, not to the root: read from the root it was "not in the repository" three
    plans in a row (tamagotchi SF-002, 15/10). So a path is there when it resolves from the root,
    from the folder of any file the task names, or as the end of a path the repository has."""
    if (root / rel).exists():
        return True
    bare = re.sub(r"^(?:\./|\.\./)+", "", rel)
    folders = {str(Path(p).parent) for p in PATH_REF.findall(task)} | {"tests", "test", "src"}
    if any((root / folder / rel).exists() or (root / folder / bare).exists() for folder in folders):
        return True
    return bare != rel and any(
        str(f.relative_to(root)).endswith(bare)
        for f in root.rglob(Path(bare).name)
        if "node_modules" not in f.parts and ".git" not in f.parts
    )


# a path the task marks as new: "tests/x.test.js (criado)", "os dois testes novos", "arquivo novo"
_CREATED = re.compile(
    r"\b(?:criad[oa]s?|(?:arquivos?|testes?|m[óo]dulos?)\s+nov[oa]s?"
    r"|nov[oa]s?\s+(?:arquivos?|testes?|m[óo]dulos?)|created|new\s+(?:files?|tests?|modules?))\b",
    re.I,
)


# A test file this long takes a new story's tests in a file of the story's own (`casca.test.js` and
# `sprites.test.js` in tamagotchi were 1,500-2,100 lines when four stories appended to each).
LONG_TEST_FILE = 400
_ADD = re.compile(
    r"\b(?:adicion|acrescent|cri(?:a|e|ar|ando)\b|grav(?:a|e|ar)\b|salv(?:a|e|ar)\b"
    r"|ger(?:a|e|ar)\b|escrev|inclu(?:a|ir)\b|complet|cobr(?:ir|a)\b"
    r"|add|writ|creat|append|cover)",
    re.I,
)


def tests_appended_to_long_files(root: Path, tasks: list[str]) -> list[str]:
    """A task that adds new tests to a test file that is already long. Every story appending to
    the same file made parallel stories conflict at each merge (tamagotchi SP-008), and the
    Worker re-reads the file whole on every task. Changing tests the file already has is fine:
    only a clause that adds and does not also say it changes something counts."""
    out = []
    for i, task in enumerate(tasks, 1):
        for clause in re.split(r"(?<=[.;:])\s+|\n", task):
            if not _ADD.search(clause) or _EDIT.search(clause) or LEAVE_ALONE.search(clause):
                continue
            for rel in PATH_REF.findall(clause):
                path = root / rel
                if not is_test_path(rel) or not path.is_file():
                    continue
                lines = path.read_text(encoding="utf-8", errors="ignore").count("\n")
                if lines > LONG_TEST_FILE:
                    out.append(
                        f"task {i} adds tests to {rel}, already {lines} lines long: put this "
                        "story's new tests in the story's one new test file (create it next to "
                        "this one, named so the test runner finds it, if the plan has none yet; "
                        "never a second new test file)"
                    )
    return list(dict.fromkeys(out))


# Setup modules a story may create next to its test file (ADR-0030 amended, 20.4).
_HELPER = re.compile(
    r"(?:^|/)(?:helpers?|apoio|support|fixtures?|testdata|__fixtures__)/|conftest\.py$"
)


def new_test_files(root: Path, tasks: list[str]) -> list[str]:
    """ADR-0030: a story's new tests go in ONE test file of its own (plus a shared setup module).
    tamagotchi S-017 (13/10): a 2-line cache fix planned 2 new test files and a pre-flight a
    third, and a story whose goal was to swap text tests for behaviour tests planned 4; the
    sprint meant to shrink the suite grew it by 594 lines. Counted before any line is written."""
    found: list[str] = []
    for task in tasks:
        if not (_ADD.search(task) or _CREATED.search(task)):
            continue
        for rel in PATH_REF.findall(task):
            if (
                is_test_path(rel)
                and not _HELPER.search(rel)
                and rel.endswith(CODE_TEST_SUFFIXES)
                and not (root / rel).exists()
                and rel not in found
            ):
                found.append(rel)
    if len(found) <= 1:
        return []
    return [
        f"the plan creates {len(found)} new test files ({', '.join(found[:5])}): a story's new "
        "tests go in one test file of its own, with setup other files share in a helper module "
        "(ADR-0030); put them in one file, also the tests a task meant to add to a long "
        "existing test file"
    ]


CODE_TEST_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".go", ".rb", ".rs")

# Screenshots are the Inspector's smoke, never a task: tamagotchi S-079 (13/10) got "regenerate
# shots/S-079/desktop.png" from a founder's request for a picture, and the Worker, with no
# browser, asked the founder twice.
_SHOT_PATH = re.compile(r"(?:^|/)shots?/|(?:^|/)screenshots?/")
_SHOT_WORD = re.compile(r"\b(?:captur\w*|screenshot\w*|print\s+da\s+tela)\b", re.I)


def screenshot_tasks(tasks: list[str]) -> list[str]:
    out = []
    for i, task in enumerate(tasks, 1):
        images = [
            p
            for p in PATH_REF.findall(task)
            if _SHOT_PATH.search(p)
            or (p.endswith((".png", ".jpg", ".jpeg", ".webp")) and _SHOT_WORD.search(task))
        ]
        if images:
            out.append(
                f"task {i} produces {images[0]}: screenshots are taken by the Inspector's run of "
                "the page, never by a task; drop the task, and say in the plan which state of the "
                "page must be on screen"
            )
    return out


_FACTORY_PATH = re.compile(r"(?<![\w/.-])\.loompa/[\w./-]*")
# the read check also takes `.loompa` without the slash: S-104's plan passed the gate by writing
# it that way (13/10), the gate driven around by spelling
_FACTORY_ANY = re.compile(r"(?<![\w/.-])\.loompa(?:/[\w./-]*)?(?![\w-])")
# a product path named after a story: the factory's records copied into the product
# (tamagotchi: specs/S-068/tasks.md, specs/S-070/tasks.md, five of them, a Worker task each)
_STORY_SEGMENT = re.compile(r"(?:^|/)S[FBRXD]?-\d+[A-Z]?(?:/|$)")
_RECORD_NAMES = ("spec.md", "plan.md", "tasks.md")
# A clause that names a record without using it: the read being removed ("remover o it que lia
# .loompa/specs/S-077/plan.md"), the copy that leaves it out ("cópia sem .loompa/", "excluindo
# entradas ocultas"), the bug as it is today ("hoje falha com ENOENT em .loompa/…") or a check
# that nothing touches it ("nenhum arquivo de tests/ lê .loompa/"). tamagotchi S-101 and S-106,
# whose whole goal was to take a records read out of a test: every honest task named the path,
# the gate withdrew them all, S-101 closed as "resolved" over a red base and S-106 asked the
# founder three times. The diff scan (`hygiene.scan_diff`, `reads_records`) still refuses a test
# that opens a record, so a miss here costs a hand-off later, never a red base.
_NOT_USED = re.compile(
    r"\b(?:remov\w*|apag\w*|elimin\w*|exclu\w*|retir\w*|tir(?:a|e|ar|ando)|delet\w*|strip\w*"
    r"|drop\w*|ausen\w*|inexist\w*|enoent|missing|absent|hoje|today|currently|falh\w*|fail\w*"
    r"|lan[çc]a|throws|lia|liam|used to read|nenhum\w*|nada|zero|none|nothing|no longer|pul(?:a|ando)"
    # a check that the records stay as they are is not a read of them: "git diff -- specs/
    # .loompa/ → vazio", "specs/, .loompa/ … intocados" (tamagotchi S-104, 13/10)
    r"|diff|status|intact\w*|intocad\w*|inalterad\w*|unchanged|untouched|vazi[oa]s?|empty"
    r"|sem|without|troc\w*|substitu\w*|replac\w*)\b",
    re.I,
)
_NONE = re.compile(r"\b(?:nenhum\w*|nada|none|nothing|no longer)\b", re.I)
# the words that make a path the source of what is written, right before it
_SOURCE_OF = re.compile(
    r"(?:\b(?:valores?|values?|cores|colou?rs?|tokens?|dados|data|conteúdo|content)\s+)?"
    r"\b(?:de|do|da|dos|das|from|of|em|in|segundo|conforme|according to|lid[oa]s? de|read from)"
    r"\s*`?$",
    re.I,
)


def factory_records_in_tasks(tasks: list[str]) -> list[str]:
    """Tasks that write the factory's own records, or test against them (ADR-0036 §5). The
    factory writes and commits a story's spec, plan, checklist and decisions itself, and leaves
    `.loompa/` out of every story's branch at merge: a task that writes there is lost, a test that
    reads it fails on the base (tamagotchi S-077: two ADRs written by tasks, two tests reading
    them, a red base), and a copy of the records in the product is work nobody uses."""
    out = []
    for i, task in enumerate(tasks, 1):
        names_test = any(is_test_path(p) for p in PATH_REF.findall(task))
        refs: list[str] = []
        for clause in re.split(r"(?<=[.;])\s+|\n", task):
            if LEAVE_ALONE.search(clause):
                continue
            if not _NOT_USED.search(clause):
                refs.extend(_FACTORY_ANY.findall(clause))
            if _NONE.search(clause):
                continue
            writes = _ADD.search(clause) or _EDIT.search(clause)
            # "create tests/x.test.js covering what .loompa/… says": the test is written, the
            # record is read (that is the other problem, below)
            makes_test = any(is_test_path(p) for p in PATH_REF.findall(clause))
            for rel in _FACTORY_PATH.findall(clause):
                # "with the values of .loompa/design/tokens.json": the record is where the
                # values come from, not what the task writes (tamagotchi SF-008, 14/10)
                if _SOURCE_OF.search(clause.split(rel, 1)[0][-60:]):
                    continue
                if writes and not makes_test:
                    out.append(
                        f"task {i} writes {rel}: the factory keeps its records under .loompa/ "
                        "itself and leaves them out of the story's branch at merge, so nothing "
                        "the product or its tests use can live there; put a decision in the "
                        "plan's `adr_proposal`"
                    )
            for rel in PATH_REF.findall(clause):
                if rel.startswith(".loompa/") or not writes:
                    continue
                if _STORY_SEGMENT.search(rel) or (rel.endswith(_RECORD_NAMES) and "specs/" in rel):
                    out.append(
                        f"task {i} writes {rel}, a copy of the factory's own records in the "
                        "product: the spec, plan and checklist live under .loompa/specs and are "
                        "committed with the merge; drop the task"
                    )
        if refs and names_test:
            out.append(
                f"task {i} has a test read {refs[0]}: the factory's records are not part of "
                "the product and never reach the base with the story; test what the product "
                "does, and trace a criterion about a record to `review:`"
            )
    return list(dict.fromkeys(out))


# How `factory_records_in_tasks` words a task that writes or tests the factory's records.
_RECORD_PROBLEM = re.compile(
    r"^task (\d+) (?:writes \.loompa/|writes \S+, a copy of the factory's own records"
    r"|has a test read \.loompa/)"
)
# The records a story's criteria have no business asking for: the factory's decisions, specs,
# lessons and constitution. Not every `.loompa/` path: "the server never serves
# .loompa/config.yaml" is a product criterion.
_RECORD_PATH = re.compile(
    r"(?<![\w/.-])\.loompa/(?:(?:decisions|specs)/[\w./-]*|learnings\.md|constitution\.md)"
)


def record_tasks(problems: list[str]) -> list[int]:
    """The task numbers the gate refused for writing or testing the factory's records."""
    return sorted({int(m.group(1)) for p in problems if (m := _RECORD_PROBLEM.match(p))})


def records_in_criteria(criteria: list[str]) -> list[tuple[int, str]]:
    """(number, path) of each acceptance criterion that names one of the factory's records
    (ADR-0037 §5). tamagotchi S-094: ten criteria asked to create two documents under
    `.loompa/decisions/` and to change no test, the one fix the factory can never deliver."""
    out = []
    for i, text in enumerate(criteria, 1):
        found = _RECORD_PATH.findall(text or "")
        if found:
            out.append((i, found[0]))
    return out


_COMPLEXITY_TAG = re.compile(r"^\s*\[(SIMPLE|STANDARD|COMPLEX)\]\s*", re.I)


def task_complexity_problems(tasks: list[str]) -> list[str]:
    """ADR-0053 §3: check_plan checks task complexity in code.
    A task that touches a schema, a migration or a contract path is COMPLEX;
    a task with no file is not SIMPLE.
    """
    out = []
    for i, t in enumerate(tasks, 1):
        m = _COMPLEXITY_TAG.match(t)
        tag = m.group(1).upper() if m else "STANDARD"
        paths = PATH_REF.findall(t)
        has_file = bool(FILE_REF.search(t))
        risky = [p for p in paths if kind_of(p) in RISKY_KINDS]

        if risky and tag != "COMPLEX":
            out.append(
                f"task {i} touches {', '.join(risky)} (schema, migration or contract) and must be marked COMPLEX"
            )
        if not has_file and tag == "SIMPLE":
            out.append(f"task {i} names no file and cannot be marked SIMPLE")
    return out


def test_task(task: str) -> bool:
    """A task whose first file is a test: it writes tests, whatever else it may touch on the way.
    tamagotchi SB-011 (SP-023, finding 65): a COMPLEX task of browser tests made a 5-line CSS fix
    COMPLEX, with a pre-flight, and ran an hour on tier 1."""
    paths = PATH_REF.findall(task)
    return bool(paths) and is_test_path(paths[0])


_NON_CODE_SUFFIXES = (
    *_DOC_SUFFIXES,
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".ico",
    ".gif",
    ".webp",
    ".lock",
    ".jsonl",
    ".csv",
    ".tsv",
)


def _is_substantive_code_path(p: str) -> bool:
    """Only substantive product code paths count toward structural complexity:
    excludes documentation, test files, fixtures, and static assets."""
    if p.startswith((".loompa/", "docs/", ".github/")):
        return False
    if is_test_path(p) or is_test_path(f"{p.rstrip('/')}/x"):
        return False
    return not p.endswith(_NON_CODE_SUFFIXES)


def size_signals(tasks: list[str], files: list[str]) -> list[str]:
    """Only substantive product paths count: tamagotchi S-061 (12.1) changed three source files, and the six
    old tests founder had let it adjust (pixel-exact ones) made it "9 paths", COMPLEX, and a
    pre-flight that added two more test files. Excludes tests, docs, and assets from the fence count."""
    product = [p for p in _product(files) if _is_substantive_code_path(p)]
    out = []
    if len(tasks) > MAX_TASKS:
        out.append(f"{len(tasks)} tasks (over {MAX_TASKS})")
    if len(product) > MAX_FILES:
        out.append(f"{len(product)} paths in the fence (over {MAX_FILES})")
    complex_tasks = [
        i
        for i, t in enumerate(tasks, 1)
        if (m := _COMPLEXITY_TAG.match(t)) and m.group(1).upper() == "COMPLEX" and not test_task(t)
    ]
    if complex_tasks:
        out.append(f"tasks {', '.join(str(i) for i in complex_tasks)} are COMPLEX")
    return out


_LISTED = (".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".html", ".css", ".svg", ".png", ".json")
REGISTRY_MIN_SIBLINGS = 3


# a file that imports several modules uses them; it does not list them for anyone to keep in
# step: tamagotchi S-073 (18/10) was told to add src/album.js to "the sibling lists" of four tests
# whose only mentions were their imports, and the Worker searched for the lists for 8 minutes
_IMPORT_LINE = re.compile(
    r"^[ \t]*(?:import\b|\}?\s*from\s+['\"]|from\s+\S+\s+import\b|export\b[^\n]*\bfrom\b"
    r"|[^\n]*\brequire\()[^\n]*$",
    re.M,
)


def _quoted_path(path: str) -> re.Pattern[str]:
    """`path` (or a relative spelling ending in its name) inside quotes."""
    name = re.escape(Path(path).name)
    return re.compile(rf"""['"`](?:[^'"`\s]*/)?{name}['"`]""")


def registries_left_out(root: Path, tasks: list[str], files: list[str]) -> list[str]:
    """A plan that creates a file in a folder whose files some other file lists one by one (the
    pages a service worker keeps offline, a bundle's entries, an index of modules) and leaves
    that list, or the test that pins it, out of `files`. tamagotchi SP-019 (15/10): three stories
    added a module or a page, never planned the offline list nor its exact-list test, and each
    stopped at the fence to ask the founder for them."""
    fence = set(files)
    # "./src/x.js" and "src/x.js" are one file: both spellings made SF-064D's check say each
    # registry twice (SP-045)
    new = sorted(
        {
            rel.removeprefix("./")
            for t in tasks
            if _ADD.search(t) or _CREATED.search(t)
            for rel in PATH_REF.findall(t)
            if rel.endswith(_LISTED) and not is_test_path(rel) and not (root / rel).exists()
        }
    )
    if not new:
        return []
    import subprocess

    try:
        tracked = subprocess.run(
            ["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=20
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return []
    texts: dict[str, str] = {}
    out = []
    for rel in new:
        folder = str(Path(rel).parent)
        siblings = [
            t
            for t in tracked
            if str(Path(t).parent) == folder and Path(t).suffix == Path(rel).suffix
        ]
        if len(siblings) < REGISTRY_MIN_SIBLINGS:
            continue
        for path in tracked:
            if path in fence or path.startswith((".loompa/", "node_modules/")) or path in siblings:
                continue
            # a document that lists modules is not a registry the code reads, and the copies of
            # old stories' records under specs/ are refused by `factory_records_in_tasks`: asking
            # for them made SP-021's plans bounce between the two rules (ADR-0063 §5)
            if path.endswith((".md", ".txt")) or _STORY_SEGMENT.search(path):
                continue
            if path not in texts:
                f = root / path
                try:
                    texts[path] = _IMPORT_LINE.sub(
                        "",
                        f.read_text(encoding="utf-8", errors="ignore")
                        if f.stat().st_size < 400_000
                        else "",
                    )
                except OSError:
                    texts[path] = ""
            # a registry lists its files as strings; a comment that names a few modules
            # ("sprites (src/sprites.js) → tela (src/lcd_screen.js)") is not one: SF-027's
            # Worker spent 30 calls looking for such a list in tests/abertura.test.js (SP-023)
            listed = sum(1 for sib in siblings if _quoted_path(sib).search(texts[path]))
            if listed >= REGISTRY_MIN_SIBLINGS:
                out.append(
                    f"the plan creates {rel}, and {path} lists its siblings one by one ({listed} "
                    f"of them): add {path} to `files` and plan the new file into its list"
                )
    # every one, in the same round: a cap of 4 told SF-064D's Architect 4 of its 6 registries, the
    # plan ran out of rounds with 2 left, and the Worker stopped at the fence on exactly those
    # two (SP-045, finding 294: 33 min blocked, two extra tasks)
    return list(dict.fromkeys(out))


CLOSED_LISTS_FOLDERS = 8  # the folders a plan is told about, the most listed first
CLOSED_LISTS_PER_FOLDER = 8


def closed_lists(root: Path) -> list[tuple[str, list[tuple[str, int]]]]:
    """The repository's closed lists before a plan is written: for each folder whose files of
    one kind some other file names one by one, those other files and how many they name. The
    same reading as `registries_left_out`, which refuses a plan that forgets one; told up front,
    the plan lists them in its first round (SP-048: almost every STANDARD plan of November lost
    its first round to them, SF-070 to six at once)."""
    import subprocess

    try:
        tracked = subprocess.run(
            ["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=20
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return []
    groups: dict[tuple[str, str], list[str]] = {}
    for t in tracked:
        p = Path(t)
        if p.suffix in _LISTED and not is_test_path(t) and not t.startswith((".loompa/", "node_modules/")):
            groups.setdefault((str(p.parent), p.suffix), []).append(t)
    groups = {k: v for k, v in groups.items() if len(v) >= REGISTRY_MIN_SIBLINGS}
    if not groups:
        return []
    texts: dict[str, str] = {}
    for path in tracked:
        if path.startswith((".loompa/", "node_modules/")) or path.endswith((".md", ".txt")):
            continue
        if _STORY_SEGMENT.search(path) or Path(path).suffix not in (*_LISTED, ".yaml", ".yml", ".toml"):
            continue
        f = root / path
        try:
            texts[path] = (
                _IMPORT_LINE.sub("", f.read_text(encoding="utf-8", errors="ignore"))
                if f.stat().st_size < 400_000
                else ""
            )
        except OSError:
            continue
    out = []
    for (folder, suffix), siblings in groups.items():
        listers = []
        for path, text in texts.items():
            if path in siblings or not text:
                continue
            listed = sum(1 for sib in siblings if _quoted_path(sib).search(text))
            if listed >= REGISTRY_MIN_SIBLINGS:
                listers.append((path, listed))
        if listers:
            listers.sort(key=lambda x: -x[1])
            label = f"{folder}/*{suffix}" if folder != "." else f"*{suffix} at the root"
            out.append((label, listers[:CLOSED_LISTS_PER_FOLDER]))
    out.sort(key=lambda g: -sum(n for _, n in g[1]))
    return out[:CLOSED_LISTS_FOLDERS]


def closed_lists_block(root: Path) -> str:
    """`closed_lists` as the plan reads it."""
    groups = closed_lists(root)
    if not groups:
        return ""
    lines = [
        f"- {label}: " + ", ".join(f"{path} ({n})" for path, n in listers)
        for label, listers in groups
    ]
    return (
        "## Closed lists (files that name their siblings one by one)\n"
        "A new file in one of these folders goes into each of these lists too: put them in "
        "`files` and plan the new file into them. The number is how many siblings each names.\n"
        + "\n".join(lines)
        + "\n\n"
    )


_QUOTED = re.compile(r"""(?:id=["']|['"`])([A-Za-z][\w-]{2,60})["'`]""")
_LIST = re.compile(r"\[([^\[\]]{10,4000})\]")
_ITEM = re.compile(r"""['"]([^'"\n]{2,80})['"]""")


def _tracked(root: Path) -> list[str]:
    import subprocess

    try:
        return subprocess.run(
            ["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=20
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return []


# what a plan says about a value that is only test data, not something the product gets
_TEST_DATA = re.compile(
    r"dados? de teste|test data|inválid|invalid|malicios|fora do catálogo|out of the catalog|"
    r"não (?:é|entra|vira) (?:opção|valor)|not an? (?:option|value)",
    re.I,
)


def _test_data(value: str, text: str) -> bool:
    """A quoted value that is test input, not a value the product gets (SP-031: the plan said
    "carcaca999 é dado de teste (id inválido), não opção do index.html", and the check still sent
    it into two closed lists of index.html, and the task it made stalled). Markup or a sentence
    is never a list's id either."""
    if any(ch in value for ch in "<> ") or len(value) > 60:
        return True
    return any(
        value in sentence and _TEST_DATA.search(sentence)
        for sentence in re.split(r"(?<=[.;:!?])\s+|\n", text)
    )


def closed_sets_left_out(
    root: Path, tasks: list[str], files: list[str], plan_md: str = ""
) -> list[str]:
    """A plan that adds a value (an element id, a storage key) to a product file while some test
    pins that file's whole list of them (`deepEqual` of every id, a Set of every key) and is not in
    `files`. tamagotchi SP-021 (17/10): one new key and one new card broke 17 such tests; SF-023
    stopped three times for the founder and needed three extra "deliberate edit" tasks. Planned up
    front, the edit is a task like any other (ADR-0063 §5)."""
    text = "\n".join(tasks)
    tracked = _tracked(root)
    if not tracked:
        return []

    cache: dict[str, str] = {}

    def read(rel: str) -> str:
        if rel not in cache:
            cache[rel] = _read(rel)
        return cache[rel]

    def _read(rel: str) -> str:
        try:
            f = root / rel
            return (
                f.read_text(encoding="utf-8", errors="ignore") if f.stat().st_size < 400_000 else ""
            )
        except OSError:
            return ""

    product = [
        rel
        for rel in dict.fromkeys([*files, *PATH_REF.findall(text)])
        if not is_test_path(rel) and not rel.startswith(".loompa/") and (root / rel).is_file()
    ]
    if not product:
        return []
    texts = {rel: read(rel) for rel in product}
    # test data is said so anywhere in the plan: SF-059 (SP-039) quoted the nickname 'Kiki' in a
    # task, and the plan's "'Kiki' é dado de teste" was not read, so every closed list of the
    # page was reported as missing it
    said = f"{text}\n{plan_md}"
    candidates = {c for c in _QUOTED.findall(text) if not _test_data(c, said)}
    if not candidates:
        return []
    # a value is new when no tracked file has it yet
    fresh = {
        c
        for c in candidates
        if not any(c in texts[r] for r in product)
        and not any(c in read(t) for t in tracked if is_test_path(t))
    }
    if not fresh:
        return []
    fence = set(files)
    out = []
    for test in tracked:
        if not is_test_path(test) or test in fence or test.startswith(".loompa/"):
            continue
        body = read(test)
        for block in _LIST.findall(body):
            items = list(dict.fromkeys(_ITEM.findall(block)))
            if len(items) < 3:
                continue
            for rel in product:
                inside = sum(1 for i in items if i in texts[rel])
                if inside >= 3 and inside >= 0.8 * len(items):
                    out.append(
                        f"{test} pins the whole list of what {rel} has ({len(items)} values "
                        f"compared at once), and the plan adds {', '.join(sorted(fresh)[:3])}: "
                        f"add {test} to `files` and plan the new value into that list as a "
                        "deliberate edit, so the old test is not found broken mid-build"
                    )
                    break
            else:
                continue
            break
    return list(dict.fromkeys(out))  # every one, as for the registries above (finding 294)


def check_plan(
    root: Path,
    *,
    acceptance: list[str],
    files: list[str],
    tasks: list[str],
    plan_md: str,
    reuse: list[dict[str, str]] | None = None,
    simple: bool = False,
) -> PlanReport:
    return PlanReport(
        problems=[
            *criteria_without_test(plan_md, acceptance, files),
            *simple_test_ceiling(plan_md, tasks, simple=simple),
            *tasks_without_file(tasks),
            *edits_of_missing_files(root, tasks),
            *tests_appended_to_long_files(root, tasks),
            *factory_records_in_tasks(tasks),
            *task_complexity_problems(tasks),
            *new_test_files(root, tasks),
            *screenshot_tasks(tasks),
            *reuse_problems(root, reuse or []),
            *registries_left_out(root, tasks, files),
            *closed_sets_left_out(root, tasks, files, plan_md),
        ],
        signals=size_signals(tasks, files),
    )
