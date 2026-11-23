"""The story phases: intake, spec, spec_review, plan, plan_review, dev, test, review (ADR-0006).

    intake -> spec -> spec_review -> plan -> plan_review -> dev -> test -> review -> DONE
                |        | (rewrite)  |  ^      | (re-plan)  ^      |          |
                v        +------------+  +------+            |      v (fail: tier2 x2, tier1 x1)
          AWAITING_FOUNDER (question)                        +------+-- AWAITING_FOUNDER

Every node is `async (ctx, state) -> state` and ends with `advance()` or `goto(phase)`; the
runner checkpoints after each one. Which phases a story visits is its `route`, built at intake.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from loompa import cuts, gates
from loompa.agents import (
    AnalystAgent,
    ArchitectAgent,
    ComplianceAgent,
    DeployerAgent,
    InspectorAgent,
    KaizenAgent,
    MasterAgent,
    MetricsAgent,
    ProductAgent,
    ProductOwnerAgent,
    StorytellerAgent,
    WorkerAgent,
)
from loompa.agents import revision as revision_mod
from loompa.agents.architect import (
    FULL_PLAN_KEY,
    GRANTED_KEY,
    LEAN_KEY,
    PLAN_SIZE_KEY,
    PREREQ_KEY,
    REPLANNED_KEY,
    TASKS_WITHDRAWN_KEY,
    in_task_order,
    task_line,
    withdraw_tasks,
)
from loompa.agents.base import AgentResult
from loompa.agents.deployer import LOGIN_DECISION_KEY, LOGIN_STORY_OPTION
from loompa.agents.inspector import BEHIND_LOGIN_KEY, test_origin
from loompa.agents.product import DEFERRED_KEY, SPEC_FEEDBACK
from loompa.agents.product_owner import (
    CLASSIFICATION_KEY,
    CRITERIA_ALIGNED_KEY,
    CRITERIA_REVIEW_KEY,
    Classification,
)
from loompa.agents.worker import (
    CLIMB_ATTEMPT,
    FIX_ROUND,
    FOUNDER_CHANGES,
    STRUCTURAL_TASKS_KEY,
    later_tests,
    unfinished,
)
from loompa.backlog import OUTCOME_KEY, TRIAGE_KEY, announce_outcomes
from loompa.comms import (
    FounderAnswer,
    FounderMessage,
    MessageKind,
    Option,
    Question,
    compose_blocked_message,
    compose_delivery_message,
    compose_research_message,
    sanitize_for_founder,
    with_subject,
)
from loompa.comms.answers import GUIDE, REDESIGN, RESOLVED, RESPEC, action_of, executable_options
from loompa.comms.executive import Decision
from loompa.delivery_report import fixable, is_vision, open_findings
from loompa.dependencies import (
    BUILT_ON_KEY,
    INTEGRATION_KEY,
    WAIT_KEY,
    Gate,
    base_branch_for,
    dependents,
    deps_of,
    gone_under,
    merge_gate,
    merge_parked_note,
    parent_in_rework,
    plan_gate,
    rows_by_id,
    sync_refs,
)
from loompa.engine import review_memory
from loompa.engine.context import EngineContext
from loompa.engine.line import forget_resolved, line_targets
from loompa.engine.merge_queue import MergeLock, dequeue, enqueue, merge_queue, queued
from loompa.engine.phases import (
    Phase,
    advance,
    autonomy_for,
    build_route,
    goto,
    has_route,
    phase_stage,
    register,
    with_preflight,
)
from loompa.engine.state import (
    PREFIX_STORY_KIND,
    TERMINAL,
    Autonomy,
    BlockedReason,
    Complexity,
    QAVerdict,
    Stage,
    StoryKind,
    StoryState,
)
from loompa.finance.story_cap import (
    CAP_BASE_KEY,
    CAP_GRANTS_KEY,
    cap_limit,
    cap_spent,
    over_cap,
    story_spent,
)
from loompa.finance.story_cap import forecast as cap_forecast
from loompa.finance.tracker import REVIEW_SOURCE, cost_source_scope
from loompa.founder_word import GO_ON as FOUNDER_GO_ON
from loompa.founder_word import STATE_KEY as FOUNDER_WORD_KEY
from loompa.hygiene import is_test_path, unsaved_changes
from loompa.llm import LLMError
from loompa.llm.router import TIER_ABOVE
from loompa.plan_check import PlanReport, check_plan, record_tasks, records_in_criteria
from loompa.reuse import REUSE_KEY
from loompa.risk import needs_preflight, touches_infra, touches_security
from loompa.spec_rules import spec_problems
from loompa.speckit import story_dir, tasks_from_markdown
from loompa.speckit.artifacts import TASKS_ROOM, TaskItem
from loompa.sprints import SprintBoard, SprintError
from loompa.stack_check import STACK_KEY, foreign_files, mismatch_note
from loompa.store import now_iso
from loompa.triage import RETRY_KEYS as TRIAGE_RETRY_KEYS
from loompa.triage import (
    WONKA_CALL_USD,
    WONKA_PER_STORY,
    WONKA_READ,
    Cause,
    Live,
    Verdict,
    cause_of,
    live_note,
    wonka_ledger,
)
from loompa.triage import Route as TriageRoute
from loompa.triage import route as triage_route
from loompa.triage import signals as triage_signals
from loompa.worktrees import GitError, MainCheckoutBusy, MergeConflict, Worktree

log = logging.getLogger(__name__)

Node = Callable[[EngineContext, StoryState], Awaitable[StoryState]]

SKIPPED_PRIORITY = 900  # "deixar para depois": back of the queue


def _write_tech_log(ctx: EngineContext, state: StoryState, text: str) -> str:
    logs = ctx.factory.paths.logs
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / f"{state.story_id}.log"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {state.stage} =====\n{text}\n")
    return str(Path(".loompa/logs") / path.name)


async def block(
    ctx: EngineContext,
    state: StoryState,
    reason: BlockedReason,
    technical: str,
    *,
    options: list[str] | None = None,
    resume: str | Stage | None = None,
    executive: str | None = None,
    message: FounderMessage | None = None,
    cause: str | None = None,
    choices: list[Option] | None = None,
) -> StoryState:
    """Isolate the story: write an executive inbox message and pause. Never blocks the line.
    `resume` is the phase to continue from after the founder answers (defaults to the current).
    `cause` names what stopped it in code terms (the files the fence refused): the same cause
    twice in a row is a repeat whatever words the model used (ADR-0036 §6)."""
    ref = _write_tech_log(ctx, state, technical)
    master = MasterAgent(ctx)
    # the same point in code terms (open task, fence, work committed), whatever the words: the
    # third question in a row there is not asked (ADR-0037 §2, tamagotchi S-094 asked eight)
    stalls = _stalled(ctx, state) if reason == BlockedReason.QUESTION else 0
    braked = bool(state.extra.pop(BRAKE_KEY, None))
    if stalls >= STALL_LIMIT:
        # the brake (ADR-0074 §4): Wonka reads why the story does not move; with no room for a
        # reading left, the old rule parks it in the backlog
        if not wonka_room(ctx, state):
            return _park_stalled(ctx, state, stalls, ref)
        braked = True
    repeats = _count_repeat(state, reason, cause or technical)
    if repeats > 1 and message is None and (reason in _RETRYABLE_BLOCKS or cause):
        message = _repeated_block_message(ctx, state, master, executive or technical, repeats)
    if message is not None:
        message.technical_ref = message.technical_ref or ref
        if stalls > 1:
            message.context = f"{REPEAT_NOTE} {message.context}"
        msg = message
    elif reason == BlockedReason.CONFLICT:
        msg = FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.BLOCKED,
            sender=master.name,
            title="Conflito com a versão principal",
            context=with_subject(
                state.title,
                "Outra entrega alterou as mesmas partes do produto. Preciso de uma orientação para integrar com segurança.",
            ),
            impact="A entrega está pronta, apenas aguardando integração. As demais frentes seguem normalmente.",
            options=[
                Option(key="retry", label="Refazer a integração automaticamente", recommended=True),
                Option(key="skip", label="Deixar para depois"),
                Option(key="drop", label="Cancelar esta entrega"),
            ],
            technical_ref=ref,
        )
    else:
        msg = await master.blocked_message(
            state, technical, options=options, technical_ref=ref, executive=executive
        )
        if choices:  # options the code knows better than a model's reading (a conflict's sides)
            msg.options = choices
        if stalls > 1:
            msg.context = f"{REPEAT_NOTE} {msg.context}"
    verdict = triage_stop(ctx, state, reason, technical, msg, parked=braked)
    await _reviewed(ctx, state, msg, verdict, technical, braked=braked)
    # every stop reaches the founder explained: what happened, why them, what each option does
    # and risks, why the recommended one (Founder, 29/10); a note that cannot be goes as it was
    with cost_source_scope(REVIEW_SOURCE):  # outside the story's cap, as opinions (ADR-0074 §6)
        await master.explain(state, msg, technical)
    msg = ctx.inbox(msg)
    state.blocked_reason = reason
    state.blocked_message_id = msg.id
    if isinstance(resume, Stage):  # legacy callers
        resume = {v: k for k, v in _STAGE_OF_PHASE.items()}.get(resume, state.phase)
    state.resume_phase = resume or state.phase
    state.resume_stage = (
        phase_stage(state.resume_phase, state.kind) if state.resume_phase else state.stage
    )
    state.stage = Stage.AWAITING_FOUNDER
    ctx.emit("story.blocked", story_id=state.story_id, reason=reason.value, message_id=msg.id)
    return state


MONEY_RETRY_LABEL = "Já recarreguei a conta ou aumentei o limite: seguir"


def triage_stop(
    ctx: EngineContext,
    state: StoryState,
    reason: BlockedReason,
    technical: str,
    msg: FounderMessage,
    *,
    parked: bool = False,
) -> Verdict | None:
    """Layer 0 of ADR-0074, in code: the stop read by who wrote its options and by what the
    factory measured since the founder last answered. "Try again" stops being the recommendation
    once it already failed, a refusal for money says what unblocks it, and the decision is kept
    (`triage.routed`) to be measured against the replay. Never stops a block: a triage that fails
    leaves the note as it was."""
    try:
        note = live_note(
            ctx,
            state.story_id,
            Live(
                reason=reason.value,
                technical=technical,
                options=[o.model_dump() for o in msg.options],
                sprint_id=msg.sprint_id,
                parked=parked,
            ),
        )
        verdict = triage_route(note, *wonka_ledger(ctx))
    except Exception as exc:  # noqa: BLE001 - the note goes out as it was
        log.warning("triage failed for %s: %s", state.story_id, exc)
        ctx.emit("triage.failed", story_id=state.story_id, error=str(exc)[:300])
        return None
    money = reason == BlockedReason.PERSISTENT_FAILURE and cause_of(technical) == Cause.MONEY
    for o in msg.options:
        if o.key in TRIAGE_RETRY_KEYS and (verdict.demote_retry or money):
            o.recommended = False
            if money:
                o.label = MONEY_RETRY_LABEL
    ctx.emit(
        "triage.routed",
        story_id=state.story_id,
        reason=reason.value,
        route=verdict.route.value,
        origin=verdict.origin.value,
        signals=[f"{s.code}{'!' if s.strong else ''}" for s in verdict.signals],
        cause=cause_of(technical).value if reason == BlockedReason.PERSISTENT_FAILURE else None,
        demoted=verdict.demote_retry or money or None,
    )
    return verdict


WONKA_STARTED, WONKA_FAILED, WONKA_FINISHED = "wonka.started", "wonka.failed", "wonka.finished"
WONKA_KEY = "wonka_reading"  # Wonka's last reading of this story (ADR-0074 §4)
CHANGE_KEY = "suggested_change"  # the change a note's opinion named, for its "change" option
CHANGE_OPTION = "change"


def wonka_room(ctx: EngineContext, state: StoryState) -> bool:
    """Whether Wonka may read this story now: once a story a sprint, within the hub's budget
    for the period (ADR-0075 §3)."""
    seen, spent, budget = wonka_ledger(ctx)
    sprint = sprint_of_story(ctx, state.story_id) or ""
    return seen.get((state.story_id, sprint), 0) < WONKA_PER_STORY and (
        sum(spent.values()) + WONKA_CALL_USD <= budget.usd
    )


def sprint_of_story(ctx: EngineContext, story_id: str) -> str | None:
    running = SprintBoard(ctx.store, ctx.slug).running()
    return running.id if running is not None and story_id in running.story_ids else None


async def wonka_reads(
    ctx: EngineContext,
    state: StoryState,
    *,
    why: str,
    technical: str,
    note: Any = None,
    asked: bool = False,
) -> dict[str, Any] | None:
    """One Wonka reading of a story (ADR-0074 §4): its spend the story's outside its cap, the
    reading kept on the story and counted in the sprint's ledger, a factory fault recorded in
    factory health. `asked`: the founder asked for it from a note. The panel's bar follows the
    `wonka.started` / `wonka.finished` / `wonka.failed` events. A stop of the same kind another
    story of the sprint had read to an open fault takes that reading without a model call; the
    founder's own request always reads."""
    if not asked and (known := known_reading(ctx, state, stop_key(state, technical))) is not None:
        return reuse_reading(ctx, state, known)
    ctx.emit(WONKA_STARTED, story_id=state.story_id, why=why[:200], asked=asked or None)
    try:
        return await _wonka_reads(ctx, state, why=why, technical=technical, note=note, asked=asked)
    except Exception as exc:
        ctx.emit(WONKA_FAILED, story_id=state.story_id, error=f"{type(exc).__name__}: {exc}"[:300])
        raise


def stop_key(state: StoryState, technical: str) -> str:
    """A stop's kind across stories: the phase, the reason and the failure's words without
    numbers, hashes or story ids (the same normalization as a story's repeated stops)."""
    reason = state.blocked_reason.value if state.blocked_reason else "question"
    return "|".join((state.phase, reason, _VOLATILE.sub("#", (technical or "").lower())[:160]))


def known_reading(ctx: EngineContext, state: StoryState, key: str) -> dict[str, Any] | None:
    """Another story's reading in this sprint of a stop of the same kind, whose fault is still
    open in factory health: the same defect, read once (plan, Wonka flow §2)."""
    from loompa.factory_health import hub_book

    sprint = sprint_of_story(ctx, state.story_id)
    if not sprint:
        return None
    events = [
        e
        for e in ctx.store.events_of_type(ctx.slug, WONKA_READ, limit=200)
        if e["payload"].get("sprint_id") == sprint
        and e["payload"].get("stop") == key
        and e["payload"].get("finding")
        and e["payload"].get("reading")
        and e.get("story_id") != state.story_id
    ]
    if not events:
        return None
    open_causes = {r["signature"] for r in hub_book().causes(("open",))}
    for e in reversed(events):
        p = e["payload"]
        if p["finding"] in open_causes:
            reading = {**p["reading"], "signature": p["finding"], "reused_from": e["story_id"]}
            if reading.get("recommend") == "change":
                reading["recommend"] = "skip"  # a change was that story's, not this one's
            return reading
    return None


def reuse_reading(ctx: EngineContext, state: StoryState, reading: dict[str, Any]) -> dict[str, Any]:
    """The known reading kept on this story and counted as its reading of the sprint, at no cost."""
    sid = state.story_id
    ctx.emit(
        WONKA_READ,
        story_id=sid,
        sprint_id=sprint_of_story(ctx, sid),
        cost_usd=0.0,
        verdict=reading.get("verdict"),
        recommend=reading.get("recommend"),
        finding=reading.get("signature"),
        reused_from=reading.get("reused_from"),
    )
    state.extra[WONKA_KEY] = reading
    return reading


def _compact_reading(reading: dict[str, Any]) -> dict[str, str]:
    """What another story reuses and the close's session reads of a story's reading."""
    keys = ("verdict", "what_happened", "opinion", "recommend", "why", "next_steps")
    return {k: str(reading.get(k) or "")[:600] for k in keys}


async def _wonka_reads(
    ctx: EngineContext,
    state: StoryState,
    *,
    why: str,
    technical: str,
    note: Any = None,
    asked: bool = False,
) -> dict[str, Any] | None:
    from loompa.agents.wonka import WonkaAgent, evidence
    from loompa.factory_health import Finding, hub_book

    if note is None:
        try:
            note = live_note(
                ctx,
                state.story_id,
                Live(reason=state.blocked_reason or "question", technical=technical, options=[]),
            )
        except Exception:  # noqa: BLE001 - Wonka reads the records without layer 0's facts
            note = None
    sid = state.story_id
    before = ctx.store.review_costs(ctx.slug, sid).get(sid, 0.0)
    agent = WonkaAgent(ctx)
    with cost_source_scope(REVIEW_SOURCE):
        reading = await agent.review(state, why, evidence(ctx, state, note, technical, why))
    if reading is None:  # the model did not answer: said at once, not after the ledger
        ctx.emit(WONKA_FAILED, story_id=sid, error=agent.last_error or "no answer")
    cost = ctx.store.review_costs(ctx.slug, sid).get(sid, 0.0) - before
    sprint = (note.sprint_id if note is not None else None) or sprint_of_story(ctx, sid)
    book = hub_book()
    known = {r["signature"] for r in book.causes(("open", "resolved", "dismissed", "vanished"))}
    if reading is not None and reading.get("finding"):
        f = reading["finding"]
        reading["signature"] = book.remember(
            ctx.slug,
            Finding(
                signal="wonka",
                key=f"{f['area']}:{f['title']}",
                title=f["title"],
                detail=f["detail"],
                area=f["area"],
                severity=f["severity"],
                stories=[sid],
                evidence=[
                    {
                        "origin": "asked" if asked else "stop",
                        "story": sid,
                        "sprint": sprint,
                        "command": f"loompa trace {sid}",
                    }
                ],
                provisional=True,
            ),
            sprint_id=sprint,
            hypothesis=reading["opinion"],
            fix=f["fix"],
            same_as=f.get("same_as", ""),
        )
        if reading["signature"] not in known:
            share_fault(ctx, [{**f, "signature": reading["signature"]}], where=f"a história {sid}")
    spent = round(cost, 6) if cost > 0 else WONKA_CALL_USD
    book.charge_wonka(ctx.slug, spent, "asked" if asked else "stop", story_id=sid, sprint_id=sprint)
    ctx.emit(
        WONKA_READ,
        story_id=sid,
        sprint_id=sprint,
        cost_usd=spent,
        verdict=(reading or {}).get("verdict"),
        recommend=(reading or {}).get("recommend"),
        finding=(reading or {}).get("signature"),
        asked=asked or None,
        stop=stop_key(state, technical),
        reading=_compact_reading(reading) if reading is not None else None,
    )
    state.extra[WONKA_KEY] = reading
    if reading is not None:
        ctx.emit(
            WONKA_FINISHED,
            story_id=sid,
            verdict=reading.get("verdict"),
            recommend=reading.get("recommend"),
        )
    return reading


def share_fault(ctx: EngineContext, faults: list[dict[str, Any]], *, where: str) -> None:
    """A new fault Wonka found in Loompa's own code, told in every factory's inbox
    (ADR-0075 §6): it holds for all of them, and read in one it is read in all."""
    from loompa.hub_notes import broadcast

    lines = "\n".join(
        f"• {f['title']}" + (f"\n  Correção sugerida: {f['fix']}" if f.get("fix") else "")
        for f in faults
    )
    try:
        broadcast(
            ctx,
            FounderMessage(
                kind=MessageKind.INFO,
                sender="Wonka",
                title="Defeito encontrado na própria fábrica",
                context=(
                    f"Ao revisar {where} na fábrica {ctx.factory.config.factory.name}, o Wonka "
                    f"encontrou no código do Loompa:\n{lines}\n\n"
                    "• Vale para todas as fábricas: esta nota aparece em todas as caixas.\n"
                    "• Para corrigir: abra uma sessão de desenvolvimento do Loompa e peça para "
                    "corrigir o próximo defeito da fábrica."
                ),
                allow_free_text=False,
            ),
        )
    except Exception:  # noqa: BLE001 - the fault is on file; the note is the extra
        log.exception("could not share Wonka's finding")


def reading_text(reading: dict[str, Any]) -> str:
    """Wonka's reading as the founder reads it, above the note."""
    verdict = {
        "factory": "é um defeito da própria fábrica, não desta história",
        "story": "o problema é da história, não da fábrica",
        "normal": "a fábrica está funcionando como deveria",
        "unclear": "as evidências não bastam para dizer se é da fábrica",
    }.get(reading["verdict"], "")
    out = "Revisão da fábrica (Wonka):"
    if reading.get("reused_from"):
        out += (
            f"\n• A mesma parada já foi revisada na {reading['reused_from']} neste sprint, e o "
            "defeito segue aberto: vale o mesmo parecer, sem nova revisão."
        )
    if reading.get("what_happened"):
        out += f"\n• O que aconteceu: {reading['what_happened']}"
    out += f"\n• Parecer: {verdict}." + (f" {reading['opinion']}" if reading.get("opinion") else "")
    if reading.get("signature"):
        out += "\n• O defeito ficou registrado na lista de defeitos da fábrica (logo Loompa LTDA) para ser corrigido."
    out += f"\n• Recomendação: {RECOMMEND_PT.get(reading['recommend'], '')}." + (
        f" {reading['why']}" if reading.get("why") else ""
    )
    if reading.get("next_steps"):
        out += f"\n• Como seguir: {reading['next_steps']}"
    return out


def recommend_option(
    msg: FounderMessage,
    state: StoryState,
    opinion: dict[str, Any],
    waiting: list[str] | None = None,
) -> None:
    """The note's options follow an opinion's recommendation: a change becomes an option of its
    own, and the ways out are always there (ADR-0074 §4, §5). `waiting`: the stories that depend
    on this one, which "back to the backlog" holds too, and the option says so (S-001, finding
    342: SF-004's note recommended it with three stories waiting)."""
    recommend = opinion.get("recommend")
    keys = [o.key for o in msg.options]
    if recommend == "change" and opinion.get("change"):
        state.extra[CHANGE_KEY] = opinion["change"]
        if CHANGE_OPTION not in keys:
            msg.options.insert(
                0,
                Option(
                    key=CHANGE_OPTION,
                    label="Seguir com a correção sugerida",
                    description="O plano é ajustado com a mudança do parecer antes de seguir.",
                ),
            )
        pick = CHANGE_OPTION
    elif recommend == "continue":
        pick = next((k for k in keys if k in TRIAGE_RETRY_KEYS), keys[0] if keys else "")
    else:
        pick = recommend or ""
        if pick in ("skip", "drop") and pick not in keys:
            msg.options.append(
                Option(key="skip", label="Deixar para depois (volta ao backlog)")
                if pick == "skip"
                else Option(key="drop", label="Cancelar esta entrega")
            )
    for o in msg.options:
        o.recommended = o.key == pick
        if o.key == "skip" and waiting and "dependem desta" not in (o.description or ""):
            held = ", ".join(waiting[:-1]) + (" e " if len(waiting) > 1 else "") + waiting[-1]
            plural = len(waiting) > 1
            o.description = (
                f"{(o.description or '').rstrip()} "
                f"{'Também param' if plural else 'Também para'} {held}, "
                f"que {'dependem' if plural else 'depende'} desta."
            ).strip()


def _waiting(ctx: EngineContext, story_id: str) -> list[str]:
    """The unfinished stories that depend on `story_id`."""
    try:
        return dependents(rows_by_id(ctx.store, ctx.slug), story_id)
    except Exception:  # noqa: BLE001 - the note goes on without the list
        return []


async def _reviewed(
    ctx: EngineContext,
    state: StoryState,
    msg: FounderMessage,
    verdict: Verdict | None,
    technical: str,
    *,
    braked: bool,
) -> None:
    """Layer 2 (ADR-0074 §4): a stop layer 0 sent to Wonka carries its reading. Past the
    sprint's room, or already read, the note says so; a brake with Wonka's earlier reading on
    file recommends the backlog."""
    if verdict is None:
        return
    if verdict.route == TriageRoute.WONKA:
        reading = await wonka_reads(
            ctx, state, why=verdict.why, technical=technical, note=verdict.note
        )
        if reading is None:
            msg.context = (
                "Pedi uma revisão da própria fábrica antes de falar com você, mas ela não "
                f"respondeu agora.\n\n{msg.context}"
            )
            return
        msg.context = f"{reading_text(reading)}\n\n{msg.context}"
        recommend_option(msg, state, reading, _waiting(ctx, state.story_id))
        return
    if verdict.capped:
        msg.context = (
            "A revisão da fábrica não rodou nesta parada: o limite deste sprint para revisões "
            f"foi atingido.\n\n{msg.context}"
        )
    earlier = state.extra.get(WONKA_KEY)
    if (verdict.strong or braked) and earlier:
        msg.context = (
            "O Wonka já revisou esta história neste sprint, e ela parou de novo.\n"
            f"{reading_text(earlier)}\n\n{msg.context}"
        )
        if braked:
            recommend_option(msg, state, {"recommend": "skip"}, _waiting(ctx, state.story_id))


class ReviewRefused(ValueError):
    """A note the founder cannot ask a factory review on (answered, or about no story)."""


async def founder_review(ctx: EngineContext, message_id: str) -> dict[str, Any] | None:
    """ "Pedir revisão da fábrica" on a note (ADR-0074 §8): the founder suspects a loop or a
    problem of the factory. Wonka reads that story whatever the sprint's room (the founder
    asked), and the note, still open, comes back with the reading above it and its
    recommendation among the options. The line was paused by the caller and stays paused."""
    from loompa.engine.scheduler import load_state, save_state

    msg = ctx.store.get_message(message_id)
    if msg is None:
        raise KeyError(message_id)
    if msg.answer is not None or not msg.story_id:
        raise ReviewRefused("Esta nota já foi respondida ou não é de uma história.")
    state = load_state(ctx, msg.story_id)
    ctx.emit("inbox.review_asked", story_id=state.story_id, message_id=message_id)
    sections = _tech_records(ctx, state.story_id)
    technical = sections[-1] if sections else msg.context
    try:
        reading = await wonka_reads(
            ctx,
            state,
            why=(
                "the founder suspects a loop or a problem of the factory and asked for this review "
                f"from the note «{msg.title}»"
            ),
            technical=technical,
            asked=True,
        )
    except Exception:  # noqa: BLE001 - the note says it did not run; wonka.failed is on the record
        log.exception("the founder's factory review of %s failed", state.story_id)
        reading = None
    # The reading took minutes and the founder may have answered the note meanwhile: the story
    # then moved on (SB-018, 07/11: approved, merged and DONE while Wonka read, then saved back
    # to AWAITING_FOUNDER from the copy loaded before the reading). Only what the reading adds
    # is written, onto the story as it is now; the copy loaded above is never saved.
    now = load_state(ctx, msg.story_id)
    if reading is not None:
        now.extra[WONKA_KEY] = reading
    msg = ctx.store.get_message(message_id) or msg
    if msg.answer is not None:
        save_state(ctx, now, "founder_review")  # answered meanwhile: the reading stays on it
        return reading
    if reading is None:
        msg.context = (
            "Você pediu uma revisão da fábrica, mas ela não respondeu agora. Peça de novo daqui "
            f"a pouco ou decida pelo que está abaixo.\n\n{msg.context}"
        )
    else:
        msg.context = f"{reading_text(reading)}\n\n{msg.context}"
        recommend_option(msg, now, reading, _waiting(ctx, now.story_id))
    ctx.store.put_message(msg)
    save_state(ctx, now, "founder_review")
    ctx.emit(
        "inbox.reviewed",
        story_id=state.story_id,
        message_id=message_id,
        verdict=(reading or {}).get("verdict"),
    )
    return reading


def _tech_records(ctx: EngineContext, story_id: str) -> list[str]:
    from loompa.triage import _tech_sections

    return _tech_sections(ctx.root, story_id)


async def gate_plan(ctx: EngineContext, state: StoryState) -> StoryState | None:
    """The gate before `plan` (ADR-0021). None: plan now. Otherwise the state to keep: parked
    (the chain is not ready; the run ends and the slot frees) or blocked for the founder (a
    dependency was cancelled or left the sprint)."""
    rows = rows_by_id(ctx.store, ctx.slug)
    me = rows.get(state.story_id)
    if me is None or not (deps_of(me) or dependents(rows, state.story_id)):
        state.extra.pop(WAIT_KEY, None)
        return None
    gate = plan_gate(rows, state.story_id)
    if gate.gate == Gate.OPEN and gate.integrate:
        blocked = await _integrate_dependencies(ctx, state, rows, gate.integrate)
        if blocked is not None:
            return blocked
    if gate.gate == Gate.OPEN:
        if state.extra.pop(WAIT_KEY, None) is not None:
            ctx.emit("story.unparked", story_id=state.story_id)
        return None
    if gate.gate == Gate.WAIT:
        first = WAIT_KEY not in state.extra
        state.extra[WAIT_KEY] = gate.as_dict()
        if first:
            ctx.emit(
                "story.waiting",
                story_id=state.story_id,
                pending=gate.pending,
                chain=gate.chain,
                founder=gate.founder,
            )
        return state
    if (shared := set(state.extra.get(OVERLAP_KEY) or [])) and set(gate.gone) <= shared:
        # it only waited its turn on the same files: nothing of theirs is in its spec, so a story
        # that left the sprint is not a question for the founder (SP-026, finding 111: SF-032 and
        # SF-033 were offered "back to the backlog" when SF-030 left, which emptied the sprint)
        keep = [d for d in deps_of(me) if d not in gate.gone]
        ProductOwnerAgent(ctx).set_dependencies(state.story_id, keep)
        state.extra[OVERLAP_KEY] = [d for d in shared if d not in gate.gone]
        ctx.emit("story.overlap_released", story_id=state.story_id, gone=list(gate.gone))
        return await gate_plan(ctx, state)
    state.extra.pop(WAIT_KEY, None)
    titles = [f"{d} (“{(rows.get(d) or {}).get('title', d)}”)" for d in gate.gone]
    one = len(titles) == 1
    msg = FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.BLOCKED,
        sender=MasterAgent.display,
        title="Uma base desta história saiu do sprint",
        context=with_subject(
            state.title,
            f"Esta história foi pensada em cima de {', '.join(titles)}, que "
            f"{'foi cancelada ou voltou' if one else 'foram canceladas ou voltaram'} ao backlog. "
            "A especificação dela já está pronta; o plano ainda não foi feito.",
        ),
        impact="Nada foi construído em cima disso ainda. As demais entregas seguem normalmente.",
        options=[
            Option(key="skip", label="Devolver ao backlog", recommended=True),
            Option(
                key="detach",
                label="Seguir sem a dependência",
                description="A especificação é refeita sem contar com ela.",
            ),
            Option(key="drop", label="Cancelar esta também"),
        ],
    )
    return await block(
        ctx,
        state,
        BlockedReason.DEPENDENCY,
        f"dependencies gone: {', '.join(gate.gone)}",
        resume="plan",
        message=msg,
    )


# Blocks whose default answer is "try again": when the same one comes back, saying "try again"
# a third time helps nobody, so the founder is told it repeated and offered the ways out.
_RETRYABLE_BLOCKS = (BlockedReason.PERSISTENT_FAILURE, BlockedReason.CONFLICT)
LAST_BLOCK_KEY = "last_block"
AMEND_KEY = "amend_plan"
# who asked for the amendment, when it was not the founder: the Architect's own diagnosis
# (tamagotchi SF-054, SP-036: the panel said "ajustando o plano ao pedido do Founder")
AMEND_SOURCE_KEY = "amend_plan_source"
RESOLVE_KEY = "resolve"  # {"why", "resume"}: the founder said the story is already resolved
ALIGN_KEY = "align_criteria"  # the founder's request for changes, for the Product Owner first
FENCE_AMEND_KEY = (
    "fence_amend"  # files the Worker asked for once; the Architect widens the plan once
)
CONFLICT_RETRIES_KEY = "conflict_retries"
SELFHEAL_KEY = "self_healed"  # a WAIVED verdict already got its Worker round
CONCERNS_FIX_KEY = "concerns_fixed"  # the reservations of a CONCERNS verdict got their round
_VOLATILE = re.compile(r"[0-9a-f]{7,}|\d+")


STALL_KEY = "stalled_asks"  # {"at": where the story stands, "count": questions in a row there}
PARK_KEY = "park"  # set by a node: the Scheduler puts the story back in the backlog after the run
STALL_LIMIT = 3
REPEAT_NOTE = "É a segunda vez seguida que a equipe para neste mesmo ponto, sem conseguir avançar."


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def _open_task(ctx: EngineContext, state: StoryState) -> TaskItem | None:
    """The task the Worker would do next: the first one neither checked nor done."""
    paths = story_dir(ctx.root, state.story_id)
    if not paths.tasks.is_file():
        return None
    done = set(state.tasks_done)
    tasks = tasks_from_markdown(paths.tasks.read_text(encoding="utf-8"))
    return next(
        (t for t in in_task_order(state, tasks) if not t.done and t.number not in done), None
    )


def _progress(ctx: EngineContext, state: StoryState) -> str:
    """Where a story stands, in code terms: the phase, the task it would do next and its text,
    the paths it may touch, the criteria, and how much it has done. Two questions asked with the
    same answer here were asked about the same thing, whatever the model wrote (ADR-0037 §2)."""
    nxt = _open_task(ctx, state)
    # the text, not the number: an amendment that restates an open task withdraws it and adds
    # the same step under a new number (ADR-0064 §1), and that is still the same point
    open_task = _digest(nxt.text) if nxt is not None else ""
    return "|".join(
        (
            state.phase,
            open_task,
            _digest("\n".join(sorted(state.allowed_paths))),
            _digest("\n".join(state.acceptance)),
            str(len(state.commits)),
            str(len(set(state.tasks_done) - set(state.extra.get(TASKS_WITHDRAWN_KEY) or []))),
            str(bool(state.spec_ready)),
            str(bool(state.plan_ready)),
        )
    )


def _stalled(ctx: EngineContext, state: StoryState) -> int:
    """How many questions in a row this story asked from the same point (see `_progress`)."""
    at = _progress(ctx, state)
    last = state.extra.get(STALL_KEY) or {}
    count = int(last.get("count", 0)) + 1 if last.get("at") == at else 1
    state.extra[STALL_KEY] = {"at": at, "count": count}
    return count


def _park_stalled(ctx: EngineContext, state: StoryState, count: int, ref: str) -> StoryState:
    """The third question in a row from the same point is not asked (ADR-0037 §2). The story goes
    back to the backlog with all it did and was told, the way the founder withdraws one: the
    Scheduler does it once this run ends (`PARK_KEY`), and the founder gets one plain note."""
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.INFO,
            sender=MasterAgent.display,
            title="História voltou ao backlog",
            context=with_subject(
                state.title,
                "A equipe parou três vezes seguidas no mesmo ponto desta história, mesmo com as "
                "suas respostas, sem conseguir avançar. Para não tomar mais o seu tempo, ela "
                "voltou ao backlog com tudo o que já foi feito e respondido.",
            ),
            impact=(
                "As demais entregas seguem normalmente. Ela pode voltar a um sprint pela reunião "
                "de sprint."
            ),
            technical_ref=ref,
            allow_free_text=False,
        )
    )
    state.extra.pop(STALL_KEY, None)
    state.extra[PARK_KEY] = "stalled"
    state.blocked_reason = BlockedReason.QUESTION
    state.blocked_message_id = None
    state.resume_phase = state.phase
    state.resume_stage = state.stage
    state.stage = Stage.AWAITING_FOUNDER
    ctx.emit("story.stalled_asks", story_id=state.story_id, count=count)
    return state


def _count_repeat(state: StoryState, reason: BlockedReason, technical: str) -> int:
    """How many times in a row this story stopped for the same thing at the same phase. The
    fingerprint drops numbers and hashes, which change between attempts of the same failure."""
    fp = "|".join((state.phase, reason.value, _VOLATILE.sub("#", (technical or "").lower())[:160]))
    last = state.extra.get(LAST_BLOCK_KEY) or {}
    count = int(last.get("count", 0)) + 1 if last.get("fp") == fp else 1
    state.extra[LAST_BLOCK_KEY] = {"fp": fp, "count": count}
    return count


def _repeated_block_message(
    ctx: EngineContext, state: StoryState, master: MasterAgent, cause: str, repeats: int
) -> FounderMessage:
    cause = sanitize_for_founder(cause).strip().rstrip(".")
    msg = compose_blocked_message(
        factory=ctx.slug,
        story_id=state.story_id,
        story_title=state.title,
        reason=f"Tentei de novo e o mesmo problema voltou ({repeats}ª vez seguida). {cause}.",
        impact="Insistir do mesmo jeito dificilmente resolve. As demais entregas seguem "
        "normalmente enquanto você decide.",
        options=[
            Option(key="skip", label="Deixar para depois (volta ao backlog)", recommended=True),
            Option(key="drop", label="Cancelar esta entrega"),
            Option(
                key="retry",
                label="Tentar mais uma vez",
                description="Se você escrever uma orientação, ela vai junto para quem tentar.",
            ),
        ],
    )
    msg.sender = master.name
    msg.title = "O mesmo problema voltou"
    return msg


def _records_block_message(ctx: EngineContext, state: StoryState) -> FounderMessage:
    """The plan still asks to write the factory's records after the Architect revised it once
    (ADR-0036 §6). Said plainly, with the ways out the code can carry out."""
    msg = compose_blocked_message(
        factory=ctx.slug,
        story_id=state.story_id,
        story_title=state.title,
        reason=(
            "Um passo do plano pede para gravar um documento na pasta interna da fábrica, que "
            "não faz parte do produto e não pode ser liberada para uma história. O plano já foi "
            "revisto uma vez e o passo continuou lá."
        ),
        impact="Nada foi integrado ao produto. As demais entregas seguem normalmente.",
        options=[
            Option(key="skip", label="Deixar para depois (volta ao backlog)", recommended=True),
            Option(key="drop", label="Cancelar esta entrega"),
            Option(
                key="retry",
                label="Tentar de novo sem esse passo",
                description="Se você escrever uma orientação, ela vai junto para quem tentar.",
            ),
        ],
    )
    msg.sender = MasterAgent.display
    msg.title = "Um passo pede algo que não posso liberar"
    return msg


_STAGE_OF_PHASE = {
    "intake": Stage.BACKLOG,
    "spec": Stage.SPEC,
    "spec_review": Stage.SPEC,
    "plan": Stage.PLAN,
    "plan_review": Stage.PLAN,
    "preflight": Stage.PLAN,
    "dev": Stage.DEV,
    "test": Stage.TEST,
    "review": Stage.REVIEW,
    "research": Stage.SPEC,
    "research_review": Stage.REVIEW,
}


# ------------------------------------------------------------------------------ nodes


async def _integrate_dependencies(
    ctx: EngineContext, state: StoryState, rows: dict[str, dict[str, Any]], deps: list[str]
) -> StoryState | None:
    """This story depends on deliveries that are built and green, none of them in the base and
    none carrying the others: the Deployer merges them into one integration branch, which the
    story's worktree then starts from (ADR-0027). None: the branch is ready, plan now.

    A conflict between two deliveries the founder has not accepted is not the factory's to settle
    — resolving it would reconcile, inside a third story's branch, code that may still be sent
    back — so the story stops and asks. Accepting one of the deliveries settles it: one of them is
    then in the base and this story starts from the other."""
    branches = {d: str((rows.get(d) or {}).get("branch") or "") for d in deps}
    missing = [d for d, b in branches.items() if not b]
    if missing:  # nothing to start from: wait as before
        ctx.emit("story.integration_skipped", story_id=state.story_id, without_branch=missing)
        return None
    conflicts = DeployerAgent(ctx).integrate_dependencies(state, branches)
    if not conflicts:
        return None
    titles = [f"“{(rows.get(d) or {}).get('title', d)}”" for d in deps]
    return await block(
        ctx,
        state,
        BlockedReason.INTEGRATION,
        f"deliveries {', '.join(deps)} conflict in {', '.join(conflicts[:5])}",
        resume="plan",
        message=FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.BLOCKED,
            sender=MasterAgent.display,
            title="Duas bases desta história se desencontram",
            context=with_subject(
                state.title,
                f"Esta história é feita em cima de {' e '.join(titles)}, e as duas mexeram no "
                "mesmo lugar do produto. Juntar as duas sem você ter aceito nenhuma seria decidir "
                "no seu lugar qual das duas vale.",
            ),
            impact="A entrega está pausada; as demais seguem normalmente.",
            options=[
                Option(
                    key="wait",
                    label="Vou aceitar uma das entregas primeiro",
                    recommended=True,
                    description="Esta história espera e segue sozinha depois do seu aceite.",
                ),
                Option(key="skip", label="Deixar para depois (volta ao backlog)"),
                Option(key="drop", label="Cancelar esta entrega"),
            ],
        ),
    )


def _waiting_intake(ctx: EngineContext, story_ids: list[str], sprint_id: str) -> list[StoryState]:
    out = []
    for sid in story_ids:
        row = ctx.store.get_story(sid)
        if row is None or row["stage"] in TERMINAL:
            continue
        st = StoryState.from_row(row)
        if st.phase not in ("", "intake"):
            continue
        if (st.extra.get(CLASSIFICATION_KEY) or {}).get("sprint") == sprint_id:
            continue
        out.append(st)
    return out


async def _classify(
    ctx: EngineContext, state: StoryState, po: ProductOwnerAgent
) -> tuple[Classification, str]:
    """The Product Owner's reading of the story, and the sprint it was made for (ADR-0076 §1-2).
    Read from the card when this sprint already classified it (a resume after a question), from
    the sprint's batch, or by one call of its own: a story that joined after the batch is
    expected; one the batch left out, or outside any sprint, is counted for Wonka."""
    sprint = SprintBoard(ctx.store, ctx.slug).sprint_of(state.story_id)
    sprint_id = sprint.id if sprint else ""
    rec = state.extra.get(CLASSIFICATION_KEY) or {}
    if sprint_id and rec.get("sprint") == sprint_id:
        return Classification.from_record(rec), sprint_id
    why = "no_sprint"
    if sprint is not None:
        # one call per sprint: the first story to reach intake classifies every one still waiting
        # there and the others read its answer. In memory (`ctx.classify_batches`): after a
        # restart the stories still waiting are classified in a new batch.
        batches = ctx.classify_batches.setdefault(sprint.id, {"lock": asyncio.Lock()})
        async with batches["lock"]:
            sent, answers = batches.get("sent", set()), batches.get("answers", {})
            if state.story_id.upper() not in sent:
                waiting = _waiting_intake(ctx, sprint.story_ids, sprint.id)
                if not any(w.story_id == state.story_id for w in waiting):
                    waiting.append(state)
                batch = {w.story_id.upper() for w in waiting} - sent
                if len(batch) > 1 or not sent:
                    found = await po.classify_sprint(
                        [w for w in waiting if w.story_id.upper() in batch]
                    )
                    sent, answers = sent | batch, {**answers, **found}
                    batches.update(sent=sent, answers=answers)
                    why = "left_out"
                else:
                    why = "joined"  # alone, after the batch: classified when it joins
            else:
                why = "left_out"
            found_one = answers.get(state.story_id.upper())
        if found_one is not None:
            found_one.by = "sprint"
            return found_one, sprint_id
    verdict = await po.classify(state)
    verdict.by = "joined" if why == "joined" else "single"
    if why != "joined":
        # should not happen: every story of a sprint is in its batch (ADR-0076 §2)
        ctx.emit(
            "story.unclassified",
            story_id=state.story_id,
            origin=(ctx.store.get_story(state.story_id) or {}).get("origin", ""),
            why=why,
        )
    return verdict, sprint_id


async def node_intake(ctx: EngineContext, state: StoryState) -> StoryState:
    """Classify the request (kind, complexity, markers) and build its route. Requests too big for one
    story are judged by the Product Owner before intake (ADR-0051). Kinds are validated in code (ADR-0052 §4)."""
    po = ProductOwnerAgent(ctx)
    verdict, sprint_id = await _classify(ctx, state, po)
    # the kind the Product Owner gave the card when it entered the backlog is the card's (the
    # founder already sees it on the board); intake still decides complexity
    triaged = (state.extra.get(TRIAGE_KEY) or {}).get("kind")
    # ...and so is the kind its id was given for (ADR-0049): SR-, SX-, SD-, SB- were filed as that
    # kind. SF- also names the default, so a feature card may still become another kind here; the
    # id then disagrees with the route for good, and that is counted (story.kind_changed).
    filed = PREFIX_STORY_KIND.get(state.story_id.split("-", 1)[0].upper())
    if triaged and triaged in {k.value for k in StoryKind}:
        state.kind = StoryKind(triaged)
    elif filed is not None and filed != StoryKind.CODE:
        state.kind = filed
    else:
        state.kind = verdict.kind
    if filed is not None and state.kind != filed:
        ctx.emit(
            "story.kind_changed",
            story_id=state.story_id,
            filed=filed.value,
            classified=state.kind.value,
        )

    # Inherit markers from verdict if any
    initial_markers = list(state.markers)
    for m in getattr(verdict, "markers", []):
        state.add_marker(m)

    # A kind already decided (by the card's id or by the founder) wins over the `analytics`
    # marker, which only says "Metrics owns it" for a report: SB-007 (SP-023), a fix to the
    # metrics code, asked the founder for its kind, and "code" came back to the same question
    decided = (triaged and triaged in {k.value for k in StoryKind}) or (
        filed is not None and filed != StoryKind.CODE
    )
    if (
        decided
        and "analytics" in state.markers
        and not has_route(state.kind, state.markers)
        and has_route(state.kind, [m for m in state.markers if m != "analytics"])
    ):
        state.markers = [m for m in state.markers if m != "analytics"]
        ctx.emit("intake.marker_dropped", story_id=state.story_id, marker="analytics")

    # Validate that the kind is valid and has a route for its markers (ADR-0052 §4)
    if not has_route(state.kind, state.markers):
        # Self-heal retry: ask MasterAgent to reclassify with feedback before escalating to founder
        feedback = (
            f"A combinação de tipo '{state.kind}' com marcadores {state.markers} não possui rota "
            f"de entrega compatível. Reclassifique escolhendo um tipo válido (code, bugfix, "
            f"design, docs, research) e marcadores compatíveis com o entregável."
        )
        ctx.emit(
            "intake.reclassifying",
            story_id=state.story_id,
            kind=str(state.kind),
            markers=list(state.markers),
            feedback=feedback,
        )
        retry_verdict = await po.classify(state, feedback=feedback)
        retry_verdict.by = verdict.by  # the same reading, fixed: not a miss of the batch
        if not (triaged and triaged in {k.value for k in StoryKind}):
            state.kind = retry_verdict.kind
        state.markers = list(initial_markers)
        for m in getattr(retry_verdict, "markers", []):
            state.add_marker(m)
        verdict = retry_verdict

        if not has_route(state.kind, state.markers):
            options = [
                Option(key="code", label="Código / Aplicação (code)", recommended=True),
                Option(key="bugfix", label="Correção de comportamento (bugfix)"),
                Option(key="design", label="Design / Telas e arte (design)"),
                Option(key="docs", label="Documentação / Textos (docs)"),
                Option(key="research", label="Pesquisa / Estudo (research)"),
            ]
            msg = FounderMessage(
                factory=ctx.slug,
                story_id=state.story_id,
                kind=MessageKind.DECISION,
                sender="Product Owner Loompa",
                title=f"Definir o tipo de entrega: {state.title}",
                context=with_subject(
                    state.title,
                    "A equipe não conseguiu decidir sozinha que tipo de entrega é esta "
                    "história. Escolha o tipo:",
                ),
                impact="A história aguarda sua escolha na Caixa de Entrada antes de seguir na esteira.",
                options=options,
            )
            return await block(
                ctx,
                state,
                BlockedReason.QUESTION,
                f"tipo de entrega '{state.kind}' sem rota para marcadores {state.markers}",
                resume="intake",
                message=msg,
            )

    state.extra[CLASSIFICATION_KEY] = {
        **verdict.record(sprint=sprint_id),
        "kind": state.kind.value,
    }
    state.complexity = verdict.complexity
    state.autonomy = autonomy_for(state.complexity, ctx.config.schedule.autonomy)
    mode = gated(ctx, verdict.screen) if state.kind == StoryKind.CODE else ""
    if mode:
        state.extra[DESIGN_KEY] = {"mode": mode, "alternatives": opens_area(ctx, state, mode)}
    state.route = build_route(
        state.kind, state.complexity, state.autonomy, design=bool(mode), markers=state.markers
    )
    ctx.emit(
        "story.classified",
        story_id=state.story_id,
        kind=state.kind.value,
        complexity=state.complexity.value,
        autonomy=state.autonomy.value,
        markers=list(state.markers),
        route=state.route,
        design=mode or None,
    )
    return goto(state, state.next_phase("intake") or "spec")


SPEC_CHECK_KEY = "spec_check_problems"  # the problems the code gate sent back, to score them
PLAN_CHECK_KEY = "plan_check_problems"
SPEC_RECORDS_KEY = "spec_records"  # the criteria naming the factory's records, sent back once
PLAN_RECORDS_KEY = "plan_records"  # a re-plan still writing them: the spec was sent back once
RECORDS_RULE = (
    "The factory's own records under .loompa/ (its decisions, specs, lessons and constitution) "
    "are not part of the product: the factory writes them itself and leaves them out of every "
    "story's branch at merge. No criterion may ask to create, edit or read them, and no test may "
    "read them. When a test reads them, the fix is that test: rewrite it to check what the "
    "product does, or remove it. "
)


async def node_spec(ctx: EngineContext, state: StoryState) -> StoryState:
    res = await ProductAgent(ctx).run(state)
    if res.blocked_reason:
        return await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            res.blocked_reason,
            options=res.blocked_options,
            resume="spec",
        )
    # every critique the spec just written read: kept, a later rewrite got the old one again as
    # "fix these first" (tamagotchi SF-030, SP-026: the spec review's from three rounds before)
    for read in SPEC_FEEDBACK:
        state.handoff.pop(read, None)
    if bad := records_in_criteria(state.acceptance):
        # ADR-0037 §5, tamagotchi S-094: ten criteria asked to create two decision documents
        # and to change no test, and the plan gate could only refuse the tasks that followed
        if not state.extra.get(SPEC_RECORDS_KEY):
            state.extra[SPEC_RECORDS_KEY] = [i for i, _ in bad]
            state.hand_off(
                RECORDS_RULE
                + "Rewrite these criteria: "
                + "; ".join(f"criterion {i} names {path}" for i, path in bad),
                phase="spec_check",
            )
            state.spec_ready = False
            ctx.emit("spec.records", story_id=state.story_id, criteria=[i for i, _ in bad])
            return goto(state, "spec")
        if len(bad) == len(state.acceptance):
            # rewritten once and every criterion is still a record: nothing for the product
            state.extra[RESOLVE_KEY] = {
                "why": "a história só pedia registros internos da fábrica",
                "resume": "spec",
            }
            return goto(state, "resolve")
        state.failure_history.append(
            "Criteria still naming the factory's records after one rewrite: "
            + ", ".join(str(i) for i, _ in bad)
        )
    return advance(state)


async def node_spec_review(ctx: EngineContext, state: StoryState) -> StoryState:
    """Product Owner reviews the spec ("No Invention" gate). One rewrite round at most; after
    that the concerns travel with the story instead of holding the line."""
    # what code can see goes back first, at no model cost (plan 20.8): cut-off text, an edge case
    # with no criterion, a cited library nobody declares
    spec_file = story_dir(ctx.root, state.story_id).spec
    problems = (
        spec_problems(ctx.root, spec_file.read_text(encoding="utf-8"))
        if spec_file.is_file()
        else []
    )
    before = state.extra.pop(SPEC_CHECK_KEY, None)
    if before is not None:
        gates.record_outcomes(ctx, state.story_id, "spec", before, problems)
    problems, notes = gates.split(ctx.store, ctx.slug, "spec", problems)
    if notes:
        ctx.emit("spec.check_notes", story_id=state.story_id, notes=notes[:6])
    for d in state.extra.get(DEFERRED_KEY) or []:
        if d.pop("recut", False):  # the founder already put every cut part inside (finding 101)
            problems.append(
                f"the founder asked for all of the request in this story; put this back in scope: {d['title']}"
            )
    if problems and state.spec_check_rounds < 1:
        # its own counter: sharing the Product Owner's let one false alarm of the code gate
        # spend the review round, and a spec the Product Owner refused went on (S-103, 13/10)
        state.spec_check_rounds += 1
        state.extra[SPEC_CHECK_KEY] = problems[:6]
        state.hand_off(
            "The spec was refused by the automatic checks. Fix exactly these, keeping the rest: "
            + "; ".join(problems[:6])
            + gates.CONTEST,
            phase="spec_review",
        )
        ctx.emit("spec.checked", story_id=state.story_id, problems=problems[:6])
        return goto(state, "spec")
    # a story too big to deliver well goes back once to be sliced, before any model reviews a
    # spec that is about to be rewritten (review of 27/10, P1; SP-032: SF-038B's 14-criterion
    # spec had two review rounds, then was sent back)
    if len(state.acceptance) > SLICE_AT and not state.extra.get(SLICE_KEY):
        state.extra[SLICE_KEY] = "asked"
        state.hand_off(
            SLICE_ASK.format(n=len(state.acceptance), at=SLICE_TARGET), phase="spec_review"
        )
        ctx.emit("story.slicing", story_id=state.story_id, criteria=len(state.acceptance))
        return goto(state, "spec")
    accepted_gaps = state.extra.pop(SPEC_GAPS_KEY, None)
    if accepted_gaps is not None:  # the founder chose to go on with what the review found missing
        review = AgentResult(ok=False, summary="Faltando: " + "; ".join(accepted_gaps[:5]))
    else:
        review = await ProductOwnerAgent(ctx).review_spec(state)
        state.spec_review_rounds += 1
    if not review.ok and state.spec_review_rounds < 2 and accepted_gaps is None:
        state.hand_off(review.summary, phase="spec_review")
        review_memory.remember(state, "spec_review", review.summary)
        ctx.emit("spec.rejected", story_id=state.story_id, issues=review.summary[:500])
        return goto(state, "spec")
    # only the parts of the request the spec leaves out stop the story: a review's "missing" also
    # held questions of sources, splits and wording, and stopped SF-033 and SF-030B for them
    # (SP-027, finding 116)
    missing = [str(m) for m in (review.data or {}).get("request_gaps") or [] if str(m).strip()]
    if (
        not review.ok
        and missing
        and accepted_gaps is None
        and not state.extra.get(GAPS_SETTLED_KEY)
    ):
        # the Product Owner settles the gaps before the founder is asked (Founder, 29/10): SF-045
        # asked "redo the spec?" about a domain the founder had already decided ("a free one")
        state.extra[GAPS_SETTLED_KEY] = True
        settled = await ProductOwnerAgent(ctx).settle_gaps(state, missing)
        if settled:
            ours = [g for g in settled if g["kind"] != "product"]
            theirs = [g for g in settled if g["kind"] == "product"]
            state.extra[SETTLED_KEY] = [
                f"{cuts.cut(g['gap'], 300)} -> {cuts.cut(g['answer'], 400)} ({cuts.cut(g['source'], 200)})" for g in ours
            ]
            # the next review gets them too: SF-004's raised the settled "no ar" again (20/11)
            review_memory.remember(state, "spec_review", review.summary)
            review_memory.settled(state, "spec_review", list(state.extra[SETTLED_KEY]))
            ctx.emit(
                "spec.gaps_settled",
                story_id=state.story_id,
                answered=sum(g["kind"] == "answered" for g in settled),
                technical=sum(g["kind"] == "technical" for g in settled),
                product=len(theirs),
            )
            if any(g["kind"] == "publishing" for g in settled):
                await _ask_where_to_publish(ctx)
            if not theirs:
                state.spec_review_rounds = 1
                state.hand_off(
                    SETTLED_HANDOFF + "; ".join(state.extra.pop(SETTLED_KEY)), phase="spec_review"
                )
                return goto(state, "spec")
            return await block(
                ctx,
                state,
                BlockedReason.SPEC_GAPS,
                "spec gaps that are the founder's to decide: "
                + cuts.cut("; ".join(g["gap"] for g in theirs), 800),
                resume="spec_review",
                message=spec_questions_message(ctx, state, theirs, len(ours)),
            )
    if not review.ok and missing and accepted_gaps is None:
        # a spec still missing part of the request after its rounds does not go on with concerns:
        # tamagotchi SF-030 (SP-026) left out the freeze and the welcome the card is about, the
        # review said so twice, and it was found only in DEV after US$ 3 (finding 108)
        return await block(
            ctx,
            state,
            BlockedReason.SPEC_GAPS,
            "spec still misses part of the request: " + "; ".join(missing[:5]),
            resume="spec_review",
            # the parts left for later go in the same message: two stops a minute apart for
            # one review (SF-034, SP-028, finding 141)
            message=spec_gaps_message(ctx, state, missing, _proposed_deferred(state)),
        )
    if not review.ok:
        state.review_notes = (state.review_notes + "\n" + review.summary).strip()
        state.learnings.append(
            {
                "kind": "opportunity",
                "title": "Spec seguiu com ressalvas do Product Owner",
                "process": True,  # about how the story went, not the product (ADR-0037 §8)
                "detail": review.summary[:500],
            }
        )
    review_memory.forget(state, "spec_review")
    ctx.emit("spec.approved", story_id=state.story_id, rounds=state.spec_review_rounds)
    if state.extra.get(SLICE_KEY) == "asked":
        state.extra[SLICE_KEY] = "done"
        slices = [d for d in state.extra.get(DEFERRED_KEY) or [] if d.get("status") == "proposed"]
        if slices:
            _unfold_slices(ctx, state, slices)
    read = set(state.extra.get(DEFERRED_PLACED_KEY) or [])
    if any(str(d.get("title")) not in read for _, d in _proposed_deferred(state)):
        # what the founder already said places a part before they are asked (SF-007, 20/11)
        if await _place_from_notes(ctx, state):
            state.spec_review_rounds = 1  # one review for the rewrite, as an answer gets
            return goto(state, "spec")
    if proposed := [
        d for d in state.extra.get(DEFERRED_KEY) or [] if d.get("status") == "proposed"
    ]:
        # a part of the request left for later is the founder's to place (finding 82)
        return await block(
            ctx,
            state,
            BlockedReason.DEFERRED,
            "spec left part of the request for later: " + "; ".join(d["title"] for d in proposed),
            resume="spec_review",
            message=deferred_message(ctx, state, proposed),
        )
    return advance(state)


TEAM_KEY = "team_decisions"  # Worker questions the Architect answered instead of the founder
TEAM_LIMIT = 2
TEAM_FILES_KEY = "team_files"  # files an Architect's decision told the Worker to edit: its own

# Stories past this many acceptance criteria are sliced once, before planning (review of 27/10,
# P1): over SP-024..SP-031 the ones with 20-47 criteria cost 4-6x the ones with up to 12, and
# made most of the 153 rework loops (SF-030B: 33 criteria, 9 failed reviews, US$ 14.44).
# The spec writer aims at SLICE_TARGET criteria; past SLICE_AT the spec goes back to be sliced.
# SP-024..031 has data only at <=12 (cheap) and >=20 (4-6x); a 13-15 spec sliced in two pays two
# specs, two screens and two reviews for little (SP-032, SF-038B: 14 criteria).
SLICE_TARGET = 12
SLICE_AT = 15
SLICE_KEY = "slicing"  # "asked": the spec went back to be sliced; "done": its slices are cards
SLICE_ASK = (
    "This story has {n} acceptance criteria. Stories this big plan into many tasks that write the "
    "same files and test files, and every check after that multiplies: they cost several times "
    "as much and fail review again and again. Keep in this story the first slice that can be "
    "delivered and used on its own, with at most {at} criteria, and put each other slice in "
    "`deferred` (a title and why: what it adds), in the order they build on each other. Keep "
    "every criterion of the request in some slice: none is dropped. If the whole request "
    "really is one indivisible delivery, keep it whole and say why in `assumptions`."
)


SLICES_KEY = "slices"  # state.extra: the cards this story's slices became, in order


def _same_card(rows: Mapping[str, Mapping[str, Any]], title: str, own: str) -> str:
    """An open card that already is this slice: most of the slice's words in its title. SP-032:
    SF-039 was sliced into SF-041, the very subject of SF-040 already in the sprint (finding 184)."""
    from loompa.agents.product import _words

    words = _words(title)
    if len(words) < 3:
        return ""
    for sid, row in rows.items():
        if sid == own or row["stage"] in TERMINAL:
            continue
        theirs = _words(str(row.get("title") or ""))
        if theirs and len(words & theirs) >= 0.6 * min(len(words), len(theirs)):
            return sid
    return ""


def _unfold_slices(ctx: EngineContext, state: StoryState, slices: list[dict]) -> None:
    """The slices of a sliced story become cards, each depending on the one before (the first on
    this story), and the founder is told, not asked: slicing is the factory's way of building
    well, not a decision about the product. They join the running sprint right after this story
    (the founder, 27/10: the sprint counts on the whole delivery), and a slice that already is an
    open card is linked instead of filed twice."""
    po = ProductOwnerAgent(ctx)
    board = SprintBoard(ctx.store, ctx.slug)
    running = board.running()
    in_sprint = running is not None and state.story_id in running.story_ids
    before, made, linked = state.story_id, [], []
    for part in slices:
        rows = rows_by_id(ctx.store, ctx.slug)
        title = str(part.get("title") or "")
        if existing := _same_card(rows, title, state.story_id):
            part["status"], part["card"] = "unfolded", existing
            linked.append((existing, title))
            before = existing
            continue
        sid = po.unfold_deferred(state, part)
        if before != state.story_id:
            po.set_dependencies(sid, [before])
        if in_sprint:
            try:
                board.add(sid, running.id)
                po.admit(sid)
            except SprintError:
                pass  # stays in the backlog, as before
        part["status"], part["card"] = "unfolded", sid
        made.append((sid, title))
        before = sid
    state.extra[SLICES_KEY] = [*state.extra.get(SLICES_KEY, []), *(m[0] for m in made + linked)]
    ctx.emit(
        "story.sliced",
        story_id=state.story_id,
        cards=[m[0] for m in made],
        linked=[m[0] for m in linked],
    )
    where = (
        "entraram neste sprint, logo depois desta, uma depois da outra"
        if in_sprint
        else "viraram histórias no backlog, uma depois da outra"
    )
    lines = [f"• {sid}: {title}" for sid, title in made]
    lines += [f"• {sid}: já existia, ficou ligada a esta" for sid, _ in linked]
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.INFO,
            sender="Product Owner Loompa",
            title="Dividi uma história grande em partes",
            context=with_subject(
                state.title,
                f"Esta história tinha mais de {SLICE_AT} critérios. Histórias desse tamanho custam "
                "várias vezes mais e voltam muito da revisão, então ela ficou com a primeira parte "
                f"que já se entrega sozinha, e as outras {where}:\n" + "\n".join(lines),
            ),
            impact=(
                "Nenhum pedido ficou de fora: o sprint segue com a entrega inteira."
                if in_sprint
                else "Nenhum pedido ficou de fora: cada parte entra numa próxima reunião de sprint."
            ),
        )
    )


async def node_compliance_review(ctx: EngineContext, state: StoryState) -> StoryState:
    """Compliance reviews the spec of a story that touches personal data (ADR-0055 §1). Like the
    Product Owner's spec review: one rewrite round at most, then the concerns travel with the story."""
    review = await ComplianceAgent(ctx).review_spec(state)
    state.compliance_review_rounds += 1
    if not review.ok and state.compliance_review_rounds < 2:
        state.hand_off(review.summary, phase="compliance_review")
        review_memory.remember(state, "compliance_review", review.summary)
        ctx.emit("compliance.rejected", story_id=state.story_id, issues=review.summary[:500])
        # the rewrite Compliance asked for gets its own Product Owner review: counted as the PO's
        # second round, SF-022's rewrite hit the cap and went on with concerns (ADR-0063 §9)
        state.spec_review_rounds = 0
        return goto(state, "spec")
    if not review.ok:
        state.review_notes = (state.review_notes + "\n" + review.summary).strip()
        state.learnings.append(
            {
                "kind": "opportunity",
                "title": "Spec seguiu com ressalvas de dado pessoal",
                "process": True,  # about how the story went, not the product (ADR-0037 §8)
                "detail": review.summary[:500],
            }
        )
    review_memory.forget(state, "compliance_review")
    ctx.emit("compliance.approved", story_id=state.story_id, rounds=state.compliance_review_rounds)
    return advance(state)


async def node_plan(ctx: EngineContext, state: StoryState) -> StoryState:
    # a story written on top of a delivery that is not in the base yet plans inside its own
    # worktree, which starts from that branch: otherwise the Architect would plan against a
    # repository without the code the story depends on (11.5)
    on = base_branch_for(rows_by_id(ctx.store, ctx.slug), state.story_id)
    at = _ensure_worktree(ctx, state).path if on else None
    if (align := state.extra.pop(ALIGN_KEY, None)) and state.acceptance:
        # what the founder wrote at the screens reaches the criteria before the plan, so the
        # Worker builds what the judge will check (tamagotchi SF-014, 15/10)
        revised = await _align_once(ctx, state, align)
        if revised.ok:
            state.extra.setdefault(CRITERIA_ALIGNED_KEY, []).extend(
                (revised.data or {}).get("changes") or []
            )
    res = await ArchitectAgent(ctx).run(state, at=at)
    prereq = state.extra.get(PREREQ_KEY)
    if not res.ok and isinstance(prereq, dict) and prereq.get("status") == "proposed":
        return await block(
            ctx,
            state,
            BlockedReason.PREREQUISITE,
            f"plan found a prerequisite: {prereq['title']} ({prereq.get('why', '')})",
            resume="plan",
            message=prerequisite_message(ctx, state, prereq),
        )
    if not res.ok and state.handoff.get("plan"):
        state.spec_review_rounds = 0  # the rewritten spec gets its own review
        state.spec_check_rounds = 0
        return goto(state, "spec")
    if needs_preflight(state.allowed_paths):
        state.add_marker("schema")
    if touches_security(state.allowed_paths):
        state.add_marker("security")
    if touches_infra(state.allowed_paths):
        state.add_marker("infra")
    elif "infra" in state.markers:
        # the classifier's guess, made before anyone read the code: tamagotchi SB-001 (13/10), a
        # two-line fix in the service worker, was read as "infra" (cache/PWA), and the marker threw
        # away its short plan and added a pre-flight. The plan's paths are the better evidence.
        state.markers.remove("infra")
        if state.autonomy != Autonomy.PREFLIGHT and not any(
            m in state.markers for m in ("schema", "security")
        ):
            state.route = [p for p in state.route if p != "preflight"]
        ctx.emit("story.marker_dropped", story_id=state.story_id, marker="infra")

    reasons = [
        why
        for hit, why in (
            (needs_preflight(state.allowed_paths), "o plano toca schema, migração ou contrato"),
            ("schema" in state.markers, "a entrega muda o formato de dados guardados"),
            ("security" in state.markers, "a entrega mexe em segurança"),
            ("infra" in state.markers, "a entrega mexe em publicação ou ambiente"),
        )
        if hit
    ]
    escalate_preflight = bool(reasons)
    lean = state.extra.pop(LEAN_KEY, False)
    if lean and (state.extra.get(FULL_PLAN_KEY) or escalate_preflight):
        # the short form left out exactly what this plan needs: the impact on what uses the code
        # it changes, the rollback of a schema or a contract, the constitution it has to argue
        # with. The story is planned again, in full, over the same spec (ADR-0028). The reason
        # given is the one that holds: a fixed "touches a schema" was false for SB-001.
        why = state.extra.get(FULL_PLAN_KEY) or reasons[0]
        state.extra[FULL_PLAN_KEY] = why
        ctx.emit("plan.not_simple", story_id=state.story_id, why=why)
        return goto(state, "plan")
    if (
        state.autonomy != Autonomy.PREFLIGHT
        and ctx.config.schedule.autonomy == "auto"
        and escalate_preflight
    ):
        # a schema, a migration or a public contract: planned twice, whatever the complexity
        state.autonomy = Autonomy.PREFLIGHT
        state.route = with_preflight(state.route)
        ctx.emit("story.autonomy", story_id=state.story_id, autonomy=state.autonomy.value)
    languages = ctx.config.stack.languages
    foreign = foreign_files(state.allowed_paths, languages)
    checked = state.extra.get(STACK_KEY)
    if foreign and checked != "accepted":
        ctx.emit(
            "plan.foreign_language",
            story_id=state.story_id,
            languages=sorted(foreign),
            stack=languages,
            replanned=bool(checked),
        )
        if not checked:
            # once: the Architect plans again with the mismatch named (architect.STACK_NOTE)
            state.extra[STACK_KEY] = mismatch_note(foreign, languages)
            return goto(state, "plan")
        names = ", ".join(sorted(foreign))
        state.extra[STACK_KEY] = "asked"
        return await block(
            ctx,
            state,
            BlockedReason.STACK,
            f"plan writes {names} source files; the factory stack is {', '.join(languages)}",
            resume=state.next_phase() or "dev",
            message=FounderMessage(
                factory=ctx.slug,
                story_id=state.story_id,
                kind=MessageKind.BLOCKED,
                sender="Architect Loompa",
                title="Plano em outra linguagem",
                context=with_subject(
                    state.title,
                    f"O produto é feito em {', '.join(languages)}, mas o plano desta entrega "
                    f"escreve código em {names}, mesmo depois de eu pedir um novo plano. Isso "
                    "costuma gerar uma segunda versão de algo que já existe.",
                ),
                impact="A entrega está pausada; as demais seguem normalmente.",
                options=[
                    Option(key="proceed", label=f"Seguir com o plano em {names}"),
                    Option(key="skip", label="Deixar para depois (volta ao backlog)"),
                    Option(key="drop", label="Cancelar esta entrega"),
                ],
            ),
        )
    return advance(state)


_BUILT = (Stage.DEV, Stage.TEST, Stage.REVIEW, Stage.AWAITING_FOUNDER)


def _sprint_overlap(ctx: EngineContext, state: StoryState) -> list[tuple[str, list[str]]]:
    """Every other story of the open sprint, already past its plan and not merged, whose plan
    writes files this plan writes too: [(its id, the shared files)]. Folders do not count (two
    stories may each add a file to tests/), only the same file; nor a story already linked to
    this one. All of them, not the first: waiting for one at a time, tamagotchi SF-014 re-planned
    after each merge ahead of it, four plans before a line of code (15/10)."""
    sprint = SprintBoard(ctx.store, ctx.slug).sprint_of(state.story_id)
    if sprint is None:
        return []
    mine = {p for p in state.allowed_paths if "." in Path(p).name and not p.startswith(".loompa/")}
    if not mine:
        return []
    rows = rows_by_id(ctx.store, ctx.slug)
    linked = set(deps_of(rows.get(state.story_id))) | set(dependents(rows, state.story_id))
    found = []
    for sid in sprint.story_ids:
        row = rows.get(sid)
        if sid == state.story_id or sid in linked or row is None:
            continue
        if row.get("stage") not in {s.value for s in _BUILT}:
            continue
        theirs = set((row.get("state") or {}).get("allowed_paths") or [])
        shared = sorted(mine & theirs)
        if shared:
            found.append((sid, shared))
    return found


def _previous_plan(ctx: EngineContext, state: StoryState) -> str:
    """The plan that passed its checks, for a re-plan on top of another story's delivery: kept
    and adjusted where the base changed, not written again. Written again, it brought back what
    the checks had fixed (two new test files, in SF-014, SB-003 and SF-010; 15/10)."""
    paths = story_dir(ctx.root, state.story_id)
    tasks = paths.tasks.read_text(encoding="utf-8") if paths.tasks.is_file() else ""
    return cuts.cut(tasks.strip(), TASKS_ROOM, what="the previous checklist")


async def node_plan_review(ctx: EngineContext, state: StoryState) -> StoryState:
    """The plan's gate (ADR-0026). Code first: `check_plan` measures in the repository what a
    plan can get wrong (a criterion with no planned test, a task that names no file, a path that
    does not exist) and a plan carrying any of it is re-planned once, at no token cost. The
    Product Owner is called only when the plan asks for it: a COMPLEX story, a route that already
    earned its pre-flight, a plan whose own size says the story is bigger than its label, a
    re-plan after failures, or problems the one round did not clear. A SIMPLE or plain STANDARD
    plan that passes the checks goes to the Worker without a review call.

    Why the asymmetry: the only check of the acceptance criteria today is the Inspector's judge,
    which runs after the whole implementation exists; a criterion the plan forgot costs a full
    development cycle to find there, and this review costs one call."""
    paths = story_dir(ctx.root, state.story_id)
    tasks = (
        # with the complexity tag: read without it, `task_complexity_problems` and the COMPLEX
        # size signal saw every task as STANDARD
        [task_line(t) for t in tasks_from_markdown(paths.tasks.read_text(encoding="utf-8"))]
        if paths.tasks.is_file()
        else []
    )
    # the worktree, not the main checkout: a story built on a delivery not merged yet plans
    # against that delivery's files (ADR-0027), and a size or a path is only true there
    tree = Path(state.worktree) if state.worktree and Path(state.worktree).is_dir() else ctx.root
    report = check_plan(
        tree,
        acceptance=state.acceptance,
        files=state.allowed_paths,
        tasks=tasks,
        plan_md=paths.plan.read_text(encoding="utf-8") if paths.plan.is_file() else "",
        reuse=state.extra.get(REUSE_KEY) or [],  # the names the plan says exist (20.2)
        # a ceiling on its tests (ADR-0064 §8), and on a STANDARD bugfix's (SP-023, finding 65)
        simple=state.complexity == Complexity.SIMPLE
        or (state.kind == StoryKind.BUGFIX and state.complexity == Complexity.STANDARD),
    )
    state.plan_review_rounds += 1
    before = state.extra.pop(PLAN_CHECK_KEY, None)
    if before is not None:
        fixed = gates.record_outcomes(ctx, state.story_id, "plan", before, report.problems)
        gates.remember_fixed(state, "plan", fixed)
    refusing, notes = gates.split(ctx.store, ctx.slug, "plan", report.problems)
    if notes:
        report = replace(report, problems=refusing, warnings=[*report.warnings, *notes])
    ctx.emit(
        "plan.checked",
        story_id=state.story_id,
        problems=report.problems[:8],
        signals=report.signals,
        rounds=state.plan_review_rounds,
    )
    if report.problems and state.plan_review_rounds < 2:
        state.extra[PLAN_CHECK_KEY] = report.problems[:8]
        state.hand_off(
            "The plan was refused by the automatic checks. Fix exactly these, keeping the rest of "
            "the plan: " + "; ".join(report.problems[:8]) + gates.CONTEST,
            phase="plan_review",
        )
        return goto(state, "plan")
    if report.problems and (records := record_tasks(report.problems)):
        # ADR-0037 §5: a re-plan that still writes or tests the factory's records never builds:
        # those tasks are refused by the fence and the Worker asks the founder (S-094, eight
        # times). The criteria likely ask for it, so the spec is written again first; if the plan
        # still carries them after that, those tasks are withdrawn.
        why = [p for p in report.problems if record_tasks([p])]
        if not state.extra.get(PLAN_RECORDS_KEY):
            state.extra[PLAN_RECORDS_KEY] = records
            state.hand_off(
                RECORDS_RULE + "The plan for these criteria still did it: " + "; ".join(why[:6]),
                phase="spec_check",
            )
            state.spec_ready = False
            state.plan_ready = False
            state.spec_review_rounds = 0
            state.spec_check_rounds = 0
            state.plan_review_rounds = 0
            ctx.emit("plan.records_to_spec", story_id=state.story_id, tasks=records)
            return goto(state, "spec")
        paths.tasks.write_text(
            withdraw_tasks(paths.tasks.read_text(encoding="utf-8"), records), encoding="utf-8"
        )
        state.tasks_done = sorted({*state.tasks_done, *records})
        gone = state.extra.setdefault(TASKS_WITHDRAWN_KEY, [])
        gone.extend(n for n in records if n not in gone)
        state.failure_history.append(
            "Tasks about the factory's records withdrawn: " + "; ".join(why[:6])
        )
        ctx.emit("plan.records_withdrawn", story_id=state.story_id, tasks=records)
        if _open_task(ctx, state) is None and not state.commits:
            # an empty plan is a plan that went wrong, not a goal that holds: the spec already
            # passed its own records check, so the story still asks for something. tamagotchi
            # S-101 (11/10) closed here as "resolved" over a red base, its whole plan withdrawn
            # by a gate that read "remove the test that read .loompa/…" as reading it.
            return await _ask_about_empty_plan(ctx, state, why)
    elif report.problems and _unbuildable(state, report.problems) and not state.extra.get(
        PLAN_UNBUILDABLE_KEY
    ):
        # A plan with no files cannot be built: every edit is refused by the fence and the
        # Worker can only stop, and with no files the sprint's overlap check below sees nothing
        # to wait for. app-batucada SF-007 (21/11) went on "with concerns" this way, stopped
        # twice, and was built before the two stories whose controls it uses. Once more, at the
        # size the Architect found (a COMPLEX plan is written on the tier above).
        state.extra[PLAN_UNBUILDABLE_KEY] = True
        _resize_from_plan(ctx, state, report, tasks)
        state.extra[PLAN_CHECK_KEY] = report.problems[:8]
        state.hand_off(
            "The plan cannot be built: "
            + "; ".join(_unbuildable(state, report.problems)[:6])
            + ". Every task names the files it writes, and the plan's list of affected files "
            "holds them all; a criterion that needs a control another story of this sprint "
            "builds names that story's files too. Fix these and keep the rest: "
            + "; ".join(report.problems[:8]),
            phase="plan_review",
        )
        ctx.emit(
            "plan.unbuildable", story_id=state.story_id, complexity=str(state.complexity)
        )
        return goto(state, "plan")
    elif report.problems:
        # the second plan still carries them. They are about the plan, which only the Architect
        # edits: as the story's "last failure" the Worker read them as its first job, could not
        # touch plan.md and asked the founder (tamagotchi S-103 and SB-001, 13/10, a `reuse:`
        # name). They travel as review notes for the Inspector and as a process finding instead.
        # never "a file is missing": the Worker made an empty stub to satisfy it (12.1, S-061)
        kept = [p for p in report.problems if "not in the repository" not in p]
        if kept:
            state.review_notes = (
                state.review_notes
                + "\nPlan checks still failing after the re-plan: "
                + "; ".join(kept[:8])
            ).strip()
            state.learnings.append(
                {
                    "kind": "opportunity",
                    "title": "Plano seguiu com avisos da checagem automática",
                    "process": True,  # about how the story went, not the product (ADR-0037 §8)
                    "detail": cuts.cut("; ".join(kept[:8]), 500),
                }
            )
    if overlaps := _sprint_overlap(ctx, state):
        # Two stories of a sprint writing the same files: tamagotchi SB-001 created a helper by
        # moving a function out of a test file whose same function S-103 was deleting (13/10),
        # and no gate crossed their fences. This one waits for all of them and plans once on top
        # of their deliveries; the Product Owner records the dependencies (ADR-0021).
        others = [sid for sid, _ in overlaps]
        files = sorted({f for _, shared in overlaps for f in shared})
        # waits on shared files, not a dependency of the spec: released when one leaves the sprint
        held = state.extra.setdefault(OVERLAP_KEY, [])
        held.extend(
            o
            for o in others
            if o not in held and o not in deps_of(ctx.store.get_story(state.story_id))
        )
        try:
            ProductOwnerAgent(ctx).set_dependencies(
                state.story_id, [*deps_of(ctx.store.get_story(state.story_id)), *others]
            )
        except Exception:  # noqa: BLE001 - a cycle or a closed card: the merge sorts it out
            overlaps = []
        else:
            for sid, shared in overlaps:
                ctx.emit("plan.overlap", story_id=state.story_id, other=sid, files=shared[:5])
            state.plan_ready = False
            state.plan_review_rounds = 0
            previous = _previous_plan(ctx, state)
            state.hand_off(
                f"Stories {', '.join(others)} of this sprint already plan to change "
                f"{', '.join(files[:6])}. This story waited for them: their deliveries are in "
                "your worktree now. Your plan below passed the automatic checks: keep it, and "
                "change only what their deliveries changed in those files (a name, a line, a "
                "list that grew); do not write a new plan."
                + (f"\n\nYour plan that passed:\n{previous}" if previous else ""),
                phase="plan_review",
            )
            return goto(state, "plan")
    _resize_from_plan(ctx, state, report, tasks)
    state.handoff.pop("plan_review", None)  # consumed by the re-plan that just passed
    if not _plan_needs_review(state, report):
        calls = ctx.take_calls(state.story_id, role="architect")
        ctx.step_outcome(state, "plan", "architect", True, calls)
        return advance(state)
    review = await ProductOwnerAgent(ctx).review_plan(state, report.problems)
    ctx.step_outcome(
        state, "plan", "architect", review.ok, ctx.take_calls(state.story_id, role="architect")
    )
    if not review.ok and state.plan_review_rounds < 2:
        state.hand_off(review.summary, phase="plan_review")
        review_memory.remember(state, "plan_review", review.summary)
        ctx.emit("plan.rejected", story_id=state.story_id, issues=review.summary[:500])
        return goto(state, "plan")
    if not review.ok:
        # one round only, as with the spec: the concerns travel with the story instead of holding
        # the line, and the Inspector still judges the criteria at `test`
        state.failure_history.append(f"Plan reviewed with concerns: {cuts.cut(review.summary, 1200)}")
        state.learnings.append(
            {
                "kind": "opportunity",
                "title": "Plano seguiu com ressalvas do Product Owner",
                "process": True,  # about how the story went, not the product (ADR-0037 §8)
                "detail": sanitize_for_founder(review.summary)[:500],
            }
        )
    review_memory.forget(state, "plan_review")
    ctx.emit("plan.approved", story_id=state.story_id, rounds=state.plan_review_rounds)
    return advance(state)


RISK_MARKERS = ("schema", "security", "infra", "personal")
_SIZES = (Complexity.SIMPLE, Complexity.STANDARD, Complexity.COMPLEX)


PLAN_UNBUILDABLE_KEY = "plan_unbuildable"  # an unbuildable plan was written again once


def _unbuildable(state: StoryState, problems: list[str]) -> list[str]:
    """The plan problems no Worker can get past: a task that names no file, or no file at all."""
    found = [p for p in problems if "names no file" in p]
    if not state.allowed_paths:
        found.append("the plan lists no file this story may change")
    return found


def _resize_from_plan(
    ctx: EngineContext, state: StoryState, report: PlanReport, tasks: list[str]
) -> None:
    """The plan is better evidence of size than the reading made before anyone had read the
    code (ADR-0076 §3, after ADR-0026). Up on the Architect's word, a marker he found or a
    signal of `check_plan`; down only when he says smaller and the plan agrees: no problem or
    signal, no COMPLEX task, no risk marker, no re-plan or failure, and for SIMPLE at most two
    product files and three tasks. Why: one optimistic answer must not lower the tier, and a
    story over-read at intake paid the higher tier on plan review, test and review to the end."""
    if ctx.config.schedule.autonomy != "auto":  # the founder set the ceremony by hand
        return
    claim = state.extra.get(PLAN_SIZE_KEY) or {}
    before = state.complexity
    found = [m for m in claim.get("markers") or [] if m not in state.markers]
    for m in found:
        state.add_marker(m)
    said = Complexity(claim["complexity"]) if claim.get("complexity") else before
    if report.signals or found or said == Complexity.COMPLEX:
        after = Complexity.COMPLEX
    elif _SIZES.index(said) > _SIZES.index(before) or _plan_agrees_smaller(
        state, report, tasks, said
    ):
        after = said  # up on his word; down (or the same) only with the plan's agreement
    else:
        after = before
    if after == before and not found:
        return
    state.complexity = after
    if after == Complexity.COMPLEX:
        state.autonomy = Autonomy.PREFLIGHT
        state.route = with_preflight(state.route)
    elif after != before:
        state.autonomy = autonomy_for(after, ctx.config.schedule.autonomy)
        if _SIZES.index(after) < _SIZES.index(before):
            state.route = [p for p in state.route if p != "preflight"]
    who = [
        w
        for w, hit in (
            ("architect", bool(claim) and (said != before or bool(found))),
            ("plan_check", bool(report.signals)),
        )
        if hit
    ]
    ctx.emit(
        "story.complexity",
        story_id=state.story_id,
        complexity=state.complexity.value,
        autonomy=state.autonomy.value,
        **{"from": before.value},
        why=report.signals or [claim.get("reason") or ""],
        by=who,
        markers=found,
    )


def _plan_agrees_smaller(
    state: StoryState, report: PlanReport, tasks: list[str], said: Complexity
) -> bool:
    """The plan's own evidence that the story is as small as the Architect says."""
    if report.problems or report.signals or state.failure_history or state.extra.get(REPLANNED_KEY):
        return False
    if any(m in state.markers for m in RISK_MARKERS) or needs_preflight(state.allowed_paths):
        return False
    if any(t.startswith("[COMPLEX]") for t in tasks):
        return False
    if said == Complexity.SIMPLE:
        product = [f for f in state.allowed_paths if not is_test_path(f)]
        return len(product) <= 2 and len(tasks) <= 3
    return True


def _plan_needs_review(state: StoryState, report: PlanReport) -> bool:
    """Who pays for a review call: by evidence, not by label (ADR-0026)."""
    return bool(
        report.problems
        or report.signals
        or state.complexity == Complexity.COMPLEX
        or "preflight" in state.route
        or state.extra.get(REPLANNED_KEY)
        or state.failure_history
    )


def _share(q: float) -> str:
    """0.9 -> "9 de cada 10", 0.95 -> "19 de cada 20": the percentile in the founder's words."""
    for n in (10, 20, 100):
        if abs(q * n - round(q * n)) < 1e-9:
            return f"{round(q * n)} de cada {n}"
    return f"{round(q * 100)}%"


async def cost_cap_block(ctx: EngineContext, state: StoryState, spent: float) -> StoryState:
    """The story spent its cap without finishing (finance/story_cap.py): it waits for the founder,
    and going on grants another cap from what it has spent now."""
    f = cap_forecast(ctx, state)
    cap = cap_limit(f.limit, state)
    state.extra[CAP_BASE_KEY] = cap_spent(ctx, state.story_id)
    # going on is the founder's grant: the next stretch reaches further (story_cap.cap_limit)
    state.extra[CAP_GRANTS_KEY] = int(state.extra.get(CAP_GRANTS_KEY) or 0) + 1
    ctx.emit(
        "story.cost_cap",
        story_id=state.story_id,
        spent=round(spent, 4),
        cap=cap,
        typical=f.typical,
        stories=f.stories,
        basis=f.basis,
    )
    usd = lambda v: f"US$ {v:.2f}".replace(".", ",")  # noqa: E731
    if f.stories:
        why = (
            f"Histórias parecidas custam em geral {usd(f.typical)}; esta já gastou {usd(spent)}, "
            f"acima de {usd(cap)}, mais do que {_share(ctx.config.budget.story_percentile)} "
            "delas custaram (calculado "
            f"sobre as últimas {f.stories} entregas"
            + {"kind": " do mesmo tipo e tamanho", "complexity": " do mesmo tamanho"}.get(
                f.basis, ""
            )
            + ")."
        )
    else:
        why = (
            f"Esta entrega passou do teto de {usd(cap)} por história (a fábrica ainda não tem "
            "entregas parecidas para prever o custo)."
        )
    technical = f"story spent US$ {spent:.4f}; limit US$ {cap:.2f} ({f.basis}, {f.stories} stories)"
    facts, lines = _cost_facts(ctx, state, spent, technical)
    # the opinion first, then the founder decides (ADR-0074 §5); what it costs is the story's,
    # outside its cap. A strong signal of layer 0 makes it Wonka's, given when the note is made
    to_wonka = _layer0_route(ctx, state, BlockedReason.COST_CAP, technical) == TriageRoute.WONKA
    opinion = None
    if not to_wonka:
        with cost_source_scope(REVIEW_SOURCE):
            opinion = await ArchitectAgent(ctx).cost_opinion(state, facts)
    state.extra[COST_OPINION_KEY] = opinion
    if opinion is not None:
        ctx.emit(
            "cost.opinion",
            story_id=state.story_id,
            by=opinion["by"],
            recommend=opinion["recommend"],
            going_well=opinion["going_well"],
            justified=opinion["justified"],
        )
    note = FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.BLOCKED,
        sender="Finance Loompa",
        title=f"Custo passou do previsto: {usd(spent)}",
        context=with_subject(
            state.title,
            why + "\n\n" + "\n".join(lines) + ("" if to_wonka else _opinion_text(opinion)),
        ),
        impact="A entrega está pausada; as demais seguem normalmente.",
        options=[
            Option(key="continue", label=f"Continuar (libera mais {usd(cap)})"),
            Option(key="skip", label="Deixar para depois (volta ao backlog)"),
            Option(key="drop", label="Cancelar esta entrega"),
        ],
    )
    if opinion is not None:
        recommend_option(note, state, opinion)
    return await block(
        ctx,
        state,
        BlockedReason.COST_CAP,
        technical,
        resume="dev",
        message=note,
    )


def _layer0_route(
    ctx: EngineContext, state: StoryState, reason: BlockedReason, technical: str
) -> TriageRoute | None:
    """Where layer 0 would send this stop, without recording anything."""
    try:
        note = live_note(
            ctx, state.story_id, Live(reason=reason.value, technical=technical, options=[])
        )
        return triage_route(note, *wonka_ledger(ctx)).route
    except Exception:  # noqa: BLE001 - unknown: the Architect gives the opinion
        return None


COST_OPINION_KEY = "cost_opinion"  # the opinion sent with the last cost note (ADR-0074 §5)
# the founder's words for where a story's money went, by role
ROLE_WORK = {
    "worker": "programação",
    "inspector": "revisão de qualidade",
    "architect": "planejamento",
    "product": "especificação",
    "analyst": "especificação",
    "product_owner": "revisões do Product Owner",
    "ux": "telas",
    "designer": "imagens",
    "master": "coordenação",
    "wonka": "revisão da fábrica",
}
RECOMMEND_PT = {
    "continue": "continuar com mais orçamento",
    "change": "continuar com mais orçamento e uma mudança no plano",
    "skip": "devolver ao backlog",
    "drop": "cancelar",
}


def _cost_facts(
    ctx: EngineContext, state: StoryState, spent: float, technical: str
) -> tuple[list[str], list[str]]:
    """What a cost note says, measured in code (ADR-0074 §5): English facts for the judge and
    the founder's lines. What was spent and on what, what moved since the founder last answered,
    and what is left at this story's own cost per finished task."""
    usd = lambda v: f"US$ {v:.2f}".replace(".", ",")  # noqa: E731
    sid = state.story_id
    review = ctx.store.review_costs(ctx.slug, sid).get(sid, 0.0)
    from loompa.store import SPEND_SQL

    roles = ctx.store._q(  # noqa: SLF001 - one story's spend by role, as the cap counts it
        f"SELECT role, SUM({SPEND_SQL}) AS c FROM usage WHERE factory = ? AND story_id = ? "
        "GROUP BY role ORDER BY c DESC",
        (ctx.slug, sid),
    )
    # the part a flat plan served: its share of the plan's price, inside `spent` (ADR-0088)
    paid = float((ctx.store.get_story(sid) or {}).get("cost_usd") or 0.0)
    plan_part = max(0.0, story_spent(ctx, sid) - paid)
    top = [(str(r["role"]), float(r["c"] or 0)) for r in roles if float(r["c"] or 0) > 0][:3]
    finished = [
        float(e["payload"].get("cost_usd") or 0)
        for e in ctx.store.story_events(sid, ("worker.task",))
        if e["payload"].get("ended_by") == "done"
    ]
    per_task = sum(finished) / len(finished) if finished else 0.0
    done_tasks = len(set(state.tasks_done))
    left = max(0, int(state.tasks_total or 0) - done_tasks)
    facts = [
        f"spent US$ {spent:.2f} in all (US$ {review:.2f} of it on opinions, outside the cap)"
        + (
            f"; US$ {plan_part:.2f} of it is the share of flat monthly plans' price its calls "
            "took (paid by the month, not per call)"
            if plan_part
            else ""
        ),
        "by role: " + (", ".join(f"{r} US$ {c:.2f}" for r, c in top) or "(none recorded)"),
        f"tasks: {done_tasks} done of {state.tasks_total}; {left} left",
    ]
    lines = [
        "O que foi medido:",
        f"• Gasto até agora: {usd(spent)}"
        + (f" (dos quais {usd(review)} de pareceres da fábrica, fora do limite)" if review else ""),
    ]
    if plan_part:
        lines.append(
            f"• Forma de pagamento: {usd(paid)} pagos via API e {usd(plan_part)} como parte do "
            "preço do plano de assinatura (a fatia da cota do mês que as consultas usaram)"
        )
    if top:
        lines.append(
            "• Onde foi o gasto: " + ", ".join(f"{ROLE_WORK.get(r, r)} {usd(c)}" for r, c in top)
        )
    try:
        note = live_note(
            ctx, sid, Live(reason=BlockedReason.COST_CAP.value, technical=technical, options=[])
        )
    except Exception:  # noqa: BLE001 - the note goes out with what is measured
        note = None
    if note is not None:
        done = int(note.progress.get("tasks") or 0)
        measured = note.failed_before is not None and note.failed_now is not None
        facts.append(
            f"since the founder's last answer: {done} task(s) finished"
            + (f", failing criteria {note.failed_before} -> {note.failed_now}" if measured else "")
            + (f", {note.loops} task(s) ended by the loop guard" if note.loops else "")
        )
        lines.append(
            f"• Desde a sua última resposta: {done} tarefa(s) concluída(s)"
            + (
                f"; critérios reprovados {note.failed_before} → {note.failed_now}"
                if measured
                else ""
            )
            + (f"; {note.loops} tarefa(s) paradas por andar em círculos" if note.loops else "")
        )
    if left and per_task:
        facts.append(
            f"to finish: {left} task(s) at this story's US$ {per_task:.2f} per finished task "
            f"= about US$ {left * per_task:.2f}"
        )
        lines.append(
            f"• Falta: {left} tarefa(s); no custo médio desta história por tarefa "
            f"({usd(per_task)}), cerca de {usd(left * per_task)}"
        )
    elif left:
        lines.append(f"• Falta: {left} tarefa(s), sem tarefa concluída ainda para estimar o custo")
    return facts, lines


def _opinion_text(opinion: dict[str, Any] | None) -> str:
    """The opinion as the founder reads it under the facts."""
    if not opinion:
        return (
            "\n\nNão foi possível obter o parecer agora: decida pelos fatos acima. Quando o custo "
            "passa muito do previsto, em geral a abordagem não está funcionando."
        )
    who = "do Wonka" if opinion.get("by") == "wonka" else "do Arquiteto"
    going = "está andando" if opinion.get("going_well") else "não está andando bem"
    worth = "se justifica" if opinion.get("justified") else "não se justifica"
    out = (
        f"\n\nParecer {who}: a história {going}, e o gasto extra {worth}. "
        f"{opinion.get('assessment', '')}".rstrip()
        + f"\n• Recomendação: {RECOMMEND_PT.get(opinion.get('recommend', ''), '')}."
        + (f" {opinion['why']}" if opinion.get("why") else "")
    )
    if opinion.get("next_steps"):
        out += f"\n• Como seguir: {opinion['next_steps']}"
    return out


async def node_preflight(ctx: EngineContext, state: StoryState) -> StoryState:
    res = await ArchitectAgent(ctx).preflight(state)
    if res.blocked_reason:
        return await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            res.blocked_reason,
            options=res.blocked_options,
            resume="dev",
        )
    return advance(state)


def _sync_refs(ctx: EngineContext, state: StoryState, wt: Worktree) -> list[str]:
    """What `node_dev` brings into the story's branch before it works again: the deliveries it was
    written on top of that are not in the base yet, and then the base. The branch the worktree
    started from is a snapshot of when it was created, so a fix the founder asked for in one of
    those deliveries only reaches this story through this list (ADR-0027)."""
    return sync_refs(
        rows_by_id(ctx.store, ctx.slug), state.story_id, ctx.worktrees.default_branch()
    )


def _worktree_base(ctx: EngineContext, state: StoryState) -> str:
    """The branch this story's worktree starts from: its integration branch when its pending
    deliveries needed one (ADR-0027), else the single pending delivery's branch (11.5), else ""
    for the base. Read from `state` and not from the row, because the integration is recorded in
    the same run that creates the worktree."""
    integration = state.extra.get(INTEGRATION_KEY) or {}
    branch = str(integration.get("branch") or "")
    return branch or base_branch_for(rows_by_id(ctx.store, ctx.slug), state.story_id)


# (repo, origin's tip) already told to the founder: once per new commit there, not per story
_ORIGIN_TOLD: set[tuple[str, str]] = set()


def _check_origin(ctx: EngineContext, state: StoryState) -> None:
    """Fetch the base before a story's worktree is made and tell the founder when `origin` has
    commits the local base lacks (plan 27.3.1, B1): the story would start from an old base and
    its merge would later have to meet them. The local branch is never moved."""
    if ctx.dry_run or not ctx.config.git.fetch:
        return
    base = ctx.worktrees.default_branch()
    counts = ctx.worktrees.fetch_base(base)
    if not counts or counts[0] == 0:
        return
    behind, ahead = counts
    tip = ctx.worktrees.git("rev-parse", f"origin/{base}", check=False)
    ctx.emit("git.base_behind_origin", story_id=state.story_id, behind=behind, ahead=ahead)
    key = (str(ctx.worktrees.repo_root), tip)
    if key in _ORIGIN_TOLD:
        return
    _ORIGIN_TOLD.add(key)
    lines = [
        f"• O GitHub tem {behind} mudança(s) que a versão desta máquina ainda não tem.",
        "• As próximas histórias partem da versão daqui, sem essas mudanças.",
    ]
    if ahead:
        lines.append(f"• Esta máquina tem {ahead} entrega(s) que ainda não foram ao GitHub.")
    lines.append("• Para usar as mudanças de lá, atualize esta pasta com a versão do GitHub.")
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.INFO,
            sender="Deployer Loompa",
            story_id=state.story_id,
            title="GitHub tem mudanças que esta máquina não tem",
            context="\n".join(lines),
            allow_free_text=False,
        )
    )


def _ensure_worktree(ctx: EngineContext, state: StoryState) -> Worktree:
    if not ctx.worktrees.get(state.story_id) and not ctx.worktrees.head_is_valid():
        DeployerAgent(ctx).bootstrap_repo()
    existing = ctx.worktrees.get(state.story_id)
    on = _worktree_base(ctx, state)
    if existing is None and on:
        # a dependency whose delivery the founder has not accepted yet is not in the base: the
        # story starts from its branch, so it is written on top of that code (11.5)
        rows = rows_by_id(ctx.store, ctx.slug)
        # remembered: after the founder asks for changes the dependency stops being "awaiting",
        # but this story still carries its commits and must not merge before it (11.5). With an
        # integration branch the parents are already recorded in it, so there is no single one.
        dep = next(
            (
                d
                for d in deps_of(rows.get(state.story_id))
                if (rows.get(d) or {}).get("branch") == on
            ),
            "",
        )
        if dep:
            state.extra[BUILT_ON_KEY] = dep
        ctx.emit("story.built_on", story_id=state.story_id, branch=on, dependency=dep)
    if existing is None and not on:
        _check_origin(ctx, state)
    wt = existing or ctx.worktrees.create(state.story_id, title=state.title, base=on or None)
    if existing is not None and on and wt.base != on:
        # `WorktreeManager.get` cannot know what a worktree was created from, and it answers with
        # the default branch. Everything that reads `wt.base` — the baseline the Inspector takes
        # on the base, a sync — would then look at a tree without the code this story was written
        # on top of.
        wt = replace(wt, base=on)
    if existing is not None and not state.commits:
        # a clean worktree left from an earlier run of the story (it went back to the backlog)
        # is a snapshot of that day: tamagotchi SF-022 planned and built on a 16/10 branch two
        # days later, without the Diary SF-023 had merged since, and asked for it as missing
        deployer = DeployerAgent(ctx)
        if not deployer.git.status(wt):
            conflicts = deployer.sync_with_base(state, wt, _sync_refs(ctx, state, wt))
            if conflicts:  # with no work of its own, never; the old base stays as before
                deployer.git.abort_merge(wt)
    from loompa import product_env

    product_env.ask(ctx, wt.path)  # the product names keys of its own: which environment (27.3.3)
    state.worktree = str(wt.path)
    state.branch = wt.branch
    return wt


async def _resolve_with_retries(
    ctx: EngineContext, state: StoryState, wt: Worktree, conflicts: list[str]
) -> bool:
    """Resolve the conflicts of merging the base into the story: the first try on the story's
    tier, then `ops_max_recoveries` (3) more — one on the same tier, the others on the tier above
    (ADR-0016 §5) — each told which files the try before left with markers. False leaves the
    story on its old base, as before; the delivery then reports the conflict."""
    deployer = DeployerAgent(ctx)
    start = "tier1" if state.current_tier == "tier1" else "tier2"
    left: list[str] = []
    for n in range(ctx.config.schedule.ops_max_recoveries + 1):
        tier = start if n <= 1 else TIER_ABOVE[start]
        if n:
            ctx.emit("worktree.sync_retry", story_id=state.story_id, attempt=n, tier=tier)
            # the last try was aborted; the same refs, so a parent's fixes are not dropped
            conflicts = deployer.sync_with_base(state, wt, _sync_refs(ctx, state, wt)) or []
            if not conflicts:
                return True
        await WorkerAgent(ctx, tier_override=tier).resolve_conflicts(
            state, wt, conflicts, left_before=left
        )
        left = deployer.git.has_conflict_markers(wt, conflicts)
        if deployer.finish_sync(state, wt, conflicts):
            return True
    return False


async def _align_once(ctx: EngineContext, state: StoryState, guidance: str) -> AgentResult:
    """The Product Owner aligns the criteria with the founder's request once per request. The
    runner checkpoints only when `dev` ends, so an engine restart mid-dev replayed the alignment:
    tamagotchi S-057 had its criteria rewritten eight times, each a little differently, and eight
    copies appended to its spec. The answer is kept in the store under the request and the
    criteria it was given, and a replay applies it as it was."""
    digest = hashlib.sha1("\n".join([guidance, *state.acceptance]).encode()).hexdigest()[:16]
    key = f"align:{ctx.slug}:{state.story_id}:{digest}"
    if saved := ctx.store.get(key):
        kept = json.loads(saved)
        state.acceptance = list(kept["acceptance"])
        return AgentResult(ok=kept["ok"], summary=kept["summary"], data=kept["data"])
    revised = await ProductOwnerAgent(ctx).align_criteria(state, guidance)
    if not (revised.data or {}).get("unavailable"):  # no answer: the next run asks again
        ctx.store.set(
            key,
            json.dumps(
                {
                    "acceptance": state.acceptance,
                    "ok": revised.ok,
                    "summary": revised.summary,
                    "data": revised.data or {},
                },
                ensure_ascii=False,
            ),
        )
    return revised


RECORDS_TASK_KEY = "records_task"  # a task that wrote under .loompa/ went back to the Architect
RECORDS_GUIDANCE = (
    "The Worker stopped because a task writes {paths}, under .loompa/. The factory keeps its "
    "records there itself (spec, plan, checklist, decisions) and leaves that folder out of the "
    "story's branch at merge, so that write can never be allowed, by anyone. Rewrite or drop the "
    "task so neither the product nor its tests need anything under .loompa/: a decision goes in "
    "`adr_proposal`; a test that reads a record there should test what the product does instead, "
    "or its criterion is traced to `review:`."
)


def _records(paths: list[str]) -> list[str]:
    return [p for p in paths if p.removeprefix("./").startswith(".loompa/")]


async def _drop_records_task(ctx: EngineContext, state: StoryState, res: AgentResult) -> bool:
    """The Worker stopped because its task writes the factory's records (ADR-0036 §6). The
    Architect would never open .loompa/ in the fence, and the founder was asked six times in 27
    minutes to "allow the decisions folder" on tamagotchi S-090, each yes changing nothing. The
    Architect rewrites the plan once with the reason; True when the Worker should run again."""
    refused = _records(list((res.data or {}).get("fence_refused") or []))
    if not refused or not res.blocked_reason or state.extra.get(RECORDS_TASK_KEY):
        return False
    state.extra[RECORDS_TASK_KEY] = refused
    try:
        await ArchitectAgent(ctx).amend(
            state, RECORDS_GUIDANCE.format(paths=", ".join(refused)), source="worker"
        )
    except LLMError as exc:
        ctx.emit("plan.amend_failed", story_id=state.story_id, error=str(exc)[:200])
        return False
    ctx.emit("plan.records_task", story_id=state.story_id, paths=refused)
    return True


REORDER_KEY = "tasks_reordered"
_ORDER = re.compile(
    r"\b(?:ordem|order|antes d[ae]|before (?:task|the)|depois d[ae]|after (?:task|the)|"
    r"etapa seguinte|next (?:task|step)|ainda não (?:está|foi) instalad|not installed yet|"
    r"só entra n[ao]|only comes in)",
    re.I,
)


async def _reorder_tasks(ctx: EngineContext, state: StoryState, res: AgentResult) -> bool:
    """The Worker stopped because a task needs what a later task builds: the order is the
    Architect's to fix, once, not the founder's. tamagotchi SF-016 (15/10) asked the founder to
    run a baseline audit before the task that installed the tool, then spent 72 minutes on the
    impossible task the founder's "invert it" created."""
    reason = res.blocked_reason or ""
    if not reason or state.extra.get(REORDER_KEY) or not _ORDER.search(reason):
        return False
    state.extra[REORDER_KEY] = True
    guidance = (
        "The Worker stopped because the order of the tasks does not work: a task needs what a "
        "later task builds (a tool installed, a file created). Reorder or merge the open tasks so "
        "each one can be done with what the earlier ones leave; drop a task that cannot be done "
        f"in this repository at all. Never move a finished task. The Worker said: {cuts.cut(reason, 1500)}"
    )
    try:
        await ArchitectAgent(ctx).amend(state, guidance, source="worker")
    except LLMError as exc:
        ctx.emit("plan.amend_failed", story_id=state.story_id, error=str(exc)[:200])
        return False
    ctx.emit("plan.reordered", story_id=state.story_id)
    return True


UNPLANNED_KEY = "unplanned_tests"  # old test files the Architect was asked to plan
UNPLANNED_ASKS = 2


async def _plan_unplanned(ctx: EngineContext, state: StoryState, res: AgentResult) -> bool:
    """A task stopped with failures in old test files no task of the plan touches: the change
    broke them and nothing will fix them. The Architect plans them, as tasks or as
    part of the open one (SP-032: SF-038B's task 5, four passes). Twice at most, each time for files
    not asked about before."""
    asked = list(state.extra.get(UNPLANNED_KEY) or [])
    files = [f for f in (res.data or {}).get("unplanned") or [] if f and f not in asked]
    # a run names only the first failures it reaches: a second ask for files the first did not
    # see, never more (SP-032: the first ask saw one of SF-038B's three broken page tests)
    if not files or int(state.extra.get(UNPLANNED_KEY + "_asks") or 0) >= UNPLANNED_ASKS:
        return False
    state.extra[UNPLANNED_KEY] = [*asked, *files]
    state.extra[UNPLANNED_KEY + "_asks"] = int(state.extra.get(UNPLANNED_KEY + "_asks") or 0) + 1
    guidance = (
        "The open task stopped with failing tests in existing test files that no task of the plan "
        "touches: " + ", ".join(files) + ". They passed before this story, so the story's new "
        "behaviour broke what they assume (for example a page test that opens without saved "
        "data and now meets a new screen). Plan the adaptation: add these files to the task "
        "whose change broke them, or add one task right after the open one that adapts them to "
        "the new behaviour without dropping what they check. Never move a finished task."
    )
    try:
        await ArchitectAgent(ctx).amend(state, guidance, source="worker")
    except LLMError as exc:
        ctx.emit("plan.amend_failed", story_id=state.story_id, error=str(exc)[:200])
        return False
    ctx.emit("plan.unplanned_tests", story_id=state.story_id, files=files)
    return True


LATER_KEY = "later_task_stops"  # test files a Worker stopped over that a later task owns


def _later_task_stop(ctx: EngineContext, state: StoryState, res: AgentResult) -> bool:
    """The Worker stopped over failing tests that a later task of the plan writes or fixes: it is
    the plan's order, not a decision for the founder (SP-025, finding 88: SF-024's T5 asked the
    founder about 9 failures of another task). The Worker runs again, told whose they are. Once
    per file, so a stop that is real still reaches the founder."""
    reason = res.blocked_reason or ""
    task = _open_task(ctx, state)
    paths = story_dir(ctx.root, state.story_id)
    if not reason or task is None or not paths.tasks.is_file():
        return False
    owners = later_tests(paths.tasks.read_text(encoding="utf-8"), task.number)
    named = [m.strip("`'\".,;:()") for m in _PATHISH.findall(reason)]
    seen = set(state.extra.get(LATER_KEY) or [])
    hit = {f: owners[f] for f in dict.fromkeys(named) if f in owners and f not in seen}
    if not hit:
        return False
    state.extra[LATER_KEY] = sorted(seen | set(hit))
    state.failure_history.append(
        f"Task T{task.number} stopped over failing tests that later tasks of this plan write or "
        "fix: "
        + ", ".join(f"{f} (T{n})" for f, n in hit.items())
        + f". A failure that comes from the new behaviour those tasks plan is theirs: leave it. "
        f"One T{task.number}'s change broke by mistake (a rule duplicated, an element lost, a "
        f"message now empty) is T{task.number}'s: fix it now, the later task will not: a task "
        "that leaves such a regression to the task that adapts the file closes broken. When "
        "only the later tasks' failures are left, call `done` naming them: do not stop again."
    )
    ctx.emit("story.later_task_stop", story_id=state.story_id, task=task.number, files=sorted(hit))
    return True


PLAN_FIXES_PER_RUN = 3  # the Architect's reviews of one dev step before the founder hears
_PATHISH = re.compile(r"[\w./-]+\.\w{1,5}")


def _tests_named_in(ctx: EngineContext, state: StoryState, reason: str) -> list[str]:
    """Existing test files a Worker's `blocked` names without having tried to write them: an old
    test that pins a closed list (the offline files, the storage keys, the page's elements) the
    story adds to. tamagotchi SF-008 asked the founder three times for such files (14/10), and
    S-079 once; the Architect reviews them first, as it does a refused write."""
    from loompa.hygiene import is_test_path

    if not reason:
        return []
    root = ctx.worktrees.path_for(state.story_id)
    return [
        p
        for p in dict.fromkeys(m.strip("`'\".,;:()") for m in _PATHISH.findall(reason))
        if is_test_path(p) and (root / p).is_file()
    ]


async def _widen_fence(ctx: EngineContext, state: StoryState, res: AgentResult) -> bool:
    """The Worker stopped because the plan's fence refused a file (contas Sprint 2, S-047: task 4
    needed cli.py, the plan left it out, and it became a finding for the founder). The Architect,
    who owns the plan, reviews it once per story with the Worker's reason; True when it opened a
    file the Worker asked for, and the Worker runs again."""
    refused = [
        f
        for f in [
            *((res.data or {}).get("fence_refused") or []),
            *_tests_named_in(ctx, state, res.blocked_reason or ""),
        ]
        if f not in state.allowed_paths and not _records([f])  # never opened: _drop_records_task
    ]
    refused = list(dict.fromkeys(refused))
    # once per file, not once per story: a second file needed later went straight to the founder
    # (tamagotchi SB-002 asked twice, SF-014 twice, 15/10)
    reviewed = set(state.extra.get(FENCE_AMEND_KEY) or [])
    if not refused or not (res.blocked_reason or unfinished(res)) or set(refused) <= reviewed:
        return False
    state.extra[FENCE_AMEND_KEY] = sorted(reviewed | set(refused))
    reason = res.blocked_reason or res.summary or ""
    guidance = (
        f"The plan's paths refused these files: {', '.join(refused)}. "
        f"What the Worker said when it stopped: {cuts.cut(reason, 1500)}"
    )
    try:
        await ArchitectAgent(ctx).amend(state, guidance, source="worker")
    except LLMError as exc:
        ctx.emit("plan.amend_failed", story_id=state.story_id, error=str(exc)[:200])
        return False
    granted = [
        f
        for f in refused
        if any(f == p or f.startswith(p.rstrip("/") + "/") for p in state.allowed_paths)
    ]
    ctx.emit("plan.fence_review", story_id=state.story_id, refused=refused, granted=granted)
    if not granted:
        return False
    # the Worker's notes about a file it can now change are no longer findings
    state.learnings = [
        item
        for item in state.learnings
        if item.get("_captured")
        or not any(f in f"{item.get('title')} {item.get('detail')}" for f in granted)
    ]
    return True


async def _red_suite(ctx: EngineContext, wt: Worktree) -> str:
    """The suite's summary in the story's worktree when it is red, for an amendment to see every
    test the change breaks at once (12.1, S-061); "" when green or not runnable."""
    if ctx.dry_run:
        return ""
    try:
        out = (await ctx.aci_for(wt.path).call("run_tests", {})).output
    except Exception:  # noqa: BLE001 - only context for the Architect
        return ""
    return out if "FAIL" in out[:200] else ""


async def node_dev(ctx: EngineContext, state: StoryState) -> StoryState:
    # A worktree that cannot be prepared raises: the Ops Loompa tries again (three times, ADR-0016
    # §5) before the founder hears of it, as with any other failure of a step.
    rows = rows_by_id(ctx.store, ctx.slug)
    if moving := parent_in_rework(rows, state.story_id):
        # parked in `dev` until the delivery it stands on is ready again; the plan gate decides
        # when (it waits for a dependency that is neither done nor ready to merge)
        state.extra[WAIT_KEY] = {
            "gate": "wait",
            "pending": [moving],
            "founder": [],
            "gone": [],
            "chain": [],
            "unmerged": [],
            "label": f"aguardando {moving}, que voltou para ajustes",
        }
        ctx.emit("story.waiting", story_id=state.story_id, pending=[moving], parent_rework=True)
        return state
    wt = _ensure_worktree(ctx, state)
    place_pieces(ctx, state, wt)  # the approved pictures, before the Worker (ADR-0040)
    if "baseline" not in state.extra:
        if ctx.worktrees.changed_files(wt):
            # resumed mid-node (engine restart): the worktree already holds the story's own
            # work, whose reproduction tests would count as "already failing on the base"
            with ctx.worktrees.base_checkout(wt.base) as base_path:
                state.extra["baseline"] = await InspectorAgent(ctx).baseline(
                    state, wt, at=base_path
                )
        else:
            state.extra["baseline"] = await InspectorAgent(ctx).baseline(state, wt)
    elif (
        conflicts := DeployerAgent(ctx).sync_with_base(state, wt, _sync_refs(ctx, state, wt))
    ) is not None:
        merged = not conflicts or await _resolve_with_retries(ctx, state, wt, conflicts)
        if merged:
            # the base moved under a story going back to work: "already failing" moved too
            with ctx.worktrees.base_checkout(wt.base) as base_path:
                state.extra["baseline"] = await InspectorAgent(ctx).baseline(
                    state, wt, at=base_path
                )
    if align := state.extra.pop(ALIGN_KEY, None):
        revised = await _align_once(ctx, state, align)
        if revised.ok:
            log_ = state.extra.setdefault(CRITERIA_ALIGNED_KEY, [])
            log_.extend((revised.data or {}).get("changes") or [])
            state.failure_history.append(revised.summary)
    guidance = state.extra.pop(AMEND_KEY, None)
    source = state.extra.pop(AMEND_SOURCE_KEY, None) or "founder"
    if guidance:
        try:
            amended = await ArchitectAgent(ctx).amend(
                state, guidance, source=source, suite=await _red_suite(ctx, wt)
            )
        except LLMError as exc:  # the Worker still gets the guidance as a note
            ctx.emit("plan.amend_failed", story_id=state.story_id, error=str(exc)[:200])
        else:
            if (
                (amended.data or {}).get("dropped")
                and not state.commits
                and _open_task(ctx, state) is None
            ):
                # the guidance withdrew every step left and nothing was built: what the founder
                # said is "already resolved", checked and closed by `resolve` (ADR-0037 §3)
                state.extra[RESOLVE_KEY] = {"why": guidance, "resume": "dev"}
                return goto(state, "resolve")
    if (spent := over_cap(ctx, state)) is not None:
        return await cost_cap_block(ctx, state, spent)
    # The tier of each task is the Worker's to resolve (its complexity, its own tries, the fix
    # pass on an escalated story): nothing imposes one story-wide. An `extra["tier_override"]`
    # was read here that nothing ever wrote.
    # one Worker whatever the tier: the tier is shown with the model, not as a senior title. On
    # `worker.backend: harness` it is the same Worker, its model calls done by the founder's
    # harness session (ADR-0096 §8): the same tasks, commits and checks
    worker = WorkerAgent(ctx, name="Worker Loompa")
    res = await worker.run(state, wt)
    # Each stop is the Architect's first, every time: tamagotchi S-112's second run stopped at
    # three other test files and went to the founder. Each file is reviewed once, so it ends.
    for _ in range(PLAN_FIXES_PER_RUN):
        if not (
            await _plan_unplanned(ctx, state, res)
            or _later_task_stop(ctx, state, res)
            or await _widen_fence(ctx, state, res)
            or await _drop_records_task(ctx, state, res)
            or await _reorder_tasks(ctx, state, res)
        ):
            break
        res = await worker.run(state, wt)
    await KaizenAgent(ctx).capture(state)
    if (res.data or {}).get("cost_cap"):
        return await cost_cap_block(ctx, state, float(res.data["cost_cap"]))
    if res.blocked_reason:
        refused = sorted((res.data or {}).get("fence_refused") or [])
        asked = [
            f
            for f in dict.fromkeys([*refused, *_tests_named_in(ctx, state, res.blocked_reason)])
            if f not in state.allowed_paths and not _records([f])
        ]
        if asked:
            state.extra[FENCE_ASKED_KEY] = asked
        # a question about how to build is the team's: the Architect answers it and the Worker
        # goes on, at most twice a story so it never loops (review of 27/10, P7)
        if not refused and int(state.extra.get(TEAM_KEY) or 0) < TEAM_LIMIT:
            decision = await ArchitectAgent(ctx).team_decision(
                state, res.blocked_reason, res.blocked_options
            )
            if decision:
                state.extra[TEAM_KEY] = int(state.extra.get(TEAM_KEY) or 0) + 1
                # a file the decision tells the Worker to edit comes with the decision, and it is
                # this task's: SP-032 (finding 186) had SF-038B's task 3 stop twice more, once for
                # the fence and once because a later task "owned" the file
                named = [m.strip("`'\".,;:()") for m in _PATHISH.findall(decision)]
                # a new file too, in a folder the product has: SF-007's decision named its new
                # test file, which stayed outside the fence, and the Worker stopped again (21/11)
                grant = [
                    f
                    for f in dict.fromkeys(named)
                    if not _records([f])
                    and ((wt.path / f).is_file() or (Path(f).suffix and (wt.path / f).parent.is_dir()))
                ]
                if grant:
                    state.allowed_paths = list(dict.fromkeys([*state.allowed_paths, *grant]))
                    state.extra[TEAM_FILES_KEY] = sorted(
                        {*(state.extra.get(TEAM_FILES_KEY) or []), *grant}
                    )
                state.failure_history.append(
                    "Your question was the team's, not the founder's; the Architect decided: "
                    + decision
                )
                ctx.emit("story.team_decided", story_id=state.story_id, decision=decision[:300])
                return goto(state, "dev")
        # what is not saved yet, measured: S-106's question called a change to the copy the
        # suite ran in "three lines of comments", and the founder chose to undo it
        unsaved = unsaved_changes(ctx.worktrees.diff_working(wt, max_chars=200_000))
        return await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            res.blocked_reason,
            options=res.blocked_options,
            resume="dev",
            executive=(
                "Changes in this story not saved yet (an option may keep or undo them; describe "
                "them as measured here):\n" + "\n".join(f"- {u}" for u in unsaved[:8])
                if unsaved
                else None
            ),
            cause=f"fence refused: {', '.join(refused)}" if refused else None,
            # a write under .loompa/ is never the founder's to allow: no option may offer it
            message=_records_block_message(ctx, state) if _records(refused) else None,
        )
    if unfinished(res):
        ctx.emit(
            "story.task_unfinished",
            story_id=state.story_id,
            task=(res.data or {}).get("unfinished"),
            ended_by=(res.data or {}).get("ended_by"),
        )
        return await climb(
            ctx,
            state,
            res.summary,
            executive=UNFINISHED_EXECUTIVE,
            task_level=True,
            task=(res.data or {}).get("unfinished"),
        )
    return advance(state)


async def node_test(ctx: EngineContext, state: StoryState) -> StoryState:
    """Graded quality gate: PASS / CONCERNS move on, FAIL climbs the escalation ladder,
    WAIVED asks the founder (serious finding the tests do not catch)."""
    wt = _ensure_worktree(ctx, state)
    DeployerAgent(ctx).as_it_lands(state, wt)  # judged as it will be merged (ADR-0037 §5)
    res = await InspectorAgent(ctx).run(state, wt)
    if (res.data or {}).get("lint_only") and await WorkerAgent(ctx).autofix_lint(state, wt):
        # the linter's own fixes, at no model cost, before a failure is counted (7.2)
        ctx.emit("story.lint_autofixed", story_id=state.story_id)
        res = await InspectorAgent(ctx).run(state, wt)
    verdict = QAVerdict((res.data or {}).get("verdict") or ("PASS" if res.ok else "FAIL"))
    findings = list((res.data or {}).get("findings") or [])
    state.qa_verdict = verdict
    state.qa_findings = findings
    if verdict in (QAVerdict.PASS, QAVerdict.CONCERNS):
        state.extra.pop(SELFHEAL_KEY, None)
        # the fix passes are over: a later fix (a founder's change) starts its own conversation
        revision_mod.forget(ctx.root, state.story_id, FIX_ROUND)
        worth_a_card = [f for f in findings if f.get("severity") in ("medium", "high")]
        to_fix = fixable(worth_a_card)
        if (
            verdict == QAVerdict.CONCERNS
            and to_fix
            and not state.extra.get(CONCERNS_FIX_KEY)
            and "dev" in state.route
        ):
            # the reservations are the factory's to settle before the founder sees a delivery
            # (Founder, 29/10): one Worker round on the ones about the code, then the tests run
            # again; what still stands goes in the report with what accepting it means
            state.extra[CONCERNS_FIX_KEY] = True
            state.failure_history.append(
                "Inspector reservations to settle before delivery: "
                + "; ".join(
                    f"{f.get('id', 'QA')}: {cuts.cut(str(f.get('text', '')), 600)}" for f in to_fix[:4]
                )
            )
            ctx.emit("story.concerns_fix", story_id=state.story_id, findings=len(to_fix))
            return goto(state, "dev")
        if verdict == QAVerdict.CONCERNS and worth_a_card:
            await KaizenAgent(
                ctx
            ).capture(
                state,
                items=[
                    {
                        "kind": "opportunity",
                        "severity": f.get("severity"),  # a high one may jump the queue (plan 20.12)
                        "observer": "Inspector Loompa",
                        "title": f"{f.get('id', 'QA')}: {str(f.get('text', ''))[:100]}",
                        "detail": f"Ressalva do Inspector ({f.get('severity', 'low')}) em {state.story_id}: {f.get('text', '')}",
                    }
                    for f in worth_a_card
                ],
            )
        if state.failure_history and state.current_tier == "tier1":
            # fixed after escalation: record the resolution and harden the constitution
            KaizenAgent(ctx).record_resolution(
                state, state.failure_history[-1], state.worker_summary
            )
            await ArchitectAgent(ctx).incorporate_lesson(
                state, state.failure_history[-1], state.worker_summary
            )
        return advance(state)
    if verdict == QAVerdict.WAIVED:
        serious = [f for f in findings if f.get("severity") == "high"] or findings
        detail = "; ".join(cuts.cut(str(f.get("text", "")), 600) for f in serious[:3])
        if not state.extra.get(SELFHEAL_KEY) and "dev" in state.route:
            # a second reading before anyone is sent back for it (plan 20.7): a finding the code
            # does not bear out goes to the register, and the story ships as CONCERNS
            confirmed = await InspectorAgent(ctx).confirm_findings(state, wt, serious)
            if not confirmed:
                state.learnings.append(
                    {
                        "kind": "opportunity",
                        "title": "Achado alto do Inspector não confirmado na segunda leitura",
                        "process": True,  # the reviewer's reading, not the product (ADR-0037 §8)
                        "detail": detail[:500],
                    }
                )
                ctx.emit(
                    "story.finding_unconfirmed", story_id=state.story_id, findings=len(serious)
                )
                return advance(state)
            state.extra[SELFHEAL_KEY] = True
            state.failure_history.append(
                "Inspector found (high severity): "
                + "; ".join(cuts.cut(str(f.get("text", "")), 600) for f in confirmed[:3])
                + " (confirmed on a second reading)"
            )
            ctx.emit("story.self_healing", story_id=state.story_id, findings=len(confirmed))
            # two confirmed high findings mean the plan is wrong, not one edit (plan 20.7)
            back = "plan" if len(confirmed) >= 2 and "plan" in state.route else "dev"
            return goto(state, back)
        msg = FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.DECISION,
            sender="Inspector Loompa",
            title="Testes passaram, mas há um risco sério",
            context=with_subject(
                state.title,
                f"O código funciona e os testes estão verdes, porém a revisão de qualidade apontou: {detail}.",
            ),
            impact="Posso aceitar o risco e entregar assim, ou devolver para a equipe corrigir antes de seguir.",
            options=[
                Option(key="fix", label="Corrigir antes de entregar", recommended=True),
                Option(key="waive", label="Aceitar o risco e entregar assim"),
                Option(key="drop", label="Cancelar esta entrega"),
            ],
        )
        state.hand_off("Corrigir os apontamentos do Inspector: " + detail, phase="test")
        return await block(ctx, state, BlockedReason.WAIVER, res.summary, resume="dev", message=msg)
    judged = [c for c in (res.data or {}).get("failed_criteria") or [] if c.get("text")]
    if judged and not (res.data or {}).get("failing"):
        texts = sorted(" ".join(c["text"].split()).lower()[:160] for c in judged)
        again = state.extra.get(JUDGED_FAILURES_KEY) == texts
        state.extra[JUDGED_FAILURES_KEY] = texts
        # a criterion the judge found unmeetable as written goes at once: a fix pass cannot meet
        # it (SF-004, 21/11: "tap Pause while stopped" against a single Play/Pause button cost a
        # six-hour fix pass before the second failure would have brought it here)
        unmeetable = [c for c in judged if c.get("unmeetable")]
        if (again or unmeetable) and state.acceptance and not state.extra.get(JUDGED_REVIEW_KEY):
            # The Inspector failed the same criteria twice with the tests green: before a stronger
            # model is paid to meet it, the Product Owner looks at the criterion itself.
            review = await ProductOwnerAgent(ctx).review_judged_criteria(
                state, judged if again else unmeetable, first=not again
            )
            state.extra[JUDGED_REVIEW_KEY] = True
            if review.ok:
                state.extra.setdefault(CRITERIA_ALIGNED_KEY, []).extend(
                    (review.data or {}).get("changes") or []
                )
                state.failure_history.append(review.summary)
                state.extra.pop(JUDGED_FAILURES_KEY, None)
                return goto(state, "dev")
    else:
        state.extra.pop(JUDGED_FAILURES_KEY, None)
    # Many criteria failed twice in a row: a fix pass meets a few each round (SF-030B, SP-028:
    # 9 reviews, 33 -> 22 criteria failing). The Architect plans the unmet ones as tasks, once.
    if (
        len(judged) >= MANY_CRITERIA
        and "plan" in state.route
        and not state.extra.get(CRITERIA_TASKS_KEY)
    ):
        twice = int(state.extra.get(MANY_FAILED_KEY) or 0) >= MANY_CRITERIA
        state.extra[MANY_FAILED_KEY] = len(judged)
        if twice:
            state.extra[CRITERIA_TASKS_KEY] = True
            unmet = "; ".join(cuts.cut(" ".join(str(c["text"]).split()), 600) for c in judged[:20])
            guidance = (
                f"The review failed {len(judged)} acceptance criteria twice in a row, and a fix "
                "pass meets only a few of them each round. Add tasks after the ones done, one per "
                "group of criteria that belong together, each naming its criteria and the test "
                f"that proves them; do not redo finished tasks. Unmet criteria: {unmet}"
            )
            try:
                amended = await ArchitectAgent(ctx).amend(state, guidance, source="review")
            except LLMError as exc:
                ctx.emit("plan.amend_failed", story_id=state.story_id, error=str(exc)[:200])
                amended = None
            if amended is not None and amended.ok:
                ctx.emit("plan.criteria_tasks", story_id=state.story_id, criteria=len(judged))
                state.failure_history.append(guidance)
                return goto(state, "dev")
    else:
        state.extra.pop(MANY_FAILED_KEY, None)
    failing = list((res.data or {}).get("failing") or [])
    origin = test_origin(ctx.worktrees, wt, failing) if failing else None
    own_only = bool(
        origin
        and (res.data or {}).get("tests_only")
        and origin["own"]
        and not origin["existing"]
        and not origin["unknown"]
    )
    if own_only:
        own = sorted(origin["own"])  # type: ignore[index]
        again = state.extra.get(OWN_FAILURES_KEY) == own
        state.extra[OWN_FAILURES_KEY] = own
        if again and state.acceptance and not state.extra.get(CRITERIA_REVIEW_KEY):
            # The same tests of the story's own failed twice while the product's pass: before a
            # stronger model is paid to meet it, the Product Owner looks at the criterion itself.
            review = await ProductOwnerAgent(ctx).review_criteria(
                state, own, res.summary, _test_changes(ctx, wt)
            )
            state.extra[CRITERIA_REVIEW_KEY] = review.data if review.ok else True
            if review.ok:
                # the criterion was the problem, not the code: the Worker adapts without a tier
                state.failure_history.append(review.summary)
                state.extra.pop(OWN_FAILURES_KEY, None)
                return goto(state, "dev")
    else:
        state.extra.pop(OWN_FAILURES_KEY, None)
    facts, executive = _failure_story(origin)
    # With the suite green, what failed is local (a colour, a criterion, debris): the plan is not
    # the suspect, and a re-plan from a clean branch threw away 7 good commits of tamagotchi
    # SF-008 (14/10) over one colour. Tier 1 fixes it on the same branch instead.
    return await climb(
        ctx, state, facts + res.summary, executive=executive, plan_suspect=bool(failing)
    )


OWN_FAILURES_KEY = "own_failures"  # the story's own failing tests at the last test run
JUDGED_FAILURES_KEY = "judged_failures"  # the criteria the Inspector failed at the last run
JUDGED_REVIEW_KEY = "judged_review"  # the Product Owner reviewed them once already
MANY_CRITERIA = 5  # failed criteria at which a fix pass gives way to tasks (review of 27/10, P4)
MANY_FAILED_KEY = "many_failed"  # how many criteria the last review failed, when many
CRITERIA_TASKS_KEY = "criteria_tasks"  # the unmet criteria were planned as tasks once
GENERIC_EXECUTIVE = (
    "As verificações automáticas continuam falhando após várias tentativas, inclusive com o "
    "especialista sênior. O detalhe técnico ficou registrado para a equipe."
)


def _failure_story(origin: dict[str, list[str]] | None) -> tuple[str, str]:
    """What is established about a failing suite, measured in code: a `[facts]` line the next
    attempt and the Master's rewrite read (English), and the founder's fallback text (pt-BR).
    The factory's own new tests failing is not the product breaking: `contas` S-030 told the
    founder "users can't see the help" when only the story's new test failed."""
    if origin and origin["own"] and not origin["existing"]:
        return (
            "[facts] Every failing test was written by the factory for this story; every test the "
            "product already had passes. Nothing was merged: the product the founder uses is "
            "unchanged.\n",
            "Os testes que a equipe escreveu para esta entrega continuam falhando, mesmo com o "
            "especialista sênior. Os testes que o produto já tinha continuam passando: nada do "
            "que já funcionava foi afetado e nada foi integrado à versão principal. Pode ser que o "
            "pedido, como está escrito, não combine com o comportamento atual do produto.",
        )
    if origin and origin["existing"]:
        return (
            "[facts] Tests that existed before this story now fail: "
            + ", ".join(origin["existing"][:5])
            + ". Nothing was merged: the product the founder uses is unchanged.\n",
            "Esta mudança faz falhar verificações de partes do produto que já funcionavam, e as "
            "tentativas de correção, inclusive com o especialista sênior, não resolveram. Nada foi "
            "integrado à versão principal: o produto que você usa continua como estava.",
        )
    return "", GENERIC_EXECUTIVE


def _test_changes(ctx: EngineContext, wt: Worktree) -> str:
    """The story's changes to test files, for the Product Owner to read what they assert."""
    diff = ctx.worktrees.diff(wt, max_chars=60_000)
    blocks = re.split(r"(?=^diff --git )", diff, flags=re.M)
    return "".join(
        b
        for b in blocks
        if b.startswith("diff --git") and is_test_path(b.split(" b/", 1)[-1].split("\n", 1)[0])
    )


UNFINISHED_EXECUTIVE = (
    "Uma das tarefas desta entrega não chegou ao fim dentro do limite de passos, nem com o "
    "especialista sênior. O detalhe técnico ficou registrado para a equipe."
)


def _fresh_branch(ctx: EngineContext, state: StoryState, label: str) -> str:
    """Put the story's branch back where it left the base, the attempt kept under
    `refs/loompa/attempts/<label>`: what comes next is not built on work done for another plan or
    other criteria. The kept ref, or "" when the branch had nothing of its own."""
    kept = ""
    if (wt := ctx.worktrees.get(state.story_id)) is not None:
        try:
            kept = ctx.worktrees.as_role("deployer").keep_attempt_and_reset(wt, label)
        except GitError as exc:
            ctx.emit("story.reset_failed", story_id=state.story_id, error=str(exc)[:200])
    if kept:
        state.commits = []
        state.tasks_done = []
        state.extra.pop("baseline", None)
    return kept


_SENIOR = re.compile(r",?\s*(?:nem|mesmo|inclusive) com o especialista sênior,?", re.I)


def _honest(executive: str, state: StoryState, task: object = None) -> str:
    """The founder's text says the senior model tried only when it did: tamagotchi SF-010's T10
    went to the founder after two tries on tier 2 with "not even the senior specialist could"
    (15/10). For one task it is that task's own ladder: the story on tier 1 for an earlier task
    said "even with the senior" for a task tried only on tier 2 (SP-027, finding 123)."""
    if task is not None:
        tries = int((state.extra.get("task_attempts") or {}).get(str(task), 1))
        return executive if tries > CLIMB_ATTEMPT else _SENIOR.sub("", executive).replace(" ,", ",")
    if state.current_tier == "tier1" or state.attempts_tier1:
        return executive
    return _SENIOR.sub("", executive).replace(" ,", ",")


async def climb(
    ctx: EngineContext,
    state: StoryState,
    failure: str,
    *,
    executive: str,
    task_level: bool = False,
    plan_suspect: bool = True,
    task: object = None,
) -> StoryState:
    """A failed attempt climbs the escalation ladder: tier 2 once more, then tier 1 twice (re-planned
    on the way up), then the founder — three tries after the first failure (ADR-0016 §5), each
    with the failure before it in hand. Failed means the Inspector's FAIL, or a Worker that could not finish a task
    (Fase 8.5) — which never costs an Inspector run on a half-built story.

    `task_level`: the Worker could not finish one task (a loop, the call limit). The plan is not
    the suspect, so tier 1 takes over that task on the same branch, keeping the tasks done: in
    tamagotchi SP-013, 7 of 9 stories were re-planned from a clean branch after one task looped,
    discarding US$ 1.59 and ~9.4 h of good work (ADR-0037 §6).

    `plan_suspect=False`: the suite was green and only a local check failed (a colour, a
    criterion): the same, tier 1 fixes it on the same branch with no re-plan."""
    state.failure_history.append(failure)
    if task_level and task is not None:
        # One task's failure climbs that task's own ladder (the Worker's `task_attempts`: its base
        # tier twice, then the tiers above), never the story's counters: in SP-027 SF-032's T4,
        # T8 and SF-030B's T5 went to the founder after one try on tier 2, because earlier tasks
        # had spent the story's tier-1 tries (finding 123).
        tries = int((state.extra.get("task_attempts") or {}).get(str(task), 1))
        if (
            tries < CLIMB_ATTEMPT
            and str(task) in (state.extra.get(STRUCTURAL_TASKS_KEY) or [])
            and str(task) not in (state.extra.get(STRUCTURAL_DIAGNOSED_KEY) or [])
        ):
            # something was in the way (the fence, what the self-check still asked for): the
            # same try again stops the same way, so the Architect changes what is in the way
            # before it, once per task; the try stays on its tier (cost analysis of November, C9)
            state.extra.setdefault(STRUCTURAL_DIAGNOSED_KEY, []).append(str(task))
            d = await _diagnosed(ctx, state, failure, allowed=("change", "factory"), task=task)
            if d is not None and d["action"] == "change":
                return _apply_diagnosis(state, d, task, keep_attempts=True)
            if d is not None and d["action"] == "factory":
                state.extra[BRAKE_KEY] = "factory"
                return await block(
                    ctx,
                    state,
                    BlockedReason.PERSISTENT_FAILURE,
                    failure,
                    resume="dev",
                    executive=_honest(executive, state, task),
                )
        if tries == CLIMB_ATTEMPT and str(task) not in (state.extra.get(PRECLIMB_KEY) or []):
            # before a stronger model is paid, the Architect says whether one would help: a fence,
            # a stale test or a task too big stops tier 1 the same way (ADR-0074 §3)
            state.extra.setdefault(PRECLIMB_KEY, []).append(str(task))
            d = await _diagnosed(
                ctx, state, failure, allowed=("climb", "change", "factory"), task=task
            )
            if d is not None and d["action"] == "change":
                return _apply_diagnosis(state, d, task)
            if d is not None and d["action"] == "factory":
                state.extra[BRAKE_KEY] = "factory"
                return await block(
                    ctx,
                    state,
                    BlockedReason.PERSISTENT_FAILURE,
                    failure,
                    resume="dev",
                    executive=_honest(executive, state, task),
                )
        if tries <= 4:
            if tries >= CLIMB_ATTEMPT:  # its next try runs above its base tier
                ctx.emit(
                    "story.escalated",
                    story_id=state.story_id,
                    to_tier="tier1",
                    after_attempts=tries - 1,
                    task_level=True,
                )
            else:
                ctx.emit("story.retry", story_id=state.story_id, tier="tier2", attempt=tries)
            return goto(state, "dev")
        return await failed(
            ctx, state, failure, executive=_honest(executive, state, task), task=task
        )
    if task_level and any(
        int(att) > 4 for att in (state.extra.get("task_attempts") or {}).values()
    ):
        return await failed(ctx, state, failure, executive=_honest(executive, state))
    sched = ctx.config.schedule
    if state.current_tier == "tier2":
        state.attempts_tier2 += 1
        if state.attempts_tier2 < sched.tier2_max_attempts:
            ctx.emit(
                "story.retry", story_id=state.story_id, tier="tier2", attempt=state.attempts_tier2
            )
            return goto(state, "dev")
        state.current_tier = "tier1"
        ctx.emit(
            "story.escalated",
            story_id=state.story_id,
            to_tier="tier1",
            after_attempts=state.attempts_tier2,
            **({"task_level": True} if task_level else {}),
        )
        if task_level or not plan_suspect:
            return goto(state, "dev")
        if "plan" in state.route and not state.extra.get(REPLANNED_KEY):
            # Two failed attempts may mean the plan, not the code: its `files` fence the Worker
            # away from the real cause (`contas` S-005 could not touch the module that broke the
            # test). Once per story, the Architect re-plans with the failures in hand.
            state.extra[REPLANNED_KEY] = True
            state.plan_review_rounds = 0  # the re-plan gets its own gate round (ADR-0026)
            state.extra.pop(FENCE_AMEND_KEY, None)  # a new plan's fence gets its own review
            # and a clean branch: the new plan is not built on the old plan's commits (12.1)
            kept = _fresh_branch(ctx, state, f"{state.story_id}-{state.attempts_tier2}")
            ctx.emit("story.replanned", story_id=state.story_id, kept=kept or None)
            return goto(state, "plan")
        return goto(state, "dev")
    state.attempts_tier1 += 1
    # ADR-0016 §5: three tries after the first failure — one more on tier 2, two on tier 1. A
    # story that was on tier 1 from the start has all three there.
    tier1_limit = sched.tier1_max_attempts + (
        sched.tier2_max_attempts if state.attempts_tier2 == 0 else 0
    )
    if state.attempts_tier1 < tier1_limit:
        ctx.emit("story.retry", story_id=state.story_id, tier="tier1", attempt=state.attempts_tier1)
        return goto(state, "dev")
    conflict = checks_in_conflict(state.failure_history)
    if conflict:  # two of the founder's own checks disagree: his to choose, with their sides
        return await block(
            ctx,
            state,
            BlockedReason.PERSISTENT_FAILURE,
            conflict + "\n\n" + failure,
            resume="dev",
            executive=f"{conflict}\n\n{executive}",
            choices=conflict_choices(state.failure_history) or None,
        )
    return await failed(ctx, state, failure, executive=executive)


DIAGNOSES_KEY = "architect_diagnoses"  # failures the Architect diagnosed here (ADR-0074 §3)
DIAGNOSE_LIMIT = 2  # the third goes to Wonka: by then the Architect is part of the loop
PRECLIMB_KEY = "diagnosed_before_climb"  # tasks the Architect looked at before they climbed
STRUCTURAL_DIAGNOSED_KEY = "diagnosed_structural"  # tasks diagnosed after a structural failure
BRAKE_KEY = "brake"  # why the next stop goes to Wonka: "diagnoses", "factory"
DIAGNOSIS_KEY = "last_diagnosis"


def _measured(
    ctx: EngineContext, state: StoryState, reason: BlockedReason, technical: str
) -> list[str]:
    """Layer 0's facts for the Architect: what the factory measured since the founder's answer."""
    try:
        note = live_note(
            ctx, state.story_id, Live(reason=reason.value, technical=technical, options=[])
        )
    except Exception:  # noqa: BLE001 - the judge reads the attempts without them
        return []
    return [s.fact for s in triage_signals(note)] + [
        f"since the founder's last answer: {note.progress.get('tasks', 0)} task(s) finished, "
        f"{note.progress.get('commits', 0)} commit(s)"
    ]


async def _diagnosed(
    ctx: EngineContext,
    state: StoryState,
    failure: str,
    *,
    allowed: tuple[str, ...],
    task: object = None,
) -> dict[str, Any] | None:
    """The Architect's diagnosis, its spend the story's outside its cap (ADR-0074 §3, §6)."""
    facts = _measured(ctx, state, BlockedReason.PERSISTENT_FAILURE, failure)
    with cost_source_scope(REVIEW_SOURCE):
        d = await ArchitectAgent(ctx).diagnose(state, failure, facts, allowed)
    if d is not None:
        state.extra[DIAGNOSIS_KEY] = d
        ctx.emit(
            "architect.diagnosed",
            story_id=state.story_id,
            action=d["action"],
            why=d["why"][:300],
            task=task,
            allowed=list(allowed),
        )
    return d


def _apply_diagnosis(
    state: StoryState, d: dict[str, Any], task: object = None, *, keep_attempts: bool = False
) -> StoryState:
    """A change the Architect named goes into the plan, or a criterion to the Product Owner, and
    the work gets fresh tries: it is not the same attempt again (ADR-0074 §3). `keep_attempts`:
    a task diagnosed after one structural failure keeps its count, so a second failure after
    the change still reaches the tier above."""
    said = d["change"] or d["why"]
    state.failure_history.append("The Architect diagnosed the failures and changed course: " + said)
    if d["action"] == "criteria":
        state.extra[ALIGN_KEY] = said
    else:
        state.extra[AMEND_KEY] = said
        state.extra[AMEND_SOURCE_KEY] = "diagnosis"
    if task is not None and not keep_attempts:
        state.extra.setdefault("task_attempts", {})[str(task)] = 1
    else:
        state.attempts_tier2 = 0
        state.attempts_tier1 = 0
        state.current_tier = "tier2"
    return goto(state, "dev")


async def failed(
    ctx: EngineContext,
    state: StoryState,
    failure: str,
    *,
    executive: str,
    task: object = None,
) -> StoryState:
    """The ladder is spent. A task that would not finish, or checks that keep failing, go to the
    Architect before the founder (ADR-0074 §3): he changes course, sends a criterion to the
    Product Owner, suspects the factory (Wonka), or says why the founder must decide. The third
    diagnosis of a story is the brake: Wonka. Anything else (money, network, a crash, a merge)
    goes to `block`, whose triage routes it."""
    if cause_of(failure) in (Cause.TASK, Cause.CHECKS):
        n = int(state.extra.get(DIAGNOSES_KEY) or 0)
        if n >= DIAGNOSE_LIMIT:
            state.extra[BRAKE_KEY] = "diagnoses"
        else:
            d = await _diagnosed(
                ctx,
                state,
                failure,
                allowed=("change", "criteria", "factory", "founder"),
                task=task,
            )
            if d is not None:
                state.extra[DIAGNOSES_KEY] = n + 1
                if d["action"] in ("change", "criteria"):
                    return _apply_diagnosis(state, d, task)
                if d["action"] == "factory":
                    state.extra[BRAKE_KEY] = "factory"
                else:
                    return await _founder_after_diagnosis(ctx, state, failure, d, executive)
    return await block(
        ctx, state, BlockedReason.PERSISTENT_FAILURE, failure, resume="dev", executive=executive
    )


async def _founder_after_diagnosis(
    ctx: EngineContext, state: StoryState, failure: str, d: dict[str, Any], measured: str
) -> StoryState:
    """The Architect says the founder must decide: the note carries what was measured, his
    reasons and his recommendation, and "try again" is never the recommended one (ADR-0074 §3)."""
    executive = f"{measured}\n\nO Arquiteto analisou as tentativas: {d['why']}" + (
        f"\n• Como seguir: {d['next_steps']}" if d.get("next_steps") else ""
    )
    if d["options"]:  # a product choice: his options, the first one recommended
        return await block(
            ctx,
            state,
            BlockedReason.PERSISTENT_FAILURE,
            failure,
            resume="dev",
            executive=executive,
            options=d["options"],
        )
    recommend = d.get("recommend")
    choices = [
        Option(
            key="skip",
            label="Deixar para depois (volta ao backlog)",
            recommended=recommend == "skip",
        ),
        Option(key="drop", label="Cancelar esta entrega", recommended=recommend == "drop"),
        Option(key="retry", label="Tentar de novo mesmo assim"),
    ]
    return await block(
        ctx,
        state,
        BlockedReason.PERSISTENT_FAILURE,
        failure,
        resume="dev",
        executive=executive,
        choices=choices,
    )


_CHECK = re.compile(r"^\[([\w:-]+)\] FAIL", re.M)


def checks_in_conflict(history: list[str]) -> str:
    """When the last two tries failed different checks, each fix broke the other rule: say so,
    for the founder to decide which wins. tamagotchi SF-008 (14/10): one try failed a spec
    criterion for using the token colour, the next failed the colour check for using the
    criterion's colour, and the question offered only "try again"."""
    tries = [set(_CHECK.findall(h)) for h in history[-2:]]
    if len(tries) < 2 or not tries[0] or not tries[1] or tries[0] & tries[1]:
        return ""
    before, after = ", ".join(sorted(tries[0])), ", ".join(sorted(tries[1]))
    return (
        f"The last two tries failed different checks: first {before}, then {after}. Fixing one "
        "broke the other, so another try will not settle it: the founder decides which "
        "requirement wins, or changes one of them (a free-text answer)."
    )


# the checks in the founder's words, for the sides of a conflict
CHECK_WORDS = {
    "tests": "os testes automáticos",
    "design": "a comparação com as telas aprovadas",
    "smoke": "a abertura do produto no navegador",
    "hygiene": "a checagem de limpeza do código",
    "run": "o jeito de instalar e abrir o produto",
    "criteria": "os critérios de aceite",
    "acceptance": "a checagem dos critérios de aceite",
}


def conflict_choices(history: list[str]) -> list[Option]:
    """One option per side when the last two tries failed different checks (finding 158,
    SP-030: the question said "you decide which requirement wins" and offered only "try again",
    "later" and "cancel"; the founder had to write the answer). Each side is guidance the team
    gets with the retry; "later" and "cancel" stay."""
    tries = [set(_CHECK.findall(h)) for h in history[-2:]]
    if len(tries) < 2 or not tries[0] or not tries[1] or tries[0] & tries[1]:
        return []
    words = lambda t: " e ".join(CHECK_WORDS.get(c, f"a verificação {c}") for c in sorted(t))  # noqa: E731
    a, b = words(tries[0]), words(tries[1])
    return executable_options(
        [
            f"Vale {a}: ajustar o resto para cumprir isso",
            f"Vale {b}: ajustar o resto para cumprir isso",
        ],
        [GUIDE, GUIDE],
    )


# Why an approved story waits in the merge queue instead of merging on the spot
QUEUE_AHEAD = "approved stories ahead of it are waiting for their merge"
BASE_MOVED = "the base moved since the delivery"
INTEGRATING = "another approved story is being merged"

# how `_diagnose_merge` opens its block: a "try again" on it is still an approved story
MERGE_FAILED_TECHNICAL = "Approved, but merging into the base failed"

MERGE_FAILED_EXECUTIVE = (
    "Você aprovou a entrega, mas não consegui integrá-la à versão principal do produto. "
    "{tried}Preferi pedir sua orientação em vez de arriscar mexer em algo que é seu."
)


async def _bring_up_to_date(ctx: EngineContext, state: StoryState, wt: Worktree) -> str | None:
    """Merge the base into an approved story and re-run the checks that need no model. The
    founder accepted the behaviour on the base it was delivered on; only the combination with
    what landed since is new, so a conflict goes to the Worker (as in `dev`) and the suite and the
    smoke run again — no judge. None: ready to merge (or already up to date). Otherwise why not,
    in English, for the log and the Worker."""
    deployer = DeployerAgent(ctx)
    conflicts = deployer.sync_with_base(state, wt, _sync_refs(ctx, state, wt))
    if conflicts is None:
        return None
    if conflicts and not await _resolve_with_retries(ctx, state, wt, conflicts):
        return "merging the base into the approved story left conflicts unresolved in: " + (
            ", ".join(conflicts[:10])
        )
    ctx.emit("story.brought_up_to_date", story_id=state.story_id, conflicts=len(conflicts))
    # "already failing" moved with the base, as when a story goes back to work
    with ctx.worktrees.base_checkout(wt.base) as base_path:
        state.extra["baseline"] = await InspectorAgent(ctx).baseline(state, wt, at=base_path)
    DeployerAgent(ctx).as_it_lands(state, wt)
    res = await InspectorAgent(ctx).run(state, wt, judge=False)
    if not res.ok:
        return "with the base merged in, the checks failed:\n" + cuts.cut(res.summary, 1500, tail=True)
    return None


async def _merge_after_approval(
    ctx: EngineContext, state: StoryState, wt: Worktree, error: str
) -> StoryState:
    """The head of the merge queue (`engine/merge_queue.py`): an approved story that could not
    go straight into the base — others were queued ahead of it, the base moved since the
    delivery, another merge was running, or the merge failed. The Scheduler runs one queued story
    at a time, in the order approved, and the whole integration holds the merge lock, so nothing
    reaches the base between its checks and its merge (tamagotchi SP-008 had two interleaved,
    each aborting the other's merge in the main checkout).

    First the path that needs no judgement: the base is merged into the story, conflicts go to
    the Worker, the checks run again, and the story is merged. A combination that fails its
    checks goes back to `dev` like a delivery whose rebase conflicted (the founder then sees the
    new delivery); conflicts the Worker could not resolve reach the founder as a conflict. Only a
    git failure that is not a conflict (a lock, a checkout in the way) goes to the Deployer's
    diagnosis, which picks one of GIT_ACTIONS, three tries at most (ADR-0016 §5)."""
    async with MergeLock.for_repo(ctx.worktrees):
        deployer = DeployerAgent(ctx)
        for _ in range(ctx.config.schedule.ops_max_recoveries):
            problem = await _bring_up_to_date(ctx, state, wt)
            if problem:
                dequeue(state.extra)
                return await _approved_back_to_work(ctx, state, problem)
            if ctx.worktrees.behind_base(wt):
                # the last word before the merge: what goes in is exactly what was checked
                continue
            try:
                deployer.merge(state, wt)
            except MergeConflict as exc:  # the base moved again under the checks
                error = str(exc)
                continue
            except MainCheckoutBusy as exc:  # the founder's own edits: his call (27.3.11)
                dequeue(state.extra)
                return await _main_checkout_busy(ctx, state, exc)
            except GitError as exc:
                error = str(exc)[-2000:]
                break
            return _merged(state)
        return await _diagnose_merge(ctx, state, wt, error)


APPROVED_BEFORE_KEY = "approved_before"  # {"at", "head"}: approved, then sent back by the base


def _head(path: Path) -> str:
    import subprocess

    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True, timeout=20
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _story_files_since(path: Path, head: str) -> list[str] | None:
    """The files the story's own commits changed after `head` (merges of the base left out);
    None when git cannot tell, so the founder is asked as usual."""
    import subprocess

    if not head:
        return None
    try:
        out = subprocess.run(
            [
                "git",
                "log",
                "--first-parent",
                "--no-merges",
                "--name-only",
                "--format=",
                f"{head}..HEAD",
            ],
            cwd=path,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    files = sorted({f for f in out.stdout.splitlines() if f and not f.startswith(".loompa/")})
    return files or None


def _merged(state: StoryState) -> StoryState:
    dequeue(state.extra)
    state.extra.pop(CONFLICT_RETRIES_KEY, None)
    state.stage = Stage.DONE
    state.phase = ""
    return state


async def _approved_back_to_work(
    ctx: EngineContext, state: StoryState, problem: str, *, after: str = "approval"
) -> StoryState:
    """An approved story that does not hold up on the current base: its code must change, so it
    is delivered again rather than merged on the strength of an approval of other code. The same
    for a story about to be delivered (`after="delivery"`)."""
    unresolved = problem.startswith("merging the base")
    if (
        not unresolved
        and "dev" in state.route
        and state.extra.get(CONFLICT_RETRIES_KEY, 0) < ctx.config.schedule.ops_max_recoveries
    ):
        state.extra[CONFLICT_RETRIES_KEY] = state.extra.get(CONFLICT_RETRIES_KEY, 0) + 1
        state.failure_history.append(problem)
        if after == "approval" and (wt := ctx.worktrees.get(state.story_id)) is not None:
            # what the founder approved, so the next delivery can say what changed since
            state.extra[APPROVED_BEFORE_KEY] = {"at": now_iso(), "head": _head(wt.path)}
        ctx.emit("story.reintegrating", story_id=state.story_id, after=after)
        return goto(state, "dev")
    return await block(ctx, state, BlockedReason.CONFLICT, problem, resume="review")


async def _main_checkout_busy(
    ctx: EngineContext, state: StoryState, exc: MainCheckoutBusy
) -> StoryState:
    """The founder has unsaved changes in files the approved delivery also changes: merging now
    would mix them, and no model should decide that. The story waits for him (plan 27.3.11)."""
    return await block(
        ctx,
        state,
        BlockedReason.CONFLICT,
        str(exc),
        resume="review",
        message=FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.BLOCKED,
            sender="Deployer Loompa",
            title="A entrega espera você salvar o que está editando",
            context=(
                f"• Na pasta do produto há {len(exc.files)} arquivo(s) com mudanças suas ainda "
                "não salvas no histórico, que esta entrega também muda.\n"
                "• Juntar agora misturaria as duas coisas.\n"
                "• Salve (ou descarte) as suas mudanças nesses arquivos e responda aqui."
            ),
            options=[Option(key="retry", label="Pronto, pode juntar", recommended=True)],
            allow_free_text=False,
        ),
    )


async def _diagnose_merge(
    ctx: EngineContext, state: StoryState, wt: Worktree, error: str
) -> StoryState:
    """A merge into the base that failed for a reason other than a conflict: the Deployer
    diagnoses it and the code runs the action it picks (GIT_ACTIONS), three tries at most — the
    first on its tier, the others on the tier above — before the founder hears of it."""
    deployer = DeployerAgent(ctx)
    if ".gitignore" in error:
        from loompa.design import GITIGNORE_LINES as DESIGN_IGNORES
        from loompa.factory import GITIGNORE_LINES as FACTORY_IGNORES

        try:
            moved = deployer.git.move_factory_ignores({*DESIGN_IGNORES, *FACTORY_IGNORES})
        except GitError:
            moved = False
        if moved:
            ctx.emit("merge.factory_ignores_moved", story_id=state.story_id)
            try:
                deployer.merge(state, wt)
            except GitError as exc:
                error = str(exc)[-2000:]
            else:
                return _merged(state)
    tried = 0
    for n in range(ctx.config.schedule.ops_max_recoveries):
        action = await deployer.diagnose(
            state, wt, "merge the approved story into the base", error, attempt=n
        )
        if action == "ask_founder":
            break
        tried += 1
        try:
            if action == "clean_main_merge":
                deployer.git.abort_base_merge()
            elif action == "resync" and (problem := await _bring_up_to_date(ctx, state, wt)):
                error = problem
                continue
            deployer.merge(state, wt)
        except GitError as exc:
            error = str(exc)[-2000:]
            continue
        return _merged(state)
    said = (
        f"Tentei resolver sozinho {tried} vez(es)"
        + (", incluindo com um modelo de IA mais forte. " if tried >= 2 else ". ")
        if tried
        else ""
    )
    dequeue(state.extra)
    return await block(
        ctx,
        state,
        BlockedReason.PERSISTENT_FAILURE,
        f"{MERGE_FAILED_TECHNICAL}: {error}",
        resume="review",
        executive=MERGE_FAILED_EXECUTIVE.format(tried=said),
    )


async def node_review(ctx: EngineContext, state: StoryState) -> StoryState:
    # the founder's acceptance still holds the merge: delivering this story now would carry a
    # delivery they have not accepted into the base with it (11.5). Waiting is time, not a
    # decision, so nothing reaches the inbox: the story parks and the Scheduler frees its slot.
    rows = rows_by_id(ctx.store, ctx.slug)
    if gone := gone_under(rows, state.story_id):
        # the story it was written on top of left the sprint: its code never reaches the base, so
        # delivering this one as it stands would carry code nobody wants (11.5)
        title = (rows.get(gone) or {}).get("title", gone)
        return await block(
            ctx,
            state,
            BlockedReason.DEPENDENCY,
            f"built on {gone}, which was cancelled or sent back to the backlog",
            resume="review",
            message=FounderMessage(
                factory=ctx.slug,
                story_id=state.story_id,
                kind=MessageKind.BLOCKED,
                sender=MasterAgent.display,
                title="A base desta história saiu do sprint",
                context=with_subject(
                    state.title,
                    f"O trabalho desta história está pronto, mas ele foi escrito em cima de “{title}”: "
                    "entregá-lo agora levaria junto o código que você decidiu não usar.",
                ),
                impact="Nada foi integrado ao produto. As demais frentes seguem normalmente.",
                options=[
                    Option(
                        key="detach",
                        label="Refazer esta história sem a que saiu",
                        recommended=True,
                    ),
                    Option(key="skip", label="Devolver ao backlog"),
                ],
            ),
        )
    waits = merge_gate(rows, state.story_id)
    if waits:
        first = WAIT_KEY not in state.extra
        state.extra[WAIT_KEY] = merge_parked_note(
            waits, f"pronta · aguardando o seu aceite de {', '.join(waits)}"
        )
        state.phase = "review"  # where it resumes when the dependency is merged
        if first:
            ctx.emit("story.waiting", story_id=state.story_id, pending=waits, stage="review")
        return state
    if state.kind in (StoryKind.DESIGN, StoryKind.DOCS):
        await KaizenAgent(ctx).capture(state)
        story = ctx.store.get_story(state.story_id) or {}
        cards = KaizenAgent(ctx).suggested_cards(state)
        if (
            state.kind == StoryKind.DESIGN
            and (state.extra.get(DESIGN_KEY) or {}).get("approved")
            and not cards
        ):
            # the screens are the delivery and the founder approved them already: asking to
            # approve "pieces and screens approved" again was one more message for nothing
            # (tamagotchi SX-001, 15/10)
            state.stage = Stage.DONE
            state.phase = ""
            ctx.emit(
                "story.delivered",
                story_id=state.story_id,
                agent="UX Loompa",
                pr_url=None,
                commits=0,
            )
            return state
        doc_info = state.extra.get("doc") or {}
        summary = state.delivery_summary or (
            f"Documento gravado em .loompa/{doc_info.get('path')}"
            if state.kind == StoryKind.DOCS
            else "Peças e telas de design aprovadas"
        )
        agent_name = "UX Loompa" if state.kind == StoryKind.DESIGN else "Growth Writer"
        msg = compose_delivery_message(
            factory=ctx.slug,
            story_id=state.story_id,
            story_title=state.title,
            summary=summary,
            pr_url=None,
            cost_usd=float(story.get("cost_usd") or 0.0),
            cards=cards,
        )
        ctx.inbox(msg)
        state.blocked_message_id = msg.id
        state.blocked_reason = BlockedReason.DELIVERY
        state.resume_stage = Stage.REVIEW
        state.resume_phase = "review"
        state.stage = Stage.AWAITING_FOUNDER
        ctx.emit(
            "story.delivered",
            story_id=state.story_id,
            agent=agent_name,
            pr_url=None,
            commits=0,
        )
        return state
    wt = _ensure_worktree(ctx, state)
    # read, not popped: the runner checkpoints when the node ends, and a restart in the middle of
    # the integration must come back to it, not deliver the approved story again
    if entry := queued(state.extra):
        return await _merge_after_approval(ctx, state, wt, str(entry.get("why") or ""))
    await KaizenAgent(ctx).capture(
        state
    )  # findings never get lost: sweep what no earlier phase filed
    if ctx.worktrees.behind_base(wt):
        # The base moved since the story was tested. A rebase here used to deliver a combination
        # nobody had run, and the approval then merged it on the spot because the branch already
        # held the base (tamagotchi S-070 broke S-077's offline cache, 08/10). The base goes in
        # the way the merge queue does it, checks and all (ADR-0036 §3).
        if problem := await _bring_up_to_date(ctx, state, wt):
            return await _approved_back_to_work(ctx, state, problem, after="delivery")
    # a reservation only the vision model raised (the page is not what was approved) may be the
    # factory's fault, not the code's: Wonka reads it before the founder is asked to judge it
    if (
        state.qa_verdict == QAVerdict.CONCERNS
        and not state.extra.get(WONKA_KEY)
        and any(is_vision(f) for f in open_findings(state))
        and wonka_room(ctx, state)
    ):
        vision = "; ".join(
            cuts.cut(str(f.get("text", "")), 600) for f in open_findings(state) if is_vision(f)
        )
        await wonka_reads(
            ctx,
            state,
            why="the final review's vision model says the built page differs from the approved screen",
            technical=vision,
        )
    # no rebase: a base that moves after this is caught by the approval (`_merge_now`)
    res = await DeployerAgent(ctx).run(state, wt, rebase=False)
    if not res.ok:
        if (
            "dev" in state.route
            and state.extra.get(CONFLICT_RETRIES_KEY, 0) < ctx.config.schedule.ops_max_recoveries
        ):
            # the base moved while the story was in test: `dev` merges it in and resolves the
            # conflict, then the story is tested again. The founder hears only if that fails.
            state.extra[CONFLICT_RETRIES_KEY] = state.extra.get(CONFLICT_RETRIES_KEY, 0) + 1
            ctx.emit("story.reintegrating", story_id=state.story_id)
            return goto(state, "dev")
        return await block(ctx, state, BlockedReason.CONFLICT, res.summary, resume="review")
    state.extra.pop(CONFLICT_RETRIES_KEY, None)
    if (
        (before := state.extra.pop(APPROVED_BEFORE_KEY, None))
        and (changed := _story_files_since(wt.path, str(before.get("head") or ""))) is not None
        and all(is_test_path(f) for f in changed)
    ):
        # Approved already, and since then only tests changed to hold up on the new base, with
        # the suite green: it goes on without a second question. tamagotchi S-079 (13/10) was
        # approved at 19:21 and asked again at 20:09 for two test files, with no word of why.
        if state.blocked_message_id:
            ctx.store.withdraw_message(state.blocked_message_id)
        ctx.inbox(
            FounderMessage(
                factory=ctx.slug,
                story_id=state.story_id,
                kind=MessageKind.INFO,
                sender=MasterAgent.display,
                title="Entrega aprovada seguiu sem nova pergunta",
                context=with_subject(
                    state.title,
                    "Você já tinha aprovado esta entrega. Para caber na versão principal atual, "
                    "só os testes mudaram, e todos passam; por isso ela seguiu sem perguntar de "
                    "novo.",
                ),
                allow_free_text=False,
            )
        )
        seq = enqueue(state.extra, "approved before; only tests changed since")
        state.blocked_reason = None
        goto(state, "review")
        ctx.emit("merge.queued", story_id=state.story_id, seq=seq, why="approved before")
        return state
    state.blocked_reason = BlockedReason.DELIVERY
    state.resume_stage = Stage.REVIEW
    state.resume_phase = "review"
    state.stage = Stage.AWAITING_FOUNDER
    return state


async def node_research(ctx: EngineContext, state: StoryState) -> StoryState:
    """The Analyst researches the request (repository, memory and, when configured, the web). An
    analytics story is Metrics' (ADR-0055 §3): the product's own data, no web."""
    agent = MetricsAgent if "analytics" in state.markers else AnalystAgent
    res = await agent(ctx).investigate(state)
    if res.blocked_reason:
        return await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            res.blocked_reason,
            options=res.blocked_options,
            resume="research",
        )
    return advance(state)


async def node_report(ctx: EngineContext, state: StoryState) -> StoryState:
    """The Analyst writes the executive research report from the gathered findings."""
    agent = MetricsAgent if "analytics" in state.markers else AnalystAgent
    res = await agent(ctx).report(state)
    if res.blocked_reason:
        return await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            res.blocked_reason,
            options=res.blocked_options,
            resume="report",
        )
    return advance(state)


def _analyst_calls(ctx: EngineContext, state: StoryState) -> list[dict]:
    """The report's calls: the Analyst's, or Metrics' for an analytics story."""
    return ctx.take_calls(state.story_id, agent="Analyst") or ctx.take_calls(
        state.story_id, agent="Metrics"
    )


FIRST_REPORT_KEY = "research_first"  # the report the first review refused, with its flags


def _research_feedback(review: AgentResult) -> str:
    """Every point the review flagged, for the rewrite: the summary keeps five of each."""
    data = review.data or {}
    parts = [
        f"{label}:\n" + "\n".join(f"- {x}" for x in items)
        for label, items in (
            (
                "Claims no cited source supports (support each one or remove it)",
                data.get("unsupported"),
            ),
            (
                "Missing (add it, or say under limitations why it cannot be answered)",
                data.get("missing"),
            ),
        )
        if items
    ]
    if data.get("notes"):
        parts.append(f"Notes: {data['notes']}")
    return "\n\n".join(parts) or review.summary


async def node_research_review(ctx: EngineContext, state: StoryState) -> StoryState:
    """The Product Owner reviews the report (sources, honesty); one rewrite round at most, then
    the concerns travel with the delivery. The founder reads the result: no code, no merge."""
    review = await ProductOwnerAgent(ctx).review_research(state)
    state.research_review_rounds += 1
    found = review.data or {}
    flagged = len(found.get("unsupported") or []) + len(found.get("missing") or [])
    research_md = story_dir(ctx.root, state.story_id).research
    if not review.ok and state.research_review_rounds < 2:
        # the first version is kept: a rewrite that comes back worse is not the one delivered
        state.extra[FIRST_REPORT_KEY] = {
            "text": research_md.read_text(encoding="utf-8") if research_md.is_file() else "",
            "report": dict(state.extra.get("research") or {}),
            "flagged": flagged,
            "summary": review.summary,
        }
        state.hand_off(_research_feedback(review), phase="research_review")
        review_memory.remember(state, "research_review", review.summary)
        ctx.emit("research.rejected", story_id=state.story_id, issues=review.summary[:500])
        ctx.step_outcome(state, "research", "analyst", False, _analyst_calls(ctx, state))
        return goto(state, "research")
    first = state.extra.pop(FIRST_REPORT_KEY, None)
    if not review.ok and isinstance(first, dict) and flagged > int(first.get("flagged") or 0):
        # tamagotchi SR-005 (SP-022, finding 42): the rewrite had 7 claims with no support where
        # the first had 2, and the worse one reached the founder
        if first.get("text"):
            research_md.write_text(first["text"], encoding="utf-8")
        state.extra["research"] = first.get("report") or {}
        review = AgentResult(ok=False, summary=str(first.get("summary") or review.summary))
        ctx.emit(
            "research.kept_first",
            story_id=state.story_id,
            first=int(first.get("flagged") or 0),
            second=flagged,
        )
    report = state.extra.setdefault("research", {})
    if not review.ok:
        report["review_concerns"] = review.summary
        state.review_notes = (state.review_notes + "\n" + review.summary).strip()
    else:
        report.pop("review_concerns", None)
    review_memory.forget(state, "research_review")
    ctx.emit("research.approved", story_id=state.story_id, rounds=state.research_review_rounds)
    ctx.step_outcome(state, "research", "analyst", review.ok, _analyst_calls(ctx, state))
    await KaizenAgent(ctx).capture(state)  # follow-ups become cards the founder decides on
    author = (MetricsAgent if "analytics" in state.markers else AnalystAgent).display
    story = ctx.store.get_story(state.story_id) or {}
    state.delivery_summary = str(report.get("summary") or state.title)
    msg = ctx.inbox(
        compose_research_message(
            factory=ctx.slug,
            story_id=state.story_id,
            story_title=state.title,
            summary=state.delivery_summary,
            recommendation=str(report.get("recommendation") or ""),
            limitations=list(report.get("limitations") or []),
            sources=len(report.get("sources") or []),
            cost_usd=float(story.get("cost_usd") or 0.0),
            cards=KaizenAgent(ctx).suggested_cards(state),
            concerns=str(report.get("review_concerns") or ""),
            sender=author,
        )
    )
    ctx.emit("story.delivered", story_id=state.story_id, agent=author, pr_url=None, commits=0)
    state.blocked_message_id = msg.id
    state.blocked_reason = BlockedReason.DELIVERY
    state.resume_stage = Stage.REVIEW
    state.resume_phase = "research_review"
    state.stage = Stage.AWAITING_FOUNDER
    return state


_SHIPPED = re.compile(
    r"(?<![\w/.-])(?!\.loompa/)(?:[\w-]+/)*[\w-]+\.(?:html?|jsx?|tsx?|css|vue|svelte|py)\b"
    r"|(?<![\w/.-])README(?:\.md)?\b"
)


def _product_files_asked(state: StoryState) -> list[str]:
    """Product files the story's criteria name: a document that ships in the product."""
    found: list[str] = []
    for c in state.acceptance:
        for m in _SHIPPED.findall(c or ""):
            if m not in found:
                found.append(m)
    return found


async def node_write(ctx: EngineContext, state: StoryState) -> StoryState:
    """The Storyteller writes the document (company docs, copy, README, runbooks; ADR-0052)."""
    if shipped := _product_files_asked(state):
        # The document ships in the product (a help page, a link on the home page): the
        # Storyteller writes only under .loompa/, so nothing would reach the product. tamagotchi
        # SF-005 (14/10) wrote two copies of "Como jogar" into the factory's records and the
        # page and its link never existed. It is built as code instead, on the same spec.
        state.kind = StoryKind.CODE
        state.route = build_route(
            StoryKind.CODE, state.complexity, state.autonomy, markers=state.markers
        )
        ctx.emit("story.rerouted", story_id=state.story_id, to="code", files=shipped[:5])
        return goto(state, "plan")
    res = await StorytellerAgent(ctx).write(state)
    if res.blocked_reason:
        return await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            res.blocked_reason,
            options=res.blocked_options,
            resume="write",
        )
    return advance(state)


async def node_docs_review(ctx: EngineContext, state: StoryState) -> StoryState:
    """The Product Owner reviews the document against criteria; one rewrite round at most,
    then concerns travel with the story (ADR-0052)."""
    review = await ProductOwnerAgent(ctx).review_doc(state)
    state.docs_review_rounds += 1
    if not review.ok and state.docs_review_rounds < 2:
        state.hand_off(review.summary, phase="docs_review")
        review_memory.remember(state, "docs_review", review.summary)
        ctx.emit("docs.rejected", story_id=state.story_id, issues=review.summary[:500])
        return goto(state, "write")
    doc = state.extra.setdefault("doc", {})
    if not review.ok:
        doc["review_concerns"] = review.summary
        state.review_notes = (state.review_notes + "\n" + review.summary).strip()
    else:
        doc.pop("review_concerns", None)
    review_memory.forget(state, "docs_review")
    ctx.emit("docs.approved", story_id=state.story_id, rounds=state.docs_review_rounds)
    return advance(state)


def close_resolved(
    ctx: EngineContext, state: StoryState, why: str, *, by: list[str] | None = None
) -> StoryState:
    """End a story without a delivery because what it asks already holds (ADR-0037 §1). It is
    cancelled with an outcome that says so (the sprint report reads it as resolved, not as
    missing work); its worktree goes, its branch and attempts stay for analysis."""
    ProductOwnerAgent(ctx).set_status(state.story_id, Stage.CANCELLED)
    state.extra.pop(RESOLVE_KEY, None)
    state.extra[OUTCOME_KEY] = {
        "kind": "resolved",
        "reason": (why or "")[:500],
        "by": list(by or []),
        "at": now_iso(),
    }
    announce_outcomes(ctx, [(state.story_id, state.title, state.extra[OUTCOME_KEY])])
    state.stage = Stage.CANCELLED
    state.phase = ""
    state.blocked_reason = None
    state.blocked_message_id = None
    state.resume_stage = None
    state.resume_phase = None
    ctx.store.update_story(state.story_id, state=state.model_dump(mode="json"))
    ctx.worktrees.remove(state.story_id)
    forget_resolved(ctx, state.story_id)
    ctx.emit("story.resolved", story_id=state.story_id, by=list(by or []), reason=(why or "")[:300])
    return state


async def _ask_about_empty_plan(
    ctx: EngineContext, state: StoryState, why: list[str]
) -> StoryState:
    """Every task of the plan was withdrawn for touching the factory's records and nothing was
    built: the founder decides, with the re-plan first (ADR-0037 §5, as amended on 11/10)."""
    msg = compose_blocked_message(
        factory=ctx.slug,
        story_id=state.story_id,
        story_title=state.title,
        reason=(
            "O plano desta história ficou sem nenhum passo: os passos que a equipe escreveu "
            "mexiam nos registros internos da fábrica, que não fazem parte do produto, e foram "
            "retirados. Nada foi feito ainda."
        ),
        impact=(
            "A história continua aberta e não foi encerrada. As demais entregas seguem normalmente."
        ),
        options=executable_options(["Refazer o plano, cuidando só do produto e dos testes"]),
    )
    msg.sender = MasterAgent.display
    msg.title = "A história precisa de um plano novo"
    state.plan_ready = False
    return await block(
        ctx,
        state,
        BlockedReason.QUESTION,
        "every plan task withdrawn for touching the factory's records: " + "; ".join(why[:6]),
        resume="plan",
        message=msg,
    )


async def node_resolve(ctx: EngineContext, state: StoryState) -> StoryState:
    """Close a story whose goal already holds (ADR-0037 §1): the founder chose "already resolved",
    or the line watch saw the failures a line card was opened for leave the base. What can be
    checked is checked first: those failures run on the base, and while any still fails the
    founder hears it, instead of a card closed over a red base."""
    ask = state.extra.get(RESOLVE_KEY) or {}
    targets = line_targets(ctx, state.story_id)
    if targets:
        with ctx.worktrees.base_checkout(ctx.worktrees.default_branch()) as path:
            checks = await InspectorAgent(ctx).checks_at(path, lint=False)
        still = sorted(set(targets) & set(checks["failing"]))
        if still:
            state.extra.pop(RESOLVE_KEY, None)
            n = len(still)
            # who thought it was over: the founder's answer, or the team (an amendment, the
            # line). Nothing was closed either way, and the message says so: S-106 read "a
            # história foi encerrada" about a plan the gate had emptied
            who = (
                "Você pediu para encerrar esta história como já resolvida"
                if ask.get("founder")
                else "A equipe concluiu que não havia mais nada a fazer nesta história"
            )
            msg = compose_blocked_message(
                factory=ctx.slug,
                story_id=state.story_id,
                story_title=state.title,
                reason=(
                    f"{who}, mas {n} verificação(ões) automática(s) que a motivaram ainda "
                    "falham na versão principal do produto. Por isso ela continua aberta."
                ),
                impact="Nada foi encerrado. As demais entregas seguem normalmente.",
                options=executable_options(["Seguir com o conserto dessas verificações"]),
            )
            msg.sender = MasterAgent.display
            msg.title = "A história ainda não está resolvida"
            return await block(
                ctx,
                state,
                BlockedReason.QUESTION,
                "asked to close as resolved, still failing on the base: " + "; ".join(still[:8]),
                resume=str(ask.get("resume") or "dev"),
                message=msg,
            )
    return close_resolved(
        ctx,
        state,
        str(ask.get("why") or "encerrada como já resolvida"),
        by=list(ask.get("by") or []),
    )


# --------------------------------------------------------------------- phase registry

register(
    Phase("intake", node_intake, Stage.BACKLOG, owner="master", description="classify, build route")
)
register(Phase("spec", node_spec, Stage.SPEC, owner="product", reviewer="product_owner"))
register(
    Phase(
        "spec_review",
        node_spec_review,
        Stage.SPEC,
        owner="product_owner",
        description="No Invention gate",
    )
)
register(
    Phase(
        "compliance_review",
        node_compliance_review,
        Stage.SPEC,
        owner="compliance",
        description="personal data in the spec: LGPD basis, retention, access, transfers (ADR-0055)",
    )
)
register(Phase("plan", node_plan, Stage.PLAN, owner="architect", reviewer="product_owner"))
register(
    Phase(
        "plan_review",
        node_plan_review,
        Stage.PLAN,
        owner="product_owner",
        description="coverage gate over plan and tasks: checks in code, review by evidence",
    )
)
register(
    Phase(
        "preflight",
        node_preflight,
        Stage.PLAN,
        owner="architect",
        reviewer="product_owner",
        description="brownfield risk report and mitigations before the first commit",
    )
)
register(Phase("dev", node_dev, Stage.DEV, owner="worker", description="DoD checklist per task"))
register(Phase("test", node_test, Stage.TEST, owner="inspector", description="graded QA gate"))
register(Phase("review", node_review, Stage.REVIEW, owner="deployer", reviewer="founder"))
register(
    Phase(
        "resolve",
        node_resolve,
        Stage.TEST,
        owner="inspector",
        description="close a story whose goal already holds, after checking it on the base",
    )
)
register(
    Phase(
        "research",
        node_research,
        Stage.SPEC,
        owner="analyst",
        reviewer="product_owner",
        description="repository, memory and web research; sources checked in code",
    )
)
register(
    Phase(
        "report",
        node_report,
        Stage.DEV,
        owner="analyst",
        reviewer="product_owner",
        description="synthesize findings and write executive research report",
    )
)
register(
    Phase(
        "research_review",
        node_research_review,
        Stage.REVIEW,
        owner="product_owner",
        reviewer="founder",
        description="sources and honesty gate, then the report goes to the founder",
    )
)
register(
    Phase(
        "write",
        node_write,
        Stage.DEV,
        owner="storyteller",
        reviewer="product_owner",
        description="company documents, copy, README or runbooks written in .loompa/",
    )
)
register(
    Phase(
        "docs_review",
        node_docs_review,
        Stage.REVIEW,
        owner="product_owner",
        reviewer="founder",
        description="document reviewed against criteria before founder delivery",
    )
)

NODES: dict[Stage, Node] = {  # legacy view kept for callers that index by stage
    Stage.BACKLOG: node_intake,
    Stage.SPEC: node_spec,
    Stage.PLAN: node_plan,
    Stage.DEV: node_dev,
    Stage.TEST: node_test,
    Stage.REVIEW: node_review,
}


# ----------------------------------------------------------------------------- resume


OPERATIONAL_NOTE = re.compile(
    r"tent(?:ar|e) de novo|crédito|limite da conta|limite de uso|rota ajustad|"
    r"\brele(?:r|ia)\b|nesta tarefa|pode seguir|siga em frente",
    re.I,
)


def back_to_backlog(
    ctx: EngineContext,
    state: StoryState,
    *,
    priority: int | None = None,
    leave_sprint: bool = True,
) -> None:
    """The story leaves the pipeline and waits in the backlog again ("deixar para depois", or
    taken out of a sprint in a meeting). Its branch stays; when a sprint admits it again it
    starts over at its first phase. It leaves the running sprint too: a card waiting in the
    backlog would hold that sprint open forever, and only one sprint runs at a time. A
    cancelled sprint keeps its list as the record of what it held (`leave_sprint=False`)."""
    if leave_sprint:
        board = SprintBoard(ctx.store, ctx.slug)
        running = board.running()
        if running is not None and state.story_id in running.story_ids:
            board.withdraw(state.story_id)
    # what it spent so far is the base of its cap when a sprint takes it again: the new run is
    # measured from there, not stopped at once for what an earlier sprint spent (SP-031: SF-036
    # and SF-038 came back carrying SP-030's spend). The card still shows the whole cost.
    from loompa.finance.story_cap import cap_spent as _spent

    state.extra[CAP_BASE_KEY] = _spent(ctx, state.story_id)
    state.extra.pop(CAP_GRANTS_KEY, None)
    # what the founder said to get a run going (credits, a limit raised, "try again", leave to
    # reread files) was for that run; what he decided about the product stays. SP-032: SF-038
    # came back with nine notes, and an old one made its new spec stop twice (finding 181)
    state.founder_notes = [n for n in state.founder_notes if not OPERATIONAL_NOTE.search(n)]
    po = ProductOwnerAgent(ctx)
    po.set_status(state.story_id, Stage.BACKLOG)
    if priority is not None:
        po.set_priority(state.story_id, priority)
    goto(state, "intake" if not state.route else state.route[0])
    state.stage = Stage.BACKLOG
    state.extra.pop(WAIT_KEY, None)
    state.blocked_reason = None
    state.blocked_message_id = None
    state.resume_stage = None
    state.resume_phase = None


def prerequisite_message(
    ctx: EngineContext, state: StoryState, prereq: dict[str, Any]
) -> FounderMessage:
    """The founder decides what a prerequisite the plan found becomes (ADR-0062 §3)."""
    rows = rows_by_id(ctx.store, ctx.slug)
    what = sanitize_for_founder(str(prereq.get("title") or ""), max_chars=160)
    why = sanitize_for_founder(str(prereq.get("why") or ""), max_chars=500)
    shared = [
        f"{sid} (“{(rows.get(sid) or {}).get('title', sid)}”)"
        for sid in prereq.get("shared_with") or []
    ]
    body = f"Ao planejar, o Arquiteto viu que ela precisa antes de: {what}."
    if why:
        body += f"\n\n{why}"
    if shared:
        body += "\n\nOutros cards também vão precisar disso:\n" + "\n".join(
            f"• {s}" for s in shared
        )
    return FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.BLOCKED,
        sender="Architect Loompa",
        title="Esta história precisa de uma base antes",
        context=with_subject(state.title, body),
        impact="A história fica parada até você decidir; as demais seguem normalmente.",
        options=[
            Option(
                key="unfold",
                label="Criar um card para isso; esta história espera por ele",
                recommended=True,
            ),
            Option(key="inside", label="Fazer dentro desta história"),
            Option(key="skip", label="Deixar para depois (volta ao backlog)"),
            Option(key="drop", label="Cancelar esta entrega"),
        ],
    )


OVERLAP_KEY = "overlap_waits"  # dependencies added only to wait for shared files (ADR-0061)
SPEC_GAPS_KEY = "spec_gaps_accepted"  # what the founder accepted the spec goes on without
async def _ask_where_to_publish(ctx: Any) -> None:
    """A spec gap was putting the product online: that is the publishing flow's, and when the
    product has no platform yet the founder is asked where (once; the Publisher keeps it pending).
    app-batucada SF-014, 23/11: the story stopped twice for the hosting with publishing `local`."""
    if ctx.config.publish.platform not in ("local", "undecided"):
        return
    try:
        from loompa.publishing import Publisher

        await Publisher(ctx).ask_platform()
    except Exception:  # noqa: BLE001 - the story goes on; the question can be asked later
        log.exception("could not ask the founder where to publish")


GAPS_SETTLED_KEY = "spec_gaps_settled"  # the Product Owner already settled this spec's gaps once
SETTLED_KEY = "spec_gaps_settled_answers"  # the gaps the team answered, waiting for the founder's
SETTLED_HANDOFF = (
    "These parts of the request were missing from the spec; each is settled below (gap -> what "
    "the spec says, and where it was decided). Add them and change nothing else: "
)


def spec_questions_message(
    ctx: EngineContext, state: StoryState, gaps: list[dict[str, Any]], settled: int
) -> FounderMessage:
    """The spec's gaps only the founder can decide, as questions with options (Founder, 29/10):
    "redo the spec" with nothing new to say brought the same gap back."""
    ours = (
        f" Os outros {settled} ponto(s) que faltavam a equipe já resolveu pelo seu pedido e pelas decisões do produto."
        if settled
        else ""
    )
    return FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.BLOCKED,
        sender="Product Owner Loompa",
        title=f"{len(gaps)} decisão(ões) de produto antes da especificação",
        context=with_subject(
            state.title,
            "Para fechar a especificação, falta uma escolha que só você pode fazer. Marquei a "
            f"opção que eu escolheria, e você pode escrever outra resposta.{ours}",
        ),
        impact="Só esta história espera; as demais seguem normalmente.",
        options=[
            Option(key="answer", label="Enviar as respostas", recommended=True),
            Option(key="accept", label="Seguir sem essa parte"),
            Option(key="skip", label="Deixar para depois (volta ao backlog)"),
        ],
        questions=[
            Question(
                id=f"g{i}",
                text=sanitize_for_founder(str(g["question"]), max_chars=400),
                why=sanitize_for_founder(str(g.get("why") or ""), max_chars=400),
                options=[
                    Option(
                        key=str(k),
                        label=sanitize_for_founder(str(o["label"]), max_chars=200),
                        recommended=bool(o.get("recommended")),
                    )
                    for k, o in enumerate(g["options"][:4])
                ],
            )
            for i, g in enumerate(gaps)
        ],
    )


def _readable(text: str, limit: int = 320) -> str:
    """One gap for the founder, whole up to `limit` and else cut at a sentence end: 160
    characters left SF-033's two gaps as "o spec remeteu o…" (SP-029, finding 149)."""
    out = sanitize_for_founder(text, max_chars=10_000)
    if len(out) <= limit:
        return out
    head = out[:limit]
    end = max(head.rfind(". "), head.rfind("; "))
    if end >= limit // 2:
        return head[: end + 1]
    return head[: limit - 1].rsplit(" ", 1)[0] + "…"


def spec_gaps_message(
    ctx: EngineContext,
    state: StoryState,
    missing: list[str],
    deferred: list[tuple[int, dict[str, Any]]] = (),
) -> FounderMessage:
    """The spec still misses part of the request after its review rounds (finding 108). Parts the
    spec left for later are asked here too, one decision each (finding 141)."""
    state.extra["spec_gaps"] = missing[:8]
    lines = "\n".join(f"• {_readable(m)}" for m in missing[:5])
    body = (
        "A especificação ainda não cobre uma parte do pedido, mesmo depois das revisões:\n"
        f"{lines}\n\nSe seguir assim, essa parte não será feita nesta entrega."
    )
    if deferred:
        body += "\n\nAlém disso, ela deixou outras partes para depois; escolha abaixo o que fazer com cada uma."
    return FounderMessage(
        decisions=_deferred_decisions(deferred),
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.BLOCKED,
        sender="Product Owner Loompa",
        title="A especificação ainda não cobre o pedido",
        context=with_subject(state.title, body),
        impact="A história espera a sua decisão antes das telas e do plano; as demais seguem.",
        options=[
            Option(key="rewrite", label="Refazer a especificação com essa parte", recommended=True),
            Option(key="accept", label="Seguir sem essa parte"),
            Option(key="skip", label="Deixar para depois (volta ao backlog)"),
        ],
    )


def deferred_message(
    ctx: EngineContext, state: StoryState, parts: list[dict[str, Any]]
) -> FounderMessage:
    """The founder decides what a part of the request the spec left out becomes (finding 82);
    with more than one part, each gets its own decision (finding 141)."""
    lines = "\n".join(f"• {_readable(str(d.get('title') or ''))}" for d in parts)
    body = (
        "Para caber em uma entrega, a especificação deixou de fora uma parte do que foi pedido:\n"
        f"{lines}\n\nSem um card, essa parte não seria feita."
    )
    return FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.BLOCKED,
        sender="Analyst Loompa",
        title="Parte do pedido ficou para depois",
        context=with_subject(state.title, body),
        impact="A história espera a sua decisão antes do plano; as demais seguem normalmente.",
        decisions=_deferred_decisions(_proposed_deferred(state)) if len(parts) > 1 else [],
        options=[
            Option(
                key="unfold",
                label="Criar um card no backlog para essa parte",
                recommended=True,
            ),
            Option(key="inside", label="Fazer tudo dentro desta história"),
            # not "drop": that key cancels the whole story wherever it is answered, and SF-034
            # (SP-028, 23/10) was cancelled when its founder left one part out
            Option(key="leave_out", label="Deixar de fora, sem card"),
        ],
    )


DEFERRED_CHOICES = ("unfold", "inside", "leave_out")


DEFERRED_PLACED_KEY = "deferred_placed"  # titles of the parts the founder's words were read for


async def _place_from_notes(ctx: EngineContext, state: StoryState) -> bool:
    """Place each part left for later that the founder's own words already decide, the way
    `_place_deferred` applies their answer; the rest is asked as before. True when a part goes
    back inside the story, which the spec is then written again for."""
    read = set(state.extra.get(DEFERRED_PLACED_KEY) or [])
    pending = [(i, d) for i, d in _proposed_deferred(state) if str(d.get("title")) not in read]
    state.extra[DEFERRED_PLACED_KEY] = sorted(read | {str(d.get("title")) for _, d in pending})
    placed = await ProductOwnerAgent(ctx).place_deferred(
        state, [str(d.get("title") or "") for _, d in pending]
    )
    if not placed:
        return False
    decisions = {
        f"deferred-{i}": p["choice"]
        for (i, _), p in zip(pending, placed, strict=False)
        if p["choice"] != "ask"
    }
    if not decisions:
        return False
    inside = _place_deferred(ctx, state, FounderAnswer(decisions=decisions), None)
    ctx.emit(
        "spec.deferred_placed",
        story_id=state.story_id,
        placed=sorted(decisions.values()),
        asked=len(pending) - len(decisions),
    )
    if inside:
        state.note(
            "Faça dentro desta história o que a especificação tinha deixado para depois: "
            + "; ".join(inside)
        )
    return bool(inside)


def _proposed_deferred(state: StoryState) -> list[tuple[int, dict[str, Any]]]:
    """The parts left for later the founder has not placed yet, with their place in the list."""
    return [
        (i, d)
        for i, d in enumerate(state.extra.get(DEFERRED_KEY) or [])
        if d.get("status") == "proposed"
    ]


def _deferred_decisions(parts: Any) -> list[Decision]:
    return [
        Decision(
            id=f"deferred-{i}",
            title=sanitize_for_founder(str(d.get("title") or ""), max_chars=160),
            options=[
                Option(key="unfold", label="Criar um card", recommended=True),
                Option(key="inside", label="Fazer nesta história"),
                Option(key="leave_out", label="Deixar de fora"),
            ],
        )
        for i, d in parts
    ]


def _place_deferred(
    ctx: EngineContext, state: StoryState, answer: FounderAnswer, default: str | None
) -> list[str]:
    """Apply the founder's choice to each part left for later: its own decision when the message
    had one, else the message's option (`default`; None leaves the part unplaced). Returns the
    titles to put back inside this story."""
    parts = state.extra.get(DEFERRED_KEY) or []
    said = (answer.text or "").strip()
    unfolded: list[dict[str, Any]] = []
    inside: list[str] = []
    for i, d in _proposed_deferred(state):
        choice = answer.decisions.get(f"deferred-{i}") or default
        if choice == "drop":  # an old message's key for leaving it out
            choice = "leave_out"
        if choice not in DEFERRED_CHOICES:
            continue
        if choice == "unfold":
            d.update(status="unfolded", card=ProductOwnerAgent(ctx).unfold_deferred(state, d, said))
            unfolded.append(d)
        elif choice == "inside":
            d["status"] = "inside"
            # "Fazer tudo dentro desta história" answers the whole message: a rewrite that words a
            # part again is not asked again. One part placed inside is that part only
            if not answer.decisions.get(f"deferred-{i}"):
                d["all"] = True
            inside.append(d["title"])
        else:
            d["status"] = "dropped"
    state.extra[DEFERRED_KEY] = parts
    if unfolded:
        state.note(
            "Ficaram para outros cards, que não fazem parte desta história: "
            + "; ".join(f"{d['card']} ({d['title']})" for d in unfolded)
        )
    return inside


def _drop_gone_dependencies(ctx: EngineContext, state: StoryState) -> list[tuple[str, str]]:
    """Forget the dependencies that were cancelled or went back to the backlog; returns them
    as `(id, title)`. The relation is the Product Owner's to write (ADR-0021)."""
    rows = rows_by_id(ctx.store, ctx.slug)
    gone = plan_gate(rows, state.story_id).gone
    if gone:
        keep = [d for d in deps_of(rows.get(state.story_id)) if d not in gone]
        ProductOwnerAgent(ctx).set_dependencies(state.story_id, keep)
    return [(d, (rows.get(d) or {}).get("title", d)) for d in gone]


def _merge_now(ctx: EngineContext, state: StoryState, wt: Worktree) -> str | None:
    """Merge an approved story on the spot when that cannot jump the queue or skip a check: no
    approved story is waiting ahead of it, its branch already holds the base, and nobody else is
    touching the base. None when merged; otherwise why it goes to the merge queue instead.
    Runs in whichever process took the answer (the dashboard, the CLI, the engine)."""
    if merge_queue(rows_by_id(ctx.store, ctx.slug)):
        return QUEUE_AHEAD
    lock = MergeLock.for_repo(ctx.worktrees)
    if not lock.try_acquire():
        return INTEGRATING
    try:
        if ctx.worktrees.behind_base(wt):
            # what was approved never ran next to what landed since: the queue merges the base
            # in and runs the checks before the merge (tamagotchi SP-008)
            return BASE_MOVED
        DeployerAgent(ctx).merge(state, wt)
    except GitError as exc:
        return str(exc)[-2000:]
    finally:
        lock.release()
    return None


def _back_to_spec(ctx: EngineContext, state: StoryState) -> None:
    """The founder asked for the requirements to be rewritten (ADR-0037 §1): the spec is written
    again with their guidance, then planned and built again, from a clean branch. The amendment
    path could only add tasks to a plan written for the old criteria (tamagotchi S-094)."""
    _fresh_branch(ctx, state, f"{state.story_id}-respec-{len(state.founder_notes)}")
    review_memory.forget(state)  # a new spec from the founder's guidance: a first review again
    state.spec_ready = False
    state.plan_ready = False
    state.spec_review_rounds = 0
    state.spec_check_rounds = 0
    state.plan_review_rounds = 0
    state.tasks_done = []
    state.extra.pop(AMEND_KEY, None)
    # the new plan numbers its tasks from 1 again: the old T3's spent tries would stop the new T3
    # at its first failure
    state.extra.pop("task_attempts", None)
    ctx.emit("story.respec", story_id=state.story_id)
    goto(state, "spec")


FENCE_ASKED_KEY = "fence_asked"  # the files a fence question was about, granted on a yes
_REFUSES = re.compile(
    r"\b(?:desfaz|adi[ae]r?|deixar?\b.*\bfora|manter?\b.*\bsem|n[ãa]o\s+liber|outra hist[óo]ria"
    r"|undo|postpone|leave .* out|keep .* without|do not allow|don't allow)",
    re.I,
)
_ALLOWS = re.compile(
    r"\b(?:liber|autoriz|permit|corrig|atualiz|ajust|pode\b|incluir|allow|update|fix|go ahead)",
    re.I,
)


def _grant_asked_files(
    ctx: EngineContext, state: StoryState, msg: FounderMessage, key: str, guidance: str
) -> None:
    """A yes to a fence question opens exactly the files it was about, in code. The Architect
    inferred them from the founder's words, and "fix the two lines" opened nothing: tamagotchi
    SB-002 stopped at the same place twice (15/10)."""
    asked = state.extra.pop(FENCE_ASKED_KEY, None)
    if not asked:
        return
    chosen = next((o for o in msg.options if o.key.lower() == key), None)
    yes = (chosen is not None and chosen.recommended) or bool(_ALLOWS.search(guidance))
    if not yes or _REFUSES.search(guidance):
        return
    granted = [f for f in asked if f not in state.allowed_paths]
    state.allowed_paths = [*state.allowed_paths, *granted]
    kept = state.extra.setdefault(GRANTED_KEY, [])
    kept.extend(f for f in granted if f not in kept)
    ctx.emit("plan.fence_granted", story_id=state.story_id, files=granted, by="founder")


def _decide_login(ctx: EngineContext, state: StoryState, key: str) -> None:
    """The founder's choice on screens behind the sign-in the review could not open: accepted
    without that check, or a card for the product's test login (their explicit request)."""
    screens = list(state.extra.get(BEHIND_LOGIN_KEY) or [])
    decision = {"screens": screens, "at": now_iso()}
    if key == LOGIN_STORY_OPTION:
        added = ProductOwnerAgent(ctx).add_item(
            "Login de teste local para a revisão das telas restritas",
            "O produto ganha um comando de login de teste no contrato de execução "
            "(loompa.run.yaml, seção login): cria a conta de teste no banco local, entra no "
            "produto servido nesta máquina e grava a sessão no arquivo que a fábrica indica. "
            "A conta fica nos segredos, só por nome. Telas que pediram isso: "
            + ", ".join(screens[:6])
            + f" (entrega {state.story_id}).",
            origin="founder",
        )
        decision.update(choice="story", card=added.story_id)
    else:
        decision["choice"] = "accepted_without_check"
    state.extra[LOGIN_DECISION_KEY] = decision
    ctx.emit("design.login_decided", story_id=state.story_id, **decision)


def apply_founder_answer(
    ctx: EngineContext, state: StoryState, msg: FounderMessage, answer: FounderAnswer
) -> StoryState:
    """Translate an inbox reply into the next stage. Pure state logic, no LLM."""
    key = (answer.option_key or "").lower()
    label = next((o.label for o in msg.options if o.key == answer.option_key), None)
    # the founder's word the note quotes is what its own option carries (S-001, finding 349)
    word = state.extra.pop(FOUNDER_WORD_KEY, None)
    if word and key == FOUNDER_GO_ON:
        label = word
    guidance = " / ".join(x for x in (label, answer.text) if x)
    reason = state.blocked_reason
    state.blocked_message_id = None
    resume = state.resume_phase or (
        {v: k for k, v in _STAGE_OF_PHASE.items()}.get(state.resume_stage)
        if state.resume_stage
        else None
    )
    if key == "drop" and reason == BlockedReason.DEFERRED:
        key = "leave_out"  # a message sent before the key was its own
    if key == "drop":
        ProductOwnerAgent(ctx).set_status(state.story_id, Stage.CANCELLED)
        state.stage = Stage.CANCELLED
        state.phase = ""
        ctx.worktrees.remove(state.story_id)
    elif key == "skip":
        if reason == BlockedReason.DEPENDENCY:
            _drop_gone_dependencies(ctx, state)
        back_to_backlog(ctx, state, priority=SKIPPED_PRIORITY)
    elif key == CHANGE_OPTION and (change := state.extra.pop(CHANGE_KEY, None)):
        # the change an opinion named (the Architect's on cost, Wonka's) reaches the plan, and
        # the work gets fresh tries: it is not the same attempt again (ADR-0074 §4, §5)
        if answer.text and answer.text.strip():
            state.note(answer.text.strip())
        state.extra[AMEND_KEY] = change
        state.failure_history.append("The founder took the suggested change: " + change)
        state.attempts_tier2 = 0
        state.attempts_tier1 = 0
        state.current_tier = "tier2"
        tries = state.extra.get("task_attempts") or {}
        for k, v in list(tries.items()):
            if int(v) > 2:
                tries[k] = 1
        goto(state, resume or "dev")
    elif reason == BlockedReason.INTEGRATION:
        # "wait": the founder accepts one of the deliveries, and the story goes back to the gate,
        # which parks it until then; with one of them merged, it starts from the other's branch
        state.extra.pop(INTEGRATION_KEY, None)
        goto(state, resume or "plan")
    elif reason == BlockedReason.DEPENDENCY:  # "detach": go on without what left the sprint
        for dep, title in _drop_gone_dependencies(ctx, state):
            state.note(
                f"A história {dep} (“{title}”), da qual esta dependia, saiu do sprint: a "
                "especificação deve seguir sem ela."
            )
        state.spec_ready = False
        state.spec_review_rounds = 0
        state.spec_check_rounds = 0
        goto(state, "spec")
    elif reason == BlockedReason.DELIVERY:
        if state.extra.get(BEHIND_LOGIN_KEY) and key in ("approve", LOGIN_STORY_OPTION):
            _decide_login(ctx, state, key)
            key = "approve"
        if key in ("approve", "approved", "ok", "yes", "sim"):
            if answer.text:
                # what the founder wrote on approving (an agreement, a part moved to another
                # story) reaches the stories built on this one: tamagotchi S-017 was approved with
                # "reabrir_app goes to S-018", and S-018 never heard of it
                state.note(f"Ao aprovar: {answer.text.strip()}")
            if waits := merge_gate(rows_by_id(ctx.store, ctx.slug), state.story_id):
                # belt and braces: `review` parks a story whose dependency is not in the base, so
                # this delivery should not exist. If one ever does, the approval is kept and the
                # merge waits for the dependency instead of carrying it along (11.5).
                state.extra[WAIT_KEY] = merge_parked_note(
                    waits, f"aprovada · aguardando a entrega de {', '.join(waits)}"
                )
                state.blocked_reason = None
                state.stage = Stage.REVIEW
                state.phase = "review"
                ctx.emit("story.waiting", story_id=state.story_id, pending=waits, stage="review")
                return state
            wt = ctx.worktrees.get(state.story_id)
            if wt is not None and (why := _merge_now(ctx, state, wt)):
                # approved: it waits for its turn in the merge queue, and `review` integrates and
                # merges it without asking again (ADR-0016 §5, ADR-0029)
                seq = enqueue(state.extra, why)
                goto(state, "review")
                state.blocked_reason = None
                ctx.emit(
                    "merge.queued",
                    story_id=state.story_id,
                    seq=seq,
                    why=why[:200],
                    ahead=len(merge_queue(rows_by_id(ctx.store, ctx.slug))),
                )
                return state
            if wt is None:
                # nothing to merge: approved, it is recorded here (SD-005, SP-036, stayed out of git)
                DeployerAgent(ctx).record_approved(state)
            state.stage = Stage.DONE
            state.phase = ""
        elif state.kind == StoryKind.RESEARCH:
            state.note(guidance or "Founder pediu mais aprofundamento na pesquisa.")
            state.research_review_rounds = 0  # the new report gets its own review rounds
            state.extra.pop(FIRST_REPORT_KEY, None)
            # the founder's words replace the last review's: tamagotchi SR-008 got the old
            # critique as "fix these first" and a third of the lookups, and demoted its findings
            state.handoff.pop("research_review", None)
            goto(state, "research")
        elif state.kind == StoryKind.DESIGN:
            state.note(guidance or "Founder pediu ajustes no design.")
            goto(state, "design")
        elif state.kind == StoryKind.DOCS:
            state.note(guidance or "Founder pediu ajustes no documento.")
            state.docs_review_rounds = 0
            goto(state, "write")
        else:
            state.note(guidance or "Founder pediu ajustes na entrega.")
            goto(state, "dev")
            state.failure_history.append(f"{FOUNDER_CHANGES}: " + (guidance or "(no details)"))
            if guidance and state.acceptance:
                state.extra[ALIGN_KEY] = guidance
            if guidance and "plan" in state.route:
                # the request may need files the plan never listed: the Architect amends it and
                # the Worker does the new tasks, not the whole story again
                state.extra[AMEND_KEY] = guidance
            else:
                state.tasks_done = []
    elif reason == BlockedReason.WAIVER:
        if key == "waive":
            state.qa_verdict = QAVerdict.WAIVED
            state.note("Founder aceitou o risco apontado pelo Inspector.")
            state.learnings.append(
                {
                    "kind": "risk",
                    "title": "Risco aceito pelo Founder",
                    "detail": cuts.cut(state.handoff.get("test", ""), 500),
                }
            )
            goto(state, "review")
        else:  # fix (default)
            if guidance:
                state.note(guidance)
            state.failure_history.append("Inspector found: " + cuts.cut(state.handoff.get("test", ""), 800))
            goto(state, "dev")
    elif reason == BlockedReason.PERSISTENT_FAILURE:
        # "Try again" is not guidance by itself, but what the founder wrote alongside it is.
        note = (answer.text or "").strip() if key == "retry" else guidance
        if note:
            state.note(note)
        state.attempts_tier2 = 0
        state.attempts_tier1 = 0
        state.current_tier = "tier2"
        # a task past its four tries ran one more and stopped again: SF-038B's "try again" came
        # back four times in an hour (28/10). The founder's answer gives it two, on the tiers above
        tries = state.extra.get("task_attempts") or {}
        for k, v in list(tries.items()):
            if int(v) > CLIMB_ATTEMPT:
                tries[k] = CLIMB_ATTEMPT
        goto(state, resume or "dev")
        last = str((state.extra.get(LAST_BLOCK_KEY) or {}).get("fp") or "")
        if key == "retry" and resume == "review" and MERGE_FAILED_TECHNICAL.lower() in last:
            # the delivery was approved before the merge failed: back in the merge queue, not
            # delivered for a second approval (tamagotchi S-053, S-054)
            enqueue(state.extra, "the founder asked to try the merge again")
        if note and state.phase == "dev" and "plan" in state.route:
            # what the founder wrote may withdraw part of the plan: the Architect amends the
            # tasks, or the Worker's self-check keeps asking for it (`contas` S-030)
            state.extra[AMEND_KEY] = note
    elif reason == BlockedReason.PREREQUISITE:  # ADR-0062 §3
        prereq = state.extra.get(PREREQ_KEY) or {}
        said = (answer.text or "").strip()
        if key == "unfold" and prereq:
            card = ProductOwnerAgent(ctx).unfold_prerequisite(state, prereq, said)
            prereq.update(status="unfolded", card=card)
            state.note(
                f"O pré-requisito “{prereq.get('title', '')}” virou a história {card}; esta "
                "história espera por ela e não o constrói."
            )
        else:
            prereq["status"] = "inside"
            state.note(
                f"O pré-requisito “{prereq.get('title', '')}” faz parte desta história: "
                "planeje-o como as primeiras tarefas." + (f" {said}" if said else "")
            )
        state.extra[PREREQ_KEY] = prereq
        goto(state, "plan")
    elif reason == BlockedReason.SPEC_GAPS and msg is not None and msg.questions:
        # the product questions the Product Owner left for the founder (Founder, 29/10)
        from loompa.engine.design_gate import _answers

        settled = list(state.extra.pop(SETTLED_KEY, None) or [])
        # a gap new in the rewrite gets the Product Owner's pass again before it reaches the
        # founder (app-batucada SF-019, 23/11: the mark of the first stop sent it straight to him)
        state.extra.pop(GAPS_SETTLED_KEY, None)
        decided = [] if key == "accept" else _answers(msg, answer, use_defaults=key != "answer")
        # the decision is the founder's note too: the review after the rewrite reads the notes,
        # not this hand-off, and asked the same thing again (SP-043, SF-065, found by Wonka)
        written = (answer.text or "").strip()
        for d in decided:
            if not d.startswith("The founder answered in their own words"):
                state.note(d)
        if written and key != "accept":
            state.note(written)
        state.spec_review_rounds = 1
        review_memory.settled(
            state, "spec_review", settled + [f"{d} (the founder decided)" for d in decided]
        )
        state.hand_off(
            SETTLED_HANDOFF
            + "; ".join(settled + [f"{d} (the founder decided)" for d in decided])
            + (
                ""
                if decided
                else " The founder chose to go on without the parts they were asked about."
            ),
            phase="spec_review",
        )
        goto(state, "spec")
    elif reason == BlockedReason.SPEC_GAPS:  # finding 108
        missing = list(state.extra.pop("spec_gaps", None) or [])
        state.extra.pop(GAPS_SETTLED_KEY, None)  # as above: a new gap is settled before it is asked
        if answer.text and answer.text.strip():
            state.note(answer.text.strip())
        # the parts left for later asked in the same message (finding 141)
        inside = _place_deferred(ctx, state, answer, None)
        if key == "accept" and not inside:
            state.extra[SPEC_GAPS_KEY] = missing
            goto(state, "spec_review")
        else:  # one more round, with only what is missing to fix
            add = ([] if key == "accept" else missing) + inside
            state.spec_review_rounds = 1
            state.hand_off(
                "These parts of the request are still missing; add them and change nothing else: "
                + "; ".join(add),
                phase="spec_review",
            )
            goto(state, "spec")
    elif reason == BlockedReason.DEFERRED:  # finding 82
        said = (answer.text or "").strip()
        # each part may have its own answer (finding 141); the option is for the rest
        inside = _place_deferred(ctx, state, answer, "leave_out" if key == "drop" else key)
        if inside:
            state.note(
                "Faça dentro desta história o que a especificação tinha deixado para depois: "
                + "; ".join(inside)
                + (f". {said}" if said else "")
            )
            # one more review for the rewrite, not two: a reset to 0 paid two more tier-1 rounds
            # on top of every "inside" (SF-030, SP-026, finding 102)
            state.spec_review_rounds = 1
            state.spec_check_rounds = 0
            goto(state, "spec")
        else:
            if said and key not in ("unfold",):
                state.note(said)
            goto(state, "spec_review")
            advance(state)  # the spec was approved: on to what follows its review
    elif reason in (BlockedReason.COST_CAP, BlockedReason.STACK):
        # the decision itself is the answer; only what the founder wrote is guidance
        if answer.text and answer.text.strip():
            state.note(answer.text.strip())
            if state.acceptance:
                # guidance can change what the story must do: the criteria follow it before the
                # work resumes, and a pass paused before it does not go on as if unsaid
                # (app-batucada SF-004, 21/11: a criterion fixed in the founder's words on the
                # cost note stayed in the spec)
                state.extra[ALIGN_KEY] = answer.text.strip()
                revision_mod.forget_paused(ctx.root, state.story_id)

        if reason == BlockedReason.STACK:
            state.extra[STACK_KEY] = "accepted"
        goto(state, resume or "dev")
    elif reason == BlockedReason.CONFLICT:
        # back through `dev`: the base is merged in there and conflicts go to the Worker;
        # retrying the delivery's rebase alone only ever met the same conflict again
        goto(state, "dev" if "dev" in state.route else "review")
    elif reason in DESIGN_REASONS:  # the design gate (ADR-0039)
        apply_design_answer(ctx, state, msg, answer, key, guidance)
    elif action_of(key) == RESOLVED:  # QUESTION: "it is already resolved" (ADR-0037 §1)
        # checked and closed by `resolve`, which runs the failures the story was opened for
        state.extra[RESOLVE_KEY] = {"why": guidance, "resume": resume or "dev", "founder": True}
        goto(state, "resolve")
    elif action_of(key) == REDESIGN and redraw_screens(state, guidance):
        if guidance:  # QUESTION: "the approved screens do not show the product"
            state.note(guidance)
    elif action_of(key) == RESPEC:  # QUESTION: "rewrite the requirements first"
        if guidance:
            state.note(guidance)
        _back_to_spec(ctx, state)
    else:  # QUESTION
        if guidance:
            state.note(guidance)
        if word and key == FOUNDER_GO_ON and state.acceptance:
            # the word can change what the story must do: the criteria follow it first, and a
            # pass paused before it does not go on as if unsaid (as on a cost note)
            state.extra[ALIGN_KEY] = guidance
            revision_mod.forget_paused(ctx.root, state.story_id)
        _grant_asked_files(ctx, state, msg, key, guidance)
        if resume == "intake" and key in {k.value for k in StoryKind}:
            state.kind = StoryKind(key)
            state.extra.setdefault(TRIAGE_KEY, {})["kind"] = key
        goto(state, resume or "spec")
        if state.phase == "intake":
            # an admitted card, as `admit` leaves it: intake's own stage is the backlog, which
            # the scheduler never dispatches; SB-007 (SP-023) sat there after its answer
            state.stage = Stage.SPEC
        if guidance and state.phase == "dev" and "plan" in state.route:
            # the Worker asked because its fence or its tasks did not cover something
            state.extra[AMEND_KEY] = guidance
    state.blocked_reason = None
    state.resume_stage = None
    state.resume_phase = None
    ctx.emit(
        "story.resumed", story_id=state.story_id, stage=state.stage.value, answer=key or "text"
    )
    return state


# the design gate's phases register themselves; imported last, it builds on `block` above
from loompa.engine.design_gate import (  # noqa: E402
    DESIGN_KEY,
    DESIGN_REASONS,
    apply_design_answer,
    gated,
    opens_area,
    place_pieces,
    redraw_screens,
)
