"""Tamagotchi SP-022 (18/10): what the validation sprint of ADR-0063 found in the factory."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa import gates
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.engine import Scheduler
from loompa.factory import Factory
from loompa.llm import Message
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
