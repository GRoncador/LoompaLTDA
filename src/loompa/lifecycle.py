"""The product's life cycle: phases with exit criteria and the product epics (plan 16.3, 16.5).

Lean, not a classic business plan: the value is in making the founder's decisions explicit and
in checking them against facts, never in a model's invented market size.

* **Phases.** A commercial product goes MVP → Validation → Growth → Maturity (ADR-0090: the
  discovery is the MVP phase, one MVP after another, in a factory that builds fast); a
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
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from loompa import cuts
from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option, Question
from loompa.comms.executive import clip, short_name
from loompa.factory_kind import profile
from loompa.store import now_iso

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

PHASE_NAMES = {
    "mvp": "MVP",
    "validation": "Validação",
    "growth": "Crescimento",
    "maturity": "Maturidade",
    "sunset": "Encerramento",
}
# ADR-0069 §5: only these phases have a deadline and a budget; after Validation the product
# proved itself and only its epics and stories are bounded
BOUNDED_PHASES = ("mvp", "validation")
# ADR-0090: the phases folded into another, old key -> new key (factories opened before)
FOLDED_PHASES = {"discovery": "mvp"}
# ADR-0069 §3: the rigor of each phase. `design_gate` and `mutation` change the factory's checks
# (on a commercial product whose design gate is `auto`); `logo: False` keeps the logo's drafts
# out of the design gate (under `design.images.logo: auto`); `epic_share` overrides the founder's
# share of epic work; `note` goes to the models that plan and split the work. Model-facing.
PHASE_RIGOR: dict[str, dict[str, Any]] = {
    "mvp": {
        "design_gate": "light",
        "mutation": False,
        # the logo waits for the Validation, when the product meets people outside the founder's
        # circle; the MVP shows the name in the brand's type and colours (founder, 20/11)
        "logo": False,
        "note": "MVP: build the smallest thing that tests the riskiest open belief, one MVP after "
        "another (a prototype, a fake door, a manual step behind a screen are fine). Speed first; "
        "quality only where a user touches the product; no polish, nothing for scale or for "
        "cases nobody meets yet.",
    },
    "validation": {
        "design_gate": "full",
        "mutation": True,
        "note": "Validation: every card that serves an epic also records the event its metric "
        "counts, so the phase's exit can be measured.",
    },
    "growth": {
        "design_gate": "full",
        "mutation": True,
        "note": "Growth: acquisition, activation and retention outcomes; measure every change.",
    },
    "maturity": {
        "design_gate": "full",
        "mutation": True,
        "epic_share": 0.5,
        "note": "Maturity: quality, performance and debt weigh as much as new features.",
    },
    "sunset": {
        "design_gate": "off",
        "mutation": True,
        "epic_share": 0.0,
        "note": "Sunset: the product is being ended. No new features or epics; only fixes users "
        "would meet, upkeep and what the shutdown needs.",
    },
}
# ADR-0069 §4: what each phase usually measures, shown to the founder as a starting point
PHASE_METRIC_HINT = {
    "mvp": "pessoas que usaram por 2 semanas seguidas (o que testa a crença mais arriscada)",
    "validation": "% que ficaria muito desapontado sem o produto (teste de Sean Ellis, meta 40)",
    "growth": "um número AARRR: ativação, retenção em 30 dias, receita ou indicação",
    "maturity": "a métrica norte do produto (o valor que ele entrega, por semana)",
    "sunset": "pessoas que ainda dependem do produto",
}
PHASE_REF = "lifecycle:phase:"  # + the phase proposed
EPICS_REF = "lifecycle:epics"
DISCOVERY_REF = "lifecycle:discovery"
MEASURE_REF = "lifecycle:measure:"  # + the epic
BUDGET_REF = "lifecycle:budget:"  # + the epic
PORTFOLIO_REF = "lifecycle:portfolio"
CARRY_REF = "lifecycle:carry:"  # + the phase the epics were carried into (ADR-0069 §1)
FACTS_REF = "lifecycle:facts:"  # + the phase whose metric is asked (§8)
SPENT_KEY = "lifecycle:spent:"  # + the phase: what its closed active windows cost (§5)
BOX_REF = "lifecycle:box:"  # + "<phase>:budget" or "<phase>:deadline" (§5)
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


def _num(v: float | None) -> str:
    """18.0 → "18", 0.5 → "0,5" (pt-BR)."""
    if v is None:
        return ""
    return f"{v:g}".replace(".", ",")


def _day(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) >= 10 else iso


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
        adds the phases it lacks and keeps the ones already lived. A personal product has none:
        the layer is absent (ADR-0069)."""
        keys = profile(self.ctx.config).phases
        if not keys:
            return []
        have = {p["key"]: p for p in self.store.list_phases(self.slug)}
        for old, new in FOLDED_PHASES.items():
            if old in have and old not in keys and new in keys:
                self.store.fold_phase(self.slug, old, new, PHASE_NAMES[new])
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

    def _phase(self, key: str) -> dict[str, Any]:
        row = next((p for p in self.phases() if p["key"] == key), None)
        if row is None:
            raise ValueError(f"fase desconhecida: {key}")
        return row

    def set_phase(self, key: str, **fields: Any) -> None:
        """The founder's words and numbers for a phase: goal, exit criterion, facts, how to
        measure, the exit metric with its target, and (before the product proved itself) the
        deadline and the budget, which bound its epics' (ADR-0069)."""
        phase = self._phase(key)
        allowed: dict[str, Any] = {
            k: cuts.cut(str(v).strip(), 2000)
            for k, v in fields.items()
            if k in ("goal", "exit_criterion", "facts", "measure", "metric", "unit")
            and v is not None
        }
        if fields.get("target") is not None:
            allowed["target"] = None if fields["target"] == "" else float(fields["target"])
        boxed = {k: fields[k] for k in ("deadline", "budget_usd") if fields.get(k) is not None}
        if boxed and key not in BOUNDED_PHASES and any(boxed.values()):
            raise ValueError(
                f"a fase {phase['name']} não tem prazo nem orçamento: o produto já se provou, "
                "os limites ficam nos épicos e nas histórias"
            )
        if "budget_usd" in boxed:
            budget = max(0.0, float(boxed["budget_usd"] or 0))
            given = self.allocated(key)
            if budget and given > budget:
                raise ValueError(
                    f"os épicos da fase já têm US$ {given:.2f} de teto; o orçamento não pode "
                    "ficar abaixo disso"
                )
            allowed["budget_usd"] = budget
        if "deadline" in boxed:
            deadline = str(boxed["deadline"] or "")[:10]
            late = [
                e["name"]
                for e in self.phase_epics(key, open_only=True)
                if deadline and e["deadline"] and e["deadline"] > deadline
            ]
            if late:
                raise ValueError(f"épicos com prazo depois desse: {', '.join(late)}")
            allowed["deadline"] = deadline
        if allowed:
            self.store.upsert_phase(self.slug, key, **allowed)

    def next_phase(self) -> dict[str, Any] | None:
        """The next phase of the cycle; ending the product is never "next" (ADR-0069 §2)."""
        rows = [p for p in self.phases() if p["key"] != "sunset"]
        cur = self.current()
        if cur is None:
            return None
        later = [p for p in rows if p["position"] > cur["position"]]
        return later[0] if later else None

    def previous_phase(self) -> dict[str, Any] | None:
        cur = self.current()
        if cur is None:
            return None
        before = [p for p in self.phases() if p["position"] < cur["position"]]
        return before[-1] if before else None

    def _log(self, key: str, entry: dict[str, Any]) -> None:
        row = self._phase(key)
        history = json.loads(row.get("history") or "[]")
        history.append({"at": now_iso(), **entry})
        self.store.upsert_phase(self.slug, key, history=json.dumps(history, ensure_ascii=False))

    def move_to(self, key: str, *, kind: str = "go", note: str = "") -> FounderMessage | None:
        """The founder's gate decision: the current phase ends (or, on a pivot, goes back to
        planned) and `key` starts. The open epics come along and the founder says which stay
        (ADR-0069 §1): they used to vanish from the proposal while holding work slots."""
        self._phase(key)
        cur = self.current()
        at = now_iso()  # one instant: the old window ends where the new one starts
        if cur and cur["key"] != key:
            self._log(cur["key"], {"decision": kind, "to": key, "note": note})
            status = "planned" if kind == "pivot" else "done"
            self._close_window(cur, at)
            self.store.upsert_phase(self.slug, cur["key"], status=status, ended_at=at)
        self.store.upsert_phase(self.slug, key, status="current", started_at=at)
        self.ctx.emit("lifecycle.phase", phase=key, decision=kind)
        return self._carry_epics(cur["key"] if cur else "", key)

    def pivot(self, hypothesis: str) -> FounderMessage | None:
        """Recycle (Stage-Gate) / pivot (Lean Startup): back to the previous phase, or a fresh
        start of this one, with the new hypothesis on record."""
        cur = self.current()
        if cur is None:
            raise ValueError("este produto não tem fases")
        if not hypothesis.strip():
            raise ValueError("diga qual é a nova aposta")
        back = self.previous_phase() or cur
        if back["key"] == cur["key"]:
            self._log(cur["key"], {"decision": "pivot", "to": cur["key"], "note": hypothesis})
            at = now_iso()
            self._close_window(cur, at)
            self.store.upsert_phase(self.slug, cur["key"], started_at=at)
            self.ctx.emit("lifecycle.phase", phase=cur["key"], decision="pivot")
            return None
        return self.move_to(back["key"], kind="pivot", note=hypothesis.strip()[:500])

    def end_product(self, note: str = "") -> FounderMessage | None:
        """Kill: the product goes to Sunset, where only fixes and upkeep are built."""
        if "sunset" not in {p["key"] for p in self.phases()}:
            raise ValueError("este produto não tem fases")
        return self.move_to("sunset", kind="end", note=note)

    def _carry_epics(self, old: str, new: str) -> FounderMessage | None:
        """Every open epic of the phase that ended moves to the new one at once, so the
        proposal still sees it; the founder then says which stay, wait, end or go."""
        known = {p["key"] for p in self.phases()}
        moved = [
            e
            for e in self.epics(open_only=True)
            if e["phase"] != new and (e["phase"] == old or e["phase"] not in known)
        ]
        for e in moved:
            self.store.upsert_epic({**e, "phase": new})
        if not moved:
            return None
        name = PHASE_NAMES.get(new, new)
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=clip(f"Épicos abertos na fase {name}: o que fica?", 60),
            context=(
                f"O produto passou para a fase {name}. Os épicos ainda abertos vieram junto; "
                "diga o que fazer com cada um."
            ),
            impact="Até você responder, todos seguem como estavam.",
            options=[
                Option(key="answer", label="Enviar as respostas", recommended=True),
                Option(key="defaults", label="Manter todos"),
            ],
            questions=[
                Question(
                    id=f"c{i}",
                    text=f"{e['name']} ({EPIC_LANE.get(e['status'], e['status'])})",
                    why=f"Objetivo: {e['goal']}" if e["goal"] else "",
                    options=[
                        Option(key="keep", label="Manter", recommended=True),
                        Option(key="later", label="Para depois"),
                        Option(key="done", label="Concluir"),
                        Option(key="drop", label="Abandonar"),
                    ],
                )
                for i, e in enumerate(moved, 1)
            ],
            technical_ref=f"{CARRY_REF}{new}",
        )
        self.store.set(f"{CARRY_REF}{new}:{msg.id}", json.dumps([e["id"] for e in moved]))
        return self.ctx.inbox(msg)

    def propose_move(
        self, evidence: str, missing: list[str] | None = None
    ) -> FounderMessage | None:
        """The product manager thinks the exit criterion holds: the founder decides at the gate
        (16.3): go, hold, pivot (recycle) or end the product (kill), ADR-0069 §2."""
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
                + "\n\nPara pivotar, escreva a nova aposta na resposta."
            ),
            impact="Mudar de fase muda os épicos que a reunião de sprint propõe. Nada muda sem você.",
            options=[
                Option(key="move", label=f"Passar para {nxt['name']}", recommended=True),
                Option(key="stay", label=f"Continuar em {cur['name']}"),
                Option(key="pivot", label="Pivotar com uma nova aposta"),
                Option(key="end", label="Encerrar o produto"),
            ],
            technical_ref=PHASE_REF + nxt["key"],
        )
        return self.ctx.inbox(msg)

    # ------------------------------------------------- the phase's measured exit (§4, §8)
    def add_reading(self, value: float, note: str = "", phase: str = "") -> None:
        key = phase or (self.current() or {}).get("key", "")
        if not key:
            raise ValueError("este produto não tem fases")
        self._phase(key)
        self.store.add_reading(self.slug, key, float(value), note.strip()[:300])
        self.ctx.emit("lifecycle.reading", phase=key, value=float(value))

    def readings(self, phase: str = "") -> list[dict[str, Any]]:
        key = phase or (self.current() or {}).get("key", "")
        return self.store.list_readings(self.slug, key) if key else []

    def metric_line(self, cur: dict[str, Any]) -> str:
        """ "retenção em 30 dias: 18 de 40 %" for the founder, or "" with no metric."""
        if not cur.get("metric"):
            return ""
        last = (self.readings(cur["key"]) or [None])[-1]
        unit = f" {cur['unit']}" if cur.get("unit") else ""
        now = _num(last["value"]) if last else "sem valor ainda"
        goal = f" de {_num(cur['target'])}{unit}" if cur.get("target") is not None else unit
        return f"{cur['metric']}: {now}{goal if last else ''}"

    def reached(self, cur: dict[str, Any]) -> bool:
        last = (self.readings(cur["key"]) or [None])[-1]
        return bool(last and cur.get("target") is not None and last["value"] >= cur["target"])

    def facts_due(self) -> bool:
        """No value of the phase metric in the last `facts_reminder_sprints` closed sprints."""
        cur = self.current()
        n = self.ctx.config.product.facts_reminder_sprints
        if cur is None or not cur.get("metric") or n <= 0:
            return False
        closed = [
            s for s in self.store.list_sprints(self.slug, status="closed") if s.get("started_at")
        ]
        if len(closed) < n:
            return False
        since = max(str(closed[-n]["started_at"]), str(cur.get("started_at") or ""))
        return not any(r["at"] >= since for r in self.readings(cur["key"]))

    def ask_facts(self) -> FounderMessage | None:
        cur = self.current()
        if cur is None or not self.facts_due():
            return None
        ref = f"{FACTS_REF}{cur['key']}"
        if any(m.technical_ref == ref for m in self.store.list_messages(self.slug, "pending")):
            return None
        target = (
            f" (meta: {_num(cur['target'])}{' ' + cur['unit'] if cur.get('unit') else ''})"
            if cur.get("target") is not None
            else ""
        )
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=clip(f"Qual o valor de hoje: {cur['metric']}?", 60),
            context=(
                f"A fase {cur['name']} termina por esta métrica: {cur['metric']}{target}. Só "
                "você sabe o número de fora da fábrica.\n\nResponda com o número; um "
                "comentário depois dele também vale."
            ),
            impact="Sem o número, a revisão da fase responde “não sei”.",
            options=[
                Option(key="answer", label="Enviar o número", recommended=True),
                Option(key="skip", label="Ainda não sei"),
            ],
            technical_ref=ref,
        )
        return self.ctx.inbox(msg)

    # --------------------------------------------- the phase's box (§5, bounded phases)
    def phase_spent(self, key: str = "") -> float:
        """US$ the product's epics cost while this phase was the current one: the model calls of
        stories that belong to an epic, inside the phase's active windows (a pivot can make a
        phase current twice). An epic carried into the next phase leaves its past cost behind.
        Meetings, brainstorms and cards outside any epic are not the phase's (founder, 28/10)."""
        row = self._phase(key) if key else self.current()
        if row is None:
            return 0.0
        spent = float(self.store.get(f"{SPENT_KEY}{row['key']}") or 0)
        if row["status"] == "current" and row.get("started_at"):
            spent += self._window(row["started_at"], now_iso(), open_end=True)
        return round(spent, 4)

    def _window(self, start: str, end: str, *, open_end: bool = False) -> float:
        """A closed window excludes its last millisecond, which the next window starts on."""
        epic_cards = {s["id"] for s in self.store.list_stories(self.slug) if s.get("epic_id")}
        return sum(
            float(u["cost_usd"] or 0)
            for u in self.store.usage_between(self.slug, start, end)
            if u["story_id"] in epic_cards and (open_end or u["created_at"] < end)
        )

    def _close_window(self, row: dict[str, Any], end: str) -> None:
        """The phase stops being current: what its window cost is kept for good."""
        if not row.get("started_at"):
            return
        key = f"{SPENT_KEY}{row['key']}"
        total = float(self.store.get(key) or 0) + self._window(row["started_at"], end)
        self.store.set(key, str(round(total, 6)))

    def allocated(self, key: str, *, skip: str = "") -> float:
        """The budgets its epics already hold (dropped ones released)."""
        return round(
            sum(
                float(e["budget_usd"] or 0)
                for e in self.phase_epics(key)
                if e["status"] != "dropped" and e["id"] != skip
            ),
            2,
        )

    def _box_alerts(self) -> list[FounderMessage]:
        cur = self.current()
        if cur is None or cur["key"] not in BOUNDED_PHASES:
            return []
        out = []
        budget = float(cur.get("budget_usd") or 0)
        if budget > 0:
            spent = self.phase_spent()
            key = f"{BOX_REF}{cur['key']}:budget"
            alert = self.ctx.config.product.phase_budget_alert
            if spent >= alert * budget and self.store.get(key) != str(budget):
                self.store.set(key, str(budget))
                out.append(
                    self._ask_box(
                        cur,
                        "budget",
                        clip(f"Fase {cur['name']}: US$ {spent:.2f} de {budget:.2f}", 60),
                        f"A fase {cur['name']} já custou US$ {spent:.2f} do orçamento de "
                        f"US$ {budget:.2f} que você deu.",
                        "Aumentar o orçamento em 50%",
                    )
                )
        deadline = cur.get("deadline") or ""
        if deadline and now_iso()[:10] > deadline:
            key = f"{BOX_REF}{cur['key']}:deadline"
            if self.store.get(key) != deadline:
                self.store.set(key, deadline)
                out.append(
                    self._ask_box(
                        cur,
                        "deadline",
                        clip(f"Fase {cur['name']} passou do prazo", 60),
                        f"O prazo da fase {cur['name']} era {_day(deadline)}.",
                        "Estender o prazo em 2 semanas",
                    )
                )
        return out

    def _ask_box(
        self, cur: dict[str, Any], what: str, title: str, context: str, extend: str
    ) -> FounderMessage:
        status = self.metric_line(cur)
        msg = FounderMessage(
            factory=self.slug,
            kind=MessageKind.DECISION,
            sender="Product Manager Loompa",
            title=title,
            context=context
            + (f"\n\n• {status}" if status else "")
            + "\n\nPara pivotar, escreva a nova aposta na resposta.",
            impact="Nada para sozinho: os épicos e as histórias seguem com os tetos deles.",
            options=[
                Option(key="extend", label=extend, recommended=True),
                Option(key="cut", label="Seguir e cortar escopo"),
                Option(key="pivot", label="Rever a aposta (pivotar)"),
            ],
            technical_ref=f"{BOX_REF}{cur['key']}:{what}",
        )
        return self.ctx.inbox(msg)

    # ------------------------------------------------------------------ rigor (§3)
    def rigor(self) -> dict[str, Any]:
        """The current phase's rigor, or {} with no phases (a personal product)."""
        cur = self.current()
        return PHASE_RIGOR.get(cur["key"], {}) if cur else {}

    def design_gate(self) -> str:
        """The design gate's mode: the phase's under `auto` on a commercial product."""
        from loompa.factory_kind import design_gate

        mode = design_gate(self.ctx.config)
        if self.ctx.config.design.gate == "auto" and (phase := self.rigor().get("design_gate")):
            return str(phase)
        return mode

    def mutation_on(self) -> bool:
        return bool(self.rigor().get("mutation", True))

    def epic_share(self) -> float:
        share = self.rigor().get("epic_share")
        return self.ctx.config.product.epic_share if share is None else float(share)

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

    def phase_epics(
        self, key: str | None = None, *, open_only: bool = False, status: str = ""
    ) -> list[dict]:
        """The epics of a phase (the current one by default). An epic from a phase this product
        does not have (born with no phases, or before a kind switch) counts as the current
        phase's; with no phases at all, every epic counts (ADR-0069)."""
        rows = self.epics(open_only=open_only, status=status)
        cur = self.current()
        key = key if key is not None else (cur["key"] if cur else None)
        if key is None:
            return rows
        known = {p["key"] for p in self.phases()}
        here = cur is not None and key == cur["key"]
        return [e for e in rows if e["phase"] == key or (here and e["phase"] not in known)]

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
                "name": short_name(name),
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
        if status == "dropped":
            # its waiting cards are undecided again, for the Product Owner's grooming to place:
            # tamagotchi C-107 (SP-035) ended E-007 and SF-050 stayed in it, counted nowhere
            for s in self.store.list_stories(self.slug, stage="BACKLOG"):
                if s.get("epic_id") == epic_id:
                    self.store.update_story(s["id"], epic_id="", epic_fit="", epic_why="")
                    self.ctx.emit("lifecycle.card_unlinked", story_id=s["id"], epic_id=epic_id)
        # an epic the founder sends back to `next` is not pulled again at once: the free slot
        # goes to the next one waiting (app-batucada 20/11: it came straight back to running)
        self.rebalance(skip=epic_id if status == "next" else "")

    def update_epic(self, epic_id: str, **fields: Any) -> None:
        """The founder's edits: the words of the bet, the budget, the objective, the reach."""
        epic = self._epic(epic_id)
        row = dict(epic)
        for k in ("name", "goal", "metric", "hypothesis", "done_when", "reach"):
            if fields.get(k) is not None:
                row[k] = str(fields[k]).strip()[:500]
        if fields.get("budget_usd") is not None:
            row["budget_usd"] = max(0.0, float(fields["budget_usd"]))
            self._fits_phase_budget(epic, row["budget_usd"])
        if fields.get("deadline") is not None:
            row["deadline"] = str(fields["deadline"] or "")[:10]
            self._fits_phase_deadline(epic, row["deadline"])
        if fields.get("objective_id") is not None:
            oid = str(fields["objective_id"])
            if oid and not self._objective_ok(oid):
                raise ValueError(f"objetivo desconhecido: {oid}")
            row["objective_id"] = oid
        self.store.upsert_epic(row)

    def _epic_phase(self, epic: dict[str, Any]) -> dict[str, Any] | None:
        known = {p["key"]: p for p in self.phases()}
        return known.get(epic["phase"]) or self.current()

    def _fits_phase_budget(self, epic: dict[str, Any], budget: float) -> None:
        """An epic's budget is carved from its phase's, when the phase has one (ADR-0069 §5)."""
        phase = self._epic_phase(epic)
        if phase is None or not float(phase.get("budget_usd") or 0):
            return
        room = float(phase["budget_usd"]) - self.allocated(phase["key"], skip=epic["id"])
        if budget > room + 1e-9:
            raise ValueError(
                f"passa do orçamento da fase {phase['name']}: sobram US$ {max(room, 0):.2f} "
                "para os épicos"
            )

    def _fits_phase_deadline(self, epic: dict[str, Any], deadline: str) -> None:
        phase = self._epic_phase(epic)
        if phase is None or not phase.get("deadline") or not deadline:
            return
        if deadline > phase["deadline"]:
            raise ValueError(f"passa do prazo da fase {phase['name']} ({_day(phase['deadline'])})")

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

    def rebalance(self, *, skip: str = "") -> list[str]:
        """Pull: while fewer epics run than the limit, the first one waiting in `next` starts.
        The founder may run more by hand; nothing is ever stopped here."""
        wip = self.ctx.config.product.epic_wip
        running = len(self.epics(status="running"))
        started = []
        for e in self.epics(status="next"):
            if running >= wip:
                break
            if e["id"] == skip:
                continue
            self.store.upsert_epic({**e, "status": "running", "started_at": now_iso()})
            started.append(e["id"])
            running += 1
        return started

    # an epic in one of these whose card enters a sprint is being worked on: it starts
    WAITING_EPIC = ("later", "next", "measuring")

    def statuses(self) -> dict[str, str]:
        """Each epic's status by id, for the meeting's draft."""
        return {str(e["id"]): str(e["status"]) for e in self.epics()}

    def start_with_card(self, story_id: str) -> str:
        """A card entering a sprint starts its epic, when the epic waits (app-batucada S-002,
        22/11, finding 356): the meeting took SF-011..013 of E-001, still `next`, and the
        portfolio showed the sprint's main work in an epic not in progress. The founder's OK of
        the sprint is the "by hand" start of ADR-0067 §2, so it may go past the WIP limit.
        Returns the epic started, or ""."""
        eid = str((self.store.get_story(story_id) or {}).get("epic_id") or "")
        epic = self.store.get_epic(eid) if eid else None
        if not epic or epic["status"] not in self.WAITING_EPIC:
            return ""
        self.set_epic_status(eid, "running")
        self.ctx.emit("lifecycle.epic_started_by_sprint", epic_id=eid, story_id=story_id)
        return eid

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
            name = short_name(str(raw.get("new_epic") or ""))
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
        """Waiting cards with no decision toward the epics, or left in one that ended."""
        ended = {e["id"] for e in self.epics() if e["status"] in ("done", "dropped")}
        return [
            s
            for s in self.store.list_stories(self.slug, stage="BACKLOG")
            if (not s.get("epic_id") and s.get("epic_fit", "") in ("", "new"))
            or s.get("epic_id") in ended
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
        out += self._box_alerts()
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
            cuts.cut(key_results.strip(), 1000) if key_results else row.get("key_results", "")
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
        ids = {e["id"] for e in self.phase_epics(cur["key"]) if e["status"] != "dropped"}
        cards = [
            s
            for s in self.store.list_stories(self.slug)
            if s.get("epic_id") in ids and s["stage"] != "CANCELLED"
        ]
        done = sum(1 for s in cards if s["stage"] == "DONE")
        return Progress(cur["key"], cur["name"], done, len(cards))

    def brief(self) -> str:
        """The phase (when the product has phases) and its epics as prompt material (the PM,
        the PO's proposal, split and triage)."""
        cur = self.current()
        lines: list[str] = []
        if cur is not None:
            lines += [
                f"## Product phase: {cur['name']} ({cur['key']})",
                f"- goal: {cur['goal'] or '(not written yet)'}",
                f"- exit criterion: {cur['exit_criterion'] or '(not written yet)'}",
            ]
            if cur.get("metric"):
                last = (self.readings(cur["key"]) or [None])[-1]
                lines.append(
                    f"- exit metric, the phase's main key result: {cur['metric']}"
                    + (
                        f", target {cur['target']:g} {cur.get('unit') or ''}".rstrip()
                        if cur.get("target") is not None
                        else ""
                    )
                    + (
                        f", last value {last['value']:g} ({last['at'][:10]})"
                        if last
                        else ", no value reported yet"
                    )
                )
            if cur["facts"]:
                lines.append(f"- facts the founder brought: {cur['facts']}")
            if note := self.rigor().get("note"):
                lines.append(f"- rigor of this phase: {note}")
        objectives = {
            o["id"]: o for o in self.objectives(cur["key"] if cur else None, active_only=True)
        }
        if objectives:
            lines.append("## Objectives (the founder's, with key results)")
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
            epics = self.phase_epics(status=status)
            if not epics:
                continue
            lines.append(f"## Product epics, {heading} (cards name them by id in `epic_id`)")
            for e in epics:
                extra = []
                if e["metric"]:
                    extra.append(f"metric: {e['metric']}")
                if e["objective_id"] in objectives:
                    extra.append(f"objective: {objectives[e['objective_id']]['title']}")
                if e.get("deadline"):
                    extra.append(f"deadline {e['deadline']}")
                if self.over_budget(e):
                    extra.append("OVER BUDGET: propose none of its cards until the founder decides")
                lines.append(
                    f"- {e['id']} {e['name']}: {e['goal']}"
                    + (f" ({'; '.join(extra)})" if extra else "")
                )
        return ("\n".join(lines) + "\n\n") if lines else ""

    def allocation(self) -> str:
        """The capacity rule for the sprint proposal (ADR-0068 §6; the phase may override the
        share, ADR-0069 §3), as prompt material."""
        share = self.epic_share()
        if share <= 0 and self.current() is not None:
            return (
                "## Capacity allocation\nThis phase builds no epic work: only fixes users would "
                "meet, upkeep and small improvements.\n\n"
            )
        if not self.epics(status="running"):
            return ""
        pct = round(100 * share)
        return (
            f"## Capacity allocation\nAt least {pct}% of the sprint's cards serve the epics in "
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
            elif answer.option_key == "pivot" and (answer.text or "").strip():
                self.pivot(answer.text or "")
            elif answer.option_key == "end":
                self.end_product(answer.text or "")
            return True
        if ref.startswith(CARRY_REF):
            ids = json.loads(self.store.get(f"{ref}:{msg.id}") or "[]")
            to = {"later": "later", "done": "done", "drop": "dropped"}
            for i, eid in enumerate(ids, 1):
                pick = "keep" if answer.option_key == "defaults" else answer.answers.get(f"c{i}")
                if pick in to and self.store.get_epic(eid):
                    self.set_epic_status(eid, to[pick])
            return True
        if ref.startswith(FACTS_REF):
            m = re.search(r"-?\d+(?:[.,]\d+)?", answer.text or "")
            if answer.option_key != "skip" and m:
                note = (answer.text or "")[m.end() :].strip(" .:-—")
                self.add_reading(
                    float(m.group().replace(",", ".")), note, ref.removeprefix(FACTS_REF)
                )
            return True
        if ref.startswith(BOX_REF):
            key, _, what = ref.removeprefix(BOX_REF).partition(":")
            if answer.option_key == "extend" and (
                row := next((p for p in self.phases() if p["key"] == key), None)
            ):
                if what == "budget":
                    self.store.upsert_phase(
                        self.slug, key, budget_usd=round(float(row["budget_usd"]) * 1.5, 2)
                    )
                elif row.get("deadline"):
                    from datetime import date, timedelta

                    later = date.fromisoformat(row["deadline"]) + timedelta(days=14)
                    self.store.upsert_phase(self.slug, key, deadline=later.isoformat())
            elif answer.option_key == "pivot" and (answer.text or "").strip():
                self.pivot(answer.text or "")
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
