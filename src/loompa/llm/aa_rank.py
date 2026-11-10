"""Model suggestion from Artificial Analysis alone (plan 9.4, revised with the Founder on 04/10).

The ranking reads every model Artificial Analysis rates, with no regard for which keys the factory
has or whether OpenRouter lists it: finding a route and setting the key is the founder's job. An
AA entry is a model *at an effort* ("GLM-5.3 (Low)", "Claude Opus 5.5 (Max)"), and its rating is
only true at that effort, so every pick is a (model, effort) pair.

* **Composite per cluster.** Each cluster weighs the benchmarks that measure what its roles do
  (`PROFILES`). A benchmark is scaled against the best value any model scored (best = 100), so
  benchmarks of very different difficulty (HLE median 0.10, GPQA 0.71) weigh as intended. A
  missing benchmark is filled with the model's own AA intelligence index, scaled the same way
  (decided with the Founder on 15/10): spreading its weight over the present ones put a model
  never run on Terminal-Bench v4.0, the hardest of them, first in the general profile. Below
  `MIN_COVERAGE` of the weight really measured, or with a gap and no index to fill it, the entry
  is left out and counted, never ranked as if it scored 0 (ADR-0011).
* **Tiers.** Tier 1: the best composites whose blended price is within the ceiling. Tier 2: at
  least `floor` (75%) of tier 1's best, ranked by composite per dollar. Tier 3: the best rated
  models some provider offers free (from the OpenRouter catalogue cache, the only provider data
  used, and only to say "free at X"). One entry per base model in each list: its best effort.
* **Price that ranks (Founder, 20/10).** A model this factory called at least `MIN_CALLS` times in
  30 days, at the effort its slot sends, ranks at what those calls really cost per million tokens.
  Any other model ranks at an estimate of what it would cost here: its list prices at the factory's
  own mix of uncached input, cached input and output (of the slots at the same effort, or of every
  call when those are too few), with its cache price from the OpenRouter catalogue. AA's 3:1 blend
  (input 3 to output 1, AA's own `blended_3_to_1`) ignores the cache and the ratio, and was 1x to
  5.4x the real cost of the models measured here; it is shown beside, and ranks only a model with
  no input/output prices to estimate from.
* **Price 0 is unknown, not free.** AA gives 0 for 251 entries, paid ones among them; those stay
  out of the ceiling and the cost-benefit and are listed apart.

Only the founder applies a suggestion (ADR-0011). Attribution to Artificial Analysis is shown.
"""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx

from loompa.llm.bench_hybrid import MEASURED, index_fill, reference_best

# The legacy /data/llms/models was retired on 2026-11-04 (410 Gone). Its replacement with the
# benchmarks the profiles weigh is the Pro list (US$ 499/month, declined 06/11); without it the
# list is the hybrid one (`refresh_hybrid`, plan 25.9).
URL_PATH = "/language/models"
FREE_PATH = "/language/models/free"
CACHE_FILE = "artificial_analysis.json"
# plan 25.9: the last full list AA gave for free (04/11), never overwritten: the hybrid list
# starts from it every week
SNAPSHOT_FILE = "artificial_analysis_snapshot.json"
STALE_S = 7 * 24 * 3600
# The weight a model must have really measured to be ranked. 70% in the two profiles the Worker's
# work weighs on: without Terminal-Bench v4.0 the other benchmarks of either sum to at most 64.45%,
# so no model untested as an agent in a terminal competes there; 60% where reasoning decides.
MIN_COVERAGE = {"general": 0.70, "engineering": 0.70, "strategy": 0.60, "routine": 0.60}
INDEX = "artificial_analysis_intelligence_index"  # fills a missing benchmark
MIN_CALLS = 100  # calls of a model here before what they cost prices it
PICKS = 10  # the benchmark tab shows ten; the popup of a slot shows the first five

# What each cluster's roles do, as AA benchmarks (weights sum to 1), decided with the Founder on
# 2026-10-04. Only the suite AA runs on new models: since 2026-08 a release gets HLE, LCR, SciCode
# and Terminal-Bench v4.0 (tau-banking and GPQA for about half), and none of IFBench, tau2,
# LiveCodeBench or Terminal-Bench Hard; a profile on the old suite ranked April models above their
# September successors. Measured on models since 2026-06: Terminal-Bench v4.0 is the most
# independent signal (0.42 with LCR, 0.62 with SciCode); HLE tracks the intelligence index (0.94);
# GPQA tracks LCR (0.91) and is left out as a double count; AA's coding index is Terminal-Bench
# v2.1 (1.0) and is not mixed with its parts.
PROFILES: dict[str, dict[str, float]] = {
    # Worker: an agent in a terminal (the most independent signal), writing correct code, a tool
    # history that grows to 200k characters; Inspector: judging against criteria with tools.
    "engineering": {"terminalbench_v4_0": 0.45, "scicode": 0.25, "lcr": 0.15, "tau_banking": 0.15},
    # Master, Architect, Spec, Product Owner, Analyst: broad reasoning, reading a spec, the repo and
    # the conversation, keeping to rules over many turns (No Invention, meeting ops), repo tools.
    "strategy": {"hle": 0.35, "lcr": 0.30, "tau_banking": 0.20, "terminalbench_v4_0": 0.15},
    # Deployer and support, classify, wording: short, format-bound calls; the price decides more.
    "routine": {"tau_banking": 0.35, "hle": 0.25, "lcr": 0.20, "scicode": 0.20},
}
# The single cluster mixes the three by the factory's own work: each cluster's share of the calls
# in the last 30 days (`work_mix`), this default without data (contas: Worker and Inspector ~78% of
# the cost). Not the intelligence index alone: that is AA's mix, heavier on knowledge and science.
DEFAULT_MIX = {"engineering": 0.65, "strategy": 0.30, "routine": 0.05}
# The judged roles whose house record each profile shows (information, never the order)
HOUSE_ROLES_OF: dict[str, tuple[str, ...]] = {
    "engineering": ("worker", "ux"),
    "strategy": ("architect", "analyst"),
    "routine": (),
    "general": ("worker", "ux", "architect", "analyst"),
}
PROFILE_LABEL = {
    "strategy": "Estratégia & Produto (Master, Architect, Spec, PO, PM, Analyst)",
    "engineering": "Engenharia (Worker, Inspector, UX, Designer)",
    "routine": "Rotina (Deployer e apoio)",
    "general": "Geral (todos os Loompas, pesado pelo trabalho da fábrica)",
}


def general_weights(mix: dict[str, float] | None = None) -> dict[str, float]:
    """The single cluster's weights: each cluster's profile times its share of the work."""
    mix = {k: v for k, v in (mix or DEFAULT_MIX).items() if k in PROFILES and v > 0}
    total = sum(mix.values()) or 1.0
    out: dict[str, float] = {}
    for cluster, share in mix.items():
        for bench, w in PROFILES[cluster].items():
            out[bench] = out.get(bench, 0.0) + w * share / total
    return {k: round(v, 4) for k, v in out.items()}


def work_mix(store: Any, factory: str, config: Any, days: int = 30) -> dict[str, float] | None:
    """Each cluster's share of the factory's model calls (None without enough calls)."""
    from datetime import UTC, datetime, timedelta

    from loompa.config.schema import CLUSTER_ROLES

    end = datetime.now(UTC)
    rows = store.usage_window(factory, (end - timedelta(days=days)).isoformat(), end.isoformat())
    of = {role: cluster for cluster, roles in CLUSTER_ROLES.items() for role in roles}
    count: dict[str, int] = {}
    for r in rows:
        cluster = of.get(r["role"])
        if cluster in PROFILES:
            count[cluster] = count.get(cluster, 0) + 1
    total = sum(count.values())
    if total < 100:
        return None
    return {k: round(v / total, 3) for k, v in sorted(count.items())}


def token_costs(
    store: Any, factory: str, days: int = 30
) -> dict[str, tuple[int, int, int, float, int]]:
    """`provider/model` -> (calls, input tokens, output tokens, USD, cached input tokens) of the
    factory's real model calls in the last `days` (cached input is part of the input)."""
    from datetime import UTC, datetime, timedelta

    end = datetime.now(UTC)
    rows = store.usage_window(factory, (end - timedelta(days=days)).isoformat(), end.isoformat())
    out: dict[str, tuple[int, int, int, float, int]] = {}
    for r in rows:
        if not r.get("duration_ms"):
            continue  # dry-run and estimates: no tokens of a real call
        key = r["model"] if r["provider"] == "openrouter" else f"{r['provider']}/{r['model']}"
        n, i, o, c, k = out.get(key, (0, 0, 0, 0.0, 0))
        out[key] = (
            n + 1,
            i + int(r["input_tokens"] or 0),
            o + int(r["output_tokens"] or 0),
            c + float(r["cost_usd"] or 0),
            k + int(r.get("cached_tokens") or 0),
        )
    return out


def house_mix(
    usage: dict[str, tuple[int, int, int, float, int]], efforts: dict[str, set[str]]
) -> dict[str, tuple[float, float, float]]:
    """Effort -> the factory's shares of (uncached input, cached input, output) in its tokens, and
    "*" over every call. An effort with fewer than MIN_CALLS calls is left out (it takes "*")."""
    sums: dict[str, list[float]] = {}
    for model, (n, i, o, _c, k) in usage.items():
        for key in {"*", *sorted(efforts.get(model) or {""})[:1]}:
            t = sums.setdefault(key, [0, 0, 0, 0])
            t[0] += n
            t[1] += max(i - k, 0)
            t[2] += min(k, i)
            t[3] += o
    out = {}
    for key, (n, fresh, cached, o) in sums.items():
        total = fresh + cached + o
        if n >= MIN_CALLS and total:
            out[key] = (fresh / total, cached / total, o / total)
    star = out.get("*")
    if star:
        # a heavier effort ("medium", "high", "max") never writes a smaller output share than
        # the factory's average call: a single model looping on cached context at `max` must not
        # price every `(Max)` reasoning entry as if thinking saved output tokens
        for key in ("medium", "high", "max"):
            if key in out and out[key][2] < star[2]:
                del out[key]
    return out


def hub_mix(days: int = 30) -> dict[str, tuple[float, float, float]]:
    """`house_mix` over every factory of the hub: a factory with no calls of its own yet estimates
    at the mix the other factories measured, before falling back to AA's 3:1."""
    from loompa.config.store import ConfigStore, load_config
    from loompa.store import Store

    usage: dict[str, tuple[int, int, int, float, int]] = {}
    efforts: dict[str, set[str]] = {}
    for ref in ConfigStore().load().factories:
        db = Path(ref.path) / ".loompa" / "state.db"
        if not db.is_file():
            continue
        try:
            config = load_config(Path(ref.path))
            store = Store(db)
            try:
                rows = token_costs(store, ref.slug, days)
            finally:
                store.close()
        except Exception:  # noqa: BLE001 - one unreadable factory never hides the others
            continue
        sent = slot_efforts(config)
        for model, row in rows.items():
            usage[f"{ref.slug}|{model}"] = row
            efforts[f"{ref.slug}|{model}"] = sent.get(model, set())
    return house_mix(usage, efforts)


def cache_shares(catalog: list[dict[str, Any]], entries: list[Entry]) -> dict[str, float]:
    """AA base id -> the cached input price as a share of the input price, from the OpenRouter
    catalogue (a model it does not list, or lists without a cache price, has none)."""
    known = {e.aa_id for e in entries} | {e.base for e in entries}
    out: dict[str, float] = {}
    for item in catalog:
        pricing = item.get("pricing") or {}
        try:
            prompt = float(pricing.get("prompt") or 0)
            read = float(pricing.get("input_cache_read") or 0)
        except (TypeError, ValueError):
            continue
        oid = str(item.get("id") or "")
        aid = (
            aa_id_of(oid, known) if prompt > 0 and read > 0 and not oid.endswith(":free") else None
        )
        if aid:
            out.setdefault(aid, read / prompt)
    return out


# Efforts from lightest to heaviest; the provider's default ("") sits in the middle
EFFORT_ORDER = ("none", "minimal", "low", "", "medium", "high", "max")


def _nearest_effort(effort: str, mix: dict[str, tuple[float, float, float]]) -> str:
    """The measured effort closest to `effort`, the heavier one on a tie: a model thinking at
    `high` writes far more than the factory's average call (tamagotchi: 36% of the tokens are
    output at `max`, 7% over every call), and the average priced Opus-class models at a quarter."""
    if effort in mix or effort not in EFFORT_ORDER:
        return effort if effort in mix else "*"
    at = EFFORT_ORDER.index(effort)
    known = [k for k in mix if k in EFFORT_ORDER]
    if not known:
        return "*"
    return min(known, key=lambda k: (abs(EFFORT_ORDER.index(k) - at), -EFFORT_ORDER.index(k)))


def price_estimated(
    entries: list[Entry],
    mix: dict[str, tuple[float, float, float]],
    cache: dict[str, float],
) -> int:
    """`price_est` for every entry with input and output prices: its list prices at the factory's
    mix for its effort (or every call's), its cached input at the catalogue's share of the input
    price (none known: the full input price). Ranks the entries without an observed price."""
    done = 0
    for e in entries:
        shares = mix.get(_nearest_effort(e.effort, mix)) or mix.get("*")
        if not shares or not (e.price_in and e.price_out):
            continue
        fresh, cached, out = shares
        share = cache.get(e.aa_id) or cache.get(e.base)
        e.cache_known = share is not None
        e.price_est = round(
            fresh * e.price_in
            + cached * e.price_in * (share if share is not None else 1.0)
            + out * e.price_out,
            3,
        )
        if not e.observed_calls:
            e.price = e.price_est
        done += 1
    return done


def slot_efforts(config: Any) -> dict[str, set[str]]:
    """`provider/model` and bare model id -> the efforts its slots send ("" = provider default)."""
    out: dict[str, set[str]] = {}
    m = config.models
    lists = [*m.tiers.values(), *(t for c in m.matrix.values() for t in c.values()), m.vision]
    for cands in lists:
        for cand in cands:
            for key in (cand.model, f"{cand.provider}/{cand.model}"):
                out.setdefault(key, set()).add(cand.reasoning_effort or "")
    return out


def price_observed(
    entries: list[Entry],
    usage: dict[str, tuple[int, int, int, float, int]],
    efforts: dict[str, set[str]] | None = None,
) -> int:
    """Price each entry the factory called at least MIN_CALLS times, at the effort its slots send,
    at the observed USD per million tokens; `price_aa` keeps AA's 3:1 estimate on every entry.
    Returns how many entries got an observed price."""
    known = {e.aa_id for e in entries} | {e.base for e in entries}
    per_aa: dict[str, tuple[int, int, int, float, set[str]]] = {}
    for model, (n, i, o, c, *_) in usage.items():
        aid = aa_id_of(model, known)
        if aid:
            m = per_aa.get(aid, (0, 0, 0, 0.0, set()))
            sent = (efforts or {}).get(model, set())
            per_aa[aid] = (m[0] + n, m[1] + i, m[2] + o, m[3] + c, m[4] | sent)
    has_default = {e.base for e in entries if e.effort == ""}
    done = 0
    for e in entries:
        e.price_aa = e.price
        n, i, o, c, sent = per_aa.get(e.aa_id) or per_aa.get(e.base) or (0, 0, 0, 0.0, set())
        if n < MIN_CALLS or not (i + o) or c <= 0:
            continue
        allowed = sent or {""}
        if (
            efforts is not None
            and e.effort not in allowed
            and not ("" in allowed and e.base not in has_default)
        ):
            continue  # measured at another effort: AA rates each effort apart
        e.observed_calls = n
        e.price = round(c / (i + o) * 1_000_000, 3)
        done += 1
    return done


# AA effort tags -> what the Loompa sends (`ModelCandidate.reasoning_effort`); "" = provider default,
# "none" = thinking off. Xhigh has no Loompa label: it maps to max, the closest above high.
EFFORTS = {
    "minimal": "minimal",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "max",
    "max": "max",
    "non-reasoning": "none",
    "reasoning": "",
}
_TAG = re.compile(r"\(([^)]*)\)")
_SLUG_EFFORT = re.compile(
    r"-(minimal|low|medium|high|xhigh|max|adaptive|non-reasoning(?:-[a-z-]+)?|reasoning)$"
)


@dataclass
class Entry:
    aa_id: str  # creator/slug
    name: str
    creator: str
    base: str  # creator/slug without the effort suffix: one per list
    effort_tag: str  # as AA names it ("Low", "Max", "Non-reasoning", "" when not said)
    effort: str  # what the Loompa would send
    price: float | None  # USD per 1M tokens: observed here, else AA's 3:1; None when unknown
    price_in: float | None = None  # USD per 1M input tokens
    price_out: float | None = None  # USD per 1M output tokens
    price_aa: float | None = None  # AA's 3:1 estimate, always shown beside `price`
    observed_calls: int = 0  # calls here that priced `price`
    price_est: float | None = None  # estimated at the factory's mix: ranks when not observed
    cache_known: bool = False  # the estimate had the model's cache price
    release: str = ""
    speed: float | None = None  # output tokens per second
    ttft: float | None = None  # seconds to the first token
    bench: dict[str, float] = field(default_factory=dict)
    # plans 25.9/25.10: the estimator behind each benchmark that is not AA's own number, and
    # what that estimate counts toward coverage (r² of its line onto AA's scale)
    sources: dict[str, str] = field(default_factory=dict)
    evidence: dict[str, float] = field(default_factory=dict)

    def composite(
        self, profile: dict[str, float], best: dict[str, float]
    ) -> tuple[float | None, float, list[str]]:
        """(score 0-100, weight really measured 0-1, the benchmarks filled with the index). The
        score is None when a benchmark is missing and AA has no intelligence index to fill it."""
        weights = {k: w for k, w in profile.items() if best.get(k)}
        have = {k: w for k, w in weights.items() if k in self.bench}
        # an estimate counts what its line explains of AA's number (plan 25.10)
        covered = sum(
            w * (self.evidence.get(k, 0.0) if k in self.sources else 1.0) for k, w in have.items()
        )
        if not covered:
            return None, 0.0, []
        filled = sorted(k for k in weights if k not in have)
        index = self.bench.get(INDEX)
        if filled and not (index and best.get(INDEX)):
            return None, round(covered, 2), filled
        lines = index_fill() if filled else {}

        def proxy(k: str) -> float:
            # the index moved onto the benchmark's own scale by the line fitted on AA's numbers
            # (plan 25.10); the old index / best index ran 0.07 high on Terminal-Bench and
            # 0.10-0.31 low on tau, SciCode and LCR in a backtest on the 04/11 list
            if k in lines:
                slope, intercept = lines[k]
                return max(0.0, slope * index + intercept) / best[k] * 100
            return index / best[INDEX] * 100

        score = sum(
            w * (self.bench[k] / best[k] * 100 if k in have else proxy(k))
            for k, w in weights.items()
        ) / sum(weights.values())
        return round(score, 1), round(covered, 2), filled


def _effort(name: str, slug: str) -> str:
    for tag in _TAG.findall(name):
        for part in tag.split(","):
            key = part.strip().lower()
            if key in EFFORTS:
                return part.strip()
    return ""


def _usd(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) and v > 0 else None


def parse(raw: list[dict[str, Any]]) -> list[Entry]:
    out = []
    for m in raw:
        if not isinstance(m, dict) or not m.get("slug"):
            continue
        creator = str((m.get("model_creator") or {}).get("slug") or "")
        slug = str(m["slug"])
        pricing = m.get("pricing") or {}
        price = pricing.get("price_1m_blended_3_to_1")
        tag = _effort(str(m.get("name") or ""), slug)
        bench = {
            k: float(v)
            for k, v in (m.get("evaluations") or {}).items()
            if isinstance(v, int | float) and not isinstance(v, bool)
        }
        out.append(
            Entry(
                aa_id=f"{creator}/{slug}",
                name=str(m.get("name") or slug),
                creator=creator,
                base=f"{creator}/{_SLUG_EFFORT.sub('', slug)}",
                effort_tag=tag,
                effort=EFFORTS.get(tag.lower(), ""),
                price=float(price) if isinstance(price, int | float) and price > 0 else None,
                price_in=_usd(pricing.get("price_1m_input_tokens")),
                price_out=_usd(pricing.get("price_1m_output_tokens")),
                release=str(m.get("release_date") or ""),
                speed=m.get("median_output_tokens_per_second") or None,
                ttft=m.get("median_time_to_first_token_seconds") or None,
                bench=bench,
                sources={
                    k: str(v)
                    for k, v in (m.get("_sources") or {}).items()
                    if k in bench and v != "aa"
                },
                evidence={
                    k: float(v)
                    for k, v in (m.get("_evidence") or {}).items()
                    if isinstance(v, int | float)
                },
            )
        )
    return out


# --------------------------------------------------------------------- cache
def _cache_path(cache_dir: Path | None) -> Path:
    from loompa.llm.modelsdev import hub_cache_dir

    return (cache_dir or hub_cache_dir()) / CACHE_FILE


def load(cache_dir: Path | None = None) -> dict[str, Any]:
    try:
        return json.loads(_cache_path(cache_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


async def refresh(
    key: str,
    base_url: str,
    *,
    cache_dir: Path | None = None,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 60.0,
    catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The Pro list, every page; the old cache stays on any failure. Without Pro (403), the
    hybrid list: the free one lacks every benchmark the profiles weigh."""
    own = client is None
    client = client or httpx.AsyncClient()
    data: list[Any] = []
    try:
        page = 1
        while True:
            resp = await client.get(
                base_url.rstrip("/") + URL_PATH,
                params={"page": page},
                headers={"x-api-key": key},
                timeout=timeout_s,
            )
            if resp.status_code == 403:  # no Pro: the hybrid list
                return await refresh_hybrid(
                    key,
                    base_url,
                    cache_dir=cache_dir,
                    client=client,
                    timeout_s=timeout_s,
                    catalog=catalog,
                )
            resp.raise_for_status()
            body = resp.json()
            rows = body.get("data") if isinstance(body, dict) else None
            if not isinstance(rows, list):
                raise ValueError("Artificial Analysis: unexpected shape")
            data += rows
            more = (body.get("pagination") or {}).get("has_more") if isinstance(body, dict) else 0
            if not more or page >= 50:
                break
            page += 1
    finally:
        if own:
            await client.aclose()
    data = _legacy_shape(data, load(cache_dir).get("data") or [])
    saved = {"fetched_at": time.time(), "data": data}
    path = _cache_path(cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved), encoding="utf-8")
    return saved


async def _pages(
    client: httpx.AsyncClient, url: str, key: str, timeout_s: float
) -> list[dict[str, Any]]:
    """Every page of one of AA's 2026-11 lists."""
    out: list[dict[str, Any]] = []
    for page in range(1, 51):
        resp = await client.get(
            url, params={"page": page}, headers={"x-api-key": key}, timeout=timeout_s
        )
        resp.raise_for_status()
        body = resp.json()
        rows = body.get("data") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise ValueError("Artificial Analysis: unexpected shape")
        out += rows
        if not (body.get("pagination") or {}).get("has_more"):
            break
    return out


def snapshot(cache_dir: Path | None = None) -> list[dict[str, Any]]:
    """The frozen full list (plan 25.9). Made once from the cache while the cache still is
    AA's full list (no `hybrid` mark); never overwritten after."""
    path = _cache_path(cache_dir).parent / SNAPSHOT_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))["data"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    cached = load(cache_dir)
    if cached.get("hybrid") or not cached.get("data"):
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cached), encoding="utf-8")
    return cached["data"]


async def refresh_hybrid(
    key: str,
    base_url: str,
    *,
    cache_dir: Path | None = None,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 60.0,
    catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Plan 25.9: without Pro, the frozen full list + AA's free list (prices, speeds, new models,
    the intelligence index) + the public leaderboards, each on AA's scale (`bench_hybrid`)."""
    from loompa.llm import bench_hybrid

    base = snapshot(cache_dir)
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        free = await _pages(client, base_url.rstrip("/") + FREE_PATH, key, timeout_s)
        public = await bench_hybrid.fetch(client)
    finally:
        if own:
            await client.aclose()
    free = _legacy_shape(free, base)
    if catalog is None:
        from loompa.llm.catalog import CATALOG_CACHE_DIR, CATALOG_CACHE_FILE

        try:
            catalog = json.loads((CATALOG_CACHE_DIR / CATALOG_CACHE_FILE).read_text())["data"]
        except (OSError, ValueError, KeyError, TypeError):
            catalog = []
    ids = {
        f"{(m.get('model_creator') or {}).get('slug')}/{m.get('slug')}": str(m.get("slug"))
        for m in (*base, *free)
        if isinstance(m, dict) and m.get("slug")
    }
    known = set(ids)

    def or_to_aa(oid: str, _slugs: set[str]) -> str | None:
        aid = aa_id_of(oid, known)
        return ids.get(aid) if aid else None

    data, used = bench_hybrid.merge(
        base,
        free,
        tbench=public["tbench"],
        tau=public["tau"],
        scicode=public["scicode"],
        indices=bench_hybrid.or_indices(catalog),
        or_to_aa=or_to_aa,
        epoch=public["epoch"],
    )
    saved = {
        "fetched_at": time.time(),
        "data": data,
        "hybrid": {
            **used,
            "snapshot": bool(base),
            "errors": public["errors"],
            "counts": {
                "tbench": len(public["tbench"]),
                "tau": len(public["tau"]),
                "scicode": len(public["scicode"]),
                "free": len(free),
            },
        },
    }
    path = _cache_path(cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved), encoding="utf-8")
    return saved


def _attribution(cached: dict[str, Any]) -> str:
    if not cached.get("hybrid"):
        return "Notas: Artificial Analysis (artificialanalysis.ai)"
    return (
        "Notas: Artificial Analysis (artificialanalysis.ai), Terminal-Bench (tbench.ai), "
        "τ-bench (taubench.com), Epoch AI (epoch.ai, CC BY 4.0) e OpenRouter"
    )


def _legacy_shape(rows: list[Any], known: list[Any]) -> list[Any]:
    """The 2026-11 lists nest the speeds under `performance` and give the creator no slug: put
    them where `parse` reads them. A creator's slug comes from the cached list by its id (Z AI
    is "zai", Amazon "aws"), else from its name."""
    slugs = {
        (m.get("model_creator") or {}).get("id"): (m.get("model_creator") or {}).get("slug")
        for m in known
        if isinstance(m, dict)
    }
    out = []
    for m in rows:
        if not isinstance(m, dict):
            continue
        m = dict(m)
        perf = m.get("performance") if isinstance(m.get("performance"), dict) else {}
        for k in ("median_output_tokens_per_second", "median_time_to_first_token_seconds"):
            if k not in m and k in perf:
                m[k] = perf[k]
        creator = dict(m.get("model_creator") or {})
        if not creator.get("slug"):
            name = str(creator.get("name") or "")
            creator["slug"] = slugs.get(creator.get("id")) or re.sub(
                r"[^a-z0-9]+", "-", name.lower()
            ).strip("-")
        m["model_creator"] = creator
        pricing = dict(m.get("pricing") or {})
        if pricing.get("price_1m_blended_3_to_1") is None:
            i, o = pricing.get("price_1m_input_tokens"), pricing.get("price_1m_output_tokens")
            if isinstance(i, int | float) and isinstance(o, int | float):
                pricing["price_1m_blended_3_to_1"] = round((3 * i + o) / 4, 6)
        m["pricing"] = pricing
        out.append(m)
    return out


def stale(cache_dir: Path | None = None) -> bool:
    fetched = load(cache_dir).get("fetched_at")
    return not isinstance(fetched, int | float) or time.time() - fetched > STALE_S


# ------------------------------------------------------------------- ranking
@dataclass
class Pick:
    aa_id: str
    name: str
    creator: str
    effort_tag: str
    effort: str
    score: float
    coverage: float
    price: float | None
    filled: list[str] = field(default_factory=list)  # benchmarks taken from the intelligence index
    # plans 25.9/25.10: benchmarks that did not come from AA itself -> the estimator, and what
    # each counts toward coverage (r² of its line)
    sources: dict[str, str] = field(default_factory=dict)
    evidence: dict[str, float] = field(default_factory=dict)
    price_aa: float | None = None  # AA's estimate at 3 input tokens to 1 output
    observed: bool = False  # `price` is what this factory's calls cost
    observed_calls: int = 0
    price_est: float | None = None  # at the factory's mix (ranks when not observed)
    cache_known: bool = False
    basis: str = "aa"  # which number ranks: "observed", "estimate" or "aa" (AA's 3:1)
    value_aa: float | None = None  # score per dollar of AA's 3:1
    value: float | None = None  # score per dollar (tier 2)
    speed: float | None = None
    ttft: float | None = None
    free_at: list[str] = field(default_factory=list)  # tier 3: where it is offered free
    # ADR-0066: what ranks, in the cluster's unit (a delivered Worker task, or a call)
    task_usd: float | None = None
    task_low: float | None = None  # the range the estimate is likely in
    task_high: float | None = None
    task_basis: str = ""  # "real" (mostly measured here) | "mixed" | "api"; "" without a price
    task_weight: float = 0.0  # 0..1, the factory's share of the estimate
    task_calls: int = 0  # priced calls it learned from
    task_tasks: float = 0.0  # delivered tasks it learned from (engineering)
    task_prior: float | None = None  # the API side alone, calibrated
    task_chain: dict[str, Any] = field(default_factory=dict)  # the conversion (`TaskCost.chain`)
    task_value: float | None = None  # score (moved by the house) per US$ per unit
    score_aa: float | None = None  # the AA score before the house moved it
    quality_weight: float = 0.0  # 0..1, the house's share of `score`

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Ranking:
    profile: str
    tier1: list[Pick]
    tier2: list[Pick]
    tier3: list[Pick]
    floor: float  # the tier-2 minimum score
    considered: int
    partial: int  # left out: under MIN_COVERAGE measured, or a gap with no index to fill it
    unpriced: list[Pick]  # rated well but AA has no price: outside ceiling and cost-benefit
    weights: dict[str, float] = field(default_factory=dict)
    mix: dict[str, float] = field(default_factory=dict)  # the single cluster's work mix
    unit: str = ""  # ADR-0066: "tarefa" or "chamada"; "" when ranked per million
    ceiling_unit: float | None = None  # the tier-1 ceiling in that unit

    def as_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "unit": self.unit,
            "ceiling_unit": self.ceiling_unit,
            "label": PROFILE_LABEL.get(self.profile, self.profile),
            "weights": self.weights,
            "tier1": [p.as_dict() for p in self.tier1],
            "tier2": [p.as_dict() for p in self.tier2],
            "tier3": [p.as_dict() for p in self.tier3],
            "floor": self.floor,
            "considered": self.considered,
            "partial": self.partial,
            "unpriced": [p.as_dict() for p in self.unpriced],
            "mix": self.mix,
        }


Scored = tuple[Entry, float, float, list[str]]  # entry, score, coverage, filled benchmarks


def _best_per_base(scored: list[Scored]) -> list[Scored]:
    seen: set[str] = set()
    out = []
    for x in sorted(scored, key=lambda x: (-x[1], x[0].aa_id)):
        if x[0].base not in seen:
            seen.add(x[0].base)
            out.append(x)
    return out


def _pick(
    e: Entry,
    s: float,
    c: float,
    filled: list[str],
    cost: Any = None,
    aa: tuple[float, float] | None = None,
    **extra: Any,
) -> Pick:
    is_free = bool(extra.get("free_at"))
    price = 0.0 if is_free else e.price
    if cost is not None:
        extra |= {
            "task_usd": 0.0 if is_free else cost.usd,
            "task_low": 0.0 if is_free else cost.low,
            "task_high": 0.0 if is_free else cost.high,
            "task_basis": "free" if is_free else cost.basis,
            "task_weight": cost.weight,
            "task_calls": cost.calls,
            "task_tasks": cost.tasks,
            "task_prior": cost.prior_usd,
            "task_chain": cost.chain,
            "task_value": round(s / cost.usd, 1) if (cost.usd and not is_free) else None,
        }
    elif is_free:
        extra |= {
            "task_usd": 0.0,
            "task_low": 0.0,
            "task_high": 0.0,
            "task_basis": "free",
        }
    if aa is not None:
        extra |= {"score_aa": aa[0], "quality_weight": aa[1]}
    return Pick(
        aa_id=e.aa_id,
        name=e.name,
        creator=e.creator,
        effort_tag=e.effort_tag,
        effort=e.effort,
        score=s,
        coverage=c,
        price=price,
        filled=filled,
        sources=dict(e.sources),
        evidence={k: v for k, v in e.evidence.items() if k in e.sources},
        price_aa=e.price_aa,
        observed=bool(e.observed_calls),
        observed_calls=e.observed_calls,
        price_est=e.price_est,
        cache_known=e.cache_known,
        basis="free" if is_free else ("observed" if e.observed_calls else "estimate" if e.price_est else "aa"),
        value_aa=round(s / e.price_aa, 1) if e.price_aa else None,
        # score per dollar for every pick (the founder compares it across tiers); None unpriced
        value=round(s / price, 1) if price else None,
        speed=e.speed,
        ttft=e.ttft,
        **extra,
    )


def rank(
    entries: list[Entry],
    profile: str,
    *,
    ceiling: float = 1.25,
    floor_share: float = 0.75,
    free: dict[str, list[str]] | None = None,
    picks: int = PICKS,
    mix: dict[str, float] | None = None,
    costs: dict[str, Any] | None = None,
    ceiling_unit: float | None = None,
    unit: str = "",
    prev: list[str] | None = None,
    scores: dict[str, tuple[float, float]] | None = None,
    tier3_floor: float = 0.0,
) -> Ranking:
    """`free`: AA id -> where it is offered free (see `free_offers`). `costs` (ADR-0066): AA id ->
    `task_cost.TaskCost`; given, the tiers rank by US$ per unit against `ceiling_unit`, `scores`
    (AA id -> (score, house weight)) moves each AA score by the house record, and `prev` (tier
    2's last order) keeps two neighbours whose ranges overlap where they were."""
    if costs is not None:
        return _rank_per_unit(
            entries, profile, costs, ceiling_unit or 0.0, unit, floor_share, free, picks, mix,
            prev, scores or {}, tier3_floor=tier3_floor,
        )
    weights = PROFILES[profile] if profile in PROFILES else general_weights(mix)
    best = _best(entries, weights)
    least = MIN_COVERAGE.get(profile, MIN_COVERAGE["general"])
    scored: list[Scored] = []
    partial = 0
    for e in entries:
        s, c, filled = e.composite(weights, best)
        if s is None or c < least:
            partial += 1  # measured on too little of this profile (or the retired suite)
            continue
        scored.append((e, s, c, filled))
    priced = [x for x in scored if x[0].price is not None]
    t1 = _best_per_base([x for x in priced if x[0].price <= ceiling])[:picks]
    top = t1[0][1] if t1 else 0.0
    floor = round(top * floor_share, 1)
    # each model at its best-value effort above the floor (a lower effort may be the better buy)
    pool = [x for x in priced if x[0].price <= ceiling and x[1] >= floor]
    seen: set[str] = set()
    t2 = []
    for x in sorted(pool, key=lambda x: (-(x[1] / x[0].price), x[0].aa_id)):
        if x[0].base not in seen:
            seen.add(x[0].base)
            t2.append(x)
    t2 = t2[:picks]
    free = free or {}

    def t3_cost_rank(x: Scored) -> float | None:
        if x[0].aa_id in free:
            return 0.0
        return x[0].price

    t3_pool = [x for x in scored if (c := t3_cost_rank(x)) is not None and c >= tier3_floor]
    seen_t3: set[str] = set()
    t3 = []
    for x in sorted(t3_pool, key=lambda x: (t3_cost_rank(x), -x[1], x[0].aa_id)):
        if x[0].base not in seen_t3:
            seen_t3.add(x[0].base)
            t3.append(x)
    t3 = t3[:picks]
    unpriced = _best_per_base([x for x in scored if x[0].price is None and x[1] >= floor])[:picks]
    return Ranking(
        profile=profile,
        tier1=[_pick(*x) for x in t1],
        tier2=[_pick(*x) for x in t2],
        tier3=[_pick(*x, free_at=free.get(x[0].aa_id, [])) for x in t3],
        floor=floor,
        considered=len(entries),
        partial=partial,
        unpriced=[_pick(*x) for x in unpriced],
        weights=weights,
        mix=(mix or DEFAULT_MIX) if profile not in PROFILES else {},
    )


def _best(entries: list[Entry], weights: dict[str, float]) -> dict[str, float]:
    """What each benchmark divides by: the best measured number (AA's, or an official
    leaderboard's), never an estimate, and never under the best AA had measured by 04/11
    (plan 25.10). With or without AA's full list, the scores read on one scale."""
    ref = reference_best()
    out = {}
    for k in (*weights, INDEX):
        seen = [e.bench[k] for e in entries if k in e.bench and e.sources.get(k, "aa") in MEASURED]
        out[k] = max([*seen, ref.get(k, 0.0)], default=0.0)
    return out


def _scored(
    entries: list[Entry], profile: str, mix: dict[str, float] | None
) -> tuple[dict[str, float], list[Scored], int]:
    weights = PROFILES[profile] if profile in PROFILES else general_weights(mix)
    best = _best(entries, weights)
    least = MIN_COVERAGE.get(profile, MIN_COVERAGE["general"])
    scored: list[Scored] = []
    partial = 0
    for e in entries:
        s, c, filled = e.composite(weights, best)
        if s is None or c < least:
            partial += 1
            continue
        scored.append((e, s, c, filled))
    return weights, scored, partial


def hold(order: list[Scored], value: Any, prev: list[str] | None, band: Any) -> list[Scored]:
    """`order` (best value first) with each model kept behind a neighbour it followed last time
    unless its value is better by more than `band(x, y)` (their combined error, or a number): an
    estimate that wobbles inside its range does not reshuffle tier 2 every week (ADR-0066)."""
    if not prev:
        return order
    width = band if callable(band) else (lambda x, y: band)
    at = {name: i for i, name in enumerate(prev)}
    out: list[Scored] = []
    for x in order:
        i = len(out)
        while i > 0:
            y = out[i - 1]
            x_was_ahead = at.get(x[0].base, 10**6) < at.get(y[0].base, 10**6)
            if x_was_ahead and value(y) > value(x) * (1 + width(x, y)):
                break  # y is clearly better now: it passes x
            if not x_was_ahead and value(x) <= value(y) * (1 + width(x, y)):
                break  # x is not clearly better: it stays behind y
            i -= 1
        out.insert(i, x)
    return out


def _rank_per_unit(
    entries: list[Entry],
    profile: str,
    costs: dict[str, Any],
    ceiling: float,
    unit: str,
    floor_share: float,
    free: dict[str, list[str]] | None,
    picks: int,
    mix: dict[str, float] | None,
    prev: list[str] | None,
    house: dict[str, tuple[float, float]],
    tier3_floor: float = 0.0,
) -> Ranking:
    weights, raw, partial = _scored(entries, profile, mix)
    # the AA score moved by the house record (`task_cost.quality`), kept beside it for the founder
    aa = {x[0].aa_id: (x[1], 0.0) for x in raw}
    scored: list[Scored] = []
    for e, sc, cov, filled in raw:
        factor, w = house.get(e.aa_id, (1.0, 0.0))
        aa[e.aa_id] = (sc, w)
        scored.append((e, round(sc * factor, 1), cov, filled))
    cost = lambda x: costs.get(x[0].aa_id)  # noqa: E731
    priced = [x for x in scored if cost(x) is not None]
    under = [x for x in priced if cost(x).usd <= ceiling]
    t1 = _best_per_base(under)
    if picks:
        t1 = t1[:picks]
    top = t1[0][1] if t1 else 0.0
    floor = round(top * floor_share, 1)
    # every priced model competes: an API estimate carries a wide range, which the screen shows
    pool = [x for x in under if x[1] >= floor]
    value = lambda x: x[1] / cost(x).usd if cost(x).usd else 0.0  # noqa: E731
    # an unmeasured or strictly dominated neighbour never holds back a model with more factory
    # evidence or with at least the same score at a lower/equal cost
    band = lambda x, y: (  # noqa: E731
        0.0
        if (x[1] >= y[1] and cost(x).usd <= cost(y).usd) or cost(x).weight > cost(y).weight
        else math.hypot(cost(x).error, cost(y).error)
    )
    seen: set[str] = set()
    t2 = []
    for x in sorted(pool, key=lambda x: (-value(x), x[0].aa_id)):
        if x[0].base not in seen:
            seen.add(x[0].base)
            t2.append(x)
    t2 = hold(t2, value, prev, band)
    if picks:
        t2 = t2[:picks]
    free = free or {}

    def t3_cost_unit(x: Scored) -> float | None:
        if x[0].aa_id in free:
            return 0.0
        c = cost(x)
        if c is not None:
            return c.usd
        return x[0].price

    t3_pool = [x for x in scored if (c := t3_cost_unit(x)) is not None and c >= tier3_floor]
    seen_t3: set[str] = set()
    t3 = []
    for x in sorted(t3_pool, key=lambda x: (t3_cost_unit(x), -x[1], x[0].aa_id)):
        if x[0].base not in seen_t3:
            seen_t3.add(x[0].base)
            t3.append(x)
    if picks:
        t3 = t3[:picks]
    unpriced = _best_per_base([x for x in scored if cost(x) is None and x[1] >= floor])
    if picks:
        unpriced = unpriced[:picks]
    who = lambda x: aa[x[0].aa_id]  # noqa: E731
    return Ranking(
        profile=profile,
        tier1=[_pick(*x, cost=cost(x), aa=who(x)) for x in t1],
        tier2=[_pick(*x, cost=cost(x), aa=who(x)) for x in t2],
        tier3=[_pick(*x, cost=cost(x), aa=who(x), free_at=free.get(x[0].aa_id, [])) for x in t3],
        floor=floor,
        considered=len(entries),
        partial=partial,
        unpriced=[_pick(*x) for x in unpriced],
        weights=weights,
        mix=(mix or DEFAULT_MIX) if profile not in PROFILES else {},
        unit=unit,
        ceiling_unit=ceiling,
    )


# Creator names that differ between OpenRouter ids and AA's (explicit, checked on 2026-10-04).
OPENROUTER_CREATORS = {
    "z-ai": "zai",
    "qwen": "alibaba",
    "thinkingmachines": "thinking-machines",
    "x-ai": "xai",
    "meta-llama": "meta",
    "mistralai": "mistral",
}


def aa_id_of(openrouter_id: str, known: set[str]) -> str | None:
    """The AA id an OpenRouter id stands for, by the one explicit rule (creator table, dots to
    hyphens, exact or with the creator repeated); None when nothing matches exactly."""
    vendor, _, slug = openrouter_id.split(":")[0].partition("/")
    vendor = OPENROUTER_CREATORS.get(vendor, vendor)
    slug = slug.replace(".", "-")
    for cand in (f"{vendor}/{slug}", f"{vendor}/{vendor}-{slug}"):
        if cand in known:
            return cand
    return None


DATED = re.compile(r"-\d{4}$")


def house_aa_id(openrouter_id: str, known: set[str]) -> tuple[str | None, bool]:
    """(AA id, approximate) for a house record: `aa_id_of`, else, for a dated OpenRouter id the
    benchmark does not list (deepseek-v4-flash-0731), the undated AA entry of the same model.
    Display only: the house record never orders a ranking, and the founder is told it is near."""
    aid = aa_id_of(openrouter_id, known)
    if aid:
        return aid, False
    base = DATED.sub("", openrouter_id.split(":")[0])
    if base == openrouter_id.split(":")[0]:
        return None, False
    aid = aa_id_of(base, known)
    return aid, aid is not None


def routes(entries: list[Entry], catalog: list[dict[str, Any]]) -> dict[str, str]:
    """AA base id -> a paid OpenRouter id for it, so "usar" can fill a slot. Display help only:
    the ranking never depends on it, and the founder can set any other route by hand."""
    known = {e.aa_id for e in entries} | {e.base for e in entries}
    out: dict[str, str] = {}
    for item in catalog:
        oid = str(item.get("id") or "")
        if not oid or oid.endswith(":free") or oid.startswith("~"):
            continue
        aid = aa_id_of(oid, known)
        if aid:
            out.setdefault(aid, oid)
    return out


DEFAULT_SHARES = (0.75, 0.0, 0.25)  # AA's 3:1 without cache, when no factory measured a mix
PEAK_NOTE = "OpenCode Go cobra o dobro em horário de pico (dias úteis, 01h-04h e 06h-10h UTC)."


def _at_mix(price: Any, shares: tuple[float, float, float]) -> float | None:
    """A price per million at the mix of uncached input, cached input and output."""
    if price is None:
        return None
    fresh, cached, out = shares
    return round(fresh * price.input + cached * price.cached_input + out * price.output, 6)


def cost_basis(config: Any, secrets: Any = None) -> dict[str, Any]:
    """What every route's cost per unit is compared against (Founder, 10/11): the flat plan's
    price when the factory has one with a key (US$ 10 on OpenCode Go), else the budget tab's cap
    over a month."""
    from loompa.config.settings import _provider_rank
    from loompa.finance.plans import plan_of
    from loompa.llm.providers import resolve_key

    for name in sorted(config.providers, key=_provider_rank):
        cfg = config.providers[name]
        plan = plan_of(cfg)
        if plan and plan.price_usd and (not cfg.api_key_env or resolve_key(cfg.api_key_env, secrets)):
            return {"kind": "plan", "usd": plan.price_usd, "label": cfg.label or name}
    b = config.budget
    monthly = b.cap_usd if b.period == "monthly" else b.cap_usd * 30 / 7
    return {"kind": "budget", "usd": round(monthly, 2), "label": "orçamento do mês"}


def price_routes(
    routes: list[dict[str, Any]], task_usd: float | None, basis: dict[str, Any], unit: str = "tarefa"
) -> None:
    """Each route's cost per unit and its share of `basis`, in place. The ranking's cost per unit
    is at OpenRouter's price; a route's is that times its price over OpenRouter's at the same mix.
    A plan route pays its list price times the plan's price over the model's monthly limit (Go:
    US$ 10 for US$ 60 of MiMo Flash), and its share is of that limit: how much of the month one
    unit takes. Every other route's share is its cost over the basis."""
    if task_usd is None:
        return
    priced = [r for r in routes if r.get("price_1m") is not None]
    ref = next((r for r in priced if r["provider"] == "openrouter"), None) or next(
        (r for r in priced if not r.get("plan")), None
    ) or (priced[0] if priced else None)
    if ref is None:
        return
    for r in routes:
        if r.get("price_1m") is None:
            continue
        if ref["price_1m"] > 0:
            listed = task_usd * r["price_1m"] / ref["price_1m"]
        elif r["price_1m"] == 0:
            listed = 0.0  # a free route measured against a free one
        else:
            continue
        plan = r.get("plan")
        r["unit"], r["basis"] = unit, basis
        if plan:
            r["task_usd"] = round(listed * plan["price_usd"] / plan["limit_usd"], 6)
            r["share"] = round(listed / plan["limit_usd"], 6)
        else:
            r["task_usd"] = round(listed, 6)
            r["share"] = round(listed / basis["usd"], 6) if basis.get("usd") else None


def provider_routes(
    config: Any,
    secrets: Any = None,
    *,
    keyed_only: bool = True,
    shares: tuple[float, float, float] | None = None,
) -> Any:
    """OpenRouter id -> every provider that serves it, for the suggestions' buttons (one per
    provider): OpenRouter itself and each provider whose own id is known, by its `byok_models`
    and models.dev identity (a maker that did not opt in to BYOK still gets a button: the click
    sets that slot to it on purpose). Only the providers with a key, in the order the settings
    screen lists them (Founder, 06/11: OpenCode Go, OpenRouter, then the makers)."""
    from loompa.llm import modelsdev
    from loompa.llm.providers import is_openrouter_endpoint, resolve_key

    tables: list[tuple[str, Any, dict[str, str]]] = []
    for name, cfg in config.providers.items():
        if cfg.kind == "mock" or is_openrouter_endpoint(cfg.base_url):
            continue
        table = modelsdev.byok_table(config, name)
        if not table:
            ident = modelsdev.identity(config, name)
            table = dict(ident.pairs) if ident is not None else {}
            if cfg.refuse_ids:
                from fnmatch import fnmatch

                table = {
                    o: m for o, m in table.items() if not any(fnmatch(m, x) for x in cfg.refuse_ids)
                }
        if table:
            tables.append((name, cfg, table))
    router = next(
        (n for n, c in config.providers.items() if is_openrouter_endpoint(c.base_url)), None
    )

    def keyed(cfg: Any) -> bool:
        return not cfg.api_key_env or bool(resolve_key(cfg.api_key_env, secrets))

    from loompa.config.settings import _provider_rank
    from loompa.finance.plans import plan_of

    if shares is None:
        try:
            shares = hub_mix().get("*") or DEFAULT_SHARES
        except Exception:  # noqa: BLE001 - no hub: AA's 3:1
            shares = DEFAULT_SHARES

    def priced(route: dict[str, Any], cfg: Any) -> dict[str, Any]:
        """The route's prices (models.dev, or the price table for OpenRouter's `:free`), at the
        mix, and what a flat plan makes of them: ordered cheapest first (Founder, 10/11)."""
        price = modelsdev.price(config, route["provider"], route["model"])
        if price is None and route["model"].endswith(":free"):
            from loompa.config.schema import Price

            price = Price(input=0.0, output=0.0, cached_input=0.0)
        route["price"] = (
            {"input": price.input, "output": price.output, "cached": price.cached_input}
            if price
            else None
        )
        route["price_1m"] = _at_mix(price, shares)
        route["effective_1m"] = route["price_1m"]
        plan = plan_of(cfg)
        if plan and route["price_1m"] is not None:
            limit = plan.limits_usd.get(route["model"])
            route["plan"] = {"price_usd": plan.price_usd, "limit_usd": limit} if limit else None
            route["effective_1m"] = (
                round(route["price_1m"] * plan.price_usd / limit, 6) if limit else None
            )
        return route

    def of(oid: str | None) -> list[dict[str, Any]]:
        if not oid:
            return []
        out: list[dict[str, Any]] = []
        if router:
            rc = config.providers[router]
            out.append(priced(
                {"provider": router, "model": oid, "label": rc.label or router, "keyed": keyed(rc)}, rc
            ))  # fmt: skip
        for name, cfg, table in tables:
            own = table.get(oid) or table.get(oid.split(":")[0])
            if own:
                out.append(priced(
                    {"provider": name, "model": own, "label": cfg.label or name, "keyed": keyed(cfg)}, cfg
                ))  # fmt: skip
        if keyed_only:
            out = [r for r in out if r["keyed"]]
        return sorted(
            out,
            key=lambda r: (
                r["effective_1m"] is None, r["effective_1m"] or 0.0, _provider_rank(r["provider"])
            ),
        )  # fmt: skip

    return of


def free_offers(entries: list[Entry], catalog: list[dict[str, Any]]) -> dict[str, list[str]]:
    """AA ids offered free on OpenRouter (`:free` ids of the cached catalogue). The only provider
    data the ranking reads, and only for tier 3. The id is translated by one explicit rule (creator
    table, dots to hyphens), exact or with the creator repeated; nothing else is guessed."""
    by_id = {e.aa_id for e in entries}
    out: dict[str, list[str]] = {}
    for item in catalog:
        oid = str(item.get("id") or "")
        if not oid.endswith(":free"):
            continue
        vendor, _, slug = oid.removesuffix(":free").partition("/")
        vendor = OPENROUTER_CREATORS.get(vendor, vendor)
        slug = slug.replace(".", "-")
        for cand in (f"{vendor}/{slug}", f"{vendor}/{vendor}-{slug}"):
            if cand in by_id:
                out.setdefault(cand, []).append(f"OpenRouter ({oid})")
                break
    return out


def suggest(
    config: Any,
    cache_dir: Path | None = None,
    catalog: list[dict[str, Any]] | None = None,
    *,
    mix: dict[str, float] | None = None,
    house: dict[str, dict[str, dict[str, Any]]] | None = None,
    usage: dict[str, tuple[int, int, int, float, int]] | None = None,
    hub: bool = False,
    observe: bool = True,
    unit_stats: Any = None,
    prev: dict[str, list[str]] | None = None,
    secrets: Any = None,
    picks: int | None = None,
) -> dict[str, Any]:
    """Every profile's ranking from the cached AA list (no network). `house`: role -> OpenRouter
    id -> record (`house_roles_for`), shown next to the AA rating for the roles of each profile and
    never used to order it; `usage`: `token_costs`, which
    prices the models the factory called enough at what their calls really cost (`observe` off:
    every model at its estimate, as if nothing had been measured)."""
    cached = load(cache_dir)
    entries = parse(cached.get("data") or [])
    if catalog is None:
        from loompa.llm.catalog import CATALOG_CACHE_DIR, CATALOG_CACHE_FILE

        try:
            catalog = json.loads((CATALOG_CACHE_DIR / CATALOG_CACHE_FILE).read_text())["data"]
        except (OSError, ValueError, KeyError, TypeError):
            catalog = []
    efforts = slot_efforts(config)
    repriced = price_observed(entries, usage or {} if observe else {}, efforts)
    mix_now, mix_source = house_mix(usage or {}, efforts), "factory"
    if not mix_now and hub:
        # a new factory: the other factories' mix before AA's 3:1 (`hub` off in tests)
        mix_now, mix_source = hub_mix(), "hub"
    estimated = price_estimated(entries, mix_now, cache_shares(catalog, entries))
    free = free_offers(entries, catalog)
    route = routes(entries, catalog)
    known = {e.aa_id for e in entries} | {e.base for e in entries}
    by_aa: dict[str, dict[str, dict[str, Any]]] = {}
    for role, records in (house or {}).items():
        # an exact id first, so a near one only fills a role the exact one left empty
        found = [(oid, rec, *house_aa_id(oid, known)) for oid, rec in records.items()]
        for oid, record, aid, approx in sorted(found, key=lambda f: f[3]):
            if aid and role not in by_aa.get(aid, {}):
                by_aa.setdefault(aid, {})[role] = {
                    **record, "openrouter_id": oid, "approx": approx,
                }
    base_of = {e.aa_id: e.base for e in entries}
    ceiling = config.models.tier1_ceiling
    floor = config.models.tier2_floor
    tier3_floor = getattr(config.models, "tier3_floor", 0.0)
    # every cluster's ranking, whatever the factory uses: each tier of each cluster asks its own
    profiles = ["general", "strategy", "engineering", "routine"]  # the Founder's order (04/10)
    # ADR-0066: every tier ranks by US$ per unit, learned from the API and the factory
    from loompa.llm import task_cost

    st = unit_stats or (task_cost.hub_stats() if hub else task_cost.stats([]))
    units, scores, cal = unit_costs(entries, st, efforts, known)
    profiles_out = []
    for p in profiles:
        c = task_cost.unit_cluster(p)
        cluster_ceiling = getattr(config.models, "tier1_ceilings", {}).get(p, config.models.tier1_ceiling)
        prof_dict = rank(
            entries,
            p,
            ceiling=cluster_ceiling,
            floor_share=floor,
            free=free,
            picks=picks,
            mix=mix,
            costs=units[c],
            ceiling_unit=task_cost.ceiling_per_unit(cluster_ceiling, c, st, cal[c]),
            unit=task_cost.UNIT_LABEL[c],
            prev=(prev or {}).get(p),
            scores=scores[c],
            tier3_floor=tier3_floor,
        ).as_dict()
        prof_dict["ceiling"] = cluster_ceiling
        profiles_out.append(prof_dict)
    # every entry with a route, per profile: the numbers the ranking used (ADR-0066), for the
    # model picker and the OpenRouter list proposal
    table: dict[str, dict[str, dict[str, Any]]] = {}
    for p in profiles:
        c = task_cost.unit_cluster(p)
        cluster_ceiling = getattr(config.models, "tier1_ceilings", {}).get(p, config.models.tier1_ceiling)
        ceiling_u = task_cost.ceiling_per_unit(cluster_ceiling, c, st, cal[c])
        _w, raw, _n = _scored(entries, p, mix)
        for e, sc, _cov, _f in raw:
            oid = route.get(e.aa_id) or route.get(e.base)
            cost = units[c].get(e.aa_id)
            if not oid:
                continue
            factor, w = scores[c].get(e.aa_id, (1.0, 0.0))
            moved = round(sc * factor, 1)
            row = {
                "aa_id": e.aa_id,
                "name": e.name,
                "effort": e.effort,
                "score": moved,
                "score_aa": sc,
                "quality_weight": w,
                "unit": task_cost.UNIT_LABEL[c],
                "task_usd": cost.usd if cost else None,
                "task_low": cost.low if cost else None,
                "task_high": cost.high if cost else None,
                "task_basis": cost.basis if cost else "",
                "task_value": round(moved / cost.usd, 1) if cost and cost.usd else None,
            }
            have = table.setdefault(oid, {}).get(p)
            in_ceil = cost is not None and cost.usd <= ceiling_u
            have_in_ceil = (
                have is not None and have["task_usd"] is not None and have["task_usd"] <= ceiling_u
            )
            if have is None or (in_ceil, moved) > (have_in_ceil, have["score"]):
                table[oid][p] = row
    routes_of = provider_routes(config, secrets, shares=(mix_now or {}).get("*") or DEFAULT_SHARES)
    basis = cost_basis(config, secrets)
    for prof in profiles_out:
        for key in ("tier1", "tier2", "tier3", "unpriced"):
            for pick in prof[key]:
                base = base_of.get(pick["aa_id"], pick["aa_id"])
                oid = route.get(pick["aa_id"]) or route.get(base)
                if key == "tier3" and pick.get("free_at"):
                    oid = pick["free_at"][0].removeprefix("OpenRouter (").removesuffix(")")
                pick["openrouter_id"] = oid
                pick["routes"] = routes_of(oid)
                price_routes(pick["routes"], pick.get("task_usd"), basis, prof.get("unit") or "tarefa")
                record = by_aa.get(pick["aa_id"]) or by_aa.get(base) or {}
                # every judged role the model was measured in; the profile's own roles head the
                # cell, the others reach the hover (Founder, 27/10: MiMo Flash's 699 Worker tasks
                # showed "—" in the strategy table)
                pick["house"] = dict(record) or None
                pick["house_roles"] = list(HOUSE_ROLES_OF.get(prof["profile"], ()))
    return {
        "fetched_at": cached.get("fetched_at"),
        "entries": len(entries),
        "ceiling": ceiling,
        "repriced": repriced,
        "estimated": estimated,
        "mix_source": mix_source if mix_now else "",
        "floor_share": floor,
        "attribution": _attribution(cached),
        # plan 25.9: which sources the list used and how each was mapped onto AA's scale
        "hybrid": cached.get("hybrid"),
        # AA prices per token; a higher effort spends more reasoning tokens, which AA does not give
        # ADR-0066: what ranks is US$ per unit; the per-million price stays beside it
        "price_note": "O que ordena é o custo por tarefa (Engenharia e Geral: uma tarefa do "
        "Programador entregue, com retentativas e laços; Estratégia e Rotina: uma chamada). "
        "Começa pela estimativa da API, corrigida pelo quanto os modelos medidos aqui erraram "
        "dela, e vai virando o custo medido nas fábricas do hub conforme o modelo é usado: "
        "● quase todo medido, ◐ metade, ○ quase só a estimativa. A faixa mostra a incerteza. "
        "A nota também se move pelo que o modelo entregou aqui. Entre parênteses, o preço por "
        "milhão de tokens"
        + (
            " nesta fábrica."
            if mix_source == "factory"
            else ", na proporção de todas as fábricas, enquanto esta não tem a sua."
        ),
        "profiles": profiles_out,
        "cost_basis": basis,
        "peak_note": PEAK_NOTE,
        "units": {
            c: {
                "tokens": round(st.tokens[c]),
                "source": st.source[c],
                "factor": cal[c].factor,
                "error": cal[c].error,
                "models": cal[c].models,
            }
            for c in task_cost.CLUSTERS
        },
        "calls_per_task": round(st.calls_per_task, 1),
        "stats_at": task_cost.stats_taken_at() if hub and unit_stats is None else None,
        "table": table,
    }


def unit_costs(
    entries: list[Entry], st: Any, efforts: dict[str, set[str]], known: set[str]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, tuple[float, float]]], dict[str, Any]]:
    """(cluster -> AA id -> `TaskCost`, cluster -> AA id -> (house factor on the score, its
    weight), cluster -> `Calibration`). Every entry of a base model learns from the factory's
    record for that model, while higher-effort entries (`(Max)`, `(High)`, `(Xhigh)`) also pay for
    the extra thinking tokens AA measured in `ttft * speed` above the base model's lightest entry.
    The prior prices at the API estimate (`price_est`, else AA's 3:1), never at the observed price:
    that one is the evidence."""
    from loompa.llm import task_cost

    by_base: dict[str, list[Entry]] = {}
    for e in entries:
        by_base.setdefault(e.base, []).append(e)
    extra_think: dict[str, float] = {}
    for grp in by_base.values():
        if len(grp) <= 1:
            continue
        ttfts = [e.ttft for e in grp if e.ttft is not None and e.ttft >= 0]
        min_ttft = min(ttfts) if ttfts else 0.0
        for e in grp:
            dt = max(0.0, (e.ttft or 0.0) - min_ttft)
            extra_think[e.aa_id] = dt * (e.speed or 0.0) * (e.price_out or 0.0) / 1_000_000

    by_entry: dict[str, dict[str, Any]] = {c: {} for c in task_cost.CLUSTERS}
    cal_entries: dict[str, dict[str, Any]] = {c: {} for c in task_cost.CLUSTERS}
    sent_by_base: dict[str, set[str]] = {}
    for cluster in task_cost.CLUSTERS:
        for model, rec in (st.real.get(cluster) or {}).items():
            aid = aa_id_of(model, known)
            if not aid:
                continue
            sent = efforts.get(model) or {""}
            sent_by_base[aid] = sent_by_base.get(aid, set()) | sent
            for e in entries:
                if aid in (e.aa_id, e.base):
                    by_entry[cluster].setdefault(e.aa_id, rec)
                    if e.effort in sent and not extra_think.get(e.aa_id):
                        cal_entries[cluster].setdefault(aid, (e.aa_id, rec))
    api = {e.aa_id: e.price_est or e.price_aa for e in entries}
    cal = {}
    for cluster in task_cost.CLUSTERS:
        pairs = [
            (rec.per_call, api[eid] * st.tokens[cluster] / 1_000_000)
            for eid, rec in cal_entries[cluster].values()
            if rec.priced >= task_cost.MIN_CALIBRATION and rec.per_call and api.get(eid)
        ]
        cal[cluster] = task_cost.calibrate(pairs)
    costs: dict[str, dict[str, Any]] = {}
    for cluster in task_cost.CLUSTERS:
        out = {}
        for e in entries:
            rec = by_entry[cluster].get(e.aa_id)
            think = extra_think.get(e.aa_id, 0.0)
            unmeasured_think = 0.0
            if rec is not None and think > 0:
                sent = sent_by_base.get(e.base) or {""}
                if e.effort not in sent:
                    sent_think = max(
                        (
                            extra_think.get(s.aa_id, 0.0)
                            for s in by_base.get(e.base, ())
                            if s.effort in sent
                        ),
                        default=0.0,
                    )
                    p1m = api.get(e.aa_id) or 0.0
                    base_prior = (p1m * st.tokens[cluster] / 1_000_000) * cal[cluster].factor
                    measured_extra = max(sent_think, max(0.0, (rec.per_call or 0.0) - base_prior))
                    unmeasured_think = max(0.0, think - measured_extra)
            c = task_cost.per_unit(
                cluster,
                api[e.aa_id],
                st,
                cal[cluster],
                rec,
                think_usd=think,
                unmeasured_think_usd=unmeasured_think,
            )
            if c is not None:
                out[e.aa_id] = c
        costs[cluster] = out
    scores = {c: _house_scores(entries, c, st, by_entry[c]) for c in task_cost.CLUSTERS}
    return costs, scores, cal


def _house_scores(
    entries: list[Entry], cluster: str, st: Any, records: dict[str, Any]
) -> dict[str, tuple[float, float]]:
    """AA id -> (factor on the score, weight): the done rate here over the hub's, raised to the
    house weight; `rank` multiplies each profile's own score by it."""
    from loompa.llm import task_cost

    out = {}
    for aid, rec in records.items():
        factor, w = task_cost.quality(1.0, cluster, st, rec)
        if w:
            out[aid] = (factor, w)
    return out


def model_table(result: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """OpenRouter id -> profile -> the numbers the ranking used for it (`suggest(...)["table"]`):
    every screen that shows a model shows these, so a list and the lightbulb never disagree."""
    return result.get("table") or {}


SNAPSHOT_KEY = "aa:suggestion"
ORDER_KEY = "aa:tier2_order"  # each profile's tier-2 order last shown (ADR-0066 hold band)


def last_order(store: Any) -> dict[str, list[str]]:
    try:
        return json.loads(store.get(ORDER_KEY) or "{}")
    except ValueError:
        return {}


def keep_order(store: Any, entries_result: dict[str, Any]) -> None:
    """Remember tier 2's order of each profile by base model, for the next ranking's hold."""
    base = {e.aa_id: e.base for e in parse(load().get("data") or [])}
    store.set(
        ORDER_KEY,
        json.dumps(
            {
                p["profile"]: [base.get(x["aa_id"], x["aa_id"]) for x in p["tier2"]]
                for p in entries_result["profiles"]
            }
        ),
    )


def _signature(result: dict[str, Any]) -> dict[str, list[str]]:
    """What a change notice compares: the first three of tiers 1 and 2 of each profile."""
    return {
        f"{p['profile']}.{t}": [x["name"] for x in p[t][:3]]
        for p in result["profiles"]
        for t in ("tier1", "tier2")
    }


async def weekly(ctx: Any) -> bool:
    """At engine start: a week-old AA list is fetched again (when the key is set), and the
    founder is told in the inbox when the top picks changed. Nothing in the factory changes:
    applying a suggestion is the founder's act (ADR-0011). True when a notice was sent."""
    from loompa.comms import FounderMessage, MessageKind

    tool = ctx.config.tools.artificial_analysis
    key = ctx.secrets.get(tool.api_key_env)
    if not key or not stale():
        return False
    try:
        await refresh(key, tool.base_url, timeout_s=20.0)
    except Exception:  # noqa: BLE001 - offline or refused: the old list stands
        return False
    from loompa.llm import task_cost

    task_cost.hub_stats(fresh=True)  # the factory's numbers move with the list: once a week
    result = suggest(
        ctx.config,
        mix=work_mix(ctx.store, ctx.slug, ctx.config),
        usage=token_costs(ctx.store, ctx.slug),
        hub=True,
        prev=last_order(ctx.store),
    )
    keep_order(ctx.store, result)
    now = _signature(result)
    before = ctx.store.get(SNAPSHOT_KEY)
    ctx.store.set(SNAPSHOT_KEY, json.dumps(now))
    if not before or json.loads(before) == now:
        return False
    old = json.loads(before)
    lines = []
    for key_, names in now.items():
        if old.get(key_) != names:
            profile, tier = key_.split(".")
            label = PROFILE_LABEL.get(profile, profile).split(" (")[0]
            lines.append(
                f"{label}, {tier.replace('tier', 'tier ')}: {', '.join(names) or '(nenhum)'}"
            )
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.INFO,
            sender="Master Loompa",
            title="A sugestão de modelos mudou nesta semana",
            context="A Artificial Analysis atualizou as notas, e os primeiros da sugestão mudaram:\n"
            + "\n".join(f"- {ln}" for ln in lines),
            impact="Nada mudou na fábrica. Veja a aba Sugestão de modelos nas Configurações e "
            "aplique o que quiser.",
            allow_free_text=False,
        )
    )
    ctx.emit("models.aa_changed", changed=len(lines))
    return True


