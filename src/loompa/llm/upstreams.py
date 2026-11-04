"""Which of a model's OpenRouter upstreams a call may go to (cost analysis of November, C1).

Two readings, both per model, neither touching the model list (ADR-0011):

1. **Price, before any call.** OpenRouter publishes each upstream's price for new input and for
   reading the prompt cache. A tool loop sends ~95% of its prompt from the cache, so an upstream
   whose cache read is dear costs far more per call than its input price says: Darkbloom served
   MiMo Flash at US$ 0.10/M input and 0.05/M cache read, about 5x DeepInfra's effective price in
   a loop. Upstreams past `PRICE_SLACK` times the best effective price are left out.
2. **Cache hits, call by call.** Two calls in a row of the same loop, model and upstream should
   read back from the cache everything the first one sent that the second sends again. An
   upstream that returns less than half of that, often, on several loops, is left out for a few
   days and measured again when it comes back (SP-034..039: Cohere/MiMo Flash missed 17-39% of
   such calls every day, DeepInfra/MiMo Flash about 1%).
"""

from __future__ import annotations

import collections
import math
from dataclasses import dataclass, field
from typing import Any

from loompa.llm.providers import upstream_slug

LOOP_CACHE_HIT = (
    0.95  # share of a tool loop's prompt read from the cache when the upstream keeps it
)
# output tokens per input token in the factory's calls: SP-039 sent 100M input and got 4.27M back
LOOP_OUTPUT_SHARE = 0.043
PRICE_SLACK = 1.5  # past this many times the best effective price, an upstream is left out
PRICES_TTL_S = 24 * 3600.0  # the prices are read again once a day
PRICES_RETRY_S = 3600.0  # after a failed read

MIN_REUSABLE = 4000  # tokens the upstream should have read back for a call to count
MAX_GAP_S = 300.0  # past this, the cache may simply have expired: the call does not count
BOARD_SIZE = 200  # the last valid calls per model and upstream
MIN_CALLS = 20
MIN_LOOPS = 3  # errors spread over this many loops: one bad loop does not condemn an upstream
ERROR_BAR = 0.10  # the lower bound of the error rate past which an upstream is left out
PROBATION_DAYS = (3, 6, 12, 24)  # how long each exclusion lasts, longer each time it falls again


def _number(value: Any) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def effective_price(pricing: dict[str, Any]) -> float | None:
    """US$ per token of a tool-loop call on this upstream: new input, cache reads and output in
    the proportions a loop has. An upstream with no cache-read price is read as one without a
    cache: every input token at full price."""
    prompt, completion = _number(pricing.get("prompt")), _number(pricing.get("completion"))
    if prompt is None or completion is None:
        return None
    cached = _number(pricing.get("input_cache_read"))
    read = prompt if cached is None else cached
    return prompt * (1 - LOOP_CACHE_HIT) + read * LOOP_CACHE_HIT + completion * LOOP_OUTPUT_SHARE


def _tool_endpoints(payload: Any) -> list[dict[str, Any]]:
    data = payload.get("data") if isinstance(payload, dict) else None
    entries = data.get("endpoints") if isinstance(data, dict) else None
    return [
        e
        for e in (entries if isinstance(entries, list) else [])
        if isinstance(e, dict) and "tools" in (e.get("supported_parameters") or [])
    ]


def upstreams_of(payload: Any) -> set[str]:
    """The upstreams (slugs) that serve the model with tools."""
    return {
        s
        for e in _tool_endpoints(payload)
        if (s := upstream_slug(str(e.get("provider_name") or "")))
    }


def price_outliers(payload: Any) -> dict[str, float]:
    """`GET /models/<id>/endpoints`: the upstreams (slugs) whose effective price is past
    `PRICE_SLACK` times the best one, with how many times. Only upstreams that take tools count,
    the only ones the factory's calls land on. Never all of them."""
    prices: dict[str, float] = {}
    for e in _tool_endpoints(payload):
        slug = upstream_slug(str(e.get("provider_name") or ""))
        price = effective_price(e.get("pricing") if isinstance(e.get("pricing"), dict) else {})
        if slug and price is not None:
            prices[slug] = min(price, prices.get(slug, price))
    best = min((p for p in prices.values() if p > 0), default=0.0)
    if not best:
        return {}
    out = {s: round(p / best, 2) for s, p in prices.items() if p > PRICE_SLACK * best}
    return {} if len(out) >= len(prices) else out


def wilson_low(errors: int, n: int, z: float = 1.645) -> float:
    """The lower bound of a one-sided 95% interval of `errors / n` (Wilson)."""
    if n <= 0:
        return 0.0
    p = errors / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - spread) / (1 + z * z / n))


@dataclass
class _Record:
    calls: collections.deque[tuple[bool, str]] = field(
        default_factory=lambda: collections.deque(maxlen=BOARD_SIZE)
    )


class CacheBoard:
    """The last valid calls of each (model, upstream): whether the upstream read back what it
    should have, and on which loop. One per panel process, so every factory it runs adds to it."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], _Record] = {}

    def record(self, model: str, upstream: str, loop: str, *, missed: bool) -> None:
        self._records.setdefault((model, upstream), _Record()).calls.append((missed, loop))

    def reset(self, model: str, upstream: str) -> None:
        """Back from an exclusion: measured again from zero."""
        self._records.pop((model, upstream), None)

    def upstreams(self, model: str) -> set[str]:
        return {u for (m, u) in self._records if m == model}

    def rate(self, model: str, upstream: str) -> tuple[int, int]:
        calls = self._records.get((model, upstream), _Record()).calls
        return sum(1 for missed, _ in calls if missed), len(calls)

    def bad(self, model: str, upstream: str) -> bool:
        """Enough valid calls, misses on several loops, and a miss rate surely above the bar."""
        calls = self._records.get((model, upstream), _Record()).calls
        missed = [loop for m, loop in calls if m]
        return (
            len(calls) >= MIN_CALLS
            and len(set(missed)) >= MIN_LOOPS
            and wilson_low(len(missed), len(calls)) > ERROR_BAR
        )


def reusable_tokens(
    before: list[tuple[int, int]], now: list[tuple[int, int]], input_tokens: int
) -> int:
    """The tokens of this call's prompt that the previous one of the loop already sent: its
    messages, as (hash, characters), identical from the first one on, as a share of this call's
    characters times its input tokens."""
    total = sum(c for _, c in now)
    if not total:
        return 0
    same = 0
    for (a, chars), (b, _) in zip(now, before, strict=False):
        if a != b:
            break
        same += chars
    return int(input_tokens * same / total)
