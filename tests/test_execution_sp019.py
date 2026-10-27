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
    async def run(cmd, cwd, timeout=900, on_output=None):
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
    import time

    monkeypatch.setattr(
        aci_tools, "run_command", _fake_run(TAP_FAIL.format(loc="tests/abertura.test.js"))
    )
    aci = ACI(tmp_path, test_command="npm test", allowed_paths=["tests/sw_pwa.test.js", "sw.js"])
    aci.task_started = time.monotonic() - 25 * 60
    text = await aci.tool_run_tests()
    assert "[outside your files]" in text and "tests/abertura.test.js" in text
    assert "[time] This task has run 25 minutes" in text


def test_a_new_protection_is_a_feature_with_the_security_marker():
    assert "a new protection the product never had" in KIND_RULE
    assert "content security policy" in CLASSIFY_SYSTEM
