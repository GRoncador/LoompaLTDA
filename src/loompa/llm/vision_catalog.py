"""The vision slot of the Image cluster: which model reads pictures (plan: tier de leitura de imagem).

Today the UX Loompa's check of its own screens, the comparison of a built page with its approved
screen and the Designer's pick among drafts are skipped when no model sees ("looked": false).
This suggests the slot the way the other tiers are suggested, and the founder applies it in the
settings, never in the middle of a sprint (ADR-0011/0025):

1. **The factory's own measurement first.** A model run on the vision bench (`bench/vision.py`,
   real screens with known answers) is ranked by what it got right, then by cost per case.
2. **A benchmark otherwise.** Artificial Analysis has no vision benchmark in its API (MMMU-Pro
   is on its site only), so among the models OpenRouter says take images, the ranking uses AA's
   general intelligence index per price, said plainly: it does not measure reading a screen.

Sources are the caches the factory already keeps (AA's list, OpenRouter's catalogue): no network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

INDEX = "artificial_analysis_intelligence_index"
PICKS = 8
# Only models within this share of the best index are ranked by value: a cheap model that reads
# nothing right is not a bargain.
STRONG_SHARE = 0.8
BASIS_NOTE = {
    "bench": "Ordem pela bancada de visão da fábrica (telas reais com resposta conhecida).",
    "aa_index": "Ordem pelo índice geral da Artificial Analysis por preço, entre os modelos que "
    "aceitam imagem: ele não mede leitura de tela. Rode a bancada de visão para a fábrica medir.",
}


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


def _bench_key(oid: str) -> set[str]:
    return {oid, f"openrouter/{oid}"}


def suggest(
    aa_data: list[dict[str, Any]],
    catalog: list[dict[str, Any]],
    measured: dict[str, dict[str, Any]] | None = None,
    configured: list[str] | None = None,
) -> dict[str, Any]:
    """The vision slot's candidates, best first, and the basis of the order."""
    from loompa.llm import aa_rank

    entries = aa_rank.parse(aa_data)
    known = {e.aa_id for e in entries} | {e.base for e in entries}
    by_id = {e.aa_id: e for e in entries}
    by_base: dict[str, Any] = {}
    for e in entries:
        if INDEX in e.bench and (
            e.base not in by_base or e.bench[INDEX] > by_base[e.base].bench.get(INDEX, 0)
        ):
            by_base[e.base] = e
    measured = measured or {}
    rows = []
    for m in vision_models(catalog):
        aid = aa_rank.aa_id_of(m["openrouter_id"], known)
        entry = by_id.get(aid or "") or by_base.get(aid or "")
        index = entry.bench.get(INDEX) if entry else None
        bench = next((measured[k] for k in _bench_key(m["openrouter_id"]) if k in measured), None)
        blended = (3 * m["price_in"] + (m["price_out"] or m["price_in"])) / 4
        rows.append(
            {
                **m,
                "aa_index": round(index, 1) if index is not None else None,
                "value": round(index / blended, 1) if index is not None and blended else None,
                "bench": bench,
                "configured": m["openrouter_id"] in (configured or []),
            }
        )
    tested = [r for r in rows if r["bench"]]
    if tested:
        basis = "bench"
        ranked = sorted(
            tested,
            key=lambda r: (
                -r["bench"]["accuracy"],
                r["bench"]["invented"],
                r["bench"]["cost_per_case_usd"],
            ),
        )
    else:
        basis = "aa_index"
        rated = [r for r in rows if r["aa_index"] is not None]
        best = max((r["aa_index"] for r in rated), default=0)
        strong = [r for r in rated if r["aa_index"] >= STRONG_SHARE * best]
        ranked = sorted(strong, key=lambda r: -(r["value"] or 0))
    return {
        "basis": basis,
        "note": BASIS_NOTE[basis],
        "attribution": "Notas: Artificial Analysis (artificialanalysis.ai); preços: OpenRouter",
        "picks": ranked[:PICKS],
        "considered": len(rows),
    }


def suggest_cached(config: Any, home: Path | None = None, secrets: Any = None) -> dict[str, Any]:
    """`suggest` from the caches on disk: AA's list, OpenRouter's catalogue, the vision bench."""
    from loompa.bench.vision import measured
    from loompa.llm import aa_rank
    from loompa.llm.catalog import CATALOG_CACHE_DIR, CATALOG_CACHE_FILE

    try:
        catalog = json.loads((CATALOG_CACHE_DIR / CATALOG_CACHE_FILE).read_text())["data"]
    except (OSError, ValueError, KeyError, TypeError):
        catalog = []
    configured = [c.model for c in config.models.vision]
    out = suggest(aa_rank.load().get("data") or [], catalog, measured(home), configured=configured)
    # the providers that serve each pick, like the text clusters' suggestions (06/11)
    routes_of = aa_rank.provider_routes(config, secrets)
    for pick in out.get("picks") or []:
        pick["routes"] = routes_of(pick.get("openrouter_id"))
    return out
