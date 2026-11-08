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
REWRITE_NOISE = 0.02  # a rewritten part below this share of the prompt is rounding, not a rewrite
MAX_GAP_S = 300.0  # past this, the cache may simply have expired: the call does not count
BOARD_SIZE = 200  # the last valid calls per model and upstream
MIN_CALLS = 20
MIN_LOOPS = 3  # errors spread over this many loops: one bad loop does not condemn an upstream
ERROR_BAR = 0.10  # the lower bound of the mean cache loss past which an upstream is left out
# C1 measures the share lost on every call, not a miss: a loss every upstream of the model shows
# is the model's or the prompt's, and leaving one out moves the call to another that loses as much.
# Only a loss this much above the best measured peer's mean condemns an upstream.
PEER_MARGIN = 0.10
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


def upstream_prices(payload: Any) -> dict[str, tuple[float, float]]:
    """`GET /models/<id>/endpoints`: each upstream's (slug) US$ per token of new input and of a
    cache read; an upstream with no cache-read price reads at the full input price."""
    out: dict[str, tuple[float, float]] = {}
    for e in _tool_endpoints(payload):
        slug = upstream_slug(str(e.get("provider_name") or ""))
        pricing = e.get("pricing") if isinstance(e.get("pricing"), dict) else {}
        prompt = _number(pricing.get("prompt"))
        if not slug or prompt is None:
            continue
        cached = _number(pricing.get("input_cache_read"))
        out[slug] = (prompt, prompt if cached is None else cached)
    return out


def cache_loss(
    last: tuple[str, str, int, float, str] | None,
    now: tuple[str, str, int, float, str],
    reusable: int,
    cached: int,
    extended: bool | None = None,
) -> dict[str, int]:
    """Why a call paid full price for prompt tokens the cache should have served, in tokens by
    cause (cost analysis of November, 2.6 and C0). `last` and `now` are (model, upstream, input
    tokens, time, loop) of the session's previous call and of this one; `reusable` is the prompt
    this call shares with the previous one, message for message (`reusable_tokens`);
    `extended` says, from the messages themselves, whether this prompt starts with every message
    the previous one sent (None: judged from the tokens alone).

    - `first`: the first call of a tool loop (marked, 0 tokens): its cache share is the measure.
    - `switched`: another model or upstream served it: it had none of the loop's cache.
    - `expired`: more than `MAX_GAP_S` since the previous call: the cache may simply be gone.
    - `upstream`: the upstream read back less than the identical prefix: its loss.
    - `rewritten`: the prompt the previous call sent that this one sent changed (the factory's
      compaction rewrote the history): ours. On such a call what the upstream did not read back
      of the unchanged prefix counts here too: MiMo through OpenCode reads back nothing, not even
      that prefix, once the prompt no longer extends the previous one (tamagotchi SP-041/042,
      08/11), so without the rewrite there was no loss to blame on the upstream.
    """
    if last is None or last[4] != now[4]:
        return {"first": 0}
    shared = max(0, reusable - cached)
    if last[0] != now[0] or last[1] != now[1]:
        return {"switched": shared} if shared else {}
    if now[3] - last[3] > MAX_GAP_S:
        return {"expired": shared} if shared else {}
    rewritten = max(0, min(last[2], now[2]) - max(reusable, cached))
    if rewritten < REWRITE_NOISE * now[2]:
        rewritten = 0  # the reusable part is a share of characters turned into tokens: rounding
    if extended is True:
        rewritten = 0
    if rewritten or extended is False:  # a few short messages rewritten near the end count too
        return {"rewritten": rewritten + shared} if rewritten + shared else {}
    out = {"upstream": shared}
    return {k: v for k, v in out.items() if v}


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


def wilson_low(errors: int | float, n: int, z: float = 1.645) -> float:
    """The lower bound of a one-sided 95% interval of `errors / n` (Wilson)."""
    if n <= 0:
        return 0.0
    p = max(0.0, min(1.0, errors / n))
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - spread) / (1 + z * z / n))


@dataclass
class _Record:
    calls: collections.deque[tuple[float, str]] = field(
        default_factory=lambda: collections.deque(maxlen=BOARD_SIZE)
    )


class CacheBoard:
    """The last valid calls of each (model, upstream): how much cache the upstream lost, and on
    which loop. One per panel process, so every factory it runs adds to it."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], _Record] = {}

    def record(
        self,
        model: str,
        upstream: str,
        loop: str,
        *,
        loss: float | None = None,
        missed: bool | None = None,
    ) -> None:
        if loss is not None:
            val = max(0.0, min(1.0, float(loss)))
        elif missed is not None:
            val = 1.0 if missed else 0.0
        else:
            val = 0.0
        self._records.setdefault((model, upstream), _Record()).calls.append((val, loop))

    def reset(self, model: str, upstream: str) -> None:
        """Back from an exclusion: measured again from zero."""
        self._records.pop((model, upstream), None)

    def upstreams(self, model: str) -> set[str]:
        return {u for (m, u) in self._records if m == model}

    def rate(self, model: str, upstream: str) -> tuple[int | float, int]:
        calls = self._records.get((model, upstream), _Record()).calls
        total_loss = sum(loss for loss, _ in calls)
        loss_val = int(total_loss) if total_loss == int(total_loss) else round(total_loss, 2)
        return loss_val, len(calls)

    def bad(self, model: str, upstream: str) -> bool:
        """Enough valid calls, loss across several loops, and an effective loss rate surely above the bar."""
        calls = self._records.get((model, upstream), _Record()).calls
        if len(calls) < MIN_CALLS:
            return False
        loss_loops = {loop for loss, loop in calls if loss > 0.10}
        if len(loss_loops) < MIN_LOOPS:
            return False
        total_loss = sum(loss for loss, _ in calls)
        if wilson_low(total_loss, len(calls)) <= ERROR_BAR:
            return False
        peers = [
            self._mean(model, u)
            for u in self.upstreams(model)
            if u != upstream and len(self._records[(model, u)].calls) >= MIN_CALLS
        ]
        return not peers or total_loss / len(calls) - min(peers) >= PEER_MARGIN

    def _mean(self, model: str, upstream: str) -> float:
        calls = self._records[(model, upstream)].calls
        return sum(loss for loss, _ in calls) / len(calls) if calls else 0.0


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
