"""The automatic checks that refused right work in tamagotchi SP-019 (15/10), and the bookkeeping
that lets a check that is mostly wrong stop refusing. No network: real git in tmp folders."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

from loompa import gates
from loompa.hygiene import scan_diff, weak_tests
from loompa.hygiene import tests_to_trim as trim_note
from loompa.plan_check import edits_of_missing_files
from loompa.reuse import reuse_problems
from loompa.risk import touches_infra
from loompa.spec_rules import spec_problems


def _repo(root: Path, files: dict[str, str]) -> Path:
    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    return root


def _spec(*criteria: str) -> str:
    return "# Spec\n\n## Critérios de aceitação (BDD)\n" + "".join(f"- {c}\n" for c in criteria)


def _diff(path: str, added: list[str], *, new: bool = True, removed: list[str] = ()) -> str:
    head = f"diff --git a/{path} b/{path}\n" + ("new file mode 100644\n" if new else "")
    body = "".join(f"-{r}\n" for r in removed) + "".join(f"+{a}\n" for a in added)
    return head + f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n" + body


# ------------------------------------------------------------------------------ spec checks
def test_a_capital_letter_ending_a_sentence_is_a_name_not_a_cut_article(tmp_path: Path):
    text = _spec(
        "Dado o apelido '👨‍👩‍👧‍👦AAAA', quando normalizado, então o resultado é "
        "'👨‍👩‍👧‍👦AAA' (o emoji inteiro seguido de 19 letras A)."
    )
    assert spec_problems(tmp_path, text) == []
    assert spec_problems(tmp_path, _spec("Dado um saldo, quando sacar, então o saldo é de"))


def test_names_the_repository_has_test_data_and_standard_names_are_not_stale(tmp_path: Path):
    _repo(
        tmp_path,
        {
            "index.html": "<p id='saudacao'></p>",
            "package.json": '{"scripts": {"test": "node --test tests/"}}',
            "tests/suite_sem_registros.test.js": "// a test file",
        },
    )
    text = _spec(
        # a test file the story deletes, cited by its bare name (SF-013)
        "Dado que tests/corte.test.js lista 'suite_sem_registros.test.js', quando a história é "
        "aplicada, então o nome sai da lista",
        # test data handed to a call (SF-002)
        "Dado o fake compartilhado, quando um teste chama setItem('chave-x', 'valor-y'), então "
        "getItem devolve o valor",
        # a standard header and a key path (SB-003, SF-016)
        "Dado o servidor, quando GET / responde, então traz `Content-Security-Policy` e "
        "`scripts.test` continua igual",
    )
    assert spec_problems(tmp_path, text) == []


def test_a_name_the_story_keeps_out_is_not_stale_and_a_gone_id_still_is(tmp_path: Path):
    _repo(tmp_path, {"index.html": "<p id='saudacao'></p>"})
    absent = _spec("Dado a política, quando lida, então é script-src 'self', sem 'unsafe-inline'")
    assert spec_problems(tmp_path, absent) == []
    gone = _spec("Dado o index.html, quando carregado, então o id 'retorno-acoes' é encontrado")
    assert any("retorno-acoes" in p for p in spec_problems(tmp_path, gone))


def test_a_criterion_asking_for_a_factory_record_is_refused(tmp_path: Path):
    text = _spec("Dado o fim da história, quando lido, então .loompa/decisions/ tem o ADR-0008")
    assert any("factory record" in p for p in spec_problems(tmp_path, text))


# ------------------------------------------------------------------------------ plan checks
def test_an_import_path_relative_to_the_tests_is_not_a_missing_file(tmp_path: Path):
    _repo(tmp_path, {"tests/helpers/falsos.js": "export {}", "tests/a.test.js": ""})
    task = "Em tests/a.test.js, ajustar o import de ./helpers/falsos.js para a nova função"
    assert edits_of_missing_files(tmp_path, [task]) == []
    assert edits_of_missing_files(tmp_path, ["Ajustar src/nada.js para a nova função"])


def test_a_reuse_entry_naming_several_symbols_is_checked_one_by_one(tmp_path: Path):
    (tmp_path / "servidor.js").write_text(
        "export function criarServidor() {}\nexport function iniciarServidor() {}\n"
    )
    ok = [{"symbol": "criarServidor/iniciarServidor", "path": "servidor.js", "use": ""}]
    assert reuse_problems(tmp_path, ok) == []
    bad = [{"symbol": "criarServidor, pararServidor", "path": "servidor.js", "use": ""}]
    [problem] = reuse_problems(tmp_path, bad)
    assert "pararServidor" in problem


def test_infra_is_whole_names_and_includes_manifests_and_publication():
    assert not touches_infra(["tests/ciclo_imports.test.js", "src/deployer.py", "cdn.js"])
    for path in ("publicacao.json", "package.json", "loompa.run.yaml", "ci/run.sh", "Dockerfile"):
        assert touches_infra([path]), path


# ------------------------------------------------------------------------------ hygiene
def test_the_runner_quoted_in_a_comment_or_an_absence_check_is_not_running_the_suite():
    lines = [
        "// nem sub-suíte ['--test', 'tests/'] aqui",
        "const ARG_RUNNER = '--test';",
        "assert.doesNotMatch(texto, /spawnSync\\(process.execPath, \\['--test'/);",
    ]
    assert not [i for i in scan_diff(_diff("tests/corte.test.js", lines)) if i.rule == "runs_suite"]
    spawn = ["const r = spawnSync(process.execPath, ['--test', 'tests/']);"]
    assert [i for i in scan_diff(_diff("tests/x.test.js", spawn)) if i.rule == "runs_suite"]


def test_test_size_is_net_of_the_tests_the_story_removes():
    removed = _diff("tests/velho.test.js", [], new=False, removed=["x"] * 700)
    added = _diff("tests/helpers/codigo.js", ["y"] * 174)
    assert trim_note(removed + added) == ""
    assert not [f for f in weak_tests(removed + added) if "lines of tests" in f["text"]]


def test_a_guard_that_sweeps_other_tests_for_names_is_a_finding():
    lines = [
        "const nomes = readdirSync(DIR_TESTS).filter((n) => n.endsWith('.test.js'));",
        "assert.ok(!texto.includes('higiene_suite.test.js'));",
        "assert.ok(!texto.includes('suite_sem_registros.test.js'));",
        "it('x', () => {});",
    ]
    found = weak_tests(_diff("tests/corte_sf013.test.js", lines))
    assert any("other test files' source" in f["text"] for f in found)


# ------------------------------------------------------------------------------ bookkeeping
class _Store:
    def __init__(self):
        self.events: list[dict] = []

    def events_of_type(self, factory, type_, limit=2000):
        return [e for e in self.events if e["type"] == type_]


def test_a_prose_rule_mostly_contested_stops_refusing_and_facts_never_do():
    store = _Store()

    def emit(type_, **payload):
        store.events.append({"type": type_, "payload": payload})

    ctx = SimpleNamespace(emit=emit)
    cut = "sentence cut off in the spec: “…letras A).”; write it whole"
    records = "criterion 2 asks for a factory record (a file under .loompa/ …)"
    for story in ("S-1", "S-2", "S-3", "S-4"):  # ADR-0064 §4: across stories
        gates.record_outcomes(ctx, story, "spec", [cut, records], [cut, records])
    assert gates.demoted(store, "f", "spec") == {"cut"}
    refuse, notes = gates.split(store, "f", "spec", [cut, records])
    assert refuse == [records] and notes == [cut]
    assert gates.precision(store, "f")[("spec", "cut")] == {"fired": 4, "kept": 4, "stories": 4}


def test_factory_health_names_a_check_whose_alarms_are_mostly_kept():
    from loompa.factory_health import gate_precision

    events = [
        {
            "id": i,
            "story_id": "S-1",
            "payload": {"gate": "spec", "rule": "stale_name", "kept": i < 3},
        }
        for i in range(4)
    ]
    window = SimpleNamespace(of=lambda *types: events if "gate.outcome" in types else [])
    [finding] = gate_precision(window)
    assert finding.key == "spec:stale_name" and "3 de 4" in finding.detail


def test_a_new_module_brings_the_files_that_list_its_siblings_into_the_plan(tmp_path: Path):
    from loompa.plan_check import registries_left_out

    mods = ["apelido", "casca", "idade"]
    _repo(
        tmp_path,
        {
            **{f"src/{m}.js": "export {}" for m in mods},
            "sw.js": "const ARQUIVOS = [" + ",".join(f"'./src/{m}.js'" for m in mods) + "];",
            "tests/sw_pwa.test.js": "const ESPERADOS = ["
            + ",".join(f"'./src/{m}.js'" for m in mods)
            + "];",
            # documents that list the modules are not registries (ADR-0063 §5, SP-021)
            "specs/S-068/baseline_metricas.md": "\n".join(f"- src/{m}.js" for m in mods),
            "docs/modulos.md": "\n".join(f"- src/{m}.js" for m in mods),
        },
    )
    task = "Criar src/abertura.js com os quadros da abertura e o teste tests/abertura.test.js"
    problems = registries_left_out(tmp_path, [task], ["src/abertura.js", "tests/abertura.test.js"])
    assert any("sw.js" in p for p in problems) and any("sw_pwa.test.js" in p for p in problems)
    assert not any(".md" in p for p in problems)
    files = ["src/abertura.js", "sw.js", "tests/sw_pwa.test.js"]
    assert registries_left_out(tmp_path, [task], files) == []


def test_every_registry_is_named_in_one_round_whatever_the_spelling(tmp_path: Path):
    """SP-045 (finding 294): the check told 4 of SF-064D's 6 registries, the plan ran out of
    rounds, and the Worker stopped at the fence on the 2 it was never told; "./src/x.js" and
    "src/x.js" in the tasks made it say each one twice."""
    from loompa.plan_check import registries_left_out

    mods = ["apelido", "casca", "idade"]
    listing = "[" + ",".join(f"'./src/{m}.js'" for m in mods) + "]"
    lists = ["sw.js", *(f"tests/lista_{i}.test.js" for i in range(5))]
    _repo(
        tmp_path,
        {**{f"src/{m}.js": "export {}" for m in mods}, **{f: f"const A = {listing};" for f in lists}},
    )
    tasks = [
        "Criar ./src/abertura.js com os quadros da abertura",
        "Criar src/abertura.js e ligar na página",
    ]
    problems = registries_left_out(tmp_path, tasks, ["src/abertura.js"])
    assert len(problems) == len(lists)
    assert all(any(f", and {f} lists" in p for p in problems) for f in lists)
    assert not any("./src/abertura.js" in p for p in problems)


def test_decision_numbers_follow_the_highest_and_never_repeat(tmp_path: Path):
    from loompa.agents.architect import _claim_number

    for name in ("0001-a.md", "0002-b.md", "0006-c.md", "0007-d.md"):
        (tmp_path / name).write_text("x")
    path, n = _claim_number(tmp_path, "sf-016-acessibilidade", "# ADR-{n:04d}: t\n")
    assert n == 8 and path.name == "0008-sf-016-acessibilidade.md"
    assert path.read_text().startswith("# ADR-0008: t")
    _, again = _claim_number(tmp_path, "sf-014-privacidade", "# ADR-{n:04d}: t\n")
    assert again == 9


def test_the_test_summary_carries_the_runs_time_and_what_it_skipped():
    from loompa.aci.filters import summarize_tests

    tap = (
        "TAP version 13\nok 1 - AC6 — zero violação do axe # SKIP dependência ausente\n"
        "ok 2 - outro\n1..2\n# tests 2\n# pass 1\n# fail 0\n# skipped 1\n"
        "# duration_ms 1791.26\n"
    )
    s = summarize_tests(tap, 0)
    assert s.seconds is not None and abs(s.seconds - 1.79) < 0.01
    text = s.compact()
    assert "in 1.8 s" in text and "not verified" in text and "AC6" in text


def test_a_test_pinning_a_files_whole_list_is_planned_when_the_plan_adds_to_it(tmp_path: Path):
    """ADR-0063 §5 (tamagotchi SP-021): a new storage key and a new card id broke 17 tests that
    compare every key or id at once; SF-023 asked the founder three times. The plan now names them."""
    from loompa.plan_check import closed_sets_left_out

    _repo(
        tmp_path,
        {
            "index.html": '<p id="resumo-volta"></p><p id="saudacao"></p><p id="aviso"></p>',
            "tests/estrutura.test.js": "assert.deepEqual(ids, ['aviso', 'resumo-volta', 'saudacao']);",
            "tests/outro.test.js": "assert.equal(ids.length > 0, true);",
        },
    )
    task = 'index.html: acrescentar <section id="cartao-diario"> antes dos botões'
    problems = closed_sets_left_out(tmp_path, [task], ["index.html"])
    assert len(problems) == 1 and problems[0].startswith("tests/estrutura.test.js pins")
    assert "cartao-diario" in problems[0]
    assert closed_sets_left_out(tmp_path, [task], ["index.html", "tests/estrutura.test.js"]) == []
    # nothing new: no warning
    assert closed_sets_left_out(tmp_path, ['index.html: mudar o texto de id="aviso"'], []) == []
    # SP-031: a value the plan calls test data is not a value the product gets
    data = ("index.html: a escolha valida o id contra o catálogo. Testes com 'carcaca999': "
            "carcaca999 é dado de teste (id inválido), não opção do index.html")
    assert closed_sets_left_out(tmp_path, [data], ["index.html"]) == []
    assert closed_sets_left_out(tmp_path, ["index.html: rejeitar '<script>alert(1)</script>'"], ["index.html"]) == []
    # SF-059 (SP-039): the task quotes a test nickname; the plan, not the task, says it is test data
    kiki = "index.html: testar o apelido 'Kiki' com caractere fora da fonte"
    assert closed_sets_left_out(tmp_path, [kiki], ["index.html"])
    plan = "- 'Kiki' é dado de teste (apelido com caractere fora da fonte) e permanece como está."
    assert closed_sets_left_out(tmp_path, [kiki], ["index.html"], plan) == []


def test_a_new_test_comparing_a_whole_inventory_is_told_at_the_task_that_writes_it(tmp_path: Path):
    """Cost analysis of November, F1 (13.5% of the spend): the factory wrote tests that pin a
    product file's whole list, and every later story that added one item broke them."""
    from loompa.hygiene import closed_list_tests

    _repo(tmp_path, {"index.html": '<p id="aviso"></p><p id="saudacao"></p><p id="diario"></p><p id="album"></p>'})
    pinned = (
        "diff --git a/tests/ids.test.js b/tests/ids.test.js\nnew file mode 100644\n"
        "--- /dev/null\n+++ b/tests/ids.test.js\n@@ -0,0 +1,1 @@\n"
        "+assert.deepEqual(ids, ['album', 'aviso', 'diario', 'saudacao']);\n"
    )
    (issue,) = closed_list_tests(tmp_path, pinned)
    assert issue.rule == "closed_list" and not issue.blocking and "index.html" in issue.detail
    present = pinned.replace("assert.deepEqual(ids, ['album', 'aviso', 'diario', 'saudacao'])",
                             "assert.ok(ids.includes('album'))")
    assert closed_list_tests(tmp_path, present) == []
    data = pinned.replace("assert.deepEqual(ids, ", "const nomes = (").replace(");", ");")
    assert closed_list_tests(tmp_path, data) == []  # a fixture list, not a comparison


def test_a_task_that_needs_a_file_a_later_task_creates_is_told_to_swap(tmp_path: Path):
    """Cost analysis of November, F10: a task that depends on a file a later task creates."""
    _repo(tmp_path, {"README.md": "x"})
    tasks = ["Ajustar src/festa.js para a nova janela", "Criar src/festa.js com decidirFesta"]
    (problem,) = edits_of_missing_files(tmp_path, tasks)
    assert "task 2 creates later" in problem and "put task 2 first" in problem


def test_summarize_go_and_cargo_tests():
    from loompa.aci.filters import summarize_lint, summarize_tests

    # Go test
    go_out = (
        "=== RUN   TestPass\n"
        "--- PASS: TestPass (0.01s)\n"
        "=== RUN   TestFail\n"
        "--- FAIL: TestFail (0.02s)\n"
        "    foo_test.go:12: expected 4, got 2\n"
        "FAIL\n"
        "FAIL\tmypkg\t0.035s\n"
    )
    s_go = summarize_tests(go_out, 1)
    assert s_go.tool == "go:test" and not s_go.ok
    assert s_go.passed == 1 and s_go.failed == 1
    assert any("TestFail" in f.name for f in s_go.failures)

    # Cargo test
    cargo_out = (
        "running 3 tests\n"
        "test tests::test_add ... ok\n"
        "test tests::test_bad ... FAILED\n"
        "test tests::test_skip ... ignored\n"
        "\n"
        "test result: FAILED. 1 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out; finished in 0.05s\n"
    )
    s_cargo = summarize_tests(cargo_out, 1)
    assert s_cargo.tool == "cargo:test" and not s_cargo.ok
    assert s_cargo.passed == 1 and s_cargo.failed == 1 and s_cargo.skipped == 1

    # Unix compiler / linter diagnostics
    lint_out = "main.go:14:2: undefined: foo\nsrc/lib.rs:22:5: error: cannot find value `x`"
    s_lint = summarize_lint(lint_out, 1)
    assert len(s_lint.issues) == 2
    assert "main.go:14 undefined: foo" in s_lint.issues[0]
    assert "src/lib.rs:22 cannot find value `x`" in s_lint.issues[1]
