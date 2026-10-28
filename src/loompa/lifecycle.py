"""The product's life cycle: phases with exit criteria and the product epics (plan 16.3, 16.5).

Lean, not a classic business plan: the value is in making the founder's decisions explicit and
in checking them against facts, never in a model's invented market size.

* **Phases.** A commercial product goes Discovery → MVP → Validation → Growth → Maturity; a
  personal one has a single phase, "in use" (16.1, `factory_kind`). Each phase has a goal and an
  exit criterion the founder writes ("o MVP termina quando 10 pessoas usarem por 2 semanas"),
  how to measure it (the Metrics Loompa proposes), and the facts the founder brings from outside
  the factory (users, conversion, revenue). Moving to the next phase is the founder's decision in
  the inbox, never automatic: the product manager only proposes it.
* **Epics.** A product epic has a name, a goal and a success metric, and belongs to a phase. It
  is born only through the product manager, with the founder's OK (each proposed epic is one
  question of a batch decision), and becomes cards only through the Product Owner's door
  (ADR-0017). A card filed with an epic's name is linked to it (`stories.epic_id`). The old
  `epic` text of a card stays as its group label (the Master's split of a big request).
* **Progress.** A phase's progress is the share of the cards of its epics that are done.
* **Portfolio (ADR-0067).** The epics form one queue in the founder's order (`rank`) and flow
  later → next → running → measuring → done | dropped. At most `product.epic_wip` run at once and
  the next one is pulled when one leaves. An epic whose cards are all delivered goes to
  `measuring` and the founder says whether the metric was met. An epic may carry a hypothesis, a
  "done when", a budget in US$ (a note at `product.epic_budget_alert` of it) and an objective of
  the phase with its key results. The PM proposes an order by a RICE-like score every
  `product.portfolio_review_sprints` closed sprints and names the stalled epics; the founder
  decides.

Messages to and answers from the founder are recognised by `technical_ref` (`lifecycle:…`),
a pointer never shown to the founder.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option, Question
from loompa.comms.executive import clip
from loompa.factory_kind import profile
from loompa.store import now_iso

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

PHASE_NAMES = {
    "discovery": "Descoberta",
    "mvp": "MVP",
    "validation": "Validação",
    "growth": "Crescimento",
    "maturity": "Maturidade",
    "in_use": "Em uso",
}
PHASE_REF = "lifecycle:phase:"  # + the phase proposed
EPICS_REF = "lifecycle:epics"
DISCOVERY_REF = "lifecycle:discovery"
MEASURE_REF = "lifecycle:measure:"  # + the epic
BUDGET_REF = "lifecycle:budget:"  # + the epic
PORTFOLIO_REF = "lifecycle:portfolio"
NEW_EPIC_REF = "lifecycle:new_epic:"  # + the card that asked for it (ADR-0068)
# cards the factory files for itself: outside any product epic unless one is named
FACTORY_ORIGINS = ("kaizen", "upkeep")
# The epic's flow (ADR-0067): later → next → running → measuring → done | dropped. The roadmap's
# Now is running and measuring, Next is next, Later is later.
EPIC_STATUSES = ("later", "next", "running", "measuring", "done", "dropped")
OPEN_STATUSES = ("later", "next", "running", "measuring")
# How a card meets the product epics, in every prompt that writes cards (ADR-0068). Model-facing.
EPIC_RULE = """- Every new card says where it stands toward the product epics the material lists (by id,
  E-001…), in `fit`:
  "epic" with `epic_id` when it serves one, and `epic_why`: one sentence on how it moves that
  epic's metric. A card on the same subject that does not move the metric is not the epic's.
  "outside" when it is a bug, upkeep or a small improvement no epic covers.
  "new" with `new_epic` (at most five words) when it opens an outcome no epic covers and is a
  bet, not a small improvement: the founder decides whether the epic is created, and the card
  waits for it.
  With no epics listed, or when unsure, "outside". Why: a card left outside its epic leaves the
  epic's progress at zero, and a new bet filed silently is never weighed.
- `group` is only a short label the cards filed together share; it is not an epic."""
EPIC_FIELDS = (
    '"group": str, "fit": "epic"|"outside"|"new", "epic_id": str, "epic_why": str, "new_epic": str'
)

EPIC_LANE = {
    "later": "depois",
    "next": "próximo",
    "running": "agora",
    "measuring": "medindo",
    "done": "concluído",
    "dropped": "abandonado",
}
OBJECTIVE_STATUSES = ("active", "done", "dropped")


@dataclass
class Progress:
    phase: str
    name: str
    done: int
    total: int

    @property
    def percent(self) -> int:
        return round(100 * self.done / self.total) if self.total else 0


class Lifecycle:
    def __init__(self, ctx: EngineContext):
        self.ctx = ctx
        self.store = ctx.store
        self.slug = ctx.slug

    # ------------------------------------------------------------------ phases
    def phases(self) -> list[dict[str, Any]]:
        """The kind's phases, created on first use; the first is current. A kind switched later
        adds the phases it lacks and keeps the ones already lived."""
        keys = profile(self.ctx.config).phases
        have = {p["key"]: p for p in self.store.list_phases(self.slug)}
        for i, key in enumerate(keys):
            if key not in have:
                self.store.upsert_phase(
                    self.slug,
                    key,
                    name=PHASE_NAMES.get(key, key),
                    position=i,
                    status="planned",
                )
            elif have[key]["position"] != i:
                self.store.upsert_phase(self.slug, key, position=i)
        rows = [p for p in self.store.list_phases(self.slug) if p["key"] in keys]
        if rows and not any(p["status"] == "current" for p in rows):
            first = next((p for p in rows if p["status"] != "done"), rows[-1])
            self.store.upsert_phase(self.slug, first["key"], status="current", started_at=now_iso())
            rows = [p for p in self.store.list_phases(self.slug) if p["key"] in keys]
        return rows

    def current(self) -> dict[str, Any] | None:
        return next((p for p in self.phases() if p["status"] == "current"), None)

    def set_phase(self, key: str, **fields: str) -> None:
        """The founder's words for a phase: goal, exit criterion, facts, how to measure."""
        if key not in {p["key"] for p in self.phases()}:
            raise ValueError(f"fase desconhecida: {key}")
        allowed = {
            k: str(v).strip()[:2000]
            for k, v in fields.items()
            if k in ("goal", "exit_criterion", "facts", "measure")
        }
        if allowed:
            self.store.upsert_phase(self.slug, key, **allowed)

    def next_phase(self) -> dict[str, Any] | None:
        rows = self.phases()
        cur = self.current()
        if cur is None:
            return None
        later = [p for p in rows if p["position"] > cur["position"]]
        return later[0] if later else None

    def move_to(self, key: str) -> None:
        """The founder's decision: the current phase ends and `key` starts."""
        rows = {p["key"]: p for p in self.phases()}
        if key not in rows:
            raise ValueError(f"fase desconhecida: {key}")
        cur = self.current()
        if cur and cur["key"] != key:
            self.store.upsert_phase(self.slug, cur["key"], status="done", ended_at=now_iso())
        self.store.upsert_phase(self.slug, key, status="current", started_at=now_iso())
        self.ctx.emit("lifecycle.phase", phase=key)

    def propose_move(
        self, evidence: str, missing: list[str] | None = None
    ) -> FounderMessage | None:
        """The product manager thinks the exit criterion holds: the founder decides (16.3)."""
        cur, nxt = self.current(), self.next_phase()
        if cur is None or nxt is None:
            return None
        if any(
            m.technical_ref == PHASE_REF + nxt["key"]
            for m in self.store.list_messages(self.slug, status="pending")
        ):
            return None  # already asked
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=f"A fase {cur['name']} parece cumprida: passar para {nxt['name']}?",
            context=(
                f"O critério de saída que você definiu: “{cur['exit_criterion'] or 'não definido'}”.\n\n"
                f"O que eu vi: {evidence}"
                + (f"\n\nO que ainda não sei: {'; '.join(missing)}" if missing else "")
            ),
            impact="Mudar de fase muda os épicos que a reunião de sprint propõe. Nada muda sem você.",
            options=[
                Option(key="move", label=f"Passar para {nxt['name']}", recommended=True),
                Option(key="stay", label=f"Continuar em {cur['name']}"),
            ],
            technical_ref=PHASE_REF + nxt["key"],
        )
        return self.ctx.inbox(msg)

    # ------------------------------------------------------------------- epics
    def epics(
        self, phase: str | None = None, *, open_only: bool = False, status: str = ""
    ) -> list[dict]:
        """The epics in the founder's order (`rank`)."""
        rows = self.store.list_epics(self.slug)
        if phase is not None:
            rows = [e for e in rows if e["phase"] == phase]
        if open_only:
            rows = [e for e in rows if e["status"] in OPEN_STATUSES]
        if status:
            rows = [e for e in rows if e["status"] == status]
        return rows

    def epic_by_name(self, name: str) -> dict[str, Any] | None:
        key = name.strip().lower()
        if not key:
            return None
        return next(
            (e for e in self.epics(open_only=True) if e["name"].strip().lower() == key),
            None,
        )

    def _epic(self, epic_id: str) -> dict[str, Any]:
        epic = self.store.get_epic(epic_id)
        if epic is None or epic["factory"] != self.slug:
            raise ValueError(f"épico desconhecido: {epic_id}")
        return epic

    def ask_epics(self, proposals: list[dict[str, str]]) -> FounderMessage | None:
        """The product manager's epics go to the founder as one batch: each is a question."""
        if not proposals:
            return None
        cur = self.current()
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=f"{len(proposals)} épico(s) para a fase {cur['name'] if cur else ''}".strip(),
            context=(
                "Um épico é uma aposta num resultado do produto, com uma métrica de sucesso. "
                "Os criados entram no fim da fila, em “Próximo”; você muda a ordem no painel "
                "do produto. Os cards deles vêm depois, pelo Product Owner, na reunião de sprint."
            ),
            impact="Nada entra no backlog agora.",
            options=[
                Option(key="answer", label="Enviar as respostas", recommended=True),
                Option(key="defaults", label="Criar todos"),
            ],
            questions=[
                Question(
                    id=f"e{i}",
                    text=f"{p['name']}: {p.get('goal', '')}".strip(": "),
                    why=" ".join(
                        x
                        for x in (
                            f"Métrica: {p['metric']}." if p.get("metric") else "",
                            f"Aposta: {p['hypothesis']}" if p.get("hypothesis") else "",
                            f"Pronto quando: {p['done_when']}." if p.get("done_when") else "",
                            str(p.get("why") or ""),
                        )
                        if x
                    ),
                    options=[
                        Option(key="create", label="Criar", recommended=True),
                        Option(key="skip", label="Não criar"),
                    ],
                )
                for i, p in enumerate(proposals, 1)
            ],
            technical_ref=EPICS_REF,
        )
        self.store.set(f"{EPICS_REF}:{msg.id}", json.dumps(proposals, ensure_ascii=False))
        return self.ctx.inbox(msg)

    def create_epic(
        self,
        name: str,
        goal: str = "",
        metric: str = "",
        why: str = "",
        *,
        hypothesis: str = "",
        done_when: str = "",
        objective_id: str = "",
        status: str = "next",
    ) -> str:
        """A new epic joins the end of the queue; it starts when the work in progress has room
        (`rebalance`). `status="running"` starts it at once (the founder's own adoption)."""
        cur = self.current()
        ranks = [int(e["rank"] or 0) for e in self.epics()]
        epic_id = self.store.upsert_epic(
            {
                "factory": self.slug,
                "name": name.strip()[:80],
                "goal": goal.strip()[:500],
                "metric": metric.strip()[:300],
                "why": why.strip()[:500],
                "hypothesis": hypothesis.strip()[:500],
                "done_when": done_when.strip()[:500],
                "objective_id": objective_id if self._objective_ok(objective_id) else "",
                "phase": cur["key"] if cur else "",
                "status": status if status in OPEN_STATUSES else "next",
                "rank": max(ranks, default=0) + 1,
                "started_at": now_iso() if status == "running" else "",
            }
        )
        self.ctx.emit("lifecycle.epic", epic_id=epic_id, name=name)
        self.rebalance()
        return epic_id

    def set_epic_status(self, epic_id: str, status: str) -> None:
        if status not in EPIC_STATUSES:
            raise ValueError(f"situação desconhecida: {status}")
        epic = self._epic(epic_id)
        row = {**epic, "status": status}
        if status == "running" and not epic["started_at"]:
            row["started_at"] = now_iso()
        self.store.upsert_epic(row)
        self.ctx.emit("lifecycle.epic_status", epic_id=epic_id, status=status)
        self.rebalance()

    def update_epic(self, epic_id: str, **fields: Any) -> None:
        """The founder's edits: the words of the bet, the budget, the objective, the reach."""
        epic = self._epic(epic_id)
        row = dict(epic)
        for k in ("name", "goal", "metric", "hypothesis", "done_when", "reach"):
            if fields.get(k) is not None:
                row[k] = str(fields[k]).strip()[:500]
        if fields.get("budget_usd") is not None:
            row["budget_usd"] = max(0.0, float(fields["budget_usd"]))
        if fields.get("objective_id") is not None:
            oid = str(fields["objective_id"])
            if oid and not self._objective_ok(oid):
                raise ValueError(f"objetivo desconhecido: {oid}")
            row["objective_id"] = oid
        self.store.upsert_epic(row)

    def reorder(self, ids: list[str]) -> None:
        """The founder's order: the ids given first, in that order, then the rest as they were."""
        rows = self.epics()
        known = {e["id"]: e for e in rows}
        order = [i for i in dict.fromkeys(ids) if i in known]
        order += [e["id"] for e in rows if e["id"] not in order]
        for n, eid in enumerate(order, 1):
            if int(known[eid]["rank"] or 0) != n:
                self.store.upsert_epic({**known[eid], "rank": n})
        self.rebalance()

    def rebalance(self) -> list[str]:
        """Pull: while fewer epics run than the limit, the first one waiting in `next` starts.
        The founder may run more by hand; nothing is ever stopped here."""
        wip = self.ctx.config.product.epic_wip
        running = len(self.epics(status="running"))
        started = []
        for e in self.epics(status="next"):
            if running >= wip:
                break
            self.store.upsert_epic({**e, "status": "running", "started_at": now_iso()})
            started.append(e["id"])
            running += 1
        return started

    def link(self, story_id: str, epic_text: str) -> str:
        """A card filed with an epic's name belongs to that epic (16.5)."""
        epic = self.epic_by_name(epic_text)
        if epic is None:
            return ""
        self.store.update_story(story_id, epic_id=epic["id"], epic_fit="epic")
        return str(epic["id"])

    # ------------------------------------------------- cards and epics (ADR-0068)
    def epic_ref(self, ref: str) -> dict[str, Any] | None:
        """An open epic by its id (`E-003`) or, for older contracts, its exact name."""
        ref = (ref or "").strip()
        if not ref:
            return None
        if (e := self.store.get_epic(ref.upper())) is not None:
            return e if e["factory"] == self.slug and e["status"] in OPEN_STATUSES else None
        return self.epic_by_name(ref)

    def read_link(self, raw: Any) -> dict[str, str]:
        """A model's epic decision for one card, checked in code: a link only to an open epic
        and only with the sentence on how the card moves its metric; anything else is left
        undecided, never guessed."""
        raw = raw if isinstance(raw, dict) else {}
        fit = str(raw.get("fit") or "").strip().lower()
        why = str(raw.get("epic_why") or "").strip()[:300]
        if fit == "outside":
            return {"fit": "outside", "epic_id": "", "why": why}
        if fit == "new":
            name = str(raw.get("new_epic") or "").strip()[:80]
            if name:
                return {"fit": "new", "epic_id": "", "why": why, "new_epic": name}
            return {"fit": "", "epic_id": "", "why": ""}
        epic = self.epic_ref(str(raw.get("epic_id") or ""))
        if epic is not None and why:
            return {"fit": "epic", "epic_id": epic["id"], "why": why}
        return {"fit": "", "epic_id": "", "why": ""}

    def attach(
        self,
        story_id: str,
        link: dict[str, Any] | None,
        group: str = "",
        origin: str = "",
    ) -> str:
        """Where a new card stands toward the epics: the decision given, else a match of its
        group with an open epic's name (16.5), else outside for the factory's own work (its
        bugs, upkeep), else undecided: an orphan the meeting shows."""
        link = self.read_link(link) if link else {}  # checked here, whoever proposed it
        fit = link.get("fit", "")
        if fit == "epic" and link.get("epic_id"):
            self.store.update_story(
                story_id, epic_id=link["epic_id"], epic_fit="epic", epic_why=link.get("why", "")
            )
            return "epic"
        if fit == "new":
            self.store.update_story(story_id, epic_fit="new", epic_why=link.get("why", ""))
            self.ask_new_epic(story_id, link.get("new_epic", ""), link.get("why", ""))
            return "new"
        if fit == "outside":
            self.store.update_story(story_id, epic_fit="outside", epic_why=link.get("why", ""))
            return "outside"
        if group and self.link(story_id, group):
            return "epic"
        if origin in FACTORY_ORIGINS:
            self.store.update_story(story_id, epic_fit="outside")
            return "outside"
        return ""

    def set_card_epic(self, story_id: str, epic_id: str, fit: str = "", why: str = "") -> None:
        """The founder's (or the Product Owner's grooming) choice for a card: an epic, outside
        any, or undecided. Only through `ProductOwnerAgent.set_card_epic` (ADR-0008)."""
        if self.store.get_story(story_id) is None:
            raise ValueError(f"história desconhecida: {story_id}")
        if epic_id:
            if self.epic_ref(epic_id) is None:
                raise ValueError(f"épico desconhecido ou encerrado: {epic_id}")
            self.store.update_story(story_id, epic_id=epic_id, epic_fit="epic", epic_why=why)
            return
        fit = fit if fit in ("outside", "") else ""
        self.store.update_story(story_id, epic_id="", epic_fit=fit, epic_why=why)

    def ask_new_epic(self, story_id: str, name: str, why: str = "") -> FounderMessage | None:
        """A card that no open epic covers and that the Product Owner thinks opens a new bet:
        the founder decides; the card waits for it (ADR-0068 §2)."""
        row = self.store.get_story(story_id)
        if row is None or not name:
            return None
        ref = f"{NEW_EPIC_REF}{story_id}"
        msg = FounderMessage(
            factory=self.slug,
            story_id=story_id,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=clip(f"Card pede um épico novo: {name}", 60),
            context=(
                f"O card “{row['title']}” não cabe em nenhum épico aberto, e o Product Owner "
                f"acha que ele abre uma aposta nova: “{name}”."
                + (f"\n\n• Por quê: {why}" if why else "")
            ),
            impact="O card espera esta decisão para entrar numa proposta de sprint.",
            options=[
                Option(key="create", label="Criar o épico", recommended=True),
                Option(key="outside", label="Deixar o card fora de épico"),
            ],
            technical_ref=ref,
        )
        self.store.set(ref, json.dumps({"name": name, "why": why}, ensure_ascii=False))
        return self.ctx.inbox(msg)

    def orphans(self) -> list[dict[str, Any]]:
        """Waiting cards with no decision toward the epics."""
        return [
            s
            for s in self.store.list_stories(self.slug, stage="BACKLOG")
            if not s.get("epic_id") and s.get("epic_fit", "") in ("", "new")
        ]

    def mix(self, story_ids: list[str]) -> dict[str, int]:
        """How a set of cards splits: epics in progress, other epics, outside, undecided."""
        running = {e["id"] for e in self.epics(status="running")}
        out = {"running": 0, "other_epic": 0, "outside": 0, "undecided": 0}
        for sid in story_ids:
            row = self.store.get_story(sid) or {}
            if row.get("epic_id") in running:
                out["running"] += 1
            elif row.get("epic_id"):
                out["other_epic"] += 1
            elif row.get("epic_fit") == "outside":
                out["outside"] += 1
            else:
                out["undecided"] += 1
        return out

    # ------------------------------------------------------------ the portfolio
    def cards(self, epic_id: str) -> list[dict[str, Any]]:
        return [
            s
            for s in self.store.list_stories(self.slug)
            if s.get("epic_id") == epic_id and s["stage"] != "CANCELLED"
        ]

    def spent(self, epic_id: str) -> float:
        """US$ the epic's stories cost so far, cancelled ones included: that money went."""
        return round(
            sum(
                float(s.get("cost_usd") or 0)
                for s in self.store.list_stories(self.slug)
                if s.get("epic_id") == epic_id
            ),
            4,
        )

    def over_budget(self, epic: dict[str, Any]) -> bool:
        return float(epic["budget_usd"] or 0) > 0 and self.spent(epic["id"]) >= float(
            epic["budget_usd"]
        )

    def sweep(self) -> list[FounderMessage]:
        """Checked in code at every tick, no model: a running epic whose cards are all delivered
        goes to `measuring` and the founder is asked whether the metric was met; an epic past the
        alert share of its budget sends one note per budget."""
        out: list[FounderMessage] = []
        for e in self.epics(status="running"):
            cards = self.cards(e["id"])
            if cards and all(s["stage"] == "DONE" for s in cards):
                self.store.upsert_epic({**e, "status": "measuring"})
                self.ctx.emit("lifecycle.epic_status", epic_id=e["id"], status="measuring")
                if (msg := self._ask_measure(e)) is not None:
                    out.append(msg)
        alert = self.ctx.config.product.epic_budget_alert
        for e in self.epics(open_only=True):
            budget = float(e["budget_usd"] or 0)
            if budget <= 0:
                continue
            spent = self.spent(e["id"])
            key = f"{BUDGET_REF}{e['id']}"
            if spent >= alert * budget and self.store.get(key) != str(budget):
                self.store.set(key, str(budget))
                out.append(self._ask_budget(e, spent))
        if out:
            self.rebalance()
        return out

    def _ask_measure(self, e: dict[str, Any]) -> FounderMessage | None:
        ref = f"{MEASURE_REF}{e['id']}"
        if any(m.technical_ref == ref for m in self.store.list_messages(self.slug, "pending")):
            return None
        bits = [f"• Métrica: {e['metric']}" if e["metric"] else "• Métrica: não definida"]
        if e["done_when"]:
            bits.append(f"• Pronto quando: {e['done_when']}")
        if e["hypothesis"]:
            bits.append(f"• Aposta: {e['hypothesis']}")
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=clip(f"Épico entregue: a métrica foi atingida? ({e['name']})", 60),
            context=(
                f"Todos os cards do épico “{e['name']}” foram entregues. Entregar não é "
                "ainda o resultado: só você sabe se as pessoas usam.\n\n" + "\n".join(bits)
            ),
            impact="Enquanto mede, o épico não recebe cards novos e o próximo da fila começa.",
            options=[
                Option(key="met", label="Atingida: concluir", recommended=True),
                Option(key="wait", label="Ainda medindo"),
                Option(key="more", label="Não atingida: mais trabalho"),
                Option(key="drop", label="Não atingida: abandonar"),
            ],
            technical_ref=ref,
        )
        return self.ctx.inbox(msg)

    def _ask_budget(self, e: dict[str, Any], spent: float) -> FounderMessage:
        budget = float(e["budget_usd"])
        cards = self.cards(e["id"])
        left = sum(1 for s in cards if s["stage"] != "DONE")
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=clip(f"Épico perto do teto: US$ {spent:.2f} de {budget:.2f}", 60),
            context=(
                f"O épico “{e['name']}” já custou US$ {spent:.2f} do teto de US$ {budget:.2f} "
                f"que você deu.\n\n• Cards entregues: {len(cards) - left}\n"
                f"• Cards por fazer: {left}"
            ),
            impact=(
                "Passado o teto, o Product Owner não propõe cards novos dele até você decidir."
            ),
            options=[
                Option(key="keep", label="Seguir até o teto", recommended=True),
                Option(key="raise", label="Aumentar o teto em 50%"),
                Option(key="drop", label="Abandonar o épico"),
            ],
            technical_ref=f"{BUDGET_REF}{e['id']}",
        )
        return self.ctx.inbox(msg)

    def stalled(self) -> list[dict[str, Any]]:
        """Running epics with no delivery in the last `stall_sprints` closed sprints, started
        before them: the portfolio review asks the founder about them."""
        n = self.ctx.config.product.stall_sprints
        closed = [
            s for s in self.store.list_sprints(self.slug, status="closed") if s.get("started_at")
        ]
        if len(closed) < n:
            return []
        since = str(closed[-n]["started_at"])
        out = []
        for e in self.epics(status="running"):
            if e["started_at"] and e["started_at"] >= since:
                continue
            delivered = [
                s for s in self.cards(e["id"]) if s["stage"] == "DONE" and s["updated_at"] >= since
            ]
            if not delivered:
                out.append(e)
        return out

    def ask_portfolio(
        self, scored: list[dict[str, Any]], stalled: list[str]
    ) -> FounderMessage | None:
        """The PM's review: an order by score and the stalled epics. The order is the founder's
        to accept; each stalled epic is a question."""
        if not scored:
            return None
        current = [e["id"] for e in self.epics(open_only=True)]
        proposed = [s["id"] for s in scored]
        names = {e["id"]: e["name"] for e in self.epics()}
        if proposed == current[: len(proposed)] and not stalled:
            return None  # nothing to decide
        lines = [
            f"{n}. {clip(names.get(s['id'], s['id']), 50)} · nota {s['score']:.1f}"
            for n, s in enumerate(scored, 1)
        ]
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title="Revisão dos épicos: ordem sugerida",
            context=(
                "A nota é alcance × impacto × confiança ÷ custo previsto, como a RICE. "
                "O alcance é o que você escreveu no épico; sem ele, conta 1.\n\n" + "\n".join(lines)
            ),
            impact="A ordem decide quais épicos a reunião de sprint atende primeiro.",
            options=[
                Option(key="apply", label="Usar a ordem sugerida", recommended=True),
                Option(key="keep", label="Manter a ordem atual"),
            ],
            questions=[
                Question(
                    id=f"s{i}",
                    text=f"{names.get(eid, eid)} está parado: nada entregue há "
                    f"{self.ctx.config.product.stall_sprints} sprints.",
                    why="Um épico parado ocupa uma vaga do trabalho em andamento.",
                    options=[
                        Option(key="keep", label="Manter", recommended=True),
                        Option(key="later", label="Mandar para depois"),
                        Option(key="drop", label="Abandonar"),
                    ],
                )
                for i, eid in enumerate(stalled, 1)
            ],
            technical_ref=PORTFOLIO_REF,
        )
        self.store.set(
            f"{PORTFOLIO_REF}:{msg.id}",
            json.dumps({"order": proposed, "stalled": stalled}),
        )
        return self.ctx.inbox(msg)

    # -------------------------------------------------------------- objectives
    def objectives(self, phase: str | None = None, *, active_only: bool = False) -> list[dict]:
        rows = self.store.list_objectives(self.slug)
        if phase is not None:
            rows = [o for o in rows if o["phase"] == phase]
        if active_only:
            rows = [o for o in rows if o["status"] == "active"]
        return rows

    def _objective_ok(self, objective_id: str) -> bool:
        o = self.store.get_objective(objective_id) if objective_id else None
        return o is not None and o["factory"] == self.slug

    def save_objective(
        self, title: str, key_results: str = "", objective_id: str = "", status: str = ""
    ) -> str:
        """The founder writes the phase's objectives and their key results (ADR-0067 §8)."""
        if objective_id and not self._objective_ok(objective_id):
            raise ValueError(f"objetivo desconhecido: {objective_id}")
        if status and status not in OBJECTIVE_STATUSES:
            raise ValueError(f"situação desconhecida: {status}")
        row: dict[str, Any] = (
            dict(self.store.get_objective(objective_id) or {})
            if objective_id
            else {"factory": self.slug, "phase": (self.current() or {}).get("key", "")}
        )
        if title.strip():
            row["title"] = title.strip()[:200]
        elif not row.get("title"):
            raise ValueError("escreva o objetivo")
        row["key_results"] = (
            key_results.strip()[:1000] if key_results else row.get("key_results", "")
        )
        row["status"] = status or row.get("status") or "active"
        return self.store.upsert_objective(row)

    # ---------------------------------------------------------------- progress
    def progress(self, phase: str | None = None) -> Progress | None:
        cur = (
            self.current()
            if phase is None
            else next((p for p in self.phases() if p["key"] == phase), None)
        )
        if cur is None:
            return None
        ids = {e["id"] for e in self.epics(cur["key"]) if e["status"] != "dropped"}
        cards = [
            s
            for s in self.store.list_stories(self.slug)
            if s.get("epic_id") in ids and s["stage"] != "CANCELLED"
        ]
        done = sum(1 for s in cards if s["stage"] == "DONE")
        return Progress(cur["key"], cur["name"], done, len(cards))

    def brief(self) -> str:
        """The phase and its epics as prompt material (the PM, the PO's sprint proposal)."""
        cur = self.current()
        if cur is None:
            return ""
        lines = [
            f"## Product phase: {cur['name']} ({cur['key']})",
            f"- goal: {cur['goal'] or '(not written yet)'}",
            f"- exit criterion: {cur['exit_criterion'] or '(not written yet)'}",
        ]
        if cur["facts"]:
            lines.append(f"- facts the founder brought: {cur['facts']}")
        objectives = {o["id"]: o for o in self.objectives(cur["key"], active_only=True)}
        if objectives:
            lines.append("## Objectives of this phase (the founder's, with key results)")
            for o in objectives.values():
                lines.append(
                    f"- {o['title']}" + (f": {o['key_results']}" if o["key_results"] else "")
                )
        groups = (
            ("running", "In progress: plan their cards first, in this order"),
            ("next", "Next: only when the sprint has room after the epics in progress"),
            ("measuring", "Delivered, being measured: no new cards unless the founder reopens it"),
            ("later", "Later: do not plan their cards yet"),
        )
        for status, heading in groups:
            epics = self.epics(cur["key"], status=status)
            if not epics:
                continue
            lines.append(f"## Product epics, {heading} (cards name them by id in `epic_id`)")
            for e in epics:
                extra = []
                if e["metric"]:
                    extra.append(f"metric: {e['metric']}")
                if e["objective_id"] in objectives:
                    extra.append(f"objective: {objectives[e['objective_id']]['title']}")
                if self.over_budget(e):
                    extra.append("OVER BUDGET: propose none of its cards until the founder decides")
                lines.append(
                    f"- {e['id']} {e['name']}: {e['goal']}"
                    + (f" ({'; '.join(extra)})" if extra else "")
                )
        return "\n".join(lines) + "\n\n"

    def allocation(self) -> str:
        """The capacity rule for the sprint proposal (ADR-0068 §6), as prompt material."""
        if not self.epics(status="running"):
            return ""
        share = round(100 * self.ctx.config.product.epic_share)
        return (
            f"## Capacity allocation\nAt least {share}% of the sprint's cards serve the epics in "
            "progress, when enough of their cards are ready to build; the rest goes to bugs users "
            "would meet, upkeep and small improvements. A bug users would meet is never left out "
            "to reach the share. Say in the reply how the picks split.\n\n"
        )

    # ----------------------------------------------------------------- answers
    def on_answer(self, msg: FounderMessage, answer: FounderAnswer) -> bool:
        """Apply the founder's answer to a life-cycle message; False when it is not one."""
        ref = msg.technical_ref or ""
        if ref.startswith(PHASE_REF):
            if answer.option_key == "move":
                self.move_to(ref.removeprefix(PHASE_REF))
            return True
        if ref == EPICS_REF:
            proposals = json.loads(self.store.get(f"{EPICS_REF}:{msg.id}") or "[]")
            for i, p in enumerate(proposals, 1):
                pick = answer.answers.get(f"e{i}") or "create"
                if answer.option_key == "defaults" or pick == "create":
                    if self.epic_by_name(p["name"]) is None:
                        oid = next(
                            (
                                o["id"]
                                for o in self.objectives(active_only=True)
                                if o["title"].strip().lower()
                                == str(p.get("objective") or "").strip().lower()
                            ),
                            "",
                        )
                        self.create_epic(
                            p["name"],
                            p.get("goal", ""),
                            p.get("metric", ""),
                            p.get("why", ""),
                            hypothesis=p.get("hypothesis", ""),
                            done_when=p.get("done_when", ""),
                            objective_id=oid,
                        )
            return True
        if ref.startswith(NEW_EPIC_REF):
            sid = ref.removeprefix(NEW_EPIC_REF)
            asked = json.loads(self.store.get(ref) or "{}")
            if self.store.get_story(sid) is None:
                return True
            if answer.option_key == "create" and asked.get("name"):
                epic = self.epic_by_name(asked["name"])
                eid = (
                    epic["id"]
                    if epic
                    else self.create_epic(asked["name"], why=asked.get("why", ""))
                )
                self.set_card_epic(sid, eid, why=asked.get("why", ""))
            else:
                self.set_card_epic(sid, "", "outside")
            return True
        if ref.startswith(MEASURE_REF):
            eid = ref.removeprefix(MEASURE_REF)
            to = {"met": "done", "more": "running", "drop": "dropped"}.get(answer.option_key)
            if to and self.store.get_epic(eid):
                self.set_epic_status(eid, to)
            return True
        if ref.startswith(BUDGET_REF):
            eid = ref.removeprefix(BUDGET_REF)
            if (e := self.store.get_epic(eid)) is not None:
                if answer.option_key == "raise":
                    self.update_epic(eid, budget_usd=round(float(e["budget_usd"]) * 1.5, 2))
                elif answer.option_key == "drop":
                    self.set_epic_status(eid, "dropped")
            return True
        if ref == PORTFOLIO_REF:
            plan = json.loads(self.store.get(f"{PORTFOLIO_REF}:{msg.id}") or "{}")
            if answer.option_key == "apply":
                self.reorder(list(plan.get("order") or []))
            for i, eid in enumerate(plan.get("stalled") or [], 1):
                pick = answer.answers.get(f"s{i}") or "keep"
                if pick in ("later", "drop") and self.store.get_epic(eid):
                    self.set_epic_status(eid, "dropped" if pick == "drop" else "later")
            return True
        if ref == DISCOVERY_REF:
            if answer.option_key == "save":
                from loompa.discovery import save_discovery

                save_discovery(self.ctx, msg.id)
            return True
        return False
