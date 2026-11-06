"""The benchmark list without Artificial Analysis Pro (plans 25.9 and 25.10, 06/11).

AA retired its free full list on 2026-11-04; the list with the benchmarks the profiles weigh
became Pro (US$ 499/month). The ranking keeps its method: the same five benchmarks ("slots"),
the same profile weights, the same coverage rule. What changed is where a slot's number comes
from. Every slot has an ordered set of estimators, every estimator a calibration onto AA's scale:

    slot                 AA itself     then the best-agreeing of
    terminalbench_v4_0   AA            Terminal-Bench 4.0 official · AA intelligence index ·
                                       AA engineering index
    scicode              AA, and AA's  AA coding index (OpenRouter) · AA strategy index
                         runs on Epoch
    lcr                  AA            GPQA Diamond (Epoch) · OTIS Mock AIME (Epoch)
    hle                  AA            AA engineering index · AA intelligence index · CritPt
                                       (Epoch)
    tau_banking          AA            τ³-Banking official · AA agentic index (OpenRouter) ·
                                       AA strategy index

All of them are free and updated: AA's free list (with a free key), OpenRouter's public
catalogue, Epoch AI's public zip (CC BY 4.0) and the two official leaderboards.

Calibration. A source's number is moved onto AA's scale by the straight line fitted over the
models both measured. With AA numbers at hand (the frozen 04/11 list, or Pro), the line is
fitted live every week; a factory that never had them uses the line shipped in
`bench_calibration.json`, fitted the same way on 2026-11-06 from AA's last full list. Only the
coefficients ship, never AA's data. A source enters only when its line agrees with AA (Pearson r
>= MIN_R over >= MIN_PAIRS models).

Evidence. AA's own number counts 1 toward a profile's coverage; an estimate counts r² of its
line (how much of AA's number it explains). A model takes, per slot, AA's number, else the
estimate with the highest r². The coverage rule (70% in engineering and general, 60% in
strategy and routine) then reads the same everywhere: a model ranks only when enough of its
score is measured or well predicted. The intelligence-index fill of `Entry.composite` stays as
the last resort and still counts nothing.
"""

from __future__ import annotations

import csv
import functools
import html
import io
import json
import logging
import re
import statistics
import zipfile
from dataclasses import dataclass
from importlib import resources
from typing import Any

import httpx

log = logging.getLogger(__name__)

TBENCH_URL = "https://www.tbench.ai/leaderboard/terminal-bench/4.0"
TAU_URL = "https://taubench.com/leaderboard"
EPOCH_URL = "https://epoch.ai/data/benchmark_data.zip"
INDEX = "artificial_analysis_intelligence_index"
MIN_R = 0.8
MIN_PAIRS = 8
EPOCH_FILES = {
    "epoch:gpqa": "gpqa_diamond.csv",
    "epoch:aime": "otis_mock_aime_2024_2025.csv",
    "epoch:critpt": "critpt_external.csv",
}
# slot -> the estimators that may stand for it, measured against AA on 2026-11-06 (r, models):
# Terminal-Bench official 0.95/26, intelligence index 0.955/105, engineering index 0.947/105;
# AA coding index 0.92/105, strategy index 0.86/115; GPQA 0.90/103, AIME 0.86/106; engineering
# index 0.92/98, intelligence 0.91/98, CritPt 0.90/164; τ³-Banking 0.94/13, agentic index
# 0.93/87, strategy index 0.90/58. AA's coding index against Terminal-Bench gave 0.45: left out.
ESTIMATORS: dict[str, tuple[str, ...]] = {
    "terminalbench_v4_0": ("tbench", "aafree:intelligence", "aafree:engineering"),
    "scicode": ("or:coding_index", "aafree:strategy", "aafree:intelligence"),
    "lcr": ("epoch:gpqa", "epoch:aime", "aafree:intelligence"),
    "hle": ("aafree:engineering", "aafree:intelligence", "epoch:critpt"),
    "tau_banking": ("tau", "or:agentic_index", "aafree:strategy", "aafree:intelligence"),
}
AA_FREE = {
    "aafree:intelligence": "artificial_analysis_intelligence_index",
    "aafree:engineering": "artificial_analysis_engineering_index",
    "aafree:strategy": "artificial_analysis_strategy_and_ops_index",
}
SOURCE_LABEL = {
    "tbench": "ranking oficial do Terminal-Bench (tbench.ai)",
    "tau": "ranking oficial do τ-bench (taubench.com)",
    "or:coding_index": "índice de programação da Artificial Analysis (OpenRouter)",
    "or:agentic_index": "índice de agente da Artificial Analysis (OpenRouter)",
    "aafree:intelligence": "índice de inteligência da Artificial Analysis",
    "aafree:engineering": "índice de engenharia da Artificial Analysis",
    "aafree:strategy": "índice de estratégia da Artificial Analysis",
    "epoch:gpqa": "GPQA Diamond (Epoch AI)",
    "epoch:aime": "OTIS Mock AIME (Epoch AI)",
    "epoch:critpt": "CritPt (Epoch AI)",
}
UA = {"User-Agent": "loompa-benchmarks/1.0 (weekly, one request per page)"}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


_TAG = re.compile(r"\(([^)]*)\)\s*$")
_OFF = {"none", "off", "no reasoning", "nonreasoning", "non-reasoning"}


def _split(name: str) -> tuple[str, str]:
    """('claudeopus55', 'max') from 'Claude Opus 5.5 (Max)'."""
    m = _TAG.search(name)
    tag = m.group(1).strip().lower() if m else ""
    return _norm(name[: m.start()] if m else name), tag


def _effort(value: str | None) -> str:
    e = (value or "").strip().lower()
    return "non-reasoning" if e in _OFF else "" if e == "unknown" else e


class Index:
    """AA's models by name and effort, to place a leaderboard's "Opus 5.5" at "max"."""

    def __init__(self, models: list[dict[str, Any]]):
        self.by_base: dict[str, dict[str, dict[str, Any]]] = {}
        for m in models:
            base, tag = _split(str(m.get("name") or ""))
            self.by_base.setdefault(base, {})[tag] = m
        self._bases = sorted(self.by_base, key=len)

    def find(self, label: str, effort: str | None) -> dict[str, Any] | None:
        key = _norm(label)
        if not key:
            return None
        hits = [b for b in self._bases if b == key] or [b for b in self._bases if b.endswith(key)]
        if not hits:
            return None
        variants = self.by_base[hits[0]]
        e = _effort(effort)
        if e in variants:
            return variants[e]
        return variants.get("") if len(variants) == 1 or "" in variants else None


# ------------------------------------------------------------------ the sources, parsed
def parse_tbench(page: str) -> list[tuple[str, str, float]]:
    """(model, effort, resolution 0-1) of each Terminal-Bench 4.0 row: the page carries its
    rows as JSON inside the Next.js payload."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', page, re.S)
    blob = "".join(json.loads(f'"{c}"') for c in chunks)
    at = blob.find('"rows":[')
    if at < 0:
        return []
    rows, _ = json.JSONDecoder().raw_decode(blob[at + 7 :])
    out = []
    for r in rows if isinstance(rows, list) else []:
        md, metrics = r.get("metadata") or {}, r.get("metrics") or {}
        label = (md.get("model_display") or {}).get("label")
        acc = metrics.get("accuracy")
        if label and isinstance(acc, int | float):
            out.append((str(label), str(md.get("reasoning_effort") or ""), float(acc) / 100))
    return out


def _cells(row: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
        for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
    ]


def parse_tau(page: str) -> list[tuple[str, str, float]]:
    """(model, effort, pass^1 0-1) of τ³-Banking's table, the first one on the page."""
    tables = re.findall(r"<table.*?</table>", page, re.S)
    if not tables:
        return []
    rows = re.findall(r"<tr.*?</tr>", tables[0], re.S)
    head = _cells(rows[0]) if rows else []
    try:
        model_at = head.index("Model")
        effort_at = head.index("Reasoning")
        score_at = next(i for i, h in enumerate(head) if h.startswith("Pass^1"))
    except (ValueError, StopIteration):
        return []
    out = []
    for row in rows[1:]:
        c = _cells(row)
        if len(c) <= max(model_at, effort_at, score_at):
            continue
        m = re.match(r"([\d.]+)%", c[score_at])
        if m:
            out.append((c[model_at], c[effort_at], float(m.group(1)) / 100))
    return out


_SCORE_COLS = ("Score", "mean_score", "Accuracy", "Accuracy mean")


def _epoch_rows(text: str) -> list[tuple[str, str, float]]:
    """(model, effort, score) of one Epoch CSV: "glm-5.3_max" is GLM-5.3 at max."""
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        col = next((c for c in _SCORE_COLS if (r.get(c) or "").strip()), None)
        version = (r.get("Model version") or "").strip()
        if not col or not version:
            continue
        try:
            value = float(r[col])
        except ValueError:
            continue
        base, _, effort = version.partition("_")
        out.append((base, effort, value))
    return out


def parse_epoch(blob: bytes) -> dict[str, Any]:
    """From Epoch AI's zip (CC BY 4.0): AA slug -> SciCode (AA's own runs, AA's scale), and the
    rows of each file in `EPOCH_FILES`."""
    out: dict[str, Any] = {"scicode": {}}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = {n.rsplit("/", 1)[-1]: n for n in z.namelist()}

        def read(name: str) -> str:
            return z.read(names[name]).decode("utf-8", errors="replace") if name in names else ""

        for r in csv.DictReader(io.StringIO(read("scicode_external.csv"))):
            slug, score = (r.get("AA model slug") or "").strip(), (r.get("Score") or "").strip()
            if slug and score:
                try:
                    out["scicode"][slug] = float(score)
                except ValueError:
                    continue
        for key, name in EPOCH_FILES.items():
            out[key] = _epoch_rows(read(name))
    return out


def parse_epoch_scicode(blob: bytes) -> dict[str, float]:
    return parse_epoch(blob)["scicode"]


def or_indices(catalog: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """OpenRouter id -> AA's coding/agentic index as OpenRouter's catalogue carries it."""
    out: dict[str, dict[str, float]] = {}
    for item in catalog:
        aa = ((item.get("benchmarks") or {}).get("artificial_analysis")) or {}
        vals = {k: float(v) for k, v in aa.items() if isinstance(v, int | float)}
        if vals and item.get("id"):
            out[str(item["id"])] = vals
    return out


# ------------------------------------------------------------------ calibration
@dataclass
class Fit:
    source: str
    bench: str
    n: int
    r: float | None
    slope: float = 1.0
    intercept: float = 0.0
    origin: str = "live"  # "live" (fitted this week) or "shipped" (bench_calibration.json)

    @property
    def ok(self) -> bool:
        return self.r is not None and self.n >= MIN_PAIRS and self.r >= MIN_R

    @property
    def evidence(self) -> float:
        """How much of AA's number the estimate explains: what it counts toward coverage."""
        return round(self.r**2, 3) if self.ok and self.r is not None else 0.0

    def __call__(self, x: float) -> float:
        return max(0.0, min(1.0, self.slope * x + self.intercept))

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "bench": self.bench,
            "n": self.n,
            "r": round(self.r, 3) if self.r is not None else None,
            "slope": round(self.slope, 6),
            "intercept": round(self.intercept, 6),
            "used": self.ok,
            "origin": self.origin,
        }


def fit(source: str, bench: str, pairs: list[tuple[float, float]]) -> Fit:
    """The straight line from a source's number to AA's, over the models both measured."""
    if len(pairs) < 3:
        return Fit(source, bench, len(pairs), None)
    xs, ys = zip(*pairs, strict=True)
    try:
        r = statistics.correlation(xs, ys)
        sx, sy = statistics.stdev(xs), statistics.stdev(ys)
    except statistics.StatisticsError:
        return Fit(source, bench, len(pairs), None)
    if not sx:
        return Fit(source, bench, len(pairs), None)
    # reduced major axis, not least squares: the estimate keeps AA's spread. A least-squares line
    # pulls every estimate toward the mean (by r), so a middling model filled from an index scored
    # 4-5 points above where AA had measured models like it (measured on 06/11)
    slope = (1 if r >= 0 else -1) * sy / sx
    intercept = statistics.fmean(ys) - slope * statistics.fmean(xs)
    return Fit(source, bench, len(pairs), r, slope, intercept)


@functools.cache
def _calibration() -> dict[str, Any]:
    """`bench_calibration.json`, shipped with the code ({} when it is missing or unreadable)."""
    try:
        return json.loads(
            resources.files("loompa.llm").joinpath("bench_calibration.json").read_text("utf-8")
        )
    except (OSError, ValueError):
        return {}


def shipped() -> dict[tuple[str, str], Fit]:
    """The lines fitted on 2026-11-06 from AA's last full list (`calibrate`, committed)."""
    raw = _calibration()
    out = {}
    for f in raw.get("fits", []):
        out[(f["source"], f["bench"])] = Fit(
            f["source"], f["bench"], f["n"], f["r"], f["slope"], f["intercept"], "shipped"
        )
    return out


# ------------------------------------------------------------------ the merge
def _rows(
    models: dict[str, dict[str, Any]],
    *,
    tbench: list[tuple[str, str, float]],
    tau: list[tuple[str, str, float]],
    epoch: dict[str, Any],
    indices: dict[str, dict[str, float]],
    free_index: dict[str, dict[str, float]],
    or_to_aa: Any,
) -> dict[str, list[tuple[dict[str, Any], float]]]:
    """source -> (AA model, the source's number) for every model the source names."""
    found = Index(list(models.values()))
    placed: dict[str, list[tuple[dict[str, Any], float]]] = {}

    def board(key: str, rows: list[tuple[str, str, float]]) -> None:
        hits = []
        for label, effort, value in rows:
            row = found.find(label, effort)
            if row is not None:
                hits.append((row, value))
        placed[key] = hits

    board("tbench", tbench)
    board("tau", tau)
    for key in EPOCH_FILES:
        board(key, epoch.get(key) or [])
    slugs = set(models)
    for oid, vals in indices.items():
        slug = or_to_aa(oid, slugs)
        row = models.get(slug) if slug else None
        if row is None:
            continue
        for key in ("coding_index", "agentic_index"):
            if key in vals:
                placed.setdefault(f"or:{key}", []).append((row, vals[key]))
    for key, field_ in AA_FREE.items():
        placed[key] = [
            (models[slug], vals[field_])
            for slug, vals in free_index.items()
            if slug in models and field_ in vals
        ]
    return placed


def merge(
    snapshot: list[dict[str, Any]],
    free: list[dict[str, Any]],
    *,
    tbench: list[tuple[str, str, float]],
    tau: list[tuple[str, str, float]],
    scicode: dict[str, float],
    indices: dict[str, dict[str, float]],
    or_to_aa: Any,
    epoch: dict[str, Any] | None = None,
    calibration: dict[tuple[str, str], Fit] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The list `aa_rank.parse` reads, in AA's legacy shape, with `_sources` (slot -> "aa" or
    the estimator) and `_evidence` (slot -> what it counts toward coverage) on each model; and
    what was used, for the screen. `snapshot` may be empty (a factory that never had AA's full
    list): the lines then come from `calibration` (the shipped ones by default)."""
    shipped_fits = shipped() if calibration is None else calibration
    models: dict[str, dict[str, Any]] = {}
    for m in snapshot:
        if isinstance(m, dict) and m.get("slug"):
            row = json.loads(json.dumps(m))
            row["_sources"] = {
                k: "aa" for k, v in (row.get("evaluations") or {}).items() if v is not None
            }
            models[str(m["slug"])] = row
    added = 0
    free_index: dict[str, dict[str, float]] = {}
    for m in free:
        if not isinstance(m, dict) or not m.get("slug"):
            continue
        slug = str(m["slug"])
        row = models.get(slug)
        if row is None:
            row = {**m, "evaluations": {}, "_sources": {}}
            models[slug] = row
            added += 1
        for k in ("pricing", "release_date", "name"):
            if m.get(k):
                row[k] = m[k]
        for k in ("median_output_tokens_per_second", "median_time_to_first_token_seconds"):
            if m.get(k) is not None:
                row[k] = m[k]
        evals = {
            k: float(v)
            for k, v in (m.get("evaluations") or {}).items()
            if isinstance(v, int | float)
        }
        free_index[slug] = evals
        if INDEX in evals:
            row.setdefault("evaluations", {})[INDEX] = evals[INDEX]
            row["_sources"].setdefault(INDEX, "aa")
    # AA's own SciCode runs (Epoch republishes them by AA slug): AA's number, no line
    for slug, value in scicode.items():
        row = models.get(slug)
        if row is not None and (row.get("evaluations") or {}).get("scicode") is None:
            row.setdefault("evaluations", {})["scicode"] = value
            row["_sources"]["scicode"] = "aa"
    placed = _rows(
        models,
        tbench=tbench,
        tau=tau,
        epoch=epoch or {},
        indices=indices,
        free_index=free_index,
        or_to_aa=or_to_aa,
    )

    def measured(row: dict[str, Any], bench: str) -> float | None:
        if row["_sources"].get(bench) != "aa":
            return None
        v = (row.get("evaluations") or {}).get(bench)
        return float(v) if isinstance(v, int | float) else None

    fits: dict[tuple[str, str], Fit] = {}
    for bench, sources in ESTIMATORS.items():
        for source in sources:
            pairs = [
                (x, y)
                for row, x in placed.get(source, [])
                if (y := measured(row, bench)) is not None
            ]
            live = fit(source, bench, pairs)
            ship = shipped_fits.get((source, bench))
            # the shipped line stands in only when there is too little to fit here; a source
            # that has the models and disagrees with AA this week stays out, whatever it did
            # before (it may have changed its scale)
            enough = live.n >= MIN_PAIRS
            fits[(source, bench)] = live if enough or ship is None or not ship.ok else ship
    # per model and slot: AA's number, else the estimate with the most evidence
    for bench, sources in ESTIMATORS.items():
        best: dict[str, tuple[float, float, str]] = {}  # slug -> (evidence, value, source)
        for source in sources:
            f = fits[(source, bench)]
            if not f.ok:
                continue
            for row, x in placed.get(source, []):
                if row["_sources"].get(bench) == "aa":
                    continue
                slug = str(row["slug"])
                if slug not in best or f.evidence > best[slug][0]:
                    best[slug] = (f.evidence, round(f(x), 6), source)
        for slug, (ev, value, source) in best.items():
            row = models[slug]
            row.setdefault("evaluations", {})[bench] = value
            row["_sources"][bench] = source
            row.setdefault("_evidence", {})[bench] = ev
    rows = list(models.values())
    counts: dict[str, int] = {}
    for row in rows:
        for tag in row["_sources"].values():
            counts[tag] = counts.get(tag, 0) + 1
    return rows, {
        "fits": [f.as_dict() for f in fits.values()],
        "added": added,
        "values": counts,
        "anchored": any(f.origin == "live" and f.ok for f in fits.values()),
    }


# what a profile's score divides by stays a measured number: an estimate is never the best
MEASURED = ("aa", "tbench", "tau")


def reference_best() -> dict[str, float]:
    """Each slot's best AA-measured number on 2026-11-06 (shipped): the floor of the divisor, so
    a factory without AA's full list scores on the same scale as one with it."""
    raw = _calibration()
    return {k: float(v) for k, v in (raw.get("reference_best") or {}).items()}


def calibrate(merged_used: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """What `bench_calibration.json` holds: the live lines that passed and each slot's best
    AA-measured number, from a list built with AA's full numbers at hand. Never AA's data."""
    best: dict[str, float] = {}
    for row in rows:
        for bench in ESTIMATORS:
            v = (row.get("evaluations") or {}).get(bench)
            if row["_sources"].get(bench) == "aa" and isinstance(v, int | float):
                best[bench] = max(best.get(bench, 0.0), float(v))
    fill: dict[str, dict[str, float]] = {}
    for bench in ESTIMATORS:
        pairs = [
            (float(ev[INDEX]), float(ev[bench]))
            for row in rows
            if row["_sources"].get(bench) == "aa"
            and isinstance((ev := row.get("evaluations") or {}).get(INDEX), int | float)
            and isinstance(ev.get(bench), int | float)
        ]
        f = fit("index", bench, pairs)
        if f.r is not None:
            fill[bench] = {
                "slope": round(f.slope, 6),
                "intercept": round(f.intercept, 6),
                "r": round(f.r, 3),
                "n": f.n,
            }
    return {
        "fitted_on": "2026-11-06",
        "method": "reduced major axis (AA's mean and spread) over the models both measured",
        "fits": [f for f in merged_used["fits"] if f["used"] and f["origin"] == "live"],
        "reference_best": {k: round(v, 6) for k, v in sorted(best.items())},
        "index_fill": fill,
    }


def index_fill() -> dict[str, tuple[float, float]]:
    """bench -> the line from the intelligence index to it (shipped): the last resort's fill,
    on the benchmark's own scale. It still counts nothing toward coverage."""
    raw = _calibration()
    return {
        k: (float(v["slope"]), float(v["intercept"]))
        for k, v in (raw.get("index_fill") or {}).items()
    }


async def fetch(client: httpx.AsyncClient) -> dict[str, Any]:
    """Each public source, one request each; a source that fails is left out, never the rest."""
    out: dict[str, Any] = {"tbench": [], "tau": [], "scicode": {}, "epoch": {}, "errors": []}
    for key, url, parse in (
        ("tbench", TBENCH_URL, parse_tbench),
        ("tau", TAU_URL, parse_tau),
    ):
        try:
            resp = await client.get(url, headers=UA, timeout=30.0, follow_redirects=True)
            resp.raise_for_status()
            out[key] = parse(resp.text)
        except Exception as exc:  # noqa: BLE001 - one source down never stops the others
            out["errors"].append(f"{key}: {type(exc).__name__}")
    try:
        resp = await client.get(EPOCH_URL, headers=UA, timeout=60.0, follow_redirects=True)
        resp.raise_for_status()
        out["epoch"] = parse_epoch(resp.content)
        out["scicode"] = out["epoch"]["scicode"]
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"epoch: {type(exc).__name__}")
    return out
