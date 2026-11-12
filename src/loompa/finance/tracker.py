"""Finance Loompa (CFO): exact USD accounting per call, story and day; budget alerts."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from loompa.comms import FounderMessage, MessageKind, Option
from loompa.config.schema import BudgetConfig, LoompaConfig
from loompa.store import Store

_COST_SOURCE: ContextVar[str] = ContextVar("loompa_cost_source", default="")


# The source of a call made to judge a story rather than to build it: an Architect's diagnosis,
# a cost opinion, a Wonka reading (ADR-0074 §6). The story's cost, never its cap.
REVIEW_SOURCE = "review"


def get_cost_source() -> str:
    return _COST_SOURCE.get()


@contextmanager
def cost_source_scope(source: str):
    token = _COST_SOURCE.set(source)
    try:
        yield
    finally:
        _COST_SOURCE.reset(token)


# The meeting or brainstorm a call was made for: the founder watches what the conversation costs
# while it runs, whichever agent (PO, PM, a consulted role) spends it.
_CONVERSATION: ContextVar[str] = ContextVar("loompa_cost_conversation", default="")


@contextmanager
def conversation_scope(conversation_id: str):
    token = _CONVERSATION.set(conversation_id)
    try:
        yield
    finally:
        _CONVERSATION.reset(token)


def current_conversation() -> str:
    """The meeting or brainstorm the running call belongs to, or "" outside one."""
    return _CONVERSATION.get()


# The panel's live channel of calls that belong to no story and no conversation: a Wonka session
# at a sprint's close streams to `wonka:<sprint>` (plan, Wonka flow §4).
_LIVE: ContextVar[str] = ContextVar("loompa_live_channel", default="")


@contextmanager
def live_scope(channel: str):
    token = _LIVE.set(channel)
    try:
        yield
    finally:
        _LIVE.reset(token)


def current_live_channel() -> str:
    return _LIVE.get()


# Days, weeks and months start at the founder's midnight (the machine's time zone), written in UTC
# like every `created_at`. At UTC midnight the week turned on Sunday at 21:00 in São Paulo, and
# the Sunday-night meeting of tamagotchi SP-023 read "US$ 0,02 this week" with SP-022's US$ 1.60
# spent that weekend (finding 57).
# Each midnight takes the offset of its own date: today's offset moved to last Monday put the week's
# start at 01:00 on the Monday after a summer-time change (25/10/2026, the test of finding 57).
def _local_midnight(now: datetime | None = None) -> datetime:
    return _midnight_of((now or datetime.now().astimezone()).date())


def _midnight_of(day: date) -> datetime:
    """00:00 of `day` in the machine's time zone, with that date's own offset."""
    return datetime(day.year, day.month, day.day).astimezone()


def today_start_iso() -> str:
    return _local_midnight().astimezone(UTC).isoformat()


def month_start_iso() -> str:
    return _midnight_of(_local_midnight().date().replace(day=1)).astimezone(UTC).isoformat()


def week_start_iso() -> str:
    """Monday 00:00 of the current week: the founder reads a week as Monday to Sunday."""
    day = _local_midnight().date()
    return _midnight_of(day - timedelta(days=day.weekday())).astimezone(UTC).isoformat()


def period_start_iso(period: str) -> str:
    return month_start_iso() if period == "monthly" else week_start_iso()


ESCALATION_SHARE = 0.4  # of the latest sprint's cost, before the escalations earn a tip

PERIOD_LABEL = {"weekly": "semana", "monthly": "mês"}


def period_label(period: str) -> str:
    return PERIOD_LABEL.get(period, PERIOD_LABEL["weekly"])


@dataclass
class UsageRecord:
    agent: str
    role: str
    provider: str
    model: str
    tier: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    duration_ms: int = 0
    story_id: str | None = None
    cost_usd: float = 0.0
    reported_cost: float | None = None  # what the provider billed, when it says (OpenRouter)
    served_by: str = ""  # the provider behind a router that ran the call
    finish_reason: str = ""
    span_id: str = ""  # the call's span in the story's trace
    cost_source: str = ""  # reported | table | estimate | unmetered
    source: str = ""  # stories | meetings | outside_story | pictures | tools | hosting
    cache_loss: str = ""  # JSON: US$ of prompt the cache should have served, by cause (router)
    list_cost_usd: float = 0.0  # a flat plan's call at the list price (plan 25.8)
    allowance_usd: float | None = None  # what the call took from the plan's allowance
    plan_cost_usd: float = 0.0  # that, as a share of the plan's price (an estimate)
    # ADR-0088: the plan ("<provider>:<plan>"), its name, monthly pool and price at the call
    plan: str = ""
    plan_label: str = ""
    plan_pool_usd: float = 0.0
    plan_price_usd: float = 0.0


@dataclass
class BudgetStatus:
    """Where the factory stands inside the current budget period."""

    period: str  # weekly | monthly
    period_cost_usd: float
    today_cost_usd: float
    cap_usd: float
    fraction: float
    warn: bool
    over: bool  # the cap is spent, whatever the factory does about it
    exhausted: bool  # ...and the answer is to stop dispatching
    downgrade: bool  # ...and the answer is to put every role on free models

    @property
    def remaining_usd(self) -> float:
        return max(0.0, self.cap_usd - self.period_cost_usd)

    @property
    def period_label(self) -> str:
        return period_label(self.period)


# Below this, what tools read is noise next to the prompts themselves.
TOOL_TOKENS_WORTH_A_NOTE = 20_000


class CostTracker:
    def __init__(self, store: Store, config: LoompaConfig, factory: str):
        self.store = store
        self.config = config
        self.factory = factory
        try:  # plan calls from before ADR-0088 get the plan their provider is on now
            from loompa.finance.split import backfill

            backfill(store, config)
        except Exception:  # noqa: BLE001 - an old database never keeps the factory from opening
            pass

    @property
    def _warned_key(self) -> str:
        """One alert per budget period: a new week (or month) starts a new key."""
        now = _local_midnight()
        if self.config.budget.period == "monthly":
            return f"finance:warned:{now:%Y-%m}"
        monday = now - timedelta(days=now.weekday())
        return f"finance:warned:{monday:%Y-W%V}"

    # ----------------------------------------------------------------- pricing
    def cost_of(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int = 0,
        provider: str = "",
    ) -> float:
        price = self.config.pricing.get(model)
        if price is None and provider:
            # plan 9.2: a maker's own price from models.dev when the table has no row for it
            from loompa.llm.modelsdev import price as card_price

            price = card_price(self.config, provider, model)
        price = price or self.config.price_for(model)
        billable_input = max(0, input_tokens - cached_tokens)
        return round(
            (
                billable_input * price.input
                + cached_tokens * price.cached_input
                + output_tokens * price.output
            )
            / 1_000_000,
            6,
        )

    def list_cost(self, rec: UsageRecord) -> float:
        """A flat plan's call at the list price of the same model on OpenRouter (the plan's own
        id mapped back through `byok_models`), or at the plan's own id when it has no pair."""
        from loompa.llm.modelsdev import byok_table

        back = {own: or_id for or_id, own in byok_table(self.config, rec.provider).items()}
        model = back.get(rec.model, rec.model)
        return self.cost_of(model, rec.input_tokens, rec.output_tokens, rec.cached_tokens)

    def record(self, rec: UsageRecord) -> float:
        """Meter one call. The provider's own bill wins over the price table: OpenRouter's
        catalogue shows one of the providers that serve a model, and the one that served the
        call may charge 20x less or more. The table stays for providers that do not say."""
        if not rec.source:
            if rec.tier == "hosting" or rec.role == "hosting":
                rec.source = "hosting"
            elif rec.tier.startswith("tool") or rec.role == "tool":
                rec.source = "tools"
            elif rec.tier.startswith("image:"):
                rec.source = "pictures"
            elif scoped := get_cost_source():
                rec.source = scoped
            elif rec.story_id:
                rec.source = "stories"
            else:
                rec.source = "outside_story"

        plan = self.config.providers.get(rec.provider)
        if plan is not None and plan.subscription:
            # paid by the month: only what the answer says was charged (0 inside the plan; the
            # balance once Extra Usage takes over), the list price kept as the saving
            rec.list_cost_usd = round(rec.list_cost_usd or self.list_cost(rec), 6)
            rec.cost_usd = round(rec.reported_cost or 0.0, 6)
            rec.cost_source = "subscription"
            # the allowance the answer reports, else the list price it is counted at
            rec.allowance_usd = round(
                rec.allowance_usd if rec.allowance_usd is not None else rec.list_cost_usd, 6
            )
            from loompa.finance.plans import plan_share
            from loompa.finance.split import plan_facts

            rec.plan_cost_usd = plan_share(plan, rec.model, rec.allowance_usd)
            rec.plan, rec.plan_label, rec.plan_pool_usd, rec.plan_price_usd = plan_facts(
                rec.provider, plan
            )
        elif rec.reported_cost is not None:
            rec.cost_usd, rec.cost_source = round(rec.reported_cost, 6), "reported"
        elif rec.cost_source == "estimate":
            rec.cost_usd = round(rec.cost_usd, 6)
        elif rec.cost_source == "unmetered":
            rec.cost_usd = 0.0
        else:
            rec.cost_usd = self.cost_of(
                rec.model, rec.input_tokens, rec.output_tokens, rec.cached_tokens, rec.provider
            )
            rec.cost_source = "table"
        self.store.record_usage(
            factory=self.factory,
            story_id=rec.story_id,
            agent=rec.agent,
            role=rec.role,
            provider=rec.provider,
            model=rec.model,
            tier=rec.tier,
            input_tokens=rec.input_tokens,
            output_tokens=rec.output_tokens,
            cached_tokens=rec.cached_tokens,
            cost_usd=rec.cost_usd,
            duration_ms=rec.duration_ms,
            served_by=rec.served_by,
            finish_reason=rec.finish_reason,
            cost_source=rec.cost_source,
            span_id=rec.span_id,
            source=rec.source,
            conversation_id=_CONVERSATION.get(),
            cache_loss=rec.cache_loss,
            list_cost_usd=rec.list_cost_usd,
            allowance_usd=rec.allowance_usd or 0.0,
            plan_cost_usd=rec.plan_cost_usd,
            plan=rec.plan,
            plan_label=rec.plan_label,
            plan_pool_usd=rec.plan_pool_usd,
            plan_price_usd=rec.plan_price_usd,
        )
        if rec.story_id:
            story = self.store.get_story(rec.story_id)
            if story:
                self.store.update_story(
                    rec.story_id, cost_usd=round(story["cost_usd"] + rec.cost_usd, 6)
                )
        return rec.cost_usd

    # ------------------------------------------------------------------ budget
    def status(self, budget: BudgetConfig | None = None) -> BudgetStatus:
        b = budget or self.config.budget
        spent = float(
            self.store.usage_totals(self.factory, since_iso=period_start_iso(b.period))["cost_usd"]
        )
        today = float(
            self.store.usage_totals(self.factory, since_iso=today_start_iso())["cost_usd"]
        )
        fraction = (spent / b.cap_usd) if b.cap_usd else 0.0
        over = fraction >= 1.0
        return BudgetStatus(
            period=b.period,
            period_cost_usd=round(spent, 4),
            today_cost_usd=round(today, 4),
            cap_usd=b.cap_usd,
            fraction=round(fraction, 4),
            warn=fraction >= b.warn_at_fraction,
            over=over,
            exhausted=over and b.on_exceed == "pause",
            downgrade=over and b.on_exceed == "tier3",
        )

    def maybe_alert(self) -> FounderMessage | None:
        """Emit one executive alert per period when the warn threshold is crossed."""
        st = self.status()
        if not st.warn or self.store.get(self._warned_key):
            return None
        self.store.set(self._warned_key, "1")
        pct = int(st.fraction * 100)
        label = st.period_label
        this = "esta" if label == "semana" else "este"
        next_one = "a próxima semana" if label == "semana" else "o próximo mês"
        pauses = self.config.budget.on_exceed == "pause"
        bump = (5.0, 10.0) if st.period == "weekly" else (10.0, 30.0)
        msg = FounderMessage(
            factory=self.factory,
            kind=MessageKind.FINANCE,
            sender="Finance Loompa",
            title=f"{pct}% do orçamento de IA d{this} {label} usado",
            context=(
                f"US$ {st.period_cost_usd:.2f} de US$ {st.cap_usd:.2f}.\n\n"
                f"O consumo de IA está acima do ritmo previsto para {this} {label}. "
                + (
                    "A esteira será pausada automaticamente ao atingir o teto."
                    if pauses
                    else "Ao atingir o teto, todos os Loompas passam a usar só modelos gratuitos."
                )
            ).strip(),
            impact=(
                f"Sem ação, novas entregas podem ficar aguardando até {next_one}. "
                if pauses
                else "Sem ação, as entregas continuam, porém com modelos mais simples."
            ).strip(),
            options=[
                Option(
                    key="keep",
                    label="Manter o teto"
                    + (" (pausar ao atingir)" if pauses else " (modelos gratuitos ao atingir)"),
                    recommended=True,
                ),
                Option(key="raise_10", label=f"Aumentar o teto em US$ {bump[0]:.0f}"),
                Option(key="raise_30", label=f"Aumentar o teto em US$ {bump[1]:.0f}"),
            ],
        )
        self.store.put_message(msg)
        self.check_trends()
        return msg

    def check_trends(self) -> list[FounderMessage]:
        """Warn when an origin category grows past its recent average, at most once per period (ADR-0054 §5)."""
        origins = self.by_origin()
        messages = []
        now = datetime.now(UTC)
        period_key = f"{now:%Y-%m}" if self.config.budget.period == "monthly" else f"{now:%Y-W%V}"

        for row in origins:
            key = row["key"]
            spent = row["cost_usd"]
            trend_str = str(row["trend"])
            if trend_str.startswith("+") and spent >= 0.50:
                try:
                    pct = int(trend_str.strip("+%"))
                except ValueError:
                    pct = 0
                if pct >= 50:
                    warn_key = f"finance:trend_warned:{key}:{period_key}"
                    if not self.store.get(warn_key):
                        self.store.set(warn_key, "1")
                        label = row["label"]
                        msg = FounderMessage(
                            factory=self.factory,
                            kind=MessageKind.FINANCE,
                            sender="Finance Loompa",
                            title=f"Gastos com {label} crescendo acima da média",
                            context=(
                                f"A categoria '{label}' consumiu US$ {spent:.2f} neste período ({trend_str} em relação ao período anterior).\n\n"
                                "O Finance Loompa acompanha essa tendência para evitar surpresas no orçamento."
                            ),
                            impact="Sem ação, esta categoria pode consumir uma fatia maior do orçamento do que o previsto.",
                            options=[
                                Option(key="ok", label="Entendido, continuar acompanhando", recommended=True),
                            ],
                        )
                        self.store.put_message(msg)
                        messages.append(msg)
        return messages

    def by_origin(self, since_iso: str | None = None) -> list[dict[str, Any]]:
        """Spend grouped by origin for the period, with shares, trends and story breakdown (ADR-0054 §6)."""
        from loompa.store import ORIGIN_LABELS, classify_origin

        since = since_iso or period_start_iso(self.config.budget.period)
        now = datetime.now(UTC)
        try:
            since_dt = datetime.fromisoformat(since)
        except Exception:
            since_dt = now - timedelta(days=7)
        period_days = 30 if self.config.budget.period == "monthly" else 7
        prev_since = (since_dt - timedelta(days=period_days)).isoformat()
        prev_until = since_dt.isoformat()

        current_rows = self.store.usage_window(self.factory, since, now.isoformat())
        prev_rows = self.store.usage_window(self.factory, prev_since, prev_until)

        total_spent = sum(float(r["cost_usd"] or 0) for r in current_rows) or 0.0

        current_groups: dict[str, list[dict[str, Any]]] = {k: [] for k in ORIGIN_LABELS}
        prev_spent: dict[str, float] = {k: 0.0 for k in ORIGIN_LABELS}

        for r in current_rows:
            orig = classify_origin(r)
            current_groups.setdefault(orig, []).append(r)

        for r in prev_rows:
            orig = classify_origin(r)
            prev_spent[orig] = prev_spent.get(orig, 0.0) + float(r["cost_usd"] or 0)

        out = []
        for key, label in ORIGIN_LABELS.items():
            items = current_groups.get(key, [])
            spent = round(sum(float(r["cost_usd"] or 0) for r in items), 6)
            calls = len(items)
            unmetered = sum(1 for r in items if r.get("cost_source") == "unmetered")
            prev = prev_spent.get(key, 0.0)

            if prev <= 0 and spent > 0:
                trend = "+100%" if prev_rows else "novo"
            elif prev > 0:
                diff_pct = round(((spent - prev) / prev) * 100)
                trend = f"+{diff_pct}%" if diff_pct > 0 else f"{diff_pct}%" if diff_pct < 0 else "0%"
            else:
                trend = "estável"

            row_data: dict[str, Any] = {
                "key": key,
                "label": label,
                "cost_usd": spent,
                "share": round(spent / total_spent, 4) if total_spent > 0 else 0.0,
                "calls": calls,
                "trend": trend,
                "unmetered_calls": unmetered,
            }

            if key == "stories":
                stories_map: dict[str, dict[str, Any]] = {}
                for r in items:
                    sid = r.get("story_id") or ""
                    if not sid:
                        continue
                    if sid not in stories_map:
                        st_row = self.store.get_story(sid) or {}
                        stories_map[sid] = {
                            "story_id": sid,
                            "title": st_row.get("title", ""),
                            "cost_usd": 0.0,
                            "calls": 0,
                        }
                    stories_map[sid]["cost_usd"] = round(
                        stories_map[sid]["cost_usd"] + float(r.get("cost_usd") or 0), 6
                    )
                    stories_map[sid]["calls"] += 1
                row_data["stories"] = sorted(
                    stories_map.values(), key=lambda s: -s["cost_usd"]
                )

            out.append(row_data)

        return out

    # ----------------------------------------------------------------- reports
    def daily_report(self) -> dict[str, Any]:
        since = today_start_iso()
        totals = self.store.usage_totals(self.factory, since_iso=since)
        return {
            "date": datetime.now(UTC).date().isoformat(),
            "totals": totals,
            "by_role": self.store.usage_by("role", self.factory, since),
            "by_model": self.store.usage_by("model", self.factory, since),
            "by_story": self.store.usage_by("story_id", self.factory, since),
            "by_origin": self.by_origin(since),
            "budget": self.status().__dict__,
        }

    def executive_daily_summary(self) -> str:
        r = self.daily_report()
        t = r["totals"]
        st = r["budget"]
        label = period_label(st["period"])
        lines = [
            f"Gasto de hoje: US$ {t['cost_usd']:.2f} em {t['calls']} consultas de IA.",
            f"Acumulado {'da' if label == 'semana' else 'do'} {label}: US$ {st['period_cost_usd']:.2f} "
            f"de US$ {st['cap_usd']:.2f} ({int(st['fraction'] * 100)}%).",
        ]
        if r["by_story"]:
            top = [
                f"{row['key'] or 'geral'} (US$ {row['cost_usd']:.2f})" for row in r["by_story"][:3]
            ]
            lines.append("Entregas que mais consumiram: " + ", ".join(top) + ".")
        return "\n".join(lines)

    def suggestions(self) -> list[str]:
        """Cheap heuristics the Finance Loompa surfaces in the daily Kaizen summary."""
        out = []
        by_role = self.store.usage_by(
            "role", self.factory, period_start_iso(self.config.budget.period)
        )
        total = sum(r["cost_usd"] for r in by_role) or 0.0
        for row in by_role:
            if total and row["cost_usd"] / total > 0.5 and row["key"] in ("worker", "inspector"):
                out.append(
                    f"O papel '{row['key']}' concentra {int(row['cost_usd'] / total * 100)}% do custo: revisar tamanho dos prompts e leituras de arquivo."
                )
            if (
                row["input_tokens"]
                and row["output_tokens"]
                and row["input_tokens"] / max(1, row["output_tokens"]) > 25
            ):
                out.append(
                    f"'{row['key']}' lê muito mais do que escreve (razão {int(row['input_tokens'] / max(1, row['output_tokens']))}:1): paginar leituras e usar busca exata antes de abrir arquivos."
                )
        tools = self.store.tool_output_by(self.factory, period_start_iso(self.config.budget.period))
        fed = sum(int(r["tokens"] or 0) for r in tools)
        if tools and fed >= TOOL_TOKENS_WORTH_A_NOTE:
            top = tools[0]
            share = int(int(top["tokens"]) / fed * 100)
            out.append(
                f"'{top['agent']}' trouxe ~{int(top['tokens']) // 1000} mil tokens para o contexto com "
                f"'{top['tool']}' ({top['calls']} chamadas, {share}% do que as ferramentas leram): "
                "ler trechos em vez de arquivos inteiros e buscar antes de abrir."
            )
        tip = self.escalation_tip()
        if tip:
            out.append(tip)
        return out

    def escalation_tip(self) -> str:
        """Escalations of the latest sprint that cost a large share of it and left no lesson in
        the constitution. Tier 1 alone is not an escalation: the Master and the Architect run on
        it by role, and counting them told the founder (tamagotchi, 03/10) that escalations were
        60% of the cost when there had been none for two sprints and both earlier ones already
        had their lesson recorded."""
        since = self._sprint_start() or period_start_iso(self.config.budget.period)
        total = float(self.store.usage_totals(self.factory, since_iso=since)["cost_usd"])
        rows = self.store.escalated_cost(self.factory, since)
        spent = sum(float(r["cost_usd"] or 0) for r in rows)
        if not total or spent / total <= ESCALATION_SHARE:
            return ""
        learned = self.store.story_ids_with_event(self.factory, "constitution.lesson")
        open_ = [r["story_id"] for r in rows if r["story_id"] not in learned]
        if not open_:
            return ""
        return (
            f"Subidas para o modelo mais forte custaram {int(spent / total * 100)}% do último "
            f"sprint ({', '.join(open_[:3])}) e a lição delas ainda não está na Constituição: "
            "vale registrá-la para que não se repita."
        )

    def _sprint_start(self) -> str:
        started = [
            s["started_at"] for s in self.store.list_sprints(self.factory) if s.get("started_at")
        ]
        return max(started) if started else ""
