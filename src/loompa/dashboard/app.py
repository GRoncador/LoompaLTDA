"""FastAPI backend for the Loompa LTDA dashboard.

REST for factories, kanban, inbox, meeting, agents, finance and memory; one WebSocket (`/ws`)
fanning out engine events; a background engine loop per factory (watch mode) that can be
toggled. Serves the prebuilt Vite bundle from `dashboard/static/` when present.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import (
    FastAPI,
    File,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from loompa import __version__, sprint_report
from loompa.agents.master import closing as sprint_closing
from loompa.comms import FounderAnswer, MessageClosed
from loompa.config import ConfigStore
from loompa.config.settings import SettingsPatch
from loompa.conversations import (
    Conversation,
    ConversationError,
    ConversationKind,
    ConversationNotFound,
    ConversationStatus,
    MeetingMode,
)
from loompa.dependencies import (
    WAIT_KEY,
    board_column,
    merge_parked_note,
    parked_before_review,
    plan_gate,
)
from loompa.engine import KANBAN_COLUMNS, EngineContext, Scheduler, Stage, kanban_column, load_state
from loompa.engine.lock import DryRunOnLiveFactory, EngineBusy, EngineLock
from loompa.engine.merge_queue import merge_queue
from loompa.factory import Factory
from loompa.finance import period_start_iso, today_start_iso
from loompa.finance import split as cost_split
from loompa.finance.story_cap import cap_amounts
from loompa.finance.tracker import conversation_scope
from loompa.previews import Previews
from loompa.publishing import Publisher
from loompa.sprints import SprintBoard, SprintError
from loompa.story_history import story_history

log = logging.getLogger("loompa.dashboard")
STATIC_DIR = Path(__file__).parent / "static"

# the role whose desk a story's stage is worked at, when its last event doesn't name the agent
STAGE_ROLES = {
    "SPEC": "analyst",
    "PLAN": "architect",
    "DEV": "worker",
    "TEST": "inspector",
    "REVIEW": "inspector",
    "AWAITING_FOUNDER": "master",
}


def agent_tasks(
    in_flight: list[dict[str, Any]], rows: dict[str, dict[str, Any]], agents: dict[str, dict[str, Any]]
) -> dict[str, list[dict[str, str]]]:
    """Each running story on the agent at work on it, keyed by agent name: the one its last event
    names, else the first agent of the stage's role. The office shows one gear per task, so stories
    in parallel no longer overwrite each other the way the agent's single story_id does."""
    first_of_role: dict[str, str] = {}
    for name, a in sorted(agents.items()):
        first_of_role.setdefault(a.get("role", ""), name)
    out: dict[str, list[dict[str, str]]] = {}
    for f in in_flight:
        sid = f["story"]
        stage = str((rows.get(sid) or {}).get("stage", ""))
        parts = str(f.get("doing", "")).split(" · ")
        name = parts[1] if len(parts) > 1 and parts[1] in agents else None
        name = name or first_of_role.get(STAGE_ROLES.get(stage, ""))
        if name:
            out.setdefault(name, []).append({"story_id": sid, "stage": stage})
    return out


DEFAULT_AGENTS = [
    ("Master Loompa", "master"),
    ("Product Owner Loompa", "product_owner"),
    ("Analyst Loompa", "analyst"),
    ("Architect Loompa", "architect"),
    ("Worker Loompa", "worker"),
    ("Inspector Loompa", "inspector"),
    ("Deployer Loompa", "deployer"),
    ("Storyteller Loompa", "storyteller"),
    ("Metrics Loompa", "metrics"),
    ("Product Manager Loompa", "product_manager"),
    ("UX Loompa", "ux"),
    ("Designer Loompa", "designer"),
    ("Compliance Loompa", "compliance"),
]


_CONVERSATION_PATH = re.compile(r"^/api/factories/[^/]+/conversations/([^/]+)/")


class _ConversationCost:
    """Every model call a conversation's request makes (its own turn, the Product Owner's
    proposal running on after the founder closed the window) is metered under that conversation:
    pure ASGI, so the scope reaches the endpoint and the tasks it starts."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        m = _CONVERSATION_PATH.match(scope.get("path", "")) if scope["type"] == "http" else None
        if not m:
            await self.app(scope, receive, send)
            return
        with conversation_scope(m.group(1)):
            await self.app(scope, receive, send)


# ADR-0089: a new factory has one door, its opening brainstorm. What else a founder may do
# meanwhile: the brainstorm itself, the opening's fixed questions, settings, models, keys and
# reading. Everything that writes cards, epics, phases, sprints, documents or publishes waits.
_FACTORY_PATH = re.compile(r"^/api/factories/([^/]+)/(.+)$")
_OPEN_DURING_KICKOFF = re.compile(
    r"^(activate|opening|settings(/.*)?|models(/.*)?|transcribe|factory-health/scan|"
    r"phoenix/start|engine/(pause|stop)|gates/.+|inbox/read|inbox/[^/]+/(reply|archive)|"
    r"design/references(/.*)?|conversations|"
    r"conversations/[^/]+/(messages|approve|commit|consult|discover|discard|detach|reopen|"
    r"draft|epic-choice|doc_edits/.+))$"
)


def kickoff_refusal(hub: Any, method: str, path: str) -> str | None:
    """The gate text when a request would act outside the opening of a new factory."""
    if method in ("GET", "HEAD", "OPTIONS"):
        return None
    m = _FACTORY_PATH.match(path)
    if m is None or _OPEN_DURING_KICKOFF.match(m.group(2)):
        return None
    from loompa.kickoff import gate_text, needs_kickoff

    try:
        ctx = hub.get(m.group(1)).ctx
        return gate_text(ctx) if needs_kickoff(ctx) else None
    except Exception:  # noqa: BLE001 - an unknown factory is the endpoint's own 404
        return None


class ReplyBody(BaseModel):
    # a misspelt field was taken as an answer with no option: an approval became "adjust" and
    # redrew four screens (SP-032, finding 183)
    model_config = ConfigDict(extra="forbid")

    option_key: str | None = None
    text: str | None = None
    decisions: dict[str, str] = {}
    answers: dict[str, str] = {}  # question id -> option key or the founder's words (15.4)


class ProbeBody(BaseModel):
    model: str | None = None


class MeetingBody(BaseModel):
    goals: str


class ChatOpenBody(BaseModel):
    kind: ConversationKind = ConversationKind.MEETING
    text: str = ""
    epic_id: str = ""  # a brainstorm about one epic (ADR-0068 §4)


class EpicFocusBody(BaseModel):
    epic_id: str = ""


class EpicChoiceBody(BaseModel):
    choice: str  # "new" | "existing" | "none" (ADR-0071)
    epic_id: str = ""
    name: str = ""
    goal: str = ""
    metric: str = ""


class CardEpicBody(BaseModel):
    epic_id: str = ""
    fit: str = ""  # with no epic: "outside" or "" (undecided)


class ChatSayBody(BaseModel):
    text: str


class ModeBody(BaseModel):
    mode: MeetingMode


class DraftBody(BaseModel):
    ops: list[dict[str, Any]]
    split: bool = False  # a brainstorm: edit the Product Owner's proposed cards (ADR-0020)


class ResolveBody(BaseModel):
    commit: str


class ScanBody(BaseModel):
    sprint_id: str | None = None


class ConsultBody(BaseModel):
    role: str
    question: str


class CallPmBody(BaseModel):
    idea: str = ""


class PmDecideBody(BaseModel):
    send: bool


class ApproveBody(BaseModel):
    force: bool = False  # a brainstorm: the founder goes on over the open questions (ADR-0079)


class VaultEditBody(BaseModel):
    id: str  # the vault id of a direction document (`company/business.md`, `constitution.md`)
    text: str = ""  # Editar: the whole new text
    sha: str = ""  # Restaurar: the version to go back to
    why: str = ""


class ImpactBody(BaseModel):
    accept: bool  # the founder's answer to one proposal of a document edit's impact check


class CommitBody(BaseModel):
    start_sprint: bool = False
    plan_next: bool = False  # assemble the next sprint to wait for the running one (ADR-0018)
    goal: str = ""
    run: bool = True
    # a review: the founder files the card over the Product Owner's objection; a brainstorm: the
    # founder saves over the questions still open (ADR-0079)
    force: bool = False


class StoryBody(BaseModel):
    title: str
    description: str = ""
    priority: int = 3


class OrderBody(BaseModel):
    story_ids: list[str]
    dragged: str | None = None  # the card the founder moved: it stays pinned there


class FactoryBody(BaseModel):
    # `folder`: the factory's folder name inside the hub's projects folder (the dashboard's form).
    # `path`: a full path, for scripts that already send one.
    folder: str = ""
    path: str = ""
    name: str | None = None
    stack: str = "custom"
    keys: dict[str, str] = {}  # ENV_NAME -> value, written to the secrets file only
    secrets_scope: str = "hub"
    mission: str = ""
    kind: str | None = None  # "personal" | "commercial" (16.1); None keeps the config's
    models_from: str | None = None  # a hub factory's slug: its models and tiers (plan 27.3.6)
    mode: str | None = None  # greenfield | brownfield; None detects (plan 27.3.10, A3)
    publish: str = "local"  # local | undecided | firebase | cloudflare (plan 27.3.10, A3)


class HubBody(BaseModel):
    projects_dir: str


@dataclass
class FactoryRuntime:
    factory: Factory
    ctx: EngineContext
    engine_task: asyncio.Task | None = None
    scheduler: Scheduler | None = None  # the engine's, for pause/resume and what is in flight
    listeners: set[asyncio.Queue] = field(default_factory=set)
    chat_locks: dict[str, asyncio.Lock] = field(default_factory=dict)
    # meetings the founder closed while the Product Owner was still proposing: told via the inbox
    detached: set[str] = field(default_factory=set)
    proposing: set[str] = field(default_factory=set)  # a Product Owner proposal is running
    proposals: dict[str, asyncio.Task] = field(default_factory=dict)  # cancelled by a discard
    background: set[asyncio.Task] = field(default_factory=set)  # kept alive until done

    def chat_lock(self, conversation_id: str) -> asyncio.Lock:
        """One turn or commit at a time per conversation (two tabs, or a double click)."""
        return self.chat_locks.setdefault(conversation_id, asyncio.Lock())

    def working(self, conversation_id: str) -> bool:
        """An agent is still on this conversation (a turn, the first OK's split, a proposal):
        a window opened now shows it working instead of waiting on the lock."""
        return conversation_id in self.proposing or self.chat_lock(conversation_id).locked()

    def broadcast(self, event: dict[str, Any]) -> None:
        for q in list(self.listeners):
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(event)


class Hub:
    """Holds one runtime per open factory. Engines run in-process as background tasks."""

    def __init__(
        self, *, dry_run: bool = False, run_engine: bool = True, store: ConfigStore | None = None
    ):
        self.dry_run = dry_run
        self.run_engine = run_engine
        self.store = store or ConfigStore()
        self.runtimes: dict[str, FactoryRuntime] = {}
        self.background: set[asyncio.Task] = set()  # hub-wide work (Wonka's queue), kept alive

    def registry(self):
        return self.store.load()

    def get(self, slug: str) -> FactoryRuntime:
        if slug in self.runtimes:
            return self.runtimes[slug]
        ref = self.registry().get(slug)
        if ref is None or not (ref.path / ".loompa" / "config.yaml").is_file():
            raise HTTPException(404, f"fábrica desconhecida: {slug}")
        from loompa.cli.ops import build_context

        factory = Factory.open(ref.path)
        ctx = build_context(factory, dry_run=self.dry_run)
        rt = FactoryRuntime(factory=factory, ctx=ctx)
        ctx.listeners.append(rt.broadcast)
        self.runtimes[slug] = rt
        with contextlib.suppress(Exception):
            ctx.index_memory()  # idempotent (content-hashed); keeps recall fresh after edits
        return rt

    def active_slug(self, slug: str | None = None) -> str:
        if slug:
            return slug
        reg = self.registry()
        if reg.active:
            return reg.active
        if reg.factories:
            return reg.factories[0].slug
        raise HTTPException(404, "nenhuma fábrica registrada; rode `loompa init` em um projeto")

    @staticmethod
    def _pause_mark(rt: FactoryRuntime) -> Path:
        """The founder's pause outlives the panel: a restart starts the line paused (finding 134)."""
        return rt.ctx.factory.paths.loompa / "engine.paused"

    async def start_engine(self, slug: str, *, keep_pause: bool = False) -> None:
        """Play: start the line, or resume it when it is paused (or still pausing). With
        `keep_pause` (the panel starting up) a pause the founder left in place stays."""
        rt = self.get(slug)
        held = keep_pause and self._pause_mark(rt).is_file()
        if not held:
            self._pause_mark(rt).unlink(missing_ok=True)
        if rt.engine_task and not rt.engine_task.done():
            if rt.scheduler is not None and not held:
                rt.scheduler.resume()
            return
        rt.ctx.router.holding = False  # a stop during a pause left the gate closed
        holder = EngineLock(rt.ctx.factory.paths.loompa / "engine.lock").holder()
        if holder:
            raise HTTPException(409, str(EngineBusy(holder)))
        if rt.ctx.dry_run and rt.ctx.store.has_live_usage(rt.ctx.slug):
            raise HTTPException(409, str(DryRunOnLiveFactory()))

        # made before the task runs, so a pause pressed right after Play is not lost
        sched = Scheduler(rt.ctx)
        rt.scheduler = sched
        if held:
            sched.pause()

        async def loop() -> None:
            if not rt.ctx.dry_run:  # plan 9.3: a day-old models.dev table is fetched again
                from loompa.finance.house import notify_flagged
                from loompa.llm import aa_rank, trial
                from loompa.llm.modelsdev import refresh_if_stale

                await refresh_if_stale()
                await aa_rank.weekly(rt.ctx)
                try:
                    notify_flagged(rt.ctx)
                    trial.at_start(rt.ctx)  # ADR-0066: end or propose the trial slot, on the founder's go
                except Exception:  # noqa: BLE001 - a notice never keeps the line from starting
                    pass
            rt.ctx.emit("engine.started")
            try:
                await sched.run(until_idle=False, poll_interval=2.0)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("engine loop for %s crashed", slug)
            finally:
                rt.ctx.emit("engine.stopped")

        rt.engine_task = asyncio.create_task(loop(), name=f"engine:{slug}")

    def pause_engine(self, slug: str) -> None:
        """Pause: nothing new starts, the model calls in flight finish, then each story stops
        where it was; Play resumes from there, with nothing redone."""
        rt = self.get(slug)
        if rt.scheduler is not None and rt.engine_task and not rt.engine_task.done():
            rt.scheduler.pause()
            self._pause_mark(rt).touch()

    def engine_state(self, slug: str) -> str:
        """stopped | running | pausing (calls in flight finishing) | paused"""
        rt = self.runtimes.get(slug)
        if not (rt and rt.engine_task and not rt.engine_task.done()):
            return "stopped"
        return rt.scheduler.state if rt.scheduler is not None else "running"

    def in_flight(self, slug: str) -> list[dict[str, Any]]:
        rt = self.runtimes.get(slug)
        if rt is None or rt.scheduler is None or self.engine_state(slug) == "stopped":
            return []
        return rt.scheduler.in_flight()

    async def stop_engine(self, slug: str) -> None:
        """Stop: everything ends now, model calls in flight included (they are redone later)."""
        rt = self.get(slug)
        if rt.engine_task and not rt.engine_task.done():
            rt.engine_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await rt.engine_task
        rt.engine_task = None
        rt.scheduler = None
        rt.ctx.router.holding = False

    def engine_running(self, slug: str) -> bool:
        rt = self.runtimes.get(slug)
        return bool(rt and rt.engine_task and not rt.engine_task.done())

    async def shutdown(self) -> None:
        for slug in list(self.runtimes):
            await self.stop_engine(slug)
            with contextlib.suppress(Exception):  # the founder's test servers go with the panel
                Previews(self.runtimes[slug].ctx).stop_all()
            await self.runtimes[slug].ctx.aclose()
        self.runtimes.clear()


def _period_start(ctx: EngineContext) -> str:
    """Start of the factory's budget period (a week by default), for every cost total shown."""
    return period_start_iso(ctx.config.budget.period)


def _plans(config: Any) -> list[dict[str, Any]]:
    """The flat plans' windows for the header (plan 25.8c); [] when reading them fails."""
    from loompa.finance.plans import hub_plan_usage

    try:
        return hub_plan_usage(config)
    except Exception:  # noqa: BLE001 - the board never fails over the plans' figures
        log.warning("plan usage not read", exc_info=True)
        return []


def _sprint_summary(ctx: EngineContext) -> dict[str, Any] | None:
    """The sprint the founder cares about now: the running one, else the one being planned."""
    board = SprintBoard(ctx.store, ctx.slug)
    sprint = board.running() or board.open_sprint()
    return {**sprint.model_dump(), "progress": board.progress(sprint)} if sprint else None


def _sprint_context(ctx: EngineContext) -> dict[str, Any]:
    """What a meeting needs to offer the right commands (ADR-0018): is a sprint running, and is
    the next one already assembled."""
    board = SprintBoard(ctx.store, ctx.slug)
    running, planned = board.running(), board.open_sprint()
    return {
        "running": {**running.model_dump(), "progress": board.progress(running)}
        if running
        else None,
        "planned": planned.model_dump() if planned and planned.story_ids else None,
    }


def _board(ctx: EngineContext):
    from loompa.conversations import ConversationBoard

    return ConversationBoard(ctx.store, ctx.slug)


def _conversation_summary(conv: Conversation) -> dict[str, Any]:
    return {
        "id": conv.id,
        "kind": conv.kind.value,
        "mode": conv.mode.value if conv.mode else None,
        "status": conv.status.value,
        "title": conv.title,
        "turns": len(conv.turns),
        "cards": len(conv.draft.items),
        "in_sprint": len(conv.draft.in_sprint()),
        "updated_at": conv.updated_at,
    }


def _is_listed(
    conv: Conversation,
    proposing: set[str] = frozenset(),
    detached: set[str] = frozenset(),
) -> bool:
    """A meeting opened and left before the founder said anything is not worth resuming, unless
    the Product Owner proposed in it, is proposing now, or the conversation was detached while
    working in the background."""
    return (
        any(t.who == "founder" for t in conv.turns)
        or conv.draft.proposal is not None
        or conv.id in proposing
        or conv.id in detached
        or bool(conv.draft.items)
    )


async def _expire_previews(hub: Hub) -> None:
    """The founder's test servers close an hour after they were last opened (ADR-0047)."""
    while True:
        await asyncio.sleep(60)
        for rt in list(hub.runtimes.values()):
            with contextlib.suppress(Exception):
                Previews(rt.ctx).expire()


async def _wonka_reset(hub: Hub) -> None:
    """Symptoms that waited for Wonka's budget run when it renews (ADR-0075 §5)."""
    from loompa.factory_review import on_reset

    while True:
        await asyncio.sleep(600)
        if hub.dry_run:
            continue
        with contextlib.suppress(Exception):
            await on_reset(open_ctx=lambda slug: hub.get(slug).ctx)


from loompa.story_loops import story_loops  # noqa: E402 - beside the card helpers that use it
from loompa.trace import busy_ms, trace_dir  # noqa: E402


def _harness_on(ctx: Any) -> bool:
    with contextlib.suppress(Exception):
        return bool(ctx.config.harness.enabled or ctx.config.worker.backend == "harness")
    return False


def _harness_wait(ctx: Any, story_id: str) -> str:
    """What a story's open harness job waits for, when nothing is thinking on it: "limit" (the
    founder's plan is over its usage limit), "queue" (no subagent took it yet); "" otherwise."""
    try:
        from loompa.harness.jobs import JobBoard, limit_until

        h = ctx.config.harness
        if not (h.enabled or ctx.config.worker.backend == "harness"):
            return ""
        jobs = [j for j in JobBoard(ctx.store).all(status=("queued", "claimed")) if j.story_id == story_id]
        if not jobs:
            return ""
        if limit_until(ctx.store):
            return "limit"
        return "queue" if all(j.status == "queued" for j in jobs) else ""
    except Exception:  # noqa: BLE001 - the card never fails on this
        return ""


def _with_live(activity: dict[str, Any] | None, ctx: Any, story_id: str) -> dict[str, Any] | None:
    """The card's activity with the model call in flight (`EngineContext.live_calls`, never
    stored): a reloaded panel shows the counter of the call still writing, not the last one."""
    call = getattr(ctx, "live_calls", {}).get(story_id)
    tool = getattr(ctx, "live_tools", {}).get(story_id)
    if activity is not None and _harness_on(ctx):
        activity = {**activity, "harness": True}
    if not call and not tool and activity is not None:
        wait = _harness_wait(ctx, story_id)
        if wait:
            # nothing thinks: the card is not at work, it says what it waits for (S-003)
            said = "esperando a cota do plano voltar" if wait == "limit" else "na fila do harness"
            return {**activity, "harness_wait": wait, "detail": said}
    if tool and not call:
        out = dict(activity or {"last_event": "tool.live", "last_agent": tool["agent"], "stalled": False})
        out["tool_running"] = tool
        return out
    if not call:
        return activity
    out = dict(activity or {"last_event": "llm.live", "last_agent": call["agent"], "stalled": False})
    out.update(
        live_mode=call.get("mode", ""),
        live_tool=call.get("tool", ""),
        live_path=call.get("path", ""),
    )
    out.update(
        live=True,
        thinking=call["tokens"],
        call_since=call["since"],
        model=call["model"].split("/", 1)[-1] if call["model"].startswith("openrouter/") else call["model"],
        model_agent=call["agent"],
        tier=call["tier"] or out.get("tier"),
        effort=call["effort"],
        last_at=max(str(out.get("last_at") or ""), call["since"]),
    )
    return out


def _phoenix_autostart(hub: Hub) -> None:
    """Phoenix on by default (27/10): the panel starts it in the background when the active
    factory exports to a local endpoint that does not answer. Never in the way of the panel."""
    from loompa import phoenix

    with contextlib.suppress(Exception):
        slug = hub.active_slug()
        if slug:
            phoenix.autostart(hub.get(slug).ctx.config.trace.otlp)


# Seconds the panel waits for open connections when it stops. Unbounded, a websocket the browser
# keeps open held uvicorn until a second Ctrl+C forced the exit, which skips the lifespan's
# shutdown: engines, the founder's test servers and the database were never closed (12/10).
GRACEFUL_SHUTDOWN_S = 3


def server_config(app: FastAPI, host: str, port: int):
    """How `loompa dashboard` serves the panel."""
    import uvicorn

    return uvicorn.Config(
        app, host=host, port=port, log_level="warning", timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S
    )


def create_app(
    *, dry_run: bool = False, run_engine: bool = True, store: ConfigStore | None = None
) -> FastAPI:
    hub = Hub(dry_run=dry_run, run_engine=run_engine, store=store)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        if hub.run_engine:
            with contextlib.suppress(HTTPException):
                await hub.start_engine(hub.active_slug(), keep_pause=True)
        if hub.run_engine and not hub.dry_run:
            _phoenix_autostart(hub)
        janitor = asyncio.create_task(_expire_previews(hub), name="previews")
        wonka = asyncio.create_task(_wonka_reset(hub), name="wonka-reset")
        yield
        janitor.cancel()
        wonka.cancel()
        await hub.shutdown()

    app = FastAPI(title="Loompa LTDA", version=__version__, lifespan=lifespan)
    app.add_middleware(_ConversationCost)
    app.state.hub = hub

    @app.middleware("http")
    async def opening_gate(request: Any, call_next: Any) -> Any:
        if text := kickoff_refusal(hub, request.method, request.url.path):
            return JSONResponse({"detail": text}, status_code=409)
        return await call_next(request)

    # ------------------------------------------------------------- factories
    @app.get("/api/factories")
    def factories() -> dict[str, Any]:
        reg = hub.registry()
        return {
            "active": reg.active,
            "factories": [
                {
                    "slug": f.slug,
                    "name": f.name,
                    "path": str(f.path),
                    "engine": hub.engine_running(f.slug),
                    "exists": (f.path / ".loompa" / "config.yaml").is_file(),
                }
                for f in reg.factories
            ],
            "dry_run": hub.dry_run,
        }

    @app.get("/api/hub")
    def hub_settings() -> dict[str, Any]:
        from loompa.factory import DEFAULT_PROJECTS_DIR

        projects = hub.store.projects_dir()
        return {
            "projects_dir": str(projects) if projects else None,
            "suggested_projects_dir": str(DEFAULT_PROJECTS_DIR.expanduser()),
        }

    @app.put("/api/hub")
    def set_hub(body: HubBody) -> dict[str, Any]:
        from loompa.factory import typed_path

        try:
            path = hub.store.set_projects_dir(typed_path(body.projects_dir))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"projects_dir": str(path)}

    @app.post("/api/factories/{slug}/activate")
    def activate(slug: str) -> dict[str, Any]:
        try:
            hub.store.set_active(slug)
        except KeyError:
            raise HTTPException(404, slug) from None
        return {"active": slug}

    def readiness_before_first_sprint(ctx: Any) -> list[dict[str, Any]]:
        from loompa.opening import readiness
        from loompa.sprints import SprintBoard

        if SprintBoard(ctx.store, ctx.slug).sprints():
            return []
        try:
            return readiness(ctx)
        except Exception:  # noqa: BLE001 - the board shows without its checklist
            log.exception("readiness")
            return []

    @app.post("/api/factories")
    def add_factory(body: FactoryBody) -> dict[str, Any]:
        from loompa.factory import bootstrap_factory, factory_folder, typed_path

        if body.folder.strip():
            projects = hub.store.projects_dir()
            if projects is None:
                raise HTTPException(400, "Escolha primeiro a pasta onde ficam todas as fábricas.")
            try:
                root = factory_folder(projects, body.folder)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
        else:
            root = typed_path(body.path)
            if not root.is_absolute():  # relative to wherever the dashboard was started
                raise HTTPException(400, "Use o caminho completo da pasta, começando por / ou ~.")
        try:
            result = bootstrap_factory(
                root,
                name=body.name,
                preset=body.stack,
                mission=body.mission,
                kind=body.kind,
                store=hub.store,
                models_from=body.models_from or None,
                force_mode=body.mode if body.mode in ("greenfield", "brownfield") else None,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        f = result.factory
        if body.publish and body.publish != "local":
            from loompa.publishing import CHOICES

            if body.publish not in CHOICES:
                raise HTTPException(400, "publicação desconhecida")
            f.config.publish.platform = body.publish  # type: ignore[assignment]
            f.save()
        # the opening is owed: brownfield reads the product, a preset has no vision (27.3.5)
        from loompa.kickoff import owe_opening
        from loompa.store import Store

        factory_store = Store(f.paths.state_db)
        owe_opening(factory_store)
        factory_store.close()
        if body.keys:
            from loompa.config.settings import store_key

            for env_name, value in body.keys.items():
                if value.strip():
                    store_key(f.root, env_name, value.strip(), scope=body.secrets_scope)
        return {"slug": f.slug, "mode": result.mode, "report": result.report}

    @app.post("/api/factories/{slug}/engine/{action}")
    async def engine(slug: str, action: str) -> dict[str, Any]:
        """Play (start, or resume a pause), pause (finish the calls in flight, then stop each
        story where it is) and stop (end everything now, with the founder's confirmation)."""
        if action == "start":
            await hub.start_engine(slug)
        elif action == "pause":
            hub.pause_engine(slug)
        elif action == "stop":
            await hub.stop_engine(slug)
        else:
            raise HTTPException(400, "action must be start|pause|stop")
        return {
            "engine": hub.engine_running(slug),
            "engine_state": hub.engine_state(slug),
            "in_flight": hub.in_flight(slug),
        }

    # -------------------------------------------------------------- overview
    @app.get("/api/factories/{slug}/overview")
    def overview(slug: str) -> dict[str, Any]:
        from loompa.dashboard.harness_api import harness_queue
        from loompa.dashboard.product_api import phase_chip
        from loompa.kickoff import needs_kickoff

        rt = hub.get(slug)
        ctx = rt.ctx
        stories = ctx.store.list_stories(slug)
        columns: dict[str, list[dict[str, Any]]] = {k: [] for k, _ in KANBAN_COLUMNS}
        sprint_of = sprint_report.current_sprints(ctx.store, slug)  # read, never stored (10.8)
        # a finished card is archived once a later sprint has started: only the cards of the sprint
        # that started last stay in Concluído. Derived here, never stored; before any sprint
        # starts nothing is archived (kept is None)
        latest = SprintBoard(ctx.store, slug).latest_started()
        kept = set(latest.story_ids) if latest else None
        rows = {s["id"]: s for s in stories}
        queue = merge_queue(rows)
        running = {f["story"] for f in hub.in_flight(slug)}
        done = [s for s in stories if s["stage"] == "DONE"]
        reviews = ctx.store.review_costs(slug)
        spend = ctx.store.story_spend(slug)  # what each counts against its cap (ADR-0088)
        amounts = cap_amounts(ctx.store, slug)
        # how each story's calls were paid: per call, or a share of a plan's month (ADR-0088)
        splits = cost_split.by_story(ctx.store, slug, ctx.config)
        # the time each delivered story really ran: the forecast of the time a similar one takes
        busy_done = {s["id"]: busy_ms(trace_dir(ctx.factory.root) / f"{s['id']}.jsonl") for s in done}
        for s in stories:
            card = _story_card(s)
            b = ctx.config.budget
            _cost_forecast(
                card, s, done, b.story_cap_usd, b.story_percentile, reviews, amounts, spend
            )
            card["cost_split"] = splits.get(s["id"])
            _time_forecast(card, s, done, busy_done, b.story_percentile)
            card["sprint_id"] = sprint_of.get(s["id"])
            card["merge_queue"] = _queue_place(queue, s["id"])
            if (s.get("state") or {}).get("extra", {}).get(WAIT_KEY):  # computed now (ADR-0021)
                card["waiting"] = plan_gate(rows, s["id"]).as_dict()
            if s["stage"] in LIVE_STAGES:  # only a story at work has something to show
                card["activity"] = _with_live(ctx.store.story_activity(s["id"]), ctx, s["id"])
            if parked_before_review(s):
                # the note as it is written today, also for a row parked by an older version:
                # nothing holds this card but the delivery before it (11.5)
                note = s["state"]["extra"][WAIT_KEY]
                card["waiting"] = merge_parked_note(
                    note.get("unmerged") or [], str(note.get("label") or "")
                ) | {"ready": True}
            column = board_column(s, running)
            card["archived"] = (
                column == Stage.DONE.value and kept is not None and s["id"] not in kept
            )
            if s["stage"] not in ("BACKLOG", "CANCELLED") and not card.get("archived"):
                # the loops it went through and the time a model or a tool really ran (27/10)
                card["loops"] = story_loops(ctx.store, s["id"])
                card["busy_ms"] = busy_ms(trace_dir(ctx.factory.root) / f"{s['id']}.jsonl")
                # it once passed its cost limit: the card stays red after the founder gives more
                card["cost_capped"] = bool(
                    ctx.store._q(  # noqa: SLF001
                        "SELECT 1 FROM events WHERE story_id = ? AND type = 'story.cost_cap' LIMIT 1",
                        (s["id"],),
                    )
                )
            columns[column].append(card)
        backend_services = {"ops", "finance", "kaizen"}
        agents = {
            a["name"]: a
            for a in ctx.store.list_agents()
            if a.get("role", "").lower() not in backend_services
            and not any(s in a.get("name", "").lower() for s in ("ops", "finance", "kaizen"))
        }
        for name, role in DEFAULT_AGENTS:
            agents.setdefault(
                name,
                {
                    "name": name,
                    "role": role,
                    "state": "IDLE",
                    "story_id": None,
                    "model": "",
                    "detail": "",
                    "updated_at": "",
                },
            )
        tasks = agent_tasks(hub.in_flight(slug), rows, agents)
        calling = getattr(ctx.router, "calling", {})
        for a in agents.values():
            a["tasks"] = tasks.get(a["name"], [])  # one gear each over its head in the office
            a["calling"] = bool(calling.get(a["role"]))  # a model call in flight: at work there too
            a["cost_usd"] = _agent_cost(ctx, a["name"])
        # the inbox keeps what was answered or withdrawn, as history; only "arquivar" takes a
        # note out of it
        from loompa.sprints import label_sprints

        inbox = label_sprints(
            ctx.store, slug, ctx.store.list_messages(slug, exclude="archived", limit=150)
        )
        budget = ctx.tracker.status()
        return {
            "factory": {
                "slug": slug,
                "name": ctx.config.factory.name,
                "mode": ctx.config.factory.mode,
                "language": ctx.config.factory.language,
                "engine": hub.engine_running(slug),
                "engine_state": hub.engine_state(slug),
                "in_flight": hub.in_flight(slug),
                "harness": harness_queue(ctx),  # ADR-0096: the founder's harness session's queue
                "dry_run": hub.dry_run,
                "kind": ctx.config.factory.kind,  # plan 16.1
                "kickoff": needs_kickoff(ctx),  # plan 10.10: only the opening brainstorm
                # plan 27.3.10: what the opening settled, until the first sprint exists
                "readiness": readiness_before_first_sprint(ctx),
                "slots": ctx.config.schedule.max_parallel,  # the WIP limit on the board's headers
                "closing": sprint_closing(ctx),  # a closed sprint's close still running (02/11)
            },
            "columns": [
                {"key": k, "label": label, "stories": columns[k]} for k, label in KANBAN_COLUMNS
            ],
            "agents": sorted(agents.values(), key=lambda a: a["name"]),
            "inbox": [m.model_dump(mode="json") for m in inbox],
            "finance": {
                "today_usd": budget.today_cost_usd,
                "period": budget.period,
                "period_usd": budget.period_cost_usd,
                "cap_usd": budget.cap_usd,
                "fraction": budget.fraction,
                "warn": budget.warn,
                "exhausted": budget.exhausted,
                "downgrade": budget.downgrade,
                # the per-story cap, so a card can show its cost as past it (finance/story_cap.py)
                "story_cap_usd": ctx.config.budget.story_cap_usd,
                # plan 25.8c: the flat plans' allowance windows and estimated cost, hub-wide;
                # today/period above are what the pay-per-call APIs charged
                "plans": _plans(ctx.config),
            },
            # product findings (Kaizen), not the factory's: no repeats, the founder's own day (8.4)
            "kaizen_today": len(_product_findings(ctx)),
            "sprint": _sprint_summary(ctx),
            "phase": phase_chip(ctx),  # "MVP: 60%" (plan 16.7)
            "epics": {e["id"]: e["name"] for e in ctx.store.list_epics(ctx.slug)},
            # the board's header: the epics in progress (ADR-0067)
            "epics_running": [
                {"id": e["id"], "name": e["name"]}
                for e in ctx.store.list_epics(ctx.slug)
                if e["status"] == "running"
            ],
            "next_sprint": _sprint_context(ctx)["planned"],
            "conversations": [
                _conversation_summary(c)
                for c in _board(ctx).list(ConversationStatus.OPEN)
                if _is_listed(c, rt.proposing, rt.detached)
            ][:10],
            "last_event_id": _last_event_id(ctx),
        }

    @app.get("/api/factories/{slug}/stories/{story_id}")
    def story(slug: str, story_id: str) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        row = ctx.store.get_story(story_id)
        if row is None:
            raise HTTPException(404, story_id)
        state = load_state(ctx, story_id)
        specs = ctx.factory.paths.specs / story_id
        docs = {
            name: (specs / f"{name}.md").read_text(encoding="utf-8")
            for name in ("spec", "plan", "tasks", "research")
            if (specs / f"{name}.md").is_file()
        }
        card = _story_card(row)
        all_rows = {r["id"]: r for r in ctx.store.list_stories(slug)}
        _cost_forecast(
            card,
            row,
            [r for r in all_rows.values() if r["stage"] == "DONE"],
            ctx.config.budget.story_cap_usd,
            ctx.config.budget.story_percentile,
            ctx.store.review_costs(slug),
            cap_amounts(ctx.store, slug),
            ctx.store.story_spend(slug, story_id),
        )
        card["cost_split"] = cost_split.by_story(ctx.store, slug, ctx.config, story_id).get(
            story_id
        )
        card["merge_queue"] = _queue_place(merge_queue(all_rows), story_id)
        if (row.get("state") or {}).get("extra", {}).get(WAIT_KEY):  # computed now (ADR-0021)
            card["waiting"] = plan_gate(all_rows, story_id).as_dict()
        if parked_before_review(row):  # the drawer says the same as the card (11.5)
            note = row["state"]["extra"][WAIT_KEY]
            card["waiting"] = merge_parked_note(
                note.get("unmerged") or [], str(note.get("label") or "")
            ) | {"ready": True}
        from loompa import founder_word

        return {
            "story": card,
            "word_waiting": founder_word.waiting(ctx, story_id),  # read at its next step (349)
            "story_cap_usd": ctx.config.budget.story_cap_usd,
            "sprints": sprint_report.sprints_of(ctx.store, slug, story_id),
            "state": state.model_dump(mode="json"),
            "docs": docs,
            "checkpoints": ctx.store.checkpoints(story_id),
            "history": story_history(ctx.store, story_id),  # one sentence per step (11.3)
            "loops": story_loops(ctx.store, story_id, timeline=True),  # every way it went back
            "busy_ms": busy_ms(trace_dir(ctx.factory.root) / f"{story_id}.jsonl"),
            "activity": ctx.store.story_activity(story_id),  # the live line of the card (11.2)
            "usage": ctx.store.usage_totals(slug, story_id=story_id),
            "commits": ctx.worktrees.log(ctx.worktrees.get(story_id))
            if ctx.worktrees.get(story_id)
            else [],
        }

    @app.get("/api/factories/{slug}/stories/{story_id}/live")
    def story_live(slug: str, story_id: str) -> dict[str, Any]:
        """The model call in flight with everything it wrote so far (never stored): the backstage
        opened in the middle of a call starts from its beginning, then follows the live events."""
        ctx = hub.get(slug).ctx
        call = ctx.live_calls.get(story_id)
        return {"call": call, "tool": ctx.live_tools.get(story_id)}

    @app.get("/api/factories/{slug}/phoenix")
    def phoenix_status(slug: str) -> dict[str, Any]:
        """The trace viewer (ADR-0023, on by default since 27/10): where, up or not, startable."""
        from loompa import phoenix

        return phoenix.status(hub.get(slug).ctx.config.trace.otlp)

    @app.post("/api/factories/{slug}/phoenix/start")
    def phoenix_start(slug: str) -> dict[str, Any]:
        """Start Phoenix in the background (the first run downloads it: a minute or two)."""
        from loompa import phoenix

        cfg = hub.get(slug).ctx.config.trace.otlp
        if not cfg.endpoint.strip():
            raise HTTPException(400, "O envio do rastro está desligado nas configurações.")
        if not phoenix.start(cfg.endpoint.strip()):
            raise HTTPException(400, "Não dá para iniciar daqui: o endereço não é desta máquina ou falta o uv.")
        return phoenix.status(cfg)

    @app.get("/api/factories/{slug}/stories/{story_id}/trace")
    def story_trace(slug: str, story_id: str, known: str | None = None) -> dict[str, Any]:
        """What the Loompas actually did on this story: the tree of nodes, tasks, model calls
        and tool calls from the trace file (plan 11.4). `known` is the version the window holds,
        so a poll over a quiet story costs a `stat`."""
        from loompa import trace_view

        ctx = hub.get(slug).ctx
        return trace_view.outline(ctx.root, story_id, known=known)

    @app.get("/api/factories/{slug}/stories/{story_id}/trace/{span_id}")
    def story_trace_span(slug: str, story_id: str, span_id: str) -> dict[str, Any]:
        """One call opened: the prompt it got, the answer, or a tool's arguments and result."""
        from loompa import trace_view

        ctx = hub.get(slug).ctx
        span = trace_view.detail(ctx.root, story_id, span_id)
        if span is None:
            raise HTTPException(404, span_id)
        return span

    @app.get("/api/factories/{slug}/stories/{story_id}/diff")
    def story_diff(slug: str, story_id: str) -> dict[str, Any]:
        """What the story changed: its branch against the base while it is open, the merge
        commit once approved. Read-only git, available to anyone (ADR-0008)."""
        ctx = hub.get(slug).ctx
        if ctx.store.get_story(story_id) is None:
            raise HTTPException(404, story_id)
        state = load_state(ctx, story_id)
        wm = ctx.worktrees
        wt = wm.get(story_id)
        if wt is not None:
            diff = wm.diff(wt, max_chars=200_000) or wm.diff_working(wt, max_chars=200_000)
            return {"source": "branch", "ref": wt.branch, "stat": wm.diff_stat(wt), "diff": diff}
        if state.merged_sha:
            sha = state.merged_sha
            stat = wm.git("diff", "--stat", f"{sha}^1", sha, check=False)
            diff = wm.git("diff", f"{sha}^1", sha, check=False)
            return {"source": "merged", "ref": sha, "stat": stat, "diff": diff[:200_000]}
        return {"source": "none", "ref": "", "stat": "", "diff": ""}

    @app.post("/api/factories/{slug}/webhooks/github")
    async def github_webhook(slug: str, request: Request) -> dict[str, Any]:
        """CodeRabbit's PR reviews (ADR-0013). Signed by GitHub; anything unsigned is refused."""
        from loompa.webhooks import handle_github_event, verify_signature

        ctx = hub.get(slug).ctx
        cfg = ctx.config.quality.coderabbit
        if not (cfg.enabled and cfg.mode == "webhook"):
            raise HTTPException(404, "webhook do CodeRabbit desligado nesta fábrica")
        body = await request.body()
        secret = ctx.secrets.get(cfg.webhook_secret_env, "")
        if not verify_signature(secret, body, request.headers.get("x-hub-signature-256")):
            raise HTTPException(401, "assinatura inválida")
        event = request.headers.get("x-github-event", "")
        if event == "ping":
            return {"action": "pong"}
        try:
            payload = json.loads(body or b"{}")
        except ValueError as exc:
            raise HTTPException(400, "corpo não é JSON") from exc
        out = await handle_github_event(ctx, event, payload)
        return {"action": out.action, "story_id": out.story_id, "reason": out.reason}

    @app.post("/api/factories/{slug}/backlog/order")
    def backlog_order(slug: str, body: OrderBody) -> dict[str, Any]:
        """Drag-and-drop priority: the founder's order, applied by the Product Owner. The card
        that was dragged is pinned there (ADR-0017)."""
        ctx = hub.get(slug).ctx
        from loompa.agents import ProductOwnerAgent

        return {"order": ProductOwnerAgent(ctx).reorder(body.story_ids, dragged=body.dragged)}

    @app.post("/api/factories/{slug}/stories/{story_id}/withdraw")
    async def withdraw_story(slug: str, story_id: str) -> dict[str, Any]:
        """"Deixar para depois" on a story of the running sprint (finding 157, 27/10): it goes back
        to the backlog, out of the sprint, its question to the founder withdrawn. Not while a
        Loompa is on it: a call in flight would be lost (pause first)."""
        rt = hub.get(slug)
        sched = rt.scheduler or Scheduler(rt.ctx)
        try:
            state = await sched.withdraw_story(story_id)
        except RuntimeError:
            raise HTTPException(
                409,
                "Um Loompa está trabalhando nesta história agora. Pause a esteira, espere ela "
                "parar e tente de novo, para não perder o trabalho em andamento.",
            ) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"id": story_id, "stage": state.stage.value}

    @app.post("/api/factories/{slug}/stories/{story_id}/word")
    def leave_word(slug: str, story_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """"Falar com esta história" (S-001, finding 349): the founder's word to a story with no
        open note. It stops at its next step with a note that quotes the word, and the Master
        reads it for the founder to confirm (`loompa.founder_word`)."""
        from loompa import founder_word

        ctx = hub.get(slug).ctx
        try:
            founder_word.leave(ctx, story_id, str(body.get("text") or ""))
        except founder_word.WordRefused as exc:
            raise HTTPException(400, str(exc)) from None
        return {"id": story_id, "waiting": True}

    @app.post("/api/factories/{slug}/stories/{story_id}/unpin")
    def unpin_story(slug: str, story_id: str) -> dict[str, Any]:
        """Hand a pinned card's place back to the Product Owner's ranking."""
        ctx = hub.get(slug).ctx
        from loompa.agents import ProductOwnerAgent
        from loompa.backlog import BacklogError

        try:
            ProductOwnerAgent(ctx).unpin(story_id)
        except BacklogError as exc:
            raise HTTPException(404, str(exc)) from None
        return {"id": story_id, "priority_pinned": False}

    @app.post("/api/factories/{slug}/stories")
    async def create_story(slug: str, body: StoryBody) -> dict[str, Any]:
        """The quick story (ADR-0017): the Product Owner reads it before anything is written.
        Filed, it answers with the card as it became; refused, with the review conversation
        that explains why."""
        from loompa.agents import Conversations

        ctx = hub.get(slug).ctx
        try:
            out = await Conversations(ctx).quick_story(
                body.title, body.description, max(1, min(5, body.priority))
            )
        except ConversationError as exc:
            raise HTTPException(409, str(exc)) from None
        if out.story_id:
            row = ctx.store.get_story(out.story_id)
            return {
                "status": "created",
                "id": out.story_id,
                "story": _story_card(row) if row else None,
                "triage": out.triage.model_dump() if out.triage else None,
            }
        return {
            "status": "refused",
            "id": None,
            "triage": out.triage.model_dump() if out.triage else None,
            "conversation": out.conversation.model_dump(mode="json") if out.conversation else None,
        }

    # No `/promote` (ADR-0018): a Kaizen fix runs inside a sprint, prioritized by the Product
    # Owner, like any other card.

    # ------------------------------------------------------------------ inbox
    @app.get("/api/factories/{slug}/inbox")
    def inbox(slug: str, status: str | None = "pending") -> list[dict[str, Any]]:
        from loompa.sprints import label_sprints

        ctx = hub.get(slug).ctx
        found = ctx.store.list_messages(slug, status=status or None)
        return [m.model_dump(mode="json") for m in label_sprints(ctx.store, slug, found)]

    @app.post("/api/factories/{slug}/inbox/{message_id}/reply")
    async def reply(slug: str, message_id: str, body: ReplyBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        try:
            state = await Scheduler(ctx).aanswer(
                message_id,
                FounderAnswer(
                    option_key=body.option_key,
                    text=body.text,
                    decisions=body.decisions,
                    answers=body.answers,
                ),
            )
        except KeyError:
            raise HTTPException(404, message_id) from None
        except MessageClosed:
            raise HTTPException(409, "Esta nota já foi respondida.") from None
        return {
            "message_id": message_id,
            "story_id": state.story_id if state else None,
            "stage": state.stage.value if state else None,
        }

    @app.post("/api/factories/{slug}/inbox/{message_id}/review")
    async def review(slug: str, message_id: str) -> dict[str, Any]:
        """"Pedir revisão da fábrica" (ADR-0074 §8, amended by ADR-0078 §4): Wonka reads the note's
        story in the background and the note comes back with its reading. The line goes on: the
        story of a pending note is parked waiting for the founder, so nothing of it moves."""
        from loompa.engine.graph import ReviewRefused, founder_review

        rt = hub.get(slug)
        msg = rt.ctx.store.get_message(message_id)
        if msg is None:
            raise HTTPException(404, message_id)
        if msg.answer is not None or not msg.story_id:
            raise HTTPException(409, "Esta nota já foi respondida ou não é de uma história.")
        async def run() -> None:
            try:
                await founder_review(rt.ctx, message_id)
            except (KeyError, ReviewRefused):
                pass
            except Exception:  # noqa: BLE001 - the panel's bar says it failed (wonka.failed)
                log.exception("review %s failed", message_id)

        task = asyncio.create_task(run(), name=f"review:{message_id}")
        rt.background.add(task)
        task.add_done_callback(rt.background.discard)
        return {"started": True, "engine": hub.engine_state(slug)}

    # the opening's checks, once (plan 27.3.8-9): who can read the repository, and for an existing
    # product the base (install, tests, lint), each with its note in the inbox
    @app.post("/api/factories/{slug}/opening")
    async def opening_checks(slug: str) -> dict[str, Any]:
        from loompa import opening
        from loompa.baseline import last, run_baseline

        rt = hub.get(slug)
        await asyncio.to_thread(opening.ask_all, rt.ctx)
        if last(rt.ctx) or rt.ctx.config.factory.mode != "brownfield":
            return {"started": False}

        async def run() -> None:
            try:
                await run_baseline(rt.ctx)
                # the inventory after the base: cleaning is offered only on a green one (27.4)
                from loompa import cleanup

                await asyncio.to_thread(cleanup.ask, rt.ctx)
            except Exception:  # noqa: BLE001 - nothing reaches the founder half-done
                log.exception("opening checks %s failed", slug)

        task = asyncio.create_task(run(), name=f"opening:{slug}")
        rt.background.add(task)
        task.add_done_callback(rt.background.discard)
        return {"started": True}

    # the founder's own instruction (ADR-0073): read → confirm or discard
    @app.post("/api/factories/{slug}/inbox/{message_id}/instruct")
    async def instruct(slug: str, message_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from loompa.instructions import InstructionError, Instructions

        ctx = hub.get(slug).ctx
        try:
            msg = await Instructions(ctx).read(message_id, str(body.get("text") or ""))
        except KeyError:
            raise HTTPException(404, message_id) from None
        except MessageClosed:
            raise HTTPException(409, "Esta nota já foi respondida.") from None
        except InstructionError as e:
            raise HTTPException(422, str(e)) from None
        return msg.model_dump(mode="json")

    @app.post("/api/factories/{slug}/inbox/{message_id}/instruct/confirm")
    async def instruct_confirm(slug: str, message_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from loompa.instructions import InstructionError, Instructions

        ctx = hub.get(slug).ctx
        try:
            msg, state = await Instructions(ctx).confirm(message_id, str(body.get("proposal") or ""))
        except KeyError:
            raise HTTPException(404, message_id) from None
        except MessageClosed:
            raise HTTPException(409, "Esta nota já foi respondida.") from None
        except InstructionError as e:
            raise HTTPException(409, str(e)) from None
        return {
            "message": msg.model_dump(mode="json"),
            "story_id": state.story_id if state else None,
            "stage": state.stage.value if state else None,
        }

    @app.post("/api/factories/{slug}/inbox/{message_id}/instruct/discard")
    def instruct_discard(slug: str, message_id: str) -> dict[str, Any]:
        from loompa.instructions import InstructionError, Instructions

        ctx = hub.get(slug).ctx
        try:
            return Instructions(ctx).discard(message_id).model_dump(mode="json")
        except KeyError:
            raise HTTPException(404, message_id) from None
        except MessageClosed:
            raise HTTPException(409, "Esta nota já foi respondida.") from None
        except InstructionError as e:
            raise HTTPException(409, str(e)) from None

    @app.get("/api/factories/{slug}/stories/{story_id}/shots/{name}")
    def story_shot(slug: str, story_id: str, name: str) -> FileResponse:
        """A screenshot the smoke took of the story's page (ADR-0030). Only the file names the
        smoke writes: nothing else under the hub is reachable from here."""
        from loompa.agents.inspector import shots_dir
        from loompa.smoke import VIEWPORTS

        hub.get(slug)  # 404 for an unknown factory
        known = name in {f"{v[0]}.png" for v in VIEWPORTS} or re.fullmatch(
            r"compare-[a-z0-9-]+-(desktop|mobile)\.png|built-change\.(desktop|mobile)\.png", name
        )  # the smoke's pictures, the design check's side-by-side ones (ADR-0039) and the built
        # page a small change is approved on (ADR-0087)
        if not known or not re.fullmatch(r"[A-Z]{1,3}-\d+[A-Z]?", story_id):
            raise HTTPException(404, name)
        path = shots_dir(slug, story_id) / name
        if not path.is_file():
            raise HTTPException(404, name)
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/factories/{slug}/inbox/read")
    def inbox_read(slug: str, body: dict[str, Any]) -> dict[str, Any]:
        ids = [str(i) for i in body.get("ids") or []][:500]
        hub.get(slug).ctx.store.mark_messages_read(ids)
        return {"read": ids}

    @app.post("/api/factories/{slug}/inbox/{message_id}/archive")
    def archive(slug: str, message_id: str) -> dict[str, Any]:
        hub.get(slug).ctx.store.archive_message(message_id)
        return {"message_id": message_id, "status": "archived"}

    # ---------------------------------------------------------------- meeting
    @app.post("/api/factories/{slug}/meeting")
    async def meeting(slug: str, body: MeetingBody) -> dict[str, Any]:
        from loompa.agents import MasterAgent

        rt = hub.get(slug)
        rt.ctx.index_memory()
        # Only fills the backlog: a sprint starts from a Sprint Meeting with the Product Owner's
        # proposal (ADR-0017). An unreviewed start is the CLI's (`loompa meeting --run`).
        return await MasterAgent(rt.ctx).meeting(body.goals)

    # ----------------------------------------------------------------- sprints
    @app.get("/api/factories/{slug}/sprints")
    def sprints(slug: str) -> list[dict[str, Any]]:
        ctx = hub.get(slug).ctx
        board = SprintBoard(ctx.store, slug)
        return [
            {
                **sp.model_dump(),
                "progress": board.progress(sp),
                # the list and the comparison chart need the totals only (10.8)
                "totals": sprint_report.measure(ctx.store, slug, sp, previous=False)["totals"]
                if sp.started_at
                else None,
            }
            for sp in board.sprints()
        ]

    @app.get("/api/factories/{slug}/sprints/{sprint_id}/report")
    def sprint_report_view(slug: str, sprint_id: str) -> dict[str, Any]:
        """A sprint's report (8.2) for the Sprints tab: the saved one once it ended (measured
        part and executive summary, the same as the file and `loompa sprint report`), measured
        as of now while it runs."""
        ctx = hub.get(slug).ctx
        sprint = SprintBoard(ctx.store, slug).get(sprint_id)
        if sprint is None:
            raise HTTPException(404, sprint_id)
        saved = sprint_report.load(ctx.factory.paths.reports, sprint_id)
        if saved is not None and sprint.closed_at:
            report, summary = saved, str(saved.pop("summary", "") or "")
        else:
            report, summary = sprint_report.measure(ctx.store, slug, sprint), ""
        return {
            **report,
            "summary": summary,
            "saved": saved is not None,
            "markdown": sprint_report.render_markdown(report, summary),
        }

    # ---------------------------------------------------------- factory health (8.3, 8.4)
    @app.get("/api/factory-health")
    def factory_health_list(status: str = "open", factory: str | None = None) -> dict[str, Any]:
        """The factory's own findings, from the hub: about Loompa, for every factory."""
        from loompa.factory_health import hub_book

        book = hub_book()
        return {
            "findings": book.findings(status=None if status == "all" else status, factory=factory),
            "scans": book.scans(factory)[:20],
        }

    @app.post("/api/factory-health/{signature}/resolve")
    def factory_health_resolve(signature: str, body: ResolveBody) -> dict[str, Any]:
        from loompa.factory_health import hub_book

        if not body.commit.strip() or not hub_book().resolve(signature, body.commit):
            raise HTTPException(404, "achado não encontrado ou commit vazio")
        return {"signature": signature, "status": "resolved"}

    @app.post("/api/factory-health/{signature}/reopen")
    def factory_health_reopen(signature: str) -> dict[str, Any]:
        from loompa.factory_health import hub_book

        if not hub_book().reopen(signature):
            raise HTTPException(404, "achado não encontrado")
        return {"signature": signature, "status": "open"}

    @app.get("/api/factory-health/defects")
    def factory_health_defects(which: str = "todo") -> dict[str, Any]:
        """Wonka's causes (ADR-0075): from stops, the founder's requests and recurring symptoms."""
        from loompa.factory_review import defects

        return {"defects": defects(which if which in ("todo", "done", "all") else "todo")}

    @app.get("/api/factory-health/symptoms")
    def factory_health_symptoms(which: str = "open") -> dict[str, Any]:
        """The scans' symptoms by stage; one a cause explains is shown under that cause."""
        from loompa.factory_health import hub_book
        from loompa.factory_review import symptoms

        return {
            "symptoms": symptoms("all" if which == "all" else "open"),
            "scans": hub_book().scans()[:20],
        }

    @app.post("/api/factory-health/{signature}/dismiss")
    def factory_health_dismiss(signature: str, body: dict[str, Any]) -> dict[str, Any]:
        """Not a defect after all (ADR-0075 §7): kept, so Wonka's precision can be measured."""
        from loompa.factory_health import hub_book

        why = str(body.get("why") or "").strip()
        if not why or not hub_book().dismiss(signature, why):
            raise HTTPException(404, "achado não encontrado ou motivo vazio")
        return {"signature": signature, "status": "dismissed"}

    # ------------------------------------------------- Wonka, one for every factory (ADR-0075)
    def wonka_view(factory: str | None) -> dict[str, Any]:
        """Wonka's budget, spend, queue, next readings and models. `factory`: the one whose
        engineering tier 1 Wonka falls back to, shown beside the hub's models."""
        from loompa.factory_review import overview

        out = overview()
        out["harness"] = hub.store.wonka_harness().model_dump() | {"available": False}
        if factory:
            with contextlib.suppress(HTTPException, Exception):
                # offered where the factory itself runs in the harness mode
                out["harness"]["available"] = bool(hub.get(factory).ctx.config.harness.enabled)
        if factory:
            with contextlib.suppress(HTTPException, Exception):
                ctx = hub.get(factory).ctx
                hub_models = {(m["provider"], m["model"]) for m in out["models"]}
                _, cands = ctx.router.candidates("wonka", task="wonka.review")
                out["fallback"] = [
                    {"provider": c.provider, "model": c.model}
                    for c in cands
                    if (c.provider, c.model) not in hub_models
                ]
        return out

    @app.get("/api/wonka")
    def wonka_overview(factory: str | None = None) -> dict[str, Any]:
        return wonka_view(factory)

    @app.put("/api/wonka/budget")
    def wonka_budget_put(body: dict[str, Any], factory: str | None = None) -> dict[str, Any]:
        try:
            usd = float(body["usd"]) if body.get("usd") is not None else None
            period = body.get("period")
            if usd is not None and usd < 0:
                raise ValueError("negativo")
            if period is not None and period not in ("weekly", "monthly"):
                raise ValueError("período")
        except (TypeError, ValueError):
            raise HTTPException(422, "Saldo em US$ (zero ou mais) e período semana ou mês.") from None
        hub.store.set_wonka_budget(usd=usd, period=period)
        return wonka_view(factory)

    @app.put("/api/wonka/models")
    def wonka_models_put(body: dict[str, Any], factory: str | None = None) -> dict[str, Any]:
        from loompa.config.schema import ModelCandidate

        picked = []
        for m in body.get("models") or []:
            provider = str((m or {}).get("provider") or "").strip()
            model = str((m or {}).get("model") or "").strip()
            if not provider or not model:
                raise HTTPException(422, "Cada modelo precisa de provedor e modelo.")
            extra = {
                k: str(m.get(k) or "")
                for k in ("reasoning_effort", "effort_mode", "route")
                if m.get(k)
            }
            try:
                picked.append(ModelCandidate(provider=provider, model=model, **extra))
            except ValueError:
                raise HTTPException(422, f"Esforço ou rota inválidos em {model}.") from None
        hub.store.set_wonka_models(picked[:6])
        return wonka_view(factory)

    @app.put("/api/wonka/harness")
    def wonka_harness_put(body: dict[str, Any], factory: str | None = None) -> dict[str, Any]:
        from loompa.harness.plans import PLANS

        plan = PLANS["claude_code"]
        model, effort = body.get("model"), body.get("effort")
        if model is not None and model not in plan.models:
            raise HTTPException(422, "Modelo do harness inválido.")
        if effort is not None and effort not in plan.efforts:
            raise HTTPException(422, "Esforço inválido.")
        enabled = body.get("enabled")
        hub.store.set_wonka_harness(
            enabled=bool(enabled) if enabled is not None else None, model=model, effort=effort
        )
        return wonka_view(factory)

    @app.post("/api/wonka/run-waiting")
    async def wonka_run_waiting() -> dict[str, Any]:
        """The queue now, past the budget, as "Rodar mesmo assim" does (ADR-0075 §5): beside
        the request, each factory's symptoms with its own context."""
        from loompa.factory_health import hub_book
        from loompa.factory_review import run_waiting

        waiting = len(hub_book().queued())
        if not waiting:
            raise HTTPException(409, "Não há sintomas esperando o saldo.")

        def open_ctx(slug: str) -> Any:
            return hub.get(slug).ctx

        task = asyncio.create_task(run_waiting(None, kind="extra", open_ctx=open_ctx))
        hub.background.add(task)
        task.add_done_callback(hub.background.discard)
        return {"started": True, "waiting": waiting}

    @app.post("/api/factories/{slug}/factory-health/scan")
    async def factory_health_scan(slug: str, body: ScanBody) -> dict[str, Any]:
        from loompa.factory_health import scan

        ctx = hub.get(slug).ctx
        sprint = SprintBoard(ctx.store, slug).get(body.sprint_id) if body.sprint_id else None
        if body.sprint_id and sprint is None:
            raise HTTPException(404, f"{body.sprint_id} não existe")
        result = await scan(ctx, sprint=sprint)
        return {
            "found": len(result.findings),
            "new": result.new,
            "back": result.back,
            "confirmed": result.confirmed,
            "vanished": result.vanished,
        }

    @app.get("/api/factories/{slug}/gates/demoted")
    def gates_demoted(slug: str) -> list[dict[str, Any]]:
        """The automatic checks that lost the right to refuse (ADR-0061), with their numbers."""
        from loompa import gates

        ctx = hub.get(slug).ctx
        return gates.demoted_rules(ctx.store, ctx.slug)

    @app.post("/api/factories/{slug}/gates/{gate}/{rule}/restore")
    def gates_restore(slug: str, gate: str, rule: str) -> dict[str, Any]:
        """The founder puts a demoted check back: it refuses again, counting from zero (ADR-0064)."""
        from loompa import gates

        if not gates.restore(hub.get(slug).ctx, gate, rule):
            raise HTTPException(404, "essa checagem não está rebaixada")
        return {"gate": gate, "rule": rule, "restored": True}

    @app.get("/api/factories/{slug}/product-findings")
    def product_findings(slug: str) -> list[dict[str, Any]]:
        """What the Kaizen loop caught in the product today (the founder's day), no repeats."""
        return _product_findings(hub.get(slug).ctx)

    # No `POST /sprints/start` (ADR-0017): the panel starts a sprint only from a Sprint Meeting,
    # after the Product Owner's proposal. `loompa sprint start` stays for the CLI and automation.

    # ---------------------------------------------------------- conversations
    def _chat(slug: str) -> tuple[FactoryRuntime, Any]:
        from loompa.agents import Conversations

        rt = hub.get(slug)
        return rt, Conversations(rt.ctx)

    def _rank_in_background(rt: FactoryRuntime) -> None:
        """The ranking a meeting's OK left owed. Owed in the store, not in this task: the
        engine's pass does it too, and one that died is retried (`MasterAgent.finish_rerank`)."""
        from loompa.agents.master import MasterAgent

        task = asyncio.create_task(MasterAgent(rt.ctx).finish_rerank())
        rt.background.add(task)
        task.add_done_callback(rt.background.discard)

    def _payload(conv: Conversation, **extra: Any) -> dict[str, Any]:
        from loompa.agents.brainstorm import CONSULTANTS

        out = {
            "conversation": conv.model_dump(mode="json"),
            "sprints": _sprint_context(hub.get(conv.factory).ctx),
            **extra,
        }
        if conv.kind == ConversationKind.BRAINSTORM:  # who the founder can ask for an opinion
            from loompa.conversations import commit_preview

            out["consultants"] = [{"role": c.role, "label": c.label} for c in CONSULTANTS.values()]
            # what saving writes, read from the draft by code (ADR-0079); inside the conversation
            # so every view that holds it shows the same list
            out["conversation"]["preview"] = commit_preview(conv.draft)
        return out

    @contextlib.contextmanager
    def _chat_errors():
        try:
            yield
        except ConversationNotFound as exc:
            raise HTTPException(404, str(exc)) from None
        except (ConversationError, SprintError) as exc:
            raise HTTPException(409, str(exc)) from None

    @app.get("/api/factories/{slug}/conversations")
    def list_conversations(slug: str, status: str | None = None) -> list[dict[str, Any]]:
        board = _board(hub.get(slug).ctx)
        wanted = ConversationStatus(status) if status else None
        return [_conversation_summary(c) for c in board.list(wanted)]

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/focus")
    def focus_conversation(slug: str, conversation_id: str, body: EpicFocusBody) -> dict[str, Any]:
        _, chats = _chat(slug)
        with _chat_errors():
            conv = chats.focus_epic(conversation_id, body.epic_id)
        return _payload(conv)

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/epic-choice")
    def epic_choice(slug: str, conversation_id: str, body: EpicChoiceBody) -> dict[str, Any]:
        """Before the first OK: the direction becomes a new epic, goes into an open one, or stays
        out of the portfolio (ADR-0071)."""
        _, chats = _chat(slug)
        with _chat_errors():
            conv = chats.choose_epic(
                conversation_id,
                body.choice,
                epic_id=body.epic_id,
                name=body.name,
                goal=body.goal,
                metric=body.metric,
            )
        return _payload(conv)

    @app.put("/api/factories/{slug}/stories/{story_id}/epic")
    def story_epic(slug: str, story_id: str, body: CardEpicBody) -> dict[str, Any]:
        """The founder moves a card to an epic, outside any, or back to undecided (ADR-0068 §3);
        the Product Owner writes it."""
        from loompa.agents import ProductOwnerAgent

        ctx = hub.get(slug).ctx
        try:
            ProductOwnerAgent(ctx).set_card_epic(
                story_id, body.epic_id, body.fit, "escolhido pelo fundador" if body.epic_id else ""
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        row = ctx.store.get_story(story_id) or {}
        return {k: row.get(k, "") for k in ("epic_id", "epic_fit", "epic_why")}

    @app.post("/api/factories/{slug}/conversations")
    async def open_conversation(slug: str, body: ChatOpenBody) -> dict[str, Any]:
        rt, chats = _chat(slug)
        if body.kind == ConversationKind.MEETING:
            # one Sprint Meeting at a time: the button resumes the open one, never a second
            # proposal of the Product Owner in parallel
            for conv in _board(rt.ctx).list(ConversationStatus.OPEN):
                if conv.kind == ConversationKind.MEETING:
                    rt.detached.discard(conv.id)
                    return _payload(conv, proposing=conv.id in rt.proposing)
        rt.ctx.index_memory()
        with _chat_errors():
            conv = chats.open(body.kind)
            if body.epic_id and body.kind == ConversationKind.BRAINSTORM:
                conv = chats.focus_epic(conv.id, body.epic_id)
        if conv.kind != ConversationKind.MEETING and not body.text.strip():
            # live 20/11: reopening the opening while the first OK's split ran waited on the
            # lock and showed an empty window; nothing to say, so read it as it stands
            rt.detached.discard(conv.id)
            return _payload(conv, proposing=rt.working(conv.id))
        turn = None
        failed = False
        async with rt.chat_lock(conv.id):
            with _chat_errors(), conversation_scope(conv.id):
                try:
                    if conv.kind == ConversationKind.MEETING:
                        await chats.brief(conv.id)  # the PM's product status, the PO's summary
                    if body.text.strip():
                        turn = await chats.say(conv.id, body.text)
                except Exception:
                    failed = True
                    if conv.id in rt.detached:
                        rt.detached.discard(conv.id)
                        chats.conversation_ready(conv.id, failed=True)
                    raise
        if conv.id in rt.detached:
            rt.detached.discard(conv.id)
            chats.conversation_ready(conv.id, failed=failed or (turn.failed if turn else False))
        conv = chats.board.require(conv.id, open_only=False)
        return _payload(conv, turn=turn and asdict(turn))

    @app.get("/api/factories/{slug}/conversations/{conversation_id}/live")
    def conversation_live(slug: str, conversation_id: str) -> dict[str, Any]:
        """The conversation's model call in flight and the ones it finished (never stored): the
        window's collapsible card shows the thinking and steps of the turn as they happen."""
        ctx = hub.get(slug).ctx
        key = f"conv:{conversation_id}"
        return {"call": ctx.live_calls.get(key), "done": ctx.live_done.get(key, [])}

    @app.get("/api/factories/{slug}/conversations/{conversation_id}/cost")
    def conversation_cost(slug: str, conversation_id: str) -> dict[str, Any]:
        """What the meeting or brainstorm has spent so far: the modal's corner polls it."""
        return hub.get(slug).ctx.store.conversation_cost(conversation_id)

    @app.get("/api/factories/{slug}/conversations/{conversation_id}")
    def get_conversation(slug: str, conversation_id: str) -> dict[str, Any]:
        """Reading a meeting means its window is open again: a proposal still running ends in
        that window, not in a note (`proposing` tells it to wait and read again)."""
        rt, chats = _chat(slug)
        rt.detached.discard(conversation_id)
        with _chat_errors():
            return _payload(
                chats.board.require(conversation_id, open_only=False),
                proposing=rt.working(conversation_id),
            )

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/messages")
    async def say(slug: str, conversation_id: str, body: ChatSayBody) -> dict[str, Any]:
        rt, chats = _chat(slug)
        turn = None
        failed = False
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                try:
                    turn = await chats.say(conversation_id, body.text)
                except Exception:
                    failed = True
                    if conversation_id in rt.detached:
                        rt.detached.discard(conversation_id)
                        chats.conversation_ready(conversation_id, failed=True)
                    raise
        if conversation_id in rt.detached:
            rt.detached.discard(conversation_id)
            chats.conversation_ready(conversation_id, failed=failed or turn.failed)
        conv = chats.board.require(conversation_id, open_only=False)
        return _payload(conv, turn=asdict(turn))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/mode")
    async def meeting_mode(slug: str, conversation_id: str, body: ModeBody) -> dict[str, Any]:
        """With a sprint running: adjust it, or pre-assemble the next one (ADR-0018)."""
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                return _payload(chats.choose(conversation_id, body.mode))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/propose")
    async def propose_sprint(slug: str, conversation_id: str) -> dict[str, Any]:
        """The Product Owner's sprint proposal; "Começar Sprint" waits for one (ADR-0017)."""
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                rt.proposing.add(conversation_id)
                task = asyncio.ensure_future(chats.propose(conversation_id))
                rt.proposals[conversation_id] = task
                try:
                    turn = await task
                except asyncio.CancelledError:
                    if not task.cancelled():
                        raise  # this request was cancelled, not the proposal
                    raise HTTPException(409, "a reunião foi descartada") from None
                except Exception:
                    if conversation_id in rt.detached:  # closed while it worked: say it failed
                        rt.detached.discard(conversation_id)
                        chats.conversation_ready(conversation_id, failed=True)
                    raise
                finally:
                    rt.proposing.discard(conversation_id)
                    rt.proposals.pop(conversation_id, None)
                if conversation_id in rt.detached:  # closed while it worked: say it is done
                    rt.detached.discard(conversation_id)
                    chats.conversation_ready(conversation_id, failed=turn.failed)
                return _payload(chats.board.require(conversation_id), turn=asdict(turn))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/detach")
    async def detach_conversation(slug: str, conversation_id: str) -> dict[str, Any]:
        """The founder closed the meeting or brainstorm while an agent works: no lock;
        when it ends, an inbox note says so and reopens the conversation."""
        rt = hub.get(slug)
        rt.detached.add(conversation_id)
        return {"ok": True}

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/consult")
    async def consult_role(slug: str, conversation_id: str, body: ConsultBody) -> dict[str, Any]:
        """A brainstorm: the founder asks a role for its preliminary opinion (ADR-0020)."""
        rt, chats = _chat(slug)
        turn = None
        failed = False
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                try:
                    turn = await chats.consult(conversation_id, body.role, body.question)
                except Exception:
                    failed = True
                    if conversation_id in rt.detached:
                        rt.detached.discard(conversation_id)
                        chats.conversation_ready(conversation_id, failed=True)
                    raise
        if conversation_id in rt.detached:
            rt.detached.discard(conversation_id)
            chats.conversation_ready(conversation_id, failed=failed or turn.failed)
        return _payload(chats.board.require(conversation_id), turn=asdict(turn))

    async def _meeting_step(slug: str, conversation_id: str, step: Any) -> dict[str, Any]:
        """A meeting step that calls a model, with the same lock and closed-window note as a
        message: `step(chats)` returns its turn."""
        rt, chats = _chat(slug)
        turn = None
        failed = False
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                try:
                    turn = await step(chats)
                except Exception:
                    failed = True
                    if conversation_id in rt.detached:
                        rt.detached.discard(conversation_id)
                        chats.conversation_ready(conversation_id, failed=True)
                    raise
        if conversation_id in rt.detached:
            rt.detached.discard(conversation_id)
            chats.conversation_ready(conversation_id, failed=failed or turn.failed)
        return _payload(chats.board.require(conversation_id), turn=asdict(turn))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/pm")
    async def call_pm(slug: str, conversation_id: str, body: CallPmBody) -> dict[str, Any]:
        """A Sprint Meeting: the founder calls the Product Manager in for a new idea (ADR-0062)."""
        return await _meeting_step(
            slug, conversation_id, lambda chats: chats.call_pm(conversation_id, body.idea)
        )

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/pm/decide")
    async def pm_decide(slug: str, conversation_id: str, body: PmDecideBody) -> dict[str, Any]:
        """The founder ends the Product Manager's part: the idea is discarded, or sent to the
        Product Owner, which files what it admits; then the Product Owner takes the meeting back."""
        return await _meeting_step(
            slug, conversation_id, lambda chats: chats.pm_decide(conversation_id, send=body.send)
        )

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/discover")
    async def discover_product(slug: str, conversation_id: str) -> dict[str, Any]:
        """A commercial product's discovery in the brainstorm (plan 16.2)."""
        rt, chats = _chat(slug)
        turn = None
        failed = False
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                try:
                    turn = await chats.discover(conversation_id)
                except Exception:
                    failed = True
                    if conversation_id in rt.detached:
                        rt.detached.discard(conversation_id)
                        chats.conversation_ready(conversation_id, failed=True)
                    raise
        if conversation_id in rt.detached:
            rt.detached.discard(conversation_id)
            chats.conversation_ready(conversation_id, failed=failed or turn.failed)
        return _payload(chats.board.require(conversation_id), turn=asdict(turn))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/approve")
    async def approve_direction(
        slug: str, conversation_id: str, body: ApproveBody | None = None
    ) -> dict[str, Any]:
        """A brainstorm's first OK: the Product Owner proposes the cards (ADR-0020). `force`
        goes on over the questions still open (ADR-0079)."""
        rt, chats = _chat(slug)
        turn = None
        failed = False
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                try:
                    turn = await chats.approve(
                        conversation_id, force=bool(body and body.force)
                    )
                except Exception:
                    failed = True
                    if conversation_id in rt.detached:
                        rt.detached.discard(conversation_id)
                        chats.conversation_ready(conversation_id, failed=True)
                    raise
        if conversation_id in rt.detached:
            rt.detached.discard(conversation_id)
            chats.conversation_ready(conversation_id, failed=failed or turn.failed)
        # a rumo of epics only ends at the first OK (ADR-0072): read it closed too
        conv = chats.board.require(conversation_id, open_only=False)
        return _payload(conv, turn=asdict(turn))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/reopen")
    async def reopen_direction(slug: str, conversation_id: str) -> dict[str, Any]:
        """Back from the Product Owner's split to the brainstorm."""
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                return _payload(chats.reopen(conversation_id))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/draft")
    async def edit_draft(slug: str, conversation_id: str, body: DraftBody) -> dict[str, Any]:
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                report = chats.edit(conversation_id, body.ops, split=body.split)
                return _payload(chats.board.require(conversation_id), report=asdict(report))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/commit")
    async def commit_conversation(
        slug: str, conversation_id: str, body: CommitBody
    ) -> dict[str, Any]:
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                # taking out, restarting or cancelling a story that may be executing stops that
                # story first, and only it: the whole engine stopped cancelled the other stories'
                # calls in flight (SP-044, SF-065B). A paused line keeps its pause
                sched = rt.scheduler
                moving = chats.work_in_flight(conversation_id)
                stopping = bool(moving) and sched is not None and hub.engine_running(slug)
                if stopping:
                    await sched.stop_stories(moving)
                try:
                    result = await chats.commit(
                        conversation_id,
                        start_sprint=body.start_sprint,
                        plan_next=body.plan_next,
                        goal=body.goal,
                        force=body.force,
                        rank_later=True,  # the founder's OK returns; the ranking follows
                    )
                finally:
                    if stopping:
                        sched.release(moving)
                conv = chats.board.require(conversation_id, open_only=False)
        # `--no-engine` means the panel runs no stories: the sprint starts and waits for an engine
        # (a `loompa run`, or the panel's own start button), it does not start one by itself
        if body.start_sprint and body.run and hub.run_engine:
            await hub.start_engine(slug)
        _rank_in_background(rt)
        return _payload(conv, result=result.as_dict())

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/doc_edits/{edit_id}/apply")
    async def apply_doc_edit(slug: str, conversation_id: str, edit_id: str) -> dict[str, Any]:
        """Aplicar: the direction document changes now, with its own commit (ADR-0080)."""
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                return _payload(await chats.apply_doc_edit(conversation_id, edit_id))

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/doc_edits/{edit_id}/discard")
    async def discard_doc_edit(slug: str, conversation_id: str, edit_id: str) -> dict[str, Any]:
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                return _payload(chats.discard_doc_edit(conversation_id, edit_id))

    @app.post(
        "/api/factories/{slug}/conversations/{conversation_id}/doc_edits/{edit_id}/impact/{pid}"
    )
    async def answer_doc_impact(
        slug: str, conversation_id: str, edit_id: str, pid: str, body: ImpactBody
    ) -> dict[str, Any]:
        rt, chats = _chat(slug)
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                conv, done = chats.answer_impact(
                    conversation_id, edit_id, pid, accept=body.accept
                )
                return _payload(conv, done=done)

    @app.post("/api/factories/{slug}/conversations/{conversation_id}/discard")
    async def discard_conversation(slug: str, conversation_id: str) -> dict[str, Any]:
        """Always available: a proposal still running is cancelled first (it only ever wrote to
        this meeting's draft), so the founder can drop the meeting and start over."""
        rt, chats = _chat(slug)
        rt.detached.discard(conversation_id)
        task = rt.proposals.get(conversation_id)
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
        async with rt.chat_lock(conversation_id):
            with _chat_errors():
                return _payload(chats.discard(conversation_id))

    @app.post("/api/factories/{slug}/transcribe")
    async def transcribe(slug: str, audio: UploadFile = File(...)) -> dict[str, Any]:
        """Local voice dictation for the morning meeting (requires the `voice` extra)."""
        try:
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]
        except ImportError:
            raise HTTPException(
                501, "ditado por voz requer `pip install loompa-core[voice]`"
            ) from None
        import tempfile

        data = await audio.read()
        with tempfile.NamedTemporaryFile(
            suffix=Path(audio.filename or "a.webm").suffix, delete=False
        ) as fh:
            fh.write(data)
            path = fh.name
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _ = await asyncio.to_thread(
            model.transcribe, path, language=hub.get(slug).ctx.config.factory.language[:2]
        )
        return {"text": " ".join(s.text.strip() for s in segments)}

    @app.post("/api/factories/{slug}/report")
    def report(slug: str) -> dict[str, Any]:
        from loompa.agents import MasterAgent

        msg = MasterAgent(hub.get(slug).ctx).end_of_day_report()
        return msg.model_dump(mode="json")

    # --------------------------------------------------------------- settings
    @app.get("/api/factories/{slug}/settings")
    def settings(slug: str) -> dict[str, Any]:
        from loompa.config.settings import describe_settings

        ctx = hub.get(slug).ctx
        return describe_settings(ctx.config, ctx.secrets)

    @app.put("/api/factories/{slug}/settings")
    def update_settings(slug: str, patch: SettingsPatch) -> dict[str, Any]:
        from loompa.config import SecretInConfigError
        from loompa.config.settings import apply_settings, describe_settings

        rt = hub.get(slug)
        ctx = rt.ctx
        try:
            notes = apply_settings(ctx.root, ctx.config, patch)
            rt.factory.save()
        except (ValueError, SecretInConfigError) as exc:
            raise HTTPException(400, str(exc)) from None
        ctx.reload_secrets()  # new keys/base URLs apply on the next LLM call, no restart
        ctx.emit("settings.updated", changes=notes)
        return {"changes": notes, "settings": describe_settings(ctx.config, ctx.secrets)}

    @app.put("/api/factories/{slug}/settings/all-factories")
    def update_settings_everywhere(slug: str, patch: SettingsPatch) -> dict[str, Any]:
        """The models tab's "save for every factory" (Founder, 06/11): the same patch on each
        factory of the hub, this one first. A factory that refuses it (a provider it does not
        have) is named and left as it was; the others are saved."""
        from loompa.config import SecretInConfigError
        from loompa.config.settings import apply_settings, describe_settings

        if patch.providers or patch.tools:
            raise HTTPException(400, "Só modelos e papéis valem para todas as fábricas.")
        slugs = [
            slug,
            *(
                r.slug
                for r in hub.store.load().factories
                if r.slug != slug and (r.path / ".loompa" / "config.yaml").is_file()
            ),
        ]
        applied, failed = [], {}
        for each in slugs:
            try:
                rt = hub.get(each)
            except Exception:  # noqa: BLE001 - a factory whose folder is gone is skipped
                failed[each] = "não consegui abrir esta fábrica"
                continue
            try:
                notes = apply_settings(rt.ctx.root, rt.ctx.config, patch)
                rt.factory.save()
            except (ValueError, SecretInConfigError) as exc:
                failed[each] = str(exc)
                continue
            rt.ctx.emit("settings.updated", changes=notes)
            applied.append(each)
        if slug in failed:
            raise HTTPException(400, failed[slug])
        ctx = hub.get(slug).ctx
        return {
            "applied": applied,
            "failed": failed,
            "settings": describe_settings(ctx.config, ctx.secrets),
        }

    @app.post("/api/factories/{slug}/settings/providers/{name}/test")
    async def test_provider(slug: str, name: str, body: ProbeBody | None = None) -> dict[str, Any]:
        from loompa.llm import probe_provider, probe_tavily
        from loompa.llm.probe import probe_artificial_analysis

        ctx = hub.get(slug).ctx
        ctx.reload_secrets()
        if name == "tavily":
            r = await probe_tavily(ctx.config.tools.tavily, secrets=ctx.secrets)
        elif name == "artificial_analysis":
            r = await probe_artificial_analysis(
                ctx.config.tools.artificial_analysis, secrets=ctx.secrets
            )
        else:
            r = await probe_provider(
                ctx.config, name, secrets=ctx.secrets, model=body.model if body else None
            )
        from loompa.key_status import record_test

        record_test(name, r.as_dict())  # shown under the key until the next test or call
        return r.as_dict()

    @app.get("/api/factories/{slug}/settings/keys/status")
    def key_status(slug: str) -> dict[str, Any]:
        """Each key's latest sign of life: its last test, or this factory's last call through
        it, answered or refused, whichever is newer (Founder, 06/11)."""
        from loompa.key_status import status

        ctx = hub.get(slug).ctx
        names = [*ctx.config.providers, "tavily", "artificial_analysis"]
        return status(ctx.store, ctx.slug, names)

    def _openrouter_ready(ctx: EngineContext) -> bool:
        """The catalogue, the ranking and the guided picker are OpenRouter features: without its
        key there is no list to read, so the screen offers manual ids instead."""
        cfg = ctx.config.providers.get("openrouter")
        if cfg is None or not cfg.api_key_env:
            return False
        return bool(ctx.secrets.status(cfg.api_key_env).get("configured"))

    NO_OPENROUTER = (
        "A lista de modelos e a sugestão inteligente vêm da OpenRouter. Configure a chave da "
        "OpenRouter na aba Provedores para liberar o catálogo completo e a recomendação automática."
    )

    @app.get("/api/factories/{slug}/models/catalog")
    def get_models_catalog(slug: str) -> dict[str, Any]:
        from loompa.llm.catalog import Policy
        from loompa.models_sync import house_for, plan, proposal_to_dict

        rt = hub.get(slug)
        ctx = rt.ctx
        empty = {"clusters": {}, "all_models": [], "summary": {}, "openrouter": False}
        if not _openrouter_ready(ctx):
            return {**empty, "error": NO_OPENROUTER}
        policy = Policy(
            tier1_ceiling=ctx.config.models.tier1_ceiling,
            tier2_floor=ctx.config.models.tier2_floor,
        )
        try:
            proposal = plan(
                ctx.config,
                policy,
                force_refresh=False,
                house=house_for(ctx.store, ctx.slug, ctx.config),
            )
            out = {**proposal_to_dict(proposal), "openrouter": True}
        except Exception as exc:
            return {**empty, "openrouter": True, "error": str(exc)}
        # every row names the providers with a key that serve it, one button each, like the
        # suggestions (Founder, 10/11: "Escolher" set every pick to OpenRouter)
        from loompa.llm.aa_rank import provider_routes

        routes_of = provider_routes(ctx.config, ctx.secrets)
        for row in out.get("all_models") or []:
            row["routes"] = routes_of(row.get("id"))
        return out

    @app.get("/api/factories/{slug}/models/available")
    async def get_models_available(slug: str, refresh: bool = False) -> dict[str, Any]:
        """Plan 9.1: what each key of the factory can call. Cached unless the founder refreshes."""
        from loompa.llm.available import available, byok_checks, cached

        ctx = hub.get(slug).ctx
        if refresh and _openrouter_ready(ctx):
            # the OpenRouter list the model picker reads is renewed with it (Founder, 04/10)
            from loompa.llm.catalog import fetch_catalog

            try:
                await asyncio.to_thread(fetch_catalog, ctx.config, force_refresh=True)
            except Exception:  # noqa: BLE001 - the providers' own lists still answer
                pass
        results = (
            await available(ctx.config, ctx.secrets) if refresh else cached(ctx.config, ctx.secrets)
        )
        return {
            "providers": [
                {k: v for k, v in r.as_dict().items() if k != "base_url"} for r in results
            ],
            "byok": [c.__dict__ for c in byok_checks(ctx.config, results)],
        }

    @app.get("/api/factories/{slug}/models/aa")
    def get_models_aa(slug: str) -> dict[str, Any]:
        """Plan 9.4 (revised 04/10): the suggestion from Artificial Analysis alone, from the
        weekly cache. The factory's work mix weighs the single cluster; the house record and an
        OpenRouter id are shown next to each pick (help to fill a slot, never a filter)."""
        from loompa.llm import aa_rank
        from loompa.models_sync import house_roles_for

        ctx = hub.get(slug).ctx
        house = house_roles_for(ctx.store, ctx.slug, ctx.config)  # every factory of the hub
        tool = ctx.config.tools.artificial_analysis
        result = aa_rank.suggest(
            ctx.config,
            mix=aa_rank.work_mix(ctx.store, ctx.slug, ctx.config),
            house=house,
            usage=aa_rank.token_costs(ctx.store, ctx.slug),
            hub=True,
            prev=aa_rank.last_order(ctx.store),
            secrets=ctx.secrets,
        )
        aa_rank.keep_order(ctx.store, result)
        result.pop("table", None)  # per-model numbers go with the catalogue (`/models/catalog`)
        return {
            **result,
            "key": bool(ctx.secrets.get(tool.api_key_env)),
            "stale": aa_rank.stale(),
        }

    @app.get("/api/factories/{slug}/models/trial")
    def get_models_trial(slug: str, cluster: str | None = None) -> dict[str, Any]:
        """ADR-0066: the trial slot as it stands (model, share, budget, spend), or the model
        that would be proposed when none runs."""
        from loompa.llm import trial

        return trial.status(hub.get(slug).ctx, cluster=cluster)

    @app.put("/api/factories/{slug}/models/trial")
    def put_models_trial(slug: str, body: dict[str, Any]) -> dict[str, Any]:
        """Start the proposed trial (`start`), or change the running one's share and budget."""
        from loompa.llm import trial

        ctx = hub.get(slug).ctx
        cluster = body.get("cluster")
        try:
            trial.configure(
                ctx,
                cluster=cluster,
                start=bool(body.get("start")),
                every=body.get("every"),
                budget_usd=body.get("budget_usd"),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return trial.status(ctx, cluster=cluster)

    @app.delete("/api/factories/{slug}/models/trial")
    def delete_models_trial(slug: str, cluster: str | None = None) -> dict[str, Any]:
        """End the trial now (the founder's call): nothing more goes to its model."""
        from loompa.llm import trial

        ctx = hub.get(slug).ctx
        trial.stop(ctx, cluster=cluster)
        return trial.status(ctx, cluster=cluster)

    @app.post("/api/factories/{slug}/models/aa/refresh")
    async def refresh_models_aa(slug: str) -> dict[str, Any]:
        from loompa.llm import aa_rank

        ctx = hub.get(slug).ctx
        ctx.reload_secrets()
        tool = ctx.config.tools.artificial_analysis
        key = ctx.secrets.get(tool.api_key_env)
        if not key:
            raise HTTPException(
                400, "Configure a chave da Artificial Analysis em Provedores e chaves."
            )
        try:
            await aa_rank.refresh(key, tool.base_url)
        except Exception as exc:  # noqa: BLE001
            import httpx

            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                raise HTTPException(
                    429,
                    "Limite diário da Artificial Analysis atingido (100 consultas/dia no plano gratuito). Tente de novo mais tarde.",
                ) from None
            raise HTTPException(
                502, "Não consegui consultar a Artificial Analysis agora. Tente de novo mais tarde."
            ) from None
        from loompa.llm import task_cost

        task_cost.hub_stats(fresh=True)  # the founder's button takes a new weekly snapshot too
        return get_models_aa(slug)

    @app.post("/api/factories/{slug}/models/preview-sync")
    def preview_models_sync(slug: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        from loompa.llm.catalog import CatalogError, Policy
        from loompa.models_sync import house_for, plan, proposal_to_dict

        rt = hub.get(slug)
        ctx = rt.ctx
        ceiling = (
            float(body["tier1_ceiling"])
            if body and body.get("tier1_ceiling") is not None
            else ctx.config.models.tier1_ceiling
        )
        floor = (
            float(body["tier2_floor"])
            if body and body.get("tier2_floor") is not None
            else ctx.config.models.tier2_floor
        )
        force = bool(body and body.get("force_refresh"))
        if not _openrouter_ready(ctx):
            raise HTTPException(400, NO_OPENROUTER)
        try:
            proposal = plan(
                ctx.config,
                Policy(tier1_ceiling=ceiling, tier2_floor=floor),
                force_refresh=force,
                house=house_for(ctx.store, ctx.slug, ctx.config),
            )
        except CatalogError as exc:
            raise HTTPException(400, str(exc)) from None
        except Exception as exc:
            raise HTTPException(500, f"Erro ao consultar catálogo da OpenRouter: {exc}") from None
        warnings: list[str] = []
        if force:
            warnings = _watch_prices(ctx)
        return {**proposal_to_dict(proposal), "price_warnings": warnings}

    def _watch_prices(ctx: EngineContext) -> list[str]:
        """A freshly read catalogue is the moment to notice a model in use got more expensive.
        Never lets a notice break the refresh the founder asked for."""
        from loompa.llm.catalog import fetch_catalog
        from loompa.models_sync import ModelWatch

        try:
            return ModelWatch(ctx).check_prices(fetch_catalog(ctx.config, force_refresh=False))
        except Exception:  # noqa: BLE001
            log.exception("could not compare model prices after a catalogue refresh")
            return []

    @app.post("/api/factories/{slug}/models/test")
    async def test_model(slug: str, body: dict[str, Any]) -> dict[str, Any]:
        """One minimal call on one cell of the matrix: says whether that model really answers on
        that provider, which is the only way to catch a typo before a story hits it."""
        from loompa.llm import probe_provider
        from loompa.models_sync import ModelWatch

        ctx = hub.get(slug).ctx
        ctx.reload_secrets()
        provider = str(body.get("provider") or "").strip()
        model = str(body.get("model") or "").strip()
        if not provider or not model:
            raise HTTPException(400, "informe o provedor e o modelo a testar")
        r = await probe_provider(ctx.config, provider, secrets=ctx.secrets, model=model)
        if r.ok:
            ModelWatch(ctx).forget(provider, model)
        return r.as_dict()

    @app.post("/api/factories/{slug}/models/apply-sync")
    def apply_models_sync(slug: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        from loompa.config.settings import describe_settings
        from loompa.llm.catalog import CatalogError, Policy, apply_proposal
        from loompa.models_sync import ModelSync, house_for, plan

        rt = hub.get(slug)
        ctx = rt.ctx
        sync = ModelSync(ctx)
        to_inbox = bool(body and body.get("to_inbox"))
        ceiling = (
            float(body["tier1_ceiling"])
            if body and body.get("tier1_ceiling") is not None
            else ctx.config.models.tier1_ceiling
        )
        floor = (
            float(body["tier2_floor"])
            if body and body.get("tier2_floor") is not None
            else ctx.config.models.tier2_floor
        )
        force = bool(body and body.get("force_refresh"))
        if not _openrouter_ready(ctx):
            raise HTTPException(400, NO_OPENROUTER)

        try:
            proposal = plan(
                ctx.config,
                Policy(tier1_ceiling=ceiling, tier2_floor=floor),
                force_refresh=force,
                house=house_for(ctx.store, ctx.slug, ctx.config),
            )
        except CatalogError as exc:
            raise HTTPException(400, str(exc)) from None

        if to_inbox:
            msg = sync.propose(proposal)
            if msg is None:
                return {
                    "applied": False,
                    "to_inbox": True,
                    "message": "Nenhuma alteração necessária.",
                }
            return {"applied": False, "to_inbox": True, "message_id": msg.id}

        if sync.busy():
            raise HTTPException(
                400,
                "Há trabalho ou sprint em andamento. As trocas de modelos devem ser propostas via Inbox ou aguardar o fim das histórias.",
            )

        if not apply_proposal(ctx.config, proposal):
            raise HTTPException(
                400,
                "A configuração dos modelos mudou antes da aplicação. Tente novamente.",
            )

        if body and body.get("tier1_ceiling") is not None:
            ctx.config.models.tier1_ceiling = ceiling
        if body and body.get("tier2_floor") is not None:
            ctx.config.models.tier2_floor = floor

        rt.factory.save()
        ctx.emit("models.sync.applied", added=proposal.added)
        return {
            "applied": True,
            "to_inbox": False,
            "added": proposal.added,
            "removed": proposal.removed,
            "pricing": proposal.pricing,
            "settings": describe_settings(ctx.config, ctx.secrets),
        }

    # ---------------------------------------------------------------- finance
    @app.get("/api/factories/{slug}/finance")
    def finance(slug: str) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        return {
            "daily": ctx.tracker.daily_report(),
            "period": {
                "name": ctx.config.budget.period,
                "totals": ctx.store.usage_totals(slug, since_iso=_period_start(ctx)),
                "by_origin": ctx.tracker.by_origin(since_iso=_period_start(ctx)),
                "by_model": ctx.store.usage_by("model", slug, _period_start(ctx)),
                "by_agent": ctx.store.usage_by("agent", slug, _period_start(ctx)),
                "by_role": ctx.store.usage_by("role", slug, _period_start(ctx)),
            },
            # what the period cost per call through an API, apart from each plan's share of its
            # month (ADR-0088)
            "split": cost_split.split(
                ctx.store.usage_window(slug, _period_start(ctx), datetime.now(UTC).isoformat()),
                ctx.config,
            ),
            "by_tool": ctx.store.tool_output_by(slug, _period_start(ctx))[:10],
            "by_day": ctx.store.usage_by_day(
                slug, (datetime.now(UTC) - timedelta(days=29)).strftime("%Y-%m-%d")
            ),
            "suggestions": ctx.tracker.suggestions(),
            # the hosting bill of a published product, read at each upkeep (ADR-0044 §7)
            "hosting": Publisher(ctx).hosting(),
        }

    @app.get("/api/factories/{slug}/agents/{name}")
    def agent(slug: str, name: str) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        row = next((a for a in ctx.store.list_agents() if a["name"] == name), None) or {
            "name": name,
            "role": "",
            "state": "IDLE",
            "story_id": None,
            "model": "",
            "detail": "",
        }
        usage_rows = [
            r for r in ctx.store.usage_by("agent", slug, today_start_iso()) if r["key"] == name
        ]
        period_rows = [
            r for r in ctx.store.usage_by("agent", slug, _period_start(ctx)) if r["key"] == name
        ]
        story = ctx.store.get_story(row["story_id"]) if row.get("story_id") else None
        role = row.get("role") or next((r for n, r in DEFAULT_AGENTS if n == name), "")
        cluster = ctx.config.models.cluster_for_role(role)
        cluster_matrix = ctx.config.models.matrix.get(cluster, {})
        tier = ctx.config.models.tier_for(role)  # unknown roles map to tier2 like any new role
        return {
            **row,
            "role": role,
            "cluster": cluster,
            "matrix": {
                t: [c.model_dump() for c in cluster_matrix.get(t, [])]
                for t in ("tier1", "tier2", "tier3")
            },
            "tier": tier,
            "tiers": list(ctx.config.models.tiers),
            "candidates": [
                c.model_dump()
                for c in (cluster_matrix.get(tier) or ctx.config.models.tiers.get(tier, []))
            ],
            "today": usage_rows[0] if usage_rows else None,
            "period": period_rows[0] if period_rows else None,
            "story": _story_card(story) if story else None,
            "worktree": story.get("worktree") if story else None,
        }

    @app.get("/api/factories/{slug}/kaizen")
    def kaizen(slug: str) -> list[dict[str, Any]]:
        return hub.get(slug).ctx.store.list_learnings()

    @app.get("/api/factories/{slug}/memory/search")
    def memory_search(slug: str, q: str, k: int = 5) -> list[dict[str, Any]]:
        ctx = hub.get(slug).ctx
        return [
            {
                "doc_id": h.chunk.doc_id,
                "kind": h.chunk.kind,
                "title": h.chunk.title,
                "score": h.score,
                "text": h.chunk.text[:600],
            }
            for h in ctx.memory.search(q, top_k=k)
        ]

    @app.get("/api/factories/{slug}/wonka/activity")
    def wonka_activity(slug: str) -> dict[str, Any]:
        """What Wonka is doing now, for the bar under the header: readings started and not yet
        finished, and the ones that failed or finished lately (the bar keeps them until closed)."""
        from loompa.wonka_activity import activity_of

        return activity_of(hub.get(slug).ctx.store, slug)

    @app.get("/api/factories/{slug}/wonka/activity/{event_id}")
    def wonka_details(slug: str, event_id: int) -> dict[str, Any]:
        """One reading or session of the bar, opened: its input, steps and conclusions."""
        from loompa.wonka_activity import details

        out = details(hub.get(slug).ctx.store, slug, event_id)
        if out is None:
            raise HTTPException(404, "Revisão não encontrada.")
        return out

    @app.get("/api/factories/{slug}/events")
    def events(slug: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        return hub.get(slug).ctx.store.events_since(after, limit=limit, factory=slug)

    # ----------------------------------------------------------------- vault (ADR-0050)
    @app.get("/api/factories/{slug}/vault/folders")
    def vault_folders(slug: str) -> list[dict[str, Any]]:
        from loompa.vault import Vault

        ctx = hub.get(slug).ctx
        return Vault(ctx).list_folders()

    @app.get("/api/factories/{slug}/vault/documents")
    def vault_documents(slug: str, folder: str | None = None) -> list[dict[str, Any]]:
        from loompa.vault import Vault

        ctx = hub.get(slug).ctx
        return Vault(ctx).list_documents(folder=folder if folder != "all" else None)

    @app.get("/api/factories/{slug}/vault/document")
    def vault_document(slug: str, id: str) -> dict[str, Any]:
        from loompa.vault import Vault

        ctx = hub.get(slug).ctx
        try:
            return Vault(ctx).read_document(id)
        except FileNotFoundError:
            raise HTTPException(404, f"documento {id} não encontrado") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/factories/{slug}/vault/history")
    def vault_history(slug: str, id: str) -> list[dict[str, Any]]:
        """A direction document's versions, from git, newest first (ADR-0080 §6)."""
        from loompa.product_docs import history
        from loompa.vault import direction_of

        if direction_of(id) is None:
            raise HTTPException(400, "Só os documentos de direção têm histórico aqui.")
        return history(hub.get(slug).ctx.root, f".loompa/{id}")

    @app.get("/api/factories/{slug}/vault/version")
    def vault_version(slug: str, id: str, sha: str) -> dict[str, Any]:
        """One version of a direction document and what it changed from the one before."""
        import difflib

        from loompa.product_docs import at_version, history
        from loompa.vault import direction_of

        if direction_of(id) is None:
            raise HTTPException(400, "Só os documentos de direção têm histórico aqui.")
        root, rel = hub.get(slug).ctx.root, f".loompa/{id}"
        text = at_version(root, rel, sha)
        if text is None:
            raise HTTPException(404, "Versão não encontrada.")
        shas = [h["sha"] for h in history(root, rel, limit=200)]
        prev = shas[shas.index(sha) + 1] if sha in shas and shas.index(sha) + 1 < len(shas) else ""
        before = (at_version(root, rel, prev) or "") if prev else ""
        diff = "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True), text.splitlines(keepends=True), n=2
            )
        )
        return {"sha": sha, "text": text, "diff": diff, "previous": prev}

    @app.post("/api/factories/{slug}/vault/propose")
    async def vault_propose(slug: str, body: VaultEditBody) -> dict[str, Any]:
        """Editar or Restaurar in the vault (ADR-0080 §4.6, §6): the change goes through the same
        path as a conversation's, a proposed edit the founder applies, in a documents chat."""
        from loompa import doc_edits
        from loompa.product_docs import at_version, read, whole_edit
        from loompa.vault import direction_of

        doc = direction_of(body.id)
        if doc is None:
            raise HTTPException(400, "Só os documentos de direção mudam por aqui.")
        rt, chats = _chat(slug)
        ctx = hub.get(slug).ctx
        current = read(ctx.factory.paths.loompa, doc)
        if body.sha:
            target = at_version(ctx.root, f".loompa/{body.id}", body.sha)
            if target is None:
                raise HTTPException(404, "Versão não encontrada.")
            why = body.why or f"restaurar a versão {body.sha}"
        else:
            target, why = body.text, body.why or "edição no cofre"
        sections = [
            {"heading": e["heading"], "remove": True}
            if not e["after"]
            else {"heading": e["heading"], "after": e["after"]}
            for e in whole_edit(current, target)
        ]
        if not sections:
            raise HTTPException(409, "Nada muda em relação ao texto atual.")
        with _chat_errors():
            conv = chats.open(ConversationKind.DOCS, title=f"Edição: {body.id}")
            async with rt.chat_lock(conv.id):
                changes, ignored = doc_edits.propose(
                    ctx, conv.draft, [{"doc": doc, "sections": sections, "why": why}], conv.id
                )
                chats.board.save(conv)
        if not changes:
            raise HTTPException(409, "; ".join(ignored) or "Nada a mudar.")
        return _payload(conv)

    @app.get("/api/factories/{slug}/vault/search")
    def vault_search(
        slug: str, q: str = "", mode: str = "name", folder: str | None = None
    ) -> list[dict[str, Any]]:
        from loompa.vault import Vault

        ctx = hub.get(slug).ctx
        return Vault(ctx).search(q, mode=mode, folder=folder)

    @app.get("/api/factories/{slug}/vault/resolve-link")
    def vault_resolve_link(slug: str, current_id: str, href: str) -> dict[str, Any]:
        from loompa.vault import Vault

        ctx = hub.get(slug).ctx
        resolved = Vault(ctx).resolve_link(current_id, href)
        return {"target": resolved}

    # ------------------------------------------------------------- websocket
    @app.websocket("/ws")
    async def ws(websocket: WebSocket, factory: str | None = None) -> None:
        await websocket.accept()
        try:
            slug = hub.active_slug(factory)
            rt = hub.get(slug)
        except HTTPException as exc:
            await websocket.send_text(json.dumps({"type": "error", "detail": exc.detail}))
            await websocket.close()
            return
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        rt.listeners.add(queue)
        await websocket.send_text(
            json.dumps(
                {
                    "type": "hello",
                    "factory": slug,
                    "engine": hub.engine_running(slug),
                    "ts": datetime.now(UTC).isoformat(),
                }
            )
        )
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20)
                    await websocket.send_text(json.dumps(event, default=str))
                except TimeoutError:
                    await websocket.send_text(json.dumps({"type": "ping"}))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            rt.listeners.discard(queue)

    from loompa.dashboard import (
        design_api,
        growth_api,
        harness_api,
        preview_api,
        product_api,
        publish_api,
    )

    design_api.register(app, hub)
    harness_api.register(app, hub)
    product_api.register(app, hub)
    growth_api.register(app, hub)
    publish_api.register(app, hub)
    preview_api.register(app, hub)

    # ---------------------------------------------------------------- static
    if (STATIC_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/", response_class=HTMLResponse)
    def index() -> Any:
        index_file = STATIC_DIR / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return HTMLResponse(
            "<h1>Loompa LTDA</h1><p>Interface não compilada. Rode <code>cd dashboard-ui && npm install && npm run build</code>."
            "<br>API disponível em <a href='/docs'>/docs</a>.</p>"
        )

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> Any:
        if path.startswith("api/"):
            return JSONResponse({"detail": "not found"}, status_code=404)
        candidate = STATIC_DIR / path
        if candidate.is_file():
            return FileResponse(candidate)
        index_file = STATIC_DIR / "index.html"
        return (
            FileResponse(index_file)
            if index_file.is_file()
            else JSONResponse({"detail": "not found"}, status_code=404)
        )

    return app


# stages in which a story is being worked on (not waiting in the backlog, for the founder, or done)
LIVE_STAGES = frozenset(
    s.value for s in (Stage.SPEC, Stage.PLAN, Stage.DEV, Stage.TEST, Stage.REVIEW)
)


def _queue_place(queue: list[str], story_id: str) -> dict[str, int] | None:
    """Where an approved story stands in the merge queue (ADR-0029); None when it is not in it."""
    if story_id not in queue:
        return None
    return {"position": queue.index(story_id) + 1, "total": len(queue)}


def _cost_forecast(
    card: dict[str, Any],
    row: dict[str, Any],
    done: list[dict[str, Any]],
    cap: float,
    q: float,
    reviews: dict[str, float] | None = None,
    amounts: dict[str, float] | None = None,
    spend: dict[str, float] | None = None,
) -> None:
    """What the story should cost and where it would pause (finance/story_cap.py), from the
    factory's deliveries: the card's cost turns amber past `cost_limit`, counted from where the
    founder last let it go on. The card's cost is the whole spend; what was spent judging the
    story (`cost_review_usd`, ADR-0074 §6) is shown inside it and moves the limit by as much.
    `cost_counted_usd` is what the limit compares: the dollars paid plus each plan call's share of
    its plan's price (ADR-0088), `amounts` the same for every story less its reviews."""
    from loompa.finance.story_cap import CAP_BASE_KEY, CAP_GRANTS_KEY, predict

    card["cost_counted_usd"] = round(
        (spend or {}).get(row["id"], float(row.get("cost_usd") or 0)), 4
    )

    st = row.get("state") or {}
    reviews = reviews or {}
    f = predict(
        done,
        str(st.get("kind") or ""),
        str(st.get("complexity") or ""),
        cap,
        row["id"],
        q,
        reviews,
        spent=amounts,
    )
    base = float((st.get("extra") or {}).get(CAP_BASE_KEY) or 0.0)
    review = reviews.get(row["id"], 0.0)
    card["cost_review_usd"] = round(review, 4)
    card["cost_typical"] = f.typical
    grants = int((st.get("extra") or {}).get(CAP_GRANTS_KEY) or 0)
    card["cost_limit"] = round(base + review + f.limit * (1 + grants), 4) if f.limit > 0 else 0.0
    card["cost_basis"] = {"stories": f.stories, "basis": f.basis}


def _time_forecast(
    card: dict[str, Any],
    row: dict[str, Any],
    done: list[dict[str, Any]],
    busy: dict[str, float],
    q: float,
) -> None:
    """What a similar story takes to run (ms) and past which it is dearer than most (the same
    percentile as the cost's limit, finance/story_cap.py). The card's time turns amber and red."""
    from loompa.finance.story_cap import predict_time

    st = row.get("state") or {}
    f = predict_time(done, busy, str(st.get("kind") or ""), str(st.get("complexity") or ""), row["id"], q)
    card["time_typical"] = round(f.typical)
    card["time_limit"] = round(f.limit)
    card["time_basis"] = {"stories": f.stories, "basis": f.basis}


def _story_card(s: dict[str, Any]) -> dict[str, Any]:
    st = s.get("state") or {}
    return {
        "id": s["id"],
        "title": s["title"],
        "epic": s.get("epic", ""),
        "epic_id": s.get("epic_id", ""),
        "epic_fit": s.get("epic_fit", "") or "",
        "epic_why": s.get("epic_why", "") or "",
        "stage": s["stage"],
        "column": kanban_column(s["stage"]),
        "priority": s.get("priority", 100),
        "priority_pinned": bool(s.get("priority_pinned")),
        "depends_on": list(s.get("depends_on") or []),
        "origin": s.get("origin", "founder"),
        "cost_usd": round(float(s.get("cost_usd") or 0), 4),
        "blocked_reason": st.get("blocked_reason"),
        "blocked_message_id": st.get("blocked_message_id"),
        "current_tier": st.get("current_tier", "tier2"),
        "kind": st.get("kind", "feature"),
        "complexity": st.get("complexity", "STANDARD"),
        "markers": list(st.get("markers") or []),
        "phase": st.get("phase", ""),
        "route": st.get("route") or [],
        "qa_verdict": st.get("qa_verdict"),
        # just the shape of each finding: the card's chip says the kind, never the text
        "qa_findings": [
            {"prefix": str(f.get("prefix") or "ARCH"), "severity": str(f.get("severity") or "low")}
            for f in (st.get("qa_findings") or [])
        ],
        "attempts": {"tier2": s.get("attempts_tier2", 0), "tier1": s.get("attempts_tier1", 0)},
        "tasks_done": len(st.get("tasks_done") or []),
        "tasks_total": st.get("tasks_total", 0),
        "branch": s.get("branch", ""),
        "pr_url": st.get("pr_url"),
        "updated_at": s.get("updated_at", ""),
        "outcome": _outcome_of(st),
    }


def _outcome_of(st: dict[str, Any]) -> dict[str, Any] | None:
    """How a story ended without a delivery and which cards carry its work on: the board's
    status tag at the bottom of a finished card."""
    from loompa.backlog import OUTCOME_KEY, outcome_ids

    o = (st.get("extra") or {}).get(OUTCOME_KEY)
    if not isinstance(o, dict) or not o.get("kind"):
        return None
    return {"kind": str(o["kind"]), "ids": outcome_ids(o), "reason": str(o.get("reason") or "")[:240]}


def _product_findings(ctx: EngineContext) -> list[dict[str, Any]]:
    """Today's Kaizen findings about the product, counted once each: the day is the founder's
    local day (not UTC), and the same finding met again is the same finding."""
    from datetime import UTC, datetime

    from loompa.backlog import normalize_title

    start = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    out: dict[str, dict[str, Any]] = {}
    for row in reversed(ctx.store.list_learnings(since_iso=start.astimezone(UTC).isoformat())):
        key = normalize_title(row["title"])
        if key and key not in out:
            out[key] = {
                "title": row["title"],
                "kind": row["kind"],
                "detail": row.get("detail", "")[:400],
                "story_id": row.get("story_id"),
                "card": row.get("created_story_id"),
                "at": row["created_at"],
            }
    return list(out.values())


def _agent_cost(ctx: EngineContext, name: str) -> float:
    rows = [r for r in ctx.store.usage_by("agent", ctx.slug, today_start_iso()) if r["key"] == name]
    return round(float(rows[0]["cost_usd"]), 4) if rows else 0.0


def _last_event_id(ctx: EngineContext) -> int:
    rows = ctx.store._q("SELECT COALESCE(MAX(id),0) AS id FROM events")  # noqa: SLF001 - cheap, internal
    return int(rows[0]["id"]) if rows else 0
