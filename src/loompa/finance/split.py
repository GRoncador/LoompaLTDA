"""What a story, a sprint or a period cost by the way it was paid (ADR-0088): per call through an
API, apart from each flat monthly plan. A plan call costs nothing per call; what it spends is a
share of the plan's monthly quota, and that share of the plan's price is its cost (an estimate:
the plan is paid by the month). The list price beside it says what the same calls would have
cost through an API.

Every call carries the plan, its pool and its price as they were when it was made
(`usage.plan*`), so a story's share of the month stays what it was after the config changes."""

from __future__ import annotations

from typing import Any

from loompa.config.schema import LoompaConfig, PlanConfig, ProviderConfig


def plan_key(provider: str, plan: str) -> str:
    return f"{provider}:{plan}"


def plan_label(provider: str, cfg: ProviderConfig | None, plan: str) -> str:
    """The plan's name for the founder: its own label, else the provider's (without the
    "(assinatura)" it carries in the settings) and the plan's name."""
    got = cfg.plans.get(plan) if cfg else None
    if got and got.label:
        return got.label
    base = (cfg.label if cfg and cfg.label else provider).split(" (")[0]
    return f"{base} {plan.replace('_', ' ').title()}".strip()


def plan_facts(provider: str, cfg: ProviderConfig) -> tuple[str, str, float, float]:
    """(key, label, monthly pool, price) of the plan `cfg` is on now."""
    from loompa.finance.plans import plan_of, pool_of

    plan: PlanConfig | None = plan_of(cfg)
    if plan is None:
        return "", "", 0.0, 0.0
    return (
        plan_key(provider, cfg.subscription),
        plan_label(provider, cfg, cfg.subscription),
        pool_of(plan),
        plan.price_usd,
    )


def backfill(store: Any, config: LoompaConfig) -> None:
    """The plan calls recorded before ADR-0088 get the plan their provider is on now."""
    for name, cfg in config.providers.items():
        key, label, pool, price = plan_facts(name, cfg)
        if key:
            store.fill_plan_columns(name, key, label, pool, price)


def split(rows: list[dict[str, Any]], config: LoompaConfig | None = None) -> dict[str, Any]:
    """The rows (one per call, or `Store.cost_split_rows` groups with `calls`) by how they were
    paid. `api_usd` is what the calls through an API cost; each plan says how much of its monthly
    quota the calls took (`quota_fraction`), that share of its price (`plan_cost_usd`), what they
    would have cost through an API (`list_cost_usd`) and what the plan charged past its quota
    (`extra_usd`, Extra Usage). `paid_usd` is the money spent per call, API and extra."""
    api_usd, api_calls = 0.0, 0
    plans: dict[str, dict[str, Any]] = {}
    for r in rows:
        calls = int(r.get("calls") or 1)
        cost = float(r.get("cost_usd") or 0)
        if r.get("cost_source") != "subscription":
            api_usd += cost
            api_calls += calls
            continue
        provider = str(r.get("provider") or "")
        key, label = str(r.get("plan") or ""), str(r.get("plan_label") or "")
        pool, price = float(r.get("plan_pool_usd") or 0), float(r.get("plan_price_usd") or 0)
        if (not key or not pool) and config is not None:  # a call from before ADR-0088
            now = plan_facts(provider, config.providers.get(provider) or ProviderConfig())
            key, label = key or now[0], label or now[1]
            pool, price = pool or now[2], price or now[3]
        key = key or plan_key(provider, "")
        p = plans.setdefault(
            key,
            {
                "key": key,
                "provider": provider,
                "label": label or provider,
                "calls": 0,
                "quota_fraction": 0.0,
                "allowance_usd": 0.0,
                "pool_usd": pool,
                "price_usd": price,
                "plan_cost_usd": 0.0,
                "list_cost_usd": 0.0,
                "extra_usd": 0.0,
            },
        )
        allowance = float(r.get("allowance_usd") or 0)
        share = allowance / pool if pool else 0.0
        p["calls"] += calls
        p["allowance_usd"] += allowance
        p["quota_fraction"] += share
        # the quota share at the call's price; the recorded share of the price only when the
        # pool is unknown: calls before 08/11 recorded it over the model's own limit, MiMo Pro
        # four times too high (finance/plans.py)
        p["plan_cost_usd"] += share * price if pool else float(r.get("plan_cost_usd") or 0)
        p["list_cost_usd"] += float(r.get("list_cost_usd") or 0)
        p["extra_usd"] += cost
        # the newest pool and price name the plan; the share above kept each call's own
        p["pool_usd"], p["price_usd"] = pool or p["pool_usd"], price or p["price_usd"]
    out_plans = []
    for p in sorted(plans.values(), key=lambda p: -p["quota_fraction"]):
        for k in ("quota_fraction", "allowance_usd", "plan_cost_usd", "list_cost_usd", "extra_usd"):
            p[k] = round(p[k], 6)
        out_plans.append(p)
    extra = sum(p["extra_usd"] for p in out_plans)
    return {
        "api_usd": round(api_usd, 6),
        "api_calls": api_calls,
        "paid_usd": round(api_usd + extra, 6),
        "plan_cost_usd": round(sum(p["plan_cost_usd"] for p in out_plans), 6),
        "list_cost_usd": round(api_usd + sum(p["list_cost_usd"] for p in out_plans), 6),
        "plans": out_plans,
    }


def by_story(
    store: Any, factory: str, config: LoompaConfig | None = None, story_id: str | None = None
) -> dict[str, dict[str, Any]]:
    """`split` of every story's calls, by story id."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in store.cost_split_rows(factory, story_id=story_id):
        groups.setdefault(r["story_id"], []).append(r)
    return {sid: split(rows, config) for sid, rows in groups.items()}


def merge(splits: list[dict[str, Any]]) -> dict[str, Any]:
    """Several `split`s as one (a sprint's stories)."""
    rows: list[dict[str, Any]] = []
    for s in splits:
        if s.get("api_calls") or s.get("api_usd"):
            rows.append({"calls": s["api_calls"], "cost_usd": s["api_usd"]})
        for p in s.get("plans") or []:
            pool = p["pool_usd"]
            rows.append(
                {
                    "cost_source": "subscription",
                    "provider": p["provider"],
                    "plan": p["key"],
                    "plan_label": p["label"],
                    "calls": p["calls"],
                    "cost_usd": p["extra_usd"],
                    # the quota share each story kept, at the pool it is read against
                    "allowance_usd": p["quota_fraction"] * pool if pool else p["allowance_usd"],
                    "plan_pool_usd": pool,
                    "plan_price_usd": p["price_usd"],
                    "plan_cost_usd": p["plan_cost_usd"],
                    "list_cost_usd": p["list_cost_usd"],
                }
            )
    return split(rows)


def founder_text(s: dict[str, Any]) -> str:
    """One line for the founder, pt-BR: the API spend, then each plan's share of its month."""
    parts = []
    if s.get("api_usd") or not s.get("plans"):
        parts.append(f"US$ {s.get('api_usd', 0):.2f} via API")
    for p in s.get("plans") or []:
        inside = [f"via API custaria US$ {p['list_cost_usd']:.2f}"]
        if p["price_usd"]:
            inside.insert(0, f"≈ US$ {p['plan_cost_usd']:.2f} dos US$ {p['price_usd']:.0f}/mês")
        parts.append(
            f"{pct(p['quota_fraction'])} da cota mensal do {p['label']} ({'; '.join(inside)})"
            + (f", mais US$ {p['extra_usd']:.2f} cobrados além da cota" if p["extra_usd"] else "")
        )
    from loompa.comms.executive import pt_money

    return pt_money(" · ".join(parts))


def pct(fraction: float) -> str:
    """A share of a month's quota, pt-BR: "1,2%", "<0,1%" for a sliver."""
    v = 100 * fraction
    if 0 < v < 0.1:
        return "<0,1%"
    return f"{v:.1f}%".replace(".", ",")
