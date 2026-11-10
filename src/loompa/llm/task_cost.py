"""What a model costs per task here, learned little by little (ADR-0066, revised 25/10).

A price per million tokens hides how many tokens a model spends. Every model gets an estimate in
the cluster's unit (a delivered Worker task in engineering and general, a call in strategy and
routine) that starts from the API and moves toward what the factory measured as data comes in:

* **The prior (the API):** the model's list prices at the factory's mix of uncached input, cached
  input and output, times the cluster's tokens per call, times the cluster's **correction factor**:
  how far the real cost of the measured models sat from that same estimate, as a geometric mean.
  On 25/10 the strategy cluster's real calls cost ~1.6x the estimate for every model alike. One
  factor took the error from ~40% to 9% when each model was left out of its own factor. Engineering
  multiplies by the hub's calls per delivered task.
* **The evidence (the factory):** the model's own cost per call over the hub's last 30 days, and in
  engineering its own calls per delivered task (loops and retries show there).
* **The blend:** a weighted mean in log space; the evidence weighs `n / (n + K)` (K calls, or K
  tasks for calls per task). No cliff at 100 calls, so a price no longer jumps from one week to the
  next. The relative error starts at the cluster's measured error (left-one-out) and shrinks as
  `sqrt(K / (n + K))`.

A verbosity probe (three short questions per model) was tried and removed: on 25/10 it raised the error from
38% to 57% over the five measured models. A task's cost is set by how many turns it takes over a
cached context, and three short questions do not see that.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from loompa.config.schema import CLUSTER_ROLES

K_CALLS = 50  # the model's own calls weigh as much as the API estimate at 50 calls
K_TASKS = 10  # its own calls per delivered task weigh as much as the hub's at 10 tasks
K_QUALITY = 20  # its done rate weighs half against the AA score at 20 judged steps
MIN_CALIBRATION = 100  # priced calls before a model helps set its cluster's correction factor
DEFAULT_ERROR = 0.4  # relative error of a prior before two models calibrate the cluster
UNIT_ROLES = {"engineering": ("worker",)}  # clusters priced per delivered task; the rest per call
QUALITY_ROLES = {"engineering": ("worker",), "strategy": ("architect", "analyst")}
# Tokens per call and calls per task when the hub has none, measured on 2026-10-25 (tamagotchi
# and contas, 30 days)
DEFAULT_TOKENS = {"engineering": 31_600, "strategy": 18_800, "routine": 7_600}
DEFAULT_CALLS_PER_TASK = 22.2  # 20,150 Worker calls over 906 delivered tasks
UNIT_LABEL = {"engineering": "tarefa", "strategy": "chamada", "routine": "chamada"}
CLUSTERS = tuple(DEFAULT_TOKENS)


def unit_cluster(profile: str) -> str:
    return "engineering" if profile == "general" else profile


@dataclass
class Record:
    """One model's calls in one cluster (hub, 30 days)."""

    cost_usd: float = 0.0
    tokens: int = 0
    priced: int = 0  # calls with a known cost
    unit_calls: int = 0  # calls of the unit role (the Worker's, in engineering)
    done: float = 0.0  # delivered tasks
    steps: float = 0.0  # judged steps of the cluster's quality roles
    steps_done: float = 0.0
    # the unit role's tasks the model started (first tries): calls and delivered share
    first_calls: float = 0.0
    first_done: float = 0.0

    @property
    def per_call(self) -> float | None:
        return self.cost_usd / self.priced if self.priced and self.cost_usd > 0 else None


@dataclass
class Stats:
    tokens: dict[str, float]  # cluster -> tokens per call (hub, else DEFAULT_TOKENS)
    calls_per_task: float
    source: dict[str, str]  # cluster -> "hub" | "default"
    real: dict[str, dict[str, Record]]  # cluster -> OpenRouter id -> record
    done_rate: dict[str, float | None] = field(default_factory=dict)  # cluster -> hub done rate
    # the hub's calls per delivered task on first tries only: scales a model's own first-try
    # number back to the hub's level, retries included
    first_cpt: float | None = None


def stats(scores: list[Any]) -> Stats:
    """From house scores (`finance.house`, hub or factory)."""
    of = {role: cluster for cluster, roles in CLUSTER_ROLES.items() for role in roles}
    real: dict[str, dict[str, Record]] = {c: {} for c in CLUSTER_ROLES}
    total: dict[str, Record] = {c: Record() for c in CLUSTER_ROLES}
    for s in scores:
        cluster = of.get(s.role)
        if cluster is None:
            continue
        rec = real[cluster].setdefault(s.model, Record())
        for r in (rec, total[cluster]):
            r.cost_usd += s.cost_usd
            r.tokens += s.tokens
            r.priced += getattr(s, "priced", 0)
            if s.role in UNIT_ROLES.get(cluster, ()):
                r.unit_calls += s.calls
                r.done += s.done
                r.first_calls += getattr(s, "first_calls", 0.0)
                r.first_done += getattr(s, "first_done", 0.0)
            if s.role in QUALITY_ROLES.get(cluster, ()):
                r.steps += s.tasks
                r.steps_done += s.done
    tokens, source = {}, {}
    for c in CLUSTERS:
        t = total[c]
        hub = t.priced >= MIN_CALIBRATION
        tokens[c] = t.tokens / t.priced if hub else float(DEFAULT_TOKENS[c])
        source[c] = "hub" if hub else "default"
    eng = total["engineering"]
    cpt = eng.unit_calls / eng.done if eng.done >= K_TASKS else DEFAULT_CALLS_PER_TASK
    rates = {c: (t.steps_done / t.steps if t.steps else None) for c, t in total.items()}
    first = eng.first_calls / eng.first_done if eng.first_done >= K_TASKS else None
    return Stats(tokens, cpt, source, real, rates, first)


STATS_FILE = "ranking_stats.json"
STATS_TTL_S = 7 * 24 * 3600  # the factory's numbers move the ranking once a week, not per call


def _stats_path() -> Any:
    from loompa.llm.modelsdev import hub_cache_dir

    return hub_cache_dir() / STATS_FILE


def hub_stats(days: int = 30, *, fresh: bool = False, save: bool = True) -> Stats:
    """The hub's numbers as of the last weekly snapshot (Founder, 25/10: a ranking that moves
    with every call is noise): a few calls of a model do not reorder anything until the next
    snapshot, taken when the Artificial Analysis list is refreshed (weekly, or by the founder's
    button). `fresh` reads the factories now; `save` keeps that as the new snapshot."""
    import json
    import time

    path = _stats_path()
    if not fresh:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if time.time() - float(data["at"]) < STATS_TTL_S:
                return _load(data)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    from loompa.finance.house import hub_house_scores

    try:
        st = stats(hub_house_scores(days))
    except Exception:  # noqa: BLE001 - no hub: the defaults price every cluster
        return stats([])
    if save:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(_dump(st)), encoding="utf-8")
        except OSError:
            pass
    return st


def stats_taken_at() -> float | None:
    """When the snapshot the ranking reads was taken (epoch seconds), None without one."""
    import json

    try:
        return float(json.loads(_stats_path().read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _dump(st: Stats) -> dict[str, Any]:
    import time
    from dataclasses import asdict

    return {
        "at": time.time(),
        "tokens": st.tokens,
        "calls_per_task": st.calls_per_task,
        "source": st.source,
        "done_rate": st.done_rate,
        "first_cpt": st.first_cpt,
        "real": {c: {m: asdict(r) for m, r in recs.items()} for c, recs in st.real.items()},
    }


def _load(data: dict[str, Any]) -> Stats:
    return Stats(
        tokens={k: float(v) for k, v in data["tokens"].items()},
        calls_per_task=float(data["calls_per_task"]),
        source=dict(data["source"]),
        real={c: {m: Record(**r) for m, r in recs.items()} for c, recs in data["real"].items()},
        done_rate=dict(data.get("done_rate") or {}),
        first_cpt=data.get("first_cpt"),
    )


@dataclass
class Calibration:
    """A cluster's correction factor over the API estimate, and how well it predicts."""

    factor: float = 1.0
    error: float = DEFAULT_ERROR  # mean relative error, each model left out of its own factor
    models: int = 0


def calibrate(pairs: list[tuple[float, float]]) -> Calibration:
    """`pairs`: (real cost per call, API estimate per call) of the measured models."""
    pairs = [(r, e) for r, e in pairs if r > 0 and e > 0]
    if not pairs:
        return Calibration()
    logs = [math.log(r / e) for r, e in pairs]
    factor = math.exp(sum(logs) / len(logs))
    if len(pairs) < 2:
        return Calibration(round(factor, 3), DEFAULT_ERROR, 1)
    errors = []
    for i, (r, e) in enumerate(pairs):
        rest = logs[:i] + logs[i + 1 :]
        k = math.exp(sum(rest) / len(rest))
        errors.append(abs(e * k - r) / r)
    return Calibration(round(factor, 3), round(sum(errors) / len(errors), 3), len(pairs))


def blend(prior: float, observed: float | None, n: float, k: float) -> tuple[float, float]:
    """(estimate, weight of the evidence): a weighted mean in log space."""
    if observed is None or observed <= 0 or n <= 0:
        return prior, 0.0
    w = n / (n + k)
    return math.exp((1 - w) * math.log(prior) + w * math.log(observed)), w


@dataclass
class TaskCost:
    usd: float
    error: float  # relative: the range is usd x (1 - error) .. usd x (1 + error)
    weight: float  # 0..1, how much of it is the factory's own measurement
    calls: int = 0  # priced calls it learned from
    tasks: float = 0.0  # delivered tasks it learned from (engineering)
    prior_usd: float = 0.0  # the API side alone, calibrated
    # the conversion, step by step, for the founder: tokens per call (the cluster's, measured in
    # the hub or the default) x price x correction = API estimate per call; blended with the
    # model's own cost per call; x calls per delivered task in engineering
    chain: dict[str, Any] = field(default_factory=dict)

    @property
    def basis(self) -> str:
        return "real" if self.weight >= 0.8 else "mixed" if self.weight >= 0.2 else "api"

    @property
    def low(self) -> float:
        return round(self.usd * max(0.0, 1 - self.error), 6)

    @property
    def high(self) -> float:
        return round(self.usd * (1 + self.error), 6)


def own_calls_per_task(rec: Record, st: Stats) -> tuple[float | None, float]:
    """(a model's own calls per delivered task, the tasks it rests on). From the tasks it started,
    scaled by the hub's all-tasks / first-try ratio so retries stay in the price at the hub's
    average: a tier-1 model also finishes what a cheaper one failed, and those hardest tasks are
    not its own (10/11). Without first-try data (older events), every task it ran."""
    if rec.first_done > 0 and st.first_cpt:
        return rec.first_calls / rec.first_done * (st.calls_per_task / st.first_cpt), rec.first_done
    return (rec.unit_calls / rec.done if rec.done else None), rec.done


def per_unit(
    cluster: str,
    price_1m: float | None,
    st: Stats,
    cal: Calibration,
    real: Record | None = None,
    *,
    think_usd: float = 0.0,
    unmeasured_think_usd: float = 0.0,
) -> TaskCost | None:
    """One model's US$ per unit in one cluster. `price_1m`: its API price per million at the
    factory's mix (the estimate, never the observed one: the evidence enters below). `think_usd`:
    extra output cost per call from AA's measured thinking time on a higher-effort variant."""
    if not price_1m:
        return None
    prior_call = price_1m * st.tokens[cluster] / 1_000_000 * cal.factor + think_usd
    rec = real or Record()
    obs_call = (rec.per_call + unmeasured_think_usd) if rec.per_call else None
    call, w = blend(prior_call, obs_call, rec.priced, K_CALLS)
    if unmeasured_think_usd > 0 and obs_call and rec.per_call:
        w = w * (rec.per_call / obs_call)
    err = cal.error * math.sqrt(max(0.0, 1.0 - w))
    usd, prior, weight = call, prior_call, w
    chain: dict[str, Any] = {
        "price_1m": round(price_1m, 4),
        "tokens_call": round(st.tokens[cluster]),
        "tokens_source": st.source.get(cluster, "default"),
        "factor": cal.factor,
        "prior_call": round(prior_call, 6),
        "real_call": round(obs_call, 6) if obs_call else None,
        "real_calls": rec.priced,
        "call": round(call, 6),
    }
    if cluster in UNIT_ROLES:
        own, tasks = own_calls_per_task(rec, st)
        cpt, wt = blend(st.calls_per_task, own, tasks, K_TASKS)
        err = math.hypot(err, DEFAULT_ERROR * math.sqrt(K_TASKS / (tasks + K_TASKS)))
        usd, prior = call * cpt, prior_call * st.calls_per_task
        weight = (w + wt) / 2
        chain |= {
            "hub_cpt": round(st.calls_per_task, 1),
            "real_cpt": round(own, 1) if own else None,
            "real_tasks": round(tasks, 1),
            "cpt": round(cpt, 1),
        }
    return TaskCost(
        round(usd, 6), round(err, 3), round(weight, 2), rec.priced, round(rec.done, 1),
        round(prior, 6), chain,
    )


def quality(score: float, cluster: str, st: Stats, real: Record | None) -> tuple[float, float]:
    """(score, weight of the factory): the AA score moved by how the model's done rate here
    compares with the hub's, weighted `steps / (steps + K_QUALITY)`."""
    mean = st.done_rate.get(cluster)
    if real is None or not real.steps or not mean:
        return score, 0.0
    w = real.steps / (real.steps + K_QUALITY)
    ratio = (real.steps_done / real.steps) / mean
    return score * ratio**w, round(w, 2)


def ceiling_per_unit(ceiling_1m: float, cluster: str, st: Stats, cal: Calibration) -> float:
    """The tier-1 ceiling in the cluster's unit, through the same conversion as a prior: with no
    data the old order and the new one agree."""
    unit = ceiling_1m * st.tokens[cluster] / 1_000_000 * cal.factor
    if cluster in UNIT_ROLES:
        unit *= st.calls_per_task
    return round(unit, 6)
