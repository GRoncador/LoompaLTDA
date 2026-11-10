"""The vision slot of the Image cluster: which model reads pictures (plan: tier de leitura de imagem).

Today the UX Loompa's check of its own screens, the comparison of a built page with its approved
screen and the Designer's pick among drafts are skipped when no model sees ("looked": false).
This suggests the slot the way the other tiers are suggested, and the founder applies it in the
settings, never in the middle of a sprint (ADR-0011/0025).

The rule works for any factory and any founder, with no measurement of their own (Founder, 10/11:
the list had shrunk to the models the vision bench had run, and a new model never came in):

1. **Candidates from the API:** the models OpenRouter's catalogue says take a picture and answer
   in text. A new model that reads images comes in as soon as the catalogue lists it.
2. **Order by the benchmark's tier-2 shape:** the factory's own ranking of the general cluster
   (AA plus the hybrid sources, cost per unit learned from the hub, ADR-0066), among those
   models: the ones within `FLOOR_SHARE` of the best score, by points per dollar. No API rates
   reading a screen (AA's list has no vision benchmark), so a general score stands in for it,
   said plainly in the note. The floor is lower than the text tiers' because reading a screen
   saturates early: on the vision bench of 10/11, models from score 48 to 94 all got 6-8 of 8
   right, and the same model went from 8/8 to 6/8 by changing its route (noise, not skill).
   Tier 2's 75% would have left out a model that got 8/8 at score 67.
3. **The vision bench, when it ran, is a brake, not the list:** a model that missed more than one
   case in four, or reported a problem the screen did not have, drops below the others. The
   same model measured through different providers is pooled.

Sources are the caches the factory already keeps (AA's list, OpenRouter's catalogue): no network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROFILE = "general"
PICKS = 10
# share of the best general score a reader must reach (see 2. above: the bench's lowest passing
# model sat at half the best score)
FLOOR_SHARE = 0.5
# the bench's brake: below this share of right cases, or with an invented problem
BENCH_PASS = 0.75
NOTE = (
    "Modelos que aceitam imagem (catálogo da OpenRouter), na regra do Tier 2 do benchmark geral: "
    "os de nota a partir de {floor}% da melhor, por pontos por dólar (ler tela satura cedo). Nenhuma API mede leitura de tela, "
    "então a nota geral faz as vezes dela. A bancada de visão, quando rodou, só rebaixa quem "
    "errou nela."
)


NO_VISION = (
    "A fábrica está sem visão: nenhum modelo lê imagem, então o UX não olha as próprias telas e "
    "ninguém compara a página construída com a aprovada por imagem (a conferência em código "
    "continua). Escolha um modelo em Configurações › Modelos e papéis › Imagem › Leitura, ou veja "
    "a sugestão com `loompa models vision`."
)


def lacks_vision(config: Any) -> bool:
    """Screens come before code and no model reads them: worth telling the founder."""
    return config.design.gate != "off" and not config.models.vision


def takes_images(item: dict[str, Any]) -> bool:
    arch = item.get("architecture") or {}
    return "image" in (arch.get("input_modalities") or []) and "text" in (
        arch.get("output_modalities") or ["text"]
    )


def _per_million(value: Any) -> float | None:
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return round(price * 1_000_000, 4) if price > 0 else None


def vision_models(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """OpenRouter models that take a picture and answer in text, with their prices per million
    tokens; free and routing aliases left out (a check that silently degrades is no check)."""
    out = []
    for item in catalog:
        oid = str(item.get("id") or "")
        if not oid or ":" in oid or oid.startswith("~") or not takes_images(item):
            # `:free` degrades silently and `:batch` answers hours later: neither checks a screen
            continue
        pricing = item.get("pricing") or {}
        inp, outp = _per_million(pricing.get("prompt")), _per_million(pricing.get("completion"))
        if inp is None:
            continue
        out.append(
            {
                "openrouter_id": oid,
                "name": str(item.get("name") or oid),
                "price_in": inp,
                "price_out": outp,
                "price_image": _per_million(pricing.get("image")),
            }
        )
    return out


def _tail(model: str) -> str:
    return model.rsplit("/", 1)[-1].lower()


def _pooled(measured: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """One record per model, whatever provider ran it (`openrouter/x/m`, `opencode_go/m`)."""
    out: dict[str, dict[str, Any]] = {}
    for key, b in measured.items():
        have = out.setdefault(
            _tail(key), {"correct": 0, "cases": 0, "invented": 0, "_cost": 0.0, "routes": []}
        )
        have["correct"] += b["correct"]
        have["cases"] += b["cases"]
        have["invented"] += b["invented"]
        have["_cost"] += b["cost_per_case_usd"] * b["cases"]
        have["routes"].append(key)
    for have in out.values():
        cases = have["cases"] or 1
        have["accuracy"] = have["correct"] / cases
        have["cost_per_case_usd"] = round(have.pop("_cost") / cases, 6)
    return out


def _failed(bench: dict[str, Any] | None) -> bool:
    return bool(bench) and (bench["accuracy"] < BENCH_PASS or bench["invented"] > 0)


def suggest(
    table: dict[str, dict[str, dict[str, Any]]],
    catalog: list[dict[str, Any]],
    measured: dict[str, dict[str, Any]] | None = None,
    configured: list[str] | None = None,
    floor_share: float = FLOOR_SHARE,
) -> dict[str, Any]:
    """The vision slot's candidates, best first. `table`: OpenRouter id -> profile -> the
    benchmark's numbers (`aa_rank.suggest()["table"]`)."""
    pooled = _pooled(measured or {})
    rows = []
    for m in vision_models(catalog):
        rated = (table.get(m["openrouter_id"]) or {}).get(PROFILE)
        if not rated or rated.get("score") is None:
            continue
        rows.append(
            {
                **m,
                "score": rated["score"],
                "task_usd": rated.get("task_usd"),
                "task_basis": rated.get("task_basis") or "",
                "unit": rated.get("unit") or "",
                "value": rated.get("task_value"),
                "bench": pooled.get(_tail(m["openrouter_id"])),
                "configured": m["openrouter_id"] in (configured or []),
            }
        )
    best = max((r["score"] for r in rows), default=0)
    strong = [r for r in rows if r["score"] >= floor_share * best]
    ranked = sorted(
        strong,
        key=lambda r: (_failed(r["bench"]), r["value"] is None, -(r["value"] or 0), -r["score"]),
    )
    return {
        "basis": "ranking",
        "note": NOTE.format(floor=round(floor_share * 100)),
        "attribution": "Notas: Artificial Analysis (artificialanalysis.ai) e fontes do benchmark; "
        "quem aceita imagem: OpenRouter",
        "picks": ranked[:PICKS],
        "considered": len(rows),
    }


def suggest_cached(config: Any, home: Path | None = None, secrets: Any = None) -> dict[str, Any]:
    """`suggest` from the caches on disk: the benchmark's ranking, OpenRouter's catalogue, the
    vision bench."""
    from loompa.bench.vision import measured
    from loompa.llm import aa_rank
    from loompa.llm.catalog import CATALOG_CACHE_DIR, CATALOG_CACHE_FILE

    try:
        catalog = json.loads((CATALOG_CACHE_DIR / CATALOG_CACHE_FILE).read_text())["data"]
    except (OSError, ValueError, KeyError, TypeError):
        catalog = []
    ranking = aa_rank.suggest(config, catalog=catalog, hub=True, secrets=secrets)
    configured = [c.model for c in config.models.vision]
    out = suggest(
        ranking.get("table") or {},
        catalog,
        measured(home),
        configured=configured,
    )
    # the providers that serve each pick, like the text clusters' suggestions (06/11)
    routes_of = aa_rank.provider_routes(config, secrets)
    basis = aa_rank.cost_basis(config, secrets)
    for pick in out.get("picks") or []:
        pick["routes"] = routes_of(pick.get("openrouter_id"))
        aa_rank.price_routes(pick["routes"], pick.get("task_usd"), basis)
    out["cost_basis"] = basis
    return out
