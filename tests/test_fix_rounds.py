"""Fewer fix rounds (20/10, after SP-025): re-inspect only what a fix changed, a judged failure
names its evidence and gets a second look when the change has it, the plan's traceability is
checked at the end of each task, and a failure a later task owns is not the founder's question."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loompa.aci import ACI
from loompa.aci.filters import Failure
from loompa.agents.inspector import InspectorAgent, evidence_in_diff, product_diff_key
from loompa.agents.worker import RED_FIRST, later_tests, untraced
from loompa.engine.state import StoryState
from loompa.factory import Factory
from test_engine import factory, make_ctx  # noqa: F401


def _file_diff(path: str, body: str) -> str:
    lines = "".join(f"+{line}\n" for line in body.splitlines())
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n{lines}"


# ------------------------------------------------------------ 1. the design check on a test-only fix


def test_the_product_key_ignores_test_files():
    product = _file_diff("src/casca.js", "const a = 1;")
    before = product + _file_diff("tests/casca.test.js", "it('a')")
    after = product + _file_diff("tests/casca.test.js", "it('a'); it('b')")
    assert product_diff_key(before) == product_diff_key(after)
    assert product_diff_key(before) != product_diff_key(_file_diff("src/casca.js", "const a = 2;"))


# ------------------------------------------------------------ 2. a behaviour fix starts red


def test_the_inspectors_fix_starts_from_a_failing_test():
    assert "first write or extend a test that fails because of it" in RED_FIRST
    assert "fixed directly" in RED_FIRST  # a lint error or a missing file needs no test


# ------------------------------------------------------------ 3. the evidence the judge names


def test_the_evidence_a_failed_criterion_names_is_found_in_the_change():
    diff = _file_diff("src/a.js", "x") + _file_diff(
        "tests/historico.test.js", "it('novo ovo zera o histórico', () => {})"
    )
    got = evidence_in_diff("a test 'novo ovo zera o histórico' in tests/historico.test.js", diff)
    assert "tests/historico.test.js" in got and "src/a.js" not in got
    assert evidence_in_diff("a test 'recomeçar apaga tudo'", diff) == ""
    assert evidence_in_diff("", diff) == ""


async def test_a_criterion_whose_evidence_is_in_the_change_gets_a_second_look(factory: Factory):
    """S-080 (SP-025): the same criterion failed three rounds while its tests sat at the end of a
    long test file the judge never saw."""
    seen: list[str] = []

    def script(model: str, messages: list[Any], tools: Any) -> Any:
        seen.append(messages[-1].content)
        return json.dumps({"pass": True, "reason": "o teste cobre o critério"})

    ctx = make_ctx(factory, script)
    diff = _file_diff("tests/historico.test.js", "it('novo ovo zera o histórico', () => {})")
    criteria = [
        {"text": "Novo ovo zera", "pass": False, "reason": "sem teste", "needs": "'novo ovo zera o histórico'"},
        {"text": "Outro", "pass": False, "reason": "sem teste", "needs": "'nada disso existe'"},
    ]
    await InspectorAgent(ctx)._second_look(StoryState(story_id="S-1", title="t"), criteria, diff)
    assert criteria[0]["pass"] is True and criteria[1]["pass"] is False
    assert len(seen) == 1 and "novo ovo zera o histórico" in seen[0]
    await ctx.aclose()


# ------------------------------------------------------------ 4. traceability at the end of a task


PLAN = """## Rastreabilidade
- Critério 1 → tests/historico.test.js 'novo ovo zera o histórico'
- Critério 2 → tests/historico.test.js 'recomeçar apaga tudo'
- Critério 3 → tests/outro.test.js 'não é desta tarefa'
- Critério 4 → teste manual
"""


def test_a_planned_test_missing_from_a_file_the_task_writes_is_named(tmp_path: Path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "historico.test.js").write_text("it('Novo ovo  zera o histórico')\n")
    got = untraced(PLAN, "test: completar tests/historico.test.js", tmp_path)
    assert len(got) == 1 and "criterion 2" in got[0] and "recomeçar apaga tudo" in got[0]
    assert untraced(PLAN, "feat: src/casca.js", tmp_path) == []  # names no traced file


def test_a_planned_test_file_that_does_not_exist_is_named(tmp_path: Path):
    got = untraced(PLAN, "test: tests/historico.test.js", tmp_path)
    assert got and all("does not exist yet" in g for g in got)


def test_a_test_file_every_task_writes_is_held_to_the_plan_only_at_its_last_task(tmp_path: Path):
    """SF-038 (SP-031): nine tasks wrote tests/escolha_ovo.test.js; task 1 was held to all 31
    planned tests and sent back nine times. A later open task naming the file defers the check."""
    from loompa.agents.worker import shared_later

    tasks = (
        "- [ ] T1: [STANDARD] Criar src/escolha.js e tests/historico.test.js com os casos de unidade\n"
        "- [ ] T2: [STANDARD] Ligar a página; testes de página em tests/historico.test.js\n"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "historico.test.js").write_text("it('unidade')\n")
    deferred = shared_later(tasks, 1)
    assert deferred == {"tests/historico.test.js"}
    assert untraced(PLAN, "Criar tests/historico.test.js", tmp_path, deferred) == []
    # at the last task that writes it, the whole plan is checked
    done = tasks.replace("- [ ] T1", "- [x] T1")
    assert shared_later(done, 2) == set()
    assert len(untraced(PLAN, "testes em tests/historico.test.js", tmp_path, shared_later(done, 2))) == 2


def test_a_task_run_before_an_open_one_is_not_held_to_its_tests(tmp_path: Path):
    """SF-059 (SP-039): tasks 8 and 9, added to adapt old tests, ran before the unfinished task 4
    and the untouched 5-7 that write tests/festa.test.js; task 9 only ran that file in its check
    and was held to their planned tests three times until the story stopped."""
    from loompa.agents.worker import later_tests, shared_later

    tasks = (
        "- [x] T1: [STANDARD] Criar src/festa.js e tests/historico.test.js com os casos de unidade\n"
        "- [ ] T2: [STANDARD] Fechar em tests/historico.test.js os casos de página\n"
        "- [ ] T3: Adaptar tests/velho.test.js — verificação: node --test tests/velho.test.js "
        "tests/historico.test.js\n"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "historico.test.js").write_text("it('unidade')\n")
    assert shared_later(tasks, 3) == {"tests/historico.test.js"}
    assert later_tests(tasks, 3) == {"tests/historico.test.js": 2}
    # a file the task only runs in its check is not one it writes, whoever else names it
    alone = "- [ ] T3: Adaptar tests/velho.test.js — verificação: node --test tests/historico.test.js\n"
    assert untraced(PLAN, alone[6:], tmp_path, shared_later(alone, 3)) == []


def test_a_planned_name_with_a_cyrillic_look_alike_matches_the_test_in_latin(tmp_path: Path):
    """SF-059's plan named "festа no dia" with a Cyrillic а: no test in Latin letters matched."""
    plan = "## Rastreabilidade\n- Critério 1 → tests/festa.test.js — 'festа no dia do aniversário'\n"
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "festa.test.js").write_text("it('Festa no dia do aniversário')\n")
    assert untraced(plan, "Criar tests/festa.test.js", tmp_path) == []


def test_multilingual_traceability_in_plan(tmp_path: Path):
    (tmp_path / "tests").mkdir(parents=True, exist_ok=True)
    # English
    en_plan = "## Traceability\n- Criterion 1 -> tests/party.test.js 'party on birthday'\n"
    party_test = tmp_path / "tests" / "party.test.js"
    party_test.write_text("it('party on birthday')\n")
    assert untraced(en_plan, "Write tests/party.test.js — verification: pytest", tmp_path) == []

    # Spanish
    es_plan = "## Trazabilidad\n- Criterio 2: tests/party.test.js 'fiesta de cumpleanos'\n"
    party_test.write_text("it('party on birthday')\nit('fiesta de cumpleanos')\n")
    assert untraced(es_plan, "Crear tests/party.test.js — verificación: pytest", tmp_path) == []


# ------------------------------------------------------------ 6. failures a later task owns


TASKS = """- [x] T1: [STANDARD] feat: src/casca.js e tests/casca.test.js
- [ ] T2: [STANDARD] feat: src/resumo.js
- [ ] T3: [STANDARD] test: ajustar tests/resumo.test.js e tests/casca.test.js
"""


def test_the_tests_a_later_task_names_belong_to_it():
    assert later_tests(TASKS, 2) == {"tests/resumo.test.js": 3, "tests/casca.test.js": 3}
    assert later_tests(TASKS, 3) == {}


async def test_the_test_tool_says_when_every_failure_is_a_later_tasks(tmp_path: Path):
    aci = ACI(tmp_path)
    aci.later_tests = {"tests/resumo.test.js": 3}
    mine = [Failure("t", location="tests/resumo.test.js:4")]
    assert aci._later_owners(mine) == {"tests/resumo.test.js": 3}
    mixed = [*mine, Failure("u", location="tests/outro.test.js:1")]
    assert aci._later_owners(mixed) == {}  # one failure is this task's: no note


async def test_a_stop_over_a_later_tasks_tests_goes_back_to_the_worker(factory: Factory):
    from loompa.agents import ProductOwnerAgent
    from loompa.agents.base import AgentResult
    from loompa.engine import load_state
    from loompa.engine.graph import LATER_KEY, _later_task_stop
    from loompa.speckit import story_dir

    ctx = make_ctx(factory, lambda *a: "{}")
    sid = ProductOwnerAgent(ctx).add_item("Resumo de dias passados").story_id
    paths = story_dir(ctx.root, sid)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tasks.write_text(TASKS, encoding="utf-8")
    state = load_state(ctx, sid)
    state.tasks_done = [1]
    stop = AgentResult(ok=False, blocked_reason="9 testes falham em tests/resumo.test.js; como sigo?")
    assert _later_task_stop(ctx, state, stop)
    assert "T3" in state.failure_history[-1] and state.extra[LATER_KEY] == ["tests/resumo.test.js"]
    assert not _later_task_stop(ctx, state, stop)  # once per file: a real stop still goes up
    await ctx.aclose()


def test_the_tests_are_cut_at_the_last_open_task_and_again_when_the_first_cut_did_not_shrink():
    """SF-059 (SP-039): asked once at task 12, whose pass ended in a loop with nothing cut; tasks
    run after it (and earlier ones still open) took the tests from 1,042 to 1,582 lines."""
    from loompa.agents.worker import TRIMMED_KEY, trim_due

    tasks = "- [ ] T4: [STANDARD] fila\n- [x] T9: adaptar\n- [ ] T12: [STANDARD] boot\n"
    assert not trim_due(tasks, 12, {}, 1042)  # T4 is still open
    done = tasks.replace("- [ ] T4", "- [x] T4")
    assert trim_due(done, 12, {}, 1042)
    assert trim_due(done, 12, {TRIMMED_KEY: [1042]}, 1582)  # the first ask cut nothing
    assert not trim_due(done, 12, {TRIMMED_KEY: [1042]}, 900)  # it shrank: no second ask
    assert not trim_due(done, 12, {TRIMMED_KEY: [1042, 1582]}, 1600)  # two asks at most
    assert not trim_due(done, 12, {TRIMMED_KEY: True}, 1600)  # an older state: asked once


def test_a_criterion_is_proven_by_its_number_not_by_the_wording_of_the_name(tmp_path: Path):
    """Cost analysis of November, F6: 146 send-backs since 15/10 for names that differed by a
    detail, or for quoted code taken for a name (`assert.deepEqual(erros, [])`, SF-045)."""
    plan = (
        "## Rastreabilidade\n"
        "- Critério 1 → tests/a.test.js — 'festa no dia do aniversário com apelido'\n"
        "- Critério 2 → tests/a.test.js `assert.deepEqual(erros, [])`\n"
        "- Critério 3 → tests/a.test.js — 'sem registro não há festa'\n"
    )
    (tmp_path / "tests").mkdir()
    line = "it('critério 1: a festa aparece no dia', () => {})"
    (tmp_path / "tests" / "a.test.js").write_text(line + "\n")
    diff = (
        "diff --git a/tests/a.test.js b/tests/a.test.js\nnew file mode 100644\n"
        f"--- /dev/null\n+++ b/tests/a.test.js\n@@ -0,0 +1 @@\n+{line}\n"
    )
    got = untraced(plan, "Criar tests/a.test.js", tmp_path, story_diff=diff)
    assert len(got) == 1 and "criterion 3" in got[0]  # 1 by its number, 2 is code, 3 is missing


def test_an_older_storys_criterion_number_in_a_shared_test_file_proves_nothing(tmp_path: Path):
    """tamagotchi's tests/casca.test.js names 21 criterion numbers of 11 stories: an old
    "critério 3" passed for this story's planned test (verification of 04/11)."""
    plan = "## Rastreabilidade\n- Critério 3 → tests/casca.test.js — 'o botão novo aparece'\n"
    (tmp_path / "tests").mkdir()
    old = "it('SF-011 critério 3: o placar zera', () => {})"
    (tmp_path / "tests" / "casca.test.js").write_text(old + "\n")
    got = untraced(plan, "testes em tests/casca.test.js", tmp_path, story_diff="")
    assert len(got) == 1 and "criterion 3" in got[0]
    mine = "it('critério 3: o botão aparece', () => {})"
    diff = (
        "diff --git a/tests/casca.test.js b/tests/casca.test.js\n--- a/tests/casca.test.js\n"
        f"+++ b/tests/casca.test.js\n@@ -1 +1,2 @@\n {old}\n+{mine}\n"
    )
    assert untraced(plan, "testes em tests/casca.test.js", tmp_path, story_diff=diff) == []


def test_the_next_try_climbs_on_a_capacity_failure_and_stays_on_a_structural_one():
    """Cost analysis of November, C9: after a capacity failure a second identical tier-2 try
    finished 37% of the tasks and tier 1 74%; after a structural one tier 1 did no better (38%)."""
    from loompa.agents.worker import CLIMB_ATTEMPT, STRUCTURAL_KEY, next_attempt

    assert next_attempt(1, {"writes": 5}, refused=False) == CLIMB_ATTEMPT  # capacity: climb
    assert next_attempt(1, {"writes": 0}, refused=False) == CLIMB_ATTEMPT  # wrote nothing
    assert next_attempt(1, {"writes": 5}, refused=True) == 2  # the fence was in the way
    assert next_attempt(1, {"writes": 5, STRUCTURAL_KEY: ["Traceability: …"]}, refused=False) == 2
    assert next_attempt(CLIMB_ATTEMPT, {"writes": 5}, refused=False) == CLIMB_ATTEMPT + 1
    # a self-check held by a demand writes nothing because of it: still structural (SF-060, SP-040)
    assert next_attempt(1, {"writes": 0, STRUCTURAL_KEY: ["Diff hygiene: …"]}, refused=False) == 2


def test_a_failed_try_records_its_next_attempt_and_whether_something_was_in_the_way():
    """C9 with the verification of 04/11: the Worker marks a structural failure for the ladder,
    and a later capacity failure of the same task clears the mark."""
    from loompa.agents.worker import (
        CLIMB_ATTEMPT,
        STRUCTURAL_KEY,
        STRUCTURAL_TASKS_KEY,
        record_failed_try,
    )

    extra: dict = {}
    record_failed_try(extra, 9, {"writes": 3, STRUCTURAL_KEY: ["Traceability: …"]}, refused=False)
    assert extra["task_attempts"] == {"9": 2} and extra[STRUCTURAL_TASKS_KEY] == ["9"]
    record_failed_try(extra, 4, {"writes": 3}, refused=True)  # the fence refused a file
    assert extra["task_attempts"]["4"] == 2 and extra[STRUCTURAL_TASKS_KEY] == ["9", "4"]
    record_failed_try(extra, 9, {"writes": 3}, refused=False)  # capacity this time
    assert extra["task_attempts"]["9"] == CLIMB_ATTEMPT and extra[STRUCTURAL_TASKS_KEY] == ["4"]
