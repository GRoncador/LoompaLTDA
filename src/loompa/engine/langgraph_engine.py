"""LangGraph orchestration for one factory (ADR-0005, routes as data per ADR-0006).

The story pipeline is a `StateGraph` over `StoryState` whose nodes come from the phase registry
(`engine/phases.py`). The default feature route is:

    START → intake → spec → spec_review → plan → dev → test → review → await_founder → END
                       ↑________________________________________|   (founder answer re-routes)

* Every node is one of the pure `(ctx, state) -> state` functions in `engine/graph.py`.
* After each node a conditional edge routes by `state.phase` (the next phase in the story's
  route); the escalation ladder (test → dev again) and founder answers are `goto()` calls.
* Persistence is LangGraph's SQLite checkpointer (`.loompa/langgraph.db`, one thread per story).
  Ctrl-C or a crash resumes from the last completed node with `ainvoke(None, config)`.
* The Founder inbox is the human-in-the-loop channel: a reply calls `aupdate_state(...,
  as_node="await_founder")` so the graph continues on the next `loompa run` without executing
  inside the reply process.
* A story of a dependency chain stops before `plan` while its chain is not ready (ADR-0021):
  the run ends with the checkpoint kept, and the Scheduler resumes it at `plan` the same way.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import traceback
from typing import Any

import aiosqlite
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from loompa import cuts, founder_word
from loompa.agents.ops import INCIDENT_KEY, OpsAgent
from loompa.dependencies import WAIT_KEY
from loompa.doc_edits import track as track_documents
from loompa.engine.context import EngineContext
from loompa.engine.graph import RESOLVE_KEY, BlockedReason, block, gate_plan
from loompa.engine.line import line_resolved
from loompa.engine.phases import PHASES, ensure_route, goto
from loompa.engine.state import PAUSED, TERMINAL, Stage, StoryState
from loompa.store import LOCK_BACKOFF_S, LOCK_RETRIES, is_lock_error

log = logging.getLogger("loompa.langgraph")


def route(state: StoryState) -> str:
    """Conditional edge after a work node: the next phase of the story's route."""
    if state.stage in TERMINAL:
        return END
    if state.stage in PAUSED:
        return "await_founder"
    if state.extra.get(WAIT_KEY):
        return END  # parked before `plan`: the Scheduler resumes it when the chain is ready
    ensure_route(state)
    return state.phase


def route_after_founder(state: StoryState) -> str:
    """Edge after the pause node: still waiting → END (the run stops, checkpoint kept);
    otherwise (answer injected via `aupdate_state`) → the phase the answer chose."""
    if state.stage in TERMINAL or state.stage in PAUSED:
        return END
    ensure_route(state)
    return state.phase


def checkpoint_enums() -> list[tuple[str, str]]:
    """Every enum `StoryState` carries, for the checkpointer's msgpack allowlist. Derived, not
    listed: a hand-kept list missed `Autonomy` (Fase 7) and LangGraph refused to load it back."""
    from enum import Enum

    from loompa.engine import state as state_mod

    return sorted(
        (state_mod.__name__, name)
        for name, obj in vars(state_mod).items()
        if isinstance(obj, type) and issubclass(obj, Enum) and obj.__module__ == state_mod.__name__
    )


def thread_config(story_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": story_id}}


def build_graph(
    ctx: EngineContext, checkpointer: AsyncSqliteSaver | None = None
) -> CompiledStateGraph:
    builder = StateGraph(StoryState)

    def make(name: str):
        fn = PHASES[name].node

        async def node(state: StoryState) -> dict[str, Any]:
            ops = OpsAgent(ctx)
            ensure_route(state)
            # the founder's word left on the card while the story worked: read before this step
            # spends anything (S-001, finding 349)
            if (heard := founder_word.stop_for(ctx, state, name)) is not None:
                stopped, word = heard
                _project(ctx, stopped, f"node_{name}")
                await founder_word.read(ctx, stopped.blocked_message_id or "", word)
                return stopped.model_dump()
            # a direction document the founder changed under the story is told to it (ADR-0080)
            try:
                track_documents(ctx, state)
            except Exception:  # noqa: BLE001 - advisory: the story runs on what it has
                log.exception("could not compare the documents of %s", state.story_id)
            run = fn
            if name != "resolve" and (gone := line_resolved(ctx, state.story_id)) is not None:
                # a line card whose failures left the base while it waited for this node: it
                # closes instead of working on nothing (ADR-0037 §4)
                state.extra[RESOLVE_KEY] = {**gone, "resume": state.phase}
                goto(state, "resolve")
                run = PHASES["resolve"].node
            # a chain story plans only when its chain is ready (ADR-0021); a route with no plan
            # (research) waits the same before its research: tamagotchi SF-007 (14/10) studied
            # browser reminders before the report it depends on existed, and said so
            if name == "plan" or (name == "research" and "plan" not in state.route):
                gated = await gate_plan(ctx, state)
                if gated is not None:
                    _project(ctx, gated, "gate_plan")
                    return gated.model_dump()
            while True:
                try:
                    # one span per run of the node: the root of everything its agents call
                    with ctx.tracer.span(
                        "node",
                        name,
                        story_id=state.story_id,
                        stage=state.stage.value,
                        tier=state.current_tier,
                        attempts_tier2=state.attempts_tier2 or None,
                        attempts_tier1=state.attempts_tier1 or None,
                    ) as span:
                        new_state = await run(ctx, state)
                        span.set(next=new_state.phase or None, stage_after=new_state.stage.value)
                    ops.on_success(new_state)
                    break
                except Exception as exc:  # noqa: BLE001 - a crash isolates this story only
                    log.exception("story %s failed in %s", state.story_id, name)
                    technical = f"{type(exc).__name__}: {exc}\n{cuts.cut(traceback.format_exc(), 3000, tail=True)}"
                    ctx.emit(
                        "story.error", story_id=state.story_id, node=name, error=str(exc)[:300]
                    )
                    wait = ops.on_failure(state, name, exc)
                    if wait is None:
                        new_state = await block(
                            ctx,
                            state,
                            BlockedReason.PERSISTENT_FAILURE,
                            technical,
                            resume=name,
                            executive=ops.executive_reason(state),
                        )
                        new_state.extra.pop(INCIDENT_KEY, None)
                        break
                    _project(ctx, state, f"node_{name}")  # dashboard sees the waiting story
                    await asyncio.sleep(wait)
            _project(ctx, new_state, f"node_{name}")
            return new_state.model_dump()

        node.__name__ = f"node_{name}"
        return node

    for name in PHASES:
        builder.add_node(name, make(name))

    async def await_founder(state: StoryState) -> dict[str, Any]:
        # Pure pause point. The founder's answer is injected with `aupdate_state(as_node=...)`.
        return {}

    builder.add_node("await_founder", await_founder)
    builder.add_edge(START, "intake")
    targets = {**{n: n for n in PHASES}, "await_founder": "await_founder", END: END}
    for name in PHASES:
        builder.add_conditional_edges(name, route, targets)
    builder.add_conditional_edges("await_founder", route_after_founder, targets)
    return builder.compile(checkpointer=checkpointer)


def _project(ctx: EngineContext, state: StoryState, node: str) -> None:
    """Keep the read model (stories table, node log, events) in sync for the CLI/dashboard."""
    ctx.store.update_story(
        state.story_id,
        stage=state.stage.value,
        state=state.model_dump(mode="json"),
        attempts_tier2=state.attempts_tier2,
        attempts_tier1=state.attempts_tier1,
        branch=state.branch,
        worktree=state.worktree,
        blocked_message_id=state.blocked_message_id,
    )
    ctx.store.checkpoint(state.story_id, node, state.stage.value, state.model_dump(mode="json"))
    ctx.emit(
        "story.stage",
        story_id=state.story_id,
        stage=state.stage.value,
        node=node,
        phase=state.phase,
    )


class GraphRuntime:
    """Owns the checkpointer connection and the compiled graph for one factory."""

    def __init__(self, ctx: EngineContext):
        self.ctx = ctx
        self._conn: aiosqlite.Connection | None = None
        self._graph: CompiledStateGraph | None = None
        # Two stories dispatched in the same tick both found no graph and each opened a
        # connection across the `await`; the first was overwritten, never closed, and its
        # worker thread kept `loompa run` from exiting (live smoke run, 2026-09-30).
        self._opening = asyncio.Lock()

    async def graph(self) -> CompiledStateGraph:
        async with self._opening:
            return await self._open()

    async def _open(self) -> CompiledStateGraph:
        if self._graph is None:
            path = self.ctx.factory.paths.loompa / "langgraph.db"
            path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = await aiosqlite.connect(str(path), timeout=30.0)
            await self._conn.execute("PRAGMA journal_mode=WAL")
            await self._conn.execute("PRAGMA busy_timeout=10000")
            serde = JsonPlusSerializer(allowed_msgpack_modules=checkpoint_enums())
            saver = AsyncSqliteSaver(self._conn, serde=serde)
            await saver.setup()
            self._graph = build_graph(self.ctx, saver)
        return self._graph

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
            self._graph = None

    async def run_story(self, state: StoryState) -> StoryState:
        """Start a new story or continue one from its last checkpoint until it pauses or ends.

        A locked checkpoint database (another process on the same factory, a slow disk) is
        retried in place: every completed node is already checkpointed, so the resume is exact."""
        for attempt in range(LOCK_RETRIES + 1):
            try:
                return await self._run_story_once(state)
            except sqlite3.OperationalError as exc:
                if not is_lock_error(exc) or attempt >= LOCK_RETRIES:
                    raise
                wait = LOCK_BACKOFF_S * (2**attempt)
                log.warning("checkpointer locked for %s, retrying in %.2fs", state.story_id, wait)
                await asyncio.sleep(wait)
        raise AssertionError("unreachable")

    async def _run_story_once(self, state: StoryState) -> StoryState:
        graph = await self.graph()
        config = thread_config(state.story_id)
        snapshot = await graph.aget_state(config)
        if snapshot.values and snapshot.next:
            result = await graph.ainvoke(None, config)  # resume after crash / founder answer
        elif snapshot.values:
            if not self.is_runnable(state.stage):
                return StoryState.model_validate(snapshot.values)  # already paused or finished
            # The thread ended but the story is still runnable: its last node ran and projected
            # its state, then its edge was lost (a write that failed validation, S-090). Without
            # this the Scheduler re-dispatched it every tick. Re-enter the route from the read
            # model, the way a founder answer does.
            log.warning(
                "thread for %s ended at %s; re-entering its route", state.story_id, state.phase
            )
            await graph.aupdate_state(config, state.model_dump(), as_node="await_founder")
            result = await graph.ainvoke(None, config)
        elif state.phase and state.phase != "intake":
            # no thread, but the story is past intake: a card that went back to the backlog with
            # its work and was readmitted to go on (its thread went with the backlog). START would
            # classify it again and draw its approved screens again (SF-030B, SP-028, 23/10).
            await graph.aupdate_state(config, state.model_dump(), as_node="await_founder")
            result = await graph.ainvoke(None, config)
        else:
            result = await graph.ainvoke(state, config)
        return StoryState.model_validate(result)

    async def inject_founder_answer(self, state: StoryState) -> None:
        """Record the post-answer state at the pause node; `route` then picks the next node."""
        graph = await self.graph()
        await graph.aupdate_state(
            thread_config(state.story_id), state.model_dump(), as_node="await_founder"
        )

    async def run_until(self, state: StoryState, stop_after: list[str]) -> StoryState:
        """Run and pause right after any of `stop_after` nodes (LangGraph `interrupt_after`).
        Used by tests to simulate a crash/Ctrl-C between nodes; `run_story` resumes it."""
        graph = await self.graph()
        config = thread_config(state.story_id)
        snapshot = await graph.aget_state(config)
        payload = None if snapshot.values else state
        result = await graph.ainvoke(payload, config, interrupt_after=stop_after)
        return StoryState.model_validate(result)

    async def history(self, story_id: str) -> list[dict[str, Any]]:
        graph = await self.graph()
        out = []
        async for snap in graph.aget_state_history(thread_config(story_id)):
            out.append(
                {
                    "step": snap.metadata.get("step"),
                    "next": list(snap.next),
                    "stage": (snap.values or {}).get("stage"),
                    "created_at": snap.created_at,
                }
            )
        return out

    @staticmethod
    def is_runnable(stage: Stage) -> bool:
        return stage not in TERMINAL and stage not in PAUSED
