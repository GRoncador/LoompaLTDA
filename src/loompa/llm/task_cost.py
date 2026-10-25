"""What a model costs per task here, not per million tokens (ADR-0066).

A price per million tokens hides how many tokens a model spends: one at US$ 0.18/M that writes
twice as much costs more than one at US$ 0.20/M. The ranking orders by US$ per task, in three
grades of trust:

* **real** (●): what the model's own calls cost here, over every factory of the hub in the last
  30 days (a moving window): US$ per delivered Worker task in engineering (failures, retries and
  loops included), US$ per call in strategy and routine (their judged steps are too few to price
  a model on: 6 plans in a month of the hub). Needs `MIN_TASKS` tasks or `MIN_CALLS` calls.
* **probed** (≈): its price at the factory's mix, times the cluster's tokens per task, times its
  verbosity on the fixed probe over the verbosity of the models the hub ran (`verbosity`).
* **rough** (~): the same without a probe, as if it wrote like the hub's models. It is the natural
  conversion from US$ per million that lets a factory with no data rank at all; it orders only the
  pre-ranking that picks what to probe, and never puts a model in tier 2.

The general cluster prices by the engineering unit (a Worker task), the work that weighs most.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from loompa.config.schema import CLUSTER_ROLES

MIN_TASKS = 15  # delivered Worker tasks before what they cost prices a model
MIN_CALLS = 100  # calls in a per-call cluster before what they cost prices a model
UNIT_ROLES = {"engineering": ("worker",)}  # clusters priced per delivered task; the rest per call
# Tokens per unit when the hub has too few of its own, measured over the hub on 2026-10-25
# (tamagotchi and contas, 30 days): 906 delivered Worker tasks, 636M tokens; 7,988 strategy
# calls, 150M tokens; 317 routine calls, 2.4M tokens.
DEFAULT_TOKENS = {"engineering": 702_000, "strategy": 18_800, "routine": 7_600}
UNIT_LABEL = {"engineering": "tarefa", "strategy": "chamada", "routine": "chamada"}


def unit_cluster(profile: str) -> str:
    return "engineering" if profile == "general" else profile


@dataclass
class Unit:
    """One model's record in one cluster's unit: cost and how many units it was spread over."""

    cost_usd: float = 0.0
    tokens: int = 0
    units: float = 0.0  # delivered tasks, or calls

    def enough(self, cluster: str) -> bool:
        return self.units >= (MIN_TASKS if cluster in UNIT_ROLES else MIN_CALLS)

    @property
    def per_unit(self) -> float | None:
        return self.cost_usd / self.units if self.units and self.cost_usd > 0 else None


@dataclass
class Stats:
    tokens: dict[str, float]  # cluster -> tokens per unit (hub, else DEFAULT_TOKENS)
    source: dict[str, str]  # cluster -> "hub" | "default"
    real: dict[str, dict[str, Unit]]  # cluster -> OpenRouter id -> record
    mix: dict[str, float]  # model id -> its share of the hub's tokens (the verbosity reference)


def stats(scores: list[Any]) -> Stats:
    """From house scores (`finance.house`, hub or factory): tokens per unit per cluster and each
    model's record in each cluster's unit."""
    of = {role: cluster for cluster, roles in CLUSTER_ROLES.items() for role in roles}
    real: dict[str, dict[str, Unit]] = {c: {} for c in CLUSTER_ROLES}
    total: dict[str, Unit] = {c: Unit() for c in CLUSTER_ROLES}
    share: dict[str, float] = {}
    for s in scores:
        cluster = of.get(s.role)
        if cluster is None or not s.tokens:
            continue
        share[s.model] = share.get(s.model, 0.0) + s.tokens
        per_task = cluster in UNIT_ROLES
        if per_task and s.role not in UNIT_ROLES[cluster]:
            continue  # the Inspector's and UX's calls have no delivered unit of their own
        units = s.done if per_task else s.calls
        u = real[cluster].setdefault(s.model, Unit())
        for rec in (u, total[cluster]):
            rec.cost_usd += s.cost_usd
            rec.tokens += s.tokens
            rec.units += units
    tokens, source = {}, {}
    for cluster, t in total.items():
        hub = t.enough(cluster) and t.units
        tokens[cluster] = t.tokens / t.units if hub else float(DEFAULT_TOKENS[cluster])
        source[cluster] = "hub" if hub else "default"
    all_tokens = sum(share.values()) or 1.0
    return Stats(tokens, source, real, {m: v / all_tokens for m, v in share.items()})


def hub_stats(days: int = 30) -> Stats:
    from loompa.finance.house import hub_house_scores

    try:
        return stats(hub_house_scores(days))
    except Exception:  # noqa: BLE001 - no hub: the defaults price every cluster
        return stats([])


def reference_verbosity(st: Stats, probes: dict[str, dict[str, Any]], aa_of: Any) -> float | None:
    """The probe tokens of the hub's own models, weighted by their share of the hub's tokens:
    what 'writes like the models we ran' means. None until one of them is probed."""
    num = den = 0.0
    for model, w in st.mix.items():
        aid = aa_of(model)
        p = probes.get(aid) if aid else None
        if p and p.get("tokens"):
            num += w * float(p["tokens"])
            den += w
    return num / den if den else None


@dataclass
class TaskCost:
    usd: float
    basis: str  # "real" | "probed" | "rough"
    units: float = 0.0  # real: the tasks or calls it was measured on
    verbosity: float | None = None  # probe tokens over the reference
    capped: bool = False  # the probe hit its output limit: verbosity is at least this
    rough_usd: float | None = None  # the rough conversion, kept to measure the probe's error


def per_unit(
    cluster: str,
    price_1m: float | None,
    st: Stats,
    *,
    real: Unit | None = None,
    probe: dict[str, Any] | None = None,
    ref: float | None = None,
) -> TaskCost | None:
    """One model's US$ per unit in one cluster: real when measured enough, else probed, else
    rough. `price_1m`: its price per million at the factory's mix (observed or estimated)."""
    verb = None
    if probe and probe.get("tokens") and ref:
        verb = round(float(probe["tokens"]) / ref, 2)
    capped = bool(probe and probe.get("capped"))
    rough = price_1m * st.tokens[cluster] / 1_000_000 if price_1m else None
    if real is not None and real.enough(cluster) and real.per_unit:
        return TaskCost(round(real.per_unit, 4), "real", round(real.units, 1), verb, capped, rough)
    if rough is None:
        return None
    if verb is not None:
        return TaskCost(round(rough * verb, 4), "probed", 0.0, verb, capped, rough)
    return TaskCost(round(rough, 4), "rough", rough_usd=rough)


def ceiling_per_unit(ceiling_1m: float, cluster: str, st: Stats) -> float:
    """The tier-1 ceiling in the cluster's unit: the per-million ceiling the founder set, through
    the same conversion as a rough price (so with no data both orders agree)."""
    return round(ceiling_1m * st.tokens[cluster] / 1_000_000, 4)
