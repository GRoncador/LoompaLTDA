"""Duplication the story adds, measured in code (plan 20.3, ADR-0056)."""

from __future__ import annotations

from pathlib import Path

from loompa.duplication import added_lines, copied_blocks, duplication_issues, helpers_defined_again

BLOCK = [
    "def montar_pedido(itens, cliente):",
    "    total = 0",
    "    for item in itens:",
    "        total += item.preco * item.quantidade",
    "    desconto = calcular_desconto(cliente, total)",
    "    return {'total': total - desconto, 'cliente': cliente.id}",
    "",
    "# comentário que não entra na comparação",
]


def _write(root: Path, rel: str, lines: list[str]) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _diff(rel: str, lines: list[str], *, start: int = 1) -> str:
    body = "\n".join(f"+{line}" for line in lines)
    return (
        f"diff --git a/{rel} b/{rel}\n"
        f"--- a/{rel}\n+++ b/{rel}\n"
        f"@@ -0,0 +{start},{len(lines)} @@\n{body}\n"
    )


def test_added_lines_are_numbered_in_the_new_file():
    diff = (
        "diff --git a/src/a.py b/src/a.py\n"
        "--- a/src/a.py\n+++ b/src/a.py\n"
        "@@ -3,2 +3,3 @@\n"
        " keep\n"
        "-old\n"
        "+new one\n"
        "+new two\n"
        " tail\n"
    )
    assert added_lines(diff) == {"src/a.py": {4, 5}}


def test_a_block_copied_from_another_file_is_reported(tmp_path):
    _write(tmp_path, "src/pedidos.py", BLOCK)
    _write(tmp_path, "src/outro.py", ["x = 1", *BLOCK])
    diff = _diff("src/outro.py", ["x = 1", *BLOCK], start=1)

    issues = copied_blocks(tmp_path, diff)

    assert len(issues) == 1
    assert issues[0].path == "src/outro.py"
    assert issues[0].rule == "copied_block"
    assert not issues[0].blocking
    assert "`src/pedidos.py` lines 1–6" in issues[0].detail


def test_a_copy_that_only_changes_indentation_and_comments_still_matches(tmp_path):
    _write(tmp_path, "src/pedidos.py", BLOCK)
    reindented = [
        "    def montar_pedido(itens, cliente):",  # indented one level more
        "        total = 0",
        "# outro comentário",
        "        for item in itens:",
        "            total += item.preco * item.quantidade",
        "        desconto = calcular_desconto(cliente, total)",
        "        return {'total': total - desconto, 'cliente': cliente.id}",
    ]
    _write(tmp_path, "src/copia.py", ["", *reindented])

    issues = copied_blocks(tmp_path, _diff("src/copia.py", ["", *reindented]))

    assert [i.path for i in issues] == ["src/copia.py"]


def test_a_short_repeat_is_not_reported(tmp_path):
    _write(tmp_path, "src/a.py", ["def f():", "    return 1", "    pass"])
    _write(tmp_path, "src/b.py", ["def g():", "    return 1", "    pass"])
    assert (
        copied_blocks(tmp_path, _diff("src/b.py", ["def g():", "    return 1", "    pass"])) == []
    )


def test_lines_the_diff_does_not_add_are_not_reported(tmp_path):
    # the copy existed before the story: the story did not write it, so it is not the story's debt
    _write(tmp_path, "src/pedidos.py", BLOCK)
    _write(tmp_path, "src/outro.py", BLOCK)
    diff = _diff("src/outro.py", ["x = 1"], start=20)  # the diff touches another line only

    assert copied_blocks(tmp_path, diff) == []


def test_a_second_copy_inside_the_same_file_is_reported_against_the_first(tmp_path):
    _write(tmp_path, "src/pedidos.py", BLOCK)
    _write(tmp_path, "src/outro.py", BLOCK + BLOCK)
    issues = copied_blocks(tmp_path, _diff("src/outro.py", [*BLOCK, *BLOCK]))
    # the first copy repeats pedidos.py; the second repeats the first copy, and is the one flagged
    assert [i.detail.split(":")[0] for i in issues] == [
        "lines 1–6 repeat `src/pedidos.py` lines 1–6",
        "lines 9–14 repeat `src/outro.py` lines 1–6",
    ]


def test_a_helper_already_in_two_test_files_is_reported_when_defined_again(tmp_path):
    fake = ["const criarArmazenamentoFake = () => ({ itens: [] });", "module.exports = {};"]
    _write(tmp_path, "tests/a.test.js", fake)
    _write(tmp_path, "tests/b.test.js", fake)
    new = ["const criarArmazenamentoFake = () => ({ itens: [] });", "test('x', () => {});"]
    _write(tmp_path, "tests/c.test.js", new)

    issues = helpers_defined_again(tmp_path, _diff("tests/c.test.js", new))

    assert len(issues) == 1
    # no shared module has it yet: importing a .test.js would run its tests again, so the copy is
    # recorded for later instead of holding the task (tamagotchi S-103, 13/10)
    assert issues[0].rule == "helper_without_module"
    assert "`criarArmazenamentoFake`" in issues[0].detail
    assert "2 other test files" in issues[0].detail


def test_a_helper_a_shared_module_has_is_imported_from_there(tmp_path):
    fake = ["export const criarArmazenamentoFake = () => ({ itens: [] });"]
    _write(tmp_path, "tests/helpers/fakes.js", fake)
    new = ["const criarArmazenamentoFake = () => ({ itens: [] });", "test('x', () => {});"]
    _write(tmp_path, "tests/c.test.js", new)
    [issue] = helpers_defined_again(tmp_path, _diff("tests/c.test.js", new))
    assert issue.rule == "helper_defined_again" and "tests/helpers/fakes.js" in issue.detail


def test_a_local_variable_with_an_arrow_in_its_arguments_is_not_a_helper(tmp_path):
    """SF-060 (SP-040): `const jogo = criarJogo({ agora: () => instante })`, a local variable in
    a function of the new test and of the shared module, was taken for a helper defined again;
    the task's self-check ran 50 minutes over it and the task climbed."""
    shared = [
        "export function abrirJogo(armazenamento) {",
        "  const jogo = criarJogo({ armazenamento, agora: () => INSTANTE });",
        "  return { jogo };",
        "}",
    ]
    _write(tmp_path, "tests/helpers/escolha_inicio.js", shared)
    new = [
        "function abrirPeloBoot({ instante }) {",
        "  const jogo = criarJogo({ armazenamento, agora: () => instante });",
        "  return { jogo };",
        "}",
        "test('x', () => {});",
    ]
    _write(tmp_path, "tests/c.test.js", new)
    assert helpers_defined_again(tmp_path, _diff("tests/c.test.js", new)) == []
    # a top-level constant whose value is not a function is not a helper either
    flat = ["const jogo = criarJogo({ agora: () => 1 });", "test('x', () => {});"]
    _write(tmp_path, "tests/helpers/outro.js", ["export const jogo = criarJogo({ agora: () => 1 });"])
    _write(tmp_path, "tests/d.test.js", flat)
    assert helpers_defined_again(tmp_path, _diff("tests/d.test.js", flat)) == []


def test_a_helper_in_one_other_file_is_not_reported(tmp_path):
    _write(tmp_path, "tests/a.test.js", ["const criarFake = () => ({});"])
    new = ["const criarFake = () => ({});"]
    _write(tmp_path, "tests/b.test.js", new)
    assert helpers_defined_again(tmp_path, _diff("tests/b.test.js", new)) == []


def test_a_python_helper_is_checked_the_same_way(tmp_path):
    _write(tmp_path, "tests/test_a.py", ["def _registrar(x):", "    return x"])
    _write(tmp_path, "tests/test_b.py", ["def _registrar(x):", "    return x"])
    new = ["def _registrar(x):", "    return x", "", "def test_c():", "    assert _registrar(1)"]
    _write(tmp_path, "tests/test_c.py", new)
    issues = duplication_issues(tmp_path, _diff("tests/test_c.py", new))
    assert [i.rule for i in issues] == ["helper_without_module"]


def test_product_code_is_not_a_helper_check(tmp_path):
    _write(tmp_path, "src/a.py", ["def util(x):", "    return x"])
    _write(tmp_path, "src/b.py", ["def util(x):", "    return x"])
    _write(tmp_path, "src/c.py", ["def util(x):", "    return x"])
    assert (
        helpers_defined_again(tmp_path, _diff("src/c.py", ["def util(x):", "    return x"])) == []
    )


def test_a_copy_whose_other_file_the_story_may_not_write_is_left_for_later():
    """SP-048: SF-069 and SF-070 each paid a fix round for a copy of a file outside their paths,
    which the hygiene had said to leave. The split is the same for the Worker and the review."""
    from loompa.agents.inspector import JUDGE_SYSTEM
    from loompa.duplication import reachable
    from loompa.hygiene import HygieneIssue

    out = HygieneIssue("tests/b.test.js", "copied_from_test", False, "x", others=("tests/old.test.js",))
    helper = HygieneIssue("tests/b.test.js", "copied_from_test", False, "y", others=("tests/helpers/f.js",))
    plain = HygieneIssue("src/b.js", "copied_block", False, "z")
    mergeable, left = reachable([out, helper, plain], ["src/b.js", "tests/b.test.js"])
    assert mergeable == [helper, plain] and left == [out]
    assert reachable([out], None) == ([out], [])  # no fence: everything is the story's
    assert "leave for a later story" in " ".join(JUDGE_SYSTEM.split())
