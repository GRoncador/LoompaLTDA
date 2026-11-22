"""Fase 7, item 1: a criterion the product cannot meet goes back to the Product Owner instead of up
the tiers, and the founder is told whether the factory's own test is failing or the product broke
(`contas` S-030: "no border in any help", which Typer always draws)."""

from __future__ import annotations

import json
from typing import Any

from conftest import git
from loompa.aci import summarize_tests
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.inspector import test_origin as origin_of
from loompa.engine import Scheduler, load_state
from loompa.factory import Factory
from loompa.llm import Message, ToolCall
from loompa.speckit import story_dir
from test_engine import factory, make_ctx, seed_story, tool_results  # noqa: F401

PYTEST_OUT = """\
F.                                                                       [100%]
=================================== FAILURES ===================================
_______________________________ test_sem_bordas ________________________________

    def test_sem_bordas():
>       assert "│" not in ajuda()
E       AssertionError: assert '│' not in '│ ajuda │'

src/contas/cli.py:12: AssertionError
=========================== short test summary info ============================
FAILED tests/test_help.py::test_sem_bordas - AssertionError: assert '│' not in...
1 failed, 1 passed in 0.05s
"""


def test_a_pytest_failure_keeps_the_file_of_the_test_itself():
    (failure,) = summarize_tests(PYTEST_OUT, 1).failures
    assert failure.name == "test_sem_bordas"
    assert failure.nodeid == "tests/test_help.py::test_sem_bordas"
    assert failure.location.startswith("src/contas/cli.py")  # the deepest frame: not the test


def test_failing_tests_are_told_apart_by_whether_the_base_had_them(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-950", title="origem")
    (wt.path / "tests" / "test_calc.py").write_text(
        "from app.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n\n\n"
        "def test_new_here():\n    assert add(2, 2) == 4\n"
    )
    (wt.path / "tests" / "test_help.py").write_text("def test_sem_bordas():\n    assert 0\n")
    ctx.worktrees.commit_all(wt, "test: novos")
    got = origin_of(
        ctx.worktrees,
        wt,
        [
            {"name": "test_add", "nodeid": "tests/test_calc.py::test_add"},
            {"name": "test_new_here", "nodeid": "tests/test_calc.py::test_new_here"},
            {"name": "test_sem_bordas", "location": "tests/test_help.py:2"},
            {"name": "TestX.test_param[1]", "nodeid": "tests/test_help.py::TestX::test_param[1]"},
            {"name": "(unrecognised output)"},
        ],
    )
    assert got == {
        "existing": ["test_add"],
        "own": ["test_new_here", "test_sem_bordas", "TestX.test_param[1]"],
        "unknown": ["(unrecognised output)"],
    }


IMPOSSIBLE = 'def test_sem_bordas():\n    assert "│" not in "│ ajuda │"\n'
POSSIBLE = 'def test_ajuda_lista_comandos():\n    assert "somar" in "│ somar │"\n'


def spec_with_two_criteria(messages: list[Message]) -> str:
    return json.dumps(
        {
            "goal": "Ajuda em português",
            "in_scope": ["ajuda"],
            "out_of_scope": [],
            "acceptance": [
                "Dado o comando de ajuda, então ele lista o comando somar",
                "A ajuda não mostra nenhuma borda",
            ],
            "rules": [],
            "questions": [],
            "needs_decision": False,
        }
    )


def s030(po_withdraws: bool):
    reviews: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "product":
            return spec_with_two_criteria(messages)
        if role == "product_owner" and "guardian of the spec" in messages[0].content:
            reviews.append(messages[-1].content)
            criteria = (
                [{"n": 2, "action": "withdraw", "new_text": "", "reason": "o Typer sempre desenha"}]
                if po_withdraws
                else []
            )
            return json.dumps({"criteria": criteria, "summary": "revisado"})
        if role != "worker" or not tools:
            return dry_run_script(model, messages, tools)
        # the latest instruction: a fix pass that continues the last one ends with it (129)
        task = next(m.content for m in reversed(messages) if m.role == "user")
        if tool_results(messages):
            return [ToolCall("d", "done", {"summary": "ok"})]
        content = POSSIBLE if "The Product Owner revised" in task else IMPOSSIBLE
        return [
            ToolCall("r", "read_file", {"path": "tests/test_help.py"}),  # read before write
            ToolCall(
                "w",
                "write_file",
                # a fix pass states its root cause with the first edit (Fase 7, 7.11)
                {"path": "tests/test_help.py", "content": content, "reason": "critério revisto"},
            ),
        ]

    return script, reviews


async def test_a_criterion_the_product_cannot_meet_goes_back_to_the_product_owner(
    factory: Factory,
):
    script, reviews = s030(po_withdraws=True)
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Ajuda em português")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery"  # delivered after the revision
    assert len(reviews) == 1 and "test_sem_bordas" in reviews[0] and IMPOSSIBLE[:20] in reviews[0]
    assert state.attempts_tier2 == 1 and state.current_tier == "tier2"  # no tier spent on it
    assert state.acceptance == ["Dado o comando de ajuda, então ele lista o comando somar"]
    spec = story_dir(factory.root, sid).spec.read_text()
    assert "Critérios revistos pelo Product Owner" in spec and "o Typer sempre desenha" in spec
    delivery = ctx.store.get_message(state.blocked_message_id)
    assert "O Product Owner revisou 1 critério" in delivery.context
    assert delivery.executive_audit() == []
    types = [e["type"] for e in ctx.store.events_since(0, limit=5000) if e["story_id"] == sid]
    assert "spec.criteria_revised" in types and "story.escalated" not in types
    # the judge reads a spec excerpt that stops before the revision: it is told separately
    from loompa.agents.inspector import _criteria_revision

    assert "withdrawn: A ajuda não mostra nenhuma borda" in _criteria_revision(state)
    fixes = [
        e["payload"]
        for e in ctx.store.events_since(0, limit=5000)
        if e["type"] == "worker.task_finished"
        and e["story_id"] == sid
        and e["payload"]["task"] == 0
    ]
    assert fixes and {f["origin"] for f in fixes} == {"inspector"}
    assert {f["outcome"] for f in fixes} == {"finished"}
    await ctx.aclose()


async def test_when_the_criterion_stays_the_founder_hears_the_product_was_not_affected(
    factory: Factory,
):
    script, reviews = s030(po_withdraws=False)
    ctx = make_ctx(factory, script, dry_run=True)  # the founder's text without a model rewrite
    sid = seed_story(ctx, "Ajuda em português")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert len(reviews) == 1  # asked once; kept, the ladder goes on
    assert state.blocked_reason == "persistent_failure"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "Os testes que a equipe escreveu" in msg.context and "continuam passando" in msg.context
    assert msg.executive_audit() == []
    assert state.failure_history[-1].startswith("[facts] Every failing test was written")
    await ctx.aclose()


async def test_a_test_the_base_already_had_failing_is_the_product_breaking(factory: Factory):
    factory.config.schedule.tier2_max_attempts = 1
    factory.save()
    reviews: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "product_owner" and "guardian of the spec" in messages[0].content:
            reviews.append("asked")
        if role != "worker" or not tools:
            return dry_run_script(model, messages, tools)
        if tool_results(messages):
            return [ToolCall("d", "done", {"summary": "ok"})]
        # breaks a test the base already had (the plan's paths allow tests/ only)
        return [
            ToolCall("r", "read_file", {"path": "tests/test_calc.py"}),
            ToolCall(
                "w",
                "write_file",
                {
                    "path": "tests/test_calc.py",
                    "content": "from app.calc import add\n\n\ndef test_add():\n"
                    "    assert add(1, 2) == 4\n",
                },
            ),
        ]

    ctx = make_ctx(factory, script, dry_run=True)
    sid = seed_story(ctx, "Mexe na soma")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "persistent_failure" and reviews == []  # no criterion to blame
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "partes do produto que já funcionavam" in msg.context and msg.executive_audit() == []
    assert "test_add" in state.failure_history[-1]
    assert git("log", "--oneline", "-1", cwd=factory.root).endswith("feat: calc")  # nothing merged
    await ctx.aclose()


async def test_a_request_for_changes_aligns_the_criteria_before_the_work(factory: Factory):
    """contas S-049: the founder asked to accept "12.50"; criterion "rejeita 10.99" stayed, and
    the Inspector failed the corrected work twice ("the guidance wins", pass=false). The Product
    Owner now rewrites the criterion first, and `overridden` passes only a criterion it changed."""
    from loompa.agents.product_owner import CRITERIA_ALIGNED_KEY
    from loompa.comms import FounderAnswer

    aligned: list[str] = []
    judged: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role, last = role_of(messages), messages[-1].content
        if role == "product":
            spec = json.loads(dry_run_script(model, messages, tools))
            return json.dumps({**spec, "acceptance": ["rejeita 10.99", "aceita 12,50"]})
        if role == "product_owner" and "## The founder's request for changes" in last:
            aligned.append(last)
            return json.dumps(
                {
                    "criteria": [
                        {
                            "n": 1,
                            "action": "rewrite",
                            "new_text": "aceita 10.99",
                            "reason": "pedido",
                        }
                    ]
                }
            )
        if role == "inspector" and "## Diff" in last:
            judged.append(last)
            if len(judged) > 1:  # after the changes: the judge marks the rewritten one overridden
                return json.dumps(
                    {
                        "criteria": [
                            {
                                "text": "aceita 10.99",
                                "pass": False,
                                "overridden": True,
                                "reason": "a orientação prevalece",
                            },
                            {"text": "aceita 12,50", "pass": True, "reason": "ok"},
                        ],
                        "findings": [],
                        "summary": "ok",
                    }
                )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Valor com ponto")
    await Scheduler(ctx).run()
    delivery = ctx.store.get_message(load_state(ctx, sid).blocked_message_id)
    await Scheduler(ctx).aanswer(
        delivery.id, FounderAnswer(option_key="changes", text="aceite 12.50 com ponto também")
    )
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert len(aligned) == 1 and "aceite 12.50 com ponto" in aligned[0]
    assert state.acceptance == ["aceita 10.99", "aceita 12,50"]
    assert state.extra[CRITERIA_ALIGNED_KEY][0]["criterion"] == "rejeita 10.99"
    assert state.blocked_reason == "delivery", state.failure_history  # overridden counted as pass
    assert "rewritten: rejeita 10.99 -> aceita 10.99" in judged[-1]
    spec = story_dir(factory.root, sid).spec.read_text()
    criteria = spec.split("## Critérios de aceitação", 1)[1].split("\n## ", 1)[0]
    assert "1. aceita 10.99" in criteria and "rejeita 10.99" not in spec  # finding 348
    assert "Reescrito o critério 1 (o texto acima é o atual) — pedido" in spec
    await ctx.aclose()


def test_overridden_passes_only_a_criterion_the_product_owner_changed():
    from loompa.agents.inspector import _norm, _revised_texts
    from loompa.agents.product_owner import CRITERIA_ALIGNED_KEY
    from loompa.engine.state import StoryState

    st = StoryState(story_id="S-1", title="t", acceptance=["aceita 10.99"])
    st.extra[CRITERIA_ALIGNED_KEY] = [
        {"action": "rewrite", "criterion": "rejeita 10.99", "new": "aceita 10.99"}
    ]
    revised = _revised_texts(st)
    assert _norm("aceita  10.99") in revised and _norm("rejeita 10.99") in revised
    assert _norm("aceita 12,50") not in revised


def test_a_revision_the_spec_rewrote_since_is_not_shown_to_the_judge():
    """tamagotchi SF-051 (SP-035): a design note inverted "no notice on a computer", the spec
    written again put it back, and the judge still read "rewritten: … -> appears" and failed it."""
    from loompa.agents.inspector import _criteria_revision, _revised_texts
    from loompa.agents.product_owner import CRITERIA_ALIGNED_KEY
    from loompa.engine.state import StoryState

    st = StoryState(story_id="S-1", title="t", acceptance=["no computador não aparece", "b"])
    st.extra[CRITERIA_ALIGNED_KEY] = [
        {"action": "rewrite", "criterion": "o aviso não aparece", "new": "o aviso aparece"},
        {"action": "withdraw", "criterion": "a"},
        {"action": "withdraw", "criterion": "b"},  # back in the list: no longer withdrawn
    ]
    note = _criteria_revision(st)
    assert "withdrawn: a" in note and "aparece" not in note and "withdrawn: b" not in note
    assert not {"o aviso aparece", "b"} & _revised_texts(st)


async def test_a_criterion_the_inspector_fails_twice_goes_to_the_product_owner(factory: Factory):
    """tamagotchi S-015: "opens as file://" cannot hold with ES modules; the Inspector failed it
    twice with the tests green and the story was escalated and re-planned. The Product Owner now
    reviews that criterion first, and the story goes on without a stronger model."""
    judged: list[str] = []
    reviews: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role, last = role_of(messages), messages[-1].content
        if role == "product":
            spec = json.loads(dry_run_script(model, messages, tools))
            return json.dumps({**spec, "acceptance": ["abre como file:// no navegador"]})
        if role == "product_owner" and "## What the Inspector failed, twice" in last:
            reviews.append(last)
            return json.dumps(
                {
                    "criteria": [
                        {
                            "n": 1,
                            "action": "rewrite",
                            "new_text": "abre com npm start em localhost",
                            "reason": "módulos ES",
                        }
                    ]
                }
            )
        if role == "inspector" and "## Diff" in last:
            judged.append(last)
            ok = "abre com npm start" in last
            return json.dumps(
                {
                    "criteria": [
                        {
                            "text": "abre com npm start em localhost"
                            if ok
                            else "abre como file:// no navegador",
                            "pass": ok,
                            "reason": "ok" if ok else "o navegador bloqueia os imports em file://",
                        }
                    ],
                    "findings": [],
                    "summary": "ok" if ok else "falha",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Página do jogo")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert len(reviews) == 1 and "bloqueia os imports" in reviews[0]
    assert state.acceptance == ["abre com npm start em localhost"]
    assert state.blocked_reason == "delivery", state.failure_history
    events = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert "story.escalated" not in events and len(judged) == 3
    await ctx.aclose()


def test_the_spec_says_the_criteria_as_they_are_now():
    """S-001, finding 348: SF-006's spec kept "0,25 s por casa" in its criteria under three logs
    that repeated the old wording, and the Architect planned from it."""
    from loompa.speckit.artifacts import replace_criteria

    spec = "# Spec\n\n## Critérios de aceitação (BDD)\n1. velho\n2. outro\n\n## Premissas\n- p\n"
    out = replace_criteria(spec, ["novo", "outro"])
    assert out == "# Spec\n\n## Critérios de aceitação (BDD)\n1. novo\n2. outro\n\n## Premissas\n- p\n"
    assert "## Critérios de aceitação (BDD)\n1. a" in replace_criteria("# Spec\n", ["a"])


def test_the_approved_screens_controls_are_read_with_their_limits_and_step(tmp_path):
    """S-001, findings 345 and 347: the alignment turned 0,75 s per beat into 33.3% on a slider
    from 25 to 100 in steps of 5, and the Worker changed the step to 0.1."""
    from loompa.design import DesignPaths
    from loompa.design.approved import controls_block, screen_controls

    folder = DesignPaths.of(tmp_path).approved("SF-6")
    (folder / "p").mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps({"screens": [{"id": "p", "dir": "p", "title": "Tema", "states": ["main"]}]})
    )
    (folder / "p" / "main.html").write_text(
        '<body><label for="vel">Velocidade</label>\n<input\n type="range" id="vel" min="25"\n'
        ' max="100" step="5" value="100" />\n<input type="text" id="nome">'
        '<label for="eu">Meu instrumento</label><select id="eu"><option>Surdo</option>'
        "<option>Caixa</option></select></body>"
    )
    assert screen_controls(tmp_path, "SF-6") == [
        "range “Velocidade”: min 25, max 100, step 5, value 100",
        "choice “Meu instrumento”: Surdo | Caixa",
    ]
    assert "## Controls on the approved screens" in controls_block(tmp_path, "SF-6")
    assert controls_block(tmp_path, "SF-X") == ""


async def test_the_spec_review_reads_the_other_cards_and_guards_the_cards_core(factory: Factory):
    """Plan 23.3 (findings 210, 231): a spec deferred its own card's core, and a part another
    meeting had already covered, with no list of the other cards to tell them apart."""
    from loompa.agents.product_owner import REVIEW_SYSTEM, ProductOwnerAgent

    seen: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "## Spec under review" in messages[-1].content:
            seen.append(messages[-1].content)
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    other = seed_story(ctx, "Publicar o app")
    sid = seed_story(ctx, "Ouvir um tema")
    await ProductOwnerAgent(ctx).review_spec(load_state(ctx, sid))
    assert f"## Other cards (open or delivered)\n- {other} (open): Publicar o app" in seen[-1]
    assert "never what this card itself asks for" in " ".join(REVIEW_SYSTEM.split())
    await ctx.aclose()
