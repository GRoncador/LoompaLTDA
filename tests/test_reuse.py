"""Reuse before writing (plan 20.2, ADR-0056): the plan names existing code, the gate checks the
names in the repository, and the repository map shows signatures and shared test helpers."""

from __future__ import annotations

from pathlib import Path

from loompa.agents.base import repo_outline
from loompa.plan_check import check_plan
from loompa.reuse import (
    MAX_REUSE,
    reuse_bullets,
    reuse_entries,
    reuse_problems,
    signature_map,
)
from loompa.speckit.artifacts import render_plan


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _repo(tmp_path: Path) -> Path:
    _write(
        tmp_path,
        "src/store.py",
        "class Store:\n"
        "    def save(self, row):\n"
        "        return row\n"
        "\n"
        "def load(path: str) -> dict:\n"
        "    total = 0\n"
        "    return {}\n",
    )
    _write(tmp_path, "src/util.js", "export function formatar(valor) {\n  return valor;\n}\n")
    _write(
        tmp_path,
        "tests/test_a.py",
        "def criar_fake():\n    return 1\n\ndef test_x():\n    assert criar_fake() == 1\n",
    )
    _write(
        tmp_path,
        "tests/test_b.py",
        "def criar_fake():\n    return 2\n\ndef test_y():\n    assert criar_fake() == 2\n",
    )
    _write(tmp_path, "tests/test_c.py", "def so_aqui():\n    return 3\n")
    _write(
        tmp_path,
        "tests/casca.test.js",
        "const criarArmazenamentoFake = () => ({});\nfunction montarCenario() {}\n"
        "const valor = 3;\n",
    )
    _write(
        tmp_path,
        "tests/outro.test.js",
        "const criarArmazenamentoFake = () => ({});\nfunction montarCenario() {}\n"
        "  const local = 1;\n",
    )
    return tmp_path


def test_entries_are_cleaned_and_capped():
    raw = [
        {"symbol": " load ", "path": "./src/store.py", "use": "reads rows"},
        {"symbol": "", "path": "src/x.py"},  # no symbol: dropped
        "not a dict",
        {"symbol": "save", "path": ""},  # no path: dropped
        *({"symbol": f"f{i}", "path": "a.py"} for i in range(20)),
    ]
    out = reuse_entries(raw)
    assert out[0] == {"symbol": "load", "path": "src/store.py", "use": "reads rows"}
    assert len(out) == MAX_REUSE
    assert reuse_entries(None) == []
    assert reuse_entries("load") == []


def test_names_that_the_repository_has_pass(tmp_path):
    repo = _repo(tmp_path)
    entries = [
        {"symbol": "load", "path": "src/store.py", "use": ""},
        {"symbol": "Store.save", "path": "src/store.py", "use": ""},  # the method's last name
        {"symbol": "formatar", "path": "src/util.js", "use": ""},
    ]
    assert reuse_problems(repo, entries) == []


def test_a_missing_file_and_a_missing_symbol_are_problems(tmp_path):
    repo = _repo(tmp_path)
    problems = reuse_problems(
        repo,
        [
            {"symbol": "load", "path": "src/nope.py", "use": ""},
            {"symbol": "carregar", "path": "src/store.py", "use": ""},
        ],
    )
    assert len(problems) == 2
    assert "`src/nope.py` is not in the repository" in problems[0]
    assert "`carregar` is not defined in `src/store.py`" in problems[1]


def test_a_reuse_problem_sends_the_plan_back_through_the_gate(tmp_path):
    repo = _repo(tmp_path)
    report = check_plan(
        repo,
        acceptance=[],
        files=["src/store.py"],
        tasks=[],
        plan_md="",
        reuse=[{"symbol": "carregar", "path": "src/store.py", "use": ""}],
    )
    assert any("carregar" in p for p in report.problems)
    clean = check_plan(repo, acceptance=[], files=[], tasks=[], plan_md="", reuse=[])
    assert clean.ok


def test_the_plan_section_lists_what_to_reuse():
    bullets = reuse_bullets([{"symbol": "load", "path": "src/store.py", "use": "lê as linhas"}])
    text = render_plan(
        story_id="S-1",
        title="t",
        approach="a",
        files=["src/store.py"],
        contracts="",
        risks=[],
        precedents=[],
        reuse=bullets,
    )
    assert "## Reuso (código que já existe)\n- `load` em `src/store.py`: lê as linhas" in text
    empty = render_plan(
        story_id="S-1", title="t", approach="a", files=[], contracts="", risks=[], precedents=[]
    )
    assert "nenhum código existente a reaproveitar" in empty


def test_the_map_shows_top_level_code_and_shared_helpers_only(tmp_path):
    repo = _repo(tmp_path)
    text = signature_map(repo)

    assert "src/store.py" in text
    assert "def load(path: str) -> dict:" in text
    assert "class Store:" in text
    assert "def save" not in text  # a method, not a module-level name
    assert "total = 0" not in text  # a local
    assert "function formatar(valor) {" in text
    # helpers that more than one test file defines; a single-file helper and the locals are left out
    assert "- criarArmazenamentoFake: 2 files" in text
    assert "- montarCenario: 2 files" in text
    assert "so_aqui" not in text
    assert "const valor" not in text
    assert "const local" not in text


def test_the_map_respects_its_budget(tmp_path):
    body = "".join(f"def f{i}(a, b, c, d, e, f, g):\n    return 1\n\n" for i in range(400))
    _write(tmp_path, "big.py", body)

    text = signature_map(tmp_path, budget=600)

    assert len(text) < 900
    assert "…" in text


def test_the_outline_carries_the_map(tmp_path):
    repo = _repo(tmp_path)
    outline = repo_outline(repo)
    assert "src/store.py" in outline
    assert "## Test helpers defined in more than one test file" in outline


def test_an_empty_repository_has_no_map(tmp_path):
    assert signature_map(tmp_path) == ""
