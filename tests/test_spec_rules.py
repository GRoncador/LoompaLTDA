"""The spec's rules are one text for the writer and the reviewer, and the checks code can make run
before the Product Owner reads a spec (plan 20.8, ADR-0056). No network."""

from __future__ import annotations

from pathlib import Path

from loompa.agents.product import SYSTEM as WRITER
from loompa.agents.product_owner import REVIEW_SYSTEM
from loompa.spec_rules import NFR_RULE, REGRESSION_RULE, SIZE_RULE, spec_problems


def spec(criteria: list[str], edges: list[str] = (), extra: str = "") -> str:
    return (
        "# Spec\n\n## Critérios de aceitação (BDD)\n"
        + "\n".join(f"- {c}" for c in criteria)
        + "\n\n## Casos de borda\n"
        + "\n".join(f"- {e}" for e in edges)
        + f"\n\n{extra}\n"
    )


def test_writer_and_reviewer_quote_the_same_rules():
    for rule in (REGRESSION_RULE, SIZE_RULE, NFR_RULE):
        assert rule in WRITER
        assert rule in REVIEW_SYSTEM
    # the rules carry no braces: both prompts are formatted with the language
    for rule in (REGRESSION_RULE, SIZE_RULE, NFR_RULE):
        assert "{" not in rule and "}" not in rule


def test_the_contradiction_about_non_functional_requirements_is_gone():
    # the writer used to be told "usually none" and the reviewer demanded them: one text now
    assert "usually none" not in WRITER.lower()
    assert "a small change usually has none" in NFR_RULE


def test_a_clean_spec_has_no_problems(tmp_path: Path):
    text = spec(["Dado um saldo de 10, quando sacar 5, então o saldo é 5."], ["Saldo zero."])
    assert (
        spec_problems(
            tmp_path, text.replace("Saldo zero.", "Saldo zero, quando sacar, então recusa.")
        )
        == []
    )


def test_a_sentence_that_stops_on_a_connector_is_cut_off(tmp_path: Path):
    text = spec(["Dado um saldo de 10, quando sacar 5, então o saldo é de"])
    [problem] = spec_problems(tmp_path, text)
    assert "cut off" in problem and "write it whole" in problem


def test_a_missing_full_stop_alone_is_not_a_cut(tmp_path: Path):
    assert spec_problems(tmp_path, spec(["Dado A, quando B, então C"])) == []


def test_an_open_bracket_is_a_cut(tmp_path: Path):
    assert any(
        "cut off" in p for p in spec_problems(tmp_path, spec(["Dado (um saldo, quando sacar"]))
    )


def test_an_ellipsis_marks_text_that_was_cut(tmp_path: Path):
    text = spec(["Dado um saldo, quando sacar, então o sistema mostra…"])
    assert any("cut off" in p for p in spec_problems(tmp_path, text))


def test_an_edge_case_with_no_criterion_is_a_problem(tmp_path: Path):
    text = spec(
        ["Dado um pagamento válido, quando confirmado, então o recibo é gerado."],
        ["Valor negativo deve ser recusado pelo sistema de cobrança."],
    )
    [problem] = spec_problems(tmp_path, text)
    assert "no criterion covering it" in problem


def test_an_edge_case_a_criterion_covers_passes(tmp_path: Path):
    text = spec(
        ["Dado um valor negativo, quando confirmado, então o sistema recusa a cobrança."],
        ["Valor negativo deve ser recusado pelo sistema de cobrança."],
    )
    assert spec_problems(tmp_path, text) == []


def test_a_cited_library_the_project_does_not_declare_is_a_problem(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["fastapi"]\n')
    text = spec([], extra="Usar a biblioteca `pandas` para ler o extrato.")
    [problem] = spec_problems(tmp_path, text)
    assert "`pandas`" in problem and "constitution" in problem


def test_a_declared_or_constitution_library_passes(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["fastapi"]\n')
    (tmp_path / ".loompa").mkdir()
    (tmp_path / ".loompa" / "constitution.md").write_text("Permitidas: `httpx`.\n")
    text = spec([], extra="Usar a biblioteca fastapi e a biblioteca httpx.")
    assert spec_problems(tmp_path, text) == []


def test_a_greenfield_repository_is_not_checked_against_nothing(tmp_path: Path):
    text = spec([], extra="Usar a biblioteca `pandas`.")
    assert spec_problems(tmp_path, text) == []
