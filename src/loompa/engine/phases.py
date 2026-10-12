"""Phase registry: the pipeline as data (ADR-0006).

A phase is a node function plus who owns it, who reviews it and which kanban stage it projects
to. A story's `route` is an ordered list of phase names decided at intake from its kind and
complexity; the graph edge simply reads `state.phase`. Adding a phase means registering it here
and putting it in a route: no graph surgery.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from loompa.engine.state import Autonomy, Complexity, Stage, StoryKind, StoryState

Node = Callable[..., Awaitable[StoryState]]


@dataclass(frozen=True)
class Phase:
    name: str
    node: Node
    stage: Stage  # kanban column while the phase runs
    owner: str  # agent role that does the work
    reviewer: str | None = None  # agent role that reviews the output (the consumer)
    description: str = ""


PHASES: dict[str, Phase] = {}


class PhaseError(ValueError):
    pass


def register(phase: Phase) -> Phase:
    """Separation of duties (AIOX's `executor != quality_gate`, Fase 7 item 7.4): whoever does
    a phase's work never reviews it. The registry refuses the phase instead of trusting a prompt."""
    if phase.reviewer is not None and phase.reviewer == phase.owner:
        raise PhaseError(f"phase {phase.name!r}: {phase.owner} cannot review its own work")
    PHASES[phase.name] = phase
    return phase


def phase_stage(name: str) -> Stage:
    return PHASES[name].stage if name in PHASES else Stage.BACKLOG


# ---------------------------------------------------------------------------- routes

BASE_ROUTE = ["intake", "spec", "spec_review", "plan", "plan_review", "dev", "test", "review"]
# Research produces knowledge, not code: no worktree, no merge. The Product Owner reviews the
# report, then the founder reads it (`research_review` ends by pausing for the founder).
RESEARCH_ROUTE = ["intake", "research", "research_review"]


def autonomy_for(complexity: Complexity | str, setting: str = "auto") -> Autonomy:
    """The factory's setting wins; `auto` follows the complexity (a plan touching a schema, a
    migration or a contract is lifted to preflight later, in `node_plan`)."""
    if setting and setting != "auto":
        return Autonomy(setting)
    return {
        Complexity.SIMPLE: Autonomy.YOLO,
        Complexity.COMPLEX: Autonomy.PREFLIGHT,
    }.get(Complexity(complexity), Autonomy.STANDARD)


def with_preflight(route: list[str]) -> list[str]:
    """After `plan_review`, not before it: the gate is cheap and a plan it sends back would make
    the pre-flight (a tier-2 call over the plan, its facts and its callers) run twice."""
    if "preflight" in route:
        return route
    anchor = next((p for p in ("plan_review", "plan") if p in route), None)
    if anchor is None:
        return route
    i = route.index(anchor) + 1
    return [*route[:i], "preflight", *route[i:]]


DESIGN_PHASES = ["design", "design_review"]


def with_design(route: list[str]) -> list[str]:
    """The design gate (ADR-0039) after the spec and its review, before the plan."""
    if "design" in route or "plan" not in route:
        return route
    i = route.index("plan")
    return [*route[:i], *DESIGN_PHASES, *route[i:]]


def build_route(
    kind: StoryKind | str,
    complexity: Complexity | str,
    autonomy: Autonomy | str | None = None,
    *,
    design: bool = False,
) -> list[str]:
    """Ordered phases for a story, from its kind, complexity and autonomy; `design` puts the
    screens before the plan (a story that changes what a person sees, ADR-0039)."""
    kind = StoryKind(kind)
    complexity = Complexity(complexity)
    if kind == StoryKind.RESEARCH:
        return list(RESEARCH_ROUTE)
    route = list(BASE_ROUTE)
    if autonomy is not None and Autonomy(autonomy) == Autonomy.PREFLIGHT:
        route = with_preflight(route)
    if (
        complexity == Complexity.SIMPLE
        or (
            kind in (StoryKind.BUGFIX, StoryKind.DEBT, StoryKind.DOCS, StoryKind.UPKEEP)
            and complexity != Complexity.COMPLEX
        )
    ):
        route.remove("spec_review")  # cheap stories: the Inspector gate is enough
    return with_design(route) if design else route


# Legacy stories (persisted before routes existed) resume from their kanban stage.
STAGE_TO_PHASE: dict[Stage, str] = {
    Stage.BACKLOG: "intake",
    Stage.SPEC: "spec",
    Stage.PLAN: "plan",
    Stage.DEV: "dev",
    Stage.TEST: "test",
    Stage.REVIEW: "review",
}


def ensure_route(state: StoryState) -> StoryState:
    if not state.route:
        state.route = build_route(state.kind, state.complexity)
    if not state.phase or state.phase not in state.route and state.phase not in PHASES:
        state.phase = STAGE_TO_PHASE.get(state.stage, state.route[0])
    return state


def goto(state: StoryState, phase: str) -> StoryState:
    """Make `phase` the next thing to run (it may be earlier in the route: retries)."""
    state.phase = phase
    state.stage = phase_stage(phase)
    return state


def advance(state: StoryState) -> StoryState:
    nxt = state.next_phase()
    if nxt is None:
        state.stage = Stage.DONE
        state.phase = ""
        return state
    return goto(state, nxt)
