"""The spec's rules are one text for the writer and the reviewer, and the checks code can make run
before the Product Owner reads a spec (plan 20.8, ADR-0056). No network."""

from __future__ import annotations

from pathlib import Path

from loompa.agents.product import SYSTEM as WRITER
from loompa.agents.product_owner import REVIEW_SYSTEM
from loompa.spec_rules import FACT_RULE, NFR_RULE, REGRESSION_RULE, SIZE_RULE, spec_problems
from test_engine import factory  # noqa: F401


def spec(criteria: list[str], edges: list[str] = (), extra: str = "") -> str:
    return (
        "# Spec\n\n## Critérios de aceitação (BDD)\n"
        + "\n".join(f"- {c}" for c in criteria)
        + "\n\n## Casos de borda\n"
        + "\n".join(f"- {e}" for e in edges)
        + f"\n\n{extra}\n"
    )


def test_writer_and_reviewer_quote_the_same_rules():
    for rule in (REGRESSION_RULE, SIZE_RULE, NFR_RULE, FACT_RULE):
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


def test_portuguese_adjectives_after_dependency_are_not_libraries(tmp_path: Path):
    # the real texts of tamagotchi S-103/S-104 (13/10): each one cost the spec a review round
    (tmp_path / "package.json").write_text('{"name": "x", "dependencies": {}}')
    texts = [
        "Restrição: sem dependência nova (Constituição §3).",
        "Nenhuma dependência nova: package.json mantém dependencies {}.",
        "O package.json não ganha dependência alguma.",
        "Não adicionar qualquer biblioteca externa.",
        "Adicionar bibliotecas ou dependências está fora do escopo.",
        "a biblioteca 'nova' citada na versão recusada é descartada",
        "nenhuma dependência foi acrescentada ao package.json",
    ]
    for text in texts:
        assert spec_problems(tmp_path, spec([], extra=text)) == [], text


def test_a_package_shaped_or_capitalised_name_is_still_a_library(tmp_path: Path):
    (tmp_path / "package.json").write_text('{"name": "x", "dependencies": {}}')
    for text, name in [
        ("Usar a biblioteca Phaser para o canvas.", "phaser"),
        ("Usar o pacote @testing-library/dom.", "@testing-library/dom"),
        ("Usar a dependência chart.js nos gráficos.", "chart.js"),
    ]:
        [problem] = spec_problems(tmp_path, spec([], extra=text))
        assert f"`{name}`" in problem


def _git_repo(root: Path, files: dict[str, str]) -> None:
    import subprocess

    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)


def test_a_criterion_citing_an_id_the_code_no_longer_has_is_a_problem(tmp_path: Path):
    # tamagotchi S-103 CA10 (13/10): `retorno-acoes` had been removed by S-057
    _git_repo(
        tmp_path,
        {
            "index.html": '<canvas id="tela-lcd"></canvas><div id="avisos"></div>'
            '<button id="btn-recomecar"></button>',
            "tests/velho.test.js": "// 'retorno-acoes' still mentioned by an old test",
        },
    )
    text = spec(
        [
            "Dado o index.html real carregado em DOM falso, quando o código procura os elementos, "
            "então cada um é encontrado (exemplos: o canvas com id 'tela-lcd', o elemento com id "
            "'avisos', o elemento com id 'retorno-acoes' e o botão com id 'btn-recomecar')"
        ]
    )
    [problem] = spec_problems(tmp_path, text)
    assert "`retorno-acoes`" in problem and "criterion 1" in problem


def test_names_the_story_creates_or_removes_are_not_stale(tmp_path: Path):
    _git_repo(tmp_path, {"src/app.js": "export const x = 1;\n"})
    text = spec(
        [
            "Dado o jogo, quando abre, então o novo botão 'btn-pausa' aparece.",
            "Dado a suíte, quando roda, então o arquivo `tests/s068_spec.test.js` não existe mais.",
            "Dado o build, quando roda, então `src/app.js` exporta x.",
        ]
    )
    assert spec_problems(tmp_path, text) == []


def test_a_cited_path_that_does_not_exist_is_a_problem(tmp_path: Path):
    _git_repo(tmp_path, {"src/app.js": "export const x = 1;\n"})
    text = spec(["Dado o módulo `src/aplicativo.js`, quando importado, então exporta x."])
    [problem] = spec_problems(tmp_path, text)
    assert "`src/aplicativo.js`" in problem


def test_a_greenfield_repository_is_not_checked_against_nothing(tmp_path: Path):
    text = spec([], extra="Usar a biblioteca `pandas`.")
    assert spec_problems(tmp_path, text) == []


async def test_the_code_gate_does_not_spend_the_product_owners_round(factory, monkeypatch):  # noqa: F811
    """S-103 (13/10): a false alarm of the code gate took the round, and the spec the Product Owner
    then refused went on to the plan. The gate has its own counter now."""
    from loompa.agents.base import AgentResult
    from loompa.agents.dryrun import dry_run_script
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.engine import build_route, load_state
    from loompa.engine.graph import node_spec_review
    from loompa.speckit import story_dir
    from test_engine import make_ctx, seed_story

    ctx = make_ctx(factory, dry_run_script)
    sid = seed_story(ctx, "Trocar teste de texto")
    st = load_state(ctx, sid)
    st.route = build_route("code")
    st.phase = "spec_review"
    spec_file = story_dir(ctx.root, sid).spec
    spec_file.parent.mkdir(parents=True, exist_ok=True)
    spec_file.write_text(spec(["Dado um saldo de 10, quando sacar 5, então o saldo é de"]))

    async def refuse(self, state):  # noqa: ANN001
        return AgentResult(ok=False, summary="critério sem origem")

    monkeypatch.setattr(ProductOwnerAgent, "review_spec", refuse)
    st = await node_spec_review(ctx, st)
    assert st.phase == "spec" and st.spec_check_rounds == 1 and st.spec_review_rounds == 0
    st.phase = "spec_review"  # the gate's round is spent: the Product Owner reads it now
    st = await node_spec_review(ctx, st)
    assert st.phase == "spec" and st.spec_review_rounds == 1  # and its refusal still sends it back
    await ctx.aclose()


def test_an_ellipsis_inside_quoted_screen_text_is_not_a_cut(tmp_path: Path):
    """tamagotchi SF-003 (14/10): the label 'Alimentando…' inside a criterion read as cut text."""
    text = spec(
        [
            "Dado a tela de abertura ativa aos 500 ms, quando o jogador aciona Alimentar, então a "
            "ação percorre o mesmo caminho de sempre (retorno 'Alimentando…' registrado) e nada é "
            "bloqueado"
        ]
    )
    assert spec_problems(tmp_path, text) == []
    assert any("cut off" in p for p in spec_problems(tmp_path, spec(["Dado A, então [...] B"])))


def test_a_criterion_that_fixes_a_colour_off_the_palette_is_a_spec_problem(tmp_path: Path):
    """tamagotchi SF-008 (14/10): CA26 asked for #D7CCB4 where the token said #F7F3EA."""
    import json

    from loompa.spec_rules import off_palette

    (tmp_path / ".loompa" / "design").mkdir(parents=True)
    (tmp_path / ".loompa" / "design" / "tokens.json").write_text(
        json.dumps({"color": {"surface": "#F7F3EA", "border": "#55504A"}})
    )
    criteria = [
        "Campo com --color-border: #55504A e --color-surface: #D7CCB4",
        "O campo usa var(--color-surface)",
    ]
    out = off_palette(tmp_path, criteria)
    assert len(out) == 1 and "criterion 1" in out[0] and "#d7ccb4" in out[0]
    assert off_palette(tmp_path / "nada", criteria) == []


def test_multilingual_spec_problems(tmp_path: Path):
    # English spec
    en_spec = (
        "# Spec\n\n## Acceptance criteria\n"
        "- Given a balance of 10, when withdraw 5, then balance is 5.\n"
        "- Given a balance of 0, when withdraw, then it rejects the\n"  # cut off
        "\n## Edge cases\n"
        "- Empty account.\n"
    )
    en_problems = spec_problems(tmp_path, en_spec)
    assert any("sentence cut off" in p for p in en_problems)

    # Spanish spec
    es_spec = (
        "# Spec\n\n## Criterios de aceptación\n"
        "- Dado un saldo de 10, cuando retira 5, entonces el saldo es 5.\n"
        "- Dado un saldo de 0, cuando retira, entonces el saldo es de\n"  # cut off
        "\n## Casos límite\n"
        "- Cuenta vacía.\n"
    )
    es_problems = spec_problems(tmp_path, es_spec)
    assert any("sentence cut off" in p for p in es_problems)


def test_a_sentence_closed_by_its_full_stop_is_not_cut(tmp_path: Path):
    """SP-047: "…só os cartões mudam de posição entre si." and "…reprova qualquer uma." were sent
    back as cut, their last word being a pronoun the connector list holds."""
    spec = (
        "# Spec\n\n## Critérios de aceitação\n"
        "- Os quatro cartões ficam na ordem fixa — só os cartões mudam de posição entre si.\n"
        "- Uma etiqueta de script no texto bruto, inclusive dentro de comentários, reprova qualquer uma.\n"
        "- O guia mostra o cuidado com\n"  # cut off
        "\n## Casos de borda\n- Página vazia.\n"
    )
    problems = [p for p in spec_problems(tmp_path, spec) if "cut off" in p]
    assert len(problems) == 1 and "cuidado com" in problems[0]
