"""The vision bench: which model reads the factory's screens right (plan: tier de leitura de imagem).

Artificial Analysis has no vision benchmark in its API, and MMMU-Pro (on its site) measures
academic reasoning over figures, not whether a screen lost its green background. So the choice
of the vision model is decided here, on the factory's own pictures with known answers
(`vision_cases/cases.json`): tamagotchi SP-018's screens that went wrong (greyed buttons, an LCD
with no background, a broken picture, an invisible field) and ones that went right, to catch a
difference made up. Each candidate answers each case with the prompts the UX Loompa uses in the
engine (`LOOK_SYSTEM`, `COMPARE_SYSTEM`), and the answer is scored in code: the verdict, a word
naming the real problem, no invented one. The report feeds the suggestion (`vision_catalog`):
the factory's measurement, when there is one, comes before any benchmark.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loompa.bench.cases import bench_dir
from loompa.bench.compare import _priced, parse_model
from loompa.config.schema import LoompaConfig
from loompa.llm import Message
from loompa.llm.providers import extract_json
from loompa.llm.router import ModelRouter

CASES_DIR = Path(__file__).parent / "vision_cases"
REPORT_PREFIX = "vision-"


@dataclass
class VisionCase:
    id: str
    kind: str  # look | compare
    pictures: list[str]
    story: str
    expect: bool | None
    mention_any: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    criteria: list[str] = field(default_factory=list)
    why: str = ""


@dataclass
class VisionRun:
    case: str
    model: str
    verdict: bool | None = None
    text: str = ""
    correct: bool = False
    named: bool = True  # the real problem was named (or none had to be)
    invented: bool = False
    cost_usd: float = 0.0
    ms: int = 0
    error: str = ""


def load_cases(folder: Path = CASES_DIR) -> list[VisionCase]:
    data = json.loads((folder / "cases.json").read_text(encoding="utf-8"))
    return [VisionCase(**c) for c in data["cases"]]


def _picture(case: VisionCase, folder: Path, out: Path) -> Path:
    """What the model sees: one screen to check, or the two side by side, as in the engine."""
    if case.kind == "look":
        return folder / case.pictures[0]
    from loompa.design.compare import side_by_side

    return side_by_side(folder / case.pictures[0], folder / case.pictures[1], out)


def messages_for(case: VisionCase, picture: Path) -> list[Message]:
    from loompa.agents.inspector import COMPARE_SYSTEM
    from loompa.agents.ux import LOOK_SYSTEM, _numbered, _png

    if case.kind == "look":
        system = LOOK_SYSTEM
        user = (
            f"# Story: {case.story}\n\n## Acceptance criteria\n{_numbered(case.criteria)}\n\n"
            "## The pictures, in order\n1. the screen at phone width\n"
        )
    else:
        system = COMPARE_SYSTEM
        user = (
            f"# Story: {case.story}\n\n## The picture\napproved screen on the left, built page on "
            "the right, at phone width\n\n## Code diff of the story's front-end files (excerpt)\n"
            "```diff\n(not given in this check)\n```\n"
        )
    return [Message("system", system), Message("user", user, images=[_png(picture)])]


def score(
    case: VisionCase, data: dict[str, Any] | None
) -> tuple[bool | None, str, bool, bool, bool]:
    """(verdict, text, correct, named, invented) of one answer, in code."""
    if not isinstance(data, dict):
        return None, "", False, False, False
    if case.kind == "look":
        issues = [
            str(i.get("problem") or "") for i in data.get("issues") or [] if isinstance(i, dict)
        ]
        verdict = bool(issues) or data.get("ok") is False
        text = " ".join(issues)
    else:
        verdict = bool(data.get("deviation"))
        text = " ".join(str(c) for c in data.get("changes") or [])
    low = text.lower()
    named = not case.mention_any or not verdict or any(w in low for w in case.mention_any)
    invented = any(w in low for w in case.avoid)
    right_verdict = case.expect is None or verdict == case.expect
    if case.expect is True:
        right_verdict = verdict and named
    return verdict, text, right_verdict and not invented, named, invented


async def run_one(
    router: ModelRouter, case: VisionCase, spec: str, folder: Path, tmp: Path
) -> VisionRun:
    run = VisionRun(case.id, spec)
    t0 = time.monotonic()
    try:
        picture = _picture(case, folder, tmp / f"{case.id}.png")
        routed = await router.complete(
            "ux",
            messages_for(case, picture),
            agent="bench",
            json_mode=True,
            max_tokens=3000,
            task="ux.vision_bench",
        )
        run.cost_usd = routed.cost_usd or _priced(router.config, routed)
        run.verdict, run.text, run.correct, run.named, run.invented = score(
            case, extract_json(routed.response.text or "")
        )
        if run.verdict is None:
            run.error = "no JSON in the answer"
    except Exception as exc:  # noqa: BLE001 - one failed case never stops the run
        run.error = f"{type(exc).__name__}: {exc}"[:300]
    run.ms = int((time.monotonic() - t0) * 1000)
    return run


def candidate(config: LoompaConfig, spec: str):
    """`provider:model` (as the prompt bench) or `provider/model` (as the settings show it); an
    id with no known provider in front is an OpenRouter one."""
    from loompa.config.schema import ModelCandidate

    head, sep, rest = spec.partition("/")
    if ":" in spec.split("/", 1)[0]:
        return parse_model(spec)
    if sep and (head in config.providers or head == "openrouter"):
        return ModelCandidate(provider=head, model=rest)
    return ModelCandidate(provider="openrouter", model=spec)


def spec_key(config: LoompaConfig, spec: str) -> str:
    cand = candidate(config, spec)
    return f"{cand.provider}/{cand.model}"


def pinned_vision(config: LoompaConfig, spec: str) -> LoompaConfig:
    """The factory's config with `spec` as its only vision model and no text reserve, so a
    model that cannot read the picture fails the case instead of passing it to another."""
    cfg = config.model_copy(deep=True)
    cand = candidate(config, spec)
    cfg.models.vision = [cand]
    cfg.models.tiers = {t: [cand.model_copy()] for t in ("tier1", "tier2", "tier3")}
    cfg.models.matrix = {}
    cfg.models.role_tasks = {}
    return cfg


async def run_bench(
    config: LoompaConfig,
    secrets: Any,
    models: list[str],
    *,
    cases: list[VisionCase] | None = None,
    folder: Path = CASES_DIR,
    providers: dict[str, Any] | None = None,
    work: Path,
) -> dict[str, Any]:
    cases = cases or load_cases(folder)
    work.mkdir(parents=True, exist_ok=True)
    runs: list[VisionRun] = []
    for spec in models:
        router = ModelRouter(pinned_vision(config, spec), secrets=secrets, providers=providers)
        key = spec_key(config, spec)
        runs += await asyncio.gather(*(run_one(router, c, key, folder, work) for c in cases))
    return {
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "cases": [c.id for c in cases],
        "results": summarize(runs, len(cases)),
        "runs": [asdict(r) for r in runs],
    }


def summarize(runs: list[VisionRun], n_cases: int) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for spec in dict.fromkeys(r.model for r in runs):
        mine = [r for r in runs if r.model == spec]
        answered = [r for r in mine if not r.error]
        out[spec] = {
            "correct": sum(r.correct for r in mine),
            "cases": n_cases,
            "accuracy": round(sum(r.correct for r in mine) / max(n_cases, 1), 3),
            "invented": sum(r.invented for r in mine),
            "errors": len(mine) - len(answered),
            "cost_usd": round(sum(r.cost_usd for r in mine), 5),
            "cost_per_case_usd": round(sum(r.cost_usd for r in mine) / max(len(mine), 1), 5),
            "seconds_per_case": round(sum(r.ms for r in mine) / 1000 / max(len(mine), 1), 1),
        }
    return out


def save(report: dict[str, Any], home: Path | None = None) -> Path:
    folder = bench_dir(home) / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    path = folder / f"{REPORT_PREFIX}{stamp}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def measured(home: Path | None = None) -> dict[str, dict[str, Any]]:
    """Every model's latest result on the vision bench, by model spec (`provider/model`): the
    factory's own measurement, which the suggestion puts before any benchmark."""
    folder = bench_dir(home) / "runs"
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(folder.glob(f"{REPORT_PREFIX}*.json")) if folder.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for spec, result in (data.get("results") or {}).items():
            out[spec] = {**result, "at": data.get("started", "")}  # newer runs replace older
    return out
