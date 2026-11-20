"""SP-025 cost review (20/10): story complexity lifts only outside DEV, lookups answered from what
is still in the context, the prompt carries the files every loop opened with, and a part of the
request the spec leaves for later goes to the founder (finding 82)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from loompa.aci import ACI
from loompa.agents import MasterAgent, ProductOwnerAgent
from loompa.agents.base import LoompaAgent, routing_complexity
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.loopguard import REPEAT_PREFIX, LoopGuard
from loompa.agents.preload import (
    CONFIG_HEADING,
    HELPERS_HEADING,
    OUTLINE_HEADING,
    TASK_FILES_HEADING,
    helper_paths,
    repository_context,
    task_files,
)
from loompa.agents.product import DEFERRED_KEY, record_deferred
from loompa.agents.toolbox import PROGRESS, PRUNED, add_progress_note
from loompa.comms import FounderAnswer
from loompa.engine import Scheduler, Stage, load_state
from loompa.engine.state import Complexity, StoryState
from loompa.factory import Factory
from loompa.llm import LLMError, Message, ToolCall
from loompa.llm.providers import context_overflow
from test_engine import factory, make_ctx  # noqa: F401
from test_tools import scripted_loop

# ------------------------------------------------------------ tiers: story complexity outside DEV


def _story(stage: Stage) -> StoryState:
    st = StoryState(story_id="S-1", title="t", complexity=Complexity.COMPLEX)
    st.stage = stage
    return st


def test_a_complex_story_lifts_its_spec_and_plan_but_not_what_builds_it():
    assert routing_complexity(_story(Stage.SPEC)) == "COMPLEX"
    assert routing_complexity(_story(Stage.PLAN)) == "COMPLEX"
    assert routing_complexity(_story(Stage.REVIEW)) == "COMPLEX"
    assert routing_complexity(_story(Stage.DEV)) is None  # code, screens, a report, docs
    assert routing_complexity(None) is None


def test_the_ux_of_a_complex_design_story_stays_on_its_default(factory: Factory):
    """SP-025: not while it draws; Gustavo, 09/11: not while the story is planned either."""
    ctx = make_ctx(factory, dry_run_script)
    router = ctx.router
    default = ctx.config.models.tier_for("ux")
    drawing, _ = router.candidates("ux", complexity=routing_complexity(_story(Stage.DEV)))
    planning, _ = router.candidates("ux", complexity=routing_complexity(_story(Stage.SPEC)))
    assert drawing == default and planning == default
    spec, _ = router.candidates("product", complexity=routing_complexity(_story(Stage.SPEC)))
    assert spec != ctx.config.models.tier_for("product")


# ------------------------------------------------------------ lookups answered from the context


def _repo(tmp_path: Path, lines: int = 50) -> ACI:
    (tmp_path / "a.py").write_text("".join(f"x{n} = {n}\n" for n in range(lines)))
    (tmp_path / "b.py").write_text("y = 1\n")
    return ACI(tmp_path)


async def _read(guard: LoopGuard, aci: ACI, args: dict[str, Any]) -> tuple[str, Message]:
    result = guard.before("read_file", args) or await aci.call("read_file", args)
    msg = Message("tool", result.output[:12000])
    guard.after("read_file", args, result, msg)
    return result.output, msg


async def test_a_window_inside_an_earlier_whole_read_points_back_at_it(tmp_path: Path):
    aci = _repo(tmp_path)
    guard = LoopGuard(aci)
    await _read(guard, aci, {"path": "a.py"})
    out, _ = await _read(guard, aci, {"path": "a.py", "start": 10, "lines": 5})
    assert out.startswith(REPEAT_PREFIX) and "Lines 10-14 of a.py" in out


async def test_a_write_to_another_file_does_not_make_a_read_stale(tmp_path: Path):
    aci = _repo(tmp_path)
    guard = LoopGuard(aci)
    await _read(guard, aci, {"path": "a.py"})
    aci._known.add("b.py")
    await aci.call("write_file", {"path": "b.py", "content": "y = 2\n"})
    out, _ = await _read(guard, aci, {"path": "a.py"})
    assert out.startswith(REPEAT_PREFIX)


async def test_a_changed_file_is_read_again(tmp_path: Path):
    aci = _repo(tmp_path)
    guard = LoopGuard(aci)
    await _read(guard, aci, {"path": "a.py"})
    (tmp_path / "a.py").write_text("changed = 1\n")
    out, _ = await _read(guard, aci, {"path": "a.py"})
    assert not out.startswith(REPEAT_PREFIX) and "changed = 1" in out


async def test_a_pruned_or_cut_result_is_never_pointed_at(tmp_path: Path):
    """Gustavo, 20/10: a pointer only while the whole result is still in the context."""
    aci = _repo(tmp_path)
    guard = LoopGuard(aci)
    _, msg = await _read(guard, aci, {"path": "a.py"})
    msg.content = f"{PRUNED} earlier read_file result"
    out, _ = await _read(guard, aci, {"path": "a.py", "start": 5, "lines": 3})
    assert not out.startswith(REPEAT_PREFIX)
    # cut to the result limit: the message holds less than the result
    _, msg = await _read(guard, aci, {"path": "a.py", "start": 1, "lines": 40})
    msg.content = msg.content[:100]
    out, _ = await _read(guard, aci, {"path": "a.py", "start": 2, "lines": 3})
    assert not out.startswith(REPEAT_PREFIX)


async def test_a_preloaded_file_is_pointed_at_and_may_be_edited_without_a_read(tmp_path: Path):
    aci = _repo(tmp_path)
    aci.require_read = True
    guard = LoopGuard(aci)
    text = guard.preload("b.py", "Test helpers")
    assert text == "y = 1\n"
    edited = await aci.call("edit_file", {"path": "b.py", "old": "y = 1", "new": "y = 3"})
    assert edited.ok, edited.output
    # changed since the prompt was built: a read gives the file, not a pointer
    out, _ = await _read(guard, aci, {"path": "b.py"})
    assert not out.startswith(REPEAT_PREFIX) and "y = 3" in out


async def test_an_unchanged_preloaded_file_answers_a_read_with_a_pointer(tmp_path: Path):
    aci = _repo(tmp_path)
    guard = LoopGuard(aci)
    guard.preload("b.py", "Test helpers")
    out, _ = await _read(guard, aci, {"path": "b.py"})
    assert out.startswith(REPEAT_PREFIX) and "Test helpers" in out


def test_a_call_made_once_is_not_named_as_a_repetition():
    """SP-025, finding 87: "Calls it kept repeating: read_file … (x1)"."""
    guard = LoopGuard(None)
    guard.repeated["read_file path=a.py"] += 1
    assert guard.summary() == ""
    guard.repeated["read_file path=a.py"] += 1
    assert "(x2)" in guard.summary()


# ------------------------------------------------------------ what the prompt carries


def _project(tmp_path: Path) -> ACI:
    (tmp_path / "package.json").write_text('{"scripts": {"test": "node --test"}}\n')
    (tmp_path / "loompa.run.yaml").write_text("start: node servidor.js\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "casca.js").write_text(
        "".join(f"function f{n}() {{}}\n" for n in range(500))
    )
    (tmp_path / "src" / "small.js").write_text("export const a = 1;\n")
    helpers = tmp_path / "tests" / "helpers"
    helpers.mkdir(parents=True)
    (helpers / "falsos.js").write_text("export function relogioFalso() {}\n")
    (helpers / "falsos.test.js").write_text("test('x', () => {});\n")
    (tmp_path / "tests" / "big_helpers").mkdir()
    return ACI(tmp_path)


def test_every_exploring_role_gets_the_outline_and_the_config_whole(tmp_path: Path):
    aci = _project(tmp_path)
    out = repository_context("analyst", "system", LoopGuard(aci))
    assert OUTLINE_HEADING in out and "src/casca.js" in out
    assert CONFIG_HEADING in out and '"test": "node --test"' in out and "servidor.js" in out
    assert HELPERS_HEADING not in out  # the helpers go to the roles that write or plan tests


def test_the_worker_gets_the_test_helpers_whole_and_not_the_tests(tmp_path: Path):
    aci = _project(tmp_path)
    assert helper_paths(tmp_path) == ["tests/helpers/falsos.js"]
    guard = LoopGuard(aci)
    out = repository_context("worker", f"{OUTLINE_HEADING}\n…", guard)
    assert OUTLINE_HEADING not in out  # the Worker's prompt has it already
    assert "relogioFalso" in out and "falsos.test.js" not in out
    assert "tests/helpers/falsos.js" in guard._preloaded


def test_a_helper_that_does_not_fit_stays_out_instead_of_being_cut(tmp_path: Path):
    from loompa.agents import preload

    aci = _project(tmp_path)
    (tmp_path / "tests" / "helpers" / "falsos.js").write_text(
        "x" * (preload.HELPERS_BUDGET_CHARS + 1)
    )
    guard = LoopGuard(aci)
    out = repository_context("worker", "", guard)
    assert HELPERS_HEADING not in out and not guard._preloaded.get("tests/helpers/falsos.js")


def test_a_task_gets_the_files_it_names_whole_or_their_outline(tmp_path: Path):
    aci = _project(tmp_path)
    guard = LoopGuard(aci)
    out = task_files("feat: ligar src/small.js a src/casca.js e src/nao_existe.js", guard)
    assert TASK_FILES_HEADING in out
    assert "export const a = 1;" in out and "src/small.js" in guard._preloaded
    assert "src/casca.js (500 lines, outline" in out and "f59" in out
    assert "src/casca.js" not in guard._preloaded  # an outline is not the file
    assert "nao_existe" not in out


# ------------------------------------------------------------ finding 82: a part left for later


def test_the_spec_keeps_what_it_left_for_later_once():
    st = StoryState(story_id="S-080", title="Destinos finais")
    got = record_deferred(
        st,
        [{"title": "Finais feliz e triste", "why": "não cabe numa entrega"}],
        ["S-080B: finais feliz e triste", "outros jogos de pet"],
    )
    # the out-of-scope slice names the same part: one question, not two (SP-035)
    assert [d["title"] for d in got] == ["Finais feliz e triste"]
    assert all(d["status"] == "proposed" for d in got)
    got[0]["status"] = "unfolded"
    again = record_deferred(st, [{"title": "finais  feliz e TRISTE"}], [])
    assert len(again) == 1 and again[0]["status"] == "unfolded"  # decided: not asked again
    assert record_deferred(StoryState(story_id="S-1", title="t"), [], ["outra coisa"]) == []


def deferred_script(model: str, messages: list[Message], tools: Any) -> Any:
    out = dry_run_script(model, messages, tools)
    if role_of(messages) == "product" and isinstance(out, str) and '"acceptance"' in out:
        data = json.loads(out)
        data["deferred"] = [{"title": "Finais feliz e triste", "why": "não cabe numa entrega"}]
        return json.dumps(data)
    return out


async def test_a_part_left_for_later_becomes_a_card_on_the_founders_yes(factory: Factory):
    """tamagotchi S-080 (SP-025): the spec moved the endings, the core of the request, to
    out_of_scope as "S-080B"; no card was filed and the delivery did not say."""
    ctx = make_ctx(factory, deferred_script)
    story = ProductOwnerAgent(ctx).add_item("Destinos finais por cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    st = load_state(ctx, story)
    assert st.stage == Stage.AWAITING_FOUNDER and st.blocked_reason == "deferred"
    msg = ctx.store.get_message(st.blocked_message_id)
    assert "Finais feliz e triste" in msg.context and not msg.executive_audit()
    assert [o.key for o in msg.options] == ["unfold", "inside", "leave_out"]
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="unfold"))
    st = load_state(ctx, story)
    part = st.extra[DEFERRED_KEY][0]
    assert part["status"] == "unfolded"
    row = ctx.store.get_story(part["card"])
    assert row["description"].startswith(f"Desdobramento de {story}")
    assert row["depends_on"] == [story] and row["stage"] == Stage.BACKLOG
    assert st.phase != "spec_review"  # on past the approved spec
    await ctx.aclose()


def test_a_part_that_names_a_card_already_filed_is_not_the_founders_to_place():
    """SF-059 (SP-039): the spec left "SF-058 — cartão do apelido… (pré-requisito)" for later, a
    card of the same sprint it depends on, and the founder was asked whether to file it again."""
    st = StoryState(story_id="SF-059", title="Fazer a festa de aniversário")
    parts = [{"title": "SF-058 — cartão do apelido com dia e mês (pré-requisito)", "why": ""},
             {"title": "Finais feliz e triste", "why": ""}]
    known = record_deferred(st, parts, [], {"SF-058", "SF-059"})
    assert [d["title"] for d in known] == ["Finais feliz e triste"]


def test_a_part_that_names_a_card_by_its_title_is_that_cards_work():
    """SD-007 (SP-039): the spec left "Declarar a contagem … na Privacidade" for later, saying it
    comes from the card 'Medir no aparelho os cuidados esquecidos por tipo' (SF-062), after the
    founder had answered that it goes in with that card, and asked again."""
    st = StoryState(story_id="SD-007", title="Reescrever a página de Privacidade")
    part = {
        "title": "Declarar a contagem de cuidados esquecidos na Privacidade",
        "why": "ela vem da carta própria 'Medir no aparelho os cuidados esquecidos por tipo'",
    }
    other = {"title": "Traduzir a página para o inglês", "why": "fora do pedido"}
    cards = {"SF-062": "Medir no aparelho os cuidados esquecidos por tipo", "SD-007": "Privacidade"}
    known = record_deferred(st, [part, other], [], cards)
    assert [d["title"] for d in known] == ["Traduzir a página para o inglês"]


@pytest.mark.parametrize("key", ["leave_out", "drop"])
async def test_leaving_a_part_out_never_cancels_the_story(factory: Factory, key: str):
    """SF-034 (SP-028, 23/10): "Deixar de fora, sem card" shared the key "drop" with "cancel this
    delivery", and the whole story was cancelled. A message sent with the old key is read alike."""
    ctx = make_ctx(factory, deferred_script)
    story = ProductOwnerAgent(ctx).add_item("Destinos finais por cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, story).blocked_message_id)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key=key, text="o resto fica"))
    st = load_state(ctx, story)
    assert st.stage != Stage.CANCELLED and st.extra[DEFERRED_KEY][0]["status"] == "dropped"
    await ctx.aclose()


async def test_a_part_the_founder_keeps_inside_goes_back_to_the_spec(factory: Factory):
    ctx = make_ctx(factory, deferred_script)
    story = ProductOwnerAgent(ctx).add_item("Destinos finais por cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, story).blocked_message_id)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="inside"))
    st = load_state(ctx, story)
    assert st.phase == "spec" and st.extra[DEFERRED_KEY][0]["status"] == "inside"
    assert st.spec_review_rounds == 1  # one more review, not two (finding 102)
    assert any("Finais feliz e triste" in n for n in st.founder_notes)
    assert len(ctx.store.list_stories(ctx.slug)) == 1
    await ctx.aclose()


async def test_after_all_inside_a_reworded_cut_goes_back_to_the_spec_not_to_the_founder(
    factory: Factory,
):
    """SF-030 (20/10): the founder said "all of it here", the rewrite cut the card's own core in
    other words and the founder got the same question again."""
    words = iter(
        ["Finais feliz e triste", "Os dois finais por cuidado", "Os dois finais por cuidado"]
    )

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        out = dry_run_script(model, messages, tools)
        if role_of(messages) == "product" and isinstance(out, str) and '"acceptance"' in out:
            data = json.loads(out)
            data["deferred"] = [{"title": next(words, ""), "why": "não cabe"}]
            return json.dumps(data)
        return out

    ctx = make_ctx(factory, script)
    story = ProductOwnerAgent(ctx).add_item("Destinos finais por cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    first = load_state(ctx, story).blocked_message_id
    await Scheduler(ctx).aanswer(first, FounderAnswer(option_key="inside"))
    await Scheduler(ctx).run()
    st = load_state(ctx, story)
    assert st.blocked_message_id in (None, first) or st.blocked_reason != "deferred"
    parts = st.extra[DEFERRED_KEY]
    assert [d["status"] for d in parts] == ["inside", "inside"] and not parts[1].get("recut")
    assert any("Os dois finais por cuidado" in n for n in st.founder_notes)
    await ctx.aclose()


# ------------------------------------------------------------ the history in tokens, overflow


class _Prober(LoompaAgent):
    role = "architect"
    display = "Prober"


def _reads(n: int) -> list[Any]:
    return [[ToolCall(f"c{i}", "read_file", {"path": f"app/big{i}.py"})] for i in range(n)]


def _big_files(root: Path, n: int) -> None:
    for i in range(n):
        (root / "app" / f"big{i}.py").write_text("".join(f"x{k} = {k}\n" for k in range(150)))


def test_an_overflow_error_is_told_apart_from_other_errors():
    assert context_overflow(LLMError("This model's maximum context length is 128000", status=400))
    assert context_overflow(LLMError("prompt is too long: 210000 tokens > 200000", status=400))
    assert not context_overflow(LLMError("tool_calls[1] is missing a function name", status=400))
    assert not context_overflow(LLMError("maximum context length", status=500))


async def test_the_history_is_compacted_by_tokens_before_the_character_budget(factory: Factory):
    """Worker histories reached 100k tokens under the 200k-character budget (2-3 chars/token)."""
    _big_files(factory.root, 4)
    script, _ = scripted_loop([*_reads(4), "pronto"])
    ctx = make_ctx(factory, script)
    ctx.config.schedule.context_compact_chars = 10_000_000
    ctx.config.schedule.context_compact_tokens = 1_000
    agent = _Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    await agent.tool_loop(messages, agent.explore_tools(), max_iterations=6, keep_tool_results=1)
    tools = [m for m in messages if m.role == "tool"]
    assert any(t.content.startswith(PRUNED) for t in tools)
    assert PROGRESS in tools[-1].content and "app/big0.py" in tools[-1].content
    await ctx.aclose()


async def test_an_overflow_compacts_the_history_and_calls_again(factory: Factory):
    _big_files(factory.root, 4)
    replies = [*_reads(4), "pronto"]
    seen: list[int] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        seen.append(len(messages))
        if len(seen) == 4:
            raise LLMError("This model's maximum context length is 128000 tokens", status=400)
        return replies[min(len(seen) - 1 - (len(seen) > 4), len(replies) - 1)]

    ctx = make_ctx(factory, script)
    agent = _Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    res = await agent.tool_loop(messages, agent.explore_tools(), max_iterations=8)
    assert res.ended_by == "text"
    tools = [m for m in messages if m.role == "tool"]
    assert tools[0].content.startswith(PRUNED) and any(PROGRESS in t.content for t in tools)
    kinds = [e["type"] for e in ctx.store.events_since(0, limit=500)]
    assert "llm.context_overflow" in kinds and "llm.history_compacted" in kinds
    await ctx.aclose()


def test_the_progress_note_says_what_was_read_changed_and_run():
    calls = [
        ToolCall("1", "read_file", {"path": "src/a.js"}),
        ToolCall("2", "edit_file", {"path": "src/b.js"}),
        ToolCall("3", "run_tests", {}),
    ]
    messages = [
        Message("assistant", "", tool_calls=calls),
        Message("tool", f"{PRUNED} earlier read_file", tool_call_id="1"),
        Message("tool", "ok", tool_call_id="2"),
        Message("tool", "[node] FAIL (2 failed)\n- t1", tool_call_id="3"),
    ]
    add_progress_note(messages)
    note = messages[-1].content
    assert "Files you changed: src/b.js" in note and "src/a.js" in note
    assert "Last run_tests: [node] FAIL (2 failed)" in note


def test_a_part_left_for_later_that_is_the_cards_own_title_stays_inside():
    """SF-030 (SP-026, finding 92): the spec cut half of the card's title and asked the founder."""
    title = "Camada de retorno: congelamento de 1–2 dias e bem-vindo de volta a partir do 3º dia"
    st = StoryState(story_id="SF-030", title=title)
    got = record_deferred(
        st, [{"title": "Bem-vindo de volta a partir do 3º dia"}, "Ranking semanal"], []
    )
    assert [d["status"] for d in got] == ["inside", "proposed"] and got[0]["recut"]
    assert any("O próprio card pede isto" in n for n in st.founder_notes)


def two_parts_script(model: str, messages: list[Message], tools: Any) -> Any:
    out = dry_run_script(model, messages, tools)
    if role_of(messages) == "product" and isinstance(out, str) and '"acceptance"' in out:
        data = json.loads(out)
        data["deferred"] = [
            {"title": "Presente do dia", "why": "outra história"},
            {"title": "Rosto triste", "why": "não cabe"},
        ]
        return json.dumps(data)
    return out


async def test_each_part_left_for_later_gets_its_own_answer(factory: Factory):
    """Finding 141 (SP-028): one answer for parts that needed different ones."""
    ctx = make_ctx(factory, two_parts_script)
    story = ProductOwnerAgent(ctx).add_item("Status de cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, story).blocked_message_id)
    assert [d.id for d in msg.decisions] == ["deferred-0", "deferred-1"]
    assert not msg.executive_audit()
    answer = FounderAnswer(
        option_key="unfold", decisions={"deferred-0": "leave_out", "deferred-1": "inside"}
    )
    await Scheduler(ctx).aanswer(msg.id, answer)
    st = load_state(ctx, story)
    assert [d["status"] for d in st.extra[DEFERRED_KEY]] == ["dropped", "inside"]
    assert st.phase == "spec" and any("Rosto triste" in n for n in st.founder_notes)
    assert len(ctx.store.list_stories(ctx.slug)) == 1  # no card for either
    await ctx.aclose()


async def test_gaps_and_parts_for_later_are_asked_in_one_stop(factory: Factory):
    """Finding 141 (SP-028): the same review stopped twice a minute apart."""
    from loompa.engine.graph import spec_gaps_message
    from loompa.engine.state import StoryState

    ctx = make_ctx(factory)
    st = StoryState(story_id="S-1", title="Status de cuidado")
    st.extra[DEFERRED_KEY] = [
        {"title": "Presente do dia", "status": "proposed"},
        {"title": "Feito", "status": "unfolded"},
    ]
    msg = spec_gaps_message(ctx, st, ["o rosto triste"], [(0, st.extra[DEFERRED_KEY][0])])
    assert [d.id for d in msg.decisions] == ["deferred-0"] and not msg.executive_audit()
    await ctx.aclose()


def test_a_part_inside_by_the_cards_title_does_not_pull_every_later_cut_in():
    """SP-032 (finding 181): a part the card's own title asked for counted as the founder's "all of
    it here", so every later out-of-scope line came back as "faça também" over his newer answer."""
    st = StoryState(story_id="SF-038", title="Escolher espécie e carcaça ao começar um pet novo")
    st.extra[DEFERRED_KEY] = [{"title": "Escolher espécie e carcaça no primeiro ovo", "status": "inside"}]
    got = record_deferred(st, [{"title": "Novas espécies e carcaças da S-072 no catálogo"}], [])
    assert got[-1]["status"] == "proposed"
    assert not any("Faça também" in n for n in st.founder_notes)
    st.extra[DEFERRED_KEY][0]["all"] = True  # the founder's "Fazer tudo dentro desta história"
    got = record_deferred(st, [{"title": "Ranking semanal"}], [])
    assert got[-1]["status"] == "inside"


def test_a_part_made_a_card_and_named_again_by_it_is_not_asked_again():
    """SF-042 (SP-035): unfolded into SF-052, the part came back as "SF-052 — Estender a troca…"
    in the rewrite, was proposed anew, and the same stop went to Wonka."""
    title = "Estender a troca às demais listas fechadas de dados do produto"
    st = StoryState(story_id="SF-042", title="Trocar comparações de listas inteiras nos testes")
    st.extra[DEFERRED_KEY] = [{"title": title, "why": "", "status": "unfolded", "card": "SF-052"}]
    got = record_deferred(st, [{"title": f"SF-052 — {title}"}, {"title": "Cobrir o SF-052 inteiro"}], [])
    assert [d["status"] for d in got] == ["unfolded"]
    # a leading id alone does not make another part either
    st.extra[DEFERRED_KEY] = [{"title": title, "why": "", "status": "dropped"}]
    assert len(record_deferred(st, [{"title": f"(SF-099) {title}"}], [])) == 1


def test_a_part_the_founder_placed_is_not_asked_again_in_other_words():
    """SD-004 (SP-035, Wonka): the rewrite worded a dropped part anew and it was asked again."""
    from loompa.agents.product import DEFERRED_KEY, record_deferred
    from loompa.engine.state import StoryState

    st = StoryState(story_id="SD-004", title="Alinhar a documentação à publicação sem loja")
    st.extra[DEFERRED_KEY] = [
        {"title": "Corrigir a linha 'domínio (R$ 40/ano)' do modelo de negócio", "status": "dropped"}
    ]
    known = record_deferred(
        st,
        [
            "Corrigir no modelo de negócio a linha de custo 'domínio (R$ 40/ano)'",
            "Ajustar as pesquisas antigas à rota sem loja",
        ],
        [],
    )
    assert [d["status"] for d in known] == ["dropped", "proposed"]


def _placing_script(choice: str):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "The spec of this story left the parts of the request below for" in messages[0].content:
            return json.dumps({"parts": [{"part": "Finais feliz e triste", "choice": choice,
                                          "card": "", "source": "founder note: 'os finais eu escrevo depois'"}]})
        return deferred_script(model, messages, tools)

    return script


async def test_a_part_the_founder_already_placed_is_not_asked(factory: Factory):
    """app-batucada SF-007 (20/11): "load the 3 real themes" was asked minutes after the founder
    wrote they would type them in themselves through the leader's cards."""
    ctx = make_ctx(factory, _placing_script("leave_out"))
    story = ProductOwnerAgent(ctx).add_item("Destinos finais por cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    st = load_state(ctx, story)
    assert st.blocked_reason != "deferred"
    assert st.extra[DEFERRED_KEY][0]["status"] == "dropped"
    assert any(e["type"] == "spec.deferred_placed" for e in ctx.store.events_of_type(ctx.slug, "spec.deferred_placed"))
    await ctx.aclose()


async def test_a_part_nothing_the_founder_said_decides_is_still_asked(factory: Factory):
    ctx = make_ctx(factory, _placing_script("ask"))
    story = ProductOwnerAgent(ctx).add_item("Destinos finais por cuidado").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    st = load_state(ctx, story)
    assert st.blocked_reason == "deferred" and st.extra[DEFERRED_KEY][0]["status"] == "proposed"
    await ctx.aclose()
