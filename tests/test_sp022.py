"""Tamagotchi SP-022 (18/10): what the validation sprint of ADR-0063 found in the factory."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from loompa import gates
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.engine import Scheduler
from loompa.factory import Factory
from loompa.llm import Message
from test_dashboard import client  # noqa: F401
from test_engine import factory, make_ctx, seed_story  # noqa: F401


async def test_a_demoted_plan_rule_turns_into_a_note_without_crashing_the_review(
    factory: Factory,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    """SF-022 stopped in plan_review four times: the report is frozen, and the first plan problem
    of a demoted rule (ADR-0061) was written onto it."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            plan = json.loads(dry_run_script(model, messages, tools))
            plan["tasks"] = [*plan.get("tasks", []), "Ajustar app/antigo.py"]
            return json.dumps(plan)
        return dry_run_script(model, messages, tools)

    monkeypatch.setattr(gates, "demoted", lambda store, factory, gate: {"missing_file"})
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Consertar a versão principal")
    await Scheduler(ctx).run()
    events = [e for e in ctx.store.events_since(0, limit=10_000) if e["story_id"] == sid]
    assert not [e for e in events if e["type"] == "story.error"]
    checked = [e for e in events if e["type"] == "plan.checked"]
    assert checked and not any(
        "not in the repository" in p for e in checked for p in e["payload"]["problems"]
    )
    await ctx.aclose()


async def test_a_leftover_worktree_catches_up_with_the_base_before_the_story_works_again(
    factory: Factory,  # noqa: F811
):
    """SF-022 left SP-021 with a clean worktree of 16/10 and came back on 18/10: it planned and
    built on it, without the Diary SF-023 had merged since, and asked for the Diary as missing."""
    from conftest import git
    from loompa.engine import StoryState
    from loompa.engine.graph import _ensure_worktree

    ctx = make_ctx(factory)
    ctx.worktrees.create("S-002")
    (factory.root / "diario.js").write_text("export const CHAVE = 'contagens_diario'\n")
    git("add", ".", cwd=factory.root)
    git("commit", "-qm", "feat: diário", cwd=factory.root)
    wt = _ensure_worktree(ctx, StoryState(story_id="S-002", title="Apagar contagens"))
    assert (wt.path / "diario.js").is_file()
    await ctx.aclose()


def test_a_test_that_imports_the_modules_is_not_a_list_of_them(tmp_path):
    """S-073 (18/10): four tests were "lists of siblings" for src/album.js because they import
    src/casca.js, src/abertura.js and src/diario.js; the Worker hunted for the lists for 8 min."""
    from loompa.plan_check import registries_left_out
    from test_gates_sp019 import _repo

    mods = ["abertura", "casca", "diario"]
    imports = "\n".join(f"import {{ x{i} }} from '../src/{m}.js';" for i, m in enumerate(mods))
    multi = "import {\n  a,\n  b,\n} from '../src/casca.js';\n"
    _repo(
        tmp_path,
        {
            **{f"src/{m}.js": "export {}" for m in mods},
            "tests/abertura.test.js": imports + "\nit('x', () => {});\n",
            "tests/multi.test.js": multi + imports,
            "sw.js": "const ARQUIVOS = [" + ",".join(f"'./src/{m}.js'" for m in mods) + "];",
        },
    )
    task = "Criar src/album.js com o catálogo e o teste tests/album.test.js"
    problems = registries_left_out(tmp_path, [task], ["src/album.js", "tests/album.test.js"])
    assert len(problems) == 1 and ", and sw.js lists" in problems[0]


async def test_two_notes_about_the_same_request_leave_one_set_of_open_tasks_in_order(
    factory: Factory,  # noqa: F811
):
    """Finding 51 (S-073): each note appended its tasks at the end, the open ones they restated
    stayed (T8-T10 = T11-T13 = T14-T15), and the Worker ran a step that needed the new ones."""
    from loompa.agents.architect import ArchitectAgent, in_task_order
    from loompa.engine.graph import _open_task
    from loompa.speckit import story_dir, tasks_from_markdown
    from test_engine import load_state

    replies = iter(
        [
            ["Mostrar as carcaças aprovadas em app/album.py", "Criar app/especies.py com as espécies"],
            [
                "Mostrar as carcaças aprovadas da SX-002 em app/album.py",
                "Criar app/especies.py com as espécies aprovadas",
            ],
        ]
    )

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" in messages[-1].content:
            return json.dumps({"files": [], "tasks": next(replies), "reason": "pedido"})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Álbum")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    tasks = story_dir(ctx.root, sid).tasks
    tasks.write_text(
        "- [x] T1: Criar app/album.py\n"
        "- [ ] T2: Mostrar as carcaças em app/album.py\n"
        "- [ ] T3: Ajustar app/estilo.css no fim, depois de T2\n"
    )
    state.tasks_done, state.tasks_total = [1], 3
    agent = ArchitectAgent(ctx)
    await agent.amend(state, "siga a SX-002")
    await agent.amend(state, "siga a SX-002 aprovada, com as espécies")
    items = tasks_from_markdown(tasks.read_text())
    still_open = [t for t in items if not t.done and t.number not in state.tasks_done]
    assert [t.number for t in in_task_order(state, still_open)] == [6, 7, 3]
    nxt = _open_task(ctx, state)
    assert nxt is not None and nxt.number == 6
    await ctx.aclose()


def _approved_with_problems(root, sid: str) -> None:
    from loompa.design import DesignPaths

    folder = DesignPaths.of(root).approved(sid)
    (folder / "album").mkdir(parents=True)
    (folder / "album" / "main.html").write_text(
        "<html><head><style>.carcaca { color: #2C6E31 }</style></head><body>"
        '<h1 id="titulo-album">Álbum</h1><p id="obtidos">Obtidos: 2 de 9</p></body></html>'
    )
    manifest = {
        "screens": [{"id": "album", "dir": "album", "title": "Álbum", "states": ["main"]}],
        "review": {"problems": ["contraste insuficiente em .carcaca"]},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))


async def test_a_screen_approved_with_problems_reaches_the_ux_as_a_reference(
    factory: Factory,  # noqa: F811
):
    """Findings 46 and 36 (S-073): SX-002 was approved with three open problems, so it was not
    inherited, and it did not reach the UX at all; the founder's "follow SX-002", written at the
    screens, reached no one. Three rounds of screens where one would do."""
    from loompa.agents.ux import UXAgent
    from loompa.comms import FounderAnswer
    from loompa.engine.design_gate import DESIGN_KEY, _inherit_approved, apply_design_answer
    from loompa.engine.state import BlockedReason, StoryState

    _approved_with_problems(factory.root, "SX-002")
    prompts: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "ux":
            prompts.append(messages[-1].content)
            return json.dumps({"screens": [], "assumptions": []})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    state = StoryState(
        story_id="S-073",
        title="Álbum de colecionáveis",
        blocked_reason=BlockedReason.DESIGN,
        extra={DESIGN_KEY: {"round": 1}},
    )
    assert _inherit_approved(ctx, state) is None  # not a contract
    msg = SimpleNamespace(options=[], context="")
    apply_design_answer(
        ctx, state, msg, FounderAnswer(text="siga a SX-002, com contraste"), "adjust", ""
    )
    assert state.phase == "design"  # finding 45: an adjustment of screens goes back to design
    await UXAgent(ctx).draw(
        state, 2, mode="light", answers=[], feedback=state.extra[DESIGN_KEY]["feedback"]
    )
    (prompt,) = prompts
    assert "siga a SX-002, com contraste" in prompt
    assert "known defects to fix" in prompt and "contraste insuficiente" in prompt
    assert 'id="obtidos"> Obtidos: 2 de 9' in prompt
    await ctx.aclose()


def test_a_worker_that_only_reads_is_told_to_write_after_the_budget():
    """Finding 48 (S-073): T1 ran 62 + 35 minutes, 30 reads and no edit; the test runs between
    them reset the "in a row" streak, so the explore nudges said little and late."""
    from loompa.aci.tools import ToolResult
    from loompa.agents.loopguard import LoopGuard

    guard = LoopGuard(None, explore_nudge=10, write_budget=4)
    ok = ToolResult(True, "x")
    notes = []
    for i in range(4):
        notes.append(guard.after("read_file", {"path": f"src/m{i}.js"}, ok, None))
        guard.after("run_tests", {}, ok, None)  # a run is not a change
    assert notes[:3] == ["", "", ""] and "Write the change now" in notes[3]
    assert guard.writes == 0 and guard.read_paths == [f"src/m{i}.js" for i in range(4)]
    guard.after("edit_file", {"path": "src/m0.js"}, ok, None)
    assert guard.writes == 1 and guard.since_write == 0


def test_a_task_stopped_without_one_write_is_a_health_finding(tmp_path):
    from loompa.factory_health import task_limits
    from test_factory_health import ev, window

    events = [
        ev(1, "worker.task", "S-073", task=1, ended_by="loop", tool_calls=30, writes=0),
        ev(2, "worker.task", "S-073", task=9, ended_by="done", tool_calls=12, writes=3),
        ev(3, "worker.task", "S-010", task=1, ended_by="loop", tool_calls=20),  # before writes
    ]
    (found,) = [f for f in task_limits(window(tmp_path, events)) if f.signal == "worker.no_writes"]
    assert found.stories == ["S-073"] and found.impact == {"calls": 30}


class _Events:
    def __init__(self):
        self.events: list[dict] = []
        self.slug = "f"
        self.store = self

    def emit(self, type_: str, story_id: str | None = None, **payload) -> None:
        self.events.append(
            {"id": len(self.events) + 1, "type": type_, "story_id": story_id, "payload": payload}
        )

    def events_of_type(self, slug, type_, limit=2000):
        return [e for e in self.events if e["type"] == type_]


def test_a_rule_is_demoted_only_on_alarms_from_three_stories_and_the_founder_can_undo_it():
    """Finding 52: `reuse` was demoted on four kept alarms, all from SF-022 planning on a stale
    tree; nothing let the founder put it back."""
    ctx = _Events()
    alarms = [f"reuse: the plan writes `f{i}` again" for i in range(4)]
    for _ in range(3):  # the same problems, round after round, count once each
        gates.record_outcomes(ctx, "SF-022", "plan", alarms, alarms)
    assert gates.precision(ctx, "f")[("plan", "reuse")] == {"fired": 4, "kept": 4, "stories": 1}
    assert gates.demoted(ctx, "f", "plan") == set()
    for story in ("SF-023", "S-073"):
        gates.record_outcomes(ctx, story, "plan", alarms[:1], alarms[:1])
    assert gates.demoted(ctx, "f", "plan") == {"reuse"}
    assert gates.demoted_rules(ctx, "f")[0]["stories"] == 3
    assert gates.restore(ctx, "plan", "reuse") and gates.demoted(ctx, "f", "plan") == set()
    assert not gates.restore(ctx, "plan", "reuse")  # not demoted any more


def test_a_task_a_rule_made_the_plan_add_that_stalls_counts_against_the_rule():
    """Finding 52: `registry` looked perfect (60 fired, 0 kept) because it was obeyed even when
    wrong (S-073's T2, finding 50)."""
    from loompa.engine.state import StoryState

    ctx = _Events()
    problem = "the plan adds src/album.js but tests/sw_pwa.test.js lists its siblings"
    state = StoryState(story_id="S-073", title="Álbum")
    fixed = gates.record_outcomes(ctx, "S-073", "plan", [problem], [])
    gates.remember_fixed(state, "plan", fixed)
    assert gates.precision(ctx, "f")[("plan", "registry")]["kept"] == 0
    gates.record_stalled(ctx, state, "Somar src/album.js às listas de tests/sw_pwa.test.js")
    gates.record_stalled(ctx, state, "Somar src/album.js às listas de tests/sw_pwa.test.js")
    assert gates.precision(ctx, "f")[("plan", "registry")] == {"fired": 1, "kept": 1, "stories": 1}


def test_a_test_a_guessing_rule_had_adapted_that_the_story_never_touched_is_a_wrong_alarm():
    """SF-057 (SP-040): eight old tests "pinning the whole list of what index.html has" were
    planned for a deliberate edit; none broke, the tasks wrote nothing. Measured at the end of the
    build, such alarms count against the rule, which can then be demoted like a prose rule."""
    from loompa.engine.state import StoryState

    ctx = _Events()
    stories = ("SF-057", "SF-058", "SF-059")
    for sid in stories:
        state = StoryState(story_id=sid, title="Ícone")
        problems = [
            f"tests/{name}.test.js pins the whole list of what index.html has (3 values compared "
            "at once), and the plan adds apple-touch-icon: add it to `files`"
            for name in ("acessibilidade", "album")
        ]
        fixed = gates.record_outcomes(ctx, sid, "plan", problems, [])
        gates.remember_fixed(state, "plan", fixed)
        diff = (
            "diff --git a/tests/album.test.js b/tests/album.test.js\n--- a/tests/album.test.js\n"
            "+++ b/tests/album.test.js\n@@ -1 +1,2 @@\n x\n+y\n"
        )
        assert gates.record_unneeded(ctx, state, diff) == 1  # acessibilidade was never touched
        assert gates.record_unneeded(ctx, state, diff) == 0  # once
    row = gates.precision(ctx, "f")[("plan", "closed_set")]
    assert row == {"fired": 6, "kept": 3, "stories": 3}
    assert gates.demoted(ctx, "f", "plan") == set()  # half wrong is not mostly wrong
    for sid in stories:
        state = StoryState(story_id=sid, title="Ícone")
        problem = f"tests/outro.test.js pins the whole list of what index.html has, and {sid}"
        gates.remember_fixed(state, "plan", gates.record_outcomes(ctx, sid, "plan", [problem], []))
        gates.record_unneeded(ctx, state, "")
    assert gates.demoted(ctx, "f", "plan") == {"closed_set"}


def test_the_panel_lists_demoted_checks_and_puts_one_back(client):  # noqa: F811
    base = "/api/factories/demo-hq"
    assert client.get(f"{base}/gates/demoted").json() == []
    assert client.post(f"{base}/gates/plan/reuse/restore").status_code == 404


def test_a_story_back_from_the_backlog_starts_on_the_main_branch(factory: Factory):  # noqa: F811
    """Finding 43, the rest (SF-022): back in a new sprint, the story kept SF-021's `built_on`,
    its integration and its clean worktree of two days before; `gone_under` would have refused
    its delivery at the end."""
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.dependencies import BUILT_ON_KEY, INTEGRATION_KEY
    from loompa.engine.graph import _ensure_worktree
    from loompa.engine.state import Stage, StoryState
    from test_engine import load_state

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Apagar contagens").story_id
    old = ctx.worktrees.create(sid)
    state = StoryState.from_row(ctx.store.get_story(sid))
    state.extra.update({BUILT_ON_KEY: "SF-021", INTEGRATION_KEY: {"branch": "x", "deps": []}})
    state.worktree, state.branch = str(old.path), old.branch
    ctx.store.update_story(sid, state=state.model_dump(mode="json"))
    assert po.admit(sid)
    state = load_state(ctx, sid)
    assert BUILT_ON_KEY not in state.extra and INTEGRATION_KEY not in state.extra
    assert ctx.worktrees.get(sid) is None and not state.worktree
    wt = _ensure_worktree(ctx, state)
    assert wt.base == ctx.worktrees.default_branch()
    # with commits of its own it starts over as a copy, and the original keeps its history
    other = po.add_item("Trocar a cor").story_id
    state = StoryState.from_row(ctx.store.get_story(other))
    state.commits = ["abc1234"]
    ctx.store.update_story(other, state=state.model_dump(mode="json"))
    assert po.admit(other)
    assert ctx.store.get_story(other)["stage"] == Stage.CANCELLED
    copy = ctx.store.get_story(f"{other}B")
    assert copy is not None and copy["stage"] == Stage.SPEC


def test_a_sprint_restart_runs_while_the_panel_has_the_engine_paused(factory: Factory):  # noqa: F811
    """Finding 44: `loompa sprint restart` refused with "the engine is running" with the panel
    paused; the meeting already let it through (ADR-0063 §4)."""
    from loompa.cli.ops import running_engine
    from loompa.engine.lock import EngineLock

    ctx = make_ctx(factory)
    lock = EngineLock(factory.paths.loompa / "engine.lock")
    lock.acquire()
    try:
        ctx.emit("engine.started")
        assert running_engine(factory)
        ctx.emit("engine.paused")
        assert running_engine(factory) is None
        ctx.emit("engine.resumed")
        assert running_engine(factory)
    finally:
        lock.release()
        ctx.close()


async def test_a_rewrite_of_a_report_that_comes_back_worse_delivers_the_first(
    factory: Factory,  # noqa: F811
):
    """Finding 42 (SR-005): both reviews refused the metrics report, and the second version was
    worse (2 claims with no support became 7); the worse one reached the founder."""
    from test_pipeline import scripted
    from test_research import classify_as_research, report, story_of

    briefs: list[str] = []
    versions = iter(["PRIMEIRA versão", "SEGUNDA versão"])
    verdicts = iter([[f"afirmação {i}" for i in range(2)], [f"outra {i}" for i in range(7)]])

    def analyst(model: str, messages: list[Message]) -> Any:
        if "## Report under review" not in messages[-1].content:
            briefs.append(messages[-1].content)
        return report(summary=next(versions), findings=[{"text": "x", "sources": ["app/"]}])

    def po(model: str, messages: list[Message]) -> Any:
        if "## Report under review" in messages[-1].content:
            claims = next(verdicts)
            return json.dumps({"approved": False, "unsupported": claims, "missing": [], "notes": ""})
        return dry_run_script(model, messages, None)

    ctx = make_ctx(
        factory,
        scripted({"master": classify_as_research, "analyst": analyst, "product_owner": po}),
    )
    sid = await story_of(ctx)
    text = (factory.paths.specs / sid / "research.md").read_text(encoding="utf-8")
    assert "PRIMEIRA versão" in text and "SEGUNDA" not in text
    assert "- afirmação 0" in briefs[-1] and "- afirmação 1" in briefs[-1]  # the 2nd read the 1st
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000) if e["story_id"] == sid]
    assert "research.kept_first" in types
    await ctx.aclose()


def test_a_simple_plan_with_a_whole_page_test_is_refused(tmp_path):
    """Finding 47 (SB-009): one colour, 385 lines of tests, a test comparing the page before and
    after; the proportion (ADR-0030) only spoke after the fact."""
    from loompa.plan_check import check_plan

    plan = "## Rastreabilidade\n- Critério 1 → a; b; c\n- Critério 2 → d\n"
    tasks = [
        "Trocar --color-accent em src/estilo.css",
        "Criar tests/cor.test.js comparando a página inteira antes e depois",
    ]
    simple = check_plan(
        tmp_path, acceptance=["um", "dois"], files=[], tasks=tasks, plan_md=plan, simple=True
    )
    assert any("criterion 1 has 3 tests planned" in p for p in simple.problems)
    assert any(p.startswith("task 2 compares the whole page") for p in simple.problems)
    assert not any("task 1 compares" in p for p in simple.problems)
    standard = check_plan(tmp_path, acceptance=["um", "dois"], files=[], tasks=tasks, plan_md=plan)
    assert not any("whole page" in p or "tests planned" in p for p in standard.problems)
    rules = {gates.rule_of("plan", p) for p in simple.problems}
    assert {"whole_page", "test_ceiling"} <= rules


async def test_a_test_reading_the_page_text_blocks_the_second_time_in_a_factory(
    factory: Factory,  # noqa: F811
):
    """Finding 47 (S-073, SF-026): TEST-1 pointed at 18 and then 25 reads of the page's text,
    as a note; the next story wrote more of them."""
    from loompa.agents.inspector import InspectorAgent
    from loompa.engine.state import StoryState
    from loompa.hygiene import weak_tests

    checks = "\n".join(f"+assert.match(html, /item{i}/);" for i in range(12))
    diff = (
        "diff --git a/tests/album.test.js b/tests/album.test.js\nnew file mode 100644\n"
        "--- /dev/null\n+++ b/tests/album.test.js\n@@ -0,0 +1,13 @@\n"
        "+const html = fs.readFileSync('index.html', 'utf8');\n" + checks + "\n"
    )
    ctx = make_ctx(factory)
    inspector = InspectorAgent(ctx)
    first = inspector._page_text_repeats(StoryState(story_id="S-073", title="a"), weak_tests(diff))
    assert [f["severity"] for f in first if f.get("page_text_checks")] == ["medium"]
    again = inspector._page_text_repeats(StoryState(story_id="S-073", title="a"), weak_tests(diff))
    assert [f["severity"] for f in again if f.get("page_text_checks")] == ["medium"]  # same story
    second = inspector._page_text_repeats(StoryState(story_id="SF-026", title="b"), weak_tests(diff))
    assert [f["severity"] for f in second if f.get("page_text_checks")] == ["high"]
    await ctx.aclose()


def test_a_route_that_is_a_design_drawing_is_not_compared(tmp_path):
    """Finding 53 (SF-026): the UX finding compared against `/desenho-diario-pet.html`, the
    inherited SX-001 drawing, which the product does not have: a false deviation."""
    from loompa.design.check import design_route

    (tmp_path / "public").mkdir()
    (tmp_path / "public" / "album.html").write_text("<p>")
    (tmp_path / "index.html").write_text("<p>")
    assert design_route(tmp_path, "/desenho-diario-pet.html")
    assert design_route(tmp_path, "/rascunho.html")  # no such page anywhere in the product
    assert not design_route(tmp_path, "/index.html")
    assert not design_route(tmp_path, "/album.html?x=1")  # served from a subfolder
    assert not design_route(tmp_path, "/album") and not design_route(tmp_path, "/")


def test_the_story_title_is_never_swapped_and_writers_name_files_by_their_job():
    """Findings 38 and 41 (SF-025, SR-004): the title read "Ler a chave 'um valor do código'",
    and a report about assetlinks.json said "um arquivo do projeto" for both files."""
    from loompa.agents import analyst, master, metrics, product_owner
    from loompa.comms import audit_executive_text, sanitize_for_founder
    from loompa.comms.executive import with_subject

    title = "Ler a chave 'contagens_diario' uma única vez no boot"
    body = with_subject(title, "A leitura agora fica em src/diario.js.")
    out = sanitize_for_founder(body)
    assert f"“{title}”" in out and "src/diario.js" not in out
    assert audit_executive_text(with_subject(title, "Pronto.")) == []
    for prompt in (analyst.SYSTEM, metrics.SYSTEM, master.EXEC_SYSTEM):
        assert "by its job (the domain link file" in " ".join(prompt.split())
    assert all("by its job" in p for p in (product_owner.GROOM_SYSTEM, product_owner.REVIEW_CARDS_SYSTEM))


def test_only_a_delivery_that_changed_what_a_person_sees_shows_the_page():
    """Finding 39 (SD-002): a document-only card said "the pictures below show the page"."""
    from loompa.agents.deployer import visible_change

    assert not visible_change(["docs/guia-testador-beta.md", "tests/album.test.js"])
    assert not visible_change([".loompa/specs/S-1/spec.md"])
    assert visible_change(["docs/x.md", "src/estilo.css"]) and visible_change(["index.html"])


async def test_the_meeting_says_what_is_true_about_screens_deliveries_and_founder_picks(
    factory: Factory,  # noqa: F811
):
    """Findings 32, 34, 35: the PO said S-073 "waits for SX-002 to be approved" when it was;
    `/depende X Y` with Y delivered said Y "is not open"; after `/incluir` the obs column still
    read the PO's "Fora: …"."""
    from loompa.agents import Conversations, ProductOwnerAgent
    from loompa.conversations import ConversationKind
    from loompa.engine.state import Stage
    from loompa.meeting_status import readiness_signals

    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    design = po.add_item("Desenhar o Álbum").story_id
    album = po.add_item("Construir o Álbum", f"Conforme a {design} aprovada").story_id
    _approved_with_problems(factory.root, design)
    signals = readiness_signals(ctx, [album])
    assert f"cites {design}, whose screens are approved (1 known defects to fix)" in signals
    ctx.store.update_story(design, stage=Stage.DONE.value)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    report = chats.edit(conv.id, [{"op": "update", "ref": album, "depends_on": [design]}])
    assert f"{design} já foi entregue: {album} não precisa depender dela" in report.ignored
    conv = chats.board.require(conv.id)
    conv.draft.find(album).note = "Fora: espera a tela"
    chats.board.save(conv)
    chats.edit(conv.id, [{"op": "update", "ref": album, "in_sprint": True}])
    assert chats.board.require(conv.id).draft.find(album).note == "incluído por você"
    await ctx.aclose()


async def test_a_lesson_that_a_story_got_and_then_finished_a_task_with_counts_as_helped(
    factory: Factory,  # noqa: F811
):
    """Phase 20's open counter: the notebook counted how often a lesson was used, never whether
    it helped (plano pós-SP-022, onda 4)."""
    from loompa.lessons import Notebook, helped, touch_precedents

    ctx = make_ctx(factory, dry_run=True)
    hit = SimpleNamespace(chunk=SimpleNamespace(doc_id="lesson/L-001"))
    touch_precedents(ctx, [hit], "S-1")
    touch_precedents(ctx, [hit], "S-2")
    ctx.emit("worker.task_finished", story_id="S-1", task=1, outcome="finished")
    ctx.emit("worker.task_finished", story_id="S-1", task=2, outcome="finished")
    ctx.emit("worker.task_finished", story_id="S-2", task=1, outcome="unfinished")
    assert helped(ctx.store, ctx.slug) == {"L-001": 1}
    assert Notebook(ctx).facts() == "- (none yet)"  # no active lesson: nothing to show
    await ctx.aclose()
