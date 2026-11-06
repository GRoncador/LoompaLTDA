"""The Image cluster: which image model fills each slot (plan 15.13, ADR-0040).

Text models are ranked by text benchmarks and billed per token; image models make pictures, are
billed per picture, have their own arena rating and their own API. So they get a cluster of their
own, with two slots:

| slot  | what for                                         | score                              |
|-------|--------------------------------------------------|------------------------------------|
| draft | exploring cheaply (flat pictures, many options)  | generation ELO per dollar          |
| final | the approved piece at high quality               | generation ELO, under a price cap  |

Sources: OpenRouter's image catalog (`GET /images/models` and each model's `/endpoints`, with the
price per picture) and Artificial Analysis' text-to-image and image-editing arenas (ELO), with the
same key as the text ratings. The governance of ADR-0011/0025 holds: this is a suggestion, the
founder applies it in the settings, never in the middle of a sprint.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

OPENROUTER = "https://openrouter.ai/api/v1"
# the free lists (the legacy /data/media/* answer 410 since 2026-11-04); they keep name, slug and
# elo, all the ranking reads
AA_PATHS = {
    "generation": "/media/text-to-image/models/free",
    "editing": "/media/image-editing/models/free",
}
TOKENS_PER_IMAGE = 1290  # a 1024x1024 picture billed per output token (OpenAI, Gemini)
CACHE_NAME = "image_catalog.json"
STALE_S = 7 * 24 * 3600


# The Designer asks only for an aspect ratio, so the provider draws at its default, about 1024 px:
# the price line of that size, not the cheapest one (Flux 3: 768 px US$ 0.041, 1k 0.048, 4k 0.607)
DEFAULT_VARIANTS = ("1k", "1024", "1024x1024", "1mp", "1 mp")
MIN_IMAGES = 5  # pictures made here before their real cost prices a model


def billing(pricing: list[dict[str, Any]]) -> str:
    """"image" when the output picture is billed per picture, "token" when per token."""
    units = {p.get("unit") for p in pricing or [] if p.get("billable") == "output_image"}
    return "image" if "image" in units else "token" if "token" in units else ""


def price_per_image(pricing: list[dict[str, Any]]) -> float | None:
    """One output picture at the size the factory gets (the 1k line when the model lists sizes),
    or per token times a 1k picture's tokens. None when it bills in a way not listed here."""
    per_image: list[tuple[str, float]] = []
    per_token = []
    for p in pricing or []:
        if p.get("billable") != "output_image" or not isinstance(p.get("cost_usd"), int | float):
            continue
        if p.get("unit") == "image":
            per_image.append((str(p.get("variant") or "").lower(), float(p["cost_usd"])))
        elif p.get("unit") == "token":
            per_token.append(float(p["cost_usd"]) * TOKENS_PER_IMAGE)
    default = [c for v, c in per_image if v in DEFAULT_VARIANTS]
    out = default or [c for _, c in per_image] or per_token
    return round(min(out), 4) if out else None


def observed_costs(store: Any, factory: str, days: int = 30) -> dict[str, tuple[int, float]]:
    """Model id -> (pictures, USD) the factory's Designer paid in the last `days`."""
    from datetime import UTC, datetime, timedelta

    end = datetime.now(UTC)
    rows = store.usage_window(factory, (end - timedelta(days=days)).isoformat(), end.isoformat())
    out: dict[str, tuple[int, float]] = {}
    for r in rows:
        if r.get("role") != "designer" or not r.get("cost_usd"):
            continue
        n, c = out.get(r["model"], (0, 0.0))
        out[r["model"]] = (n + 1, c + float(r["cost_usd"]))
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def match_elo(model_id: str, name: str, ratings: list[dict[str, Any]]) -> float | None:
    """The arena ELO of an OpenRouter image model: its slug or name, letters and digits only."""
    keys = {_norm(model_id.split("/", 1)[-1]), _norm(name.split(":", 1)[-1])}
    for r in ratings:
        cand = {_norm(str(r.get("slug") or "")), _norm(str(r.get("name") or ""))}
        if keys & cand and isinstance(r.get("elo"), int | float):
            return float(r["elo"])
    return None


async def fetch_openrouter(client: httpx.AsyncClient, base: str = OPENROUTER) -> list[dict]:
    models = (await client.get(f"{base}/images/models")).json().get("data") or []

    async def one(m: dict) -> dict:
        try:
            ends = (await client.get(f"{base}/images/models/{m['id']}/endpoints")).json()
            lines = [e.get("pricing") or [] for e in ends.get("endpoints") or []]
            prices = [price_per_image(p) for p in lines]
            price = min((p for p in prices if p is not None), default=None)
            billed = next((b for b in map(billing, lines) if b), "")
        except (httpx.HTTPError, ValueError):
            price, billed = None, ""
        params = m.get("supported_parameters") or {}
        return {
            "id": m["id"],
            "name": m.get("name") or m["id"],
            "price": price,
            "billing": billed,
            "references": int((params.get("input_references") or {}).get("max") or 0),
            "params": sorted(params),
            "vector": "vector" in m["id"] or "svg" in json.dumps(params.get("output_format", "")),
        }

    return list(await asyncio.gather(*(one(m) for m in models)))


async def fetch_ratings(client: httpx.AsyncClient, base: str, key: str) -> dict[str, list]:
    out: dict[str, list] = {}
    for kind, path in AA_PATHS.items():
        r = await client.get(base.rstrip("/") + path, headers={"x-api-key": key})
        r.raise_for_status()
        body = r.json()
        out[kind] = body.get("data") if isinstance(body, dict) else body
    return out


def rank(
    catalog: list[dict[str, Any]],
    ratings: dict[str, list],
    *,
    final_ceiling: float,
    observed: dict[str, tuple[int, float]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """The candidates of each slot, best first. A model with no price or no rating is left out:
    a suggestion is only as good as the numbers it stands on. A model the factory drew at least
    MIN_IMAGES pictures with is priced at what they really cost (Founder, 20/10); the list price
    stays beside it."""
    rows = []
    for m in catalog:
        if m.get("vector"):
            continue  # vectorising is a step in code; the vector model is its configured reserve
        elo = match_elo(m["id"], m["name"], ratings.get("generation") or [])
        n, paid = (observed or {}).get(m["id"], (0, 0.0))
        real = round(paid / n, 4) if n >= MIN_IMAGES and paid > 0 else None
        price = real or m.get("price")
        if elo is None or not price:
            continue
        edit = match_elo(m["id"], m["name"], ratings.get("editing") or [])
        rows.append(
            {
                **m,
                "price": price,
                "price_list": m.get("price"),
                "observed": real is not None,
                "observed_images": n if real is not None else 0,
                "elo": elo,
                "edit_elo": edit,
                "value": round(elo / price, 1),
            }
        )
    draft = sorted(rows, key=lambda r: -r["value"])[:8]
    final = sorted((r for r in rows if r["price"] <= final_ceiling), key=lambda r: -r["elo"])[:8]
    return {"draft": draft, "final": final}


def cache_path(home: Path) -> Path:
    return home / CACHE_NAME


def load(home: Path) -> dict[str, Any]:
    try:
        return json.loads(cache_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


async def refresh(
    home: Path,
    *,
    aa_key: str,
    aa_base: str,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    own = client is None
    client = client or httpx.AsyncClient(timeout=60)
    try:
        catalog = await fetch_openrouter(client)
        ratings = await fetch_ratings(client, aa_base, aa_key) if aa_key else {}
    finally:
        if own:
            await client.aclose()
    saved = {"fetched_at": time.time(), "catalog": catalog, "ratings": ratings}
    cache_path(home).parent.mkdir(parents=True, exist_ok=True)
    cache_path(home).write_text(json.dumps(saved), encoding="utf-8")
    return saved
