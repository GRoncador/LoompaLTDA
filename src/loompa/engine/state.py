"""Typed story state persisted at every checkpoint."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Stage(StrEnum):
    BACKLOG = "BACKLOG"
    SPEC = "SPEC"
    PLAN = "PLAN"
    DEV = "DEV"
    TEST = "TEST"
    REVIEW = "REVIEW"
    AWAITING_FOUNDER = "AWAITING_FOUNDER"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


TERMINAL = {Stage.DONE, Stage.CANCELLED}
PAUSED = {Stage.AWAITING_FOUNDER}
KANBAN_COLUMNS = [
    ("BACKLOG", "Backlog"),
    ("TODO", "A fazer"),  # in the sprint, waiting for a slot: computed by the board, never a stage
    ("SPEC", "Planejamento"),
    ("DEV", "Execução"),  # development, tests and the final review (Founder, 29/10)
    ("AWAITING_FOUNDER", "Aprovação"),
    ("DONE", "Concluído"),
]


def kanban_column(stage: str) -> str:
    return {"PLAN": "SPEC", "TEST": "DEV", "REVIEW": "DEV", "CANCELLED": "DONE"}.get(stage, stage)


class BlockedReason(StrEnum):
    QUESTION = "question"  # agent asked for a decision
    PERSISTENT_FAILURE = "persistent_failure"  # escalation ladder exhausted
    DELIVERY = "delivery"  # waiting for founder to approve a delivery
    CONFLICT = "conflict"  # merge conflict with base
    WAIVER = "waiver"  # Inspector found a serious concern the tests do not catch; founder decides
    DEPENDENCY = "dependency"  # a story it depends on was cancelled or left the sprint (ADR-0021)
    # two deliveries it depends on change the same lines and neither is in the base (ADR-0027)
    INTEGRATION = "integration"
    COST_CAP = "cost_cap"  # spent its cap without finishing (finance/story_cap.py)
    STACK = "stack"  # re-planned and still writes code outside the product's language
    # the plan found a prerequisite outside the story: a card of its own, or part of it (ADR-0062)
    PREREQUISITE = "prerequisite"
    # the spec left part of the request for later: a card of its own, or back inside (82)
    DEFERRED = "deferred"
    SPEC_GAPS = "spec_gaps"  # the spec still misses part of the request after its review rounds
    # the design gate (ADR-0039): the visual base to choose, the front-end questions, the screens
    DESIGN_BASE = "design_base"
    DESIGN_LOGO = "design_logo"  # the logo's drafts, in the visual base (ADR-0040)
    DESIGN_QUESTIONS = "design_questions"
    DESIGN = "design"


class StoryKind(StrEnum):
    CODE = "code"
    FEATURE = "code"  # backwards-compatible alias
    BUGFIX = "bugfix"
    RESEARCH = "research"
    DESIGN = "design"
    DOCS = "docs"

    @classmethod
    def _missing_(cls, value: object) -> StoryKind | None:
        if isinstance(value, str) and value.lower() == "feature":
            return cls.CODE
        return None


class StoryMarker(StrEnum):
    SCHEMA = "schema"
    SECURITY = "security"
    INFRA = "infra"
    DEBT = "debt"
    PERSONAL = "personal"  # touches personal data: Compliance reviews the spec (ADR-0055 §1)
    STUDY = "study"  # needs outside facts before the spec: the Analyst researches first (§2)
    ANALYTICS = "analytics"  # measures product usage: a research story owned by Metrics (§3)


# What each kind delivers, one text for every prompt that decides it: the Product Owner when it files
# a card (the id's prefix comes from it, ADR-0049) and the Master's classifier at intake (the route
# comes from it, ADR-0052). The card-filing prompts listed only bugfix and research and said
# "otherwise feature", so tamagotchi's design and report cards were born SF- and became design or
# research only at intake, with the wrong prefix for good (SF-003, SF-006, SF-007, SF-009, 14/10).
KIND_RULE = (
    "`feature` (also written `code`): application code, including a page, help text or README that "
    "ships in the product; `bugfix`: repairs behaviour that already exists and is wrong (never a "
    "cleanup, a refactor, test rework or a new protection the product never had, such as a "
    "content security policy, which are `feature`); `design`: only when the pictures or screen "
    "drawings themselves are the delivery (a logo, a mockup to decide on), with no code; a screen "
    "or animation the product will show is `feature`, and its screens are drawn and approved "
    "before the code anyway; `docs`: the company's own documents (manuals, briefs, runbooks, "
    "copy), not files of the product; `research`: knowledge the founder reads instead of code (a "
    "report, a study, a comparison, a reading of metrics)"
)

STORY_KIND_PREFIX: dict[StoryKind, str] = {
    StoryKind.CODE: "SF",
    StoryKind.BUGFIX: "SB",
    StoryKind.RESEARCH: "SR",
    StoryKind.DESIGN: "SX",
    StoryKind.DOCS: "SD",
}

PREFIX_STORY_KIND: dict[str, StoryKind] = {
    prefix: kind for kind, prefix in STORY_KIND_PREFIX.items()
}
# Historical and alias prefixes map to CODE
PREFIX_STORY_KIND.update({
    "SC": StoryKind.CODE,
    "ST": StoryKind.CODE,
    "SI": StoryKind.CODE,
    "SS": StoryKind.CODE,
    "SU": StoryKind.CODE,
})

_LEGACY_KINDS: set[str] = {"feature", "infra", "security", "upkeep", "debt"}


def story_prefix(kind: StoryKind | str) -> str:
    """Two-letter prefix for a story id from its category (e.g. SF, SB, SR)."""
    if isinstance(kind, str) and kind.upper() in PREFIX_STORY_KIND:
        return kind.upper()
    try:
        k = StoryKind(kind) if isinstance(kind, str) else kind
        return STORY_KIND_PREFIX.get(k, "SF")
    except ValueError:
        return "SF"


class Complexity(StrEnum):
    SIMPLE = "SIMPLE"  # everything on tier2, no spec review
    STANDARD = "STANDARD"
    COMPLEX = "COMPLEX"  # product/review roles lifted to tier1


class Autonomy(StrEnum):
    """Ceremony per story (Fase 7, 7.5)."""

    YOLO = "yolo"  # simple, cosmetic: no spec review, no model self-check per task
    STANDARD = "standard"
    PREFLIGHT = "preflight"  # risk analysis and mitigations before the first commit


class QAVerdict(StrEnum):
    PASS = "PASS"
    CONCERNS = "CONCERNS"  # medium/low findings: delivered, findings feed the Kaizen loop
    FAIL = "FAIL"
    WAIVED = "WAIVED"  # high-severity finding with green tests: founder waives or sends back


class StoryState(BaseModel):
    story_id: str
    title: str
    description: str = ""
    epic: str = ""
    stage: Stage = Stage.BACKLOG
    # Pipeline as data (ADR-0006): the route is an ordered list of phase names decided at
    # intake; `phase` is the phase to run next. `stage` stays the kanban projection.
    kind: StoryKind = StoryKind.CODE
    complexity: Complexity = Complexity.STANDARD
    autonomy: Autonomy = Autonomy.STANDARD
    markers: list[str] = Field(default_factory=list)
    route: list[str] = Field(default_factory=list)
    phase: str = ""
    handoff: dict[str, str] = Field(default_factory=dict)  # phase -> notes for the next phase
    resume_stage: Stage | None = None  # where to continue after the founder answers
    resume_phase: str | None = None
    blocked_reason: BlockedReason | None = None
    blocked_message_id: str | None = None
    founder_notes: list[str] = Field(default_factory=list)  # answers/guidance accumulated

    spec_ready: bool = False
    plan_ready: bool = False
    acceptance: list[str] = Field(default_factory=list)
    allowed_paths: list[str] = Field(default_factory=list)

    worktree: str = ""
    branch: str = ""
    tasks_total: int = 0
    tasks_done: list[int] = Field(default_factory=list)
    commits: list[str] = Field(default_factory=list)

    attempts_tier2: int = 0
    attempts_tier1: int = 0
    current_tier: str = "tier2"
    last_test_summary: str = ""
    failure_history: list[str] = Field(default_factory=list)
    worker_summary: str = ""
    review_notes: str = ""
    spec_review_rounds: int = 0
    spec_check_rounds: int = 0  # the code gate's own round, not the Product Owner's (20.8)
    plan_review_rounds: int = 0
    research_review_rounds: int = 0
    docs_review_rounds: int = 0
    compliance_review_rounds: int = 0
    qa_verdict: QAVerdict | None = None
    qa_findings: list[dict[str, str]] = Field(default_factory=list)  # {id, severity, text}
    pr_url: str | None = None
    merged_sha: str | None = None
    delivery_summary: str = ""

    learnings: list[dict[str, Any]] = Field(default_factory=list)  # {kind, title, detail, process?: bool}
    finding_cards: list[str] = Field(default_factory=list)  # backlog cards this story raised
    extra: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> StoryState:
        """Rebuild the state from a `stories` row; the row's columns win over the JSON blob."""
        data = dict(row.get("state") or {})
        raw_kind = str(data.get("kind") or "").lower()
        if raw_kind in _LEGACY_KINDS:
            data["kind"] = StoryKind.CODE.value
            markers = list(data.get("markers") or [])
            if raw_kind in ("infra", "security", "debt") and raw_kind not in markers:
                markers.append(raw_kind)
            data["markers"] = markers
        data.update(
            {
                "story_id": row["id"],
                "title": row["title"],
                "description": row.get("description", ""),
                "epic": row.get("epic", ""),
                "stage": row["stage"],
            }
        )
        return cls.model_validate(data)

    def has_marker(self, marker: str | StoryMarker) -> bool:
        val = marker.value if isinstance(marker, StoryMarker) else str(marker)
        return val in self.markers

    def add_marker(self, marker: str | StoryMarker) -> None:
        val = marker.value if isinstance(marker, StoryMarker) else str(marker)
        if val not in self.markers:
            self.markers.append(val)

    @property
    def is_terminal(self) -> bool:
        return self.stage in TERMINAL

    @property
    def is_paused(self) -> bool:
        return self.stage in PAUSED

    def note(self, text: str) -> None:
        if text and text not in self.founder_notes:
            self.founder_notes.append(text)

    # ------------------------------------------------------------------ route
    def next_phase(self, after: str | None = None) -> str | None:
        """Phase that follows `after` (default: the current one) in the route."""
        current = after if after is not None else self.phase
        if current in self.route:
            i = self.route.index(current)
            return self.route[i + 1] if i + 1 < len(self.route) else None
        return self.route[0] if self.route else None

    def hand_off(self, text: str, *, phase: str | None = None) -> None:
        if text:
            self.handoff[phase or self.phase] = text.strip()

    def handoff_from(self, *phases: str) -> str:
        return "\n".join(f"[{p}] {self.handoff[p]}" for p in phases if self.handoff.get(p))
