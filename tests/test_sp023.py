"""Tamagotchi SP-023 (18-19/10): what the validation sprint of ADR-0064 found in the factory."""

from __future__ import annotations

from loompa.conversations import ConversationBoard, render_delivered
from loompa.engine.state import Stage
from loompa.factory import Factory
from test_engine import factory, make_ctx  # noqa: F401


def test_a_meeting_knows_every_delivered_story_not_only_the_newest(factory: Factory):  # noqa: F811
    """C-062: S-079 was delivered 53 stories back; the Product Owner, shown the newest 30, called
    it "not built yet" and kept the report that measures it out of the sprint."""
    ctx = make_ctx(factory)
    for n in range(35):
        ctx.store.upsert_story(
            {"id": f"S-{n:03d}", "factory": ctx.slug, "title": f"Entrega {n}", "stage": Stage.DONE}
        )
    delivered = ConversationBoard(ctx.store, ctx.slug).delivered(limit=30)
    assert len(delivered) == 35
    text = render_delivered(delivered)
    assert sum(1 for c in delivered if c.older) == 5
    assert "Delivered earlier (also built):" in text
    assert all(f"S-{n:03d}" in text for n in range(35))


async def test_a_fix_to_metrics_code_runs_as_a_fix_and_never_asks_its_kind(factory: Factory):  # noqa: F811
    """SB-007: a bugfix card the classifier marked `analytics` had no route, the founder was asked
    its kind, and the answer `code` led to the same question: the decided kind wins."""
    import json

    from loompa.agents.dryrun import dry_run_script
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.engine.graph import node_intake
    from loompa.engine.state import StoryKind
    from test_engine import load_state

    def script(model, messages, tools):
        if "Classify the story" in messages[0].content:
            return json.dumps(
                {"kind": "bugfix", "complexity": "STANDARD", "markers": ["analytics"], "reason": "x"}
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Filtrar o numerador da conversão pelo mês", kind="bugfix").story_id
    po.admit(sid)
    state = await node_intake(ctx, load_state(ctx, sid))
    assert state.blocked_reason is None
    assert state.kind == StoryKind.BUGFIX and "analytics" not in state.markers
    assert "dev" in state.route


def test_an_approved_screen_too_long_for_the_brief_is_cut_at_a_line_and_says_where_it_is(
    factory: Factory,  # noqa: F811
):
    """SF-027 got SX-003's style rules cut in the middle of one and asked the founder for the
    whole drawing: the cut falls on a whole rule and names the folder to read."""
    import json

    from loompa.design import DesignPaths
    from loompa.design.approved import cited_screens_brief

    ctx = make_ctx(factory)
    folder = DesignPaths.of(ctx.root).approved("SX-003")
    (folder / "som").mkdir(parents=True)
    rules = "\n".join(f".regra-{n} {{ color: #0f380f; padding: {n}px }}" for n in range(300))
    html = f'<html><style>{rules}</style><body><main id="som">Som</main></body></html>'
    (folder / "som" / "main.html").write_text(html)
    (folder / "manifest.json").write_text(
        json.dumps({"story_id": "SX-003", "screens": [{"id": "som", "dir": "som", "title": "Som", "states": ["main"]}]})
    )
    brief = cited_screens_brief(ctx.root, "SF-027", "conforme a SX-003", limit=2000)
    assert "[cut here; the whole screen is in" in brief
    body = brief.split("Style rules:\n", 1)[-1].split("\n[cut here", 1)[0]
    assert all(line.rstrip().endswith("}") for line in body.splitlines() if line.strip())


def test_the_card_shows_the_tier_of_the_last_call_not_the_story(factory: Factory):  # noqa: F811
    """SB-011's task 3 was COMPLEX and its Worker ran on tier 1, while the card said "(T2)"."""
    ctx = make_ctx(factory)
    ctx.store.upsert_story({"id": "SB-011", "factory": ctx.slug, "title": "Álbum", "stage": Stage.DEV})
    ctx.emit("llm.call", story_id="SB-011", role="worker", model="x/forte", tier="tier1")
    activity = ctx.store.story_activity("SB-011")
    assert activity["tier"] == "tier1" and activity["model"] == "x/forte"


async def test_a_card_answered_at_intake_runs_again(factory: Factory):  # noqa: F811
    """SB-007: the founder chose its kind, intake's resume put it on the backlog stage, and the
    scheduler (which never runs backlog cards) left it there for over an hour."""
    import json

    from loompa.agents.dryrun import dry_run_script
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.comms import FounderAnswer
    from loompa.engine import Scheduler
    from loompa.engine.graph import apply_founder_answer
    from test_engine import load_state

    def script(model, messages, tools):
        if "Classify the story" in messages[0].content:
            return json.dumps(
                {"kind": "feature", "complexity": "STANDARD", "markers": ["analytics"], "reason": "x"}
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Filtro do relatório").story_id
    po.admit(sid)
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_message_id, "a feature card with the analytics marker still asks"
    msg = ctx.store.get_message(state.blocked_message_id)
    # the founder answers from another process (`loompa inbox reply`): only the saved state counts
    state = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="research"))
    assert state.phase == "intake" and state.stage == Stage.SPEC


async def test_a_delivery_note_without_a_summary_never_rewrites_the_title(factory: Factory):  # noqa: F811
    """SB-010's delivery read "Save sem um valor do código faz o álbum montar vazio": the
    fallback summary repeated the title and the founder-text swap rewrote `estagio_vida`."""
    from loompa.agents.deployer import DeployerAgent
    from loompa.comms.executive import compose_delivery_message
    from loompa.engine.state import StoryState

    def broken(model, messages, tools):  # the summary call fails: the fallback is used
        raise RuntimeError("no summary")

    ctx = make_ctx(factory, broken)
    title = '[Bug colateral] Save sem estagio_vida faz o álbum montar vazio ("Obtidos: 0 de 9")'
    state = StoryState(story_id="SB-010", title=title)
    summary = await DeployerAgent(ctx)._summary(state, "", ["a", "b"])
    msg = compose_delivery_message(
        factory=ctx.slug, story_id="SB-010", story_title=title, summary=summary, pr_url=None
    )
    assert f"“{title}”" in msg.context
    assert "valor do código" not in msg.context
    assert "2 passos concluídos" in msg.context


def test_a_comment_that_names_a_few_modules_is_not_a_list_of_them(tmp_path):
    """SF-027: tests/abertura.test.js named src/sprites.js, src/lcd_screen.js and src/casca.js in
    a comment; the plan was told to add src/ajustes_som.js to "its list" and the Worker spent 30
    calls looking for it."""
    from loompa.plan_check import registries_left_out
    from test_gates_sp019 import _repo

    mods = ["abertura", "casca", "sprites"]
    _repo(
        tmp_path,
        {
            **{f"src/{m}.js": "export {}" for m in mods},
            "tests/abertura.test.js": "// sprites (src/sprites.js) → casca (src/casca.js), "
            "abertura (src/abertura.js)\nit('x', () => {});\n",
            "sw.js": "const ARQUIVOS = [" + ",".join(f"'./src/{m}.js'" for m in mods) + "];",
        },
    )
    task = "Criar src/ajustes_som.js com a lógica do ajuste"
    problems = registries_left_out(tmp_path, [task], ["src/ajustes_som.js"])
    assert len(problems) == 1 and ", and sw.js lists" in problems[0]


def test_lookups_close_after_two_write_notes_ignored_with_nothing_written():
    """SF-027's Worker read through five "write now" notes twice, 30 lookups each, no write."""
    from loompa.aci.tools import ToolResult
    from loompa.agents.loopguard import LoopGuard

    guard = LoopGuard(None, write_budget=4)
    ok = ToolResult(True, "x")
    for i in range(8):
        assert guard.before("read_file", {"path": f"src/m{i}.js"}) is None
        guard.after("read_file", {"path": f"src/m{i}.js"}, ok, None)
    closed = guard.before("read_file", {"path": "src/outro.js"})
    assert closed is not None and not closed.ok and "Lookups are closed" in closed.output
    assert guard.before("run_tests", {}) is None  # running and writing stay open
    guard.after("edit_file", {"path": "src/m0.js"}, ok, None)
    assert guard.before("read_file", {"path": "src/outro.js"}) is None


SB011_TASKS = [
    "[STANDARD] Create tests/sb011_album_390.test.js with the reproduction of the defect",
    "[STANDARD] Fix the cause in src/estilo.css, editing the existing `.nome-album` rule",
    "[COMPLEX] Add to tests/sb011_album_390.test.js the browser cases at 390 px (as in "
    "tests/acessibilidade.test.js); if a case shows a real limit, adjust src/estilo.css too",
]


def test_a_task_that_writes_tests_does_not_make_the_story_complex():
    """SB-011 (finding 65): a 5-line CSS fix became COMPLEX, with a pre-flight, because its
    browser-test task was marked COMPLEX; a product task still counts."""
    from loompa.plan_check import size_signals, test_task

    assert test_task(SB011_TASKS[2]) and not test_task(SB011_TASKS[1])
    assert size_signals(SB011_TASKS, ["src/estilo.css", "tests/sb011_album_390.test.js"]) == []
    product = [*SB011_TASKS[:2], "[COMPLEX] Rewrite src/persistencia.js to migrate the save"]
    assert size_signals(product, ["src/persistencia.js"]) == ["tasks 3 are COMPLEX"]


def test_a_test_task_marked_complex_runs_on_the_workers_default_tier():
    """SB-011's task 3 ran an hour on tier 1 to write browser tests for a 5-line fix."""
    from types import SimpleNamespace

    from loompa.agents.worker import WorkerAgent
    from loompa.config.schema import LoompaConfig
    from loompa.engine.state import StoryState
    from loompa.speckit.artifacts import TaskItem

    cfg = LoompaConfig()
    cfg.models.roles["worker"] = "tier2"
    agent = WorkerAgent(SimpleNamespace(config=cfg, language="en"))
    state = StoryState(story_id="SB-011", title="Álbum")
    tests = TaskItem(number=3, text=SB011_TASKS[2].removeprefix("[COMPLEX] "), complexity="COMPLEX")
    code = TaskItem(number=4, text="Rewrite src/persistencia.js", complexity="COMPLEX")
    assert agent._task_tier(state, tests) == "tier2"
    assert agent._task_tier(state, code) == "tier2"
    state.extra["task_attempts"] = {"4": 2, "3": 2}
    assert agent._task_tier(state, code) == "tier1"
    assert agent._task_tier(state, tests) == "tier2"


def test_a_standard_bugfix_plans_tests_under_the_same_ceiling_as_a_simple_story():
    """SB-007 and SB-011 (finding 65): 4 and 5 lines of fix, 274 and 248 lines of tests; the
    ceiling of ADR-0064 §8 held only SIMPLE plans."""
    from loompa.agents.architect import SMALL_BUGFIX_NOTE
    from loompa.plan_check import simple_test_ceiling

    plan = "- Critério 1 → tests/a.test.js: one; two; three\n- Critério 2 → tests/a.test.js: one\n"
    (problem,) = simple_test_ceiling(plan, [], simple=True)
    assert "criterion 1 has 3 tests" in problem and "STANDARD bugfix" in problem
    assert "two tests per acceptance criterion" in SMALL_BUGFIX_NOTE
    assert "not COMPLEX" in SMALL_BUGFIX_NOTE


async def test_the_meeting_counts_every_story_of_the_last_sprint_and_its_week_from_local_monday(
    factory: Factory,  # noqa: F811
    monkeypatch,
):
    """C-062 (finding 57) opened on Sunday 21:09 in São Paulo with "11 de 11 entregues" for an
    11-of-12 sprint and "US$ 0,02" spent in the week: the week had turned at UTC midnight."""
    from datetime import UTC, datetime, timedelta

    from loompa import meeting_status
    from loompa.finance import week_start_iso

    ctx = make_ctx(factory, dry_run=True)
    totals = {"stories": 12, "planned": 11, "joined": 1, "delivered": 11, "cancelled": 1}
    monkeypatch.setattr(
        meeting_status, "_last_report", lambda _c: {"sprint": {"id": "SP-022"}, "totals": totals}
    )
    text = meeting_status._numbers_block(ctx, [])
    assert "• Último sprint (SP-022): 11 de 12 entregues (1 cancelada ou retirada)" in text
    start = datetime.fromisoformat(week_start_iso())
    local = start.astimezone()
    assert local.weekday() == 0 and (local.hour, local.minute) == (0, 0)
    assert start.tzinfo == UTC and datetime.now(UTC) - start < timedelta(days=7)
    assert f"• Gasto nesta semana (desde {local:%d/%m}): " in text
    await ctx.aclose()


def test_a_delivered_design_card_reads_as_closed_with_its_build_still_to_do():
    """C-061 (finding 54): the Product Manager said the delivered SX-003 "stays in the backlog
    until the screen exists"; a design card's delivery is the approved screen."""
    from loompa.conversations import DeliveredCard

    text = render_delivered(
        [
            DeliveredCard(id="SX-003", title="Tela de som", kind="design"),
            DeliveredCard(id="SF-025", title="Diário", kind="code"),
        ]
    )
    assert '- SX-003 · design (closed: the screen is approved; building it is a separate story)' in text
    assert '- SF-025 · "Diário"' in text


def test_a_delivery_summary_drops_the_sentence_about_the_factorys_backstage():
    """SF-027 (finding 67): "a nota do trabalhador avisa que ninguém julgou a aparência"."""
    from loompa.agents.deployer import without_backstage

    text = (
        "Agora o jogo tem a tela de som, com volume de 0 a 10. A nota do trabalhador avisa que "
        "ninguém julgou a aparência. Vale abrir no celular e conferir o botão."
    )
    assert without_backstage(text) == (
        "Agora o jogo tem a tela de som, com volume de 0 a 10. Vale abrir no celular e conferir o "
        "botão."
    )


def test_an_amendment_sees_every_task_of_the_story_done_or_open():
    """SB-010: the second note's amendment read the first 3000 characters of tasks.md; task 6,
    done, started at 3551, and task 8 did its change again."""
    from loompa.agents.architect import AMEND_TASKS_CHARS, tasks_for_amend

    long = "ajustar src/persistencia.js " + "detalhe " * 80
    md = "# Tasks\n\n" + "\n".join(
        f"- [{'x' if n <= 6 else ' '}] T{n}: [STANDARD] {long}" for n in range(1, 10)
    )
    assert md.index("T6:") > 3000
    shown = tasks_for_amend(md)
    assert len(shown) <= AMEND_TASKS_CHARS
    assert "- T6 [done] [STANDARD] ajustar src/persistencia.js" in shown
    assert "- T9 [open]" in shown


async def test_a_card_the_po_agreed_to_in_the_chat_joins_the_running_sprint_without_a_second_review(
    factory: Factory,  # noqa: F811
):
    """C-064 (§5): the founder put SB-007 back in the running sprint, the Product Owner agreed in
    its turn, and the commit still asked for "Pedir a avaliação", which said the same 42 s later.
    A card the founder adds after that turn still needs a review."""
    import json

    import pytest

    from loompa.agents import Conversations, ProductOwnerAgent
    from loompa.agents.dryrun import dry_run_script, role_of
    from loompa.conversations import ConversationError, ConversationKind, MeetingMode
    from loompa.sprints import SprintBoard
    from test_sprint_meeting import running_sprint

    def script(model, messages, tools):
        if role_of(messages) == "product_owner" and "review of the running sprint" in messages[0].content:
            return json.dumps({"reply": "Faz sentido: a correção volta ao sprint.", "ops": []})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    running_sprint(ctx, "Login")
    po = ProductOwnerAgent(ctx)
    back = po.add_item("Corrigir a conversão").story_id
    later = po.add_item("Exportar CSV").story_id
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.choose(conv.id, MeetingMode.CURRENT)
    chats.edit(conv.id, [{"op": "update", "ref": back, "in_sprint": True}])
    with pytest.raises(ConversationError, match="avaliação dele"):
        await chats.commit(conv.id)  # nobody judged it yet
    await chats.say(conv.id, f"a {back} volta para o sprint")
    chats.edit(conv.id, [{"op": "update", "ref": later, "in_sprint": True}])
    with pytest.raises(ConversationError, match=f"{later} entrou no rascunho depois"):
        await chats.commit(conv.id)
    chats.edit(conv.id, [{"op": "update", "ref": later, "in_sprint": False}])
    result = await chats.commit(conv.id)
    assert result.joined == [back]
    assert back in SprintBoard(ctx.store, ctx.slug).running().story_ids
    await ctx.aclose()
