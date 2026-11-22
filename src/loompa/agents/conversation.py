"""Running a chat turn, and the facade the CLI and the dashboard talk to (ADR-0010).

`run_turn` is the one place a founder message becomes a model call: it records the message
first (a crash never loses it), builds the prompt from the draft plus the last turns, asks the
agent for `{reply, ops, questions}`, applies the ops in code and records the answer. The agent
(the Master, in a Sprint Meeting and in a brainstorm) only brings its prompt and its tools.
`Conversations` opens, continues, edits and commits sessions; committing always goes through the
Product Owner, so a conversation never writes a card by itself. It is also the dashboard's quick
story door (ADR-0017): the Product Owner files the request or opens a review conversation.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from loompa.agents.base import LoompaAgent
from loompa.backlog import Triage
from loompa.comms import audit_executive_text, sanitize_for_founder
from loompa.comms.executive import clip
from loompa.conversations import (
    Choice,
    Conversation,
    ConversationBoard,
    ConversationError,
    ConversationKind,
    ConversationStatus,
    DraftItem,
    MeetingMode,
    OpsReport,
    Turn,
    apply_ops,
    render_backlog,
    render_brainstorm,
    render_draft,
    render_transcript,
    to_scale,
)
from loompa.engine.state import Stage
from loompa.sprints import SprintBoard

if TYPE_CHECKING:
    from loompa.agents.toolbox import Toolbox
    from loompa.conversations import CommitResult
    from loompa.engine.context import EngineContext

log = logging.getLogger(__name__)

AT_WORK = (Stage.SPEC, Stage.PLAN, Stage.DEV, Stage.TEST, Stage.REVIEW)  # a runner may hold it

MAX_REPLY_CHARS = 2400
CHAT_TOOL_ROUNDS = 4  # a chat turn should answer quickly; research is what takes many rounds
# On a reasoning model the output budget pays for the thinking and the answer both, and a chat
# turn keeps a small one. Left alone, a model that reasons at full effort (GLM 5.3, Qwen Max and
# most of the frontier make it mandatory) spends the whole budget thinking and returns nothing.
# Drafting a card from what the founder just said is not the work that needs deep thought.
CHAT_REASONING_EFFORT = "low"
FAILURE_REPLY = (
    "Não consegui responder agora. Sua mensagem ficou registrada; tente de novo em instantes."
)

# The edit of a direction document a conversation's host proposes (ADR-0080). Concatenated into
# every conversation contract before `.format`, hence the doubled braces.
DOC_EDIT_OP = """- {{"op": "doc_edit", "doc": "business", "sections": [{{"heading": str, "after": str}}],
   "why": str, "decision": str}}  (changes a direction document the material lists: business
   model, customer, positioning, brand voice, pricing, glossary, competitors, hypotheses,
   marketing plan or constitution, when the founder states a new fact or decision about it or
   asks for the change. One entry per section: `heading` is the section's heading as listed,
   `after` its whole new text in the document's language; a heading not listed adds a section;
   `"remove": true` without `after` removes one. Change only the sections the fact touches, never
   the whole document. The founder confirms it before the file changes, so never say it changed.
   A hypothesis or a question ("and if we...") is not a fact: ask, do not edit. `decision` is a
   short title when it records a change of the product's direction, "" for a correction. A
   document that leaves the factory (terms, a page, a guide, an ad) is not a direction document:
   it becomes a card instead)
"""

TURN_CONTRACT = """
Respond with JSON only:
{{"reply": str, "ops": [op, ...], "questions": [str]}}
`reply` is what the founder reads: plain {language}, at most five short sentences, no file names,
code, stack traces or error names.
Lay `reply` out for a quick read in light Markdown (the window renders it): two or more
items (cards, options, points) go one per line as "- " bullets, **bold** only for the key word of
a point, and a question to the founder goes last, after a blank line. No headings or tables: the
reply is a chat message, not a document.
`ops` edit the DRAFT of the backlog and of the sprint; they are
proposals the founder can still change, and nothing reaches the backlog until the founder commits.
Never say a card was created or a sprint started. Operations:
- {{"op": "add", "title": str, "description": str, "group": str, "fit": "epic"|"outside"|"new",
   "epic_id": str, "epic_why": str, "new_epic": str, "priority": 1-5, "in_sprint": bool}}
   (`fit`, `epic_id`, `epic_why`, `new_epic`: how a new card meets the product epics the material
   lists, by id. "epic" only when it moves that epic's metric, with one sentence why; "outside"
   for a bug, upkeep or small improvement no epic covers; "new" with a name when it opens an
   outcome no epic covers, which the founder decides; when unsure, "outside". `group` is only a
   label cards filed together share.)
- {{"op": "update", "ref": "D1" or "S-004", "title"?: str, "description"?: str, "group"?: str,
   "priority"?: 1-5, "in_sprint"?: bool, "pinned"?: false}}  (a ref to a backlog card pulls it into
   the draft; for a card that already exists only `priority` and `in_sprint` can change, and
   `"pinned": false` hands a card the founder pinned by dragging back to the Product Owner's
   ranking, only when the founder asks for it)
- {{"op": "drop", "ref": "D1"}}  (takes a card out of the DRAFT only; the backlog keeps it)
- {{"op": "retire", "ref": "S-010", "reason": str}}  (a backlog card the founder calls obsolete or
   unwanted leaves the backlog for good when the meeting is applied; only when the founder asks;
   {{"op": "unretire", "ref": "S-010"}} undoes it; {{"op": "restore", "ref": "S-010"}} brings back a
   card an earlier meeting retired, when the founder asks. Say a card is back only with this op)
- {{"op": "groom", "ref": "S-010", "accept": bool}}  (the founder's answer to one of the
   Product Owner's backlog proposals the draft lists as waiting; also undoes one already in the
   draft. Only for a proposal the founder answers)
- {{"op": "goal", "text": str}}  (the sprint goal, one sentence)
- {{"op": "publish", "platform": "firebase"|"cloudflare"|"undecided"|"local", "reason": str,
   "budget"?: number}}  (the founder's decision about putting the product online, applied when
   the conversation is saved: only when the founder states it. "undecided" when they want it
   online without naming a platform, so the Architect suggests and they choose; "local" when they
   want it kept off the internet; "budget" is the monthly hosting budget in US$ they named. Any
   other platform they name goes in as that name: the factory studies it before adopting it. The
   platform's setup becomes a story of its own, so never add a card for it)
- {{"op": "adopt", "technology": str, "area": "hosting"|"database"|"auth"|"payments"|"email"|
   "storage"|"framework"|"language"|"other", "why": str}}  (the founder wants the product to use
   a technology, service or provider: the factory studies its viability, the founder decides, and
   only then it is planned and installed, so never add cards for it yourself. Only when the
   founder asks for it by name; `"drop": true` takes it back)
""" + DOC_EDIT_OP + """`priority` is 1 (urgent) to 5 (nice to have). `questions` repeats any question you asked in the
reply (at most two), or is empty. Return "ops": [] when the message needs no change to the draft.
The reply and the ops must say the same thing: every story you describe in `reply` needs its own
`add` op in the same answer. A `goal` op sets the sprint goal and never creates a story, so a reply
that says you prepared the work, with no `add` next to it, is wrong.
"""


@dataclass
class TurnResult:
    reply: str
    changes: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    failed: bool = False
    consult: bool = False  # the Master asked the Product Owner for the sprint proposal
    extra: dict[str, Any] = field(default_factory=dict)  # the rest of the model's answer


def open_epics(ctx: Any) -> dict[str, str]:
    """The open portfolio epics a brainstorm may change on save (ADR-0079), id -> name."""
    from loompa.lifecycle import Lifecycle

    return {e["id"]: e["name"] for e in Lifecycle(ctx).epics(open_only=True)}


def founder_text(text: str, limit: int = MAX_REPLY_CHARS) -> str:
    """A chat reply is founder-facing: hold it to the executive-language rule."""
    text = clip(text, limit)  # at a word, with "…": a cut mid-word read as a typo
    return sanitize_for_founder(text, max_chars=limit) if audit_executive_text(text) else text


def parse_turn(data: dict[str, Any]) -> tuple[str, list[Any], list[str]]:
    """`(reply, ops, questions)` from a model answer. Tolerates the older meeting shape
    (`stories`, `clarifications`) that smaller models still produce."""
    reply = str(data.get("reply") or data.get("message") or "").strip()
    ops = data.get("ops")
    ops = list(ops) if isinstance(ops, list) else []
    stories = data.get("stories")
    if isinstance(stories, list):
        ops += [{"op": "add", **s} for s in stories if isinstance(s, dict)]
    raw_questions = data.get("questions") or data.get("clarifications") or []
    if isinstance(raw_questions, (str, dict)):
        raw_questions = [raw_questions]
    questions = [t for t in (_question_text(q) for q in raw_questions) if t][:2]
    return reply, ops, questions


def _question_text(raw: Any) -> str:
    if isinstance(raw, dict):
        return str(raw.get("text") or raw.get("question") or "").strip()
    return str(raw or "").strip()


MAX_OPTIONS = 5


def parse_choices(data: dict[str, Any]) -> list[Choice]:
    """The questions that came with answers to click (ADR-0089): two to five short options
    each; a question with fewer is a plain question and stays typed."""
    raw_questions = data.get("questions") or []
    if isinstance(raw_questions, dict):
        raw_questions = [raw_questions]
    if not isinstance(raw_questions, list):
        return []
    out: list[Choice] = []
    for raw in raw_questions[:2]:
        if not isinstance(raw, dict):
            continue
        text = _question_text(raw)
        options = raw.get("options")
        if not text or not isinstance(options, list):
            continue
        seen: list[str] = []
        for o in options:
            label = founder_text(str(o or "").strip(), 120)
            if label and label not in seen:
                seen.append(label)
        if len(seen) >= 2:
            out.append(
                Choice(
                    text=founder_text(text, 300),
                    options=seen[:MAX_OPTIONS],
                    multi=raw.get("multi") is True,
                )
            )
    return out


async def run_turn(
    agent: LoompaAgent,
    board: ConversationBoard,
    conv: Conversation,
    text: str,
    *,
    system: str,
    context: str,
    toolbox: Toolbox,
    origin: str = "founder",
    fallback_ops: Callable[[str], list[dict[str, Any]]] | None = None,
    polish: Callable[[str], str] | None = None,
    rounds: int | None = None,
    max_tokens: int = 1800,
    contract: str = TURN_CONTRACT,
    task: str | None = None,
    cost_source: str = "meetings",
    unfold_only: bool = False,
) -> TurnResult:
    text = text.strip()
    if not text:
        raise ConversationError("escreva uma mensagem")
    history = render_transcript(conv)  # everything said before this message
    conv.turns.append(Turn(who="founder", text=text))
    if not conv.title:
        conv.title = (sanitize_for_founder(text, max_chars=80).splitlines() or [""])[0]
    board.save(conv)  # the message is safe even if the model call fails

    brainstorm = conv.kind == ConversationKind.BRAINSTORM
    docs_chat = conv.kind == ConversationKind.DOCS
    if brainstorm:
        draft = render_brainstorm(conv.draft)
    else:
        from loompa.lifecycle import Lifecycle

        draft = render_draft(conv.draft, Lifecycle(agent.ctx).statuses())
    from loompa import doc_edits

    try:  # the direction documents the host may change on the founder's confirmation (ADR-0080)
        documents = doc_edits.brief(agent.ctx, conv.draft, text, agent.role)
    except Exception:  # noqa: BLE001 - the turn goes on without the listing
        documents = ""
    user = (
        f"{context}\n\n"
        + (f"{documents}\n\n" if documents else "")
        + f"## Backlog\n{render_backlog(board.cards(), delivered=board.delivered())}\n\n"
        f"## Current draft\n{draft}\n\n"
        f"## Conversation so far\n{history}\n\n## Founder's message\n{text}"
    )
    if rounds is None:
        rounds = min(agent.ctx.config.schedule.agent_tool_iterations, CHAT_TOOL_ROUNDS)
    ops: list[Any] = []
    choices: list[Choice] = []  # questions with answers to click (ADR-0089)
    try:
        from loompa.finance.tracker import cost_source_scope

        with cost_source_scope(cost_source):
            data = await agent.ask_json_with_tools(
                system.format(language=agent.language) + contract.format(language=agent.language),
                user,
                toolbox,
                max_iterations=rounds,
                max_tokens=max_tokens,
                reasoning_effort=CHAT_REASONING_EFFORT,
                task=task,
            )
    except Exception as exc:  # noqa: BLE001 - the founder gets a plain note, Ops gets the detail
        # The traceback goes to the log, never to the event: `/api/factories/{slug}/events` is
        # read by the dashboard, and a bare message ("'list' object has no attribute 'get'")
        # is unreadable without it.
        log.exception("conversation %s failed in a turn", conv.id)
        agent.ctx.emit(
            "conversation.error",
            agent=agent.name,
            conversation_id=conv.id,
            error=f"{type(exc).__name__}: {exc}"[:300],
        )
        reply, questions, failed, consult, extra = FAILURE_REPLY, [], True, False, {}
        if fallback_ops is not None and not conv.draft.items:
            ops = fallback_ops(text)  # keep the day moving: a deterministic split of the goals
    else:
        reply, ops, questions = parse_turn(data)
        choices = parse_choices(data)
        failed, consult = False, data.get("consult_po") is True
        extra = {k: v for k, v in data.items() if k not in ("reply", "ops", "questions")}
        # a request the prompt puts at the top level, sent as an op instead (contas SP-004)
        for raw in [o for o in ops if isinstance(o, dict) and o.get("op") == "review_cards"]:
            ops.remove(raw)
            refs = raw.get("refs") or raw.get("ids") or raw.get("review_cards") or []
            extra["review_cards"] = list(refs) if isinstance(refs, list) else []

    edits = [o for o in ops if isinstance(o, dict) and o.get("op") == "doc_edit"]
    ops = [o for o in ops if o not in edits]
    report = apply_ops(
        conv.draft,
        ops,
        board.cards(),
        origin=origin,
        current=conv.mode == MeetingMode.CURRENT,
        brainstorm=brainstorm,
        docs_chat=docs_chat,
        unfold_only=unfold_only,
        by_model=not failed,  # the fallback's ops are the founder's own words, split
        epics=open_epics(agent.ctx) if brainstorm else None,
    )
    if edits and not failed:
        changed, refused = doc_edits.propose(agent.ctx, conv.draft, edits, conv.id)
        report.changes += changed
        report.ignored += refused
    if brainstorm and not failed:  # what the host asked stays open until it asks no more
        before = {c.text: c for c in conv.draft.choices}
        conv.draft.questions = [founder_text(q, 300) for q in questions if q.strip()][:2]
        # live 20/11: the host asked the same question again without its options and the
        # buttons vanished; a question still open keeps the options it came with
        given = {c.text for c in choices}
        conv.draft.choices = choices + [
            before[q] for q in conv.draft.questions if q in before and q not in given
        ]
    reply = founder_text(polish(reply) if polish else reply) or (
        "Atualizei o rascunho." if report.changes else "Certo. O que mais você quer ajustar?"
    )
    if report.ignored and not failed:
        # the reply was written with the edits it asked for, before they were checked: the
        # Master said "removi o card S-010" while the edit was refused (tamagotchi SP-002 meeting)
        reply += (
            " Ressalva: nem tudo o que descrevi entrou no rascunho — "
            + "; ".join(report.ignored)
            + "."
        )
    conv.turns.append(
        Turn(
            who="agent",
            name=agent.name,
            text=reply,
            changes=report.changes,
            ignored=report.ignored,
        )
    )
    board.save(conv)
    agent.ctx.emit(
        "conversation.turn",
        agent=agent.name,
        conversation_id=conv.id,
        kind=conv.kind.value,
        cards=len(conv.draft.items),
        in_sprint=len(conv.draft.in_sprint()),
        ignored=len(report.ignored),
    )
    return TurnResult(reply, report.changes, report.ignored, questions, failed, consult, extra)


@dataclass
class QuickStory:
    """What the dashboard's "nova história rápida" became (ADR-0017): a card the Product Owner
    filed, or a review conversation where it explains why it did not."""

    story_id: str | None = None
    triage: Triage | None = None
    conversation: Conversation | None = None


# ---------------------------------------------------------------------------- facade


class Conversations:
    """Sessions of one factory: the API the CLI and the dashboard use."""

    def __init__(self, ctx: EngineContext):
        self.ctx = ctx
        self.board = ConversationBoard(ctx.store, ctx.slug)

    def agent_for(self, kind: ConversationKind) -> Any:
        """Who answers the founder: the Product Owner in a review and in a Sprint Meeting
        (ADR-0062), the Product Manager in a brainstorm (it calls in the other roles, ADR-0020),
        the Master in the documents chat."""
        from loompa.agents.master import MasterAgent
        from loompa.agents.product_owner import ProductOwnerAgent

        if kind in (ConversationKind.REVIEW, ConversationKind.MEETING):
            return ProductOwnerAgent(self.ctx)
        if kind == ConversationKind.BRAINSTORM:
            from loompa.agents.master import BrainstormHost

            return BrainstormHost(self.ctx)
        return MasterAgent(self.ctx)

    def open(self, kind: ConversationKind, title: str = "") -> Conversation:
        """A new session. A review conversation is never opened by hand: it is born from a
        quick story the Product Owner did not file (`quick_story`). With a sprint running, a
        meeting waits for the founder to choose what it is about (`choose`, ADR-0018);
        otherwise it plans the next sprint, starting from the cards already planned for it (an
        inbox decision puts them there), so it sees, and can drop, everything that sprint would
        start with."""
        if kind == ConversationKind.REVIEW:
            raise ConversationError("a revisão do Product Owner nasce de uma história rápida")
        from loompa.kickoff import existing_product, gate_text, needs_kickoff, opening_question

        kickoff = needs_kickoff(self.ctx)
        if kickoff and kind != ConversationKind.BRAINSTORM:
            # a new factory has one door: its opening brainstorm (ADR-0089)
            raise ConversationError(gate_text(self.ctx))
        if kickoff and (opened := self._open_kickoff()) is not None:
            return opened  # the opening goes on where the founder left it
        if kind == ConversationKind.MEETING:
            # the first sprint waits for the opening's required answers (plan 27.3.10)
            from loompa.opening import pending_required
            from loompa.sprints import SprintBoard

            if not SprintBoard(self.ctx.store, self.ctx.slug).sprints() and (
                lacking := pending_required(self.ctx)
            ):
                raise ConversationError(
                    "Antes do primeiro sprint, falta responder na Caixa de Entrada: "
                    + "; ".join(lacking).lower()
                    + "."
                )
        conv = self.board.create(kind, title)
        if kickoff and kind == ConversationKind.BRAINSTORM:
            # plan 10.10: the opening of a factory with no code; the first question is fixed
            from loompa.company import filled
            from loompa.conversations import Kickoff
            from loompa.kickoff import opening_choices, preset_stack

            conv.draft.kickoff = Kickoff(
                existing=existing_product(self.ctx),
                commercial=self.ctx.config.factory.kind == "commercial",
                brand_known=bool(filled(self.ctx.factory.paths.loompa, "brand")),
            )
            if not conv.draft.kickoff.existing and (preset := preset_stack(self.ctx)):
                # the preset already wrote the skeleton: its stack is chosen (plan 27.3.5)
                conv.draft.kickoff.stacks, conv.draft.kickoff.chosen = [preset], 1
            conv.turns.append(
                Turn(who="agent", name=self.agent_for(kind).name, text=opening_question(self.ctx))
            )
            conv.draft.choices = opening_choices(self.ctx)
            self.board.save(conv)
            self.ctx.emit("kickoff.opened", conversation_id=conv.id)
        if (
            kind == ConversationKind.MEETING
            and SprintBoard(self.ctx.store, self.ctx.slug).running() is None
        ):
            self._plan_next(conv)
            self.board.save(conv)
        if kind == ConversationKind.DOCS:
            intro = (
                "Olá! Estou à disposição para tirar dúvidas, explicar decisões e navegar pelos "
                "documentos da empresa no Vault. Se quiser propor alterações em algum documento, "
                "posso incluir a sugestão no rascunho para você enviar ao Product Owner."
            )
            conv.turns.append(
                Turn(who="agent", name=self.agent_for(kind).name, text=intro)
            )
            self.board.save(conv)
        self.ctx.emit("conversation.opened", conversation_id=conv.id, kind=conv.kind.value)
        return conv

    def _open_kickoff(self) -> Conversation | None:
        """The opening brainstorm already under way, if any: there is only one per factory."""
        for conv in self.board.list(ConversationStatus.OPEN):
            if conv.kind == ConversationKind.BRAINSTORM and conv.draft.kickoff is not None:
                return conv
        return None

    def _plan_next(self, conv: Conversation) -> None:
        conv.mode = MeetingMode.NEXT
        planned = SprintBoard(self.ctx.store, self.ctx.slug).open_sprint()
        if planned is None:
            return
        conv.draft.sprint_id = planned.id
        conv.draft.goal = conv.draft.goal or planned.goal
        ops = [{"op": "update", "ref": sid, "in_sprint": True} for sid in planned.story_ids]
        if ops:
            apply_ops(conv.draft, ops, self.board.cards())

    def choose(self, conversation_id: str, mode: MeetingMode) -> Conversation:
        """With a sprint running, the founder says what the meeting is about: the running
        sprint (its cards come into the draft as they are now) or the next one, assembled to
        wait for the running one (not recommended: what this sprint teaches is not in yet)."""
        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.MEETING or conv.mode is not None:
            raise ConversationError("esta reunião já sabe do que trata")
        mode = MeetingMode(mode)
        running = SprintBoard(self.ctx.store, self.ctx.slug).running()
        if mode == MeetingMode.CURRENT:
            if running is None:
                raise ConversationError("não há sprint em andamento")
            conv.mode = mode
            conv.draft.sprint_id, conv.draft.goal = running.id, running.goal
            conv.draft.members = list(running.story_ids)
            conv.draft.members_deps = True
            for sid in running.story_ids:
                row = self.ctx.store.get_story(sid)
                if row is None:
                    continue
                conv.draft.items.append(
                    DraftItem(
                        key=sid,
                        title=row["title"],
                        epic=row.get("epic", ""),
                        priority=to_scale(row["priority"]),
                        in_sprint=True,
                        story_id=sid,
                        origin=row.get("origin", "founder"),
                        stage=row["stage"],
                        depends_on=list(row.get("depends_on") or []),
                    )
                )
            text = _current_intro(running.id)
        else:
            self._plan_next(conv)
            text = (
                f"Certo: vamos pré-montar o próximo sprint. Ele fica esperando o {running.id} "
                "terminar; para disparar, abra uma nova reunião depois e eu mostro como revisar "
                "e iniciar."
                if running
                else "Certo: vamos montar o próximo sprint."
            )
        conv.turns.append(Turn(who="agent", name=self.agent_for(conv.kind).name, text=text))
        self.board.save(conv)
        self.ctx.emit("meeting.mode", conversation_id=conv.id, mode=mode.value)
        return conv

    async def brief(self, conversation_id: str) -> str:
        """A Sprint Meeting's opening (ADR-0062), counted in code: the Product Manager's status
        of the product (phase, epics, challenges, numbers), then the Product Owner's summary of
        the sprint and the work, which hosts the meeting from here."""
        from loompa.agents.product_manager import ProductManagerAgent

        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.MEETING:
            raise ConversationError("só a reunião de sprint abre com um parecer")
        status = ProductManagerAgent(self.ctx).status(conv)
        text = self.agent_for(conv.kind).brief(conv)
        self.board.save(conv)
        self.ctx.emit("meeting.briefed", conversation_id=conv.id)
        return f"{status}\n\n{text}"

    async def say(self, conversation_id: str, text: str) -> TurnResult:
        conv = self.board.require(conversation_id)
        if conv.kind == ConversationKind.MEETING and conv.mode is None:
            raise ConversationError(
                "escolha primeiro: ajustar o sprint em andamento ou pré-montar o próximo"
            )
        if conv.kind == ConversationKind.BRAINSTORM and text.strip():
            if self._answers_the_split(conv):
                return await self._answer_split(conv, text)
            self._reopen(conv)  # talking again reopens the direction the founder approved
        if conv.kind == ConversationKind.MEETING and conv.draft.pm_open():
            from loompa.agents.product_manager import ProductManagerAgent

            return await ProductManagerAgent(self.ctx).meeting_turn(conv, text)
        if self._po_hosts(conv, text):
            return await self._po_turn(conv, text)
        if conv.kind == ConversationKind.MEETING:
            return await self.agent_for(conv.kind).meeting_turn(conv, text)
        turn = await self.agent_for(conv.kind).converse(conv, text)
        if conv.kind == ConversationKind.REVIEW and not turn.failed:
            conv = self.board.require(conversation_id)
            if conv.draft.review is not None and conv.draft.review.admit:
                await self.commit(conversation_id)  # approved: the Product Owner files it now
        return turn

    # ----------------------------------------------------------- brainstorm (ADR-0020)
    def _brainstorm(self, conversation_id: str) -> Conversation:
        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.BRAINSTORM:
            raise ConversationError("isso só vale num brainstorm")
        return conv

    def _po_hosts(self, conv: Conversation, text: str) -> bool:
        """In a meeting about the next sprint, the founder's answer to the question the Product
        Owner's proposal ended on goes straight to a new proposal: a chat turn in between only
        relayed it, one call and minutes each (tamagotchi C-053, 15/10)."""
        from loompa.conversations import MeetingMode

        if conv.kind != ConversationKind.MEETING or conv.mode == MeetingMode.CURRENT:
            return False
        proposal = conv.draft.proposal
        if not text.strip() or proposal is None or proposal.turn != len(conv.turns) - 1:
            return False
        return conv.turns[-1].text.rstrip().endswith("?")

    async def _po_turn(self, conv: Conversation, text: str) -> TurnResult:
        from loompa.agents.product_owner import ProductOwnerAgent

        conv.turns.append(Turn(who="founder", text=text))
        self.board.save(conv)
        turn = await ProductOwnerAgent(self.ctx).propose_sprint(conv)
        self.board.save(conv)
        return turn

    def _answers_the_split(self, conv: Conversation) -> bool:
        """The Product Owner's proposal ended on a question, and the founder is answering it."""
        from loompa.agents.product_owner import ProductOwnerAgent

        last = conv.turns[-1] if conv.turns else None
        return (
            conv.draft.split is not None
            and conv.draft.approved is not None
            and last is not None
            and last.who == "agent"
            and last.name == ProductOwnerAgent.display
            and last.text.rstrip().endswith("?")
        )

    async def _answer_split(self, conv: Conversation, text: str) -> TurnResult:
        """The answer to the Product Owner's question goes to the Product Owner, who proposes
        again; the first OK stands. tamagotchi C-052 (15/10): answering "dash or zeros?" reopened
        the direction, dropped the proposal and the approval, and the founder had to say it
        again, approve again and save again (about ten minutes)."""
        from loompa.agents.product_owner import ProductOwnerAgent

        conv.turns.append(Turn(who="founder", text=text))
        answer = f"Founder's answer to the Product Owner: {text.strip()}"
        conv.draft.direction = f"{conv.draft.direction}\n{answer}".strip()
        conv.draft.approved.direction = conv.draft.direction
        self.board.save(conv)
        turn = await ProductOwnerAgent(self.ctx).propose_split(conv)
        self.board.save(conv)
        return turn

    def _reopen(self, conv: Conversation) -> bool:
        """The founder went back to the conversation after the first OK: the approval and the
        Product Owner's split no longer stand."""
        if not conv.draft.reopen():
            return False
        self.board.save(conv)
        self.ctx.emit("brainstorm.reopened", conversation_id=conv.id)
        return True

    async def consult(self, conversation_id: str, role: str, question: str) -> TurnResult:
        """The founder asks a role for an opinion directly (the Master asks on its own too)."""
        from loompa.agents.brainstorm import CONSULTANTS, consult, opinion_text

        conv = self._brainstorm(conversation_id)
        who = CONSULTANTS.get(role.strip().lower())
        question = question.strip()
        if who is None:
            raise ConversationError(f"não há um papel “{role}” para consultar")
        if not question:
            raise ConversationError("diga o que perguntar")
        self._reopen(conv)
        conv.turns.append(Turn(who="founder", text=f"Parecer do {who.role.title()}: {question}"))
        self.board.save(conv)  # the question is safe even if the role cannot answer
        opinion = await consult(self.ctx, self.board, conv, who.role, question, asked_by="founder")
        return TurnResult(opinion_text(opinion), failed=opinion.failed)

    def focus_epic(self, conversation_id: str, epic_id: str) -> Conversation:
        """A brainstorm about one epic (ADR-0068 §4): the cards it files are born in it, set by
        code at the split, not by the model's reading of the text."""
        from loompa.lifecycle import Lifecycle

        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.BRAINSTORM:
            raise ConversationError("só um brainstorm é focado num épico")
        if epic_id and Lifecycle(self.ctx).epic_ref(epic_id) is None:
            raise ConversationError("esse épico não existe ou já foi encerrado")
        conv.draft.focus_epic = epic_id.upper()
        return self.board.save(conv)

    def _settle_portfolio(self, conv: Conversation, result: CommitResult) -> list[str]:
        """On save (ADR-0079): the rumo's new epics are created and gather their backlog cards
        (ADR-0072), the open epics it changed are rewritten or ended, a split card that named a
        new epic by its key (EP1) points at the epic now made, and the cards the founder let go
        leave the backlog through the Product Owner. Each id and change is saved as soon as it
        exists: a retry never creates or applies twice."""
        from loompa.agents.master import MasterAgent
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.lifecycle import Lifecycle

        lc, po, lines = Lifecycle(self.ctx), ProductOwnerAgent(self.ctx), []
        for e in conv.draft.epics:
            if not e.epic_id:
                e.epic_id = lc.create_epic(
                    e.name, e.goal, e.metric, why=f"nasceu do brainstorm {conv.id}"
                )
                self.board.save(conv)
            linked = []
            for sid in e.cards:
                try:  # only the Product Owner writes a card's epic (ADR-0008)
                    po.set_card_epic(sid, e.epic_id, "epic", f"reunido no brainstorm {conv.id}")
                    linked.append(sid)
                except ValueError:
                    continue  # the card left the backlog since: the epic stands without it
            lines.append(f"• {e.epic_id} {e.name}" + (f": {', '.join(linked)}" if linked else ""))
        made = {e.key: e.epic_id for e in conv.draft.epics if e.epic_id}
        for item in conv.draft.split or []:
            if item.epic_id in made:
                item.epic_id, item.epic_fit = made[item.epic_id], "epic"
        for eid, edit in list(conv.draft.epic_edits.items()):
            try:
                if edit.get("status") == "dropped":
                    lc.set_epic_status(eid, "dropped")
                    lines.append(f"• {eid} encerrado")
                else:  # the founder's OK on the brainstorm is the founder's edit
                    lc.update_epic(eid, **edit)
                    lines.append(f"• {eid} atualizado")
            except (KeyError, ValueError):
                lines.append(f"• {eid} não mudou: já não está aberto")
            conv.draft.epic_edits.pop(eid)
            self.board.save(conv)
        if conv.draft.retire:
            MasterAgent(self.ctx)._retire_cards(conv.draft, result)
            if result.retired:
                lines.append(f"• saíram do backlog: {', '.join(result.retired)}")
            conv.draft.retire = {}
            conv.draft.grooming = [g for g in conv.draft.grooming if g.accepted is None]
            self.board.save(conv)
        return lines

    def _unanswered(self, conv: Conversation, force: bool, *, saving: bool = True) -> None:
        """An OK over open questions asks first (ADR-0079): C-106 was approved and saved while
        the metric, the store cards and the delivered pieces were three questions unanswered.
        An OK that saves asks first over the cards still waiting for "aceitar" or "manter" too:
        C-107 (SP-035) was saved at its single OK with the four store cards waiting, and they
        stayed in the backlog as in C-106."""
        if force:
            return
        if conv.draft.questions:
            raise ConversationError(
                "ainda há perguntas sem resposta: "
                + " · ".join(conv.draft.questions)
                + " — responda na conversa ou confirme que segue assim"
            )
        waiting = [g.ref for g in conv.draft.grooming if g.founder and g.accepted is None]
        if saving and waiting:
            raise ConversationError(
                "ainda há cards esperando a sua resposta (aceitar ou manter): "
                + ", ".join(waiting)
                + " — responda a cada um ou confirme que segue assim"
            )

    def choose_epic(
        self,
        conversation_id: str,
        choice: str,
        *,
        epic_id: str = "",
        name: str = "",
        goal: str = "",
        metric: str = "",
    ) -> Conversation:
        """The founder's answer before the first OK when the direction looks like an epic
        (ADR-0071): create one from it, put it in an open one, or keep it out of the portfolio.
        Creating is the founder's decision, made here; the new epic joins the end of the queue."""
        from loompa.lifecycle import Lifecycle

        conv = self._brainstorm(conversation_id)
        if conv.draft.approved is not None:
            raise ConversationError("o rumo já foi aprovado: volte à conversa para mudar")
        if choice == "new":
            if not name.strip() or not metric.strip():
                raise ConversationError("dê um nome e uma métrica ao épico")
            epic_id = Lifecycle(self.ctx).create_epic(
                name, goal, metric, why=f"nasceu do brainstorm {conv.id}"
            )
        elif choice == "existing":
            if not epic_id:
                raise ConversationError("escolha o épico")
        elif choice != "none":
            raise ConversationError(f"escolha desconhecida: {choice}")
        if epic_id:
            self.focus_epic(conversation_id, epic_id)
            conv = self.board.require(conversation_id)
        conv.draft.epic_choice = choice
        return self.board.save(conv)

    async def discover(self, conversation_id: str) -> TurnResult:
        """Discovery in a commercial product's brainstorm (plan 16.2): the Analyst's cited
        competitors, then the product manager's Lean Canvas and hypotheses, to the inbox. It
        runs in the background (live 20/11: ten minutes with the chat held); the result joins
        the conversation when done (`discovery.wait`)."""
        from loompa.discovery import DiscoveryError, start_discovery

        conv = self._brainstorm(conversation_id)
        self._reopen(conv)
        conv.turns.append(Turn(who="founder", text="Descoberta do produto"))
        try:
            start_discovery(self.ctx, self.board, conv)
        except DiscoveryError as exc:
            raise ConversationError(str(exc)) from None
        if conv.draft.kickoff is not None:  # the opening's host does not offer it again
            conv.draft.kickoff.discovered = True
            reply = (
                "Pedi a pesquisa ao Analista: leva alguns minutos. O parecer aparece aqui, e os "
                "concorrentes entram nos documentos da empresa quando você gravar o plano. Pode "
                "seguir conversando."
            )
        else:
            reply = (
                "Pedi a pesquisa ao Analista: leva alguns minutos. O parecer aparece aqui e o "
                "Lean Canvas, os concorrentes e as hipóteses chegam à Caixa de Entrada; só entram "
                "nos documentos da empresa se você mandar gravar. Pode seguir conversando."
            )
        conv.turns.append(Turn(who="agent", name="Product Manager Loompa", text=reply))
        self.board.save(conv)
        return TurnResult(reply)

    async def approve(self, conversation_id: str, *, force: bool = False) -> TurnResult:
        """The founder's first OK: the direction stands, and the Product Owner proposes how it
        becomes cards. Nothing is written until the second OK (`commit`), epics included
        (ADR-0079); a rumo with no idea to split has no second OK, so it is saved here.
        `force`: the founder goes on over the questions still open."""
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.conversations import Approval, CommitResult

        conv = self._brainstorm(conversation_id)
        if not conv.draft.items and not conv.draft.direction:
            raise ConversationError("ainda não há um rumo para aprovar: conte a ideia primeiro")
        # a rumo with no idea is saved at this OK: its waiting cards are answered first
        self._unanswered(conv, force, saving=not conv.draft.items)
        lacking = [e.name for e in conv.draft.epics if not e.epic_id and not e.metric.strip()]
        if lacking:  # an epic is a bet with a measured result (ADR-0072)
            raise ConversationError(
                "falta a métrica do épico " + ", ".join(f"“{n}”" for n in lacking)
                + ": peça ao Gerente de Produto ou tire-o do rumo"
            )
        kickoff = conv.draft.kickoff
        if kickoff is not None:  # plan 10.10: checked in code before the first OK
            from loompa.factory_kind import profile
            from loompa.kickoff import apply_existing, apply_stack, missing

            lacking = missing(conv.draft)
            if kickoff.existing and profile(self.ctx.config).phases and not kickoff.phase:
                lacking.append("a fase em que o produto está hoje")
            if lacking:
                raise ConversationError(
                    "Antes de aprovar a abertura, falta: " + "; ".join(lacking) + "."
                )
            vision = kickoff.vision or conv.draft.direction
            if kickoff.existing:
                apply_existing(self.ctx, kickoff, vision)
            else:
                apply_stack(self.ctx, kickoff, vision)
            from loompa.opening_guide import apply_phases

            # before the split: the rumo's epics are born in the phase the product starts in
            for note in apply_phases(self.ctx, kickoff):
                log.info("kickoff phase field left out: %s", note)
        conv.draft.approved = Approval(
            direction=conv.draft.direction, ideas=[i.key for i in conv.draft.items]
        )
        self.board.save(conv)
        self.ctx.emit("brainstorm.approved", conversation_id=conv.id, ideas=len(conv.draft.items))
        draft = conv.draft
        if not draft.items and (draft.epics or draft.epic_edits or draft.retire):
            # only the portfolio and the backlog change: nothing for the Product Owner to split
            result = CommitResult()
            made = self._settle_portfolio(conv, result)
            text = "Gravei as mudanças do rumo; estão em Entregas › Épicos.\n" + "\n".join(made)
            draft.split, draft.questions = [], []
            conv.turns.append(Turn(who="agent", name="Product Manager Loompa", text=text))
            conv.result = result.as_dict()
            conv.status = ConversationStatus.COMMITTED
            self.board.save(conv)
            self.ctx.emit("conversation.committed", conversation_id=conv.id, kind="brainstorm")
            return TurnResult(text, changes=made)
        turn = await ProductOwnerAgent(self.ctx).propose_split(conv)
        if kickoff is not None:
            from loompa.kickoff import RUN_TITLE, SKELETON_TITLE, add_run_card, add_skeleton

            first, title = (
                (add_run_card(conv.draft, self.ctx.root), RUN_TITLE)
                if kickoff.existing
                else (add_skeleton(conv.draft, self.ctx.root), SKELETON_TITLE)
            )
            if first is not None and conv.turns:
                conv.turns[-1].changes.insert(
                    0, f"primeiro card: “{title}”; os outros dependem dele"
                )
        self.board.save(conv)
        return turn

    def reopen(self, conversation_id: str) -> Conversation:
        """Back from the Product Owner's split to the conversation."""
        conv = self._brainstorm(conversation_id)
        if self._reopen(conv):
            conv.turns.append(
                Turn(
                    who="agent",
                    name=self.agent_for(conv.kind).name,
                    text="Certo, voltamos à conversa. A divisão do Product Owner foi deixada de "
                    "lado; quando o rumo estiver bom, aprove de novo.",
                )
            )
            self.board.save(conv)
        return conv

    async def propose(self, conversation_id: str) -> TurnResult:
        """The Product Owner's sprint proposal (plan 10.2); the sprint starts only after one.
        A meeting that plans a sprint has the backlog groomed first, once (ADR-0038): every
        sprint starts from this proposal, and it is the step where the founder already waits on
        the Product Owner (in the meeting's opening the panel would wait minutes)."""
        from loompa.agents.product_owner import ProductOwnerAgent

        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.MEETING:
            raise ConversationError("só a reunião de sprint tem proposta de sprint")
        if conv.mode is None:
            raise ConversationError(
                "escolha primeiro: ajustar o sprint em andamento ou pré-montar o próximo"
            )
        from loompa.llm import outlast_pause

        po = ProductOwnerAgent(self.ctx)

        async def run() -> TurnResult:
            conv = self.board.require(conversation_id)  # read again after a pause
            if conv.mode == MeetingMode.NEXT and not conv.draft.groomed:
                await po.groom(conv)
                self.board.save(conv)
            turn = await po.propose_sprint(conv)
            self.board.save(conv)
            return turn

        # a pause of the line holds the proposal; the play resumes it (the founder's request)
        return await outlast_pause(self.ctx.router, run)

    async def review_cards(self, conversation_id: str, refs: list[str]) -> TurnResult:
        """The Product Owner reviews old backlog cards against the code and proposes which
        retire; the retirements are draft edits the founder can still undo."""
        from loompa.agents.product_owner import ProductOwnerAgent

        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.MEETING:
            raise ConversationError("só a reunião de sprint revisa cards do backlog")
        turn = await ProductOwnerAgent(self.ctx).review_cards(conv, refs)
        self.board.save(conv)
        return turn

    # ----------------------------------------------- a new idea in a Sprint Meeting (ADR-0062)
    def _meeting(self, conversation_id: str) -> Conversation:
        conv = self.board.require(conversation_id)
        if conv.kind != ConversationKind.MEETING:
            raise ConversationError("isso só vale na reunião de sprint")
        if conv.mode is None:
            raise ConversationError(
                "escolha primeiro: ajustar o sprint em andamento ou pré-montar o próximo"
            )
        return conv

    async def call_pm(self, conversation_id: str, idea: str = "") -> TurnResult:
        """The founder calls the Product Manager into the meeting for a new idea (the Product
        Owner offers it, `draft.pm_offer`; the founder's button decides). From here the PM takes
        the turns until the founder discards the idea or sends it to the Product Owner."""
        from loompa.agents.product_manager import ProductManagerAgent
        from loompa.conversations import PmTalk

        conv = self._meeting(conversation_id)
        if conv.draft.pm_open():
            raise ConversationError("o Product Manager já está na reunião")
        idea = idea.strip() or conv.draft.pm_offer
        conv.draft.pm = PmTalk(idea=clip(idea, 300), at_turn=len(conv.turns))
        conv.draft.pm_offer = ""
        self.board.save(conv)
        self.ctx.emit("meeting.pm_called", conversation_id=conv.id)
        pm = ProductManagerAgent(self.ctx)
        if idea:
            return await pm.meeting_turn(conv, f"Ideia nova: {idea}")
        text = (
            "Sou o Product Manager. Conte a ideia nova: vemos juntos se ela serve ao produto "
            "agora. No fim, você decide se ela vai ao Product Owner para o backlog ou fica de "
            "fora; o sprint espera aqui enquanto isso."
        )
        conv.turns.append(Turn(who="agent", name=pm.name, text=text))
        self.board.save(conv)
        return TurnResult(text)

    async def pm_decide(self, conversation_id: str, *, send: bool) -> TurnResult:
        """The founder ends the Product Manager's part: the idea is discarded, or its cards go to
        the Product Owner, which reads each one like a quick story (duplicates, vague, too big)
        and files what it admits. Then the Product Owner takes the meeting back; a card filed now
        enters this sprint only through a new proposal."""
        from loompa.agents.product_manager import ProductManagerAgent
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.conversations import DraftItem

        conv = self._meeting(conversation_id)
        pm = conv.draft.pm
        if pm is None or pm.status != "open":
            raise ConversationError("o Product Manager não está na reunião")
        po = ProductOwnerAgent(self.ctx)
        pm_name = ProductManagerAgent(self.ctx).name
        if not send:
            pm.status = "discarded"
            conv.turns.append(
                Turn(who="agent", name=pm_name, text="Certo: a ideia fica de fora do backlog.")
            )
            back = "Voltamos ao sprint, com o backlog como estava."
        else:
            ideas = pm.ideas or (
                [DraftItem(key="P1", title=clip(pm.idea, 100), description=pm.idea)]
                if pm.idea
                else []
            )
            if not ideas:
                raise ConversationError("ainda não há ideia para mandar ao Product Owner")
            said_before = [t.text for t in conv.turns[pm.at_turn :] if t.who == "founder"]
            conv.turns.append(Turn(who="founder", text="Mandar ao Product Owner"))
            self.board.save(conv)
            for item in ideas:
                verdict = await po.triage_request(
                    item.title,
                    item.description,
                    conversation=render_transcript(conv, limit=12),
                )
                if verdict.admit:
                    said = (
                        [talk_scope(item, [i.title for i in ideas if i is not item], said_before)]
                        if len(ideas) > 1
                        else said_before or [item.title]
                    )
                    added = po.file_request(verdict, said)
                    if added.created:
                        pm.filed.append(added.story_id)
                        continue
                    pm.held.append(f"“{item.title}”: {added.story_id} já tem esse título")
                    continue
                pm.held.append(f"“{item.title}”: {clip(verdict.reason, 200)}")
            pm.status = "sent"
            back = _filed_summary(self.ctx, pm.filed, pm.held)
        conv.draft.pm_talks.append(pm)
        conv.draft.pm = None
        conv.turns.append(Turn(who="agent", name=po.name, text=founder_text(back)))
        self.board.save(conv)
        self.ctx.emit(
            "meeting.pm_done",
            conversation_id=conv.id,
            sent=send,
            filed=pm.filed,
            held=len(pm.held),
        )
        return TurnResult(back, changes=[f"no backlog: {sid}" for sid in pm.filed])

    async def quick_story(self, title: str, description: str = "", priority: int = 3) -> QuickStory:
        """The founder's quick story (plan 10.6): the Product Owner reads it first. Approved, it
        is filed as the Product Owner wrote it (the founder's words stay on the card); refused,
        nothing is written and a review conversation opens with the reason."""
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.conversations import from_scale

        title, description = title.strip(), description.strip()
        if not title:
            raise ConversationError("uma história precisa de título")
        from loompa.kickoff import gate_text, needs_kickoff

        if needs_kickoff(self.ctx):
            raise ConversationError(gate_text(self.ctx))
        po = ProductOwnerAgent(self.ctx)
        said = "\n".join(p for p in (title, description) if p)
        verdict = await po.triage_request(title, description)
        if verdict.admit:
            added = po.file_request(verdict, [said], priority=from_scale(priority))
            if added.created:
                return QuickStory(story_id=added.story_id, triage=verdict)
            verdict = verdict.model_copy(
                update={
                    "admit": False,
                    "reason_code": "duplicate",
                    "duplicate_of": added.story_id,
                    "reason": "Há um card aberto com o mesmo título.",
                }
            )
        conv = self.board.create(ConversationKind.REVIEW, title)
        conv.turns.append(Turn(who="founder", text=said))
        conv.draft.items = [
            DraftItem(
                key="D1",
                title=verdict.title or title,
                description=verdict.description or description,
                epic=verdict.epic,
                epic_id=verdict.link.get("epic_id", ""),
                epic_fit=verdict.link.get("fit", ""),
                note=verdict.reason,
            )
        ]
        conv.draft.next_key = 2
        conv.draft.review = verdict
        conv.turns.append(Turn(who="agent", name=po.name, text=po.refusal_text(verdict)))
        self.board.save(conv)
        self.ctx.emit(
            "conversation.opened",
            conversation_id=conv.id,
            kind=conv.kind.value,
            reason_code=verdict.reason_code,
        )
        return QuickStory(triage=verdict, conversation=conv)

    def edit(self, conversation_id: str, ops: list[Any], *, split: bool = False) -> OpsReport:
        """The founder's own edits (checkboxes, priorities, removing a card): the same
        operations the model uses, so the chat and the panel agree. In a brainstorm, `split`
        edits the Product Owner's proposed cards (priority, or leaving one out); editing the
        ideas after the first OK takes the approval back."""
        conv = self.board.require(conversation_id)
        if conv.kind == ConversationKind.REVIEW:
            raise ConversationError("o pedido em revisão muda pela conversa com o Product Owner")
        if conv.kind == ConversationKind.BRAINSTORM:
            return self._edit_brainstorm(conv, ops, split=split)
        if conv.kind == ConversationKind.MEETING and conv.mode is None:
            raise ConversationError(
                "escolha primeiro: ajustar o sprint em andamento ou pré-montar o próximo"
            )
        delivered = frozenset(
            r["id"] for r in self.ctx.store.list_stories(self.ctx.slug, stage=Stage.DONE)
        )
        report = apply_ops(
            conv.draft,
            ops,
            self.board.cards(),
            current=conv.mode == MeetingMode.CURRENT,
            docs_chat=conv.kind == ConversationKind.DOCS,
            unfold_only=conv.kind == ConversationKind.MEETING,  # ADR-0062 §1
            delivered=delivered,
        )
        for op in ops:  # the founder's own picks outlast the Product Owner's next proposal
            if isinstance(op, dict) and "in_sprint" in op and op.get("ref"):
                item = conv.draft.find(str(op["ref"]))
                if item is not None:
                    item.founder_pick = bool(op["in_sprint"])
                    # the Product Owner's "Fora: …" no longer holds once the founder chose
                    # (SP-022, finding 35)
                    item.note = "incluído por você" if item.founder_pick else "tirado por você"
        self.board.save(conv)
        self.ctx.emit("conversation.edited", conversation_id=conv.id, changes=len(report.changes))
        return report

    def _edit_brainstorm(self, conv: Conversation, ops: list[Any], *, split: bool) -> OpsReport:
        from loompa.conversations import Draft

        if split:
            if conv.draft.split is None:
                raise ConversationError("ainda não há uma divisão do Product Owner para ajustar")
            wanted = [
                o
                for o in ops
                if isinstance(o, dict) and str(o.get("op") or "").lower() in ("update", "drop")
            ]
            temp = Draft(items=conv.draft.split)
            report = apply_ops(temp, wanted, {}, brainstorm=True)
            if len(wanted) < len(ops):
                report.ignored.append(
                    "na divisão do Product Owner só a prioridade muda ou um card sai"
                )
            conv.draft.split = temp.items
        else:
            report = apply_ops(
                conv.draft, ops, self.board.cards(), brainstorm=True, epics=open_epics(self.ctx)
            )
            # answering a retirement leaves the approved direction and the split standing
            if report.changes and any(
                str(o.get("op") or "").lower() not in ("dismiss", "restore", "groom")
                for o in ops
                if isinstance(o, dict)
            ):
                self._reopen(conv)
        self.board.save(conv)
        self.ctx.emit("conversation.edited", conversation_id=conv.id, changes=len(report.changes))
        return report

    def touches_work_in_flight(self, conversation_id: str) -> bool:
        """Committing this meeting would take out, restart or cancel a story that may be
        executing right now: those stories stop first (`work_in_flight`)."""
        return bool(self.work_in_flight(conversation_id))

    def work_in_flight(self, conversation_id: str) -> set[str]:
        """The stories at work that committing this meeting takes out, restarts or cancels."""
        conv = self.board.require(conversation_id)
        if conv.mode != MeetingMode.CURRENT:
            return set()
        moving = {
            i.story_id
            for i in conv.draft.items
            if i.story_id in conv.draft.members
            and (conv.draft.cancel_sprint or i.restart or not i.in_sprint)
        }
        return {
            sid
            for sid in moving
            if (row := self.ctx.store.get_story(sid)) is not None and row["stage"] in AT_WORK
        }

    async def commit(
        self,
        conversation_id: str,
        *,
        start_sprint: bool = False,
        plan_next: bool = False,
        goal: str = "",
        force: bool = False,
        rank_later: bool = False,
    ) -> CommitResult:
        """End the session. A meeting about the next sprint sends its cards to the backlog
        through the Product Owner and, with `start_sprint`, starts the sprint or, with
        `plan_next`, assembles it to wait for the running one. A meeting about the running
        sprint applies its changes to it. A brainstorm asks the Product Owner to admit the
        ideas; whatever it holds back stays in the draft for another round. A review files the
        request once the Product Owner approves it, or with `force` when the founder has the
        last word."""
        from loompa.agents.product_owner import ProductOwnerAgent

        conv = self.board.require(conversation_id)
        if (start_sprint or plan_next) and conv.kind != ConversationKind.MEETING:
            raise ConversationError("só uma reunião de sprint pode começar um sprint")
        if conv.kind == ConversationKind.BRAINSTORM and conv.draft.split is None:
            raise ConversationError(
                "aprove o rumo primeiro: o Product Owner propõe os cards e você confirma"
            )
        if conv.kind == ConversationKind.MEETING and conv.mode is None:
            raise ConversationError(
                "escolha primeiro: ajustar o sprint em andamento ou pré-montar o próximo"
            )
        if conv.kind == ConversationKind.DOCS and not conv.draft.items:
            raise ConversationError(
                "não há sugestões de alteração no rascunho para enviar ao Product Owner"
            )
        try:
            if conv.kind == ConversationKind.MEETING and conv.draft.pm_open():
                raise ConversationError(
                    "o Product Manager ainda está na reunião: descarte a ideia ou mande ao "
                    "Product Owner antes de aplicar"
                )
            if conv.kind == ConversationKind.MEETING and conv.mode == MeetingMode.CURRENT:
                from loompa.agents.master import MasterAgent

                master = MasterAgent(self.ctx)
                result = await master.commit_sprint_changes(conv)
                closing = master.name, _changes_summary(result, conv)
            elif conv.kind == ConversationKind.MEETING:
                from loompa.agents.master import MasterAgent

                master = MasterAgent(self.ctx)  # the sprint starts only through the Master
                result = await master.commit_meeting(
                    conv,
                    start_sprint=start_sprint,
                    plan_next=plan_next,
                    goal=goal,
                    rank_later=rank_later,
                )
                if result.sprint_id and conv.draft.pages:
                    record_pages(self.ctx, conv, result.sprint_id)
                closing = master.name, _meeting_summary(result, start_sprint, plan_next)
            elif conv.kind == ConversationKind.REVIEW:
                po = ProductOwnerAgent(self.ctx)
                result = po.commit_review(conv, force=force)
                closing = po.name, _review_summary(result, conv)
            elif conv.kind == ConversationKind.DOCS:
                po = ProductOwnerAgent(self.ctx)
                result = await po.apply_docs_draft(conv)
                closing = po.name, _docs_summary(result, conv)
            else:  # a brainstorm: the second OK files the Product Owner's split
                from loompa.conversations import CommitResult

                self._unanswered(conv, force)
                po = ProductOwnerAgent(self.ctx)
                portfolio = CommitResult()
                settled = self._settle_portfolio(conv, portfolio)  # first: a card may name EP1
                result = await po.apply_split(conv)
                result.retired = portfolio.retired
                conv.draft.questions = []
                closing = (
                    po.name,
                    _split_summary(result, conv)
                    + ("\n\nNo portfólio e no backlog:\n" + "\n".join(settled) if settled else ""),
                )
                if conv.draft.kickoff is not None and result.created:
                    from loompa.kickoff import DONE_KEY
                    from loompa.opening_guide import write_documents

                    k = conv.draft.kickoff
                    # the plan the founder settled, read whole by every role from now (ADR-0089)
                    vision = k.vision or conv.draft.direction
                    if files := write_documents(self.ctx, k, vision, conv.draft.consults):
                        closing = closing[0], (
                            f"{closing[1]}\n\nDocumentos da empresa: " + ", ".join(files) + "."
                        )
                    self.ctx.store.set(DONE_KEY, conv.id)  # the Sprint Meeting opens now
                    self.ctx.emit("kickoff.done", conversation_id=conv.id)
        finally:
            self.board.save(conv)  # ids assigned before a failure survive for the retry
        pub = conv.draft.publish
        if pub.get("platform") and not pub.get("applied"):
            from loompa.conversations import PUBLISH_WORDS
            from loompa.publishing import Publisher

            # plan 18.2: the decision is the founder's, applied only now that they saved it
            await Publisher(self.ctx).decide(
                pub["platform"],
                reason=str(pub.get("reason") or ""),
                budget=pub.get("budget"),
                where=conv.kind.value,
            )
            pub["applied"] = True
            closing = closing[0], f"{closing[1]}\n\nPublicação: {PUBLISH_WORDS[pub['platform']]}."
        studies = []
        for want in conv.draft.adopt:
            if want.get("applied"):
                continue
            from loompa.adoption import Adopter

            # plan 19.1: a technology the founder named becomes an adoption epic, now saved
            item = await Adopter(self.ctx).start(
                want["technology"],
                area=want.get("area", "other"),
                why=want.get("why", ""),
                where=conv.kind.value,
            )
            want["applied"] = True
            studies.append(f"{item['technology']} ({item['viability_story']})")
        if studies:
            closing = (
                closing[0],
                (
                    f"{closing[1]}\n\nEstudo de viabilidade no backlog: "
                    + ", ".join(studies)
                    + ". Quando ficar pronto, você decide se seguimos."
                ),
            )
        conv.turns.append(Turn(who="agent", name=closing[0], text=closing[1]))
        conv.result = result.as_dict()
        if not (conv.kind == ConversationKind.BRAINSTORM and conv.draft.items):
            conv.status = ConversationStatus.COMMITTED  # a brainstorm with held ideas stays open
        self.board.save(conv)
        self.ctx.emit(
            "conversation.committed",
            conversation_id=conv.id,
            kind=conv.kind.value,
            created=len(result.created),
            sprint_id=result.sprint_id,
        )
        return result

    def proposal_ready(self, conversation_id: str, *, failed: bool = False) -> None:
        """The Product Owner finished a proposal the founder left the meeting during: an inbox
        note that reopens the meeting, so the paid proposal is never lost from sight."""
        self.conversation_ready(conversation_id, failed=failed)

    def conversation_ready(self, conversation_id: str, *, failed: bool = False) -> None:
        """An agent finished working in a conversation the founder closed or left: an inbox note
        that reopens the conversation directly, so the work is never lost."""
        from loompa.comms.executive import FounderMessage, MessageKind, with_subject

        conv = self.board.require(conversation_id, open_only=False)
        reply = next((t.text for t in reversed(conv.turns) if t.who == "agent"), "")
        if conv.kind == ConversationKind.BRAINSTORM:
            sender = "Master Loompa"
            title = "O brainstorm não foi concluído" if failed else "Brainstorm pronto"
            impact = (
                "Abra o brainstorm e tente novamente."
                if failed
                else "Abra o brainstorm para conferir as ideias e os pareceres."
            )
            self.ctx.inbox(
                FounderMessage(
                    factory=self.ctx.slug,
                    kind=MessageKind.INFO,
                    sender=sender,
                    title=title,
                    context=with_subject(conv.title, "" if failed else reply, label="Tema"),
                    impact=impact,
                    allow_free_text=False,
                    conversation_id=conv.id,
                )
            )
            self.ctx.emit(
                "conversation.ready", conversation_id=conv.id, kind=conv.kind.value, failed=failed
            )
        else:
            # "ready" only when there is a proposal to approve: a plain answer of the Product
            # Owner was announced as one, and the meeting then asked for the proposal (C-122)
            proposed = conv.draft.proposal is not None
            self.ctx.inbox(
                FounderMessage(
                    factory=self.ctx.slug,
                    kind=MessageKind.INFO,
                    sender="Product Owner Loompa",
                    title="A sugestão do Product Owner não saiu"
                    if failed
                    else "A sugestão do Product Owner está pronta"
                    if proposed
                    else "O Product Owner respondeu na reunião",
                    context="" if failed else reply,
                    impact="Abra a reunião e peça de novo."
                    if failed
                    else "Abra a reunião para revisar a sugestão e começar o sprint."
                    if proposed
                    else "Abra a reunião para continuar a conversa.",
                    allow_free_text=False,
                    conversation_id=conv.id,
                )
            )
            self.ctx.emit(
                "meeting.proposal_ready",
                conversation_id=conv.id,
                failed=failed,
                proposal=proposed,
            )

    # ------------------------------------------------- direction documents (ADR-0080)
    async def apply_doc_edit(self, conversation_id: str, edit_id: str) -> Conversation:
        """The founder's Aplicar on a proposed document edit: it holds at once, whatever the
        conversation does next (a meeting's OK is not waited for), then the impact check runs."""
        from loompa import doc_edits
        from loompa.product_docs import DocEditError

        conv = self.board.require(conversation_id, open_only=False)
        try:
            edit = doc_edits.find_edit(conv.draft, edit_id)
        except KeyError:
            raise ConversationError("essa edição não está nesta conversa") from None
        try:
            doc_edits.apply(self.ctx, conv, edit)
        except DocEditError as exc:
            edit.error = str(exc)
            self.board.save(conv)
            raise ConversationError(str(exc)) from None
        self.board.save(conv)
        await doc_edits.impact(self.ctx, conv, edit)
        self.board.save(conv)
        return conv

    def discard_doc_edit(self, conversation_id: str, edit_id: str) -> Conversation:
        from loompa import doc_edits

        conv = self.board.require(conversation_id, open_only=False)
        try:
            doc_edits.discard(doc_edits.find_edit(conv.draft, edit_id))
        except KeyError:
            raise ConversationError("essa edição não está nesta conversa") from None
        self.board.save(conv)
        return conv

    def answer_impact(
        self, conversation_id: str, edit_id: str, proposal_id: str, *, accept: bool
    ) -> tuple[Conversation, str]:
        """The founder's answer to one proposal of the impact check, carried out at once by the
        role that owns it (the Product Owner for cards, the conversation for another document)."""
        from loompa import doc_edits

        conv = self.board.require(conversation_id, open_only=False)
        try:
            edit = doc_edits.find_edit(conv.draft, edit_id)
            done = doc_edits.act(self.ctx, conv, edit, proposal_id, accept)
        except KeyError:
            raise ConversationError("essa proposta já foi respondida") from None
        self.board.save(conv)
        return conv, done

    def discard(self, conversation_id: str) -> Conversation:
        conv = self.board.discard(conversation_id)
        self.ctx.emit("conversation.discarded", conversation_id=conv.id)
        return conv


def talk_scope(item: Any, siblings: list[str], said: list[str]) -> str:
    """The request of one card out of a talk with the Product Manager that became several: its
    own idea first, then the other cards and the founder's words as context. tamagotchi SF-055
    (SP-037): one talk asked for a bug fix and a test split, each card carried the whole talk, and
    the split's spec held the bug fix as a part "left for later" the founder had to decide on."""
    lines = [
        "This card's scope (the idea it carries):",
        f"- {item.title}" + (f": {item.description}" if item.description else ""),
        "Other cards of the same talk (their own stories; not this card's scope):",
        *(f"- {t}" for t in siblings[:12]),
    ]
    if said:
        lines += ["What the founder said in the talk (it covers those cards too):", *said]
    return "\n".join(lines)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _filed_summary(ctx: Any, filed: list[str], held: list[str]) -> str:
    """The Product Owner taking the meeting back after the Product Manager's part."""
    lines = []
    if filed:
        lines.append("Voltamos ao sprint. Entraram no backlog:")
        for sid in filed:
            row = ctx.store.get_story(sid) or {}
            lines.append(f"• {sid} · {row.get('title', '')}")
        lines.append("")
        lines.append("Para levar algum deles a este sprint, marque o card e peça uma nova proposta.")
    else:
        lines.append("Voltamos ao sprint. Nada novo entrou no backlog.")
    if held:
        lines.append("")
        lines.append("Não gravei:")
        lines += [f"• {h}" for h in held]
    return "\n".join(lines)


def _current_intro(sprint_id: str) -> str:
    return (
        f"Certo: vamos olhar o {sprint_id}. Os cards dele estão no rascunho como estão agora.\n\n"
        "O que dá para fazer:\n"
        "• tirar um card do sprint (ele volta ao backlog)\n"
        "• incluir outro (o Product Owner avalia antes)\n"
        "• recomeçar uma história do zero\n"
        "• cancelar o sprint\n"
        "• discutir alternativas, dependências e bloqueios\n\n"
        "Nada muda até você aplicar."
    )


def _changes_summary(result: CommitResult, conv: Conversation) -> str:
    if conv.draft.cancel_sprint:
        back = ", ".join(result.withdrawn) or "nenhuma"
        return (
            f"O {conv.draft.sprint_id} foi cancelado. Voltaram ao backlog: {back}. "
            "O Product Owner reordenou o backlog."
        )
    parts = []
    if result.joined:
        parts.append(f"entraram no sprint: {', '.join(result.joined)}")
    if result.withdrawn:
        parts.append(f"voltaram ao backlog: {', '.join(result.withdrawn)}")
    if result.restarted:
        parts.append(f"recomeçam do zero: {', '.join(result.restarted)}")
    if result.retired:
        parts.append(f"saíram do backlog (cancelados): {', '.join(result.retired)}")
    if not parts:
        return f"Nada mudou no {conv.draft.sprint_id}."
    return f"Pronto, {conv.draft.sprint_id} ajustado:\n" + "\n".join(f"• {p}" for p in parts)


def record_pages(ctx: Any, conv: Any, sprint_id: str) -> None:
    """The meeting's pages on the sprint, by story id (ADR-0093 §1): the cards that entered."""
    from loompa import pages
    from loompa.sprints import SprintBoard

    sprint = SprintBoard(ctx.store, ctx.slug).get(sprint_id)
    members = set(sprint.story_ids) if sprint is not None else set()
    groups = []
    for g in conv.draft.pages:
        ids = []
        for key in g.get("stories") or []:
            item = conv.draft.find(str(key))
            sid = (item.story_id if item is not None else None) or str(key)
            if sid in members:
                ids.append(sid)
        groups.append({"page": g.get("page", ""), "stories": ids})
    pages.record(ctx, sprint_id, groups)


def _meeting_summary(result: CommitResult, started: bool, planned: bool = False) -> str:
    cards = len(result.created) + len(result.existing)
    text = f"Pronto: {_plural(cards, 'história', 'histórias')} no backlog"
    if result.created and result.existing:
        text += f" ({_plural(len(result.created), 'nova', 'novas')})"
    if started:
        text += f" e o sprint {result.sprint_id} começou."
    elif planned:
        text += (
            f" e o sprint {result.sprint_id} está montado. Ele espera o sprint em andamento "
            "terminar; para disparar, abra uma reunião de sprint e revise com o Product Owner."
        )
    else:
        text += "."
    if result.skipped:
        text += " Ficaram fora do sprint por já estarem em andamento: " + ", ".join(result.skipped)
    if result.retired:
        text += f" Saíram do backlog (cancelados): {', '.join(result.retired)}."
    return text


def _review_summary(result: CommitResult, conv: Conversation) -> str:
    review = conv.draft.review
    if result.existing and not result.created:
        return f"Não gravei de novo: {result.existing[0]} já tem esse título no backlog."
    sid = (result.created or ["?"])[0]
    if review is not None and not review.admit:
        return (
            f"Gravei {sid} como você pediu. Minha objeção ficou registrada no card: {review.reason}"
        )
    return f"Gravei {sid} no backlog."


def _split_summary(result: CommitResult, conv: Conversation) -> str:
    parts = []
    if result.created:
        parts.append(
            f"Gravei {_plural(len(result.created), 'card novo', 'cards novos')} no backlog "
            f"({', '.join(result.created)})."
        )
    if result.amended:
        parts.append(f"Acrescentei o que foi decidido a {', '.join(result.amended)}.")
    if result.existing:
        parts.append(
            f"{_plural(len(result.existing), 'já estava', 'já estavam')} no backlog: "
            f"{', '.join(result.existing)}."
        )
    if conv.draft.items:
        parts.append(
            f"{_plural(len(conv.draft.items), 'ideia ficou', 'ideias ficaram')} de fora e "
            f"{'continua' if len(conv.draft.items) == 1 else 'continuam'} aqui para outra rodada."
        )
    return " ".join(parts) or "Nada novo para gravar."


def _docs_summary(result: CommitResult, conv: Conversation) -> str:
    n = len(result.created)
    if n == 0:
        return "Nenhum card de documentação novo para gravar."
    if n == 1:
        return f"Gravei o card de documentação {result.created[0]} no backlog para o Product Owner."
    return f"Gravei {_plural(n, 'card de documentação', 'cards de documentação')} no backlog ({', '.join(result.created)})."
