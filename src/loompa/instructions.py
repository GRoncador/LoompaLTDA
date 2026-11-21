"""The founder's own instruction on an inbox note (ADR-0073).

The founder writes instead of choosing an option; the Master reads the words into actions of a
closed set, this module validates them against the current state, the founder confirms the
sentences written here (never the model's), and only then they run, through the same authorities
as everything else: the Product Owner for cards, `_apply_answer` for an option, the restart rule
for a restart. Nothing here calls a model but `MasterAgent.read_instruction`.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from loompa import cuts
from loompa.comms import sanitize_for_founder
from loompa.comms.executive import FounderAnswer, FounderMessage, MessageClosed, MessageStatus
from loompa.engine.state import TERMINAL, BlockedReason, Stage, StoryState

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

log = logging.getLogger(__name__)

MAX_READINGS = 3  # readings of one note: after that, an option or a meeting (no model loop)
LOCK_S = 300  # a reading or a confirm in flight older than this died with its process
MAX_TEXT = 16_000
MAX_NEW_CARDS = 3
MAX_BACKLOG = 5
MAX_RULES = 2
WARN_AFTER = 2  # from the third instruction on one story, the confirmation says so
INSTRUCTIONS_KEY = "instructions"  # state.extra: every instruction the story took, literal

FATES = ("option", "back_to", "later", "cancel", "restart", "resolved")
SIDES = ("new_card", "backlog", "rule")
BACK_PHASES = ("spec", "design", "plan", "dev", "research", "write")
PHASE_PT = {
    "spec": "a especificação",
    "design": "as telas",
    "plan": "o plano de tarefas",
    "dev": "o código",
    "research": "a pesquisa",
    "write": "o documento",
}
# a note whose own decision the instruction did not take stays open for it (a phase gate, a
# deploy): closing it would drop that decision with no one left to take it
KEEP_OPEN = "Manter esta nota aberta: ela continua esperando uma das opções dela."


class InstructionError(Exception):
    """Why the instruction cannot be read or run now, in words for the founder."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit].strip()


def _busy(ins: dict[str, Any]) -> bool:
    """A reading or a confirm runs on this note now (a stale one died with its process)."""
    return ins.get("status") in ("reading", "running") and (
        time.time() - float(ins.get("started") or 0) < LOCK_S
    )


class Instructions:
    def __init__(self, ctx: EngineContext):
        self.ctx = ctx
        self.store = ctx.store

    # ------------------------------------------------------------------ facts
    def _message(self, message_id: str) -> FounderMessage:
        msg = self.store.get_message(message_id)
        if msg is None or msg.factory not in ("", self.ctx.slug):
            raise KeyError(message_id)
        if msg.status != MessageStatus.PENDING:
            raise MessageClosed(message_id)
        return msg

    def story_of(self, msg: FounderMessage) -> StoryState | None:
        """The story that waits on this note, or None: a note about a story that moved on is a
        note with no story to decide."""
        if not msg.story_id:
            return None
        row = self.store.get_story(msg.story_id)
        if row is None:
            return None
        state = StoryState.from_row(row)
        if state.stage != Stage.AWAITING_FOUNDER or state.blocked_message_id != msg.id:
            return None
        return state

    def refusal(self, msg: FounderMessage) -> str:
        """Why this note takes no instruction, or ''."""
        if msg.guide and msg.guide.get("step"):
            return "Esta nota pede um valor no campo dela; ele não passa por instrução."
        if not msg.options and not msg.allow_free_text:
            return "Esta nota é só um aviso: não há nada para decidir nela."
        return ""

    # ------------------------------------------------------------- validation
    def validate(
        self, msg: FounderMessage, raw: list[Any], state: StoryState | None
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """The actions the factory can carry out, in order (side actions, then the fate), and
        what was left out with why, in plain words. Pure: reads the store, writes nothing."""
        keys = {o.key: o for o in msg.options}
        backlog = {
            r["id"]: r
            for r in self.store.list_stories(self.ctx.slug)
            if r["stage"] == Stage.BACKLOG
        }
        fate: dict[str, Any] | None = None
        sides: list[dict[str, Any]] = []
        dropped: list[str] = []
        counts = {"new_card": 0, "backlog": 0, "rule": 0}
        seen_backlog: set[str] = set()
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            do = str(item.get("do") or "").strip().lower()
            if do in FATES:
                if fate is not None:
                    dropped.append(
                        "Só um destino por história: fiquei com o primeiro que você pediu."
                    )
                    continue
                checked = self._fate(do, item, msg, keys, state, dropped)
                if checked is not None:
                    fate = checked
            elif do == "new_card":
                title = _clean(item.get("title"), 120)
                if len(title) < 3:
                    continue
                if counts["new_card"] >= MAX_NEW_CARDS:
                    dropped.append(f"No máximo {MAX_NEW_CARDS} cards novos por instrução.")
                    continue
                counts["new_card"] += 1
                sides.append(
                    {
                        "do": "new_card",
                        "title": title,
                        "description": cuts.cut(str(item.get("description") or "").strip(), MAX_TEXT),
                        "sprint": bool(item.get("sprint")),
                        "before": bool(item.get("before")),
                    }
                )
            elif do == "backlog":
                sid = _clean(item.get("story"), 12).upper()
                op = str(item.get("op") or "").strip().lower()
                if op not in ("cancel", "top", "back"):
                    continue
                if state is not None and sid == state.story_id:
                    continue  # the story of the note has its fate
                if sid not in backlog:
                    row = self.store.get_story(sid) if sid else None
                    if row is not None and row["stage"] not in TERMINAL:
                        dropped.append(
                            f"{sid} já está em andamento: tirar, recomeçar ou cancelar uma "
                            "história em andamento se faz numa reunião."
                        )
                    elif sid:
                        dropped.append(f"Não achei {sid} esperando no backlog.")
                    continue
                if sid in seen_backlog or counts["backlog"] >= MAX_BACKLOG:
                    continue
                seen_backlog.add(sid)
                counts["backlog"] += 1
                sides.append(
                    {"do": "backlog", "story": sid, "op": op, "title": backlog[sid]["title"]}
                )
            elif do == "rule":
                text, said = _clean(item.get("text"), 400), _clean(item.get("said"), 400)
                if len(text) < 20 or counts["rule"] >= MAX_RULES:
                    continue
                counts["rule"] += 1
                sides.append({"do": "rule", "text": text, "said": said or text})
        if state is not None and fate is None:
            dropped.append("Faltou dizer o que acontece com esta história.")
        # a new card the story waits for must be in the running sprint, or the story would wait
        # for a card nothing runs: it would never start again
        running = self._running_sprint()
        for side in sides:
            if side["do"] != "new_card":
                continue
            if side["sprint"] and running is None:
                side["sprint"] = False
                dropped.append(f"Não há sprint em andamento: “{side['title']}” fica no backlog.")
            if side["before"] and not (
                side["sprint"] and fate is not None and fate["do"] in ("option", "back_to")
            ):
                side["before"] = False
                dropped.append(
                    f"A história só espera por “{side['title']}” quando ele entra no sprint em "
                    "andamento e a história segue: fica sem essa espera."
                )
        return sides + ([fate] if fate else []), dropped

    def _fate(
        self,
        do: str,
        item: dict[str, Any],
        msg: FounderMessage,
        keys: dict[str, Any],
        state: StoryState | None,
        dropped: list[str],
    ) -> dict[str, Any] | None:
        note = cuts.cut(str(item.get("note") or item.get("reason") or "").strip(), 1500)
        if do == "option":
            key = str(item.get("key") or "").strip()
            if key not in keys:
                dropped.append("Uma das opções que li não existe nesta nota.")
                return None
            questions = {q.id: q for q in msg.questions}
            answers = (
                {
                    str(k): cuts.cut(str(v).strip(), 1000)
                    for k, v in (item.get("answers") or {}).items()
                    if str(k) in questions and str(v).strip()
                }
                if isinstance(item.get("answers"), dict)
                else {}
            )
            decisions = {}
            if isinstance(item.get("decisions"), dict):
                by_id = {d.id: d for d in msg.decisions if not d.chosen}
                for k, v in item["decisions"].items():
                    d = by_id.get(str(k).upper())
                    if d and str(v) in {o.key for o in d.options}:
                        decisions[d.id] = str(v)
            return {
                "do": "option",
                "key": key,
                "label": keys[key].label,
                "note": note,
                "answers": answers,
                "decisions": decisions,
            }
        if state is None:
            dropped.append("Esta nota não segura nenhuma história: só as opções dela valem aqui.")
            return None
        if do == "back_to":
            phase = str(item.get("phase") or "").strip().lower()
            if phase not in BACK_PHASES or phase not in state.route:
                dropped.append("Esta história não tem a etapa que li para refazer.")
                return None
            if not note:
                dropped.append("Para refazer uma etapa preciso do que mudar.")
                return None
            # going on past the cost note is the "Continuar" grant: the founder sees it
            grant = state.blocked_reason == BlockedReason.COST_CAP
            return {"do": "back_to", "phase": phase, "note": note, "grant": grant}
        if do == "later":
            position = "top" if str(item.get("position") or "").lower() == "top" else "back"
            return {"do": "later", "position": position, "note": note}
        if do == "cancel":
            return {"do": "cancel", "reason": note}
        return {"do": do, "note": note}  # restart, resolved

    def _running_sprint(self) -> Any:
        from loompa.sprints import SprintBoard

        return SprintBoard(self.store, self.ctx.slug).running()

    # --------------------------------------------------------------- sentences
    def describe(self, a: dict[str, Any]) -> str:
        """What the action does, in the founder's words: written here from the validated action,
        so what the founder confirms is what runs."""
        said = f", com a orientação: “{a['note']}”" if a.get("note") else ""
        do = a["do"]
        if do == "option":
            extra = ""
            if a.get("answers"):
                extra += f" (e {len(a['answers'])} resposta(s) às perguntas da nota)"
            if a.get("decisions"):
                extra += f" (e {len(a['decisions'])} decisão(ões) sobre cards sugeridos)"
            return f"Escolher “{a['label']}”{extra}{said}"
        if do == "back_to":
            spend = (
                " (isto libera mais um teto de gasto nesta história, como a opção “Continuar”)"
                if a.get("grant")
                else ""
            )
            return f"Refazer {PHASE_PT[a['phase']]} desta história{spend}{said}"
        if do == "later":
            where = "no topo da fila" if a["position"] == "top" else "no fim da fila"
            return f"Devolver a história ao backlog, {where}{said}"
        if do == "cancel":
            why = f" Motivo registrado: “{a['reason']}”" if a.get("reason") else ""
            return f"Cancelar a história, sem entrega.{why}"
        if do == "restart":
            return f"Recomeçar a história do zero; o que já rodou fica guardado na original{said}"
        if do == "resolved":
            return f"Encerrar a história como já resolvida, depois de a fábrica conferir{said}"
        if do == "new_card":
            line = f"Abrir um card novo: “{a['title']}”"
            if a.get("sprint"):
                line += " e colocá-lo no sprint em andamento"
            if a.get("before"):
                line += "; esta história espera por ele"
            return line
        if do == "backlog":
            what = {
                "cancel": "Cancelar",
                "top": "Pôr no topo do backlog",
                "back": "Pôr no fim do backlog",
            }[a["op"]]
            return f"{what} o card {a['story']} (“{a['title']}”)"
        if do == "rule":
            return f"Registrar como regra da fábrica, para todas as histórias: “{a['said']}”"
        return do

    # ----------------------------------------------------------------- reading
    async def read(self, message_id: str, text: str) -> FounderMessage:
        """Read the founder's words into a proposal (or a question back) on the note. Raises
        InstructionError with the reason when it cannot."""
        from loompa.agents.master import MasterAgent

        msg = self._message(message_id)
        if why := self.refusal(msg):
            raise InstructionError(why)
        text = cuts.cut((text or "").strip(), MAX_TEXT)
        if not text:
            raise InstructionError("Escreva o que a fábrica deve fazer.")
        ins = dict(msg.instruction or {})
        if _busy(ins):
            raise InstructionError("Ainda estou cuidando da sua instrução anterior desta nota.")
        readings = int(ins.get("readings") or 0)
        if readings >= MAX_READINGS:
            raise InstructionError(
                f"Já li {MAX_READINGS} vezes as instruções desta nota sem fechar o que fazer. "
                "Escolha uma das opções, ou abra uma reunião para conversar sobre ela."
            )
        history = list(ins.get("history") or [])
        if ins.get("status") in ("proposed", "asked") and ins.get("text"):
            history.append(
                {
                    "text": ins["text"],
                    "understood": ins.get("understood", ""),
                    "question": ins.get("question", ""),
                }
            )
        msg.instruction = {**ins, "status": "reading", "started": time.time(), "text": text}
        self.store.put_message(msg)
        self.ctx.emit(
            "inbox.instruction", story_id=msg.story_id, message_id=msg.id, status="reading"
        )
        state = self.story_of(msg)
        try:
            data = await MasterAgent(self.ctx).read_instruction(
                msg, state, text, history, self._backlog_lines(state), self._running_sprint()
            )
        except Exception:  # noqa: BLE001 - the note keeps its options, and says so
            log.exception("could not read the instruction on %s", msg.id)
            msg = self.store.get_message(message_id) or msg
            msg.instruction = {
                **ins,
                "status": "failed",
                "text": text,
                "history": history,
                "error": "Não consegui ler a instrução agora: o serviço de IA não respondeu. "
                "Tente de novo daqui a pouco, ou escolha uma das opções.",
            }
            self.store.put_message(msg)
            self.ctx.emit(
                "inbox.instruction", story_id=msg.story_id, message_id=msg.id, status="failed"
            )
            return msg
        raw = data.get("actions") if isinstance(data.get("actions"), list) else []
        actions, dropped = self.validate(msg, raw, state)
        refused = [
            sanitize_for_founder(_clean(r, 300), max_chars=300)
            for r in (data.get("refused") or [])
            if isinstance(r, str) and r.strip()
        ][:5]
        question = sanitize_for_founder(_clean(data.get("question"), 500), max_chars=500)
        if not question and not actions:
            question = (
                "Não entendi o que fazer. Quer seguir com uma das opções, refazer uma etapa, "
                "deixar para depois ou cancelar?"
                if state is not None
                else "Não entendi o que fazer com esta nota. Pode dizer de outro jeito?"
            )
        if not question and state is not None and not any(a["do"] in FATES for a in actions):
            question = (
                "O que faço com esta história: seguir com uma das opções, refazer uma etapa, "
                "deixar para depois, recomeçar ou cancelar?"
            )
        taken = len((state.extra.get(INSTRUCTIONS_KEY) if state else None) or [])
        lines = [] if question else [self.describe(a) for a in actions]
        if lines and msg.options and not any(a["do"] in FATES for a in actions):
            lines.append(KEEP_OPEN)
        msg = self.store.get_message(message_id) or msg
        msg.instruction = {
            "status": "asked" if question else "proposed",
            "proposal": uuid.uuid4().hex[:10],
            "text": text,
            "history": history,
            "readings": readings + 1,
            "understood": sanitize_for_founder(str(data.get("understood") or "").strip()[:1200]),
            "question": question,
            "raw": raw[:20],
            "actions": [] if question else actions,
            "lines": lines,
            "dropped": list(dict.fromkeys(dropped + refused)),
            "warn": (
                f"Esta já é a {taken + 1}ª instrução sua nesta história. Se ela continuar voltando, "
                "talvez valha deixar para depois, recomeçar ou cancelar."
                if taken >= WARN_AFTER
                else ""
            ),
            "at": _now(),
        }
        self.store.put_message(msg)
        self.ctx.emit(
            "inbox.instruction",
            story_id=msg.story_id,
            message_id=msg.id,
            status=msg.instruction["status"],
            actions=[a["do"] for a in msg.instruction["actions"]],
        )
        return msg

    def _backlog_lines(self, state: StoryState | None) -> list[str]:
        rows = [
            r
            for r in self.store.list_stories(self.ctx.slug)
            if r["stage"] not in TERMINAL and (state is None or r["id"] != state.story_id)
        ]
        rows.sort(key=lambda r: (r["stage"] != Stage.BACKLOG, r.get("priority") or 0))
        return [
            f"- {r['id']} [{'waiting in the backlog' if r['stage'] == Stage.BACKLOG else 'in work'}]: "
            f"{r['title']}"
            for r in rows[:60]
        ]

    def discard(self, message_id: str) -> FounderMessage:
        """The founder gave up the instruction: the note is back to its options. The readings
        already made still count."""
        msg = self._message(message_id)
        ins = msg.instruction or {}
        if ins.get("status") == "running" and _busy(ins):
            raise InstructionError("A sua instrução já está sendo aplicada nesta nota.")
        msg.instruction = {"status": "discarded", "readings": int(ins.get("readings") or 0)}
        self.store.put_message(msg)
        self.ctx.emit(
            "inbox.instruction", story_id=msg.story_id, message_id=msg.id, status="discarded"
        )
        return msg

    # --------------------------------------------------------------- carrying out
    async def confirm(
        self, message_id: str, proposal: str
    ) -> tuple[FounderMessage, StoryState | None]:
        """Run the confirmed proposal. Nothing runs when the note, the story or the actions
        changed since the founder saw them."""
        from loompa.engine.scheduler import Scheduler

        msg = self._message(message_id)
        ins = dict(msg.instruction or {})
        if ins.get("status") != "proposed" or ins.get("proposal") != proposal:
            raise InstructionError("Esta proposta não vale mais: leia a nota de novo.")
        state = self.story_of(msg)
        actions, _ = self.validate(msg, ins.get("raw") or [], state)
        if actions != ins.get("actions"):
            msg.instruction = {
                **ins,
                "status": "failed",
                "error": "A situação mudou desde a leitura: "
                "escreva de novo para eu ler com o que vale agora.",
            }
            self.store.put_message(msg)
            self.ctx.emit(
                "inbox.instruction", story_id=msg.story_id, message_id=msg.id, status="failed"
            )
            raise InstructionError(msg.instruction["error"])
        # the confirm holds the note before anything runs: a second click, or another tab,
        # would file the same cards and answer the note twice
        msg.instruction = {**ins, "status": "running", "started": time.time()}
        self.store.put_message(msg)
        self.ctx.emit(
            "inbox.instruction", story_id=msg.story_id, message_id=msg.id, status="running"
        )
        literal = "\n".join(
            [h["text"] for h in ins.get("history") or [] if h.get("text")] + [ins["text"]]
        )
        done: list[str] = []
        fate = next((a for a in actions if a["do"] in FATES), None)
        sides = [a for a in actions if a is not fate]
        # what the story's agents may read when its fate carries no words of its own: the literal
        # text only when it asked nothing else (§5)
        story_words = "" if sides else literal
        for a in sides:
            try:
                done.append(await self._side(a, msg, state))
            except Exception:  # noqa: BLE001 - each side action reports on its own
                log.exception("instruction side action %s failed on %s", a["do"], msg.id)
                done.append(f"Não consegui fazer isto: {self.describe(a)}.")
        if fate is None and msg.options:
            # the note's own decision was not taken: it stays open for one of its options
            return self._finish(msg, ins, "applied", done, literal, actions), None
        entry = {
            "at": _now(),
            "message": msg.id,
            "text": cuts.cut(literal, 16_000),
            "actions": [a["do"] for a in actions],
        }
        sched = Scheduler(self.ctx)
        result: StoryState | None = None
        try:
            if fate is not None and fate["do"] == "option":
                if state is not None:
                    # into the state `aanswer` loads and injects: written after it, the next node
                    # saved the injected copy over it
                    self._keep_words(state.story_id, entry)
                result = await sched.aanswer(
                    msg.id,
                    FounderAnswer(
                        option_key=fate["key"],
                        text=fate["note"] or None,
                        answers=fate["answers"],
                        decisions=fate["decisions"],
                    ),
                )
            else:
                current = self.store.get_message(msg.id)
                if current is None or current.status != MessageStatus.PENDING:
                    raise MessageClosed(msg.id)  # answered elsewhere while the cards were filed
                self.store.answer_message(msg.id, FounderAnswer(text=literal))
                self.ctx.emit(
                    "inbox.answered", story_id=msg.story_id, message_id=msg.id, option=None
                )
                if fate is not None and state is not None:
                    result = await self._fate_run(fate, state, story_words, entry)
                    await sched.close_after_answer()
        except MessageClosed:
            # another answer got there first (a click in another tab): that one stands
            self._drop_words(state, msg.id)
            back = self.store.get_message(msg.id) or msg
            back.instruction = {**ins, "status": "failed", "done": done, "error": ""}
            self.store.put_message(back)
            raise
        except Exception:  # noqa: BLE001 - never half answered: the note stays open with why
            log.exception("instruction fate %s failed on %s", fate and fate["do"], msg.id)
            back = self.store.get_message(msg.id) or msg
            if state is not None and self.story_of(back) is None:
                # the story moved before it failed: the note stays answered and says so,
                # instead of offering a confirm that would act on a story already elsewhere
                done.append(
                    "Não consegui terminar de aplicar o destino da história; confira o card dela."
                )
                row = self.store.get_story(state.story_id)
                final = self._finish(back, ins, "done", done, literal, actions)
                return final, StoryState.from_row(row) if row else None
            self._drop_words(state, msg.id)
            back.status, back.answer = MessageStatus.PENDING, None
            back.instruction = {
                **ins,
                "status": "failed",
                "done": done,
                "error": "Não consegui aplicar o destino da história; nada mudou nela. "
                "Tente de novo, ou escolha uma das opções.",
            }
            self.store.put_message(back)
            self.ctx.emit(
                "inbox.instruction", story_id=msg.story_id, message_id=msg.id, status="failed"
            )
            raise InstructionError(back.instruction["error"]) from None
        if fate is not None:
            done.append(self.describe(fate))
        return self._finish(msg, ins, "done", done, literal, actions), result

    def _finish(
        self,
        msg: FounderMessage,
        ins: dict[str, Any],
        status: str,
        done: list[str],
        literal: str,
        actions: list[dict[str, Any]],
    ) -> FounderMessage:
        final = self.store.get_message(msg.id) or msg
        final.instruction = {
            **ins,
            "status": status,
            "done": done,
            "literal": literal,
            "at": _now(),
        }
        self.store.put_message(final)
        self.ctx.emit(
            "inbox.instructed",
            story_id=msg.story_id,
            message_id=msg.id,
            text=cuts.cut(literal, 16_000),
            actions=[{k: v for k, v in a.items() if k != "description"} for a in actions],
        )
        return final

    @staticmethod
    def _add_words(state: StoryState, entry: dict[str, Any]) -> None:
        """The literal words go with the story that goes on (ADR-0073 §5), once per note."""
        kept = [
            e
            for e in state.extra.get(INSTRUCTIONS_KEY) or []
            if e.get("message") != entry["message"]
        ]
        state.extra[INSTRUCTIONS_KEY] = [*kept, entry][-10:]

    def _keep_words(self, story_id: str, entry: dict[str, Any]) -> None:
        from loompa.engine.scheduler import load_state, save_state

        fresh = load_state(self.ctx, story_id)
        self._add_words(fresh, entry)
        save_state(self.ctx, fresh, "founder_instruction")

    def _drop_words(self, state: StoryState | None, message_id: str) -> None:
        """A fate that did not run leaves no record behind: it would count as an instruction."""
        if state is None:
            return
        from loompa.engine.scheduler import load_state, save_state

        fresh = load_state(self.ctx, state.story_id)
        kept = fresh.extra.get(INSTRUCTIONS_KEY) or []
        if any(e.get("message") == message_id for e in kept):
            fresh.extra[INSTRUCTIONS_KEY] = [e for e in kept if e.get("message") != message_id]
            save_state(self.ctx, fresh, "founder_instruction")

    async def _side(self, a: dict[str, Any], msg: FounderMessage, state: StoryState | None) -> str:
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.backlog import OUTCOME_KEY

        po = ProductOwnerAgent(self.ctx)
        if a["do"] == "rule":
            from loompa.lessons import Notebook

            lid = Notebook(self.ctx).add(text=a["text"], evidence=[f"founder instruction {msg.id}"])
            if lid is None:
                return f"A regra “{a['said']}” já existe na fábrica (ou o caderno a recusou)."
            return f"Registrada como regra da fábrica: “{a['said']}”."
        if a["do"] == "backlog":
            sid = a["story"]
            row = self.store.get_story(sid)
            if row is None or row["stage"] != Stage.BACKLOG:
                return f"{sid} saiu do backlog antes: deixei como está."
            if a["op"] == "cancel":
                po.set_status(sid, Stage.CANCELLED)
                st = StoryState.from_row(self.store.get_story(sid) or row)
                st.extra[OUTCOME_KEY] = {
                    "kind": "cancelled",
                    "reason": "pedido do fundador",
                    "at": _now(),
                }
                self.store.update_story(sid, state=st.model_dump(mode="json"))
                return f"Cancelado o card {sid}."
            po.set_priority(sid, 100 if a["op"] == "top" else 900)
            po.backlog.pin(sid, True)  # the founder put it there: the ranking leaves it
            return f"O card {sid} foi para o {'topo' if a['op'] == 'top' else 'fim'} do backlog."
        # new_card: through the Product Owner's triage (ADR-0017); the founder asked for it and
        # confirmed, so a refusal that is not a duplicate still files it, marked as insisted
        verdict = await po.triage_request(a["title"], a["description"])
        if not verdict.admit and verdict.duplicate_of:
            return f"Já existe um card para “{a['title']}”: {verdict.duplicate_of}."
        said = "\n".join(p for p in (a["title"], a["description"]) if p)
        added = po.file_request(verdict, [said], forced=not verdict.admit)
        if not added.created:
            return f"Já existe um card para “{a['title']}”: {added.story_id}."
        sid = added.story_id
        line = f"Aberto o card {sid}: “{verdict.title or a['title']}”"
        running = self._running_sprint() if a["sprint"] else None
        if running is not None:
            from loompa.sprints import SprintBoard, SprintError

            try:
                SprintBoard(self.store, self.ctx.slug).add(sid, running.id)
                po.admit(sid)
                line += f", no sprint {running.id}"
            except SprintError:
                line += ", no backlog (não coube no sprint)"
                running = None
        if a["before"] and running is not None and state is not None:
            deps = list((self.store.get_story(state.story_id) or {}).get("depends_on") or [])
            po.set_dependencies(state.story_id, [*deps, sid])
            line += f"; {state.story_id} espera por ele"
        return line + "."

    async def _fate_run(
        self, a: dict[str, Any], state: StoryState, words: str, entry: dict[str, Any]
    ) -> StoryState:
        """`words`: the literal text when it was only about this story, else ''. `entry` is the
        record of the instruction, kept in the state before it is injected."""
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.agents.worker import FOUNDER_CHANGES
        from loompa.backlog import OUTCOME_KEY
        from loompa.engine.design_gate import DESIGN_KEY
        from loompa.engine.graph import (
            ALIGN_KEY,
            AMEND_KEY,
            RESOLVE_KEY,
            SKIPPED_PRIORITY,
            _back_to_spec,
            back_to_backlog,
            redraw_screens,
        )
        from loompa.engine.phases import goto
        from loompa.engine.scheduler import Scheduler, runtime_for, save_state

        note = a.get("note") or ""
        resume = state.resume_phase or "dev"
        do = a["do"]
        if do in ("restart", "back_to", "resolved", "later", "cancel"):
            from loompa.agents import revision as revision_mod

            revision_mod.forget_paused(self.ctx.root, state.story_id)
        if do == "restart":
            # the reason is the copy's first founder note: only what was said about this story
            fresh = await Scheduler(self.ctx).restart_story(
                state.story_id, cuts.cut(note or words, 1500) or "Recomeçada a pedido do fundador."
            )
            self._add_words(fresh, entry)
            save_state(self.ctx, fresh, "founder_instruction")
            await runtime_for(self.ctx).inject_founder_answer(fresh)
            return fresh
        if do == "cancel":
            ProductOwnerAgent(self.ctx).set_status(state.story_id, Stage.CANCELLED)
            state.stage, state.phase = Stage.CANCELLED, ""
            state.extra[OUTCOME_KEY] = {
                "kind": "cancelled",
                "reason": (a.get("reason") or words or "Cancelada a pedido do fundador.")[:500],
                "at": _now(),
            }
            self.ctx.worktrees.remove(state.story_id)
        elif do == "later":
            back_to_backlog(
                self.ctx, state, priority=100 if a["position"] == "top" else SKIPPED_PRIORITY
            )
            if a["position"] == "top":
                ProductOwnerAgent(self.ctx).backlog.pin(state.story_id, True)
            if note:
                state.note(note)
        elif do == "resolved":
            state.extra[RESOLVE_KEY] = {"why": note or words, "resume": resume, "founder": True}
            goto(state, "resolve")
        elif do == "back_to":
            phase = a["phase"]
            state.note(note)
            # the founder redirected the work: its tries start again, as on "try again". With the
            # ladder spent, a story sent back took one paid try and came back to the founder
            state.attempts_tier2 = state.attempts_tier1 = 0
            state.current_tier = "tier2"
            if phase == "spec":
                _back_to_spec(self.ctx, state)
            elif phase == "design":
                if redraw_screens(state, note):
                    if not state.commits:  # nothing built yet: on to the plan, not to a test
                        (state.extra.get(DESIGN_KEY) or {}).pop("resume", None)
                else:
                    goto(state, "design")
            elif phase == "plan":
                state.plan_ready = False
                state.plan_review_rounds = 0
                state.tasks_done = []
                state.extra.pop(AMEND_KEY, None)
                state.extra.pop("task_attempts", None)  # a new plan numbers its tasks again
                goto(state, "plan")
            elif phase == "dev":
                # as a delivery sent back with changes (`apply_founder_answer`): the Worker does a
                # pass for them even when every task is done, and the judge reads the round as
                # the founder's. Without it a finished story went through test and review again
                # unchanged and came back to the founder as it was
                state.failure_history.append(f"{FOUNDER_CHANGES}: {note}")
                if state.acceptance:
                    # the criteria follow the change first, at a delivery or while it is built:
                    # a criterion that contradicts the founder's word is failed again by the
                    # Inspector, whatever the Worker does (SF-004, 21/11)
                    state.extra[ALIGN_KEY] = note
                if "plan" in state.route:
                    state.extra[AMEND_KEY] = note  # the Architect adds the tasks it needs
                else:
                    state.tasks_done = []
                goto(state, "dev")
            elif phase == "research":
                state.research_review_rounds = 0
                state.handoff.pop("research_review", None)
                goto(state, "research")
            else:  # write
                state.docs_review_rounds = 0
                goto(state, "write")
        state.blocked_reason = None
        state.blocked_message_id = None
        state.resume_stage = None
        state.resume_phase = None
        self.ctx.emit(
            "story.resumed", story_id=state.story_id, stage=state.stage.value, answer="instruction"
        )
        self._add_words(state, entry)
        save_state(self.ctx, state, "founder_instruction")
        await runtime_for(self.ctx).inject_founder_answer(state)
        return state
