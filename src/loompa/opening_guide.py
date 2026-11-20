"""The guided opening (ADR-0089): the product plan built with the founder, step by step.

A new factory opens with one brainstorm and nothing else. For a commercial product that
brainstorm walks the founder through the plan the factory needs before its first card, in the
order the product-planning practice uses: understand the problem before the solution (design
thinking's empathise and define, jobs to be done), name the narrow group that adopts first
(Lean Canvas, the beachhead), say why the product is different (value proposition), how it makes
money (Lean Canvas), which beliefs could sink it (Lean Startup's riskiest assumptions), the
smallest version that tests them (MVP), how each phase of the product ends (Customer
Development and Running Lean: problem/solution fit, product/market fit, growth), how the first
customers are reached and sold to, the epics that carry the MVP, and only then the stack.

The steps live here, in code: each one says what in the draft makes it done, so the panel shows
the founder where the plan stands, the host is told which step comes next, and the first OK is
refused while a required step is open. Optional steps can be left for later by the founder.
What the founder settled is written at the first OK: the company documents (only templates are
filled; a document someone already wrote gets the opening's part appended, never overwritten)
and, for a commercial product, the phase it starts in with the goals and exits the founder set.

A personal product walks a shorter path (problem, the first version, how to tell it is useful,
stack), and a product that already exists starts from what it does today instead of a stack.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from loompa.conversations import Draft, GuideStep, Kickoff, Opinion

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

# The plan's fields the host fills, in the founder's words. pt-BR label, model-facing meaning.
CANVAS: dict[str, tuple[str, str]] = {
    "problem": ("Problema", "the main problems of the people the product is for, as they live them"),
    "customer": ("Cliente", "who has those problems: the segment, described by situation, not age"),
    "alternatives": ("Como resolvem hoje", "what those people do or use today instead"),
    "early_adopters": (
        "Primeiros clientes",
        "the narrow group that feels the problem most and would try a simple, unfinished first "
        "version, and where the founder can find the first ten of them",
    ),
    "value": ("Proposta de valor", "one sentence: why this product is different and worth it"),
    "advantage": ("Vantagem difícil de copiar", "what is not easily copied or bought; may be none yet"),
    "revenue": ("Receita e preço", "who pays, how, and the first price to test"),
    "channels": ("Canais", "how the first customers hear of the product and arrive"),
    "costs": ("Custos", "what it costs to build and run, as far as the founder knows"),
    "key_metrics": ("Métricas-chave", "the few numbers that say the product is working"),
    "gtm": (
        "Como vender",
        "how the first paying customers are reached and convinced: the channel tested first, "
        "the offer, the launch steps",
    ),
    "market_size": (
        "Tamanho do mercado",
        "a count from the bottom up, with the arithmetic shown: how many of the people or "
        "groups the product serves exist where it starts and in the next places, each number "
        "from the founder or from a source a web tool returned",
    ),
    "name": ("Nome", "the product's name the founder chose, or the options still open"),
    "brand_voice": ("Voz da marca", "how the product speaks: tone, words it uses and avoids"),
    "visual": (
        "Identidade visual",
        "the visual direction: colours, type, the logo's concept; the drawing itself comes later",
    ),
}


@dataclass(frozen=True)
class Step:
    key: str
    title: str  # pt-BR, the panel's stepper
    purpose: str  # model-facing: what the step finds out and why it comes here
    optional: bool = False


STEPS: dict[str, Step] = {
    s.key: s
    for s in (
        Step(
            "portrait",
            "O produto hoje",
            "read the repository and confirm with the founder what the product does today, for "
            "whom and how it is used; the plan starts from it",
        ),
        Step(
            "problem",
            "Problema e cliente",
            "the problem before the solution: who has it, what they try to get done, how often "
            "and how much it hurts, and what they do about it today. Ask about what people did "
            "and paid in the past, not what they say they would do: opinions about the future "
            "are weak evidence",
        ),
        Step(
            "early_adopters",
            "Primeiros clientes",
            "the narrowest group that feels the problem most and would try a simple, unfinished "
            "first version, and where the founder can reach ten of them; a product for everyone "
            "reaches no one first",
            optional=True,
        ),
        Step(
            "market",
            "Tamanho do mercado",
            "how many of the people or groups the product serves exist, counted from the bottom "
            "up (where it starts, then the next places), with the arithmetic shown. Each number "
            "comes from the founder or from a source the Analyst finds on the web (consult "
            "them); never a market size nobody can trace",
            optional=True,
        ),
        Step(
            "value",
            "Proposta de valor",
            "why this product, against what people use today: one sentence of value and what is "
            "hard to copy. Competitors and alternatives with sources come from the market "
            "discovery, which you can offer here",
        ),
        Step(
            "model",
            "Modelo de negócio",
            "who pays, how and how much to test first, through which channels the first "
            "customers arrive, and the main costs",
            optional=True,
        ),
        Step(
            "risks",
            "Hipóteses de risco",
            "the beliefs that would sink the product if false (do people want it, will they "
            "pay, can it be built and reached), the riskiest first, each written as "
            "'we believe X; we will know by Y'",
            optional=True,
        ),
        Step(
            "mvp",
            "MVP",
            "the smallest version that tests the riskiest belief with real users: the features "
            "it must have, and what is deliberately left out",
        ),
        Step(
            "next",
            "O que vem a seguir",
            "what the founder wants next on top of what exists: features or fixes, and what is "
            "left for later",
        ),
        Step(
            "phases",
            "Fases e metas",
            "where the product starts and how that phase ends: its goal, an exit criterion the "
            "founder can check, the metric with a target number, and optionally a deadline and "
            "a budget. A new product starts in the MVP phase: one MVP after another, each "
            "testing the riskiest open belief with real users, since building is fast and cheap "
            "here. The later phases are validation (people pay and would be very disappointed "
            "without it, retention holds), growth (acquisition, activation, retention, revenue, "
            "referral) and maturity",
        ),
        Step(
            "success",
            "Como saber que serve",
            "how the founder will tell the first version is useful: a habit, a number, a "
            "moment that shows it works",
            optional=True,
        ),
        Step(
            "gtm",
            "Como vender",
            "how the first paying customers are reached and convinced: the first channel to "
            "test, the offer and the launch steps",
            optional=True,
        ),
        Step(
            "brand",
            "Marca",
            "the product's name (offer three, and ask the Analyst to check that a web domain "
            "and the app stores do not already hold them), how it speaks, and the visual "
            "direction (colours, type, the logo's concept). The screens' design starts from it; "
            "the logo itself is drawn later",
            optional=True,
        ),
        Step(
            "epics",
            "Épicos",
            "the outcomes that carry the first version, each an `epic` op with a name, a goal "
            "and a metric the founder can measure; every feature belongs to one",
        ),
        Step(
            "stack",
            "Stack",
            "the Architect proposes a stack and an alternative once the first version is clear; "
            "the founder picks one",
        ),
        Step(
            "viability",
            "Viabilidade",
            "whether the model closes: what running the product costs a month (the chosen "
            "stack's estimate, or what the founder knows), what building it costs if the founder "
            "knows, and the price per paying unit to test. The break-even in paying units is "
            "computed in code; compare it with the market size and say plainly when it does not "
            "close. Never invent a number: ask for the price when it is open",
        ),
    )
}


def path_for(k: Kickoff) -> list[str]:
    """The steps of this opening, in order."""
    if k.existing:
        if k.commercial:
            return [
                "portrait", "problem", "early_adopters", "market", "value", "model", "risks",
                "next", "phases", "gtm", *([] if k.brand_known else ["brand"]), "epics",
                "viability",
            ]  # fmt: skip
        return ["portrait", "problem", "next", "success"]
    if k.commercial:
        return [
            "problem", "early_adopters", "market", "value", "model", "risks", "mvp", "phases",
            "gtm", "brand", "epics", "stack", "viability",
        ]  # fmt: skip
    return ["problem", "mvp", "success", "stack"]


def _has(k: Kickoff, *keys: str) -> bool:
    return all(k.canvas.get(key, "").strip() for key in keys)


def step_done(key: str, draft: Draft) -> bool:
    k = draft.kickoff
    assert k is not None
    vision = (k.vision or draft.direction).strip()
    if key == "portrait":
        return bool(k.portrait.strip())
    if key == "problem":
        return bool(vision) and _has(k, "problem", "customer") and (
            not k.commercial or _has(k, "alternatives")
        )
    if key == "early_adopters":
        return _has(k, "early_adopters")
    if key == "value":
        return _has(k, "value")
    if key == "model":
        return _has(k, "revenue", "channels")
    if key == "risks":
        return len(k.hypotheses) >= 2
    if key in ("mvp", "next"):
        return bool(draft.items)
    if key == "phases":
        plan = k.phase_plan.get(k.phase) or {}
        return bool(k.phase) and bool(str(plan.get("exit_criterion") or "").strip()) and bool(
            str(plan.get("metric") or "").strip()
        )
    if key == "success":
        return _has(k, "key_metrics")
    if key == "gtm":
        return _has(k, "gtm")
    if key == "epics":
        return any(e.metric.strip() for e in draft.epics)
    if key == "market":
        return _has(k, "market_size")
    if key == "brand":
        return _has(k, "name", "visual")
    if key == "viability":
        # live 20/11: the founder had no price yet and the step could never close; a price
        # left for the Validation (the MVP is free, ADR-0090) is an answer too
        return break_even(k) is not None or (
            monthly_cost(k) is not None and bool(k.viability.get("price_open"))
        )
    if key == "stack":
        return k.stack() is not None
    return False


def monthly_cost(k: Kickoff) -> float | None:
    """What running the product costs a month: the founder's number, else the chosen stack's."""
    said = k.viability.get("monthly_cost_usd")
    if isinstance(said, (int, float)):
        return float(said)
    opt = k.stack()
    return opt.monthly_cost_usd if opt is not None else None


def break_even(k: Kickoff) -> int | None:
    """Paying units that cover the monthly cost at the price to test, computed here so the
    plan never carries a model's arithmetic. None while the cost or the price is unknown."""
    cost, price = monthly_cost(k), k.viability.get("price_usd")
    if cost is None or not isinstance(price, (int, float)) or price <= 0:
        return None
    return max(1, math.ceil(cost / price)) if cost > 0 else 0


# what each step's check reads, so the host is told what is still missing (live 20/11: the
# customer was in the reply but not in `canvas`, and the host kept asking about the problem)
STEP_FIELDS: dict[str, tuple[str, ...]] = {
    "problem": ("vision", "problem", "customer", "alternatives"),
    "early_adopters": ("early_adopters",),
    "value": ("value",),
    "model": ("revenue", "channels"),
    "success": ("key_metrics",),
    "gtm": ("gtm",),
    "market": ("market_size",),
    "brand": ("name", "visual"),
}


def missing_fields(key: str, draft: Draft) -> list[str]:
    """The fields the step's check still lacks, as the host names them in its JSON."""
    k = draft.kickoff
    assert k is not None
    out = []
    for f in STEP_FIELDS.get(key, ()):
        if f == "vision":
            if not (k.vision or draft.direction).strip():
                out.append("`vision`")
        elif f == "alternatives" and not k.commercial:
            continue
        elif not k.canvas.get(f, "").strip():
            out.append(f"`canvas.{f}`")
    if key == "risks" and len(k.hypotheses) < 2:
        out.append("`hypotheses` (at least two)")
    if key == "phases":
        plan = k.phase_plan.get(k.phase) or {}
        if not k.phase:
            out.append("`phase`")
        out += [f"`phases.<phase>.{f}`" for f in ("exit_criterion", "metric") if not plan.get(f)]
    if key in ("mvp", "next") and not draft.items:
        out.append("ideas (`add` ops)")
    if key == "epics" and not any(e.metric.strip() for e in draft.epics):
        out.append("an `epic` op with a metric")
    if key == "viability":
        if monthly_cost(k) is None:
            out.append("`viability.monthly_cost_usd`")
        if not isinstance(k.viability.get("price_usd"), (int, float)) and not k.viability.get(
            "price_open"
        ):
            out.append(
                "`viability.price_usd` (or `viability.price_open: true` when the founder "
                "leaves the price for the Validation)"
            )
    return out


def refresh(draft: Draft) -> None:
    """Derive the steps from the draft; the first open one is current. An opening saved with a
    phase folded since (ADR-0090) carries its phase and goals over to the phase that took it."""
    k = draft.kickoff
    if k is None:
        return
    from loompa.lifecycle import FOLDED_PHASES

    for old, new in FOLDED_PHASES.items():
        if k.phase == old:
            k.phase = new
        if old in k.phase_plan:
            moved = k.phase_plan.pop(old)
            k.phase_plan[new] = {**moved, **k.phase_plan.get(new, {})}
    steps, current = [], False
    for key in path_for(k):
        s = STEPS[key]
        done = step_done(key, draft)
        skipped = not done and s.optional and key in k.skipped
        is_current = not current and not done and not skipped
        current = current or is_current
        steps.append(
            GuideStep(
                key=key,
                title=s.title,
                done=done,
                skipped=skipped,
                optional=s.optional,
                current=is_current,
            )
        )
    k.steps = steps


def skip(draft: Draft, key: str) -> str:
    """The founder leaves an optional step for later (or takes it back). Returns the change."""
    k = draft.kickoff
    if k is None or key not in path_for(k):
        raise ValueError("essa etapa não faz parte desta abertura")
    step = STEPS[key]
    if not step.optional:
        raise ValueError(f"a etapa “{step.title}” é necessária para abrir a fábrica")
    if key in k.skipped:
        k.skipped.remove(key)
        refresh(draft)
        return f"etapa “{step.title}” volta para a conversa"
    k.skipped.append(key)
    refresh(draft)
    return f"etapa “{step.title}” fica para depois"


# ------------------------------------------------------------------ what the host reads


def render_guide(draft: Draft) -> str:
    """The roadmap as the host reads it: each step's state and the next one's purpose (the
    plan's fields themselves are in the draft, `render_plan`)."""
    k = draft.kickoff
    if k is None:
        return ""
    refresh(draft)
    lines = [
        "## Opening roadmap (state checked in code; work through it in order)",
        "In the reply, name a step by its title in «», never by its key: the key is code. "
        "The product's phases are only MVP, Validação, Crescimento and Maturidade; a word earlier "
        "in the conversation that names another phase is out of date.",
    ]
    nxt = None
    for s in k.steps:
        state = (
            "done" if s.done else "left for later by the founder" if s.skipped
            else "NEXT" if s.current else "open"
        )  # fmt: skip
        tag = " (optional)" if s.optional else ""
        lines.append(f"- [{state}] {s.key} «{s.title}»{tag}: {STEPS[s.key].purpose}")
        if s.current:
            nxt = s
    if nxt is None:
        lines.append(
            "Every step is done or left for later: summarise the plan in a few bullets and tell "
            "the founder the first OK is next. Set `ready`."
        )
    else:
        lacking = missing_fields(nxt.key, draft)
        lines.append(
            f"Work on `{nxt.key}` now."
            + (
                f" It is done once these are filled: {', '.join(lacking)}. When the founder "
                "already said what one holds, record it now instead of asking again."
                if lacking
                else ""
            )
            + " A step that is done can still be revised when the founder brings something new."
        )
    if k.discovered:
        lines.append(
            "The market discovery already ran in this opening: the Analyst's opinion is in the "
            "conversation, and its competitors are saved with the plan."
        )
    return "\n".join(lines) + "\n"


def render_plan(k: Kickoff) -> list[str]:
    """The plan's fields as every model reading the draft sees them (English labels)."""
    lines = [f"- {key}: {k.canvas[key]}" for key in CANVAS if k.canvas.get(key, "").strip()]
    if lines:
        lines.insert(0, "Plan settled with the founder:")
    if k.hypotheses:
        lines.append("Hypotheses: " + " | ".join(k.hypotheses))
    if k.phase:
        lines.append(f"Starting phase: {k.phase}")
    for key, plan in k.phase_plan.items():
        said = ", ".join(f"{f}={v}" for f, v in plan.items() if str(v).strip())
        if said:
            lines.append(f"Phase {key}: {said}")
    if k.skipped:
        lines.append("Steps left for later by the founder: " + ", ".join(k.skipped))
    if k.viability or monthly_cost(k) is not None:
        v, cost, even = k.viability, monthly_cost(k), break_even(k)
        lines.append(
            "Viability: "
            + ", ".join(
                part
                for part in (
                    f"monthly cost US$ {cost:g}" if cost is not None else "",
                    f"build cost US$ {v['build_cost_usd']:g}" if "build_cost_usd" in v else "",
                    f"price US$ {v['price_usd']:g} {v.get('price_unit', '')}".strip()
                    if "price_usd" in v
                    else "",
                    f"break-even (computed): {even} paying units" if even is not None else "",
                )
                if part
            )
        )
    return lines


# ------------------------------------------------------------------ the host's answer


PHASE_FIELDS = ("goal", "exit_criterion", "metric", "unit", "target", "deadline", "budget_usd")


CANVAS_CHARS = 2400


def read_answer(k: Kickoff, extra: dict[str, Any], phases: tuple[str, ...]) -> None:
    """Merge the plan fields of one host turn into the kickoff. A field the answer leaves out
    or sends empty keeps what it had: the host repeats only what it knows."""
    from loompa.agents.conversation import founder_text

    canvas = extra.get("canvas")
    if isinstance(canvas, dict):
        for key, value in canvas.items():
            if key in CANVAS and str(value or "").strip():
                # live 20/11: 600 cut the alternatives mid-list in business.md; the plan keeps
                # the founder's words, the cap only stops a runaway answer
                k.canvas[key] = founder_text(str(value).strip(), CANVAS_CHARS)
    hyps = extra.get("hypotheses")
    if isinstance(hyps, list):
        clean = [founder_text(str(h).strip(), 600) for h in hyps if str(h or "").strip()]
        if clean:
            k.hypotheses = clean[:8]
    from loompa.lifecycle import FOLDED_PHASES

    phase = str(extra.get("phase") or "").strip().lower()
    phase = FOLDED_PHASES.get(phase, phase)  # a model that still says "discovery" (ADR-0090)
    if phase in phases:
        k.phase = phase
    plans = extra.get("phases")
    if isinstance(plans, dict):
        for key, plan in plans.items():
            key = str(key).strip().lower()
            key = FOLDED_PHASES.get(key, key)
            if key not in phases or not isinstance(plan, dict):
                continue
            mine = k.phase_plan.setdefault(key, {})
            for field in PHASE_FIELDS:
                value = plan.get(field)
                if value is None or str(value).strip() == "":
                    continue
                if field in ("target", "budget_usd"):
                    try:
                        mine[field] = float(str(value).replace(",", "."))
                    except ValueError:
                        continue
                elif field == "deadline":
                    text = str(value).strip()[:10]
                    try:
                        date.fromisoformat(text)
                    except ValueError:
                        continue
                    mine[field] = text
                else:
                    mine[field] = founder_text(str(value).strip(), 400)
    viab = extra.get("viability")
    if isinstance(viab, dict):
        for field in ("monthly_cost_usd", "build_cost_usd", "price_usd"):
            value = viab.get(field)
            if value is None or str(value).strip() == "":
                continue
            try:
                number = float(str(value).replace(",", "."))
            except ValueError:
                continue
            if number >= 0:
                k.viability[field] = number
                if field == "price_usd":
                    k.viability.pop("price_open", None)
        if viab.get("price_open") is True and "price_usd" not in k.viability:
            k.viability["price_open"] = True
        for field in ("price_unit", "note"):
            if str(viab.get(field) or "").strip():
                k.viability[field] = founder_text(str(viab[field]).strip(), 200)
    skips = extra.get("skip")
    if isinstance(skips, list):
        path = path_for(k)
        for key in skips:
            key = str(key).strip()
            if key in path and STEPS[key].optional and key not in k.skipped:
                k.skipped.append(key)


# ------------------------------------------------------------------ the first OK


def _lines(text: str) -> str:
    """One value as Markdown bullets: kept as the founder said it, a line each."""
    parts = [p.strip(" -•*") for p in text.splitlines() if p.strip(" -•*")]
    return "\n".join(f"- {p}" for p in parts) or "-"


def documents(k: Kickoff, vision: str) -> dict[str, str]:
    """The company documents the opening fills, pt-BR, from what the founder settled."""
    c = k.canvas
    stamp = f"\n_Do brainstorm de abertura, {date.today().strftime('%d/%m/%Y')}._\n"
    docs: dict[str, str] = {}
    canvas_keys = (
        ("Problema", "problem"),
        ("Segmento de clientes", "customer"),
        ("Primeiros clientes", "early_adopters"),
        ("Como resolvem hoje", "alternatives"),
        ("Proposta de valor", "value"),
        ("Canais", "channels"),
        ("Receita", "revenue"),
        ("Custos", "costs"),
        ("Métricas-chave", "key_metrics"),
        ("Vantagem injusta", "advantage"),
    )
    if any(c.get(key) for _, key in canvas_keys) or c.get("market_size") or k.viability:
        body = [f"## {title}\n{_lines(c[key])}" for title, key in canvas_keys if c.get(key)]
        if c.get("market_size"):
            body.append(f"## Tamanho do mercado\n{_lines(c['market_size'])}")
        if viability := viability_text(k):
            body.append(f"## Viabilidade\n{viability}")
        docs["business"] = "# Modelo de negócio\n\n" + "\n\n".join(body) + "\n" + stamp
    brand = [
        f"## {title}\n{_lines(c[key])}"
        for title, key in (("Nome", "name"), ("Voz", "brand_voice"), ("Identidade visual", "visual"))
        if c.get(key)
    ]
    if brand:
        docs["brand"] = "# Marca\n\n" + "\n\n".join(brand) + "\n" + stamp
    who = [
        f"## {title}\n{_lines(c[key])}"
        for title, key in (
            ("Quem é", "customer"),
            ("O problema", "problem"),
            ("O que usa hoje", "alternatives"),
            ("Quem adota primeiro", "early_adopters"),
        )
        if c.get(key)
    ]
    if who:
        docs["customer"] = "# Cliente ideal\n\n" + "\n\n".join(who) + "\n" + stamp
    if c.get("value"):
        docs["positioning"] = (
            "# Posicionamento\n\n"
            + c["value"].strip()
            + ("\n\nVisão: " + vision.strip() if vision.strip() else "")
            + (f"\n\nDifícil de copiar: {c['advantage'].strip()}" if c.get("advantage") else "")
            + "\n"
            + stamp
        )
    if c.get("revenue"):
        docs["pricing"] = "# Preço\n\n" + _lines(c["revenue"]) + "\n" + stamp
    if k.hypotheses:
        docs["hypotheses"] = (
            "# Hipóteses\n\n" + "\n".join(f"- {h}" for h in k.hypotheses) + "\n" + stamp
        )
    if k.competitors.strip():
        docs["competitors"] = (
            "# Concorrentes e alternativas\n\n" + k.competitors.strip() + "\n" + stamp
        )
    sell = [
        f"## {title}\n{_lines(c[key])}"
        for title, key in (("Canais", "channels"), ("Como vender", "gtm"))
        if c.get(key)
    ]
    if sell:
        docs["marketing"] = "# Plano de marketing e aquisição\n\n" + "\n\n".join(sell) + "\n" + stamp
    return docs


def _usd(value: float) -> str:
    return f"US$ {value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def viability_text(k: Kickoff) -> str:
    """The viability as the founder reads it (pt-BR), with the break-even computed here."""
    v, cost, even = k.viability, monthly_cost(k), break_even(k)
    lines = []
    if cost is not None:
        lines.append(f"- Custo para manter no ar: {_usd(cost)} por mês")
    if "build_cost_usd" in v:
        lines.append(f"- Custo para construir: {_usd(v['build_cost_usd'])}")
    if "price_usd" in v:
        unit = f" {v['price_unit']}" if v.get("price_unit") else ""
        lines.append(f"- Preço a testar: {_usd(v['price_usd'])}{unit}")
    elif v.get("price_open"):
        lines.append("- Preço a testar: em aberto, definido na Validação")
    if even is not None:
        lines.append(f"- Ponto de equilíbrio: {even} pagante(s) cobrem o custo mensal")
    if v.get("note"):
        lines.append(f"- {v['note']}")
    return "\n".join(lines)


def write_documents(
    ctx: EngineContext, k: Kickoff, vision: str, consults: Sequence[Opinion] = ()
) -> list[str]:
    """Fill the company documents at the second OK. A template is replaced; a document someone
    already wrote (the founder, or a saved discovery) keeps its text and gets the opening's
    part appended under its own heading. An opening whose discovery ran before its competitors
    were kept in the plan takes them from the Analyst's opinion in `consults`."""
    from loompa.agents.brainstorm import opinion_text
    from loompa.company import BY_KIND, company_dir, ensure_templates, filled
    from loompa.discovery import COMPETITORS_QUESTION, opinion_body

    if not k.competitors.strip():
        found = [o for o in consults if o.question == COMPETITORS_QUESTION[:600] and not o.failed]
        if found:
            k.competitors = opinion_body(opinion_text(found[-1]))

    loompa = ctx.factory.paths.loompa
    ensure_templates(loompa)
    folder = company_dir(loompa)
    written = []
    for kind, text in documents(k, vision).items():
        path = folder / BY_KIND[kind].file
        current = filled(loompa, kind)
        if current:
            body = text.split("\n", 2)[-1]  # without the document's own title
            path.write_text(
                current.rstrip() + "\n\n## Do brainstorm de abertura\n\n" + body,
                encoding="utf-8",
            )
        else:
            path.write_text(text, encoding="utf-8")
        written.append(BY_KIND[kind].file)  # read whole by the roles (company.py), not indexed
    if written:
        ctx.emit("kickoff.documents", files=written)
    return written


def apply_phases(ctx: EngineContext, k: Kickoff) -> list[str]:
    """A commercial product starts in the phase the founder named, with the goals and exits
    they set. A field the phase refuses (a deadline after the product proved itself) is left
    out and said, never the whole opening."""
    from loompa.factory_kind import profile
    from loompa.lifecycle import Lifecycle

    phases = profile(ctx.config).phases
    if not phases:
        return []
    lc = Lifecycle(ctx)
    lc.phases()
    notes = []
    if k.phase in phases:
        current = lc.current()
        if not current or current["key"] != k.phase:
            lc.move_to(k.phase, note="fase de partida decidida no brainstorm de abertura")
    for key, plan in k.phase_plan.items():
        if key not in phases:
            continue
        fields = {f: plan[f] for f in PHASE_FIELDS if f in plan}
        try:
            lc.set_phase(key, **fields)
        except ValueError as exc:
            fields.pop("deadline", None)
            fields.pop("budget_usd", None)
            lc.set_phase(key, **fields)
            notes.append(str(exc))
    return notes
