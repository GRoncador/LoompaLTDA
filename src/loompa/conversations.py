"""Conversations: chat sessions with a draft of the backlog and of the sprint (ADR-0010).

A session is where the founder thinks out loud with a Loompa: the Master in a Sprint Meeting
and in a brainstorm (where it calls in the roles the idea needs, ADR-0020), the Product Owner in
the review of a quick story it would not file (ADR-0017). Everything the session produces is a *draft* kept inside the session
(`conversations` table); the stories table is not touched until the founder commits, and then
only through the Product Owner (`ProductOwnerAgent.add_item`, ADR-0008).

The model never writes the draft. It proposes a small list of edits (`add`, `update`, `drop`,
`goal`) and `apply_ops` validates each one in code: unknown references are ignored, titles that
already exist in the backlog become references to the existing card instead of duplicates, and
the text of an existing card can't be rewritten from here. The founder edits the same draft with
the same operations, so the chat and the checkboxes can never disagree.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field

from loompa import cuts
from loompa.backlog import DEFAULT_PRIORITY, Triage, normalize_title
from loompa.comms.executive import short_name
from loompa.config.schema import PublishTarget
from loompa.engine.state import TERMINAL, Stage
from loompa.store import Store, now_iso

MAX_ITEMS = 40  # cards a draft may hold
MAX_TITLE = 120
PROMPT_TURNS = 16  # transcript turns replayed to the model; the draft carries the rest
PROMPT_TURN_CHARS = 1500
FOUNDER_TURN_CHARS = 6000  # a founder's message in a meeting reaches the agents whole up to this
DELIVERED_LIMIT = 30  # delivered stories shown to a meeting, newest first
DELIVERED_SUMMARY_CHARS = 220


class ConversationError(ValueError):
    pass


class ConversationNotFound(ConversationError):
    pass


class ConversationKind(StrEnum):
    MEETING = "meeting"  # Sprint Meeting, led by the Master
    BRAINSTORM = "brainstorm"  # led by the Master, who consults roles; the PO splits it (ADR-0020)
    REVIEW = "review"  # the Product Owner refused a quick story; the founder can clarify (ADR-0017)
    DOCS = "docs"  # Master's chat in documents mode (ADR-0050 §4 e §5)


class MeetingMode(StrEnum):
    """What a Sprint Meeting is about (ADR-0018). With a sprint running the founder chooses."""

    CURRENT = "current"  # adjust the running sprint: cards in or out, restarts, cancel it
    NEXT = "next"  # plan the next sprint: started now, or assembled to wait for the running one


class ConversationStatus(StrEnum):
    OPEN = "open"
    COMMITTED = "committed"
    DISCARDED = "discarded"


class Turn(BaseModel):
    who: Literal["founder", "agent"]
    name: str = ""  # who spoke, for agent turns
    text: str
    changes: list[str] = Field(default_factory=list)  # what the turn did to the draft
    ignored: list[str] = Field(default_factory=list)  # edits that were refused, and why
    at: str = Field(default_factory=now_iso)


class DraftItem(BaseModel):
    """A card in the draft. `story_id` is set when it already exists in the backlog; then the
    key is that id and only its priority and sprint membership can be changed from here."""

    key: str  # D1, D2… for new cards (never reused); the story id for existing ones
    title: str
    description: str = ""
    epic: str = ""  # the group label of cards filed together; `group` in model contracts
    # where the card stands toward the product epics (ADR-0068), checked again in code on filing
    epic_id: str = ""
    epic_fit: str = ""  # "epic" | "outside" | "new" | ""
    epic_why: str = ""  # how the card moves its epic's metric
    new_epic: str = ""  # with fit "new": the epic the founder is asked to create
    priority: int = 3  # 1 urgent … 5 nice to have
    in_sprint: bool = False
    # the founder's own /incluir or /excluir: the Product Owner's proposal keeps it (ADR-0063 §10)
    founder_pick: bool | None = None
    story_id: str | None = None
    origin: str = "founder"
    note: str = ""  # e.g. why the Product Owner held the idea back
    unpin: bool = False  # hand the founder's pinned place back to the Product Owner on commit
    stage: str = ""  # a card of the running sprint: where it is now
    restart: bool = False  # a card of the running sprint starts over from scratch on commit
    restart_reason: str = ""
    # a brainstorm's split (ADR-0020)
    kind: str = ""  # StoryKind value the Product Owner gave the card, "" when it did not say
    ideas: list[str] = Field(default_factory=list)  # the ideas (D1…) the card came from
    amend: str = ""  # with `story_id`: what this brainstorm adds to that waiting card
    depends_on: list[str] = Field(
        default_factory=list
    )  # keys of the cards it needs first (ADR-0021)
    parent: str = ""  # a Sprint Meeting's unfolding: the backlog card it is a prerequisite of


class PmTalk(BaseModel):
    """The Product Manager called into a Sprint Meeting for a new idea (ADR-0062 §2). While it is
    open the PM takes the founder's turns; it ends discarded, or sent to the Product Owner, who
    files what it admits in the backlog. Then the Product Owner takes the meeting back."""

    idea: str = ""  # what the founder brought, in a sentence
    ideas: list[DraftItem] = Field(default_factory=list)  # the PM's cards for the Product Owner
    status: Literal["open", "discarded", "sent"] = "open"
    recommend: Literal["", "send", "discard"] = ""  # the PM's own view; the founder decides
    filed: list[str] = Field(default_factory=list)  # backlog ids the Product Owner filed
    held: list[str] = Field(default_factory=list)  # ideas it did not file, and why
    at_turn: int = 0  # where in the meeting it was called


class Proposal(BaseModel):
    """The Product Owner's sprint proposal in a meeting (ADR-0017): the sprint starts only after
    one, and only with cards it saw."""

    keys: list[str] = Field(default_factory=list)  # the draft's cards when it was made
    reviewed: bool = True  # False: the model could not be asked, the draft went as it was
    at: str = Field(default_factory=now_iso)
    turn: int = -1  # the index of the proposal's own turn in the meeting


class Opinion(BaseModel):
    """A role's preliminary opinion in a brainstorm (ADR-0020): points of attention, cost,
    benefit and counterpoints, never an acceptance of the idea. The founder can set one aside;
    the Master then stops weighing it."""

    key: str  # O1, O2…
    role: str
    name: str
    question: str
    summary: str = ""
    attention: list[str] = Field(default_factory=list)
    cost: str = ""
    benefit: str = ""
    counterpoints: list[str] = Field(default_factory=list)  # e.g. "goes against decision X"
    sources: list[str] = Field(default_factory=list)  # URLs a web tool returned, or repo paths
    asked_by: Literal["master", "founder"] = "master"
    failed: bool = False  # the role could not be asked; nothing in it is an opinion
    dismissed: bool = False
    at: str = Field(default_factory=now_iso)


class EpicIdea(BaseModel):
    """An epic a brainstorm creates at the first OK (ADR-0072): not an idea to build, so the
    Product Owner never splits it into cards. `cards` are backlog cards it gathers; `epic_id` is
    set once the epic exists, so a retry or a second OK never creates it twice."""

    key: str  # EP1, EP2… (never reused)
    name: str
    goal: str = ""
    metric: str = ""
    cards: list[str] = Field(default_factory=list)
    epic_id: str = ""


class Approval(BaseModel):
    """The founder's first OK on a brainstorm's direction (ADR-0020)."""

    direction: str = ""
    ideas: list[str] = Field(default_factory=list)  # the idea keys it covered
    reviewed: bool = True  # False: the Product Owner could not split it, one card per idea
    at: str = Field(default_factory=now_iso)


class StackOption(BaseModel):
    """One stack the Architect proposes at a greenfield kickoff (plan 10.10)."""

    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    test_frameworks: list[str] = Field(default_factory=list)
    test_command: str = ""
    lint_command: str = ""
    summary: str = ""  # pt-BR, one line the founder reads
    reason: str = ""  # pt-BR: why this one for this product
    # ADR-0089: what running it costs a month at the first users' scale (None: not estimated)
    monthly_cost_usd: float | None = None
    cost_note: str = ""  # pt-BR: what the estimate counts


class GuideStep(BaseModel):
    """One step of the guided opening (ADR-0089), derived from the draft in code."""

    key: str
    title: str  # pt-BR
    done: bool = False
    skipped: bool = False
    optional: bool = False
    current: bool = False


class Choice(BaseModel):
    """A question the host asked with answers to click (ADR-0089); typing stays possible."""

    text: str
    options: list[str] = Field(default_factory=list)
    multi: bool = False
    # False: the answer goes with the founder's own words (the opening's first question asks for
    # the idea and where it stands), so a click fills the text box instead of sending it alone
    send: bool = True


class Kickoff(BaseModel):
    """The opening of a factory with no card yet (plan 10.10): what the brainstorm must settle
    before the first OK, on top of its direction and ideas (the v1 features, or for a product
    that already exists, what comes next)."""

    vision: str = ""  # what it is, for whom, the problem it solves
    out_of_v1: list[str] = Field(default_factory=list)
    # a product that already exists (brownfield): its stack is detected, not chosen; the host
    # reads the repository and writes what the product does today; a commercial one says its phase
    existing: bool = False
    portrait: str = ""
    phase: str = ""
    stacks: list[StackOption] = Field(default_factory=list)  # 1 = recommended, 2 = alternative
    chosen: int | None = None  # 1-based index into `stacks`, the founder's pick
    applied: bool = False  # the first OK wrote the stack into the factory
    # the guided opening (ADR-0089): the product plan built with the founder, step by step
    commercial: bool = False  # the factory's kind when the opening began
    canvas: dict[str, str] = Field(default_factory=dict)  # opening_guide.CANVAS keys, pt-BR
    hypotheses: list[str] = Field(default_factory=list)  # "acreditamos que X; saberemos por Y"
    # the phases' goals and exits as the founder set them: {phase: {goal, exit_criterion,
    # metric, target, deadline, budget_usd}}; `phase` above is where the product starts
    phase_plan: dict[str, dict[str, Any]] = Field(default_factory=dict)
    skipped: list[str] = Field(default_factory=list)  # optional steps left for later
    # the viability step: {monthly_cost_usd, build_cost_usd, price_usd, price_unit, note}; the
    # break-even is computed in code from it (opening_guide.break_even)
    viability: dict[str, Any] = Field(default_factory=dict)
    brand_known: bool = False  # an existing product whose brand document is written already
    discovered: bool = False  # the market discovery already ran in this opening
    # the discovery's competitors (the Analyst's opinion, pt-BR), saved with the plan on the
    # second OK; inside an opening the discovery sends nothing to the inbox (founder, 20/11)
    competitors: str = ""
    steps: list[GuideStep] = Field(default_factory=list)  # derived in code on every save

    def stack(self) -> StackOption | None:
        if self.chosen is None or not 1 <= self.chosen <= len(self.stacks):
            return None
        return self.stacks[self.chosen - 1]


GROOM_ACTIONS = ("retire", "merge", "split", "link")
FACTORY_ORIGINS = (
    "kaizen",
    "upkeep",
)  # cards the factory filed itself; every other origin is the founder's


class GroomProposal(BaseModel):
    """One change the Product Owner proposes to a waiting card when it grooms the backlog at a
    Sprint Meeting (ADR-0038). A card the factory filed is confirmed by the Master and lands in the
    draft at once; a card that came from the founder, or one the Master held, waits for the
    founder's answer. Either way nothing leaves the backlog until the meeting is saved."""

    ref: str  # the card: S-074
    action: str  # retire | merge | split | link (ADR-0068: an orphan card meets the epics)
    reason: str = ""  # for the founder, plain words
    into: str = ""  # merge: the waiting card that takes this one's content
    parts: list[dict[str, str]] = Field(default_factory=list)  # split: [{"title", "description"}]
    founder: bool = False  # only the founder answers it (the founder's card, or held by the Master)
    held: str = ""  # the Master's reason when it did not confirm a change to a factory card
    accepted: bool | None = None  # None: waiting for the founder; True: in the draft; False: no
    keys: list[str] = Field(default_factory=list)  # draft keys this proposal added (split parts)
    pulled: bool = False  # merge: the target was pulled into the draft by this proposal
    epic_id: str = ""  # link: the epic, or "" with fit "outside"
    fit: str = ""  # link: "epic" | "outside"


class DocEdit(BaseModel):
    """A change to a direction document the host proposed in the conversation (ADR-0080): the
    founder applies it (the file changes at once, with a commit), adjusts it or discards it.
    `sections` carry the current text as `before`, read from the file, and the new one."""

    id: str
    doc: str
    sections: list[dict[str, str]] = Field(default_factory=list)
    why: str = ""
    decision: str = ""  # a product decision's title: applied, it gets a PD-NNN record
    status: str = "pending"  # pending | applied | discarded | stale
    version: int = 0  # the document's version once applied
    commit: str = ""
    decision_id: str = ""
    error: str = ""
    # what else the change touches (the impact check, ADR-0080 §5): each with its own Aplicar
    impact: list[dict[str, Any]] = Field(default_factory=list)


class Draft(BaseModel):
    goal: str = ""
    items: list[DraftItem] = Field(default_factory=list)
    # the Product Owner's pages several cards share, by draft key, in build order (ADR-0093 §1)
    pages: list[dict[str, Any]] = Field(default_factory=list)
    next_key: int = 1
    proposal: Proposal | None = None  # meetings
    review: Triage | None = None  # review conversations: the Product Owner's latest reading
    sprint_id: str = ""  # the sprint the meeting is about (running, or the one being assembled)
    members: list[str] = Field(default_factory=list)  # the running sprint's cards when it opened
    # the members came in with their relations, so the draft's are theirs to apply (a meeting
    # opened before they did would otherwise wipe what the cards depend on)
    members_deps: bool = False
    cancel_sprint: bool = False  # a meeting about the running sprint: call it off on commit
    cancel_reason: str = ""
    # a brainstorm opened from an epic (ADR-0068 §4): its cards are born in it, not by the model
    focus_epic: str = ""
    # the founder's answer, before the first OK, to "this direction looks like an epic"
    # (ADR-0071): "new" (an epic was created from it and is the focus), "existing" (an open epic
    # became the focus) or "none" (no new epic: a card the PO reads as a new bet stays outside)
    epic_choice: str = ""
    # epics the brainstorm creates when the founder saves it, apart from the ideas (ADR-0072,
    # ADR-0079: no longer at the first OK, which left tamagotchi's E-007 behind in C-106)
    epics: list[EpicIdea] = Field(default_factory=list)
    next_epic: int = 1
    # open portfolio epics the brainstorm changes on save (ADR-0079): epic id -> the fields
    # ("name", "goal", "metric") or {"status": "dropped"}. C-106 said "edito o E-004" and could not
    epic_edits: dict[str, dict[str, str]] = Field(default_factory=dict)
    # what the host or the Product Owner asked the founder and is still unanswered (ADR-0079):
    # an OK over them asks first; C-106 was saved over three open questions
    questions: list[str] = Field(default_factory=list)
    choices: list[Choice] = Field(default_factory=list)  # the questions with clickable answers
    # backlog cards the founder wants gone (obsolete, unwanted): story id -> reason. The Product
    # Owner cancels them on commit (tamagotchi SP-002: "S-010 is obsolete" had no op at all)
    retire: dict[str, str] = Field(default_factory=dict)
    # cancelled cards the founder wants back in the backlog (SP-027, finding 121): story id -> why
    restore: dict[str, str] = Field(default_factory=dict)
    # waiting cards whose epic the meeting sets (ADR-0068): story id -> {"epic_id", "fit", "why"}
    relink: dict[str, dict[str, str]] = Field(default_factory=dict)
    # the Product Owner's grooming of the waiting backlog, once per meeting (ADR-0038)
    grooming: list[GroomProposal] = Field(default_factory=list)
    groomed: bool = False
    # a brainstorm (ADR-0020): the ideas are `items` until the founder approves the direction,
    # then the Product Owner's split into cards waits in `split` for the second OK
    direction: str = ""
    ready: bool = False  # the Master thinks the direction is clear enough to approve
    consults: list[Opinion] = Field(default_factory=list)
    next_opinion: int = 1
    approved: Approval | None = None
    split: list[DraftItem] | None = None
    kickoff: Kickoff | None = None  # a greenfield factory's opening brainstorm (plan 10.10)
    # the founder's decision about publishing (plan 18.2, ADR-0044 §2): {"platform", "reason",
    # "budget"}; applied by `Publisher.decide` when the conversation is saved, never in a turn
    publish: dict[str, Any] = Field(default_factory=dict)
    # technologies the founder wants studied for adoption (plan 19.1, ADR-0046):
    # [{"technology", "area", "why"}]; each opens an adoption epic when the conversation is saved
    adopt: list[dict[str, Any]] = Field(default_factory=list)
    # a Sprint Meeting (ADR-0062): the Product Owner thinks what the founder said is a new idea
    # for the Product Manager (`pm_offer`), and the PM's part of the meeting once called (`pm`)
    pm_offer: str = ""
    pm: PmTalk | None = None
    pm_talks: list[PmTalk] = Field(default_factory=list)  # the ones that ended, for the record
    # direction documents the conversation changes on the founder's confirmation (ADR-0080)
    doc_edits: list[DocEdit] = Field(default_factory=list)
    next_doc_edit: int = 1

    def pm_open(self) -> bool:
        return self.pm is not None and self.pm.status == "open"

    def opinions(self) -> list[Opinion]:
        """The opinions still in play (not set aside by the founder, not failed)."""
        return [o for o in self.consults if not o.dismissed and not o.failed]

    def reopen(self) -> bool:
        """Back from the split to the conversation: the first OK no longer stands."""
        was = self.approved is not None or self.split is not None
        self.approved, self.split = None, None
        return was

    def joining(self) -> list[DraftItem]:
        """Cards that would join the running sprint (it had them not when the meeting opened)."""
        return [i for i in self.in_sprint() if i.story_id not in self.members]

    def find(self, ref: str) -> DraftItem | None:
        ref = ref.strip().lower()
        return next((i for i in self.items if i.key.lower() == ref), None)

    def in_sprint(self) -> list[DraftItem]:
        return [i for i in self.items if i.in_sprint]


class Conversation(BaseModel):
    id: str
    factory: str
    kind: ConversationKind
    status: ConversationStatus = ConversationStatus.OPEN
    mode: MeetingMode | None = None  # meetings only; None until the founder chooses
    title: str = ""
    turns: list[Turn] = Field(default_factory=list)
    draft: Draft = Field(default_factory=Draft)
    limits: list[str] = Field(default_factory=list)  # declared by code, e.g. "no web search"
    result: dict[str, Any] = Field(default_factory=dict)  # what the commit did
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = ""

    @property
    def open(self) -> bool:
        return self.status == ConversationStatus.OPEN


@dataclass
class CommitResult:
    """What committing a session did to the backlog and the sprint."""

    created: list[str] = field(default_factory=list)  # cards that did not exist before
    existing: list[str] = field(default_factory=list)  # cards that were already there
    held: list[dict[str, str]] = field(default_factory=list)  # ideas the Product Owner kept out
    skipped: list[str] = field(default_factory=list)  # sprint picks that could not join
    sprint_id: str | None = None
    # a meeting about the running sprint (ADR-0018)
    joined: list[str] = field(default_factory=list)
    withdrawn: list[str] = field(default_factory=list)
    restarted: list[str] = field(default_factory=list)
    amended: list[str] = field(default_factory=list)  # waiting cards a brainstorm added to
    retired: list[str] = field(default_factory=list)  # backlog cards cancelled by the meeting
    restored: list[str] = field(default_factory=list)  # cancelled cards back in the backlog

    def as_dict(self) -> dict[str, Any]:
        return {
            "created": self.created,
            "existing": self.existing,
            "held": self.held,
            "skipped": self.skipped,
            "sprint_id": self.sprint_id,
            "joined": self.joined,
            "withdrawn": self.withdrawn,
            "restarted": self.restarted,
            "amended": self.amended,
            "retired": self.retired,
            "restored": self.restored,
        }


# ---------------------------------------------------------------------------- open cards


@dataclass(frozen=True)
class OpenCard:
    id: str
    title: str
    stage: str
    priority: int  # 1-5
    epic: str = ""
    origin: str = "founder"
    epic_id: str = ""
    epic_fit: str = ""
    pinned: bool = False  # the founder dragged it into place
    kind: str = ""
    depends_on: tuple[str, ...] = ()

    @property
    def waiting(self) -> bool:
        return self.stage == Stage.BACKLOG


@dataclass(frozen=True)
class DeliveredCard:
    """A story the factory delivered and the founder approved: what the product does today."""

    id: str
    title: str
    summary: str = ""
    kind: str = ""
    older: bool = False  # past the newest `DELIVERED_LIMIT`: listed by id and title only


def to_scale(stored: int) -> int:
    """Stored priorities are 100-500 (`priority * 100`); drafts speak 1-5."""
    return max(1, min(5, round((stored or DEFAULT_PRIORITY) / 100)))


def from_scale(priority: int) -> int:
    return max(1, min(5, priority)) * 100


# ------------------------------------------------------------------------------- the ops


@dataclass
class OpsReport:
    changes: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    cycles: list[str] = field(default_factory=list)  # relations refused for closing a cycle


def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "sim", "não", "nao"):
        return value.strip().lower() in ("true", "sim")
    return None


def _prio(value: Any) -> int | None:
    try:
        return max(1, min(5, int(value)))
    except (TypeError, ValueError):
        return None


def _text(raw: Mapping[str, Any], key: str, limit: int) -> str | None:
    value = raw.get(key)
    return None if value is None else str(value).strip()[:limit]


def apply_ops(
    draft: Draft,
    ops: list[Any],
    cards: Mapping[str, OpenCard],
    *,
    origin: str = "founder",
    current: bool = False,
    brainstorm: bool = False,
    docs_chat: bool = False,
    unfold_only: bool = False,
    delivered: frozenset[str] = frozenset(),
    by_model: bool = False,
    epics: Mapping[str, str] | None = None,
) -> OpsReport:
    """Validate and apply edits to `draft`. Nothing here raises for bad input from a model: a
    malformed or unknown operation is reported in `ignored` and skipped. `current` is a meeting
    about the running sprint, the only draft where a card restarts or the sprint is cancelled.
    In a `brainstorm` nothing goes into a sprint, the goal is the direction of the idea, and an
    opinion can be set aside (ADR-0020). With `unfold_only` (a Sprint Meeting, ADR-0062) a new
    card comes in only as the prerequisite of a backlog card, and publishing or adopting a
    technology is a new idea, for the Product Manager. `by_model`: the ops come from a model's
    turn, not from the founder's own edit: a card leaving the backlog becomes a proposal the
    founder answers, and only the founder answers one (SP-027, finding 120). `epics` are the open
    portfolio epics (id -> name) a brainstorm may change on save (ADR-0079)."""
    report = OpsReport()
    is_docs = docs_chat or origin == "docs_chat"
    by_title = {normalize_title(c.title): c for c in cards.values()}
    for raw in ops:
        if not isinstance(raw, dict):
            continue
        op = str(raw.get("op") or raw.get("action") or "").strip().lower()
        if (brainstorm or is_docs) and "in_sprint" in raw:
            raw = {
                k: v for k, v in raw.items() if k != "in_sprint"
            }  # brainstorm and docs chat end in the backlog
        if brainstorm and op in ("direction", "goal"):
            text = (_text(raw, "text", 1200) or _text(raw, op, 1200) or "").strip()
            if text != draft.direction:
                draft.direction = text
                report.changes.append("rumo atualizado" if text else "rumo removido")
            continue
        if brainstorm and op in ("dismiss", "restore"):
            _dismiss(draft, raw, op == "dismiss", report)
            continue
        if brainstorm and op == "epic":
            if _ref(raw).upper() in (epics or {}) or str(raw.get("epic_id") or "").strip():
                _epic_edit(draft, raw, epics or {}, report)
            else:
                _epic_idea(draft, raw, cards, report)
            continue
        if op == "choose_stack":
            _choose_stack(draft, raw, report)
            continue
        if op == "skip_step":  # the founder leaves an optional step of the opening for later
            if by_model or draft.kickoff is None:
                report.ignored.append("só o Founder deixa uma etapa da abertura para depois")
                continue
            from loompa.opening_guide import skip

            try:
                report.changes.append(skip(draft, str(raw.get("step") or "").strip()))
            except ValueError as exc:
                report.ignored.append(str(exc))
            continue
        if unfold_only and op in ("publish", "adopt"):
            report.ignored.append(NEW_IDEA_NOTE)
            continue
        if unfold_only and op == "add":
            _unfold(draft, raw, by_title, origin, report, cards)
            continue
        if op == "publish":
            _publish(draft, raw, report)
            continue
        if op == "adopt":
            _adopt(draft, raw, report)
            continue
        if op == "add":
            _add(
                draft,
                raw,
                by_title,
                origin,
                report,
                noun="proposta de documentação" if is_docs else ("ideia" if brainstorm else "história"),
                cards=cards,
            )
        elif op in ("update", "set"):
            _update(draft, raw, cards, report, delivered)
        elif op in ("drop", "remove"):
            _drop(draft, raw, report)
        elif op in ("restart", "cancel_sprint", "keep_sprint") and not current:
            report.ignored.append("isso só vale numa reunião sobre o sprint em andamento")
        elif op == "restart":
            _restart(draft, raw, report)
        elif op == "cancel_sprint":
            draft.cancel_sprint = True
            draft.cancel_reason = (_text(raw, "reason", 300) or "").strip()
            report.changes.append("o sprint em andamento será cancelado ao aplicar")
        elif op == "keep_sprint":
            if draft.cancel_sprint:
                report.changes.append("o sprint em andamento continua")
            draft.cancel_sprint, draft.cancel_reason = False, ""
        elif op == "retire" and brainstorm and by_model:
            # a proposal the founder answers in the panel (ADR-0079): C-106's Product Owner wrote
            # "retiro os quatro cards" with no way to, and all four stayed
            propose_retire(draft, raw, cards, report)
        elif op == "restore":
            ref = _ref(raw).upper()
            if not ref or ref in cards:
                report.ignored.append(f"{ref or 'esse card'} não foi cancelado: está no backlog")
            else:
                draft.restore[ref] = (_text(raw, "reason", 300) or "").strip()
                report.changes.append(f"{ref} volta ao backlog ao aplicar, se saiu numa limpeza")
        elif op == "retire" and by_model:
            propose_retire(draft, raw, cards, report)
        elif op in ("retire", "unretire"):
            _retire(draft, raw, cards, op == "retire", report)
        elif op == "groom" and by_model:
            report.ignored.append(FOUNDER_ANSWERS_GROOMING)
        elif op == "groom":
            _groom(draft, raw, cards, report)
        elif op == "goal":
            # cut at a word with "…", and with room: at 200 characters mid-word the meeting showed
            # "…segurança da página e manute" (tamagotchi C-053, 15/10)
            from loompa.comms.executive import clip

            goal = clip(_text(raw, "text", 2000) or _text(raw, "goal", 2000) or "", 400)
            draft.goal = goal
            report.changes.append(f"meta do sprint: {goal}" if goal else "meta do sprint removida")
        else:
            report.ignored.append(f"operação desconhecida: {op or '(vazia)'}")
    return report


PUBLISH_WORDS = {
    "local": "o produto fica só no computador",
    "undecided": "o produto vai para a internet; a plataforma será escolhida",
    "firebase": "o produto será publicado no Firebase",
    "cloudflare": "o produto será publicado na Cloudflare",
}


def _publish(draft: Draft, raw: dict[str, Any], report: OpsReport) -> None:
    """Where the product goes (plan 18.2): only the catalogue, `local` or `undecided`. Applied
    on commit; `{"op": "publish", "platform": ""}` takes it back."""
    platform = str(raw.get("platform") or "").strip().lower()
    if not platform:
        if draft.publish:
            report.changes.append("decisão de publicação retirada")
        draft.publish = {}
        return
    if platform not in get_args(PublishTarget):
        # a platform the factory does not know yet: studied for adoption, never refused (ADR-0046)
        _adopt(
            draft,
            {
                "technology": str(raw.get("platform")).strip(),
                "area": "hosting",
                "why": raw.get("reason") or "publicar o produto",
            },
            report,
        )
        return
    try:
        budget = float(raw.get("budget")) if raw.get("budget") not in (None, "") else None
    except (TypeError, ValueError):
        budget = None
    draft.publish = {
        "platform": platform,
        "reason": (_text(raw, "reason", 300) or "").strip(),
        **({"budget": budget} if budget is not None and budget >= 0 else {}),
    }
    report.changes.append(PUBLISH_WORDS[platform])


ADOPT_AREAS = (
    "hosting",
    "database",
    "auth",
    "payments",
    "email",
    "storage",
    "framework",
    "language",
    "other",
)


def _adopt(draft: Draft, raw: dict[str, Any], report: OpsReport) -> None:
    """A technology to study for adoption (plan 19.1). `{"op": "adopt", "technology": X,
    "drop": true}` takes it back."""
    tech = (_text(raw, "technology", 60) or "").strip()
    if not tech:
        report.ignored.append("diga qual tecnologia estudar")
        return
    kept = [a for a in draft.adopt if a["technology"].lower() != tech.lower()]
    if raw.get("drop") is True:
        if len(kept) != len(draft.adopt):
            report.changes.append(f"{tech} saiu da lista de estudos")
        draft.adopt = kept
        return
    area = str(raw.get("area") or "other").strip().lower()
    draft.adopt = [
        *kept,
        {
            "technology": tech,
            "area": area if area in ADOPT_AREAS else "other",
            "why": (_text(raw, "why", 300) or "").strip(),
        },
    ]
    report.changes.append(f"{tech}: a fábrica estuda a viabilidade antes de adotar")


def _epic_idea(
    draft: Draft, raw: dict[str, Any], cards: Mapping[str, OpenCard], report: OpsReport
) -> None:
    """An epic the brainstorm will create (ADR-0072): added, updated by `ref` (EP1) or name, or
    taken back with `"drop": true`. Only open backlog cards can be gathered; once created it is
    the portfolio's, edited in Entregas, not here."""
    ref = _ref(raw).upper()
    name = short_name(_text(raw, "name", 400) or _text(raw, "title", 400) or "")
    found = next(
        (
            e
            for e in draft.epics
            if (ref and e.key == ref) or (name and e.name.strip().lower() == name.lower())
        ),
        None,
    )
    if found is not None and found.epic_id:
        report.ignored.append(f"o épico {found.epic_id} já foi criado: mude-o em Entregas")
        return
    if raw.get("drop") is True:
        if found is not None:
            draft.epics.remove(found)
            report.changes.append(f"épico “{found.name}” saiu do rumo")
        return
    if found is None and not name:
        report.ignored.append("diga o nome do épico")
        return
    given = [str(c).strip().upper() for c in raw.get("cards") or [] if str(c).strip()]
    linked = [c for c in dict.fromkeys(given) if c in cards]
    if len(linked) < len(given):
        report.ignored.append(
            "cards fora do backlog aberto não entram no épico: "
            + ", ".join(c for c in given if c not in cards)
        )
    if found is None:
        found = EpicIdea(key=f"EP{draft.next_epic}", name=name)
        draft.next_epic += 1
        draft.epics.append(found)
        report.changes.append(f"novo épico “{name}”")
    else:
        if name:
            found.name = name
        report.changes.append(f"épico “{found.name}” atualizado")
    for key in ("goal", "metric"):
        if raw.get(key) is not None:
            setattr(found, key, (_text(raw, key, 300) or "").strip())
    if "cards" in raw:
        found.cards = linked


EPIC_EDIT_FIELDS = ("name", "goal", "metric")


def _epic_edit(
    draft: Draft, raw: dict[str, Any], epics: Mapping[str, str], report: OpsReport
) -> None:
    """A change to an open portfolio epic, applied when the brainstorm is saved (ADR-0079):
    `{"op": "epic", "epic_id": "E-004", "goal"?, "metric"?, "name"?}` rewrites its words,
    `"drop": true` ends it, `"undo": true` takes the change back. Only an open epic."""
    eid = (str(raw.get("epic_id") or "").strip() or _ref(raw)).upper()
    if eid not in epics:
        report.ignored.append(f"{eid or 'esse épico'} não é um épico aberto")
        return
    if raw.get("undo") is True:
        if draft.epic_edits.pop(eid, None) is not None:
            report.changes.append(f"o épico {eid} fica como está")
        return
    if raw.get("drop") is True:
        draft.epic_edits[eid] = {"status": "dropped"}
        report.changes.append(f"o épico {eid} “{epics[eid]}” será encerrado ao gravar")
        return
    edit = {k: v for k, v in draft.epic_edits.get(eid, {}).items() if k != "status"}
    for key in EPIC_EDIT_FIELDS:
        value = (_text(raw, key, 400) or "").strip()
        if value := short_name(value) if key == "name" else value[:300]:
            edit[key] = value
    if not edit:
        report.ignored.append(f"diga o que muda no épico {eid}: nome, objetivo ou métrica")
        return
    draft.epic_edits[eid] = edit
    report.changes.append(f"o épico {eid} será atualizado ao gravar ({', '.join(EPIC_WORDS[k] for k in edit)})")


EPIC_WORDS = {"name": "nome", "goal": "objetivo", "metric": "métrica"}


def commit_preview(draft: Draft) -> list[str]:
    """What saving this brainstorm writes, read from the draft by code, never from a model's
    reply (ADR-0079): C-106's agents said "edito o E-004" and "retiro os quatro cards" while the
    draft held a new epic and no retirement. pt-BR, one line each, for the founder."""
    lines: list[str] = []
    cards = draft.split if draft.split is not None else []
    new = [c for c in cards if not c.story_id]
    if new:
        lines.append(f"cria {len(new)} card(s): " + "; ".join(f"“{c.title}”" for c in new))
    if amended := [c.story_id for c in cards if c.story_id and c.amend]:
        lines.append("acrescenta a " + ", ".join(amended))
    for e in draft.epics:
        if not e.epic_id:
            lines.append(f"cria o épico “{e.name}”" + (f" com {', '.join(e.cards)}" if e.cards else ""))
    for eid, edit in draft.epic_edits.items():
        if edit.get("status") == "dropped":
            lines.append(f"encerra o épico {eid}")
        else:
            lines.append(f"muda {', '.join(EPIC_WORDS[k] for k in edit if k in EPIC_WORDS)} do épico {eid}")
    if draft.retire:
        lines.append("tira do backlog: " + ", ".join(draft.retire))
    waiting = [g.ref for g in draft.grooming if g.accepted is None and g.action == "retire"]
    if waiting:
        lines.append("esperam a sua resposta (aceitar ou manter): " + ", ".join(waiting))
    if draft.publish.get("platform") and not draft.publish.get("applied"):
        lines.append(PUBLISH_WORDS.get(draft.publish["platform"], f"publicação: {draft.publish['platform']}"))
    for want in draft.adopt:
        if not want.get("applied"):
            lines.append(f"abre o estudo de {want.get('technology', '')}")
    return lines


def _choose_stack(draft: Draft, raw: dict[str, Any], report: OpsReport) -> None:
    """The founder's pick of a kickoff stack (plan 10.10): 1 = recommended, 2 = alternative."""
    k = draft.kickoff
    if k is None or not k.stacks:
        report.ignored.append("ainda não há proposta de stack para escolher")
        return
    try:
        n = int(raw.get("option") or raw.get("ref") or 0)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= len(k.stacks):
        report.ignored.append(f"a proposta de stack tem {len(k.stacks)} opção(ões)")
        return
    if k.applied and k.chosen != n:
        report.ignored.append("a stack já foi gravada na fábrica no primeiro OK")
        return
    k.chosen = n
    opt = k.stacks[n - 1]
    report.changes.append(f"stack escolhida: {opt.summary or ', '.join(opt.languages)}")


def _retire(
    draft: Draft,
    raw: dict[str, Any],
    cards: Mapping[str, OpenCard],
    retire: bool,
    report: OpsReport,
) -> None:
    """A backlog card leaves for good when the meeting is applied (cancelled by the Product
    Owner). Only a card waiting in the backlog: work in progress leaves a sprint another way."""
    ref = _ref(raw).upper()
    if not retire:
        groomed = next((g for g in draft.grooming if g.ref == ref and g.accepted), None)
        if groomed is not None:  # the whole change goes: its merged text or its new parts too
            dematerialize(draft, groomed)
            groomed.accepted = False
            report.changes.append(f"{ref} continua no backlog")
            return
        if draft.retire.pop(ref, None) is not None:
            report.changes.append(f"{ref} continua no backlog")
        return
    card = cards.get(ref)
    if card is None:
        report.ignored.append(f"não encontrei o card {ref or 'citado'} no backlog")
        return
    item = next((i for i in draft.items if i.story_id == ref), None)
    # in a meeting about the running sprint, a card of that sprint may be retired too: it leaves
    # the sprint and is cancelled on apply (tamagotchi SP-021: SF-021 duplicated SF-023, ADR-0063 §4)
    member = item is not None and ref in draft.members and bool(draft.sprint_id)
    if not card.waiting and not member:
        report.ignored.append(
            f"{ref} já está em andamento; só um card que espera no backlog sai assim"
        )
        return
    deps = {c.id: list(c.depends_on) for c in cards.values()}
    # the meeting may have re-pointed a card's base (/depende), and the commit writes the draft's
    # bases in any meeting (tamagotchi SP-022: SF-022 re-pointed, SF-021 still refused)
    deps.update({i.story_id: list(i.depends_on) for i in draft.items if i.story_id})
    needed = sorted(sid for sid, on in deps.items() if ref in on and sid not in draft.retire)
    if needed:
        report.ignored.append(
            f"{', '.join(needed)} depende de {ref}: aposente as duas ou mude a base com "
            f"/depende {needed[0]} <outro card>"
        )
        return
    draft.retire[ref] = (_text(raw, "reason", 300) or "").strip()
    if member:
        item.in_sprint = False
    elif item is not None:
        draft.items.remove(item)
    report.changes.append(f"“{card.title}” ({ref}) sai do backlog ao aplicar (cancelado)")


FOUNDER_ANSWERS_GROOMING = (
    "só você aceita ou mantém uma proposta de tirar um card do backlog, pelos botões da reunião"
)


def propose_retire(
    draft: Draft, raw: dict[str, Any], cards: Mapping[str, OpenCard], report: OpsReport
) -> None:
    """A model that wants a card gone proposes it: the card waits for the founder's "aceitar" or
    "manter". Applied at once, tamagotchi C-073 (SP-027) cancelled SF-029 and SF-018 on "pode
    registrar e fechar", for reasons that were false ("o empacotamento já foi entregue")."""
    ref = _ref(raw).upper()
    card = cards.get(ref)
    if card is None or not card.waiting:
        report.ignored.append(f"{ref or 'esse card'} não está esperando no backlog")
        return
    if any(g.ref == ref and g.accepted is not False for g in draft.grooming):
        return
    reason = (_text(raw, "reason", 300) or "").strip()
    draft.grooming.append(GroomProposal(ref=ref, action="retire", reason=reason, founder=True))
    report.changes.append(f"Para você confirmar: tirar “{card.title}” ({ref}) do backlog")


def _groom(
    draft: Draft, raw: dict[str, Any], cards: Mapping[str, OpenCard], report: OpsReport
) -> None:
    """The founder's answer to one of the Product Owner's grooming proposals (ADR-0038): yes puts
    it in the draft, no takes it out again. The same op undoes a change the Master confirmed."""
    ref = _ref(raw).upper()
    prop = next((g for g in draft.grooming if g.ref == ref), None)
    if prop is None:
        report.ignored.append(f"não há proposta do Product Owner para {ref or 'esse card'}")
        return
    accept = _bool(raw.get("accept"))
    if accept is None:
        report.ignored.append(f"diga se aceita ou não a proposta para {ref}")
        return
    if accept and prop.accepted is not True:
        if materialize(draft, prop, cards, report):
            prop.accepted = True
    elif not accept and prop.accepted is not False:
        if prop.accepted:
            dematerialize(draft, prop)
        prop.accepted = False
        report.changes.append(f"{ref} fica no backlog como está")


def materialize(
    draft: Draft, prop: GroomProposal, cards: Mapping[str, OpenCard], report: OpsReport
) -> bool:
    """Write a grooming proposal into the draft as the edits a meeting already knows: the card is
    retired, and a merge adds its content to the card it goes into (`amend`), a split adds its
    parts as new cards. Checked like any edit: a card that started, or one another card still
    depends on, is not touched."""
    card = cards.get(prop.ref)
    if card is None or not card.waiting:
        report.ignored.append(f"{prop.ref} não está mais esperando no backlog")
        return False
    if prop.action == "link":  # the card stays; only its epic changes on commit
        draft.relink[prop.ref] = {"epic_id": prop.epic_id, "fit": prop.fit, "why": prop.reason}
        report.changes.append(
            f"{prop.ref} entra no épico {prop.epic_id}"
            if prop.epic_id
            else f"{prop.ref} fica fora de épico"
        )
        return True
    # a card leaving with it does not hold it (app-batucada 20/11: SF-001→SF-002→SF-003 could
    # never be retired, each one refused for the next one already accepted)
    if any(
        prop.ref in c.depends_on
        for c in cards.values()
        if c.id != prop.ref and c.id not in draft.retire
    ):
        report.ignored.append(f"outro card depende de {prop.ref}: decida na conversa")
        return False
    if prop.action == "merge":
        target = cards.get(prop.into)
        if target is None or not target.waiting or target.id == prop.ref:
            report.ignored.append(
                f"{prop.into or 'o card de destino'} não está esperando no backlog"
            )
            return False
    draft.retire[prop.ref] = prop.reason or "removido na limpeza do backlog"
    if prop.action == "merge":
        item = draft.find(prop.into)
        if item is None:
            item = _pull(draft, cards[prop.into])
            prop.pulled = True
        item.amend = f"Juntado de {prop.ref} (“{card.title}”). {prop.reason}".strip()
        report.changes.append(f"{prop.ref} junta-se a {prop.into}")
    elif prop.action == "split":
        prop.keys = []
        for part in prop.parts[:4]:
            title = str(part.get("title") or "").strip()[:MAX_TITLE]
            if not title or len(draft.items) >= MAX_ITEMS:
                continue
            item = DraftItem(
                key=f"D{draft.next_key}",
                title=title,
                description=cuts.cut(str(part.get("description") or "").strip(), 16_000),
                epic=card.epic,
                priority=card.priority,
                origin=card.origin,
                note=f"parte de {prop.ref}",
            )
            draft.next_key += 1
            draft.items.append(item)
            prop.keys.append(item.key)
        report.changes.append(f"{prop.ref} dividida em {len(prop.keys)} cards")
    else:
        report.changes.append(f"{prop.ref} sai do backlog ao aplicar")
    return True


def dematerialize(draft: Draft, prop: GroomProposal) -> None:
    if prop.action == "link":
        draft.relink.pop(prop.ref, None)
        return
    draft.retire.pop(prop.ref, None)
    if prop.action == "merge":
        item = draft.find(prop.into)
        if item is not None:
            item.amend = ""
            if prop.pulled and not item.in_sprint:
                draft.items.remove(item)
        prop.pulled = False
    elif prop.action == "split":
        draft.items = [i for i in draft.items if i.key not in prop.keys]
        prop.keys = []


def _dismiss(draft: Draft, raw: dict[str, Any], dismissed: bool, report: OpsReport) -> None:
    ref = _ref(raw).upper()
    opinion = next((o for o in draft.consults if o.key == ref), None)
    if opinion is None:
        report.ignored.append(f"não encontrei o parecer {ref or 'citado'}")
        return
    opinion.dismissed = dismissed
    report.changes.append(
        f"parecer {ref} ({opinion.name}) deixado de lado"
        if dismissed
        else f"parecer {ref} ({opinion.name}) de volta à conversa"
    )


def _pull(draft: Draft, card: OpenCard, *, in_sprint: bool = False) -> DraftItem:
    item = DraftItem(
        key=card.id,
        title=card.title,
        epic=card.epic,
        priority=card.priority,
        in_sprint=in_sprint,
        story_id=card.id,
        origin=card.origin,
        depends_on=list(card.depends_on),
        epic_id=card.epic_id,  # shown in the draft; a card's epic changes only through `relink`
    )
    draft.items.append(item)
    return item


def _add(
    draft: Draft,
    raw: dict[str, Any],
    by_title: Mapping[str, OpenCard],
    origin: str,
    report: OpsReport,
    *,
    noun: str = "história",
    cards: Mapping[str, OpenCard] | None = None,
) -> None:
    cards = cards or {}
    title = (_text(raw, "title", MAX_TITLE) or "").strip()
    if not title:
        report.ignored.append("uma história precisa de título")
        return
    in_sprint = bool(_bool(raw.get("in_sprint")))
    key = normalize_title(title)
    same = next((i for i in draft.items if normalize_title(i.title) == key), None)
    if same is not None:  # the model repeated itself: refine the card instead of doubling it
        _apply_fields(same, raw)
        _set_deps(draft, same, raw.get("depends_on"), cards, report)
        report.changes.append(f"atualizei “{same.title}”")
        return
    card = by_title.get(key)
    if card is not None:
        if not card.waiting:
            report.ignored.append(f"“{card.title}” já existe e está em andamento ({card.id})")
            return
        if draft.find(card.id) is None and len(draft.items) < MAX_ITEMS:
            _pull(draft, card, in_sprint=in_sprint)
            report.changes.append(f"“{card.title}” já estava no backlog ({card.id})")
        return
    if len(draft.items) >= MAX_ITEMS:
        report.ignored.append(f"o rascunho comporta no máximo {MAX_ITEMS} histórias")
        return
    item = DraftItem(
        key=f"D{draft.next_key}",
        title=title,
        description=(_text(raw, "description", 4000) or ""),
        **link_fields(raw),
        priority=_prio(raw.get("priority")) or 3,
        in_sprint=in_sprint,
        origin=origin,
        kind=str(
            raw.get("kind")
            or ("docs" if origin == "docs_chat" or noun == "proposta de documentação" else "")
        ).strip(),
    )
    draft.next_key += 1
    draft.items.append(item)
    report.changes.append(
        (f"novo {noun} “{title}”" if noun == "ajuste de documentação" or noun.startswith("proposta") else f"nova {noun} “{title}”")
        + (" no sprint" if in_sprint else "")
    )
    _set_deps(draft, item, raw.get("depends_on"), cards, report)


NEW_IDEA_NOTE = (
    "ideia nova não entra pela reunião de sprint: chame o Product Manager, que discute e, se for "
    "o caso, manda ao Product Owner"
)


def _unfold(
    draft: Draft,
    raw: dict[str, Any],
    by_title: Mapping[str, OpenCard],
    origin: str,
    report: OpsReport,
    cards: Mapping[str, OpenCard],
) -> None:
    """A Sprint Meeting's only new card (ADR-0062 §1): a prerequisite of a card already in the
    backlog, without which that card cannot be built. It names its `parent`, the parent comes
    into the draft and depends on it, and it goes into the sprint whenever the parent does (a
    dependency runs in the same sprint, ADR-0021). Anything else new is the Product Manager's."""
    ref = str(raw.get("parent") or "").strip()
    target = draft.find(ref) if ref else None
    sid = target.story_id if target is not None else ref.upper()
    card = cards.get(sid or "")
    if card is None:  # no parent, or a card the backlog does not hold
        report.ignored.append(NEW_IDEA_NOTE)
        return
    if not card.waiting:
        report.ignored.append(
            f"{card.id} já está em andamento: o que faltar a ele aparece no plano dele"
        )
        return
    title = (_text(raw, "title", MAX_TITLE) or "").strip()
    if not title:
        report.ignored.append("uma história precisa de título")
        return
    if target is None and len(draft.items) >= MAX_ITEMS:
        report.ignored.append(f"o rascunho comporta no máximo {MAX_ITEMS} histórias")
        return
    parent = target or _pull(draft, card)
    before = {i.key for i in draft.items}
    why = (_text(raw, "why", 300) or "").strip()
    desc = (_text(raw, "description", 4000) or "").strip()
    lead = f"Desdobramento de {parent.key} (“{parent.title}”): pré-requisito dele."
    _add(
        draft,
        {
            **raw,
            "description": "\n\n".join(p for p in (lead, why, desc) if p),
            "in_sprint": parent.in_sprint or _bool(raw.get("in_sprint")) is True,
            "depends_on": None,
        },
        by_title,
        origin,
        report,
        cards=cards,
    )
    item = next((i for i in draft.items if i.key not in before), None)
    if item is None:
        return  # the same title: refined or pulled, as any add
    item.parent = parent.key
    item.note = clip_note(f"desdobramento de {parent.key}" + (f": {why}" if why else ""))
    _set_deps(draft, parent, [*parent.depends_on, item.key], cards, report)
    if item.key not in parent.depends_on:  # refused (a cycle): the unfolding goes too
        draft.items.remove(item)
        report.changes.append(f"“{item.title}” não entrou")


def link_fields(raw: Mapping[str, Any]) -> dict[str, str]:
    """A model's card fields toward the epics (ADR-0068), as given: `Lifecycle.attach` checks
    them in code when the card is filed. `group` is the label (older contracts said `epic`)."""
    group = raw.get("group") if "group" in raw else raw.get("epic")
    return {
        "epic": str(group or "").strip()[:60],
        "epic_id": str(raw.get("epic_id") or "").strip().upper()[:12],
        "epic_fit": str(raw.get("fit") or "").strip().lower()[:10],
        "epic_why": str(raw.get("epic_why") or "").strip()[:300],
        "new_epic": short_name(str(raw.get("new_epic") or "")),
    }


def item_link(item: DraftItem) -> dict[str, str]:
    """What `add_item(link=...)` takes from a draft card."""
    return {
        "fit": item.epic_fit,
        "epic_id": item.epic_id,
        "epic_why": item.epic_why,
        "new_epic": item.new_epic,
    }


def epic_tag(epic_id: str, fit: str) -> str:
    """How a card stands toward the epics, for a model's material."""
    if epic_id:
        return f"epic {epic_id}"
    return {
        "outside": "outside any epic",
        "new": "waits for the founder's new-epic decision",
    }.get(fit, "no epic decision yet")


def clip_note(text: str) -> str:
    return text if len(text) <= 240 else text[:239].rsplit(" ", 1)[0] + "…"


def _apply_fields(item: DraftItem, raw: Mapping[str, Any]) -> list[str]:
    """Copy the editable fields present in `raw`; returns the names of the fields it refused."""
    refused: list[str] = []
    raw = {**raw, "epic": raw["group"]} if "group" in raw else raw  # the label's new name
    if not item.story_id and any(k in raw for k in ("fit", "epic_id")):
        fields = link_fields(raw)
        fields.pop("epic")
        for k, v in fields.items():
            setattr(item, k, v)
    for name, limit in (("title", MAX_TITLE), ("description", 4000), ("epic", 60)):
        value = _text(raw, name, limit)
        if value is None or value == getattr(item, name):
            continue
        if item.story_id:
            refused.append(name)  # the card's text belongs to the backlog
        elif name != "title" or value:
            setattr(item, name, value)
    if (prio := _prio(raw.get("priority"))) is not None:
        item.priority = prio
    if (flag := _bool(raw.get("in_sprint"))) is not None:
        item.in_sprint = flag
    if item.story_id and _bool(raw.get("pinned")) is False:
        item.unpin = True
    return refused


def _set_deps(
    draft: Draft,
    item: DraftItem,
    raw: Any,
    cards: Mapping[str, OpenCard],
    report: OpsReport,
    delivered: frozenset[str] = frozenset(),
) -> None:
    """Which cards `item` needs delivered first (ADR-0021): draft keys or open cards' ids. An
    unknown reference is skipped, and a set that would close a cycle is refused whole. One
    already `delivered` is in the product: it is said so, not "not open" (SP-022, finding 34)."""
    from loompa.dependencies import would_cycle

    if raw is None:
        return
    refs = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    wanted: list[str] = []
    for ref in (str(r).strip() for r in refs if str(r).strip()):
        target = draft.find(ref)
        key = target.key if target else (ref.upper() if ref.upper() in cards else None)
        if key is None and ref.upper() in delivered:
            report.ignored.append(
                f"{ref.upper()} já foi entregue: {item.key} não precisa depender dela"
            )
        elif key is None:
            report.ignored.append(f"{item.key} depende de {ref}, que não está aberto")
        elif key == item.key:
            report.ignored.append(f"{item.key} não pode depender de si mesmo")
        elif key not in wanted:
            wanted.append(key)
    edges = {c.id: list(c.depends_on) for c in cards.values()}
    edges.update({i.key: list(i.depends_on) for i in draft.items})
    cycle = would_cycle(edges, item.key, wanted)
    if cycle:
        path = " → ".join(cycle)
        report.cycles.append(path)
        report.ignored.append(f"essa dependência fecharia um ciclo ({path}) e não entrou")
        return
    if wanted != item.depends_on:
        item.depends_on = wanted
        report.changes.append(
            f"“{item.title}” depende de {', '.join(wanted)}"
            if wanted
            else f"“{item.title}” não depende de outro card"
        )


def _ref(raw: Mapping[str, Any]) -> str:
    return str(raw.get("ref") or raw.get("id") or raw.get("key") or "").strip()


def _update(
    draft: Draft,
    raw: dict[str, Any],
    cards: Mapping[str, OpenCard],
    report: OpsReport,
    delivered: frozenset[str] = frozenset(),
) -> None:
    ref = _ref(raw)
    item = draft.find(ref)
    if item is None:
        card = cards.get(ref.upper()) or cards.get(ref)
        if card is None:
            report.ignored.append(f"não encontrei {ref or 'a história citada'} no rascunho")
            return
        if not card.waiting:
            report.ignored.append(f"{card.id} já está em andamento e não entra em um sprint")
            return
        if len(draft.items) >= MAX_ITEMS:
            report.ignored.append(f"o rascunho comporta no máximo {MAX_ITEMS} histórias")
            return
        item = _pull(draft, card)
    refused = _apply_fields(item, raw)
    if refused:
        report.ignored.append(
            f"o texto de {item.key} pertence ao backlog e não muda por aqui ({', '.join(refused)})"
        )
    _set_deps(draft, item, raw.get("depends_on"), cards, report, delivered)
    if "epic_id" in raw:
        _set_epic(draft, item, raw.get("epic_id"), report)
    report.changes.append(f"ajustei “{item.title}”")


_EPIC_ID = re.compile(r"^E-\d{3,}$")


def _set_epic(draft: Draft, item: DraftItem, raw: Any, report: OpsReport) -> None:
    """A card's epic set in the conversation (plan 23.1, findings 203, 207, 247: the Product
    Owner said "4 of 4 in E-004" with no way to put a card in an epic, and the epic stayed
    empty). A backlog card's epic changes on commit (`relink`, checked there against the open
    epics); a new card carries it. "" takes the card out of any epic."""
    epic = str(raw or "").strip().upper()
    if epic and not _EPIC_ID.match(epic):
        report.ignored.append(f"{epic} não é um épico (o formato é E-001)")
        return
    if item.story_id:
        draft.relink[item.story_id] = {
            "epic_id": epic,
            "fit": "epic" if epic else "outside",
            "why": "pedido na reunião",
        }
    else:
        item.epic_id, item.epic_fit = epic, "epic" if epic else "outside"
    report.changes.append(
        f"{item.key} entra no épico {epic} ao aplicar" if epic else f"{item.key} fica fora de épico"
    )


def epic_of(draft: Draft, item: DraftItem, cards: Mapping[str, OpenCard] | None = None) -> str:
    """The epic a draft card will be in once the meeting is applied."""
    if item.story_id and item.story_id in draft.relink:
        return str(draft.relink[item.story_id].get("epic_id") or "")
    card = (cards or {}).get(item.story_id or "")
    return item.epic_id or (card.epic_id if card is not None else "")


# the reason carries the founder's product decisions into the fresh copy: 400 characters cut
# SF-038B's five decisions after the third (SP-032, finding 182)
RESTART_REASON_CHARS = 2000


def _restart(draft: Draft, raw: dict[str, Any], report: OpsReport) -> None:
    item = draft.find(_ref(raw))
    if item is None or item.story_id not in draft.members:
        report.ignored.append(f"{_ref(raw) or 'a história citada'} não está no sprint em andamento")
        return
    flag = _bool(raw.get("restart"))
    item.restart = flag is not False
    item.restart_reason = (_text(raw, "reason", RESTART_REASON_CHARS) or "").strip() if item.restart else ""
    report.changes.append(
        f"“{item.title}” recomeça do zero ao aplicar"
        if item.restart
        else f"“{item.title}” segue de onde está"
    )


def _drop(draft: Draft, raw: dict[str, Any], report: OpsReport) -> None:
    item = draft.find(_ref(raw))
    if item is None:
        report.ignored.append(f"não encontrei {_ref(raw) or 'a história citada'} no rascunho")
        return
    if item.story_id in draft.members:
        item.in_sprint = False  # a running card leaves the sprint, never the meeting's view
        report.changes.append(f"“{item.title}” sai do sprint ao aplicar (volta ao backlog)")
        return
    draft.items.remove(item)
    for other in draft.items:  # nobody depends on a card that left the draft
        if item.key in other.depends_on:
            other.depends_on.remove(item.key)
    report.changes.append(
        f"tirei “{item.title}” do rascunho" + (" (continua no backlog)" if item.story_id else "")
    )


# ------------------------------------------------------------------------ prompt renderers


def render_draft(draft: Draft, epic_status: Mapping[str, str] | None = None) -> str:
    """The draft as the models read it. `epic_status` (id → status) marks an epic that does not
    run yet: it starts when the sprint starts (finding 356), and the founder should hear it."""
    if (
        not draft.items
        and not draft.goal
        and not draft.retire
        and not draft.restore
        and not draft.grooming
    ):
        return "(empty)"
    lines = [f"Sprint goal: {draft.goal or '(not set)'}"]
    if draft.members:
        lines[0] += f" · this is sprint {draft.sprint_id}, running now"
        if draft.cancel_sprint:
            lines.append(f"THE SPRINT WILL BE CANCELLED: {draft.cancel_reason or '(no reason)'}")
    for i in draft.items:
        if i.story_id in draft.members:
            where = f"running ({i.stage})" if i.in_sprint else f"LEAVES THE SPRINT ({i.stage})"
            if i.restart:
                where += " · RESTARTS FROM SCRATCH"
            lines.append(f'- {i.key} · P{i.priority} · {where} · "{i.title}"')
            if i.note:
                lines.append(f"    Product Owner: {cuts.cut(i.note, 300)}")
            continue
        where = "IN SPRINT" if i.in_sprint else "backlog only"
        if i.in_sprint and draft.members:
            where = "JOINS THE RUNNING SPRINT"
        existing = " · existing backlog card" if i.story_id else ""
        epic = f" · group: {i.epic}" if i.epic else ""
        if not i.story_id:
            epic += f" · {epic_tag(i.epic_id, i.epic_fit)}"
        needs = f" · depends on {', '.join(i.depends_on)}" if i.depends_on else ""
        if i.story_id and (in_epic := epic_of(draft, i)):
            epic += f" · epic {in_epic}"
        lines.append(f'- {i.key} · P{i.priority} · {where}{existing}{epic}{needs} · "{i.title}"')
        if i.description and not i.story_id:
            lines.append(f"    {cuts.cut(i.description, 400)}")
        if i.note:
            lines.append(f"    Product Owner: {cuts.cut(i.note, 300)}")
    entering = draft.in_sprint()
    if entering:
        # counted here, never by the model: the Product Owner said "4 of 4 in E-004" over an
        # empty epic (plan 23.1, finding 247) and the PM counted 1 card outside an epic for 3
        per: dict[str, int] = {}
        for i in entering:
            key = epic_of(draft, i) or "outside an epic"
            per[key] = per.get(key, 0) + 1
        lines.append(
            "Cards entering the sprint per epic (counted in code; quote these numbers): "
            + "; ".join(f"{k}: {v}" for k, v in sorted(per.items()))
        )
        waiting = sorted(
            k for k in per if (epic_status or {}).get(k) in ("later", "next", "measuring")
        )
        if waiting:
            lines.append(
                f"Not in progress yet, so they start when their cards enter the sprint: "
                f"{', '.join(waiting)}"
                " (tell the founder in the reply; it may take the epics in progress past the "
                "limit)"
            )
    for g in draft.pages:
        lines.append(
            f"Same page, drawn once and built in this order: {' → '.join(g['stories'])} "
            f"(“{g.get('page', '')}”)"
        )
    for sid, reason in draft.retire.items():
        lines.append(f"- {sid} · LEAVES THE BACKLOG when the meeting is saved · {cuts.cut(reason, 200)}")
    for sid in draft.restore:
        lines.append(f"- {sid} · COMES BACK to the backlog when the meeting is saved")
    waiting = [g for g in draft.grooming if g.accepted is None]
    if waiting:
        lines.append(
            "The Product Owner's backlog proposals waiting for the founder's answer "
            '(answer with {"op": "groom", "ref": ..., "accept": true|false}):'
        )
        for g in waiting:
            what = {"merge": f"merge into {g.into}", "split": f"split in {len(g.parts)}"}.get(
                g.action, "retire"
            )
            lines.append(f"- {g.ref} · {what} · {cuts.cut(g.reason, 200)}")
    return "\n".join(lines)


def render_opinion(o: Opinion, *, limit: int = 900) -> str:
    """One opinion as the models read it."""
    parts = [f"{o.key} · {o.name} · asked: {cuts.cut(o.question, 200)}"]
    if o.failed:
        return parts[0] + "\n    (could not be asked)"
    parts.append(f"    Summary: {o.summary[:limit]}")
    if o.attention:
        parts.append("    Attention: " + "; ".join(cuts.cut(a, 200) for a in cuts.cut_list(o.attention, 5, what="points")))
    if o.cost:
        parts.append(f"    Cost: {cuts.cut(o.cost, 300)}")
    if o.benefit:
        parts.append(f"    Benefit: {cuts.cut(o.benefit, 300)}")
    if o.counterpoints:
        parts.append("    Counterpoints: " + "; ".join(cuts.cut(c, 200) for c in cuts.cut_list(o.counterpoints, 4, what="counterpoints")))
    if o.dismissed:
        parts.append("    (the founder set this opinion aside: do not weigh it)")
    return "\n".join(parts)


def render_brainstorm(draft: Draft) -> str:
    """A brainstorm's draft: the direction, the ideas and the opinions given so far."""
    lines = [f"Direction: {draft.direction or '(not set yet)'}"]
    if draft.epics:
        lines.append(
            "Epics to create when the founder saves (not ideas: never split into cards; a new "
            "card that serves one takes its key, EP1…, as `epic_id`):"
        )
        for e in draft.epics:
            made = f" · CREATED as {e.epic_id}" if e.epic_id else ""
            lines.append(
                f"- {e.key}{made} · {e.name} · goal: {e.goal or '-'} · metric: {e.metric or '-'}"
                f" · cards: {', '.join(e.cards) or '-'}"
            )
    if draft.epic_edits:
        lines.append("Changes to open epics, applied when the founder saves:")
        for eid, edit in draft.epic_edits.items():
            lines.append(f"- {eid}: " + "; ".join(f"{k} → {v}" for k, v in edit.items()))
    if draft.retire or draft.grooming:
        lines.append("Backlog cards leaving on save (only the founder accepts a proposal):")
        lines += [f"- {sid}: accepted ({why or '-'})" for sid, why in draft.retire.items()]
        lines += [
            f"- {g.ref}: proposed, waiting for the founder ({g.reason or '-'})"
            for g in draft.grooming
            if g.accepted is None
        ]
    if draft.questions:
        lines.append("Questions to the founder still unanswered:")
        lines += [f"- {q}" for q in draft.questions]
    if draft.focus_epic:
        lines.append(
            f"Focused epic: {draft.focus_epic} (its goal and metric are in the product brief). "
            "The direction says only what this brainstorm adds to it."
        )
    if draft.approved is not None:
        lines.append("The founder APPROVED this direction; the Product Owner is splitting it.")
    lines.append("Ideas:")
    for i in draft.items:
        existing = f" · builds on backlog card {i.story_id}" if i.story_id else ""
        lines.append(f'- {i.key} · P{i.priority}{existing} · "{i.title}"')
        if i.description and not i.story_id:
            lines.append(f"    {cuts.cut(i.description, 400)}")
        if i.note:
            lines.append(f"    Product Owner: {cuts.cut(i.note, 300)}")
    if not draft.items:
        lines.append("(none yet)")
    if draft.consults:
        lines.append("Opinions given (preliminary):")
        lines += [render_opinion(o, limit=500) for o in draft.consults[-8:]]
    if draft.kickoff is not None:
        lines.append(render_kickoff(draft.kickoff))
    return "\n".join(lines)


def render_kickoff(k: Kickoff) -> str:
    """The kickoff's own fields, as the models read them (plan 10.10)."""
    if k.existing:
        return "\n".join(
            [
                "KICKOFF of a product that already exists (it has code). Before the founder's first "
                "OK the direction needs what the product does today (`portrait`), the vision, what "
                "comes next (the ideas) and, for a commercial product, its phase.",
                f"Today: {k.portrait or '(not written yet: read the repository)'}",
                f"Vision: {k.vision or '(not set yet)'}",
                "Left for later: " + ("; ".join(k.out_of_v1) if k.out_of_v1 else "(nothing said yet)"),
                f"Phase: {k.phase or '(not said yet)'}",
                *_plan_lines(k),
            ]
        )
    lines = [
        "KICKOFF of a new product (no code yet). Before the founder's first OK the direction needs "
        "a vision, the v1 features (the ideas), the plan's required steps and a chosen stack.",
        f"Vision: {k.vision or '(not set yet)'}",
        "Out of v1: " + ("; ".join(k.out_of_v1) if k.out_of_v1 else "(nothing said yet)"),
    ]
    for n, opt in enumerate(k.stacks, 1):
        tag = " · CHOSEN by the founder" if k.chosen == n else ""
        lines.append(
            f"Stack option {n}{tag}: {', '.join(opt.languages + opt.frameworks)} · tests: "
            f"{opt.test_command or '?'} · {opt.summary}"
        )
    if not k.stacks:
        lines.append("Stack: not proposed yet (the Architect proposes it).")
    return "\n".join(lines + _plan_lines(k))


def _plan_lines(k: Kickoff) -> list[str]:
    from loompa.opening_guide import render_plan

    return render_plan(k)


def render_backlog(
    cards: Mapping[str, OpenCard],
    *,
    limit: int = 60,
    delivered: Sequence[DeliveredCard] = (),
) -> str:
    waiting = [c for c in cards.values() if c.waiting]
    busy = [c for c in cards.values() if not c.waiting]
    lines = ["Cards waiting in the backlog (reference them by id):"]
    for c in waiting[:limit]:
        tags = [f"P{c.priority}"]
        if c.pinned:
            tags.append("pinned by the founder")
        tags.append(c.origin)
        if c.kind not in ("", "feature", "code"):
            tags.append(c.kind)
        tags.append(epic_tag(c.epic_id, c.epic_fit))
        if c.epic:
            tags.append(f"group: {c.epic}")
        if c.depends_on:
            tags.append(f"depends on {', '.join(c.depends_on)}")
        lines.append(f'- {c.id} · {" · ".join(tags)} · "{c.title}"')
    if not waiting:
        lines.append("(none)")
    if busy:
        lines.append("Work already in progress (never duplicate it):")
        lines += [f'- {c.id} · {c.stage} · "{c.title}"' for c in busy[:limit]]
    if delivered:
        lines.append(render_delivered(delivered))
    return "\n".join(lines)


def render_delivered(cards: Sequence[DeliveredCard]) -> str:
    """The delivered stories, newest first. A meeting that saw only open cards drafted five
    stories the product already had (tamagotchi SP-005: decay, care actions, consequences and
    restart, delivered an hour before), with needs the code does not use."""
    # a section of its own, not a line under "## Backlog": the Product Manager read SF-060B,
    # listed here, as "already waiting in the backlog" (tamagotchi SP-048, finding 313)
    lines = [
        "\n## Already delivered (not in the backlog)\nApproved by the founder: the product does "
        "this today; never draft it again, and use the names it uses."
    ]
    for c in cards:
        if c.older:
            continue
        tag = f" · {c.kind}" if c.kind not in ("", "feature", "code") else ""
        if c.kind == "design":
            # its delivery is the approved screen, not the product: the Product Manager read
            # SX-003, delivered, as a design "still in the backlog until the screen exists"
            # (tamagotchi C-061, SP-023 finding 54)
            tag += " (closed: the screen is approved; building it is a separate story)"
        lines.append(f'- {c.id}{tag} · "{c.title}"' + (f" — {c.summary}" if c.summary else ""))
    older = [f"{c.id} {c.title[:50]}" for c in cards if c.older]
    if older:
        lines.append("Delivered earlier (also built): " + "; ".join(older))
    return "\n".join(lines)


def render_transcript(conv: Conversation, *, limit: int = PROMPT_TURNS, me: str = "") -> str:
    """With `me`, the reader's own turns say so: the Product Owner read the questions it had
    just asked while grooming as the founder's (tamagotchi C-056, ADR-0063 §10)."""
    turns = conv.turns[-limit:]
    if not turns:
        return "(this is the first message)"

    def who(t: Turn) -> str:
        if t.who == "founder":
            return "Founder"
        if me and t.name == me:
            return f"You ({me})"
        return t.name or "You"

    # the founder's words whole up to FOUNDER_TURN_CHARS; every cut is marked (09/11)
    return "\n".join(
        f"{who(t)}: "
        + cuts.cut(t.text, FOUNDER_TURN_CHARS if t.who == "founder" else PROMPT_TURN_CHARS)
        for t in turns
    )


# --------------------------------------------------------------------------------- board


class ConversationBoard:
    """Persistence for chat sessions (the same shape as `SprintBoard`)."""

    def __init__(self, store: Store, slug: str):
        self.store = store
        self.slug = slug

    def create(self, kind: ConversationKind, title: str = "") -> Conversation:
        conv = Conversation(
            id=self.store.next_conversation_id(self.slug),
            factory=self.slug,
            kind=ConversationKind(kind),
            title=title.strip()[:80],
        )
        self.save(conv)
        return conv

    def get(self, conversation_id: str) -> Conversation | None:
        row = self.store.get_conversation(conversation_id)
        if not row:
            return None
        conv = Conversation.model_validate(row)
        if conv.draft.kickoff is not None:  # steps added since the last save show at once
            from loompa.opening_guide import refresh

            refresh(conv.draft)
        return conv

    def require(self, conversation_id: str, *, open_only: bool = True) -> Conversation:
        conv = self.get(conversation_id)
        if conv is None:
            raise ConversationNotFound(f"conversa {conversation_id} não existe")
        if open_only and not conv.open:
            raise ConversationError(f"{conversation_id} já foi encerrada")
        return conv

    def list(self, status: ConversationStatus | None = None) -> list[Conversation]:
        rows = self.store.list_conversations(self.slug, status.value if status else None)
        return [Conversation.model_validate(r) for r in rows]

    def save(self, conv: Conversation) -> Conversation:
        if conv.draft.kickoff is not None:  # the opening's steps follow the draft (ADR-0089)
            from loompa.opening_guide import refresh

            refresh(conv.draft)
        self.store.put_conversation(conv.model_dump(mode="json"))
        return conv

    def discard(self, conversation_id: str) -> Conversation:
        conv = self.require(conversation_id)
        conv.status = ConversationStatus.DISCARDED
        return self.save(conv)

    def cards(self) -> dict[str, OpenCard]:
        """Every card that is not finished, by id. What a session may reference or must not repeat."""
        return {
            row["id"]: OpenCard(
                id=row["id"],
                title=row["title"],
                stage=row["stage"],
                priority=to_scale(row["priority"]),
                epic=row.get("epic", ""),
                origin=row.get("origin", "founder"),
                epic_id=row.get("epic_id", "") or "",
                epic_fit=row.get("epic_fit", "") or "",
                pinned=bool(row.get("priority_pinned")),
                kind=str((row.get("state") or {}).get("kind") or ""),
                depends_on=tuple(row.get("depends_on") or ()),
            )
            for row in self.store.list_stories(self.slug)
            if row["stage"] not in TERMINAL
        }

    def delivered(self, limit: int = DELIVERED_LIMIT) -> list[DeliveredCard]:
        """The delivered stories, newest first, each with the opening of its description."""
        rows = [r for r in self.store.list_stories(self.slug, stage=Stage.DONE) if r.get("title")]
        rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
        out = []
        for row in rows[:limit]:
            text = " ".join(str(row.get("description") or "").split())
            if len(text) > DELIVERED_SUMMARY_CHARS:
                text = text[:DELIVERED_SUMMARY_CHARS].rsplit(" ", 1)[0] + "…"
            out.append(
                DeliveredCard(
                    id=row["id"],
                    title=row["title"],
                    summary=text,
                    kind=str((row.get("state") or {}).get("kind") or ""),
                )
            )
        # the older ones by id and title only: the Product Owner called S-079 "not built yet",
        # delivered 53 stories back, and kept a report waiting on it (tamagotchi C-062, SP-023)
        out += [DeliveredCard(id=r["id"], title=r["title"], older=True) for r in rows[limit:]]
        return out
