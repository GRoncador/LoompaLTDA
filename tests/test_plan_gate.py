"""ADR-0026: the plan's own gate — checks in code between `plan` and `dev`, a review call only
when the plan asks for one, and the plan promoting a story intake under-labelled."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loompa.agents.dryrun import dry_run_script, role_of
from loompa.engine import Scheduler, load_state
from loompa.engine.phases import build_route
from loompa.engine.state import Autonomy, Complexity, StoryKind
from loompa.factory import Factory
from loompa.llm import Message
from loompa.plan_check import check_plan
from test_engine import factory, make_ctx, seed_story  # noqa: F401
from test_preflight import PLAN, SPEC

# ------------------------------------------------------------------- the checks in code


def test_a_criterion_with_no_planned_test_is_a_problem(tmp_path: Path):
    plan = "## Rastreabilidade\n- Critério 1 → tests/t.py::test_a\n- Critério 2 → **sem teste planejado**\n"
    report = check_plan(
        tmp_path,
        acceptance=["a", "b"],
        files=["app/"],
        tasks=["Criar app/x.py"],
        plan_md=plan,
    )
    assert report.problems == ["acceptance criterion 2 has no test planned for it"]
    assert not report.ok


def test_a_criterion_the_traceability_skipped_is_a_problem(tmp_path: Path):
    report = check_plan(
        tmp_path,
        acceptance=["a", "b", "c"],
        files=["app/"],
        tasks=["Criar app/x.py"],
        plan_md="- Critério 1 → tests/t.py::test_a\n",
    )
    assert report.problems == [
        "acceptance criterion 2 is missing from the plan's traceability",
        "acceptance criterion 3 is missing from the plan's traceability",
    ]


def test_a_change_the_program_never_runs_is_traced_to_the_review(tmp_path: Path):
    """tamagotchi S-051 (plan 12.1): four stale comments, and 185 lines of tests that read the
    test file as text, because the gate wanted a test per criterion."""
    plan = (
        "- Critério 1 → review: os comentários citam y 61..120\n"
        "- Critério 2 → tests/consequencias.test.js (a suíte continua verde)\n"
    )

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "consequencias.test.js").write_text("// y 56..66\n")

    def problems(files: list[str]) -> list[str]:
        return check_plan(
            tmp_path,
            acceptance=["a", "b"],
            files=files,
            tasks=["Editar os comentários de tests/consequencias.test.js"],
            plan_md=plan,
        ).problems

    assert problems(["tests/consequencias.test.js"]) == []
    assert problems(["README.md", "tests/"]) == []
    assert problems(["tests/consequencias.test.js", "src/sprites.js"]) == [
        "acceptance criterion 1 is traced to the review, but the story changes product code: "
        "plan a test for it"
    ]
    from loompa.agents.architect import SIMPLE_SYSTEM, SYSTEM

    for prompt in (SYSTEM, SIMPLE_SYSTEM):
        assert "review: <what the diff must show>" in " ".join(prompt.split())


def test_a_task_that_names_no_file_is_a_problem(tmp_path: Path):
    report = check_plan(
        tmp_path,
        acceptance=[],
        files=["app/"],
        tasks=["Criar app/x.py com o cálculo", "Rodar a suíte e conferir o resultado"],
        plan_md="",
    )
    assert report.problems == ["task 2: names no file (Rodar a suíte e conferir o resultado)"]


def test_changing_a_file_that_does_not_exist_is_a_problem_but_creating_one_is_not(tmp_path: Path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "calc.py").write_text("x = 1\n")
    report = check_plan(
        tmp_path,
        acceptance=[],
        files=["app/"],
        tasks=[
            "Ajustar app/calc.py para somar",  # exists
            "Criar app/novo.py com o parser",  # new file: not a problem
            "Atualizar app/antigo.py para usar o parser",  # changes what is not there
            "Sem tocar em app/legado.py, escrever app/outro.py",  # explicitly left alone
        ],
        plan_md="",
    )
    assert report.problems == ["task 3 changes app/antigo.py, which is not in the repository"]


def test_new_tests_appended_to_a_long_test_file_are_a_problem(tmp_path: Path):
    """ADR-0030: four stories appended a describe block each to tamagotchi's casca.test.js and
    sprites.test.js (up to 2,100 lines), so every pair of parallel stories conflicted at merge and
    the Worker re-read the file whole on each task. New tests go in a file of their own."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "casca.test.js").write_text("// x\n" * 900)
    (tmp_path / "tests" / "curto.test.js").write_text("// x\n" * 40)
    report = check_plan(
        tmp_path,
        acceptance=[],
        files=["tests/"],
        tasks=[
            "Em tests/casca.test.js criar o describe('TestCascaCarcaOvo') com DOM falso",  # appends
            "Em tests/casca.test.js ajustar o teste do critério 3",  # changes what is there
            "Criar tests/casca-retorno.test.js com os testes da história",  # its own file
            "Em tests/curto.test.js acrescentar o teste do critério 2",  # short file: fine
        ],
        plan_md="",
    )
    assert report.problems == [
        "task 1 adds tests to tests/casca.test.js, already 900 lines long: put this story's new "
        "tests in the story's one new test file (create it next to this one, named so the test "
        "runner finds it, if the plan has none yet; never a second new test file)"
    ]


def test_the_plan_prompts_ask_for_a_test_file_per_story_and_proportional_tests():
    from loompa.agents.architect import SIMPLE_SYSTEM, SYSTEM
    from loompa.agents.worker import SYSTEM as WORKER

    for prompt in (SYSTEM, SIMPLE_SYSTEM):
        text = " ".join(prompt.split())
        assert "new test file of its own" in text and "390 px" in text
        # edge cases stay (limits and error paths); what goes is what pins the implementation
        assert (
            "the limits and the error paths" in text and "an implementation detail pinned" in text
        )
        assert "Respond with JSON only" in text
    worker = " ".join(WORKER.split())
    assert "limits and error paths" in worker and "an implementation detail pinned" in worker


def test_a_plan_bigger_than_its_label_raises_a_signal(tmp_path: Path):
    small = check_plan(
        tmp_path, acceptance=[], files=["app/"], tasks=["Criar app/x.py"], plan_md=""
    )
    assert small.ok and not small.signals
    big = check_plan(
        tmp_path,
        acceptance=[],
        files=[f"app/m{i}.py" for i in range(9)] + [".loompa/specs/S-001/"],
        tasks=[f"Criar app/m{i}.py" for i in range(7)],
        plan_md="",
    )
    assert big.ok  # nothing is wrong with it: it is simply not a STANDARD story
    assert big.signals == ["7 tasks (over 6)", "9 paths in the fence (over 8)"]


def test_the_gate_sits_between_the_plan_and_the_work():
    route = build_route(StoryKind.FEATURE, Complexity.STANDARD)
    assert route[route.index("plan") + 1] == "plan_review"
    assert route[route.index("plan_review") + 1] == "dev"
    # even a SIMPLE story keeps it: the checks cost nothing and the review call is by evidence
    assert "plan_review" in build_route(StoryKind.FEATURE, Complexity.SIMPLE)
    assert "plan_review" in build_route(StoryKind.BUGFIX, Complexity.STANDARD)
    # and the pre-flight comes after it, so a refused plan is not pre-flighted twice
    deep = build_route(StoryKind.FEATURE, Complexity.COMPLEX, Autonomy.PREFLIGHT)
    assert deep.index("plan_review") < deep.index("preflight") < deep.index("dev")


# ------------------------------------------------------------------- the gate in the engine


def _gate_script(plan: dict[str, Any], *, complexity: str = "STANDARD") -> Any:
    seen: dict[str, list[str]] = {"plan_review": [], "plans": []}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            return json.dumps({"kind": "feature", "complexity": complexity, "children": []})
        if role == "product":
            return json.dumps(SPEC)
        if role == "architect" and "## Repository outline" in messages[1].content:
            seen["plans"].append(messages[-1].content)
            return json.dumps(plan)
        if role == "product_owner" and "Review the plan and task list" in messages[0].content:
            seen["plan_review"].append(messages[-1].content)
            return json.dumps({"approved": True, "unsupported": [], "missing": [], "notes": "ok"})
        return dry_run_script(model, messages, tools)

    script.seen = seen  # type: ignore[attr-defined]
    return script


async def test_a_standard_plan_that_passes_the_checks_is_not_reviewed_by_a_model(factory: Factory):
    plan = {
        **PLAN,
        "files": ["loompa_dryrun/", "tests/"],
        "traceability": [
            {"criterion": 1, "test": "tests/test_x.py::test_a"},
            {"criterion": 2, "test": "tests/test_x.py::test_b"},
        ],
        "tasks": [{"task": "Criar loompa_dryrun/x.md", "verify": "pytest"}],
        "constitution_check": [],
    }
    script = _gate_script(plan)
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "História padrão")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.plan_review_rounds == 1 and script.seen["plan_review"] == []
    assert len(script.seen["plans"]) == 1  # planned once: nothing sent it back
    assert state.blocked_reason == "delivery"
    await ctx.aclose()


async def test_a_hole_in_the_traceability_sends_the_plan_back_once(factory: Factory):
    # PLAN covers criterion 1 only, and SPEC has two
    script = _gate_script({**PLAN, "files": ["loompa_dryrun/", "tests/"]})
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Critério sem teste")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert len(script.seen["plans"]) == 2  # the gate asked for a second plan
    assert "fix exactly these" in script.seen["plans"][1].lower()
    assert "criterion 2 has no test planned" in script.seen["plans"][1]
    # the second plan has the same hole: the story goes on and carries it
    assert state.plan_review_rounds == 2
    # as review notes, never as the Worker's "last failure": only the Architect edits the plan,
    # and the Worker asked the founder about it (tamagotchi S-103/SB-001, 13/10)
    assert "Plan checks still failing" in state.review_notes
    assert not any("Plan checks still failing" in f for f in state.failure_history)
    # and the review was called this time, with the measured problems as facts
    assert script.seen["plan_review"] and "Automatic checks" in script.seen["plan_review"][0]
    await ctx.aclose()


async def test_a_complex_story_always_pays_for_the_review(factory: Factory):
    plan = {
        **PLAN,
        "files": ["loompa_dryrun/", "tests/"],
        "traceability": [
            {"criterion": 1, "test": "tests/test_x.py::test_a"},
            {"criterion": 2, "test": "tests/test_x.py::test_b"},
        ],
        "tasks": [{"task": "Criar loompa_dryrun/x.md", "verify": "pytest"}],
        "constitution_check": [],
    }
    script = _gate_script(plan, complexity="COMPLEX")
    ctx = make_ctx(factory, script)
    seed_story(ctx, "História complexa")
    await Scheduler(ctx).run()
    assert len(script.seen["plan_review"]) == 1
    assert "## Acceptance criteria\n1. " in script.seen["plan_review"][0]
    await ctx.aclose()


async def test_a_plan_bigger_than_its_label_promotes_the_story(factory: Factory):
    plan = {
        **PLAN,
        "files": ["loompa_dryrun/", "tests/"],
        "traceability": [
            {"criterion": 1, "test": "tests/test_x.py::test_a"},
            {"criterion": 2, "test": "tests/test_x.py::test_b"},
        ],
        "tasks": [
            {"task": f"Criar loompa_dryrun/parte{i}.md", "verify": "pytest"} for i in range(7)
        ],
        "constitution_check": [],
    }
    script = _gate_script(plan, complexity="STANDARD")
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Maior do que parecia")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    # the plan is better evidence of size than the guess made before the code was read
    assert state.complexity == Complexity.COMPLEX
    assert state.autonomy == Autonomy.PREFLIGHT and "preflight" in state.route
    assert state.route.index("plan_review") < state.route.index("preflight")
    assert script.seen["plan_review"]  # and it earned the review call
    await ctx.aclose()


def test_test_files_do_not_make_a_plan_big(tmp_path: Path):
    """12.1, S-061: three source files plus six old test files was promoted to COMPLEX."""
    files = ["src/a.js", "src/b.js", "src/c.js", *(f"tests/t{i}.test.js" for i in range(6))]
    files += [".loompa/specs/S-061/"]
    report = check_plan(tmp_path, acceptance=[], files=files, tasks=["Criar src/a.js"], plan_md="")
    assert report.signals == []


def test_a_clause_that_creates_a_file_and_adjusts_others_is_not_a_missing_file(tmp_path: Path):
    """12.1, S-061: "create tests/novo_ovo_lcd.test.js and adjust the old tests" was read as
    changing a missing file; carried into the history, the Worker made an empty stub."""
    report = check_plan(
        tmp_path,
        acceptance=[],
        files=["tests/"],
        tasks=["Criar tests/novo_ovo_lcd.test.js com os testes novos e ajustar os testes antigos"],
        plan_md="",
    )
    assert report.problems == []


def test_tasks_that_write_or_test_the_factorys_records_are_refused(tmp_path: Path):
    """ADR-0036 §5, tamagotchi S-077: two tasks wrote ADRs under .loompa/decisions and two tests
    read them; the merge left .loompa/ out of the base as it always does, and the base went red.
    S-068/S-069/S-070/S-076/S-089 each spent a Worker task copying their checklist into
    specs/S-0xx/tasks.md in the product."""
    from loompa.plan_check import factory_records_in_tasks

    tasks = [
        "docs: cria .loompa/decisions/0003-s-077-pwa.md (registra a inversão da S-015)",
        "test: cria o arquivo novo tests/decisoes_s077.test.js, cobrindo CA1 (o texto de "
        ".loompa/decisions/0003-s-077-pwa.md contém 'S-015')",
        "Cria `specs/S-070/tasks.md` (arquivo novo) com a matriz critério → tarefa → teste",
        "Ajusta src/link_pet.js seguindo .loompa/decisions/0002-stack.md (não altere o ADR)",
        "Cria src/modo_exibicao.js (arquivo novo, módulo ES puro)",
    ]
    found = factory_records_in_tasks(tasks)
    assert [p.split(":")[0] for p in found] == [
        "task 1 writes .loompa/decisions/0003-s-077-pwa.md",
        "task 2 has a test read .loompa/decisions/0003-s-077-pwa.md",
        "task 3 writes specs/S-070/tasks.md, a copy of the factory's own records in the product",
    ]


def test_a_criterion_about_a_record_may_be_traced_to_the_review_in_a_code_story():
    from loompa.plan_check import criteria_without_test

    plan = (
        "- Critério 1 → review: a decisão nomeia a S-015 e o escopo novo\n"
        "- Critério 2 → review: o service worker guarda os arquivos\n"
    )
    criteria = [
        "A decisão registra a inversão da nota da S-015",
        "O service worker guarda os arquivos da página",
    ]
    assert criteria_without_test(plan, criteria, ["src/sw.js"]) == [
        "acceptance criterion 2 is traced to the review, but the story changes product code: "
        "plan a test for it"
    ]


# ------------------------------------------- tamagotchi sprint S-017 (13/10): the gate's false alarms

S104_T4 = (
    "Prova ponta a ponta e higiene do diff: copiar a árvore para um tmpdir sem .loompa e sem "
    "specs/, rodar npm test nela confirmando exit 0 fora de qualquer guarda de ambiente; rodar npm "
    "test na árvore completa confirmando exit 0; conferir com git status/git diff que specs/, "
    ".loompa/, src/, index.html, sw.js e servidor.js e tests/casca_body_scripts.test.js estão "
    "intocados e que só os arquivos listados mudaram; registrar o resultado no plan.md. — "
    "verificação: review: o diff da história contém apenas tests/documentos_fabrica.test.js "
    "(criado), tests/s068_spec_datas_d7.test.js (removido) e tests/corte_s108.test.js (guarda "
    "atualizada); exit 0 nas duas execuções registradas"
)
S104_T3_V2 = (
    "Prova prévia de cobertura e remoção no mesmo corte: reverter a quebra (diff de src/ vazio); "
    "remover tests/s068_spec_datas_d7.test.js. Commit test: só com os arquivos de tests/; nada de "
    "specs/, .loompa/ ou código do jogo muda. — verificação: node --test "
    "tests/corte_s108.test.js → exit 0; git diff -- specs/ .loompa/ src/ index.html sw.js "
    "servidor.js → vazio"
)
SB001_T1 = (
    "tests only — reproduzir os dois defeitos: criar tests/helpers/pre_cache.js (exporta "
    "extrairArquivosDePreCache(codigo)) e os dois testes novos: tests/sw_fechamento.test.js (CA3: "
    "monta do disco o grafo de imports; CA4: simula a lista sem './src/resumo_volta.js' e exige "
    "falha; CA5: fixture em os.tmpdir() com import inexistente e exige falha com o caminho) e "
    "tests/sw_nome_cache_vigente.test.js (CA9: extrai NOME_CACHE do sw.js e exige 'tama-retro-v2' "
    "— FALHA no atual 'tama-retro-v1'; exige o literal v2 nos quatro arquivos apontados e varre "
    "todos os tests/*.test.js exceto a si mesmo)"
)


def _tree(root: Path, files: list[str]) -> Path:
    for rel in files:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("x\n")
    return root


def test_checking_that_the_records_stay_untouched_is_not_reading_them(tmp_path: Path):
    from loompa.plan_check import factory_records_in_tasks

    assert factory_records_in_tasks([S104_T4]) == []
    assert factory_records_in_tasks([S104_T3_V2]) == []
    # the gate is not driven around by dropping the slash (S-104's third plan did)
    found = factory_records_in_tasks(
        ["Criar tests/x.test.js que lê o plano em .loompa e confere o texto 'S-015'"]
    )
    assert [p.split(":")[0] for p in found] == ["task 1 has a test read .loompa"]


def test_a_file_an_earlier_task_creates_is_not_missing(tmp_path: Path):
    from loompa.plan_check import edits_of_missing_files

    root = _tree(tmp_path, ["tests/s068_spec_datas_d7.test.js", "tests/corte_s108.test.js"])
    first = "Criar tests/documentos_fabrica.test.js como reprodutor do bug"
    assert edits_of_missing_files(root, [first, S104_T4]) == []
    # the plan written against another tree is still caught
    assert edits_of_missing_files(root, ["Ajustar app/antigo.py"]) == [
        "task 1 changes app/antigo.py, which is not in the repository"
    ]


def test_a_colon_does_not_split_create_from_its_paths(tmp_path: Path):
    from loompa.plan_check import edits_of_missing_files

    root = _tree(tmp_path, ["sw.js"])
    assert edits_of_missing_files(root, [SB001_T1]) == []


def test_a_criterion_about_the_diff_may_be_traced_to_the_review_in_a_code_story():
    from loompa.plan_check import about_the_diff, criteria_without_test

    criteria = [
        "Dado o diff da história, quando a suíte é revisada, então nenhum arquivo de src/, "
        "index.html, sw.js ou teste de comportamento já verde foi alterado e nenhuma dependência "
        "foi acrescentada ao package.json",
        "Dado o AC6 de tests/casca_body_scripts.test.js, quando a story termina, então ele está "
        "byte a byte como estava antes",
        "Dado a suíte, quando roda, então o arquivo tests/s068_spec_datas_d7.test.js não existe mais",
        "Dado um save antigo, quando o jogo abre, então o pet salvo fica intacto",
    ]
    plan = "".join(f"- Critério {n} → review: confere\n" for n in range(1, 5))
    assert criteria_without_test(plan, criteria, ["src/metricas.js", "tests/"]) == [
        "acceptance criterion 4 is traced to the review, but the story changes product code: "
        "plan a test for it"
    ]
    assert not about_the_diff(criteria[3])  # behaviour, even with "intacto"


def test_a_story_plans_one_new_test_file(tmp_path: Path):
    from loompa.plan_check import new_test_files

    root = _tree(tmp_path, ["tests/index_pwa.test.js"])
    assert new_test_files(root, [SB001_T1]) == [
        "the plan creates 2 new test files (tests/sw_fechamento.test.js, "
        "tests/sw_nome_cache_vigente.test.js): a story's new tests go in one test file of its own, "
        "with setup other files share in a helper module (ADR-0030); put them in one file, also "
        "the tests a task meant to add to a long existing test file"
    ]
    one = "Criar tests/helpers/pre_cache.js e o teste novo tests/sw_cache.test.js; ajustar tests/index_pwa.test.js"
    assert new_test_files(root, [one]) == []


def test_a_task_that_makes_a_screenshot_is_refused():
    from loompa.plan_check import screenshot_tasks

    tasks = [
        "Regenerar shots/S-079/desktop.png com o presente do dia na tela",
        "Gerar a captura icones/tela.png do primeiro abrir do dia",
        "Criar icones/pet-192.png a partir do sprite existente",
    ]
    found = screenshot_tasks(tasks)
    assert [p.split(":")[0] for p in found] == [
        "task 1 produces shots/S-079/desktop.png",
        "task 2 produces icones/tela.png",
    ]


def test_preflight_mitigations_neither_repeat_a_task_nor_add_a_second_test_file(tmp_path: Path):
    from loompa.agents.architect import useful_mitigations

    root = _tree(tmp_path, ["sw.js", "tests/sw_pwa.test.js"])
    plan = [SB001_T1, "sw.js + tests/sw_pwa.test.js — corrigir o pré-cache"]
    extra = [
        "Criar tests/helpers/pre_cache.js com a extração de ARQUIVOS_PRE_CACHE",  # T1 does it
        "Criar tests/pre_cache_extracao.test.js fixando a extração",  # a second test file
        "Rodar o reprodutor antes de sw.js mudar e anotar em tests/sw_pwa.test.js",
    ]
    kept, dropped = useful_mitigations(root, plan, extra)
    assert kept == [extra[2]] and dropped == extra[:2]


def test_the_preflight_rewrite_keeps_each_tasks_complexity():
    from loompa.agents.architect import task_line
    from loompa.speckit import render_tasks, tasks_from_markdown

    md = render_tasks(
        story_id="S-1",
        title="t",
        tasks=["[COMPLEX] Mudar src/a.js", "[SIMPLE] Ajustar README.md"],
    )
    again = render_tasks(
        story_id="S-1", title="t", tasks=[task_line(t) for t in tasks_from_markdown(md)]
    )
    assert [t.complexity for t in tasks_from_markdown(again)] == ["COMPLEX", "SIMPLE"]


async def test_an_infra_guess_the_plan_does_not_confirm_is_dropped(factory: Factory, monkeypatch):
    """tamagotchi SB-001 (13/10): a two-line service-worker fix classified with the `infra`
    marker lost its short plan ("touches a schema, migration or contract", false) and got a
    pre-flight. The plan's paths decide; the reason given is the real one."""
    from loompa.agents.architect import LEAN_KEY, ArchitectAgent
    from loompa.agents.base import AgentResult
    from loompa.engine import build_route
    from loompa.engine.graph import node_plan

    async def plan(self, state, at=None):  # noqa: ANN001
        state.allowed_paths = ["loompa_dryrun/cache.py", "tests/"]  # the stack is Python
        return AgentResult(ok=True, summary="plano")

    monkeypatch.setattr(ArchitectAgent, "run", plan)
    ctx = make_ctx(factory, dry_run_script)
    sid = seed_story(ctx, "Pré-cache do PWA")
    st = load_state(ctx, sid)
    st.markers = ["infra"]
    st.route = build_route("bugfix", "SIMPLE", markers=["infra"])
    assert "preflight" in st.route
    st.phase = "plan"
    st.extra[LEAN_KEY] = True
    st = await node_plan(ctx, st)
    assert "infra" not in st.markers and "preflight" not in st.route
    assert st.phase == "plan_review"  # the short plan stands: no "not simple" re-plan
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert "story.marker_dropped" in types and "plan.not_simple" not in types

    # a plan that does touch the deploy keeps it, and says why in its own words
    async def deploy_plan(self, state, at=None):  # noqa: ANN001
        state.allowed_paths = [".github/workflows/deploy.yml", "loompa_dryrun/cache.py"]
        return AgentResult(ok=True, summary="plano")

    monkeypatch.setattr(ArchitectAgent, "run", deploy_plan)
    st.phase = "plan"
    st.extra[LEAN_KEY] = True
    st = await node_plan(ctx, st)
    events = ctx.store.events_since(0, limit=10_000)
    why = [e for e in events if e["type"] == "plan.not_simple"][-1]
    assert "publicação ou ambiente" in json.dumps(why, ensure_ascii=False)
    await ctx.aclose()


def test_a_criterion_about_the_suite_itself_is_for_the_review():
    """SF-008 (14/10): "npm test ends green and every criterion has a named test" was held to a
    test of its own: a test that runs the tests."""
    from loompa.plan_check import about_the_diff

    assert about_the_diff(
        "Dado o comando de teste da fábrica, quando 'npm test' é executado, então a suíte termina "
        "verde e cada um dos critérios desta história (do 1 ao 19) tem um teste nomeado que o cobre."
    )
    assert not about_the_diff(
        "Dado o apelido 'Ana', quando a página abre, então mostra Bom dia, Ana"
    )


def test_a_record_named_as_the_source_of_values_is_not_written():
    """SF-008 (14/10): "declare the variables with the values of .loompa/design/tokens.json and
    swap the colours" was read as writing the tokens file, and the story went back to its spec."""
    from loompa.plan_check import factory_records_in_tasks

    task = (
        "`estilo.css`: declarar em `:root` as variáveis de design com os valores de "
        "`.loompa/design/tokens.json` e trocar as cores fora dos tokens"
    )
    assert factory_records_in_tasks([task]) == []
    assert factory_records_in_tasks(["Atualizar .loompa/design/tokens.json com a cor nova"])


def test_plan_test_budget_exceeds_absolute_limit(tmp_path: Path):
    """C7 / SF-060: planned 959 lines of test, exceeding the absolute ceiling of 800 lines."""
    report = check_plan(
        tmp_path,
        acceptance=["critério 1"],
        files=["src/app.py"],
        tasks=["Atualizar src/app.py"],
        plan_md="## Rastreabilidade\n- Critério 1 → tests/t.py::test_a\n",
        test_budget={"product_lines": 467, "test_lines": 959},
    )
    assert not report.ok
    assert any("exceeds the absolute limit of 800 lines" in p for p in report.problems)


def test_plan_test_budget_exceeds_ratio_limit(tmp_path: Path):
    """C7: planned 400 lines of test for 40 lines of product (10x ratio, > 300 lines)."""
    report = check_plan(
        tmp_path,
        acceptance=["critério 1"],
        files=["src/app.py"],
        tasks=["Atualizar src/app.py"],
        plan_md="## Rastreabilidade\n- Critério 1 → tests/t.py::test_a\n",
        test_budget={"product_lines": 40, "test_lines": 400},
    )
    assert not report.ok
    assert any("exceeds the 6x ratio" in p for p in report.problems)


def test_plan_test_budget_within_limits_passes(tmp_path: Path):
    """C7: planned 500 lines of test for 100 lines of product (5x <= 6x and < 800)."""
    report = check_plan(
        tmp_path,
        acceptance=["critério 1"],
        files=["src/app.py"],
        tasks=["Atualizar src/app.py"],
        plan_md="## Rastreabilidade\n- Critério 1 → tests/t.py::test_a\n",
        test_budget={"product_lines": 100, "test_lines": 500},
    )
    assert not any("test budget" in p for p in report.problems)


def test_plan_test_budget_parsed_from_markdown(tmp_path: Path):
    """C7: test budget written in plan markdown is parsed and enforced when dict is omitted."""
    plan_text = (
        "## Abordagem técnica\nFaz algo.\n\n"
        "## Orçamento de testes\n- Produto: ~40 linhas\n- Testes: ~500 linhas\n\n"
        "## Rastreabilidade\n- Critério 1 → tests/t.py::test_a\n"
    )
    report = check_plan(
        tmp_path,
        acceptance=["critério 1"],
        files=["src/app.py"],
        tasks=["Atualizar src/app.py"],
        plan_md=plan_text,
    )
    assert not report.ok
    assert any("exceeds the 6x ratio" in p for p in report.problems)


def test_a_library_declared_in_the_tree_gets_the_larger_test_budget(tmp_path):
    """Plan 28.4: check_plan reads the product's loompa.run.yaml itself (the first version took an
    `interface` no caller passed, so the library limits never applied)."""
    from loompa.plan_check import check_plan

    def problems() -> list[str]:
        report = check_plan(
            tmp_path,
            acceptance=[],
            files=["src/lib.py"],
            tasks=["Edit `src/lib.py`"],
            plan_md="",
            test_budget={"product_lines": 120, "test_lines": 1000},
        )
        return [p for p in report.problems if "test budget" in p]

    assert problems()  # a web product (or none declared): over the 800-line ceiling
    (tmp_path / "loompa.run.yaml").write_text("interface: library\n")
    assert problems() == []
