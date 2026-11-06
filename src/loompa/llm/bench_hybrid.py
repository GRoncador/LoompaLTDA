"""The benchmark list without Artificial Analysis Pro (plan 25.9, 06/11).

AA retired its free full list on 2026-11-04; the list with the benchmarks the profiles weigh
became Pro (US$ 499/month). The ranking keeps its method (the same profiles, weights, coverage
rule and index fill) and gets its numbers from free sources, each said per model and benchmark:

1. `aa`     — AA's own number: the last full list (04/11), kept as a frozen snapshot, and
              SciCode from Epoch AI's public data, which republishes AA's own SciCode runs.
2. `tbench` — Terminal-Bench 4.0's official leaderboard (tbench.ai), mapped onto AA's scale.
3. `tau`    — τ³-Banking's official leaderboard (taubench.com), mapped onto AA's scale.
4. `proxy`  — AA's coding and agentic indices from OpenRouter's catalogue, for SciCode and
              tau-banking, mapped the same way; counted at half weight in the coverage.
5. the intelligence index fills what is still missing, as before (`Entry.composite`).

A source enters a benchmark only while it agrees with AA where both measured the same model
(Pearson r >= MIN_R over >= MIN_PAIRS models, checked at every refresh): its number is moved onto
AA's scale by the straight line fitted on those models. AA's coding index was measured against
Terminal-Bench at r 0.45 and is not used for it. Prices, speeds and new models come from AA's
free list every week. Nothing here reads a page that needs a login or a paid plan.
"""

from __future__ import annotations

import csv
import html
import io
import json
import logging
import re
import statistics
import zipfile
from dataclasses import dataclass
from typing import Any

import httpx

log = logging.getLogger(__name__)

TBENCH_URL = "https://www.tbench.ai/leaderboard/terminal-bench/4.0"
TAU_URL = "https://taubench.com/leaderboard"
EPOCH_URL = "https://epoch.ai/data/benchmark_data.zip"
INDEX = "artificial_analysis_intelligence_index"
MIN_R = 0.8
MIN_PAIRS = 8
PROXY_WEIGHT = 0.5  # a benchmark taken from an index counts this much toward the coverage
# source -> the AA benchmark it stands for (the index ones read OpenRouter's catalogue)
ROUTES: dict[str, tuple[str, str]] = {
    "tbench": ("terminalbench_v4_0", "tbench"),
    "tau": ("tau_banking", "tau"),
    "proxy:coding_index": ("scicode", "proxy"),
    "proxy:agentic_index": ("tau_banking", "proxy"),
}
SOURCE_LABEL = {
    "aa": "Artificial Analysis",
    "tbench": "Terminal-Bench (tbench.ai)",
    "tau": "τ-bench (taubench.com)",
    "proxy": "índice da Artificial Analysis (OpenRouter)",
    "index": "índice de inteligência",
}
UA = {"User-Agent": "loompa-benchmarks/1.0 (weekly, one request per page)"}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


_TAG = re.compile(r"\(([^)]*)\)\s*$")


def _split(name: str) -> tuple[str, str]:
    """('claudeopus55', 'max') from 'Claude Opus 5.5 (Max)'."""
    m = _TAG.search(name)
    tag = m.group(1).strip().lower() if m else ""
    return _norm(name[: m.start()] if m else name), tag


def _effort(value: str | None) -> str:
    e = (value or "").strip().lower()
    return "non-reasoning" if e in ("none", "no reasoning") else e


class Index:
    """AA's models by name and effort, to place a leaderboard's "Opus 5.5" at "max"."""

    def __init__(self, models: list[dict[str, Any]]):
        self.by_base: dict[str, dict[str, dict[str, Any]]] = {}
        self.by_slug: dict[str, dict[str, Any]] = {}
        for m in models:
            base, tag = _split(str(m.get("name") or ""))
            self.by_base.setdefault(base, {})[tag] = m
            if m.get("slug"):
                self.by_slug[str(m["slug"])] = m

    def find(self, label: str, effort: str | None) -> dict[str, Any] | None:
        key = _norm(label)
        if not key:
            return None
        hits = [b for b in self.by_base if b == key or b.endswith(key)]
        if not hits:
            return None
        variants = self.by_base[min(hits, key=len)]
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


def parse_epoch_scicode(blob: bytes) -> dict[str, float]:
    """AA slug -> SciCode, from Epoch AI's zip (CC BY 4.0): AA's own runs, AA's scale."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = next((n for n in z.namelist() if n.endswith("scicode_external.csv")), None)
        if name is None:
            return {}
        text = z.read(name).decode("utf-8", errors="replace")
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        slug, score = (r.get("AA model slug") or "").strip(), (r.get("Score") or "").strip()
        if slug and score:
            try:
                out[slug] = float(score)
            except ValueError:
                continue
    return out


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

    @property
    def ok(self) -> bool:
        return self.r is not None and self.n >= MIN_PAIRS and self.r >= MIN_R

    def __call__(self, x: float) -> float:
        return max(0.0, min(1.0, self.slope * x + self.intercept))

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "bench": self.bench,
            "n": self.n,
            "r": round(self.r, 3) if self.r is not None else None,
            "slope": round(self.slope, 4),
            "intercept": round(self.intercept, 4),
            "used": self.ok,
        }


def fit(source: str, bench: str, pairs: list[tuple[float, float]]) -> Fit:
    """The straight line from a source's number to AA's, over the models both measured."""
    if len(pairs) < 3:
        return Fit(source, bench, len(pairs), None)
    xs, ys = zip(*pairs, strict=True)
    try:
        r = statistics.correlation(xs, ys)
        slope, intercept = statistics.linear_regression(xs, ys)
    except statistics.StatisticsError:
        return Fit(source, bench, len(pairs), None)
    return Fit(source, bench, len(pairs), r, slope, intercept)


# ------------------------------------------------------------------ the merge
def merge(
    snapshot: list[dict[str, Any]],
    free: list[dict[str, Any]],
    *,
    tbench: list[tuple[str, str, float]],
    tau: list[tuple[str, str, float]],
    scicode: dict[str, float],
    indices: dict[str, dict[str, float]],
    or_to_aa: Any,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The list `aa_rank.parse` reads, in AA's legacy shape, with `_sources` (benchmark ->
    source) on each model; and what was used, for the screen. `or_to_aa(openrouter_id, slugs)`
    names the AA slug an OpenRouter id stands for (`aa_rank.aa_id_of`)."""
    models: dict[str, dict[str, Any]] = {}
    for m in snapshot:
        if isinstance(m, dict) and m.get("slug"):
            row = json.loads(json.dumps(m))
            row["_sources"] = {
                k: "aa" for k, v in (row.get("evaluations") or {}).items() if v is not None
            }
            models[str(m["slug"])] = row
    added = 0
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
        index = (m.get("evaluations") or {}).get(INDEX)
        if index is not None:
            row.setdefault("evaluations", {})[INDEX] = index
            row["_sources"].setdefault(INDEX, "aa")
    rows = list(models.values())
    found = Index(rows)

    # AA's own SciCode runs (Epoch republishes them by AA slug): no mapping needed
    for slug, value in scicode.items():
        row = models.get(slug)
        if row is not None and (row.get("evaluations") or {}).get("scicode") is None:
            row.setdefault("evaluations", {})["scicode"] = value
            row["_sources"]["scicode"] = "aa"

    def measured(row: dict[str, Any], bench: str) -> float | None:
        if row["_sources"].get(bench) != "aa":
            return None
        v = (row.get("evaluations") or {}).get(bench)
        return float(v) if isinstance(v, int | float) else None

    fits: list[Fit] = []
    placed: dict[str, list[tuple[dict[str, Any], float]]] = {}
    for source, board in (("tbench", tbench), ("tau", tau)):
        bench = ROUTES[source][0]
        hits = []
        for label, effort, value in board:
            row = found.find(label, effort)
            if row is not None:
                hits.append((row, value))
        placed[source] = hits
    slugs = set(models)
    for oid, vals in indices.items():
        slug = or_to_aa(oid, slugs)
        row = models.get(slug) if slug else None
        if row is None:
            continue
        for key in ("coding_index", "agentic_index"):
            if key in vals:
                placed.setdefault(f"proxy:{key}", []).append((row, vals[key]))

    for source, hits in placed.items():
        bench, tag = ROUTES[source]
        f = fit(
            source, bench, [(x, y) for row, x in hits if (y := measured(row, bench)) is not None]
        )
        fits.append(f)
        if not f.ok:
            continue
        for row, x in hits:
            evals = row.setdefault("evaluations", {})
            have = row["_sources"].get(bench)
            # a direct measure (AA, then a leaderboard) is never replaced by an index
            if have == "aa" or (have and have != "proxy") or (have == "proxy" and tag == "proxy"):
                continue
            evals[bench] = round(f(x), 6)
            row["_sources"][bench] = tag
    counts: dict[str, int] = {}
    for row in rows:
        for tag in row["_sources"].values():
            counts[tag] = counts.get(tag, 0) + 1
    return rows, {"fits": [f.as_dict() for f in fits], "added": added, "values": counts}


async def fetch(client: httpx.AsyncClient) -> dict[str, Any]:
    """Each public source, one request each; a source that fails is left out, never the rest."""
    out: dict[str, Any] = {"tbench": [], "tau": [], "scicode": {}, "errors": []}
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
        out["scicode"] = parse_epoch_scicode(resp.content)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"epoch: {type(exc).__name__}")
    return out
