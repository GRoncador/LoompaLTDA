"""How often and how slowly the test suite runs (tamagotchi SP-018, 14/10).

The Worker ran a 100 s suite 19 times in one story and the Inspector 3 more, and 98% of those
100 s were four test files that ran the suite again inside it."""

from __future__ import annotations

from pathlib import Path

from loompa import suite_cache
from loompa.aci.filters import slowest_tests
from loompa.agents.inspector import slower_suite
from loompa.engine.state import StoryState
from loompa.hygiene import scan_diff

TAP = """TAP version 13
# Subtest: grafo de imports
ok 1 - grafo de imports
  ---
  duration_ms: 173222.6
  ...
# Subtest: barras
    ok 1 - desenha
      ---
      duration_ms: 50000.0
      ...
ok 2 - barras
  ---
  duration_ms: 9.3
  ...
1..2
# tests 2
# pass 2
"""


def test_a_green_full_run_is_reused_only_on_the_same_files_and_command(git_repo: Path):
    suite_cache.remember(git_repo, "npm test", "[node:test] PASS (2 passed)")
    assert suite_cache.recall(git_repo, "npm test") == "[node:test] PASS (2 passed)"
    assert suite_cache.recall(git_repo, "npm test -- --watch") is None
    (git_repo / "novo.js").write_text("export const x = 1;\n")  # untracked counts too
    assert suite_cache.recall(git_repo, "npm test") is None
    suite_cache.remember(git_repo, "npm test", "[node:test] PASS (3 passed)")
    assert suite_cache.recall(git_repo, "npm test") == "[node:test] PASS (3 passed)"
    suite_cache.forget(git_repo)
    assert suite_cache.recall(git_repo, "npm test") is None


def test_the_cache_never_touches_the_real_index(git_repo: Path):
    import subprocess

    (git_repo / "novo.js").write_text("x\n")
    suite_cache.remember(git_repo, "npm test", "ok")
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"], cwd=git_repo, capture_output=True, text=True
    ).stdout
    assert staged.strip() == ""


def _diff(path: str, *lines: str) -> str:
    body = "\n".join(f"+{line}" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n{body}\n"
    )


def test_a_test_that_starts_the_test_runner_is_blocking():
    """The four tamagotchi files, as they were written."""
    for line in (
        "  return spawnSync(process.execPath, ['--test', 'tests/'], {",
        "      ['--test', '--test-reporter=tap', ARQUIVO_DE_TESTES],",
        '    out = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=tmp)',
        "  const r = execSync('npm test', { cwd: copia });",
    ):
        issues = scan_diff(_diff("tests/suite.test.js", line))
        assert [i.rule for i in issues if i.blocking] == ["runs_suite"], line


def test_prose_about_the_runner_is_not_a_test_running_it():
    for line in (
        "// npm test = node --test tests/ precisa passar",
        "describe('pytest-like names', () => {",
        "assert.equal(flag, '--testing');",
        "it('roda', () => spawn('node', [arquivo]));",
    ):
        assert not [i for i in scan_diff(_diff("tests/a.test.js", line)) if i.rule == "runs_suite"]
    # the product's own code may start a runner: only tests are held to it
    assert not scan_diff(_diff("ferramentas/ci.js", "spawnSync('npm test')"))


def test_slowest_tests_reads_top_level_tap_entries_only():
    assert [(n, round(s, 2)) for n, s in slowest_tests(TAP)] == [
        ("grafo de imports", 173.22),
        ("barras", 0.01),
    ]
    pytest_out = (
        "== slowest durations ==\n12.50s call     tests/test_a.py::test_x\n"
        "0.01s setup    tests/test_b.py::test_y\n"
    )
    assert slowest_tests(pytest_out)[0] == ("tests/test_a.py::test_x", 12.5)
    assert slowest_tests("nothing here") == []


def test_a_story_that_makes_the_suite_much_slower_gets_a_finding():
    state = StoryState(story_id="S-1", title="t", extra={"baseline": {"seconds": 2}})
    text = slower_suite(state, 100, TAP)
    assert "100 s with this story against 2 s" in text and "grafo de imports (173 s)" in text
    assert slower_suite(state, 11, TAP) == ""  # within 10 s of the base
    state.extra["baseline"]["seconds"] = 60
    assert slower_suite(state, 75, TAP) == ""  # +15 s on a 60 s suite is under +50%
    assert slower_suite(StoryState(story_id="S-2", title="t"), 100, TAP) == ""  # no base known


def _tap(times: dict[str, float]) -> str:
    return "TAP version 13\n" + "".join(
        f"ok {i} - {name}\n  ---\n  duration_ms: {s * 1000}\n  ...\n"
        for i, (name, s) in enumerate(times.items(), 1)
    )


def test_a_suite_the_machine_slowed_as_a_whole_is_not_the_storys():
    """SP-043 (SF-065): SF-064 ran on the same machine, the suite took 162 s against 94 s on
    the base and the Worker spent an hour of its fix round on it; without the story's test
    file it took 150 s."""
    from loompa.agents.inspector import machine_factor, test_durations

    base = {"faixa": 50.0, "casca": 30.0, "guia": 10.0, "rapido": 0.1}
    state = StoryState(
        story_id="S-1", title="t", extra={"baseline": {"seconds": 94, "durations": base}}
    )
    busy = {n: s * 1.7 for n, s in base.items()} | {"teclado": 3.0}  # the story's own test
    assert round(machine_factor(base, test_durations(_tap(busy))), 2) == 1.7
    assert slower_suite(state, 162, _tap(busy)) == ""
    # the story slowed its own tests by much more than the machine slowed the rest
    own = base | {"teclado": 70.0}
    text = slower_suite(state, 164, _tap(own))
    assert "164 s with this story against 94 s" in text and "teclado (70 s)" in text
    # a base saved before the durations were kept is judged as before
    state.extra["baseline"].pop("durations")
    assert slower_suite(state, 162, _tap(busy))


def test_the_self_check_never_sends_tests_back_to_a_second_file():
    """tamagotchi SF-008 (14/10): the tests went into the story's one file, as the plan review
    asked, and the self-check had the Worker recreate the second file the task named."""
    from loompa.agents.worker import _TEST_FILE_PLACE

    sf008 = (
        "The new tests must be in `tests/apelido_casca.test.js` as the task and its verification "
        "command require. Create that file with those casca tests."
    )
    assert _TEST_FILE_PLACE.search(sf008)
    assert _TEST_FILE_PLACE.search("Split the casca tests into a separate test file")
    assert not _TEST_FILE_PLACE.search("CA7 has no test: the empty nickname shows no greeting")
