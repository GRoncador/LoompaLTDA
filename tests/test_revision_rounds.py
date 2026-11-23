"""A correction continues the round it corrects (SP-026, 20/10): the kept conversation is the
cached prefix, the model sees what it read and changes only what came back."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents import revision
from loompa.agents.base import LoompaAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.revision import REVISE, Revision
from loompa.engine import load_state
from loompa.engine.graph import node_spec
from loompa.engine.state import StoryState
from loompa.factory import Factory
from loompa.llm import Message, ToolCall
from test_engine import factory, make_ctx, seed_story  # noqa: F401
from test_tools import scripted_loop


class _Writer(LoompaAgent):
    role = "product"
    display = "Writer"


async def _ask(agent: _Writer, story: StoryState, note: str) -> dict:
    return await agent.ask_json_with_tools(
        "write the spec",
        "the brief",
        agent.explore_tools(),
        story=story,
        revision=Revision("spec", note),
    )


async def test_a_correction_continues_the_round_and_names_what_changed(factory: Factory):  # noqa: F811
    read = [ToolCall("c1", "read_file", {"path": "app/calc.py"})]
    script, seen = scripted_loop([read, '{"v": 1}', '{"v": 2}', '{"v": 3}', '{"v": 4}'])
    ctx = make_ctx(factory, script)
    agent, story = _Writer(ctx), StoryState(story_id="S-1", title="t")

    assert await _ask(agent, story, "") == {"v": 1}
    (factory.root / "app" / "calc.py").write_text("def soma(a, b):\n    return a + b + 0\n")
    assert await _ask(agent, story, "criterion 2 is vague") == {"v": 2}
    sent = seen[-1]
    assert sent[0].content.startswith("write the spec") and sent[1].content == "the brief"
    assert any(m.role == "assistant" and m.content == '{"v": 1}' for m in sent)
    assert any(m.role == "tool" for m in sent)  # what it read is still there
    last = sent[-1].content
    assert last.startswith(REVISE.split("\n", 1)[0]) and "criterion 2 is vague" in last
    assert "app/calc.py" in last  # it changed since the first round read it
    kinds = [e["type"] for e in ctx.store.events_since(0, limit=1000)]
    assert kinds.count("round.continued") == 1

    assert await _ask(agent, story, "still vague") == {"v": 3}  # the second correction continues
    assert await _ask(agent, story, "and again") == {"v": 4}  # then a fresh round
    fresh = seen[-1]
    assert fresh[0].content.startswith("write the spec") and fresh[1].content == "the brief"
    assert len(fresh) == 2
    await ctx.aclose()


async def test_no_note_or_a_new_system_prompt_starts_fresh(factory: Factory):  # noqa: F811
    script, seen = scripted_loop(['{"v": 1}', '{"v": 2}', '{"v": 3}'])
    ctx = make_ctx(factory, script)
    agent, story = _Writer(ctx), StoryState(story_id="S-1", title="t")
    await _ask(agent, story, "")
    await _ask(agent, story, "")  # nothing came back: a first round again
    assert len(seen[-1]) == 2
    await agent.ask_json_with_tools(
        "another prompt",
        "the brief",
        agent.explore_tools(),
        story=story,
        revision=Revision("spec", "x"),
    )
    assert seen[-1][0].content.startswith("another prompt") and len(seen[-1]) == 2
    await ctx.aclose()


def test_the_kept_round_leaves_out_the_out_of_budget_prompt(tmp_path):
    from loompa.agents.base import FINAL_JSON

    msgs = [
        Message("system", "s"),
        Message("user", "u"),
        Message("user", FINAL_JSON),
        Message("assistant", "{}"),
    ]
    revision.save(
        tmp_path,
        "S-1",
        "spec",
        [m for m in msgs if m.content != FINAL_JSON],
        rounds=0,
        files_root=tmp_path,
    )
    saved = revision.resumable(tmp_path, "S-1", "spec", "s")
    assert saved is not None and all(m["content"] != FINAL_JSON for m in saved["messages"])


async def test_the_spec_written_consumes_every_critique_it_read(factory: Factory):  # noqa: F811
    from loompa.agents.dryrun import dry_run_script

    ctx = make_ctx(factory, dry_run_script)
    state = StoryState(story_id="S-1", title="Somar dois números")
    state.handoff.update(spec_review="old review", plan="old blocker", compliance_review="old")
    await node_spec(ctx, state)
    assert not {"spec_review", "plan", "compliance_review", "spec_check"} & set(state.handoff)
    await ctx.aclose()


async def test_a_document_sent_back_is_rewritten_from_the_one_the_review_judged(factory: Factory):  # noqa: F811
    import json as _json

    from loompa.agents.storyteller import DOC_TARGET_KEY, StorytellerAgent

    briefs: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        briefs.append(messages[-1].content)
        return _json.dumps(
            {
                "title": "Guia",
                "content": "# Guia\nPasso 1.\nPasso 2.",
                "target_path": "docs/guia.md",
            }
        )

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SD-1", title="Guia do testador")
    await StorytellerAgent(ctx).write(state)
    assert state.extra[DOC_TARGET_KEY] == "docs/guia.md" and "previous document" not in briefs[-1]
    state.hand_off("o passo 2 está vago", phase="docs_review")
    await StorytellerAgent(ctx).write(state)
    last = briefs[-1]
    assert "Your previous document" in last and "Passo 2." in last
    await ctx.aclose()


async def test_an_amend_sees_what_the_branch_already_holds(factory: Factory):  # noqa: F811
    """SB-012 (SP-026): "T1's files are not in the tree" was re-planned while 811d8f7 had them."""
    import json as _json

    from loompa.agents.architect import ArchitectAgent

    briefs: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        briefs.append(messages[1].content)
        return _json.dumps({"files": [], "tasks": [], "drop_tasks": [], "reason": "nada falta"})

    class _Trees:
        def get(self, sid):  # noqa: ANN001
            from types import SimpleNamespace

            return SimpleNamespace(path=factory.root)  # the amend reads the story's checkout

        def log(self, wt):  # noqa: ANN001
            return ["811d8f7 test(sb-012): dublê compartilhado + reproducer"]

        def diff_stat(self, wt):  # noqa: ANN001
            return " tests/helpers/falsos.js | 15 +++"

        def changed_files(self, wt):  # noqa: ANN001
            return ["src/casca.js", "tests/helpers/falsos.js"]

    ctx = make_ctx(factory, script)
    ctx.worktrees = _Trees()
    state = StoryState(story_id="SB-012", title="Boot")
    folder = factory.root / ".loompa" / "specs" / "SB-012"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plan.md").write_text("# Plano\n")
    (folder / "tasks.md").write_text("- [x] 1. test: reproducer\n- [ ] 2. fix: casca.js\n")
    await ArchitectAgent(ctx).amend(
        state, "os entregáveis do T1 não estão na árvore", source="worker"
    )
    assert "811d8f7" in briefs[-1] and "tests/helpers/falsos.js" in briefs[-1]
    await ctx.aclose()


async def test_a_spec_still_missing_the_request_goes_to_the_founder_not_on(factory: Factory):  # noqa: F811
    """SF-030 (SP-026, finding 108): the review said twice the freeze and the welcome were
    missing, the spec went on and the gap showed up in DEV after US$ 3."""
    import json as _json

    from loompa.comms import FounderAnswer, audit_executive_text
    from loompa.engine.graph import apply_founder_answer, node_spec_review
    from loompa.engine.state import BlockedReason

    reviews = {"n": 0}

    def script(model, messages, tools):  # noqa: ANN001
        reviews["n"] += 1
        return _json.dumps(
            {
                "approved": False,
                "unsupported": [],
                "missing": [],
                "request_gaps": ["congelamento de 1–2 dias"],
                "notes": "",
            }
        )

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SF-030", title="Congelamento e bem-vindo de volta")
    folder = factory.root / ".loompa" / "specs" / "SF-030"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "spec.md").write_text(
        "# Spec\n## Acceptance criteria\n1. Dado X, quando Y, então Z.\n"
    )
    state.spec_review_rounds = 1  # the first round was already sent back
    state = await node_spec_review(ctx, state)
    assert state.blocked_reason == BlockedReason.SPEC_GAPS
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "congelamento" in msg.context and not audit_executive_text(msg.context)
    assert [o.key for o in msg.options][:2] == ["rewrite", "accept"]

    again = apply_founder_answer(
        ctx, state.model_copy(deep=True), msg, FounderAnswer(option_key="rewrite")
    )
    assert again.phase == "spec" and again.spec_review_rounds == 1
    assert "congelamento" in again.handoff["spec_review"]

    on = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="accept"))
    assert on.phase == "spec_review"
    calls = reviews["n"]
    on = await node_spec_review(ctx, on)
    assert reviews["n"] == calls and on.blocked_reason is None  # no second review was paid
    await ctx.aclose()


def test_the_spec_and_its_review_check_that_what_the_story_builds_on_exists():
    """SP-027 (finding 119): SF-033 was specified twice, screens drawn, on final destinations the
    game did not compute; S-080's second slice had been left out of scope and never filed."""
    from loompa.agents.product import SYSTEM as WRITE
    from loompa.agents.product_owner import REVIEW_SYSTEM
    from loompa.spec_rules import PREREQUISITE_RULE

    assert PREREQUISITE_RULE in WRITE and PREREQUISITE_RULE in REVIEW_SYSTEM


async def test_a_review_that_only_doubts_the_spec_does_not_stop_the_story(factory: Factory):  # noqa: F811
    """SP-027 (finding 116): "where did the founder decide this", "split the card" and "reword
    criterion 32" stopped SF-030B as missing parts of the request; they are concerns."""
    import json as _json

    from loompa.engine.graph import node_spec_review

    def script(model, messages, tools):  # noqa: ANN001
        return _json.dumps(
            {
                "approved": False,
                "unsupported": [],
                "missing": ["a fonte das decisões do fundador", "dividir a entrega"],
                "request_gaps": [],
                "notes": "",
            }
        )

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SF-030B", title="Camada de retorno")
    folder = factory.root / ".loompa" / "specs" / "SF-030B"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "spec.md").write_text("# Spec\n## Acceptance criteria\n1. Dado X, quando Y, então Z.\n")
    state.spec_review_rounds = 1
    state = await node_spec_review(ctx, state)
    assert state.blocked_reason is None and "dividir a entrega" in state.review_notes
    await ctx.aclose()


def test_a_cut_that_opens_with_the_cards_subject_is_the_card():
    """SP-027 (finding 117): SF-030B cut its own core, worded otherwise than the title."""
    from loompa.agents.product import names_the_card

    title = "[Oportunidade] Camada de retorno: congelamento de 1–2 dias e bem-vindo de volta a partir do 3º dia"
    assert names_the_card("Bem-vindo de volta com presente adicional e duração real", title)
    assert not names_the_card("Exportar o histórico de ausências", title)
    assert not names_the_card("Finais feliz e triste", "Destinos finais")  # a real later slice


async def test_a_fix_that_did_not_clear_the_finding_continues_its_conversation(factory: Factory):  # noqa: F811
    """Finding 129 (SP-027): the fix after the Inspector ran three times from a fresh session,
    each one repeating the same change that did not reach the cause."""
    from loompa.agents.worker import FIX_AGAIN, WorkerAgent

    seen: list[list[Message]] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker":
            seen.append(list(messages))
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    state.failure_history = ['[findings]\n- UX-1 (medium): o texto some [in a.js] quoting: "x"']
    worker = WorkerAgent(ctx)
    await worker._fix_pass(state, wt)
    first = len(seen)
    assert first and not any("Your fix did not clear it" in m.content for m in seen[0])
    state.failure_history.append("[findings]\n- UX-1 (medium): o texto ainda some")
    await worker._fix_pass(state, wt)
    again = seen[first]
    assert again[0].content == seen[0][0].content  # the same conversation, its prefix cached
    assert "Your fix did not clear it" in again[-1].content and "ainda some" in again[-1].content
    assert FIX_AGAIN.splitlines()[0] in again[-1].content
    ids = {c.id for m in again for c in m.tool_calls}
    answered = {m.tool_call_id for m in again if m.role == "tool"}
    assert ids <= answered  # every call the last pass made has its result
    await ctx.aclose()


async def test_a_task_stopped_by_the_pause_goes_on_from_its_conversation(factory: Factory):  # noqa: F811
    """SP-031 (27/10): after every pause SF-038's task 1 started a fresh conversation and read
    everything again. The pause keeps it, and the task goes on from where it stopped."""
    import pytest

    from loompa.agents.worker import PAUSE_RESUME, WorkerAgent
    from loompa.llm import EnginePaused

    seen: list[list[Message]] = []
    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker":
            calls["n"] += 1
            seen.append(list(messages))
            if calls["n"] == 2:
                raise EnginePaused("worker")  # the founder paused between two rounds
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    state.failure_history = ['[findings]\n- UX-1 (medium): o texto some [in a.js] quoting: "x"']
    worker = WorkerAgent(ctx)
    with pytest.raises(EnginePaused):
        await worker._fix_pass(state, wt)
    # the guard's counts are kept with the paused conversation (SP-040)
    from loompa.agents.worker import PAUSED_KEY

    kept = json.loads(revision.path_for(ctx.root, sid, PAUSED_KEY.format(number=0)).read_text())
    assert set(kept["guard"]) >= {"since_write", "reads_in_a_row"}
    before = seen[-1]
    await worker._fix_pass(state, wt)
    resumed = seen[2]
    assert resumed[0].content == before[0].content and len(resumed) > len(before)
    assert PAUSE_RESUME.splitlines()[0] in resumed[-1].content
    assert "worker.pause_resumed" in [e["type"] for e in ctx.store.events_between(ctx.slug, "2000", "2999")]
    await ctx.aclose()


async def test_any_step_stopped_by_the_pause_goes_on_from_its_conversation(factory: Factory):  # noqa: F811
    """Founder, 29/10: a pause must cost no rework. A spec (any step with tools) stopped between
    two rounds goes on from its conversation on Play, with what it read, and starts fresh once
    the step ended."""
    import pytest

    from loompa.llm import EnginePaused

    read = [ToolCall("c1", "read_file", {"path": "app/calc.py"})]
    replies: list[Any] = [read, EnginePaused("product"), '{"v": 1}', '{"v": 2}']
    seen: list[list[Message]] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        seen.append(list(messages))
        reply = replies[len(seen) - 1]
        if isinstance(reply, BaseException):
            raise reply  # the founder paused between two rounds
        return reply

    ctx = make_ctx(factory, script)
    agent, story = _Writer(ctx), StoryState(story_id="S-1", title="t")
    with pytest.raises(EnginePaused):
        await _ask(agent, story, "")
    assert await _ask(agent, story, "") == {"v": 1}
    resumed = seen[-1]
    assert any(m.role == "tool" for m in resumed)  # what it read before the pause
    assert resumed[-1].content.startswith(revision.PAUSE_RESUME.split("\n", 1)[0])
    kinds = [e["type"] for e in ctx.store.events_since(0, limit=1000)]
    assert "round.pause_resumed" in kinds
    assert await _ask(agent, story, "") == {"v": 2}
    assert len(seen[-1]) == 2  # the step ended: the next call is a first round again
    await ctx.aclose()


async def test_a_step_paused_after_an_answer_gets_it_back_but_a_retry_asks_again(
    factory: Factory,  # noqa: F811
):
    """Founder, 29/10: a step that makes several calls in a row ran the first again when the
    pause caught the second. Its answer comes back after a pause, until the step's checkpoint;
    a step run again for any other reason asks again."""
    script, seen = scripted_loop(['{"v": 1}', '{"v": 2}', '{"v": 3}'])
    ctx = make_ctx(factory, script)
    agent, story = _Writer(ctx), StoryState(story_id="S-1", title="t")
    assert await agent.ask_json("classify", "the card", story=story) == {"v": 1}
    assert await agent.ask_json("classify", "the card", story=story) == {"v": 2}  # no pause
    revision.mark_paused(ctx.root, "S-1")
    assert await agent.ask_json("classify", "the card", story=story) == {"v": 2}
    assert len(seen) == 2
    revision.step_done(ctx.root, "S-1")
    assert await agent.ask_json("classify", "the card", story=story) == {"v": 3}
    await ctx.aclose()


def _gaps_script(settle: dict):
    import json as _json

    def script(model, messages, tools):  # noqa: ANN001
        if "Settle the spec's gaps" in messages[0].content:
            return _json.dumps(settle)
        return _json.dumps(
            {"approved": False, "unsupported": [], "missing": [], "request_gaps": ["qual domínio usar"], "notes": ""}
        )

    return script


def _spec_story(fac: Factory) -> StoryState:
    state = StoryState(
        story_id="SF-045",
        title="Aceitar o domínio real",
        founder_notes=["quero usar um dominio gratis da cloudflare ou equivalente"],
    )
    folder = fac.root / ".loompa" / "specs" / "SF-045"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "spec.md").write_text("# Spec\n## Acceptance criteria\n1. Dado X, quando Y, então Z.\n")
    state.spec_review_rounds = 1
    return state


async def test_a_gap_the_founder_already_answered_goes_back_to_the_spec_unasked(factory: Factory):  # noqa: F811
    """tamagotchi SF-045 (29/10): "redo the spec?" about a domain the founder had decided."""
    from loompa.engine.graph import node_spec_review

    settle = {"gaps": [{"gap": "qual domínio usar", "kind": "answered", "source": "founder note 1",
                        "answer": "a free subdomain of the free host; no paid domain", "question": "", "options": [], "why": ""}]}
    ctx = make_ctx(factory, _gaps_script(settle))
    state = await node_spec_review(ctx, _spec_story(factory))
    assert state.blocked_reason is None and state.phase == "spec"
    assert "a free subdomain" in state.handoff["spec_review"] and "founder note 1" in state.handoff["spec_review"]
    await ctx.aclose()


async def test_a_real_product_gap_is_a_question_with_options_not_a_retry(factory: Factory):  # noqa: F811
    from loompa.comms import FounderAnswer, audit_executive_text
    from loompa.engine.graph import apply_founder_answer, node_spec_review
    from loompa.engine.state import BlockedReason

    settle = {"gaps": [{"gap": "qual domínio usar", "kind": "product", "answer": "", "source": "",
                        "question": "Qual endereço o jogo vai ter?", "why": "Aparece para os jogadores.",
                        "options": [{"label": "Um endereço grátis com o nome do jogo", "recommended": True},
                                    {"label": "Um domínio que eu já tenho", "recommended": False}]}]}
    ctx = make_ctx(factory, _gaps_script(settle))
    state = await node_spec_review(ctx, _spec_story(factory))
    assert state.blocked_reason == BlockedReason.SPEC_GAPS
    msg = ctx.store.get_message(state.blocked_message_id)
    assert [o.key for o in msg.options] == ["answer", "accept", "skip"]
    assert "rewrite" not in [o.key for o in msg.options] and not audit_executive_text(msg.context)
    assert msg.questions[0].options[0].recommended
    on = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="answer", answers={"g0": "1"}))
    assert on.phase == "spec" and "Um domínio que eu já tenho" in on.handoff["spec_review"]
    # the review after the rewrite reads the founder's notes: the decision is there too
    # (SP-043, SF-065: the same question stopped the story again, found by Wonka)
    assert "Qual endereço o jogo vai ter? → Um domínio que eu já tenho" in on.founder_notes
    await ctx.aclose()


async def test_the_founders_own_words_on_a_spec_question_become_a_note(factory: Factory):  # noqa: F811
    from loompa.comms import FounderAnswer
    from loompa.engine.graph import apply_founder_answer, node_spec_review

    settle = {"gaps": [{"gap": "o que as setas fazem", "kind": "product", "answer": "", "source": "",
                        "question": "As setas apertam os botões ou só movem a seleção?", "why": "Muda o jogo.",
                        "options": [{"label": "Só movem a seleção", "recommended": True},
                                    {"label": "Apertam os botões", "recommended": False}]}]}
    ctx = make_ctx(factory, _gaps_script(settle))
    state = await node_spec_review(ctx, _spec_story(factory))
    msg = ctx.store.get_message(state.blocked_message_id)
    on = apply_founder_answer(
        ctx, state, msg, FounderAnswer(option_key="answer", text="as setas movem, o Enter aperta")
    )
    assert "as setas movem, o Enter aperta" in on.founder_notes
    assert not any(n.startswith("The founder answered") for n in on.founder_notes)
    await ctx.aclose()


async def test_a_stop_reaches_the_founder_explained_option_by_option(factory: Factory):  # noqa: F811
    """29/10: "redo / go on without it / later" with nothing said of what each would do."""
    import json as _json

    from loompa.agents.master import MasterAgent
    from loompa.comms import FounderMessage, MessageKind, Option, audit_executive_text

    def script(model, messages, tools):  # noqa: ANN001
        assert "Explain a note to the founder" in messages[0].content
        return _json.dumps({
            "what_happened": "A ficha do álbum parou antes do plano: faltou dizer se a seção mostra uma lista.",
            "why_you": "É uma escolha do que o jogador vê.",
            "options": [{"key": "rewrite", "effect": "A especificação é refeita com a lista.", "risk": "nenhum"},
                        {"key": "accept", "effect": "Segue sem a seção.", "risk": "A ficha fica sem as curiosidades."}],
            "recommend_why": "O desenho aprovado já mostra a lista.",
        })

    ctx = make_ctx(factory, script)
    msg = FounderMessage(
        kind=MessageKind.BLOCKED, title="t", context="História: “Ficha”\n\nA especificação ainda não cobre…",
        options=[Option(key="rewrite", label="Refazer", recommended=True), Option(key="accept", label="Seguir sem")],
    )
    state = StoryState(story_id="SF-048", title="Ficha")
    assert await MasterAgent(ctx).explain(state, msg, "spec gaps")
    assert msg.context.startswith("História: “Ficha”\n\nO que está acontecendo:")
    assert "Recomendação: O desenho aprovado" in msg.context and "Detalhes:" in msg.context
    assert msg.options[1].description == "Segue sem a seção. Risco: A ficha fica sem as curiosidades."
    assert not audit_executive_text(msg.context)
    await ctx.aclose()


async def test_the_gaps_are_settled_against_the_approved_screens(factory: Factory):  # noqa: F811
    """tamagotchi SF-048: "a list or only the tapped item?" — the approved drawing shows both."""
    import json as _json

    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.design import DesignPaths

    folder = DesignPaths.of(factory.root).approved("SF-048")
    (folder / "ficha").mkdir(parents=True)
    (folder / "ficha" / "main.html").write_text("<ul class='lista-curiosidades'><li>Dragão</li></ul>")
    (folder / "manifest.json").write_text(_json.dumps({"screens": [{"id": "ficha", "dir": "ficha", "states": ["main"]}]}))
    seen = []

    def script(model, messages, tools):  # noqa: ANN001
        seen.append(messages[-1].content)
        return _json.dumps({"gaps": [{"gap": "lista ou item", "kind": "answered", "answer": "a list", "source": "approved screen"}]})

    ctx = make_ctx(factory, script)
    out = await ProductOwnerAgent(ctx).settle_gaps(StoryState(story_id="SF-048", title="Ficha"), ["lista ou item"])
    assert out and out[0]["kind"] == "answered" and "lista-curiosidades" in seen[0]
    await ctx.aclose()


async def test_an_existing_document_is_edited_not_written_over(factory: Factory):  # noqa: F811
    """tamagotchi SD-005 (SP-035): to fix one line of Custos the Storyteller wrote a 12-line
    business.md over its 46 lines. A rewrite that drops sections is asked again with the
    committed document, and is never written while it still drops them."""
    import json as _json
    import subprocess

    from loompa.agents.storyteller import StorytellerAgent

    doc = factory.root / ".loompa" / "company" / "business.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("# Modelo\n## Problema\np\n## Canais\nc\n## Custos\n- domínio R$ 40/ano\n")
    subprocess.run(["git", "add", "-f", str(doc)], cwd=factory.root, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "docs"],
        cwd=factory.root,
        check=True,
    )
    answers = [
        "# Modelo\n## Custos\n- domínio gratuito\n",  # drops Problema and Canais
        "# Modelo\n## Problema\np\n## Canais\nc\n## Custos\n- domínio gratuito\n",
    ]
    asked: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        asked.append(messages[-1].content)
        content = answers.pop(0) if answers else "# Modelo\n## Custos\nx\n"
        return _json.dumps(
            {"title": "Modelo", "content": content, "target_path": "company/business.md"}
        )

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SD-5", title="Ajustar a linha de Custos")
    await StorytellerAgent(ctx).write(state)
    assert len(asked) == 2 and "The document as it is now" in asked[1] and "## Problema" in asked[1]
    assert "## Problema" in doc.read_text() and "gratuito" in doc.read_text()
    # still dropping after the second try: the document stays as it was
    await StorytellerAgent(ctx).write(state)
    assert "## Canais" in doc.read_text() and "dropped sections" in state.review_notes
    await ctx.aclose()


def test_a_document_path_from_the_repository_root_counts_once():
    from loompa.agents.storyteller import doc_target

    assert doc_target(".loompa/docs/a.md", "SD-6") == "docs/a.md"
    assert doc_target("/company/b.md", "SD-6") == "company/b.md"
    assert doc_target("", "SD-6") == "docs/sd-6.md"


def test_one_section_renamed_is_an_edit_two_dropped_are_a_loss():
    from loompa.agents.storyteller import lost_sections

    before = "# M\n## Problema\np\n## Canais\nc\n## Custos\nx\n"
    assert lost_sections(before, "# M\n## Dor\np\n## Canais\nc\n## Custos\ny\n") == []
    assert lost_sections(before, "# M\n## Custos\ny\n") == ["problema", "canais"]


async def test_a_storys_own_draft_can_be_rewritten_shorter(factory: Factory):  # noqa: F811
    """tamagotchi SD-006 (SP-036): the founder asked to cut its own uncommitted draft to two
    sections, and the guard kept the long draft."""
    import json as _json

    from loompa.agents.storyteller import StorytellerAgent

    doc = factory.root / ".loompa" / "docs" / "publicacao.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("# D\n## A\n" + "a\n" * 50 + "## B\nb\n## C\nc\n")

    def script(model, messages, tools):  # noqa: ANN001
        return _json.dumps({"title": "D", "content": "# D\n## Rota\nsite\n", "target_path": "docs/publicacao.md"})

    ctx = make_ctx(factory, script)
    await StorytellerAgent(ctx).write(StoryState(story_id="SD-6", title="Nota de publicação"))
    assert doc.read_text() == "# D\n## Rota\nsite"
    await ctx.aclose()


def test_a_resumed_guard_goes_on_from_the_counts_it_had():
    """SP-040: SF-060's task 3 read for two hours with no write; each pause and resume started a
    fresh guard, and the lookups never reached the limit that closes them."""
    from loompa.agents.loopguard import LoopGuard

    first = LoopGuard(None, write_budget=12)
    first.since_write, first.reads_in_a_row = 20, 7
    second = LoopGuard(None, write_budget=12)
    second.resume(first.counts())
    assert second.since_write == 20 and second.reads_in_a_row == 7
    second.resume(None)  # nothing kept: as it was
    assert second.since_write == 20


async def test_a_task_resumed_after_a_pause_may_edit_what_it_read_before_it(factory: Factory):  # noqa: F811
    """SP-044, SF-065B: after a resume the first edit was refused ("read it with read_file
    before changing it") and the file read again, though its text was above, unchanged."""
    import pytest

    from loompa.agents.worker import WorkerAgent
    from loompa.llm import EnginePaused, ToolCall

    seen: list[list[Message]] = []
    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) != "worker":
            return dry_run_script(model, messages, tools)
        calls["n"] += 1
        seen.append(list(messages))
        if calls["n"] == 1:
            return [ToolCall("r1", "read_file", {"path": "app/util.py"})]
        if calls["n"] == 2:
            raise EnginePaused("worker")
        if calls["n"] == 3:
            return [ToolCall("w1", "write_file", {"path": "app/util.py", "content": "def dobro(x):\n    return 2 * x\n", "reason": "dobro somava em vez de multiplicar; troco pela multiplicação"})]
        return [ToolCall(f"d{calls['n']}", "done", {"summary": "pronto"})]

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Somar")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    # a file the task does not name (a named one comes preloaded, read already)
    (wt.path / "app" / "util.py").write_text("def dobro(x):\n    return x + x\n")
    state.allowed_paths = ["app/calc.py", "app/util.py"]
    state.failure_history = ["[findings]\n- QA-1 (medium): soma errada [in app/calc.py]"]
    worker = WorkerAgent(ctx)
    with pytest.raises(EnginePaused):
        await worker._fix_pass(state, wt)
    await worker._fix_pass(state, wt)
    after_write = seen[3]  # the call after the write: its result is the last message
    result = next(m for m in reversed(after_write) if m.role == "tool")
    assert "before changing it" not in result.content
    await ctx.aclose()


async def test_a_meeting_stops_only_the_story_it_changes(factory: Factory):  # noqa: F811
    """SP-044: restarting SF-064B stopped the whole engine and cancelled SF-065B's model call
    and test run in flight. Only the story the meeting changes stops, and it is not dispatched
    again until the meeting is applied."""
    import asyncio

    from loompa.engine.scheduler import Scheduler

    ctx = make_ctx(factory, lambda *a: "{}")
    sched = Scheduler(ctx)
    other = asyncio.create_task(asyncio.sleep(30), name="story:S-2")
    moving = asyncio.create_task(asyncio.sleep(30), name="story:S-1")
    sched.running = {"S-1": moving, "S-2": other}
    await sched.stop_stories({"S-1"})
    assert moving.cancelled() and not other.done()
    assert "S-1" not in sched.running and "S-2" in sched.running and "S-1" in sched.held
    sched.release({"S-1"})
    assert not sched.held
    other.cancel()
    await ctx.aclose()


async def test_a_paused_conversation_too_long_to_go_on_starts_over(factory: Factory):  # noqa: F811
    """app-batucada SF-004 (21/11): the fix round's conversation was 314k tokens when paused;
    resumed, each call re-read it whole for twenty minutes. Past the ceiling the pass starts over."""
    import pytest

    from loompa.agents import worker as wmod
    from loompa.agents.worker import PAUSED_KEY, WorkerAgent
    from loompa.llm import EnginePaused

    calls = {"n": 0}
    seen: list[list[Message]] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker":
            calls["n"] += 1
            seen.append(list(messages))
            if calls["n"] == 2:
                raise EnginePaused("worker")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    state.failure_history = ['[findings]\n- UX-1 (medium): o texto some [in a.js] quoting: "x"']
    worker = WorkerAgent(ctx)
    with pytest.raises(EnginePaused):
        await worker._fix_pass(state, wt)
    path = revision.path_for(ctx.root, sid, PAUSED_KEY.format(number=0))
    kept = json.loads(path.read_text())
    kept["messages"].append({"role": "tool", "content": "x" * (wmod.RESUME_CEILING_TOKENS * 4 + 8)})
    path.write_text(json.dumps(kept))
    await worker._fix_pass(state, wt)
    assert len(seen[2]) <= 2  # a fresh conversation: system and the task
    assert "worker.pause_dropped" in [e["type"] for e in ctx.store.events_between(ctx.slug, "2000", "2999")]
    await ctx.aclose()


def test_the_guard_keeps_its_stall_counts_across_a_pause():
    from loompa.aci.tools import ToolResult
    from loompa.agents.loopguard import LoopGuard

    g = LoopGuard(None)
    g.after("run_tests", {}, ToolResult(True, "[jest/vitest] PASS (3 passed)"), None)
    g.after("search", {"pattern": "a"}, ToolResult(True, "x"), None)
    again = LoopGuard(None)
    again.resume(g.counts())
    assert again.green and again.checked and again.unchanged == g.unchanged


async def test_a_pause_does_not_refill_the_pass_budget(factory: Factory, monkeypatch):  # noqa: F811
    """app-batucada SF-004 (21/11): five restarts each gave the fix round a fresh call budget,
    and it ran 38 calls and four hours."""
    import pytest

    from loompa.agents import worker as wmod
    from loompa.agents.worker import PAUSED_KEY, WorkerAgent
    from loompa.llm import EnginePaused

    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker":
            calls["n"] += 1
            if calls["n"] == 2:
                raise EnginePaused("worker")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    state.failure_history = ['[findings]\n- UX-1 (medium): o texto some [in a.js] quoting: "x"']
    worker = WorkerAgent(ctx)
    with pytest.raises(EnginePaused):
        await worker._fix_pass(state, wt)
    path = revision.path_for(ctx.root, sid, PAUSED_KEY.format(number=0))
    kept = json.loads(path.read_text())
    kept["messages"] += [{"role": "assistant", "content": f"r{i}"} for i in range(200)]
    path.write_text(json.dumps(kept))
    budgets: list[int] = []
    real = WorkerAgent.tool_loop

    async def spy(self, *a, **kw):  # noqa: ANN001
        budgets.append(kw.get("max_iterations"))
        return await real(self, *a, **kw)

    monkeypatch.setattr(WorkerAgent, "tool_loop", spy)
    await worker._fix_pass(state, wt)
    assert budgets and budgets[0] == wmod.RESUME_MIN_CALLS
    await ctx.aclose()


async def test_a_new_gap_after_the_founders_answer_gets_the_product_owners_pass_again(factory: Factory):  # noqa: F811
    """app-batucada SF-019 (S-004, Wonka): after the founder answered, the rewrite's review found a
    new gap; the mark of the first pass sent it straight to him, although it only had to cite an
    open card. The answer clears the mark: the new gap is settled first."""
    from loompa.comms import FounderAnswer
    from loompa.engine.graph import GAPS_SETTLED_KEY, apply_founder_answer, node_spec_review
    from loompa.engine.state import BlockedReason

    settle = {"gaps": [{"gap": "qual domínio usar", "kind": "product", "answer": "", "source": "",
                        "question": "Qual endereço?", "why": "Aparece.",
                        "options": [{"label": "Grátis", "recommended": True}, {"label": "Meu", "recommended": False}]}]}
    ctx = make_ctx(factory, _gaps_script(settle))
    state = await node_spec_review(ctx, _spec_story(factory))
    assert state.blocked_reason == BlockedReason.SPEC_GAPS and state.extra.get(GAPS_SETTLED_KEY)
    msg = ctx.store.get_message(state.blocked_message_id)
    on = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="answer", answers={"g0": "1"}))
    assert not on.extra.get(GAPS_SETTLED_KEY)
    await ctx.aclose()


async def test_settling_sees_the_open_cards_and_leaves_publishing_to_its_flow(factory: Factory):  # noqa: F811
    """app-batucada SF-014 and SF-019 (S-004, Wonka): a deferral an open card covers, and putting
    the product online, are not the founder's questions; with no platform yet he is asked where
    to publish, once."""

    from loompa.engine.graph import node_spec_review

    seen: list[str] = []
    settle = {"gaps": [{"gap": "qual domínio usar", "kind": "publishing", "source": "publishing flow",
                        "answer": "the spec delivers the production build; the hosting is the publishing flow's",
                        "question": "", "options": [], "why": ""}]}
    inner = _gaps_script(settle)

    def script(model, messages, tools):  # noqa: ANN001
        seen.append(messages[-1].content)
        return inner(model, messages, tools)

    seed_story(make_ctx(factory), "Outro card aberto")
    ctx = make_ctx(factory, script)
    state = await node_spec_review(ctx, _spec_story(factory))
    assert state.blocked_reason is None and state.phase == "spec"  # back to the spec, unasked
    asked = next(c for c in seen if "## Gaps the spec review found" in c)
    assert "## Open cards" in asked and "Outro card aberto" in asked
    titles = [m.title for m in ctx.store.list_messages(ctx.slug, "pending")]
    assert titles.count("Onde publicar o produto?") == 1
    await ctx.aclose()
