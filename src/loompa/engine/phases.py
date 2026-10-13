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


def phase_stage(name: str, kind: StoryKind | str | None = None) -> Stage:
    k = None
    if kind is not None:
        try:
            k = StoryKind(kind) if isinstance(kind, str) else kind
        except ValueError:
            pass
    if k == StoryKind.DESIGN:
        if name == "design":
            return Stage.DEV
        if name == "design_review":
            return Stage.REVIEW
    if k in (StoryKind.CODE, StoryKind.BUGFIX) and name in ("research", "report"):
        return Stage.SPEC  # a study before the spec is planning, not execution (ADR-0055 §2)
    return PHASES[name].stage if name in PHASES else Stage.BACKLOG


# ---------------------------------------------------------------------------- routes

BASE_ROUTE = ["intake", "spec", "spec_review", "plan", "plan_review", "dev", "test", "review"]
# Research produces knowledge, not code: no worktree, no merge. The Analyst investigates
# under research (SPEC), writes the report under report (DEV), then the Product Owner reviews it
# under research_review (REVIEW) and the founder reads it upon delivery.
RESEARCH_ROUTE = ["intake", "research", "report", "research_review"]
# Design produces approved pictures and screens in .loompa/ (ADR-0052 §3)
DESIGN_ROUTE = ["intake", "spec", "spec_review", "design", "design_review", "review"]
# Docs produces text, company docs, copy and runbooks in .loompa/docs/ (ADR-0052 §3)
DOCS_ROUTE = ["intake", "spec", "spec_review", "write", "docs_review", "review"]


def has_route(kind: StoryKind | str, markers: list[str] | set[str] | None = None) -> bool:
    """Validate whether `kind` is a recognised delivery kind and has a valid route for its markers."""
    try:
        k = StoryKind(kind) if isinstance(kind, str) else kind
    except ValueError:
        return False
    m = set(markers or [])
    # Non-code deliveries (research, design, docs) do not touch repository code,
    # so they have no route for code risks (schema, infra).
    if k in (StoryKind.RESEARCH, StoryKind.DESIGN, StoryKind.DOCS):
        if any(marker in m for marker in ("schema", "infra")):
            return False
    # analytics is research: it measures and reports, and Metrics owns it (ADR-0055 §3)
    return not ("analytics" in m and k != StoryKind.RESEARCH)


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


STUDY_PHASES = ["research", "report"]
COMPLIANCE_PHASE = "compliance_review"


def with_study(route: list[str]) -> list[str]:
    """A study before the spec (ADR-0055 §2): the Analyst researches and writes research.md, and
    the spec is written with it in front of the author. Only routes that have a spec get one."""
    if "spec" not in route or "research" in route:
        return route
    i = route.index("intake") + 1 if "intake" in route else 0
    return [*route[:i], *STUDY_PHASES, *route[i:]]


def with_compliance(route: list[str]) -> list[str]:
    """Compliance reviews the spec of a story that touches personal data, right after the spec's
    own review and before the plan (ADR-0055 §1). The consumer is the plan, so it reads first."""
    if COMPLIANCE_PHASE in route or "spec_review" not in route:
        return route
    i = route.index("spec_review") + 1
    return [*route[:i], COMPLIANCE_PHASE, *route[i:]]


def build_route(
    kind: StoryKind | str,
    complexity: Complexity | str = Complexity.STANDARD,
    autonomy: Autonomy | str | None = None,
    *,
    design: bool = False,
    markers: list[str] | set[str] | None = None,
) -> list[str]:
    """Ordered phases for a story, from its kind, complexity, autonomy and markers (ADR-0052 §3)."""
    kind = StoryKind(kind)
    complexity = Complexity(complexity)
    m = set(markers or [])
    if kind == StoryKind.RESEARCH:
        return list(RESEARCH_ROUTE)
    if kind == StoryKind.DESIGN:
        route = list(DESIGN_ROUTE)
    elif kind == StoryKind.DOCS:
        route = list(DOCS_ROUTE)
    else:
        route = list(BASE_ROUTE)
        # Every story with a spec keeps spec_review (ADR-0052 §3, ADR-0053 §4).
        if (autonomy is not None and Autonomy(autonomy) == Autonomy.PREFLIGHT) or any(
            k in m for k in ("schema", "security", "infra")
        ):
            route = with_preflight(route)
        if design:
            route = with_design(route)
    # the owners of the markers (ADR-0055) apply to every route that has a spec
    if "personal" in m:
        route = with_compliance(route)
    if "study" in m:
        route = with_study(route)
    return route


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
        state.route = build_route(state.kind, state.complexity, markers=state.markers)
    if not state.phase or (state.phase not in state.route and state.phase not in PHASES):
        fallback = state.route[0]
        if state.stage == Stage.DEV and "write" in state.route:
            fallback = "write"
        if state.stage == Stage.DEV and "design" in state.route:
            fallback = "design"
        if state.stage == Stage.DEV and "report" in state.route:
            fallback = "report"
        state.phase = STAGE_TO_PHASE.get(state.stage, fallback)
        if state.phase not in state.route:
            state.phase = fallback
    return state


def goto(state: StoryState, phase: str) -> StoryState:
    """Make `phase` the next thing to run (it may be earlier in the route: retries)."""
    state.phase = phase
    state.stage = phase_stage(phase, state.kind)
    return state


def advance(state: StoryState) -> StoryState:
    nxt = state.next_phase()
    if nxt is None:
        state.stage = Stage.DONE
        state.phase = ""
        return state
    return goto(state, nxt)
