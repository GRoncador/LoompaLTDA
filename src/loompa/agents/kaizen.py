"""Kaizen loop: every discovery becomes a learning entry, a backlog card and searchable memory.

Kaizen itself makes no model call: it collects learnings and technical debt and indexes them.
The one call on the way is the Product Owner's, which reads each finding before it becomes a
card (ADR-0017): nothing enters the backlog unread.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from loompa import cuts
from loompa.agents.architect import ArchitectAgent
from loompa.agents.base import _SHADOW, LoompaAgent
from loompa.agents.product_owner import ProductOwnerAgent
from loompa.backlog import TRIAGE_KEY, Triage
from loompa.comms.executive import clip
from loompa.decider import (
    FINDING_QUESTIONS,
    NO_CARD,
    SAME_PROBLEM,
    YES,
    build_decider,
    finding_state,
    p_true,
    pair_state,
    process_only,
)
from loompa.engine.state import TERMINAL, Stage, StoryState
from loompa.hygiene import is_test_path
from loompa.lessons import Notebook
from loompa.sprints import SprintBoard, SprintStatus

KIND_LABEL = {
    "bug": "Bug colateral",
    "tech_debt": "Débito técnico",
    "opportunity": "Oportunidade",
    "architecture": "Inconsistência de arquitetura",
}


# "[Oportunidade] …", and the rewrite that lost its "[": "Oportunidade] …" (tamagotchi S-100)
_LEADING_LABEL = re.compile(r"^\s*\[?([^\]\[]{1,60})\]\s*")
# A finding whose title asks for the factory's records: the one fix the factory never delivers
# (tamagotchi S-098: "criar os dois documentos em .loompa/decisions/", ADR-0037 §8)
_RECORDS_TITLE = re.compile(r"(?<![\w/.-])\.loompa/(?:decisions|specs|learnings|constitution)")


def without_label(title: str) -> str:
    """The title with any kind label it already carries removed: the Product Owner sees the label
    and echoed it in its rewrite, and the card read "[Inconsistência de arquitetura]
    [Inconsistência de arquitetura] …" (contas Sprint 2, S-054)."""
    labels = {v.lower() for v in KIND_LABEL.values()} | {k.lower() for k in KIND_LABEL}
    while (m := _LEADING_LABEL.match(title)) and m.group(1).strip().lower() in labels:
        title = title[m.end() :]
    return title.strip()


def _urgent_candidate(item: dict) -> bool:
    """A finding that may jump the queue: a bug a user could meet, or a high-severity finding of
    the Inspector. The Architect still has to confirm it in the code (plan 20.12)."""
    return item.get("kind") == "bug" or str(item.get("severity") or "") == "high"


_UNVERIFIED = re.compile(r"differs from the approved screen|nobody with vision", re.I)


_VISION_NOTE = re.compile(r"seen by the vision model, not blocking|modo vis[aã]o", re.I)


def _unverified_screen(item: dict) -> bool:
    """A built page that differs from its approved screen, which no one could look at."""
    return bool(_UNVERIFIED.search(f"{item.get('title') or ''} {item.get('detail') or ''}"))


_IDENT = re.compile(r"[\w./-]*[./_-][\w./-]+")


def same_finding(title: str, filed: dict[str, str]) -> str:
    """The card a finding of the same story already filed, when the new one is the same finding
    in other words: tamagotchi S-078 (13/10) reported the missing pre-cache entry four times in
    four wordings, and each paid an Architect's urgent judgement before the duplicate was seen.
    Same when the words mostly overlap, or two code names (files, keys) are shared."""
    from loompa.lessons import similar

    names = {n.strip(".,:;'\"`").lower() for n in _IDENT.findall(title)}
    for old, card in filed.items():
        shared = names & {n.strip(".,:;'\"`").lower() for n in _IDENT.findall(old)}
        if len(shared) >= 2 or similar(title, old) >= 0.5:
            return card
    return ""


def _never_a_card(item: dict) -> bool:
    """A finding about how the story went, or one asking for the factory's records."""
    return bool(item.get("process")) or bool(_RECORDS_TITLE.search(str(item.get("title") or "")))


SHADOW_CARDS = 8  # the open cards the shadow's duplicate question chooses among
# Plan 20.12-20.13: an urgent finding is read by the Architect one at a time, at most this many per
# capture; the batch is judged once per close, at most BATCH_LIMIT findings a time.
URGENT_JUDGMENTS = 3
BATCH_LIMIT = 40
# what the batch judge may say a finding is; anything else waits for the next close
BATCH_DECISIONS = ("card", "repeat", "solved", "not_worth", "chain", "process", "founder")
# talk about tests: a Kaizen card about its own tests is a chain (plan 20.11)
TEST_TALK = re.compile(r"\b(?:tests?|testes?|su[ií]te|fixtures?|mocks?|helpers?)\b", re.I)


def _nearest(ctx, text: str, cards: dict[str, str], k: int) -> dict[str, str]:
    """The `k` open cards whose titles are closest to `text` (the memory's embedder): a state of
    eight short titles, not the whole backlog — the decision model gets worse with noise."""
    if not cards:
        return {}
    ids = list(cards)
    try:
        vecs = ctx.memory.embedder.embed([text, *(cards[i] for i in ids)])
    except Exception:  # noqa: BLE001 - shadow only
        return {}
    scores = vecs[1:] @ vecs[0]
    order = sorted(range(len(ids)), key=lambda n: -float(scores[n]))[:k]
    return {ids[n]: cards[ids[n]] for n in order}


def _normal(title: str) -> str:
    return " ".join(without_label(title).lower().split())


class KaizenAgent(LoompaAgent):
    role = "kaizen"
    display = "Kaizen Loompa"

    async def capture(
        self, state: StoryState, items: list[dict[str, str]] | None = None
    ) -> list[str]:
        """File what this story found, in two lanes (plan 20.11 to 20.13, ADR-0056 §3):

        * **urgent**: a bug, or a high-severity finding, that the Architect confirms in the code as
          one a user would hit, or one an open card of the running sprint needs first. It becomes
          a card now, through the Product Owner's triage, as it always did.
        * **batch**: every other finding is registered and waits for the sprint's close, where one
          judgment reads them together (`close_batch`). Nothing is lost: a refused finding keeps
          its verdict in the register.

        Process findings (how the story went, the factory's own records) and findings about the
        story's own tests never become cards (ADR-0037 §8, plan 20.11). The process ones reach the
        factory's health book as observations (plan 20.14).
        """
        items = items if items is not None else state.learnings
        fresh = [
            item
            for item in items
            if not item.get("_captured") and str(item.get("title") or "").strip()
        ]
        if not fresh:
            return []
        # tamagotchi S-048: four tasks of one story each reported the same stale comment; the
        # Product Owner pointed all four at S-051, yet every round paid a triage call and wrote
        # another learning line (plan 12.2). A finding this story already filed is folded in.
        own = self._filed_by(state.story_id)
        queued = self._queued_titles(state.story_id)
        created: list[str] = []
        for item in list(fresh):
            title = _normal(str(item.get("title") or ""))
            card = own.get(title) or same_finding(str(item.get("title") or ""), own)
            if card:
                self._fold_repeat(state, item, card)
                fresh.remove(item)
                created.append(card)
            elif title in queued:  # the same finding of this story, already waiting in the batch
                self._fold_queued(state, item)
                fresh.remove(item)
        urgent: list[dict[str, str]] = []
        batch: list[dict[str, str]] = []
        candidates: list[dict[str, str]] = []
        for item in fresh:
            if _never_a_card(item):
                self._register_flow(state, item)
            elif _VISION_NOTE.search(f"{item.get('title') or ''} {item.get('detail') or ''}"):
                # a deviation the vision model saw while it only advises: the founder weighs it
                # at delivery. tamagotchi SB-005 (15/10) was filed from two such notes, both
                # an animation photographed at the wrong moment
                self._register_note(
                    state, item, "desvio de tela visto pelo modelo de visão, só aviso: o founder decide"
                )
            elif _unverified_screen(item):
                # tamagotchi S-079 (13/10): the smoke cannot reach the state the approved screen
                # shows, the picture differs 17%, and the difference was queued as a card
                self._register_note(
                    state, item, "comparação de tela que ninguém pôde conferir: fica para a revisão"
                )
            elif self._about_own_tests(state, item):
                self._register_note(
                    state, item, "fala de um teste desta história: corrigido nela ou descartado"
                )
            elif _urgent_candidate(item):
                candidates.append(item)
            else:
                batch.append(item)
        if candidates:
            open_cards = self._running_cards()
            for n, item in enumerate(candidates):
                if n >= URGENT_JUDGMENTS:  # the rest wait: a whole Architect read per finding
                    batch.append(item)
                    continue
                verdict = await ArchitectAgent(self.ctx).judge_urgent(state, item, open_cards)
                self.ctx.emit(
                    "kaizen.urgent_judged",
                    story_id=state.story_id,
                    agent=self.name,
                    title=clip(str(item.get("title") or ""), 140),
                    urgent=bool(verdict.get("urgent")),
                    needed_by=verdict.get("needed_by") or "",
                    reason=str(verdict.get("reason") or "")[:200],
                )
                (urgent if verdict.get("urgent") else batch).append(item)
        for item in batch:
            self._queue(state, item)
        if urgent:
            await self._file(state, urgent, own, created)
        return created

    async def close_batch(self, sprint_id: str = "") -> dict[str, int]:
        """The sprint close (plan 20.13, 20.16): one Architect call reads every queued finding with
        the code as it stands and curates the lessons notebook. The cards that pass are filed
        through the Product Owner's triage; every other verdict stays in the register. A finding
        the judge leaves out, or a judge that is down, waits for the next close. The notebook's
        sweep runs at every close, judged or not (ADR-0057 §3)."""
        notebook = Notebook(self.ctx)
        rows = self.ctx.store.pending_learnings(BATCH_LIMIT)
        counts: Counter[str] = Counter()
        if rows:
            judged = await ArchitectAgent(self.ctx).judge_batch(rows, notebook.facts())
            if judged is None:
                self.ctx.emit("kaizen.batch_unjudged", agent=self.name, waiting=len(rows))
            else:
                counts = await self._apply_judgment(rows, judged, notebook, sprint_id)
        gone = notebook.sweep()
        if gone:
            self.ctx.emit("lessons.swept", agent=self.name, retired=gone)
        notebook.export()
        return dict(counts)

    async def _apply_judgment(
        self,
        rows: list[dict[str, Any]],
        judged: dict[str, Any],
        notebook: Notebook,
        sprint_id: str,
    ) -> Counter[str]:
        """Write one close's verdicts and lesson operations. Everything is checked here, not by
        the model: a verdict outside the list is ignored, and so is an operation naming a lesson
        the notebook does not hold."""
        verdicts = judged.get("verdicts") or {}
        counts: Counter[str] = Counter()
        cards: list[dict[str, Any]] = []
        notes: list[str] = []
        for row in rows:
            verdict = verdicts.get(f"B{row['id']}") or {}
            decision = str(verdict.get("decision") or "")
            if decision not in BATCH_DECISIONS:
                continue  # the judge left it out: it waits for the next close
            counts[decision] += 1
            if decision == "repeat" and verdict.get("lesson") and sprint_id:
                notebook.repeat(str(verdict["lesson"]).strip(), sprint_id)
            origin = self.ctx.store.get_story(row["story_id"] or "") or {}
            if decision == "card":
                cards.append(
                    {
                        "title": row["title"],
                        "detail": row["detail"],
                        "kind": row["kind"],
                        "_row": row["id"],
                        "_story_id": row["story_id"] or "",
                        "_story_title": origin.get("title") or "",
                    }
                )
                continue
            self.ctx.store.set_learning_verdict(row["id"], decision)
            reason = str(verdict.get("reason") or "")[:200]
            notes.append(
                f"- **{datetime.now(UTC).date().isoformat()} · {row['story_id'] or '—'} · "
                f"{KIND_LABEL.get(row['kind'], row['kind'])}** — {row['title']} "
                f"_(fechamento: {decision}{'; ' + reason if reason else ''})_"
            )
        decide = [
            row["title"]
            for row in rows
            if str((verdicts.get(f"B{row['id']}") or {}).get("decision") or "") == "founder"
        ]
        if decide:
            # a domain to buy or an account to open is the founder's, never a story: tamagotchi
            # SF-017 "define and publish the definitive domain" was filed as a card (15/10)
            self._tell_founder(decide)
        self._apply_lessons(judged.get("lessons") or [], rows, notebook)
        self.ctx.emit("kaizen.batch_judged", agent=self.name, judged=len(rows), **dict(counts))
        if notes:
            self._write_lines(notes)
        if cards:
            first = cards[0]
            origin_state = StoryState(story_id=first["_story_id"], title=first["_story_title"])
            await self._file(origin_state, cards, {}, [])
        return counts

    def _tell_founder(self, titles: list[str]) -> None:
        from loompa.comms import FounderMessage, MessageKind, sanitize_for_founder

        self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.INFO,
                sender=self.name,
                title="Decisões que só você pode tomar",
                context="Do fechamento do sprint, sem virar card:\n"
                + "\n".join(f"• {sanitize_for_founder(t, max_chars=160)}" for t in titles[:6]),
                impact="Nada espera por isso agora; quando decidir, conte numa conversa.",
            )
        )

    def _apply_lessons(
        self, ops: list[dict[str, Any]], rows: list[dict[str, Any]], notebook: Notebook
    ) -> None:
        """The notebook operations of one close (plan 20.16). An `add` needs evidence from this
        batch; an `edit`, `merge` or `retire` needs a lesson the notebook holds."""
        batch_ids = {str(r["story_id"] or "") for r in rows}  # the stories the findings came from
        for op in ops:
            kind = str(op.get("op") or "")
            if kind == "add":
                evidence = [e for e in (str(x).strip() for x in op.get("evidence") or []) if e]
                if not any(e in batch_ids for e in evidence):
                    continue  # no proof from this batch: not a lesson yet
                scope = [str(p) for p in op.get("scope") or []]
                notebook.add(text=str(op.get("text") or ""), evidence=evidence, scope=scope)
            elif kind == "edit":
                notebook.edit(str(op.get("id") or ""), str(op.get("text") or ""))
            elif kind == "merge":
                notebook.merge([str(i) for i in op.get("ids") or []], str(op.get("text") or ""))
            elif kind == "retire":
                notebook.retire(str(op.get("id") or ""), str(op.get("reason") or "o Architect")[:200])

    async def _file(
        self,
        state: StoryState,
        items: list[dict[str, Any]],
        own: dict[str, str],
        created: list[str],
    ) -> list[str]:
        """The Product Owner's triage of findings that become cards, then one card each. An item
        carries its origin (`_story_id`, `_story_title`) when it waited in the batch, and `_row`,
        the register row to update instead of adding one; a live capture's items are `state`'s."""
        po = ProductOwnerAgent(self.ctx)
        keyed = {f"F{i}": item for i, item in enumerate(items, 1)}
        verdicts = await po.triage_findings(
            state,
            [
                {
                    "key": key,
                    "label": KIND_LABEL.get(item.get("kind") or "opportunity", "Oportunidade"),
                    "title": clip(str(item.get("title") or ""), 140),
                    "detail": str(item.get("detail") or "").strip(),
                }
                for key, item in keyed.items()
                if not _never_a_card(item)  # known without asking (ADR-0037 §8)
            ],
        )
        self._shadow_triage(state, keyed, verdicts)
        filed: dict[str, str] = {}  # finding key -> card id, for findings that point at another
        lines = []
        for key, item in keyed.items():
            origin = str(item.get("_story_id") or state.story_id)
            kind = item.get("kind") or "opportunity"
            label = KIND_LABEL.get(kind, kind)
            title = clip(str(item.get("title") or ""), 140)
            detail = str(item.get("detail") or "").strip()
            row = item.get("_row")
            verdict = verdicts.get(key) or Triage(reviewed=bool(verdicts))
            covered = filed.get(verdict.duplicate_of, verdict.duplicate_of)
            # how the story went (a review's reservations) or the factory's own records: never a
            # card about the product, whatever the triage said (ADR-0037 §8)
            if verdict.process_only or _never_a_card(item) or _RECORDS_TITLE.search(verdict.title):
                # tamagotchi SP-005: five research cards that only "verified and recorded the
                # closing" left eight cards asking to run `npm test` and attach the output
                self.ctx.emit(
                    "backlog.dropped",
                    story_id=origin,
                    agent=po.name,
                    title=title,
                    reason="process_only",
                )
                self._record(origin, kind, title, detail, row, "process")
                lines.append(
                    f"- **{datetime.now(UTC).date().isoformat()} · {origin} · {label}** — "
                    f"{title} _(não virou card: só processo, sem mudança no produto)_"
                )
                item["_captured"] = "1"
                continue
            if covered and covered not in keyed and covered in own.values():
                filed[key] = covered
                self._fold_repeat(state, item, covered)
                created.append(covered)
                continue
            if covered and covered not in keyed:
                self.ctx.emit(
                    "backlog.duplicate", story_id=covered, agent=po.name, title=title, judged=True
                )
                new_id = covered
            else:
                after = filed.get(verdict.after or "", verdict.after)
                text = (verdict.description or detail).strip()
                new_id = po.add_item(
                    f"[{label}] {without_label(verdict.title or title)}",
                    f"{text}\n\n"
                    + (
                        f"Descoberto durante {origin} ({item.get('_story_title') or state.title})."
                        if origin
                        else "Descoberto no fechamento do sprint."  # the planted defects' sample
                    ),
                    epic="kaizen",
                    priority=500 if kind != "bug" else 250,
                    origin="kaizen",
                    kind=verdict.kind or ("bugfix" if kind == "bug" else "feature"),
                    extra={
                        TRIAGE_KEY: verdict.record(
                            original=f"{title}\n{detail}".strip(),
                            rewritten=verdict.title not in ("", title)
                            or verdict.description not in ("", detail),
                        )
                    },
                    after=after if after not in keyed else None,
                    judged=verdict.reviewed,  # the PO read it: its "not a duplicate" stands
                ).story_id
            filed[key] = new_id
            self._record(origin, kind, title, detail, row, "card", new_id)
            lines.append(
                f"- **{datetime.now(UTC).date().isoformat()} · {origin} · {label}** — {title}"
                + (f"\n  {detail}" if detail else "")
                + f" _(card {new_id})_"
            )
            self.ctx.emit(
                "kaizen.learning",
                story_id=origin,
                agent=self.name,
                kind=kind,
                title=title,
                created_story_id=new_id,
            )
            item["_captured"] = "1"
            if not item.get("_story_id") and new_id not in state.finding_cards:
                state.finding_cards.append(new_id)
            created.append(new_id)
        if lines:
            self._write_lines(lines)
        return created

    def _record(
        self,
        story_id: str,
        kind: str,
        title: str,
        detail: str,
        row: Any,
        verdict: str,
        created_story_id: str | None = None,
    ) -> None:
        """One register row per finding: the batch row that was judged, or a new one."""
        if row:
            self.ctx.store.set_learning_verdict(int(row), verdict, created_story_id)
        else:
            self.ctx.store.add_learning(
                story_id=story_id,
                kind=kind,
                title=title,
                detail=detail,
                created_story_id=created_story_id,
            )

    def _write_lines(self, lines: list[str]) -> None:
        # the register is written, not indexed: it stopped coming back as precedent (plan 20.15),
        # the lessons notebook is what the memory holds from it
        with self.ctx.factory.paths.learnings.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    def _about_own_tests(self, state: StoryState, item: dict[str, str]) -> bool:
        """The finding names a test file this story owns, or a Kaizen story talks about tests."""
        text = f"{item.get('title') or ''}\n{item.get('detail') or ''}"
        names = {
            PurePosixPath(p).name
            for p in state.allowed_paths
            if p and not p.endswith("/") and is_test_path(p)
        }
        if any(re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w-])", text) for n in names):
            return True
        origin = (self.ctx.store.get_story(state.story_id) or {}).get("origin")
        return origin == "kaizen" and bool(TEST_TALK.search(str(item.get("title") or "")))

    def _register_flow(self, state: StoryState, item: dict[str, str]) -> None:
        """How the story went: the register keeps it, and the health book hears it as an
        agent's observation, a hypothesis to check (plan 20.14)."""
        title = clip(str(item.get("title") or ""), 140)
        detail = str(item.get("detail") or "").strip()
        self.ctx.emit(
            "backlog.dropped",
            story_id=state.story_id,
            agent=self.name,
            title=title,
            reason="process_only",
        )
        self.ctx.store.add_learning(
            story_id=state.story_id,
            kind=str(item.get("kind") or "opportunity"),
            title=title,
            detail=detail,
        )
        self._write_lines(
            [
                f"- **{datetime.now(UTC).date().isoformat()} · {state.story_id} · "
                f"{KIND_LABEL.get(item.get('kind') or 'opportunity', 'Oportunidade')}** — {title} "
                "_(não virou card: só processo, sem mudança no produto)_"
            ]
        )
        self.ctx.emit(
            "flow.observed",
            story_id=state.story_id,
            agent=str(item.get("observer") or "agente"),
            title=title,
            detail=detail[:300],
        )
        item["_captured"] = "1"

    def _register_note(self, state: StoryState, item: dict[str, str], reason: str) -> None:
        title = clip(str(item.get("title") or ""), 140)
        self.ctx.store.add_learning(
            story_id=state.story_id,
            kind=str(item.get("kind") or "opportunity"),
            title=title,
            detail=str(item.get("detail") or "").strip(),
        )
        self._write_lines(
            [
                f"- **{datetime.now(UTC).date().isoformat()} · {state.story_id}** — {title} "
                f"_(não virou card: {reason})_"
            ]
        )
        self.ctx.emit("kaizen.not_card", story_id=state.story_id, agent=self.name, reason=reason)
        item["_captured"] = "1"

    def _queue(self, state: StoryState, item: dict[str, str]) -> None:
        """A finding for the sprint's close: registered now, judged then (plan 20.13)."""
        title = clip(str(item.get("title") or ""), 140)
        detail = str(item.get("detail") or "").strip()
        kind = str(item.get("kind") or "opportunity")
        self.ctx.store.add_learning(
            story_id=state.story_id, kind=kind, title=title, detail=detail, lane="batch"
        )
        self._write_lines(
            [
                f"- **{datetime.now(UTC).date().isoformat()} · {state.story_id} · "
                f"{KIND_LABEL.get(kind, kind)}** — {title} _(na fila do fechamento da sprint)_"
            ]
        )
        self.ctx.emit("kaizen.queued", story_id=state.story_id, agent=self.name, title=title)
        item["_captured"] = "1"

    def _fold_queued(self, state: StoryState, item: dict[str, str]) -> None:
        self.ctx.emit(
            "backlog.duplicate",
            story_id=state.story_id,
            agent=self.name,
            title=clip(str(item.get("title") or ""), 140),
            repeat=True,
        )
        item["_captured"] = "1"

    def _queued_titles(self, story_id: str) -> set[str]:
        return {
            _normal(row["title"])
            for row in self.ctx.store.list_learnings()
            if row["story_id"] == story_id and row["lane"] == "batch"
        }

    def _running_cards(self) -> dict[str, str]:
        """The open cards of the running sprint: what an urgent finding may be needed by."""
        sprint = SprintBoard(self.ctx.store, self.ctx.slug).running()
        if sprint is None:
            return {}
        cards = {}
        for sid in sprint.story_ids:
            row = self.ctx.store.get_story(sid)
            if row and row["stage"] not in TERMINAL:
                cards[sid] = row["title"]
        return cards

    def _shadow_triage(self, state: StoryState, keyed: dict, verdicts: dict) -> None:
        """13.6 in shadow: the decision model answers the triage's two narrow questions — process
        only? the same problem as which nearby open card? — beside the Product Owner, whose verdict stands;
        both go to the trace (`decider.shadow`) to be compared. Fire and forget."""
        decider = build_decider(self.ctx)
        if decider is None or not keyed or not verdicts:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        cards = {
            r["id"]: r["title"]
            for r in self.ctx.store.list_stories(self.ctx.slug)
            if r["stage"] not in TERMINAL and r["id"] != state.story_id
        }

        async def one(key: str, item: dict) -> None:
            text = f"{item.get('title') or ''}\n{str(item.get('detail') or '')[:800]}"
            near = _nearest(self.ctx, text, cards, SHADOW_CARDS)
            sid = state.story_id
            # one request about the finding alone, one per nearby card: no card is an option
            # beside the others, so their order cannot lean the answer (ADR-0032)
            asked = await asyncio.gather(
                decider.decide(
                    finding_state(text), FINDING_QUESTIONS, purpose="kaizen_triage", story_id=sid
                ),
                *(
                    decider.decide(
                        pair_state(text, cid, title),
                        {"same": SAME_PROBLEM},
                        purpose="kaizen_triage",
                        story_id=sid,
                    )
                    for cid, title in near.items()
                ),
            )
            finding, same = asked[0], asked[1:]
            if not finding or not all(same):
                return
            p_same = {cid: p_true(g["same"]) for cid, g in zip(near, same, strict=True)}
            best = max(p_same, key=p_same.get) if p_same else NO_CARD
            dup = best if best != NO_CARD and p_same[best] > YES else NO_CARD
            po = verdicts.get(key)
            self.ctx.emit(
                "decider.shadow",
                story_id=sid,
                purpose="kaizen_triage",
                finding=str(item.get("title") or "")[:140],
                process_only=[
                    process_only(finding),
                    round(p_true(finding["asks_process"]), 3),
                    round(p_true(finding["asks_change"]), 3),
                ],
                duplicate=[dup, round(p_same.get(best, 0.0), 3)],
                p_same={cid: round(p, 3) for cid, p in p_same.items()},
                po_process_only=bool(po and po.process_only),
                po_duplicate=(po.duplicate_of if po else "") or NO_CARD,
            )

        for key, item in keyed.items():
            task = loop.create_task(one(key, item))
            _SHADOW.add(task)
            task.add_done_callback(_SHADOW.discard)

    def _filed_by(self, story_id: str) -> dict[str, str]:
        """The findings this story already turned into (or pointed at) a card: title -> card."""
        return {
            _normal(row["title"]): row["created_story_id"]
            for row in self.ctx.store.list_learnings()
            if row["story_id"] == story_id and row["created_story_id"]
        }

    def _fold_repeat(self, state: StoryState, item: dict[str, str], card: str) -> None:
        """A finding this story already filed: no second learning, line or card."""
        self.ctx.emit(
            "backlog.duplicate",
            story_id=card,
            agent=self.name,
            title=clip(str(item.get("title") or ""), 140),
            repeat=True,
        )
        item["_captured"] = "1"
        if card not in state.finding_cards:
            state.finding_cards.append(card)

    def suggested_cards(self, state: StoryState) -> list[dict]:
        """Backlog cards this story raised that the founder has not decided on yet: what a
        delivery (code or research) offers as independent decisions."""
        decided = {
            d.id
            for m in self.ctx.store.list_messages(self.ctx.slug)
            if m.story_id == state.story_id
            for d in m.decisions
            if d.chosen
        }
        board = SprintBoard(self.ctx.store, self.ctx.slug)
        own = board.sprint_of(state.story_id)
        running = own.id if own is not None and own.status == SprintStatus.RUNNING else ""
        # findings a delivery already put into this sprint count against its room (ADR-0036 §7)
        room = 0
        if own is not None and running:
            decided_ids = self.ctx.store.story_ids_with_event(self.ctx.slug, "finding.decided")
            joined = [
                sid
                for sid in own.story_ids
                if sid in decided_ids
                and (self.ctx.store.get_story(sid) or {}).get("origin") == "kaizen"
            ]
            room = max(0, self.ctx.config.schedule.kaizen_sprint_cap - len(joined))
        cards = []
        for sid in state.finding_cards:
            row = self.ctx.store.get_story(sid)
            if not row or row["stage"] != Stage.BACKLOG or sid in decided:
                continue
            if board.sprint_of(sid) is not None:  # already planned into a sprint
                continue
            cards.append(
                {
                    "id": sid,
                    "title": row["title"],
                    "detail": (row["description"] or "").split("\n\n")[0],
                    "priority": row["priority"],
                    "sprint": running,  # the sprint it may join; never the next one
                }
            )
        # the sprint is offered to the most urgent ones only, as many as there is room for
        for n, card in enumerate(sorted(cards, key=lambda c: int(c["priority"] or 500))):
            if n >= room:
                card["sprint"] = ""
        return cards

    def record_resolution(self, state: StoryState, failure: str, fix: str) -> None:
        """Persist a past bug resolution so future workers can recall it."""
        title = f"Resolução em {state.story_id}: {state.title}"
        body = f"# {title}\n\nFalha (filtrada):\n{cuts.cut(failure, 1500)}\n\nComo foi resolvido:\n{cuts.cut(fix, 800)}\n"
        self.ctx.memory.upsert_document(
            f"resolution/{state.story_id}", body, kind="learning", title=title
        )
        self.ctx.store.add_learning(
            story_id=state.story_id, kind="resolution", title=title, detail=fix[:800]
        )
