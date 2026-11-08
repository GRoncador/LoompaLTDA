"""The trial slot (ADR-0066): a promising model earns real data here, on the founder's go-ahead.

A model the factory never ran is ranked on the API estimate, with a wide range. It may lead tier 2
on that estimate alone, and nothing would ever measure it: models only get calls in the slots
the founder sets. The trial slot closes that loop, the usual way to learn without risking much:
the most promising tier-2 model whose cost is still mostly an estimate (the best value at the low
end of its range, so a wide range is a reason to look) gets the tier-2 calls of one story in ten
that is not COMPLEX, ahead of the slot's own models, which stay behind it as the reserve.

* Proposed in the inbox, one trial at a time; nothing changes before the founder approves.
* It ends when its budget is spent or its estimate is mostly measured; the founder is told the
  result, and the ranking carries it from then on.
* "Agora não" means not now (Founder, 27/10): that model rests DECLINE_REST_DAYS, and no other
  trial is proposed for PROPOSAL_REST_DAYS after any answer, so the inbox does not get a new one
  at every engine start (SP-031: three in one afternoon, each right after the last "Agora não").
* A model the factory measured as clearly worse in a role (the house record's flag) is not
  proposed: GLM-5.3-Flash was offered for Rotina while it finished 49% of the Worker's tasks.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from loompa.llm import task_cost

KEY = "trial:"  # kv: `trial:<message id>` holds the slot that message proposes
DECLINED = KEY + "declined"  # kv: model -> when the founder said "not now" (ISO); a list before 27/10
ANSWERED_AT = KEY + "answered_at"  # kv: when the founder last answered a proposal (ISO)
DECLINE_REST_DAYS = 30
PROPOSAL_REST_DAYS = 7
BUDGET_USD = 1.0
EVERY = 10  # one story in ten per cluster; 5 with three clusters put a trial in almost half
WIDE = 0.2  # a range wider than this (relative) is still worth measuring
DONE_WEIGHT = 0.5  # the trial ends once the factory's share of the estimate reaches this
SENDER = "Ops Loompa"
CLUSTER_ORDER = {"engineering": 3, "general": 3, "strategy": 2, "routine": 1}
CLUSTER_LABEL = {
    "engineering": "Engenharia",
    "strategy": "Estratégia",
    "routine": "Rotina",
    "general": "Geral",
}


def _usd(v: float, digits: int = 2) -> str:
    return f"US$ {v:.{digits}f}".replace(".", ",")


def candidate(
    result: dict[str, Any],
    config: Any,
    declined: set[str],
    shares: dict[str, float] | None = None,
    target_cluster: str | None = None,
) -> dict[str, Any] | None:
    """The tier-2 pick worth a trial, from `aa_rank.suggest`: still mostly an estimate with a wide
    range, not in any slot, with an OpenRouter route, best at the low end of its range against
    its tier's leader, times its cluster's share of the factory's work (`shares`, `work_mix`):
    the trial is there to save where the money goes."""
    from loompa.llm.aa_rank import slot_efforts

    in_use = set(slot_efforts(config))
    split = config.models.clusters_enabled
    best = None
    for prof in result.get("profiles") or []:
        if target_cluster:
            if prof["profile"] != target_cluster:
                continue
        elif (prof["profile"] == "general") == split:
            continue  # the clusters the factory runs: the three, or the single one
        cluster = prof["profile"]
        # values per call and per task differ by orders of magnitude: each pick is measured
        # against its own tier's leader, and the work that weighs more wins a tie
        lead = max((x.get("task_value") or 0 for x in prof["tier2"]), default=0) or 1.0
        for pick in prof["tier2"]:
            oid = pick.get("openrouter_id")
            if not oid or oid in in_use or oid in declined or not pick.get("task_low"):
                continue
            if any(isinstance(h, dict) and h.get("flagged") for h in (pick.get("house") or {}).values()):
                continue  # measured here as clearly worse in a role: no trial to learn more
            if pick.get("task_weight", 0) >= DONE_WEIGHT:
                continue
            usd, low = pick["task_usd"], pick["task_low"]
            if (usd - low) / usd < WIDE:
                continue
            share = (shares or {}).get(cluster, 1.0) if cluster != "general" else 1.0
            hope = (pick["score"] / low / lead * share, CLUSTER_ORDER.get(cluster, 0))
            if best is None or hope > best["hope"]:
                best = {**pick, "cluster": cluster, "hope": hope}
    return best


def _days_since(iso: str) -> float:
    try:
        return (datetime.now(UTC) - datetime.fromisoformat(iso)).total_seconds() / 86_400
    except (TypeError, ValueError):
        return 1e9


def _declined(ctx: Any) -> dict[str, str]:
    """Model -> when it was declined. A list from before 27/10 counts as declined today."""
    try:
        raw = json.loads(ctx.store.get(DECLINED) or "{}")
    except ValueError:
        return {}
    if isinstance(raw, list):
        return {m: datetime.now(UTC).isoformat() for m in raw}
    return {str(k): str(v) for k, v in raw.items()}


def propose(ctx: Any, result: dict[str, Any] | None = None) -> Any:
    """At engine start: put the trial of the most promising unmeasured model in the inbox. None
    when a trial runs, one already waits for an answer, or nothing is worth it."""
    from loompa.comms import FounderMessage, MessageKind, Option
    from loompa.llm import aa_rank

    if ctx.config.models.trial is not None:
        return None
    for old in ctx.store.list_messages(ctx.slug, status="pending"):
        if ctx.store.get(KEY + old.id) is not None:
            return None
    answered = ctx.store.get(ANSWERED_AT)
    if answered and _days_since(answered) < PROPOSAL_REST_DAYS:
        return None  # one proposal a week at most, whatever the answer was
    if result is None:
        result = aa_rank.suggest(ctx.config, hub=True)
    declined = {m for m, at in _declined(ctx).items() if _days_since(at) < DECLINE_REST_DAYS}
    shares = aa_rank.work_mix(ctx.store, ctx.slug, ctx.config) or aa_rank.DEFAULT_MIX
    pick = candidate(result, ctx.config, declined, shares)
    if pick is None:
        return None
    unit = task_cost.UNIT_LABEL[task_cost.unit_cluster(pick["cluster"])]
    area = CLUSTER_LABEL.get(pick["cluster"], pick["cluster"])
    slot = {
        "cluster": pick["cluster"],
        "model": pick["openrouter_id"],
        "name": pick["name"],
        "reasoning_effort": pick.get("effort") or "",
        "every": EVERY,
        "budget_usd": BUDGET_USD,
    }
    msg = ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender=SENDER,
            title=f"Testar {pick['name'][:40]} na fábrica",
            context=(
                f"{pick['name']} parece o melhor custo-benefício do tier 2 em {area}, mas o "
                "custo dele aqui ainda é só estimativa:\n"
                f"• nota {pick['score']:.0f}; custo estimado {_usd(pick['task_usd'], 4)} por "
                f"{unit} (entre {_usd(pick['task_low'], 4)} e {_usd(pick['task_high'], 4)})\n"
                f"• proposta: 1 de cada {EVERY} histórias não complexas usa ele no tier 2 "
                f"de {area}, com os modelos atuais logo atrás como reserva\n"
                f"• até {_usd(BUDGET_USD)}; para sozinho quando o custo dele estiver medido"
            ),
            impact="Com o teste, o ranking passa a usar o custo real dele, e não só a estimativa. "
            "Nada muda nas vagas antes da sua resposta.",
            options=[
                Option(key="trial", label="Testar", recommended=True),
                Option(key="later", label="Agora não"),
            ],
            allow_free_text=False,
            settings_tab="models",
        )
    )
    ctx.store.set(KEY + msg.id, json.dumps(slot))
    ctx.emit("models.trial_proposed", model=slot["model"], cluster=slot["cluster"])
    return msg


def on_answer(ctx: Any, msg: Any, answer: Any) -> bool:
    """The founder's answer to a trial proposal; True when it was one."""
    from loompa.config.schema import TrialSlot

    raw = ctx.store.get(KEY + msg.id)
    if raw is None:
        return False
    slot = json.loads(raw)
    now = datetime.now(UTC).isoformat()
    ctx.store.set(ANSWERED_AT, now)
    if answer.option_key != "trial":
        declined = _declined(ctx) | {slot["model"]: now}
        ctx.store.set(DECLINED, json.dumps(declined, sort_keys=True))
        ctx.emit("models.trial_declined", model=slot["model"])
        return True
    slot["started_at"] = datetime.now(UTC).isoformat()
    ctx.config.models.trial = TrialSlot(**slot)
    ctx.factory.save()
    ctx.emit("models.trial_started", model=slot["model"], cluster=slot["cluster"])
    return True


def review(ctx: Any, result: dict[str, Any] | None = None) -> bool:
    """At engine start: end trials whose budget is spent or whose estimate is mostly measured,
    and tell the founder what it found. True when any ended."""
    from loompa.comms import FounderMessage, MessageKind
    from loompa.llm import aa_rank

    trials_map = dict(getattr(ctx.config.models, "trials", {}) or {})
    if ctx.config.models.trial and ctx.config.models.trial.cluster not in trials_map:
        trials_map[ctx.config.models.trial.cluster] = ctx.config.models.trial

    if not trials_map:
        return False

    ended_any = False
    for cluster, t in list(trials_map.items()):
        spent = ctx.store.model_cost_since(ctx.slug, t.model, t.started_at)
        if result is None or not result.get("fresh"):
            result = aa_rank.suggest(
                ctx.config, hub=True, unit_stats=task_cost.hub_stats(fresh=True, save=False)
            )
            result["fresh"] = True
        pick = next(
            (
                x
                for p in result.get("profiles") or []
                if p["profile"] == t.cluster
                for tier in ("tier1", "tier2")
                for x in p[tier]
                if x.get("openrouter_id") == t.model
            ),
            None,
        )
        measured = pick is not None and pick.get("task_weight", 0) >= DONE_WEIGHT
        if spent < t.budget_usd and not measured:
            continue

        if hasattr(ctx.config.models, "trials") and cluster in ctx.config.models.trials:
            del ctx.config.models.trials[cluster]
        if ctx.config.models.trial and ctx.config.models.trial.model == t.model:
            ctx.config.models.trial = None
        ctx.factory.save()
        ended_any = True
        unit = task_cost.UNIT_LABEL[task_cost.unit_cluster(t.cluster)]
        if pick is not None:
            found = (
                f"Custo por {unit} agora: {_usd(pick['task_usd'], 4)} (entre "
                f"{_usd(pick['task_low'], 4)} e {_usd(pick['task_high'], 4)}); nota {pick['score']:.0f}."
            )
        else:
            found = "Com o que mediu, ele saiu dos primeiros do ranking."
        ctx.inbox(
            FounderMessage(
                factory=ctx.slug,
                kind=MessageKind.INFO,
                sender=SENDER,
                title=f"Teste de {(t.name or t.model)[:40]} ({CLUSTER_LABEL.get(t.cluster, t.cluster)}) terminou",
                context=f"Gasto no teste: {_usd(spent)}. {found}",
                impact="Ele voltou para fora das vagas. Veja a aba Benchmark e ponha-o numa vaga "
                "se valer a pena.",
                allow_free_text=False,
                settings_tab="models",
            )
        )
        ctx.emit("models.trial_ended", model=t.model, cluster=t.cluster, spent=round(spent, 4), measured=measured)

    return ended_any


def at_start(ctx: Any) -> None:
    """Engine start: review a running trial, else propose one (one ranking for both)."""
    from loompa.llm import aa_rank

    result = aa_rank.suggest(ctx.config, hub=True)
    if not review(ctx, result):
        propose(ctx, result)


def _cluster_status(
    ctx: Any,
    cluster: str,
    result: dict[str, Any],
    shares: dict[str, float],
    declined: set[str],
) -> dict[str, Any]:
    trials_map = getattr(ctx.config.models, "trials", {}) or {}
    t = trials_map.get(cluster)
    if t is None and ctx.config.models.trial and ctx.config.models.trial.cluster == cluster:
        t = ctx.config.models.trial
    if t is not None:
        spent = ctx.store.model_cost_since(ctx.slug, t.model, t.started_at)
        return {
            "running": True,
            **t.model_dump(),
            "spent_usd": round(spent, 4),
            "cluster": cluster,
            "cluster_label": CLUSTER_LABEL.get(cluster, cluster),
        }
    pick = candidate(result, ctx.config, declined, shares, target_cluster=cluster)
    if pick is None:
        return {"running": False, "cluster": cluster, "candidate": None}
    return {
        "running": False,
        "cluster": cluster,
        "candidate": {
            k: pick.get(k)
            for k in ("name", "openrouter_id", "effort", "score", "task_usd", "task_low",
                      "task_high", "cluster")
        }
        | {
            "cluster_label": CLUSTER_LABEL.get(pick["cluster"], pick["cluster"]),
            "unit": task_cost.UNIT_LABEL[task_cost.unit_cluster(pick["cluster"])],
        },
        "every": EVERY,
        "budget_usd": BUDGET_USD,
    }


def status(ctx: Any, cluster: str | None = None) -> dict[str, Any]:
    """What the Models screen shows: running trial(s) or candidates per cluster."""
    from loompa.llm import aa_rank

    result = aa_rank.suggest(ctx.config, hub=True)
    shares = aa_rank.work_mix(ctx.store, ctx.slug, ctx.config) or aa_rank.DEFAULT_MIX
    declined = set(json.loads(ctx.store.get(DECLINED) or "[]"))

    if cluster:
        return _cluster_status(ctx, cluster, result, shares, declined)

    clusters = (
        ["strategy", "engineering", "routine"]
        if ctx.config.models.clusters_enabled
        else ["general"]
    )
    by_cluster = {c: _cluster_status(ctx, c, result, shares, declined) for c in clusters}

    # default top-level status for backwards compatibility:
    running_trial = next((t for t in by_cluster.values() if t.get("running")), None)
    if running_trial:
        return {**running_trial, "trials": by_cluster}

    first_cand = next((t for t in by_cluster.values() if t.get("candidate")), None)
    if first_cand:
        return {**first_cand, "trials": by_cluster}

    return {"running": False, "candidate": None, "trials": by_cluster}


def configure(
    ctx: Any,
    *,
    cluster: str | None = None,
    start: bool = False,
    every: Any = None,
    budget_usd: Any = None,
) -> None:
    """The founder's settings: start the candidate as the trial, or change the running one."""
    from loompa.config.schema import TrialSlot

    target_cluster = cluster
    trials_map = getattr(ctx.config.models, "trials", {}) or {}

    if not target_cluster:
        if ctx.config.models.trial:
            target_cluster = ctx.config.models.trial.cluster
        else:
            cand = status(ctx).get("candidate")
            target_cluster = cand.get("cluster") if cand else "engineering"

    t = trials_map.get(target_cluster)
    if t is None and ctx.config.models.trial and ctx.config.models.trial.cluster == target_cluster:
        t = ctx.config.models.trial

    if start and t is None:
        try:
            st = status(ctx, cluster=target_cluster) if target_cluster else status(ctx)
        except TypeError:
            st = status(ctx)
        info = st.get("candidate")
        if not info and "trials" in st:
            info = (st["trials"].get(target_cluster) or {}).get("candidate")
        if not info:
            raise ValueError(f"nenhum modelo vale um teste agora em {CLUSTER_LABEL.get(target_cluster, target_cluster)}")
        t = TrialSlot(
            cluster=info["cluster"],
            model=info["openrouter_id"],
            name=info["name"],
            reasoning_effort=info.get("effort") or "",
            every=EVERY,
            budget_usd=BUDGET_USD,
            started_at=datetime.now(UTC).isoformat(),
        )
        for old in ctx.store.list_messages(ctx.slug, status="pending"):
            if ctx.store.get(KEY + old.id) is not None:
                ctx.store.withdraw_message(old.id)
        ctx.emit("models.trial_started", model=t.model, cluster=t.cluster)

    if t is None:
        raise ValueError("não há teste em andamento")
    if every is not None:
        if int(every) < 2:
            raise ValueError("o teste precisa ser de 1 a cada 2 histórias ou mais")
        t.every = int(every)
    if budget_usd is not None:
        if float(budget_usd) <= 0:
            raise ValueError("o limite do teste precisa ser maior que zero")
        t.budget_usd = float(budget_usd)

    if not hasattr(ctx.config.models, "trials") or ctx.config.models.trials is None:
        ctx.config.models.trials = {}
    ctx.config.models.trials[target_cluster] = t
    ctx.config.models.trial = t
    ctx.factory.save()


def stop(ctx: Any, cluster: str | None = None) -> None:
    """End the trial now: the founder's call, so no note follows."""
    trials_map = getattr(ctx.config.models, "trials", {}) or {}
    target_cluster = cluster
    if not target_cluster and ctx.config.models.trial:
        target_cluster = ctx.config.models.trial.cluster

    t = trials_map.get(target_cluster) if target_cluster else ctx.config.models.trial
    if t is None:
        return
    spent = ctx.store.model_cost_since(ctx.slug, t.model, t.started_at)
    if target_cluster and target_cluster in trials_map:
        del ctx.config.models.trials[target_cluster]
    if ctx.config.models.trial and ctx.config.models.trial.model == t.model:
        ctx.config.models.trial = None
    ctx.factory.save()
    ctx.emit("models.trial_ended", model=t.model, cluster=t.cluster, spent=round(spent, 4), by="founder")

