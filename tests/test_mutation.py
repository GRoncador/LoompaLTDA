"""Planted defects at the sprint close (plan 20.18, `loompa/mutation.py`)."""

import asyncio
import shlex
import sys
from pathlib import Path

from loompa.mutation import Mutant, candidates, choose, run_sample

PRODUCT = """def adult(age):
    # a comment with == is not code
    return age >= 18


def label(ok):
    return "yes == no" if ok else "no"
"""


def _project(tmp_path: Path, test_body: str) -> Path:
    (tmp_path / "app.py").write_text(PRODUCT, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "check.py").write_text(
        "import sys\nsys.path.insert(0, '.')\nfrom app import adult\n" + test_body, encoding="utf-8"
    )
    return tmp_path


def test_candidates_skip_comments_strings_and_tests(tmp_path):
    root = _project(tmp_path, "assert adult(18) == True\n")
    found = candidates(root)
    assert found == [Mutant("app.py", 3, "    return age >= 18", "    return age < 18")]


def test_the_choice_is_the_same_for_a_seed_and_spreads_over_files():
    pool = [Mutant(f"f{i % 3}.py", i, "a", "b") for i in range(9)]
    first = choose(pool, 3, "S-001")
    assert first == choose(pool, 3, "S-001")
    assert {m.path for m in first} == {"f0.py", "f1.py", "f2.py"}
    assert len(choose(pool, 5, "S-001")) == 5


def test_a_test_that_checks_the_boundary_catches_the_defect(tmp_path):
    root = _project(tmp_path, "assert adult(18)\nassert not adult(17)\n")
    cmd = f"{shlex.quote(sys.executable)} tests/check.py"
    sample = asyncio.run(run_sample(root, cmd, size=3, seed="S-001"))
    assert (sample.planted, sample.caught, sample.survived) == (1, 1, [])
    assert (root / "app.py").read_text(encoding="utf-8") == PRODUCT  # put back


def test_a_test_that_reads_nothing_lets_it_survive(tmp_path):
    root = _project(tmp_path, "assert callable(adult)\n")
    cmd = f"{shlex.quote(sys.executable)} tests/check.py"
    sample = asyncio.run(run_sample(root, cmd, size=3, seed="S-001"))
    assert (sample.planted, sample.caught) == (1, 0)
    assert sample.survived[0].line == 3


def test_a_red_base_or_no_command_measures_nothing(tmp_path):
    root = _project(tmp_path, "assert False\n")
    cmd = f"{shlex.quote(sys.executable)} tests/check.py"
    assert asyncio.run(run_sample(root, cmd, size=3, seed="x")).skipped == "base_red"
    assert asyncio.run(run_sample(root, "", size=3, seed="x")).skipped == "no_tests"


def test_a_survivor_goes_to_the_closes_findings_once():
    """tamagotchi SP-037 (02/11): a flipped condition in casca_navegacao.js survived and only the
    report said so; it goes to the batch the close judges, as test debt, and once per line."""
    from types import SimpleNamespace

    from loompa.mutation import Sample, queue_survivors
    from loompa.store import Store

    store = Store(":memory:")
    events: list[str] = []
    ctx = SimpleNamespace(store=store, emit=lambda t, **kw: events.append(t))
    m = Mutant("src/casca.js", 58, "  a && b", "  a || b")
    sample = Sample(planted=1, caught=0, survived=[m])
    assert queue_survivors(ctx, "SP-037", sample) == 1
    (row,) = store.pending_learnings()
    assert row["kind"] == "tech_debt" and row["story_id"] is None
    assert "src/casca.js, linha 58" in row["title"] and "`a || b`" in row["detail"]
    assert queue_survivors(ctx, "SP-038", sample) == 0  # the same line is not queued twice
    assert events == ["kaizen.queued"]
