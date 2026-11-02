"""Backlog: the single write path for story cards (ADR-0006 §5, ADR-0008, ADR-0017).

Only the Product Owner Loompa may hold a `Backlog`; every other agent (Master, Kaizen, the
dashboard, the founder's answers) asks the Product Owner. That keeps duplicate detection,
priorities and admission to the pipeline in one place. The engine still writes a story's
*progress* (stage, checkpoints, cost) through the store, but never creates, ranks, admits or
cancels a card.

Order (ADR-0017): a new card is slotted after one named card and no other card changes place;
the whole backlog is re-ranked only when a planning session closes, and a card the founder
dragged (`priority_pinned`) is a fence that ranking never moves nor lets another card pass.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from loompa.comms.executive import clip
from loompa.engine.state import TERMINAL, Stage, StoryKind, StoryState
from loompa.origin import ensure_request
from loompa.store import now_iso

if TYPE_CHECKING:
    from loompa.agents.base import LoompaAgent
    from loompa.engine.context import EngineContext

OWNER_ROLE = "product_owner"
DEFAULT_PRIORITY = 300
MIN_PRIORITY, MAX_PRIORITY = 1, 999
SETTABLE_STATUS = (Stage.BACKLOG, Stage.CANCELLED)
TOP = "top"  # `after` value: the new card goes before every waiting card
# state.extra: how the Product Owner read the request that became this card (ADR-0017)
TRIAGE_KEY = "po_triage"
REFUSAL_CODES = ("duplicate", "contradicts", "vague", "too_big", "direction_doc")
# ADR-0080: a direction document changes in a conversation on the founder's confirmation, not
# through a `docs` card; the triage says so in code, whatever the model read
DIRECTION_DOC_REASON = (
    "{title} é um documento que orienta a fábrica: ele muda na hora, numa conversa, quando você "
    "confirma a edição. Peça a mudança no chat de documentos ou na reunião."
)


class BacklogError(ValueError):
    pass


class BacklogAuthorityError(PermissionError):
    """Someone other than the Product Owner tried to write the backlog."""


class Triage(BaseModel):
    """The Product Owner's reading of a request before it becomes a card (ADR-0017). Even a
    refusal carries the card as the Product Owner would file it: the founder has the last word."""

    admit: bool = True
    reason_code: str = ""  # one of REFUSAL_CODES when refused
    reason: str = ""  # for the founder, plain language
    duplicate_of: str = ""
    process_only: bool = False  # a finding that changes nothing in the product: not filed
    title: str = ""
    description: str = ""
    kind: str = ""  # StoryKind value, "" when the Product Owner did not say
    epic: str = ""  # the group label
    # the Product Owner's decision toward the product epics (ADR-0068), as the model gave it;
    # `Lifecycle.attach` checks it when the card is filed
    link: dict[str, str] = Field(default_factory=dict)
    after: str | None = None  # slot right after this waiting card; TOP = first; None = unplaced
    reviewed: bool = True  # False: the model could not be asked, the request went in as written

    def record(self, **extra: Any) -> dict[str, Any]:
        """What the card keeps of its admission (`state.extra[TRIAGE_KEY]`)."""
        keep = {"reviewed": self.reviewed, "kind": self.kind, "reason": self.reason}
        if not self.admit:
            keep["reason_code"] = self.reason_code
        return {**keep, **extra}


@dataclass
class Admission:
    story_id: str
    created: bool  # False when an equivalent open card already existed
    duplicate_of: str | None = None


RESTART_OF_KEY = "restart_of"  # state.extra of a copy: the story it starts over
OUTCOME_KEY = "outcome"  # state.extra of a story that ended other than delivered: how and why

# what the founder reads of an ending: the verb that fits the card, and the cards it points at
_OUTCOME_NOTE = {
    "restarted": "recomeçou do zero como {ids}",
    "merged": "foi juntada a {ids}",
    "split": "foi dividida em {ids}",
    "resolved": "já estava resolvida{by}",
    "retired": "saiu do backlog",
}


def outcome_ids(outcome: dict | None) -> list[str]:
    """The cards an ending points at: the copy a restart went on in, the card a merge went into,
    the parts of a split, what already resolved it."""
    o = outcome or {}
    ids = [str(o.get("as") or ""), str(o.get("into") or "")]
    ids += [str(i) for i in o.get("parts") or []] + [str(i) for i in o.get("by") or []]
    return list(dict.fromkeys(i for i in ids if i))


def announce_outcomes(ctx: Any, ended: list[tuple[str, str, dict]]) -> None:
    """The standard inbox note for a story that ended without a delivery: which one, how, and
    where its work went on, so a card never vanishes from the board with no word (the founder,
    28/10: SF-036 left the sprint as SF-036B and nothing said so). One note for the ones that
    ended together. `ended` is (story id, title, outcome)."""
    from loompa.comms.executive import FounderMessage, MessageKind

    lines = []
    for sid, title, outcome in ended:
        kind = str(outcome.get("kind") or "retired")
        ids = outcome_ids(outcome)
        by = f" por {', '.join(ids)}" if ids else ""
        what = _OUTCOME_NOTE.get(kind, "saiu do backlog").format(
            ids=", ".join(ids) or "cards menores", by=by
        )
        line = f"• {sid} — {title}: {what}."
        if outcome.get("reason"):
            line += f"\n  Motivo: {clip(str(outcome['reason']), 160)}"
        lines.append(line)
    if not lines:
        return
    many = len(lines) > 1
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.INFO,
            sender="Product Owner Loompa",
            title="Histórias encerradas sem entrega" if many else "Uma história foi encerrada",
            context="\n".join(lines),
            impact="Nada para decidir: o card segue na coluna Concluído, com a etiqueta do que "
            "aconteceu e do card que continua o trabalho.",
            allow_free_text=False,
        )
    )


def deps_of_row(row: dict) -> list[str]:
    from loompa.dependencies import deps_of

    return deps_of(row)


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


# A file named in a finding: `debug.txt`, `src/app/cli.py`. The spec artifacts every story has
# say nothing about which finding it is.
_PATH_TOKEN = re.compile(r"[\w\-/]+\.[a-z]{1,5}\b", re.I)
_GENERIC_PATHS = {
    "plan.md",
    "spec.md",
    "tasks.md",
    "research.md",
    "constitution.md",
    "learnings.md",
}


def file_tokens(text: str) -> set[str]:
    return {
        t.lower()
        for t in _PATH_TOKEN.findall(text or "")
        if t.lower().rsplit("/", 1)[-1] not in _GENERIC_PATHS and not t[0].isdigit()
    }


class Backlog:
    def __init__(self, ctx: EngineContext, *, owner: LoompaAgent):
        if getattr(owner, "role", None) != OWNER_ROLE:
            raise BacklogAuthorityError("só o Product Owner escreve no backlog")
        self.ctx = ctx
        self.agent = owner.name

    # ------------------------------------------------------------------ reads
    def find_duplicate(
        self, title: str, *, origin: str = "", text: str = "", judged: bool = False
    ) -> str | None:
        """Id of an open card with the same (normalized) title. For Kaizen findings nobody read,
        also an open Kaizen card about the same file: one leftover file once came back as four
        cards worded by the Worker, the Kaizen loop and two Inspector findings (`contas` S-005).
        Not once the Product Owner has `judged` the finding by meaning: two problems in the same
        file are often different, and the file rule folded 16 of 34 tamagotchi findings into
        cards about something else (S-060's duplicated loop into S-059's import cycle, 13.6)."""
        key = normalize_title(title)
        if not key:
            return None
        files = file_tokens(f"{title} {text}") if origin == "kaizen" and not judged else set()
        for row in self.ctx.store.list_stories(self.ctx.slug):
            if row["stage"] in TERMINAL:
                continue
            if normalize_title(row["title"]) == key:
                return row["id"]
            if (
                files
                and row["stage"] == Stage.BACKLOG
                and row.get("origin") == "kaizen"
                and files & file_tokens(f"{row['title']} {row.get('description', '')}")
            ):
                return row["id"]
        return None

    def _row(self, story_id: str) -> dict:
        row = self.ctx.store.get_story(story_id)
        if row is None:
            raise BacklogError(f"história {story_id} não existe")
        return row

    # ----------------------------------------------------------------- writes
    def add_item(
        self,
        title: str,
        description: str = "",
        *,
        epic: str = "",
        priority: int = DEFAULT_PRIORITY,
        origin: str = "founder",
        founder_notes: list[str] | None = None,
        kind: str = "",
        extra: dict[str, Any] | None = None,
        after: str | None = None,
        judged: bool = False,
        link: dict[str, str] | None = None,
    ) -> Admission:
        """Create a card in the backlog, or point at the open card that already says the same.
        `after` slots the new card right after that waiting card (`TOP`: first) without moving
        any other; `kind` and `extra` keep what the Product Owner decided when it read it."""
        title = clip(title, 120)
        if not title:
            raise BacklogError("uma história precisa de título")
        dup = self.find_duplicate(title, origin=origin, text=description, judged=judged)
        if dup:
            self.ctx.emit("backlog.duplicate", story_id=dup, agent=self.agent, title=title)
            return Admission(dup, created=False, duplicate_of=dup)
        story_id = self.ctx.store.next_story_id(self.ctx.slug, kind=kind or "feature")
        extra = dict(extra or {})
        ensure_request(extra, text="\n".join(p for p in (title, description) if p), source=origin)
        state = StoryState(
            story_id=story_id,
            title=title,
            description=description.strip(),
            epic=epic.strip(),
            founder_notes=list(founder_notes or []),
            extra=extra,
        )
        if kind in {k.value for k in StoryKind}:
            state.kind = StoryKind(kind)
            # the kind the Product Owner chose is the card's at intake too, a feature included:
            # tamagotchi SF-022 (SP-021), filed `code` by the brainstorm's split, was reclassified
            # as a bugfix because only `triage` recorded it (ADR-0063 §7)
            triaged = dict(state.extra.get(TRIAGE_KEY) or {})
            triaged.setdefault("kind", kind)
            state.extra[TRIAGE_KEY] = triaged
        self.ctx.store.upsert_story(
            {
                "id": story_id,
                "factory": self.ctx.slug,
                "title": title,
                "description": state.description,
                "epic": state.epic,
                "stage": Stage.BACKLOG,
                "priority": self._clamp(priority),
                "origin": origin,
                "state": state.model_dump(mode="json"),
            }
        )
        self.ctx.emit(
            "story.created", story_id=story_id, agent=self.agent, title=title, origin=origin
        )
        if after is not None:
            self.place(story_id, after)
        from loompa.lifecycle import Lifecycle

        # its product epic, outside any, a new one to ask for, or undecided (ADR-0068);
        # `epic` is only the group label of the cards filed together
        Lifecycle(self.ctx).attach(story_id, link, group=state.epic, origin=origin)
        return Admission(story_id, created=True)

    def set_priority(self, story_id: str, priority: int) -> None:
        self._row(story_id)
        self.ctx.store.update_story(story_id, priority=self._clamp(priority))
        self.ctx.emit(
            "backlog.priority", story_id=story_id, agent=self.agent, priority=self._clamp(priority)
        )

    def reorder(self, story_ids: list[str], *, dragged: str | None = None) -> list[str]:
        """The founder dragged the backlog into this order: first is next. Only cards still in
        the backlog move; the rest (already running or done) are skipped and not returned. The
        card the founder dragged is pinned there: the Product Owner's ranking leaves it."""
        moved: list[str] = []
        for sid in story_ids:
            row = self.ctx.store.get_story(sid)
            if row is None or row["stage"] != Stage.BACKLOG or sid in moved:
                continue
            moved.append(sid)
        self._spread(moved)
        if dragged in moved:
            self.pin(dragged, True)
        return moved

    def pin(self, story_id: str, pinned: bool) -> None:
        """Pin a card where the founder put it, or hand its place back to the Product Owner."""
        row = self._row(story_id)
        if bool(row.get("priority_pinned")) == pinned:
            return
        self.ctx.store.update_story(story_id, priority_pinned=int(pinned))
        self.ctx.emit("backlog.pinned", story_id=story_id, agent=self.agent, pinned=pinned)

    def waiting(self) -> list[dict[str, Any]]:
        """Cards waiting in the backlog, first to be built first."""
        return self.ctx.store.list_stories(self.ctx.slug, stage=Stage.BACKLOG)

    def place(self, story_id: str, after: str) -> bool:
        """Slot a waiting card right after `after` (`TOP`: before all) without changing anyone
        else's place: other numbers only grow where they must to keep the order. False when the
        card or the reference is not waiting in the backlog (the card keeps its number)."""
        rows = self.waiting()
        me = next((r for r in rows if r["id"] == story_id), None)
        others = [r for r in rows if r["id"] != story_id]
        if me is None:
            return False
        if after == TOP or not others:
            order = [me, *others]
            start = max(MIN_PRIORITY, others[0]["priority"] - 1) if others else me["priority"]
        else:
            idx = next((i for i, r in enumerate(others) if r["id"] == after), None)
            if idx is None:
                return False
            order = [*others[: idx + 1], me, *others[idx + 1 :]]
            start = others[idx]["priority"]
        wanted: dict[str, int] = {}
        last: tuple[int, str] | None = None
        for row in order:
            number = start if row is me else row["priority"]
            if last is not None and (number, row["created_at"]) <= last:
                # equal numbers sort by creation: a newer card can share its predecessor's
                number = last[0] if row["created_at"] > last[1] else last[0] + 1
            last = (number, row["created_at"])
            wanted[row["id"]] = number
        if max(wanted.values()) > MAX_PRIORITY:  # no room left at the bottom: even spread
            self._spread([r["id"] for r in order])
        else:
            for row in order:
                if wanted[row["id"]] != row["priority"]:
                    self.set_priority(row["id"], wanted[row["id"]])
        self.ctx.emit("backlog.placed", story_id=story_id, agent=self.agent, after=after)
        return True

    def rerank(self, ranked: list[str]) -> list[str]:
        """Apply the Product Owner's ranking of the waiting cards. Pinned cards are fences: they
        keep their place and no card crosses them, so the ranking only reorders the cards between
        two pins. Cards the ranking left out keep their place. Returns the ids that moved."""
        rows = self.waiting()
        current = [r["id"] for r in rows]
        pinned = {r["id"] for r in rows if r.get("priority_pinned")}
        ranked = [sid for sid in dict.fromkeys(ranked) if sid in current and sid not in pinned]
        final: list[str] = []
        segment: list[str] = []
        for sid in [*current, None]:
            if sid is not None and sid not in pinned:
                segment.append(sid)
                continue
            mentioned = [r for r in ranked if r in segment]
            slots = iter(mentioned)
            final += [next(slots) if s in mentioned else s for s in segment]
            segment = []
            if sid is not None:
                final.append(sid)
        moved = [a for a, b in zip(final, current, strict=True) if a != b]
        if moved:
            self._spread(final)
        self.ctx.emit("backlog.reranked", agent=self.agent, moved=len(moved))
        return moved

    def _spread(self, ordered: list[str]) -> None:
        """Even numbers in this order, first is next (what a drag and a full ranking write)."""
        step = max(1, (MAX_PRIORITY - MIN_PRIORITY) // max(len(ordered) + 1, 10))
        for i, sid in enumerate(ordered):
            number = self._clamp(MIN_PRIORITY + step * (i + 1))
            row = self.ctx.store.get_story(sid)
            if row is not None and row["priority"] != number:
                self.set_priority(sid, number)

    def set_dependencies(self, story_id: str, depends_on: list[str]) -> list[str]:
        """Record which cards `story_id` needs delivered first (ADR-0021). Refused in code: an
        unknown card, the card itself, a finished card gaining dependencies, and any cycle.
        Returns the list as saved."""
        from loompa.dependencies import deps_of, edges_of, would_cycle

        row = self._row(story_id)
        wanted = list(dict.fromkeys(d.strip().upper() for d in depends_on if d and d.strip()))
        if wanted == deps_of(row):
            return wanted
        if story_id in wanted:
            raise BacklogError(f"{story_id} não pode depender de si mesma")
        if wanted and row["stage"] in TERMINAL:
            raise BacklogError(f"{story_id} já está encerrada")
        for dep in wanted:
            self._row(dep)
        cycle = would_cycle(edges_of(self.ctx.store.list_stories(self.ctx.slug)), story_id, wanted)
        if cycle:
            raise BacklogError(f"isso criaria um ciclo de dependências: {' → '.join(cycle)}")
        self.ctx.store.update_story(story_id, depends_on=wanted)
        self.ctx.emit("backlog.depends", story_id=story_id, agent=self.agent, depends_on=wanted)
        return wanted

    def amend(self, story_id: str, addition: str, *, source: str = "") -> bool:
        """Add to a waiting card what a session decided about it (a brainstorm's split,
        ADR-0020): the text goes at the end of its description, and the card keeps a record of
        each addition. Only a card still waiting in the backlog changes; work in progress keeps
        the spec it started from. False when nothing was added."""
        addition = addition.strip()
        row = self._row(story_id)
        if not addition or row["stage"] != Stage.BACKLOG:
            return False
        state = StoryState.from_row(row)
        lead = f"Acrescentado ({source}):" if source else "Acrescentado:"
        state.description = f"{state.description}\n\n{lead} {addition}".strip()
        state.extra.setdefault("amended", []).append({"source": source, "text": addition})
        self.ctx.store.update_story(
            story_id, description=state.description, state=state.model_dump(mode="json")
        )
        self.ctx.emit("backlog.amended", story_id=story_id, agent=self.agent, source=source)
        return True

    def set_status(self, story_id: str, status: Stage) -> None:
        """Back to the backlog (deferred) or cancelled. Every other stage belongs to the engine."""
        status = Stage(status)
        if status not in SETTABLE_STATUS:
            raise BacklogError(
                f"o backlog só define {', '.join(SETTABLE_STATUS)}; recebeu {status}"
            )
        row = self._row(story_id)
        if row["stage"] in TERMINAL:
            raise BacklogError(f"{story_id} já está encerrada")
        state = StoryState.from_row(row)
        state.stage = status
        if status == Stage.CANCELLED:
            state.phase = ""
        self.ctx.store.update_story(
            story_id, stage=status.value, state=state.model_dump(mode="json")
        )
        self.ctx.emit("backlog.status", story_id=story_id, agent=self.agent, status=status.value)

    def restore(self, story_id: str) -> None:
        """A card a meeting retired or merged away comes back to the backlog as it was (SP-027,
        finding 121). Nothing else that ended reopens: a split card lives on in its parts, and a
        story cancelled while it ran keeps its history."""
        row = self._row(story_id)
        state = StoryState.from_row(row)
        outcome = state.extra.get(OUTCOME_KEY) or {}
        kind = outcome.get("kind")
        copy_row = self.ctx.store.get_story(str(outcome.get("as") or "")) if kind == "restarted" else None
        if kind == "restarted" and not self._unrun_copy(copy_row):
            raise BacklogError(f"{story_id} recomeçou numa cópia que já trabalhou; não volta assim")
        # a card cancelled with no outcome of its own and nothing committed (a founder's answer)
        # may come back too: SF-034 (SP-028) was cancelled by a "leave this part out"
        unrecorded = kind is None and not state.commits
        if row["stage"] != Stage.CANCELLED or (
            kind not in ("retired", "merged", "restarted") and not unrecorded
        ):
            raise BacklogError(f"{story_id} não saiu do backlog numa limpeza; não volta assim")
        admit = False
        if copy_row is not None:
            # a restart nothing ran on yet is undone: the copy leaves, the original takes its
            # place in the sprint and in what depended on it (SF-030B → SF-030C, SP-028, 23/10)
            copy_id = copy_row["id"]
            admit = copy_row["stage"] != Stage.BACKLOG
            self.set_status(copy_id, Stage.CANCELLED)
            from loompa.sprints import SprintBoard

            board = SprintBoard(self.ctx.store, self.ctx.slug)
            sprint = board.sprint_of(copy_id)
            if sprint is not None:
                sprint.story_ids = [story_id if s == copy_id else s for s in sprint.story_ids]
                sprint.story_ids = list(dict.fromkeys(sprint.story_ids))
                self.ctx.store.put_sprint(sprint.model_dump())
            for other in self.ctx.store.list_stories(self.ctx.slug):
                deps = deps_of_row(other)
                if copy_id in deps and other["stage"] not in TERMINAL:
                    self.set_dependencies(
                        other["id"], [story_id if d == copy_id else d for d in deps]
                    )
        state.extra.pop(OUTCOME_KEY, None)
        state.stage = Stage.BACKLOG
        self.ctx.store.update_story(
            story_id, stage=Stage.BACKLOG.value, state=state.model_dump(mode="json")
        )
        self.ctx.emit("backlog.restored", story_id=story_id, agent=self.agent)
        if admit:
            self.admit(story_id)

    @staticmethod
    def _unrun_copy(row: dict | None) -> bool:
        """A restart's copy that has not worked yet: no spec written, nothing committed (its
        classification may have run: SF-030C had spent US$ 0.004 on it)."""
        if row is None or row["stage"] in TERMINAL:
            return False
        state = StoryState.from_row(row)
        return not state.spec_ready and not state.commits

    def restart_as_copy(self, story_id: str, reason: str = "", *, keep_notes: bool = False) -> str:
        """Start a story over without losing what it was: the original is cancelled with its
        outcome recorded (restarted as the copy), keeping its history, cost, spec and branch for
        analysis; the copy (S-061 → S-061B) is the same request from zero — title, description,
        epic, priority, kind, dependencies and its place in the sprint — and is admitted at once.
        Stories that depended on the original depend on the copy. Only the founder's request
        travels: the answers given while the original ran stay with it unless `keep_notes`."""
        from loompa.sprints import ACTIVE, SprintBoard

        row = self._row(story_id)
        if row["stage"] in TERMINAL:
            raise BacklogError(f"{story_id} já está encerrada")
        old = StoryState.from_row(row)
        new_id = self.ctx.store.next_restart_id(story_id)
        notes = [*(old.founder_notes if keep_notes else []), *([reason] if reason else [])]
        fresh = StoryState(
            story_id=new_id,
            title=old.title,
            description=old.description,
            epic=old.epic,
            founder_notes=notes,
            extra={RESTART_OF_KEY: story_id},
        )
        fresh.kind = old.kind
        self.ctx.store.upsert_story(
            {
                "id": new_id,
                "factory": self.ctx.slug,
                "title": old.title,
                "description": old.description,
                "epic": old.epic,
                # the copy serves the same product epic (ADR-0068): it used to lose it
                "epic_id": row.get("epic_id") or "",
                "epic_fit": row.get("epic_fit") or "",
                "epic_why": row.get("epic_why") or "",
                "stage": Stage.BACKLOG,
                "priority": row["priority"],
                "origin": row.get("origin") or "founder",
                "state": fresh.model_dump(mode="json"),
            }
        )
        self.ctx.emit(
            "story.created", story_id=new_id, agent=self.agent, title=old.title, origin="restart"
        )
        if deps := deps_of_row(row):
            self.ctx.store.update_story(new_id, depends_on=deps)
        board = SprintBoard(self.ctx.store, self.ctx.slug)
        sprint = board.sprint_of(story_id)
        if sprint is not None and sprint.status in ACTIVE:
            sprint.story_ids.append(new_id)  # the original stays listed: its cost is the sprint's
            self.ctx.store.put_sprint(sprint.model_dump())
        # the original: cancelled, with the outcome that says why and where the work went on
        old.extra[OUTCOME_KEY] = {
            "kind": "restarted",
            "as": new_id,
            "reason": reason,
            "at": now_iso(),
        }
        self.ctx.store.update_story(story_id, state=old.model_dump(mode="json"))
        self.set_status(story_id, Stage.CANCELLED)
        for other in self.ctx.store.list_stories(self.ctx.slug):
            deps = deps_of_row(other)
            if story_id in deps and other["stage"] not in TERMINAL:
                self.set_dependencies(other["id"], [new_id if d == story_id else d for d in deps])
        if row["stage"] != Stage.BACKLOG:  # the original was in the pipeline: so is the copy
            self.admit(new_id)
        self.ctx.emit(
            "story.restarted", story_id=story_id, agent=self.agent, as_id=new_id, reason=reason
        )
        announce_outcomes(self.ctx, [(story_id, old.title, old.extra[OUTCOME_KEY])])
        return new_id

    def admit(self, story_id: str) -> bool:
        """Let a backlog card into the pipeline: it leaves BACKLOG and starts at intake.
        Returns False when the card was not waiting in the backlog."""
        row = self._row(story_id)
        if row["stage"] != Stage.BACKLOG:
            return False
        state = StoryState.from_row(row)
        work = bool(state.commits) or self._branch_has_work(state)
        if work and self._on_current_base(state):
            # its branch already sits on today's base: nothing is stale, so it goes on where it
            # stopped instead of a copy redoing it. SF-030B (SP-028, 23/10) had 16 commits on the
            # current main and was restarted from zero as SF-030C (~US$ 8 of work again)
            for key in ("task_attempts",):
                state.extra.pop(key, None)
            state.attempts_tier2 = state.attempts_tier1 = 0
            state.current_tier = "tier2"
            state.blocked_reason = None
            state.blocked_message_id = None
            state.stage = Stage.DEV
            state.phase = "dev"
            self.ctx.store.update_story(
                story_id, stage=state.stage.value, state=state.model_dump(mode="json")
            )
            self.ctx.store.checkpoint(
                story_id, "admit", state.stage.value, state.model_dump(mode="json")
            )
            self.ctx.emit("story.stage", story_id=story_id, stage=state.stage.value, node="admit")
            self.ctx.emit("story.resumed", story_id=story_id, agent=self.agent)
            return True
        if work:
            # work of its own on a base of another day: it starts over as a copy, and the
            # original keeps what it ran and spent (the founder's rule, ADR-0064 §5)
            from loompa.sprints import SprintBoard

            new_id = self.restart_as_copy(
                story_id,
                "Recomeçada ao voltar a um sprint: o trabalho anterior ficou sobre uma base antiga.",
            )
            board = SprintBoard(self.ctx.store, self.ctx.slug)
            sprint = board.sprint_of(story_id)
            if sprint is not None and new_id not in sprint.story_ids:
                # a sprint being started is not active yet: the copy joins it all the same
                sprint.story_ids.append(new_id)
                self.ctx.store.put_sprint(sprint.model_dump())
            return self.admit(new_id)
        self._forget_old_base(state)
        state.stage = Stage.SPEC  # the kanban leaves the backlog; intake still classifies it
        state.phase = "intake"
        if self._spec_kept(state):
            # no code yet, but a written spec and the founder's answers to it: the review goes
            # on from that spec instead of intake writing it again and asking the same things
            # (SF-034, SP-028, finding 140)
            state.phase = "spec_review"
            state.spec_review_rounds = 0
        self.ctx.store.update_story(
            story_id, stage=state.stage.value, state=state.model_dump(mode="json")
        )
        self.ctx.store.checkpoint(
            story_id, "admit", state.stage.value, state.model_dump(mode="json")
        )
        self.ctx.emit("story.stage", story_id=story_id, stage=state.stage.value, node="admit")
        self.ctx.emit("story.promoted", story_id=story_id, agent=self.agent)
        return True

    def _spec_kept(self, state: StoryState) -> bool:
        """The story left with its spec written (on the factory's disk, not in a worktree)."""
        from loompa.speckit import story_dir

        if not (state.spec_ready and "spec_review" in state.route):
            return False
        return story_dir(self.ctx.root, state.story_id).spec.is_file()

    def _branch_has_work(self, state: StoryState) -> bool:
        """Commits on the story's branch the record does not list: SF-038 (SP-032) came back with
        a task's commit on its branch, `commits` empty, and started over on top of that code."""
        worktrees = getattr(self.ctx, "worktrees", None)
        wt = worktrees.get(state.story_id) if worktrees is not None else None
        if wt is None:
            return False
        try:
            return bool(worktrees.log(wt, 1))
        except Exception:  # noqa: BLE001 - when it cannot tell, the record decides as before
            return False

    def _on_current_base(self, state: StoryState) -> bool:
        """The story's branch already has today's base: no delivery landed on it since."""
        worktrees = getattr(self.ctx, "worktrees", None)
        wt = worktrees.get(state.story_id) if worktrees is not None else None
        if wt is None:
            return False
        try:
            return not worktrees.behind_base(wt)
        except Exception:  # noqa: BLE001 - when it cannot tell, the copy is the safe side
            return False

    def _forget_old_base(self, state: StoryState) -> None:
        """A card back from the backlog with no work of its own starts on today's base: the
        delivery it was built on, its integration branch, the gate's wait and its clean worktree
        are of the sprint it left. tamagotchi SF-022 (SP-022, finding 43) came back with SF-021's
        `built_on`, a retired duplicate, whose 546 lines a sync then brought into its branch."""
        from loompa.dependencies import BUILT_ON_KEY, INTEGRATION_KEY, WAIT_KEY

        for key in (BUILT_ON_KEY, INTEGRATION_KEY, WAIT_KEY, "baseline"):
            state.extra.pop(key, None)
        worktrees = getattr(self.ctx, "worktrees", None)
        wt = worktrees.get(state.story_id) if worktrees is not None else None
        if wt is not None and not worktrees.status(wt):
            worktrees.remove(state.story_id)
            state.worktree = ""
            state.branch = ""
            self.ctx.emit("worktree.discarded", story_id=state.story_id, reason="readmitted")

    @staticmethod
    def _clamp(priority: int) -> int:
        return max(MIN_PRIORITY, min(MAX_PRIORITY, int(priority)))
