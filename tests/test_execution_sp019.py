"""Execution (tamagotchi SP-019, 15/10): dependencies installed when a manifest changes, a bugfix's
reproducer red on purpose named as such, failures outside a task's files and long tasks said
aloud, and a new protection classified as a feature with the security marker. No network."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from loompa.aci import tools as aci_tools
from loompa.aci.tools import ACI
from loompa.agents.master import CLASSIFY_SYSTEM
from loompa.engine.state import KIND_RULE
from loompa.run_contract import ensure_installed


async def test_dependencies_install_again_when_a_manifest_changes(tmp_path: Path):
    import sys

    (tmp_path / "loompa.run.yaml").write_text(
        f"interface: web\nstart: [npm, start]\ninstall: [{sys.executable}, -c, "
        "\"open('installs.log', 'a').write('x')\"]\n"
    )
    (tmp_path / "package.json").write_text('{"devDependencies": {}}')
    assert await ensure_installed(tmp_path) == ""
    assert await ensure_installed(tmp_path) == ""  # same manifest: not again
    (tmp_path / "package.json").write_text('{"devDependencies": {"playwright": "^1.63.0"}}')
    assert await ensure_installed(tmp_path) == ""
    assert (tmp_path / "installs.log").read_text().count("x") == 2


async def test_no_contract_or_no_install_is_nothing_to_do(tmp_path: Path):
    assert await ensure_installed(tmp_path) == ""


def _fake_run(output: str, code: int = 1):
    async def run(cmd, cwd, timeout=900, on_output=None, idle_timeout=None):
        return SimpleNamespace(output=output, returncode=code, timed_out=False, duration_ms=1000)

    return run


TAP_FAIL = (
    "TAP version 13\nnot ok 1 - SB-003 — CSP no servidor\n  ---\n  location: '{loc}:3:1'\n"
    "  error: 'falta o cabeçalho'\n  ...\n1..1\n# tests 1\n# pass 0\n# fail 1\n"
)


async def test_the_reproducers_red_is_named_as_expected_in_the_tasks_between(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(
        aci_tools, "run_command", _fake_run(TAP_FAIL.format(loc="tests/csp.test.js"))
    )
    aci = ACI(tmp_path, test_command="npm test", allowed_paths=["tests/csp.test.js", "index.html"])
    aci.expected_red = {"SB-003 — CSP no servidor"}
    text = await aci.tool_run_tests()
    assert "[expected red]" in text and "do not chase it" in text


async def test_failures_outside_the_tasks_files_and_long_tasks_are_said_aloud(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(
        aci_tools, "run_command", _fake_run(TAP_FAIL.format(loc="tests/abertura.test.js"))
    )
    aci = ACI(tmp_path, test_command="npm test", allowed_paths=["tests/sw_pwa.test.js", "sw.js"])
    aci.work_ms = 25 * 60_000  # the model's and the tools' time (SP-031), not the wall clock
    text = await aci.tool_run_tests()
    assert "[outside your files]" in text and "tests/abertura.test.js" in text
    assert "[time] This task has worked 25 minutes" in text


def test_a_new_protection_is_a_feature_with_the_security_marker():
    assert "a new protection the product never had" in KIND_RULE
    assert "content security policy" in CLASSIFY_SYSTEM


# ------------------------------------------------- SP-031: suites that hung until 900 s


async def test_a_silent_run_is_ended_and_keeps_what_it_wrote(tmp_path: Path):
    from loompa.aci.runner import run_command

    res = await run_command(
        "python3 -c \"import time; print('comecei', flush=True); time.sleep(30)\"",
        tmp_path, timeout=60, idle_timeout=1,
    )
    assert res.timed_out and res.idle and "comecei" in res.output and res.duration_ms < 15_000


def test_a_hung_run_tells_where_it_stopped():
    from loompa.aci.tools import _hung_tail

    out = "TAP version 13\n# Subtest: abre a escolha\nok 1 - abre a escolha\n# Subtest: cobre o ovo em 390 px\n"
    tail = _hung_tail(out)
    assert "Started and never finished: cobre o ovo em 390 px" in tail and "abre a escolha" in tail


def test_node_runner_gets_a_per_test_timeout_and_force_exit(tmp_path: Path, monkeypatch):
    from loompa.onboarding import greenfield

    monkeypatch.setattr(greenfield, "_node_supports", lambda flags: True)
    (tmp_path / "package.json").write_text('{"scripts": {"test": "node --test tests/"}}')
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "a.test.js").write_text("")
    assert greenfield.hardened("npm test", tmp_path) == "node --test --test-timeout=120000 --test-force-exit tests/"
    assert greenfield.hardened("uv run pytest -q", tmp_path) == "uv run pytest -q"  # another runner: as is
    assert greenfield.node_test_files("npm test", tmp_path) == ["tests/a.test.js"]
    monkeypatch.setattr(greenfield, "_node_supports", lambda flags: False)
    assert greenfield.hardened("npm test", tmp_path) == "npm test"  # an old node: left alone


async def test_the_time_note_comes_once_on_a_failing_run_and_counts_working_time(tmp_path: Path, monkeypatch):
    from loompa.aci import tools

    aci = ACI(tmp_path, test_command="npm test", allowed_paths=["tests/csp.test.js"])
    monkeypatch.setattr(tools, "run_command", _fake_run(TAP_FAIL.format(loc="tests/csp.test.js"), 1))
    aci.task_started = 0.0  # wall time long past: no longer what counts
    assert "[time]" not in await aci.tool_run_tests()
    aci.work_ms = 25 * 60_000
    first, again = await aci.tool_run_tests(), await aci.tool_run_tests()
    assert "worked 25 minutes" in first and "[time]" not in again
    monkeypatch.setattr(tools, "run_command", _fake_run("TAP version 13\nok 1 - x\n1..1\n# pass 1\n# fail 0\n", 0))
    aci.begin_task()
    aci.work_ms = 25 * 60_000
    assert "[time]" not in await aci.tool_run_tests()  # a green run carries no note


async def test_after_a_hang_each_file_runs_alone_and_the_one_that_hangs_is_named(tmp_path: Path, monkeypatch):
    from loompa.onboarding import greenfield

    monkeypatch.setattr(greenfield, "_node_supports", lambda flags: True)
    (tmp_path / "package.json").write_text('{"scripts": {"test": "node --test tests/"}}')
    (tmp_path / "tests").mkdir()
    for f in ("a.test.js", "b.test.js"):
        (tmp_path / "tests" / f).write_text("")

    async def run(cmd, cwd, timeout=900, on_output=None, idle_timeout=None):
        hung = cmd.endswith("tests/") or cmd.endswith("b.test.js")
        return SimpleNamespace(output="# Subtest: cobre o ovo\n", returncode=-9, timed_out=hung,
                               idle=hung, duration_ms=1000, stdout="", stderr="")

    monkeypatch.setattr(aci_tools, "run_command", run)
    aci = ACI(tmp_path, test_command="npm test")
    text = await aci.tool_run_tests()
    assert "nothing came out" in text and "Started and never finished: cobre o ovo" in text
    assert "tests/b.test.js hangs" in text and "tests/a.test.js" not in text.split("[isolated]")[1]
    assert "[isolated]" not in await aci.tool_run_tests()  # once per task: no second sweep
