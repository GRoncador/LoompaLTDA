"""Model matrix router: role -> tier -> ordered candidates, fall-through on quota/5xx.

Also the single place where every LLM call is metered (Finance Loompa) and where the
escalation ladder (Tier 2 -> Tier 1) is expressed via `tier_override`.
"""

from __future__ import annotations

import asyncio
import collections
import json
import logging
import re
import time
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx

from loompa.config.schema import ROLE_TASKS_BY_KEY, LoompaConfig, ModelCandidate
from loompa.finance import CostTracker, UsageRecord
from loompa.llm.modelsdev import byok_table
from loompa.llm.modelsdev import card as modelsdev_card
from loompa.llm.providers import (
    ContextOverflow,
    EnginePaused,
    LLMError,
    LLMProvider,
    LLMResponse,
    LoopDetected,
    Message,
    QuotaExhausted,
    build_provider,
    context_overflow,
    current_loop,
    current_session,
    garbled,
    has_images,
    is_openrouter_endpoint,
    model_not_found,
    region_blocked,
    resolve_key,
    token_wait,
    tool_storm,
    upstream_slug,
)
from loompa.llm.upstreams import (
    MAX_GAP_S,
    MIN_REUSABLE,
    PRICES_RETRY_S,
    PRICES_TTL_S,
    PROBATION_DAYS,
    CacheBoard,
    cache_loss,
    price_outliers,
    reusable_tokens,
    upstream_prices,
    upstreams_of,
)
from loompa.trace import Tracer

log = logging.getLogger(__name__)


async def outlast_pause(router: Any, make: Callable[[], Any], *, poll: float = 1.0) -> Any:
    """Run `make()` and, when the line's pause refuses its model call, wait for the play and run
    it again: the founder's own work in a meeting (the Product Owner's proposal, the backlog's
    ranking) resumes with the line instead of being lost to the pause. `make` must be safe to
    run twice: what it saved before the pause is read again, not redone."""
    while True:
        try:
            return await make()
        except EnginePaused:
            while router.holding:
                await asyncio.sleep(poll)


TRUNCATED_SUFFIX = " (resposta cortada no limite)"


CUT_TAIL_CHARS = 600
# An answer that thought this long keeps its tail too, cut or not: whether the factory needs a loop
# detector (ADR-0016 §3) is decided on what long reasoning looked like (a judge thought 50k+ tokens
# about a one-line command in the second smoke run, and nothing of it was kept).
LONG_REASONING_TOKENS = 16384
BILLING_PAUSE_MAX_S = 6 * 3600.0
# A streamed call fails when no token comes for this long. One wait for every model kept a call
# to a model that answers in 2-14 s silent for 15 minutes (SP-032, SF-039). Once a model has
# answered TOKEN_WAIT_AFTER calls, its wait is TOKEN_WAIT_TIMES its slowest recent answer,
# between the bounds; until then, the configured `stream_token_idle_s`.
TOKEN_WAIT_AFTER = 8
TOKEN_WAIT_TIMES = 3.0
TOKEN_WAIT_MIN_S = 90.0


CACHE_BOARD = CacheBoard()  # one per process: every factory the panel runs adds to it


def _message_hash(m: Any) -> int:
    calls = "|".join(f"{c.name}:{json.dumps(c.arguments, sort_keys=True)}" for c in m.tool_calls)
    return zlib.crc32(f"{m.role}\x00{m.content}\x00{calls}\x00{m.tool_call_id}".encode())


def _message_chars(m: Any) -> int:
    return len(m.content) + sum(len(json.dumps(c.arguments)) for c in m.tool_calls)


RUNAWAY_REST_S = 3600.0  # a candidate that ran away for a role goes last for that role this long
# ... once it ran away this many times within that hour. One loop is a bad call, not a bad model:
# SP-039's SF-058 rested MiMo Flash for the Worker after one loop, and the next 141 calls went to
# Claude Haiku, ten times the price (US$ 0.68, a third of the story). contas Sprint 2, the case
# the rest was made for, ran away on 6 of 9 calls.
RUNAWAY_STRIKES = 2
# An OpenRouter upstream that wrote a tool-call storm is left out of that provider's calls this long
# (ADR-0036 §2): tamagotchi's 32 storms came from one upstream over 23 hours.
UPSTREAM_REST_S = 6 * 3600.0
REASONING_KEEP_CHARS = 12_000  # the loop detector's window: enough to tell a loop from thinking


THOUGHT_KEEP_CHARS = 200_000  # a round's reasoning kept in the trace (about 50k tokens)
# Below this many characters sent, a token count is not checked: a short prompt's fixed wrapping
# (chat template, tool schema rendering) can outweigh its text.
# A retryable error through a provider that routes upstreams, with a backup ready: tried once
# more on the same model, which lands on another upstream (SP-040)
ERROR_RETRIES_WITH_BACKUP = 1
MID_TASK_WAIT_SCALE = 1.0  # tests set it to 0: the waits of `mid_task_retry_s` are real time
OVERCOUNT_MIN_CHARS = 20_000
# Input tokens per character past which a count is wrong. Text dense in digits and symbols reads
# about one token per character on any tokenizer (SP-040: SF-060's Worker read sprite grids, and
# Xiaomi itself billed MiMo Pro 155k tokens for 152k characters); ideographs one to one and a
# half. Novita billed two per character (SP-036).
OVERCOUNT_RATIO = 1.5


def sent_chars(messages: list[Message], tools: list[dict[str, Any]] | None) -> int:
    """The characters a request carries: text, tool-call arguments and the tool schemas."""
    return sum(
        len(m.content) + sum(len(json.dumps(c.arguments, ensure_ascii=False)) for c in m.tool_calls)
        for m in messages
    ) + (len(json.dumps(tools)) if tools else 0)


def overcounted(tokens: int, messages: list[Message], tools: list[dict[str, Any]] | None) -> bool:
    """Far more input tokens billed than characters sent (`OVERCOUNT_RATIO`): it is the upstream
    counting wrong. On tamagotchi (SF-054, SP-036) Novita billed MiMo Pro 363k tokens for a
    180k-character prompt that DeepInfra counted as 46k. Pictures are left out: one image is
    hundreds of tokens and a few characters of the text measured here."""
    if has_images(messages):
        return False
    chars = sent_chars(messages, tools)
    return chars >= OVERCOUNT_MIN_CHARS and wrong_count(tokens, chars)


def wrong_count(tokens: int, chars: int) -> bool:
    """More than `OVERCOUNT_RATIO` input tokens per character: no tokenizer reads text that way."""
    return tokens > OVERCOUNT_RATIO * chars


def _reasoning(resp: LLMResponse) -> str:
    """The reasoning text of an answer, when the provider sent it (some only summarize or hide it)."""
    msg = ((resp.raw or {}).get("choices") or [{}])[0].get("message") or {}
    text = msg.get("reasoning") or msg.get("reasoning_content") or ""
    return text if isinstance(text, str) else ""


def _cut_tail(resp: LLMResponse, keep: Any = None) -> dict[str, str]:
    """The end of what a cut answer was writing, for the trace: a plan that runs past 16k
    tokens is either thinking in circles or repeating itself in the output, and only the tail
    tells which. The half-written tool call is read from the raw message: it never parses."""
    msg = ((resp.raw or {}).get("choices") or [{}])[0].get("message") or {}
    calls = msg.get("tool_calls") or []
    args = (calls[-1].get("function") or {}).get("arguments") if calls else None
    text = resp.content or (args if isinstance(args, str) else "")
    reasoning = msg.get("reasoning")
    tail = {"tail": text[-CUT_TAIL_CHARS:]} if text else {}
    if isinstance(reasoning, str) and reasoning:
        tail["reasoning_tail"] = reasoning[-CUT_TAIL_CHARS:]
        if keep is not None:  # the longer end goes to the trace as a message, by reference: a
            # span attribute is capped at 2k, and 600 chars could not say whether the Product
            # Owner's 96k-token rerank was a loop (contas Sprint 2)
            ref = keep(reasoning[-REASONING_KEEP_CHARS:])
            if ref:
                tail["reasoning"] = ref
    return tail


# The only effort label the factory sends (ADR-0016): `low` to think less. Everything else is the
# provider's default (or the founder's per-model setting). On glm-5.3-flash `medium` and `high`
# thought as little as `low`, and `max` as much as the default: the labels are not a scale.
LIGHT_EFFORTS = ("low", "minimal", "none")
NO_THINKING = "none"  # asked only by a role the founder switched off (`worker.thinking_off`, `schedule.thinking_off_roles`)
# the lightest effort labels, lightest first, as the providers and models.dev name them
LIGHTEST_EFFORTS = ("none", "minimal", "low")


def slot_effort(cand: ModelCandidate, asked: str | None) -> str:
    """The effort a call runs at on `cand`: the slot's own when it is fixed (plan 9.4), otherwise
    what the call asked for, else the slot's default."""
    if asked == NO_THINKING:
        return NO_THINKING  # the founder's switch for a role (`worker.thinking_off`) wins
    if cand.effort_mode == "fixed":
        return cand.reasoning_effort
    return asked if asked is not None else cand.reasoning_effort


_EFFORT_PARAM = re.compile(r"reasoning[_. ]?effort|\breasoning\b.*\beffort\b", re.I | re.S)


def rejects_effort(exc: LLMError) -> bool:
    """A 400 that names the reasoning-effort parameter. Not any message with "effort" in it, and
    not another status: a 500 or a 429 that mentions it is an outage, not a refusal."""
    return exc.status == 400 and bool(_EFFORT_PARAM.search(str(exc)))


# the share of stories each cluster's trial takes (`trial_for`): distinct while `every` >= 3
TRIAL_LANE = {"engineering": 0, "general": 0, "strategy": 1, "routine": 2}

TIER_ABOVE = {"tier3": "tier2", "tier2": "tier1", "tier1": "tier1"}
# Rank where tier 1 is highest, tier 3 is lowest (ADR-0053 §1: SIMPLE never above configured default)
TIER_RANK = {"tier1": 1, "tier2": 2, "tier3": 3}

PROGRESS_EVERY_S = 30.0  # how often a streaming call says it is still writing
LIVE_EVERY_S = 2.0  # how often the panel hears the tokens of a call still writing (not stored)


def same_model(cand: Any) -> str:
    """A model's name whatever provider serves it: `opencode_go/mimo-v2.6-pro`,
    `openrouter/xiaomi/mimo-v2.6-pro` and `xiaomi/mimo-v2.6-pro` are one model."""
    return str(cand.model).rsplit("/", 1)[-1].lower()


@dataclass
class RoutedCall:
    response: LLMResponse
    tier: str
    candidate: ModelCandidate
    cost_usd: float  # every attempt of the call, cut ones included: each was paid for
    attempts: int
    cuts: int = 0  # answers cut at the output limit and asked again with more room
    span_id: str = ""  # the call's span in the story's trace
    story_id: str | None = None
    effort: str = ""  # the reasoning effort it ran at ("" = the provider's default)


@dataclass
class _CallLog:
    """What one logical call went through before it answered (or did not)."""

    attempts: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    spent: float = 0.0
    cuts: int = 0
    count: int = 0


# A model the account's region setting refuses (OpenCode) rests this long: only the founder
# changing the setting fixes it, and the key test says how.
REGION_REST_S = 6 * 3600


class ModelRouter:
    def __init__(
        self,
        config: LoompaConfig,
        *,
        tracker: CostTracker | None = None,
        providers: dict[str, LLMProvider] | None = None,
        client: httpx.AsyncClient | None = None,
        on_call: Callable[[str, str, RoutedCall], None] | None = None,
        on_model_gone: Callable[[ModelCandidate, str], None] | None = None,
        on_event: Callable[..., None] | None = None,
        on_billing: Callable[[str, str], None] | None = None,
        tracer: Tracer | None = None,
        max_retries: int = 2,
        max_cooldown_wait: float = 90.0,
        secrets: Mapping[str, str] | None = None,
    ):
        self.config = config
        self.tracker = tracker
        self.secrets = secrets
        self.holding = False  # paused: no new call starts (the engine's pause)
        self.founder_calls = False  # ...except a call for no story, while the founder paused it
        self.on_call = on_call
        # A candidate the provider says it does not have: a typo or a model that left the air.
        # The Ops Loompa turns it into one inbox note (loompa.models_sync.ModelWatch).
        self.on_model_gone = on_model_gone
        # `(type, *, story_id, agent, **payload)`: cuts and fall-through become events, so a call
        # that spends minutes retrying is not silence to the stall watchdog or to the dashboard.
        self.on_event = on_event
        # `(phase, *, story_id, agent, **payload)`: the call in flight, for the panel only (not
        # stored): "start" with model, tier and effort, "tokens" while it streams, "end".
        self.on_live: Callable[..., None] | None = None
        # roles with a model call in flight right now, for the office: an agent whose model is
        # called is at work there, a story's step or a meeting's turn alike (Founder, 03/11)
        self.calling: collections.Counter[str] = collections.Counter()
        # `(provider, what it said)`: a 402, the account has no credit. The engine turns it into
        # one inbox note per provider (loompa.models_sync.ModelWatch.billing_refused).
        self.on_billing = on_billing
        self.tracer = tracer or Tracer()
        self.max_retries = max_retries
        self._budget_checked_at = 0.0
        # (trial model, started_at) -> (loop time read, spend): one per running trial, since
        # each cluster may run its own
        self._trial_spend: dict[tuple[str, str], tuple[float, float]] = {}
        # (model key, role) -> output budget that last fitted after a cut. A reasoning model
        # that needed 3600 tokens for a self-check will need them next time too: starting
        # there saves a paid, discarded call (52 cuts in one hour of `contas`, 2026-09-30).
        self._fitted: dict[tuple[str, str], int] = {}
        self._budget_downgrade = False
        # When every candidate of a tier is merely cooling down (typical with a single-model
        # tier on a free-tier rate limit), wait up to this long for the earliest one instead
        # of failing the story outright.
        self.max_cooldown_wait = max_cooldown_wait
        self._client = client
        self._providers: dict[str, LLMProvider] = dict(providers or {})
        self._cooldown: dict[
            str, float
        ] = {}  # "provider/model" -> loop time until which it's skipped
        # ("provider/model", role) -> loop time until which that role tries it last: it ran away
        # there (cut at the ceiling or looped). contas Sprint 2: the Product Owner's first
        # candidate thought to the 96k ceiling or looped on 6 of 9 calls (mean 8 min, one review
        # 44 min) while the next one in the same tier answered in about a minute.
        self._rested: dict[tuple[str, str], float] = {}
        self._runaways: dict[tuple[str, str], list[float]] = {}  # when each ran away, last hour
        # provider name -> loop time until which none of its models is tried: it answered 402.
        # Per provider, not per model: Xiaomi's empty account refused both MiMo models.
        self._unpaid: dict[str, float] = {}
        self._refusals: dict[str, int] = {}  # 402s in a row per provider: each pause doubles
        self._answer_ms: dict[str, collections.deque[int]] = {}  # recent good answers per model
        # (provider name, model or "*", upstream slug) -> loop time until which OpenRouter is
        # told to skip that upstream (`provider.ignore`). "*": it wrote a tool-call storm, for
        # every model (ADR-0036 §2); a model: it loses that model's prompt cache (C1). The model
        # stays; another upstream serves it.
        self._avoided: dict[tuple[str, str, str], float] = {}
        self._cache_falls: dict[tuple[str, str], int] = {}  # exclusions so far: each one longer
        # model -> (upstreams dear in a loop, every upstream that serves it with tools, loop time
        # to read the prices again)
        self._priced: dict[str, tuple[dict[str, float], set[str], float]] = {}
        # model -> upstream slug -> US$ per token of new input and of a cache read
        self._prices: dict[str, dict[str, tuple[float, float]]] = {}
        # session -> its last call: (model, upstream, its messages as (hash, chars), time, loop,
        # input tokens)
        self._last_call: dict[str, tuple[str, str, list[tuple[int, int]], float, str, int]] = {}
        self.cache_board = CACHE_BOARD
        self._board_mark: dict[str, Any] = {}  # the board's reading of the call being metered
        # session -> the upstream its previous call went to ("" for none): a count is judged
        # only on the first call on an upstream, before it can hold anything of its own
        self._before_upstream: dict[str, str] = {}
        # models that refused `reasoning_effort` (HTTP 400): remember and omit it on future calls
        self._no_effort: set[str] = set()

    def _resting_until(self, cand: ModelCandidate) -> float:
        """Loop time until which `cand` is skipped (0 when it is not): its own cooldown or its
        provider's missing credit, whichever ends later."""
        return max(
            self._cooldown.get(f"{cand.provider}/{cand.model}", 0.0),
            self._unpaid.get(cand.provider, 0.0),
        )

    def remember_rested(self, events: list[dict[str, Any]], now_iso_: str) -> None:
        """Rests still running from `llm.rested` events (a restarted engine keeps them): each
        lasts RUNAWAY_REST_S from when it was recorded. `llm.upstream_avoided` ones the same,
        for UPSTREAM_REST_S."""
        from datetime import datetime

        now = datetime.fromisoformat(now_iso_)
        mono = time.monotonic()
        # an upstream left out for a count the rule no longer judges stays in: SP-040, a count
        # grown inside one session (not a first call) left out GMICloud and Xiaomi
        void = {
            (upstream_slug(str(p.get("served_by") or "")), e["created_at"][:19])
            for e in events
            if e.get("type") == "llm.overcounted"
            and (p := e.get("payload") or {})
            and (
                not p.get("first_call")
                or not wrong_count(int(p.get("tokens") or 0), int(p.get("chars") or 0))
            )
        }
        for e in events:
            p = e.get("payload") or {}
            age = (now - datetime.fromisoformat(e["created_at"])).total_seconds()
            if e.get("type") == "llm.overcounted":
                continue
            if e.get("type") == "llm.upstream_avoided" and (
                (str(p.get("upstream") or ""), e["created_at"][:19]) in void
            ):
                continue
            if e.get("type") == "llm.upstream_avoided":
                rest = float(p.get("rest_s") or UPSTREAM_REST_S)
                if p.get("provider") and p.get("upstream") and age < rest:
                    model = str(p.get("for_model") or "*")
                    self._avoided[(p["provider"], model, p["upstream"])] = mono + rest - age
                    if p.get("reason") == "cache":
                        fell = (p["provider"], f"{model}@{p['upstream']}")
                        self._cache_falls[fell] = int(p.get("falls") or 1)
            elif p.get("model") and p.get("role") and age < RUNAWAY_REST_S:
                self._rested[(p["model"], p["role"])] = mono + RUNAWAY_REST_S - age

    def _skipped_upstreams(self, provider: str, model: str = "") -> list[str]:
        """The upstreams OpenRouter is told to skip for `provider`'s calls of `model` right now:
        the ones that stormed, the ones that lose this model's cache, the ones too dear for it."""
        now = time.monotonic()
        out = {
            u
            for (p, m, u), until in self._avoided.items()
            if p == provider and m in ("*", model) and until > now
        }
        out |= set(self._priced.get(model, ({}, set(), 0.0))[0])
        return sorted(out)

    async def _read_prices(self, prov: Any, model: str) -> None:
        """Once a day per model: the upstreams whose price in a tool loop is past the best one's
        (`upstreams.price_outliers`). Never in the way of the call: a failed read leaves the
        last one, and is tried again in an hour."""
        now = time.monotonic()
        dear, served, until = self._priced.get(model, ({}, set(), 0.0))
        if until > now or not hasattr(prov, "endpoints"):
            return
        self._priced[model] = (dear, served, now + PRICES_RETRY_S)
        try:
            payload = await prov.endpoints(model)
        except Exception:  # noqa: BLE001 - prices are a refinement; the route stays as it was
            return
        found = price_outliers(payload)
        self._priced[model] = (found, upstreams_of(payload), now + PRICES_TTL_S)
        self._prices[model] = upstream_prices(payload)
        if found and found != dear:
            self._event("llm.upstreams_priced", None, "router", model=model, dear=found)

    def _measure_cache(
        self,
        cand: ModelCandidate,
        messages: list[Any],
        resp: Any,
        story_id: str | None,
        who: str,
        board: bool = True,
    ) -> dict[str, int]:
        """Whether the upstream read back from its cache what the loop's previous call already
        sent (`upstreams.reusable_tokens`), on the board; an upstream the board finds bad is left
        out of this model's calls, from the next one, for PROBATION_DAYS (C1, layer 2). Returns
        the prompt tokens paid at full price, by cause (`upstreams.cache_loss`). With `board`
        off (a provider that serves the model itself, as OpenCode Go) only the loss is measured:
        its calls were missing from `loompa costs`, which showed 2% lost to rewrites while the
        plan lost 54% of its allowance there (tamagotchi, 08/11)."""
        self._board_mark = {}
        session = current_session()
        upstream = upstream_slug(resp.served_by or "") or ("" if board else cand.provider)
        if not session or not upstream:
            return {}
        now = time.monotonic()
        loop = current_loop() or session
        sent = [(_message_hash(m), _message_chars(m)) for m in messages]
        last = self._last_call.get(session)
        self._before_upstream[session] = last[1] if last is not None else ""
        self._last_call[session] = (cand.model, upstream, sent, now, loop, resp.input_tokens)
        lost = cache_loss(
            None if last is None else (last[0], last[1], last[5], last[3], last[4]),
            (cand.model, upstream, resp.input_tokens, now, loop),
            reusable_tokens(last[2], sent, resp.input_tokens) if last is not None else 0,
            resp.cached_tokens,
            extended=None if last is None or not last[2] else sent[: len(last[2])] == last[2],
        )
        if len(self._last_call) > 500:  # loops that ended: keep the newest
            for old in list(self._last_call)[:100]:
                self._last_call.pop(old, None)
        if last is not None and last[4] == loop and last[2] and sent and last[2][0] != sent[0]:
            # the system block changed inside one loop: the whole cache is lost (cost analysis
            # of November, 2.6: ~64 such calls of the PO, PM and Architect since 27/10, cause
            # not found by reading the code); recorded to find where it happens. Only inside one
            # loop: the next loop of the same agent (same session, C2) may open with its own
            # system block, as the Architect's plan, Pre-flight and diagnosis do.
            self._event("llm.system_changed", story_id, who, model=cand.model, session=session)
        if (
            not board
            or last is None
            or last[0] != cand.model
            or last[1] != upstream
            or now - last[3] > MAX_GAP_S
        ):
            return lost
        reusable = reusable_tokens(last[2], sent, resp.input_tokens)
        if reusable < MIN_REUSABLE:
            return lost
        loss_fraction = max(0.0, min(1.0, (reusable - resp.cached_tokens) / reusable))
        # loss measured continuously per call and tracked by loop
        self.cache_board.record(cand.model, upstream, loop, loss=loss_fraction)
        # kept with the usage row, so a restart rebuilds the board (`rebuild_cache_board`)
        self._board_mark = {"board": [round(loss_fraction, 4), loop[:40]]}
        skip = set(self._skipped_upstreams(cand.provider, cand.model))
        if (
            loss_fraction <= 0.05
            or upstream in skip
            or not self.cache_board.bad(cand.model, upstream)
        ):
            return lost
        if not any(u != upstream and u not in skip for u in self._known_upstreams(cand.model)):
            return lost  # never the last one: an upstream that keeps no cache still answers
        key = (cand.provider, f"{cand.model}@{upstream}")
        falls = self._cache_falls.get(key, 0) + 1
        self._cache_falls[key] = falls
        days = PROBATION_DAYS[min(falls, len(PROBATION_DAYS)) - 1]
        self._avoided[(cand.provider, cand.model, upstream)] = now + days * 86400
        self.cache_board.reset(cand.model, upstream)  # back on probation, measured from zero
        self._event(
            "llm.upstream_avoided",
            story_id,
            who,
            provider=cand.provider,
            upstream=upstream,
            served_by=resp.served_by,
            model=f"{cand.provider}/{cand.model}",
            for_model=cand.model,
            reason="cache",
            falls=falls,
            rest_s=days * 86400,
        )
        log.warning(
            "%s: %s loses the prompt cache; left out for %d days", cand.model, upstream, days
        )
        return lost

    def _loss_usd(self, cand: ModelCandidate, served_by: str, lost: dict[str, int]) -> str:
        """`lost` tokens by cause as the US$ they cost over a cache read, JSON for the usage row:
        the upstream's own prices when OpenRouter published them, else the price table's."""
        mark, self._board_mark = self._board_mark, {}
        if not lost and not mark:
            return ""
        prompt, read = self._prices.get(cand.model, {}).get(upstream_slug(served_by), (0.0, 0.0))
        if not prompt and self.tracker:
            prompt = self.tracker.cost_of(cand.model, 1_000_000, 0, 0, cand.provider) / 1e6
            read = self.tracker.cost_of(cand.model, 1_000_000, 0, 1_000_000, cand.provider) / 1e6
        out: dict[str, Any] = {k: round(v * max(0.0, prompt - read), 8) for k, v in lost.items()}
        return json.dumps({**out, **mark}, sort_keys=True)

    def rebuild_cache_board(self, rows: list[dict[str, Any]], events: list[dict[str, Any]]) -> int:
        """The cache board again after a restart, from the usage rows' marks (oldest first), each
        (model, upstream) only after its last exclusion for the cache: it lived in memory, and
        every restart started it from zero (SP-040: MiMo Pro's upstreams were never judged).
        Returns how many calls went back on it."""
        since: dict[tuple[str, str], str] = {}
        for e in events:
            p = e.get("payload") or {}
            if p.get("reason") == "cache" and p.get("for_model") and p.get("upstream"):
                key = (str(p["for_model"]), str(p["upstream"]))
                since[key] = max(since.get(key, ""), str(e.get("created_at") or ""))
        n = 0
        for r in rows:
            raw = r.get("cache_loss") or ""
            if '"board"' not in raw:
                continue
            try:
                raw_loss, loop = json.loads(raw)["board"]
                loss_val = float(raw_loss)
            except (ValueError, KeyError, TypeError):
                continue
            key = (str(r.get("model") or ""), upstream_slug(str(r.get("served_by") or "")))
            if not key[1] or str(r.get("created_at") or "") <= since.get(key, ""):
                continue
            self.cache_board.record(key[0], key[1], str(loop), loss=loss_val)
            n += 1
        return n

    def _known_upstreams(self, model: str) -> set[str]:
        """The upstreams known to serve `model`: from its prices, or seen on the board."""
        return self._priced.get(model, ({}, set(), 0.0))[1] | self.cache_board.upstreams(model)

    def _avoid_upstream(
        self, provider: str, served_by: str, story_id: str | None, who: str, model: str
    ) -> bool:
        """Leave `served_by` out of `provider`'s calls for UPSTREAM_REST_S. False when there is
        nothing to leave out (no upstream named, or it was already left out)."""
        slug = upstream_slug(served_by)
        if not slug or self._avoided.get((provider, "*", slug), 0) > time.monotonic():
            return False
        self._avoided[(provider, "*", slug)] = time.monotonic() + UPSTREAM_REST_S
        self._event(
            "llm.upstream_avoided",
            story_id,
            who,
            provider=provider,
            upstream=slug,
            served_by=served_by,
            model=model,
            rest_s=UPSTREAM_REST_S,
        )
        return True

    def _rest(self, key: str, role: str, story_id: str | None, who: str, why: str) -> None:
        """`key` ran away for `role`: at the RUNAWAY_STRIKES-th time within RUNAWAY_REST_S that
        role tries it last for RUNAWAY_REST_S. The model list is untouched (ADR-0011); only the
        order within the tier changes, as cooldown does."""
        loop = asyncio.get_running_loop()
        now = loop.time()
        times = [t for t in self._runaways.get((key, role), []) if now - t < RUNAWAY_REST_S]
        self._runaways[(key, role)] = [*times, now]
        if len(times) + 1 < RUNAWAY_STRIKES:
            return
        if self._rested.get((key, role), 0) <= loop.time():
            self._event("llm.rested", story_id, who, model=key, role=role, reason=why)
        self._rested[(key, role)] = loop.time() + RUNAWAY_REST_S

    def token_wait(self, key: str) -> float:
        """How long a streamed call to `key` waits for a token (see TOKEN_WAIT_AFTER)."""
        seen = self._answer_ms.get(key)
        ceiling = self.config.models.stream_token_idle_s
        if not seen or len(seen) < TOKEN_WAIT_AFTER:
            return ceiling
        return min(ceiling, max(TOKEN_WAIT_MIN_S, TOKEN_WAIT_TIMES * max(seen) / 1000))

    def provider(self, name: str) -> LLMProvider:
        if name not in self._providers:
            cfg = self.config.providers.get(name)
            if cfg is None:
                raise LLMError(f"provedor não configurado: {name}")
            self._providers[name] = build_provider(
                name,
                cfg,
                client=self._client,
                secrets=self.secrets,
                idle_s=self.config.models.stream_idle_s,
                token_idle_s=self.config.models.stream_token_idle_s,
            )
        return self._providers[name]

    def reset_providers(self, secrets: Mapping[str, str] | None = None) -> None:
        """Forget built adapters so new keys/base URLs apply on the next call (no restart).
        Injected providers (tests, dry-run) are kept."""
        if secrets is not None:
            self.secrets = secrets
        self._providers = {
            n: p for n, p in self._providers.items() if getattr(p, "cfg", None) is None
        }
        self._cooldown.clear()
        self._refusals.clear()
        self._unpaid.clear()  # a new key or a topped-up account is worth a try at once
        self._no_effort.clear()

    def no_thinking(self, cand: ModelCandidate) -> str:
        """The founder's "no reasoning" on this model (ADR-0097): `none` where the model takes it;
        else its lightest label (a model that cannot think less runs as light as it goes); "" on
        Anthropic's own API, which thinks only when asked. A model with no effort list (a
        reasoning toggle, as MiMo's, or one models.dev does not describe) gets `none`, which the
        OpenAI-compatible APIs read as off; one that refuses it is retried without (`_no_effort`)."""
        from loompa.llm.providers import AnthropicProvider

        try:
            if isinstance(self.provider(cand.provider), AnthropicProvider):
                return ""
        except LLMError:
            pass
        c = modelsdev_card(self.config, cand.provider, cand.model)
        if c is None or not c.efforts:
            return NO_THINKING
        for label in LIGHTEST_EFFORTS:
            if label in c.efforts:
                return label
        return c.efforts[0]

    def _card_takes(self, provider: str, model: str, effort: str | None) -> bool:
        """The model's own effort list on models.dev, when it has one (OpenCode Go's DeepSeek V4.1
        Flash takes low/high/max, not medium): an effort outside it is not sent there. No card,
        or a card without a list, leaves the provider's `takes_effort` to decide."""
        if not effort:
            return True
        c = modelsdev_card(self.config, provider, model)
        return c is None or not c.efforts or effort in c.efforts

    def direct_first(
        self, cands: list[ModelCandidate], reasoning_effort: str | None = None
    ) -> list[ModelCandidate]:
        """BYOK: each OpenRouter slot by its route (plan 9.6). "auto" puts the same model on the
        maker's own API in front of it when that provider's key is set
        (`ProviderConfig.byok_models`), skipping a maker that does not take the call's effort
        (`takes_effort`); "openrouter" keeps the slot as it is; "direct" replaces it with the
        maker's API, at the maker's effort, and drops it when that key is missing."""
        direct = [
            (name, cfg, table)
            for name, cfg in self.config.providers.items()
            if (table := byok_table(self.config, name))
            and resolve_key(cfg.api_key_env, self.secrets)
        ]
        # a flat plan's call costs nothing more: it goes before the makers' pay-per-call keys
        direct.sort(key=lambda d: not d[1].subscription)
        out: list[ModelCandidate] = []
        for cand in cands:
            via = self.config.providers.get(cand.provider)
            if via is None or not is_openrouter_endpoint(via.base_url):
                out.append(cand)
                continue
            route = cand.route or self.config.models.default_route
            if route == "openrouter":
                out.append(cand)
                continue
            effort = slot_effort(cand, reasoning_effort)
            for name, cfg, table in direct:
                own = table.get(cand.model)
                takes = bool(own) and cfg.takes(effort) and self._card_takes(name, own, effort)
                if own and (route == "direct" or takes):
                    plain = not takes
                    out.append(
                        cand.model_copy(
                            update={"provider": name, "model": own, "plain_effort": plain}
                        )
                    )
            if route != "direct":
                out.append(cand)
        seen: set[tuple[str, str]] = set()
        return [
            c
            for c in out
            if (c.provider, c.model) not in seen and not seen.add((c.provider, c.model))
        ]

    # The roles that specify, plan and review a story: on a COMPLEX one, each climbs one tier from
    # its default (ADR-0063 §1). The Worker never climbs for the story: each task follows its own
    # complexity (worker._task_tier). The Designer follows its image slots (draft, final, vision),
    # which have no ladder, and stays out too (Gustavo, 18/10). In DEV no role climbs for the
    # story: agents pass no story complexity there (base.routing_complexity, Gustavo, 20/10).
    # UX, Metrics and Storyteller left the list (Gustavo, 09/11): tier 1 is for specifying,
    # planning and reviewing, and no evidence was found that a larger model draws better screens.
    # (The UX's 7 MiMo Pro calls on SP-044 were the vision slot, which this list does not touch.)
    LIFT_ON_COMPLEX = (
        "product",
        "product_owner",
        "inspector",
        "analyst",
        "architect",
        "compliance",
    )

    BUDGET_RECHECK_S = 60.0

    def trial_for(
        self, role: str, tier: str, complexity: str | None, story_id: str | None
    ) -> ModelCandidate | None:
        """The trial slot's model for this call (ADR-0066), or None: only tier-2 calls of the
        slot's cluster, of one story in `every` (picked by the story's id, so a story keeps one
        model), never a COMPLEX one, and only while the trial's budget lasts."""
        cluster = self.config.models.cluster_for_role(role)
        trials_map = getattr(self.config.models, "trials", {}) or {}
        t = trials_map.get(cluster)
        if t is None and self.config.models.trial and self.config.models.trial.cluster == cluster:
            t = self.config.models.trial
        if t is None or not story_id or tier != "tier2":
            return None
        if str(complexity or "").upper() == "COMPLEX":
            return None
        # each cluster takes its own share of stories: with one shared draw, a story picked for
        # a trial ran trial models in every cluster at once and a failure could not be told
        # apart (08/11). Shares overlap only when `every` is below the number of clusters.
        if zlib.crc32(story_id.encode()) % t.every != TRIAL_LANE.get(cluster, 0) % t.every:
            return None
        if self.trial_spent(t.model, t.started_at) >= t.budget_usd:
            return None
        return ModelCandidate(
            provider=t.provider, model=t.model, reasoning_effort=t.reasoning_effort
        )

    def trial_spent(self, model: str | None = None, started_at: str | None = None) -> float:
        """A trial's spend so far, re-read at most once a minute per trial (0 without a store).
        Kept per (model, start): one shared figure counted one cluster's spend for the others."""
        t = self.config.models.trial
        m = model or (t.model if t else None)
        s = started_at or (t.started_at if t else "")
        if not m or not s:
            return 0.0
        key = (m, s)
        read_at, spent = self._trial_spend.get(key, (0.0, 0.0))
        if self.tracker is None:
            return spent
        now = time.monotonic()
        if now - read_at > self.BUDGET_RECHECK_S:
            try:
                spent = self.tracker.store.model_cost_since(self.tracker.factory, m, s)
            except Exception:  # noqa: BLE001 - accounting must never break a call
                pass
            self._trial_spend[key] = (now, spent)
        return spent

    def budget_downgrade(self) -> bool:
        """True while the period's cap is spent and the founder chose free models over a pause.
        Re-read at most once a minute: it gates every call and costs two aggregates."""
        if self.tracker is None:
            return False
        now = time.monotonic()
        if now - self._budget_checked_at > self.BUDGET_RECHECK_S:
            self._budget_checked_at = now
            try:
                self._budget_downgrade = self.tracker.status().downgrade
            except Exception:  # noqa: BLE001 - accounting must never break a call
                self._budget_downgrade = False
        return self._budget_downgrade

    def candidates(
        self,
        role: str,
        tier_override: str | None = None,
        complexity: str | None = None,
        task: str | None = None,
        lift: bool = False,
    ) -> tuple[str, list[ModelCandidate]]:
        """Tier for a call: explicit override > declared task > story complexity > role/cluster
        default. A declared task (ROLE_TASKS) carries its own complexity rule; SIMPLE never runs
        above tier 2 by itself. Candidates are resolved from the matrix: cluster(role) x tier.
        With `lift` (a retry of a step that failed) the call goes one tier above what it would
        have used, on a SIMPLE story too: a failure is reason enough to climb."""
        cluster = self.config.models.cluster_for_role(role)
        configured_default = self.config.models.tier_for(role)
        task_tier = self.config.models.task_tier(role, task, complexity)
        if task and task_tier is not None:
            key = task if "." in task else f"{role}.{task}"
            if key in self.config.models.role_tasks:
                configured_default = self.config.models.role_tasks[key]
            elif declared := ROLE_TASKS_BY_KEY.get(key):
                configured_default = declared.default_tier

        tier = tier_override or task_tier
        if tier is None:
            tier = configured_default
            if complexity and str(complexity).upper() == "COMPLEX" and role in self.LIFT_ON_COMPLEX:
                tier = TIER_ABOVE.get(tier, tier)
        if tier_override is None and str(complexity or "").upper() == "SIMPLE":
            if TIER_RANK.get(tier, 2) < TIER_RANK.get(configured_default, 2):
                tier = configured_default

        tier = tier or ("tier3" if cluster == "routine" else "tier2")
        if lift:
            tier = TIER_ABOVE.get(tier, tier)
        # The cap is spent and the founder asked for free models instead of a pause: every call
        # drops to tier 3, whatever the role, the task or the story asked for.
        if self.budget_downgrade():
            tier = "tier3"
        cands = self.config.models.candidates_for_cluster_tier(cluster, tier)

        # In-cluster fallback if chosen tier has no candidates
        if not cands:
            for fallback_tier in ("tier2", "tier1", "tier3"):
                if fallback_tier != tier:
                    cands = self.config.models.candidates_for_cluster_tier(cluster, fallback_tier)
                    if cands:
                        tier = fallback_tier
                        break

        # Fallback to legacy tiers if cluster matrix has no models
        if not cands:
            cands = self.config.models.tiers.get(tier, [])
            if cands:
                # the legacy lists mix clusters (tier 1 from strategy, tier 2 from engineering)
                log.warning(
                    "cluster %s has no models; %s uses the legacy %s list", cluster, role, tier
                )

        if role == "wonka":
            # the hub's own models first, the same for every factory (ADR-0074 §7)
            from loompa.config.store import ConfigStore

            try:
                hub = ConfigStore().wonka_models()
            except Exception:  # noqa: BLE001 - a hub file that does not read: the factory's
                hub = []
            cands = [*hub, *[c for c in cands if c not in hub]]
        return tier, list(cands)

    async def complete(
        self,
        role: str,
        messages: list[Message],
        *,
        agent: str | None = None,
        story_id: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        tier_override: str | None = None,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
        complexity: str | None = None,
        reasoning_effort: str | None = None,
        task: str | None = None,
        lift: bool = False,
    ) -> RoutedCall:
        # Wonka's review runs while the line is paused: the founder's "Pedir revisão da fábrica"
        # pauses it to read in peace, and the pause used to refuse the review's own call (29/10)
        if self.holding and role != "wonka" and not (self.founder_calls and story_id is None):
            raise EnginePaused(role)
        tier, cands = self.candidates(role, tier_override, complexity, task, lift)
        if (trial := self.trial_for(role, tier, complexity, story_id)) is not None:
            cands = [trial, *(c for c in cands if c.model != trial.model)]
        if has_images(messages) and self.config.models.vision:
            # a picture goes to a model that sees; the role's own come after, as a reserve
            tier = "vision"
            cands = [*self.config.models.vision, *cands]
        cands = self.direct_first(cands, reasoning_effort)
        with self.tracer.span(
            "llm",
            agent or role,
            story_id=story_id,
            role=role,
            tier=tier,
            task=task,
            complexity=complexity,
            json_mode=json_mode or None,
            tools=[str(t.get("name")) for t in tools] if tools else None,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
            temperature=temperature,
        ) as span:
            span.set(messages=self.tracer.messages(span.story_id, messages))
            calls = _CallLog()
            span.set(attempts=calls.attempts)
            if not cands:
                raise LLMError(f"nenhum modelo configurado para o tier {tier}")
            args = (role, messages, agent, story_id, tools, json_mode, max_tokens, complexity)
            args += (temperature, reasoning_effort, calls)
            try:
                routed = None
                if tier == "tier3" and not self.budget_downgrade():
                    # Free models by choice, not by an exhausted budget: one pass, no waiting on
                    # their rate limits, and tier 2 answers when none of them does.
                    routed = await self._one_pass(tier, cands, *args)
                    if routed is None:
                        self._event(
                            "llm.fallthrough",
                            story_id,
                            agent or role,
                            role=role,
                            reason="free_tier",
                        )
                        cluster = self.config.models.cluster_for_role(role)
                        paid = self.config.models.candidates_for_cluster_tier(cluster, "tier2")
                        if paid:
                            tier, cands = "tier2", self.direct_first(list(paid), reasoning_effort)
                            span.set(tier=tier, free_fallback=True)
                if routed is None:
                    routed = await self._route(tier, cands, *args)
            except LLMError:
                # a call that never answered was still paid for, attempt by attempt (smoke run:
                # six cut attempts, US$0.05, shown as US$0 on the failed span)
                span.set(cost_usd=round(calls.spent, 6) or None)
                raise
            resp = routed.response
            answer = self.tracer.messages(
                span.story_id, [Message("assistant", resp.text, tool_calls=resp.tool_calls)]
            )
            # what it thought before answering, kept whole up to a bound: the backstage reads a
            # past round's thinking, not only the live one (Founder, 27/10)
            thought = _reasoning(resp)
            kept = (
                self.tracer.messages(
                    span.story_id, [Message("reasoning", thought[:THOUGHT_KEEP_CHARS])]
                )
                if thought
                else []
            )
            span.set(
                provider=routed.candidate.provider,
                model=routed.candidate.model,
                responded=resp.model if resp.model != routed.candidate.model else None,
                served_by=resp.served_by or None,
                finish_reason=resp.finish_reason,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                cached_tokens=resp.cached_tokens,
                reasoning_tokens=resp.reasoning_tokens or None,
                cost_usd=round(routed.cost_usd, 6),
                cuts=routed.cuts or None,
                response=answer[0] if answer else None,
                thought=kept[0] if kept else None,
            )
            routed.span_id = span.id
            routed.story_id = story_id
            if self.on_call:
                self.on_call(role, agent or role, routed)
            return routed

    async def _route(
        self,
        tier: str,
        cands: list[ModelCandidate],
        role: str,
        messages: list[Message],
        agent: str | None,
        story_id: str | None,
        tools: list[dict[str, Any]] | None,
        json_mode: bool,
        max_tokens: int | None,
        complexity: str | None,
        temperature: float | None,
        reasoning_effort: str | None,
        calls: _CallLog,
    ) -> RoutedCall:
        loop = asyncio.get_running_loop()
        waited = 0.0
        while True:
            routed = await self._one_pass(
                tier,
                cands,
                role,
                messages,
                agent,
                story_id,
                tools,
                json_mode,
                max_tokens,
                complexity,
                temperature,
                reasoning_effort,
                calls,
            )
            if routed is not None:
                return routed
            # Nothing answered. If every candidate is only cooling down, wait for the first
            # one to come back rather than failing the story on the spot.
            cooling = [
                self._resting_until(c) for c in cands if self._resting_until(c) > loop.time()
            ]
            if len(cooling) != len(cands):
                break
            wait = min(cooling) - loop.time() + 0.05
            if waited + wait > self.max_cooldown_wait:
                calls.errors.append(f"cooldown de {wait:.0f}s excede o limite de espera")
                break
            log.warning("tier %s: todos os modelos em cooldown, aguardando %.0fs", tier, wait)
            await asyncio.sleep(wait)
            waited += wait
        errors = calls.errors
        if errors and all(e.endswith(TRUNCATED_SUFFIX) for e in errors):
            # Every model ran out of room even at the ceiling: waiting will not change that.
            raise LLMError("resposta cortada: " + "; ".join(errors[-4:]), retryable=False)
        raise LLMError(
            "todos os modelos do tier falharam: " + "; ".join(errors[-4:]), retryable=True
        )

    def _room(self, effort: str, asked: int | None, cand: ModelCandidate) -> int:
        """Output room for a call (ADR-0016): a backstop, not an estimate. A call pays only for
        what it writes; room that is too small cuts it and pays for the discarded attempt (the
        smoke run's plan needed ~20k and was cut at 4k, 8k and 16k)."""
        m = self.config.models
        room = m.light_output_tokens if effort in LIGHT_EFFORTS else m.full_output_tokens
        room = max(room, asked or 0)  # a call that knows it writes more (whole files) says so
        cap = cand.max_output_tokens
        if cap and cap > m.max_output_ceiling and effort not in LIGHT_EFFORTS:
            room = cap  # a model that takes more than the ceiling starts with all of it
        elif cap:  # the founder's cap for a model that cannot take more
            room = min(room, cap)
        return max(1, min(room, self._ceiling(cand)))

    def _ceiling(self, cand: ModelCandidate) -> int:
        """The most a cut call may grow to. A slot's `max_output_tokens` above the global ceiling
        is that model's own limit: Claude at `max` effort thinks until the room ends, and on
        tamagotchi (SP-024) every cut was 96k of thinking with the model's 128k unused."""
        return max(self.config.models.max_output_ceiling, cand.max_output_tokens or 0)

    def _live(self, phase: str, story_id: str | None, agent: str, **payload: Any) -> None:
        if not story_id:
            # a meeting's or brainstorm's call streams to its window, as `conv:<id>` (28/10)
            from loompa.finance.tracker import current_conversation, current_live_channel

            conv = current_conversation()
            story_id = f"conv:{conv}" if conv else current_live_channel() or None
        if self.on_live is None or not story_id:
            return
        try:
            self.on_live(phase, story_id=story_id, agent=agent, **payload)
        except Exception:  # noqa: BLE001 - the panel's view never stops a call
            log.exception("could not report the call in flight")

    def _progress(
        self,
        story_id: str | None,
        agent: str,
        key: str,
        role: str,
        started: float,
        live: dict[str, Any] | None = None,
    ) -> Callable[[int], None]:
        """While a call streams, one `llm.progress` every PROGRESS_EVERY_S with the tokens so
        far: the stall watchdog hears the story is alive. The panel hears the tokens every
        LIVE_EVERY_S, not stored (the card's counter climbs as the model writes)."""
        loop = asyncio.get_running_loop()
        last = [started]
        shown = [started]

        def report(tokens: int, state: Callable[[], dict[str, Any]] | None = None) -> None:
            now = loop.time()
            if now - shown[0] >= LIVE_EVERY_S:
                shown[0] = now
                # what it is writing (thinking, the answer, a tool's arguments) and its tail
                extra = state() if state is not None else {}
                self._live("tokens", story_id, agent, tokens=tokens, **(live or {}), **extra)
            if now - last[0] >= PROGRESS_EVERY_S:
                last[0] = now
                self._event(
                    "llm.progress",
                    story_id,
                    agent,
                    model=key,
                    role=role,
                    tokens=tokens,
                    seconds=int(now - started),
                )

        return report

    def _stormed(
        self,
        resp: LLMResponse,
        why: str,
        prov: LLMProvider,
        cand: ModelCandidate,
        key: str,
        role: str,
        story_id: str | None,
        who: str,
        stormed: bool,
        kind: str = "storm",
    ) -> bool:
        """An answer that was a tool-call storm (ADR-0036 §2), or garbage (`kind="garbled"`,
        `providers.garbled`). True: try the same model again with the upstream that wrote it left
        out (OpenRouter serves it through others). False: rest the model for this role and go to
        the next candidate, as for a loop."""
        self._event(
            f"llm.{kind}",
            story_id,
            who,
            model=key,
            role=role,
            served_by=resp.served_by or None,
            tokens=resp.output_tokens,
            calls=len(resp.tool_calls),
            sample=why[:200],
        )
        if (
            not stormed
            and getattr(prov, "routes_upstreams", False)
            and self._avoid_upstream(cand.provider, resp.served_by, story_id, who, key)
        ):
            log.warning("%s: %s from %s; same model, another upstream", key, kind, resp.served_by)
            return True
        self._event("llm.fallthrough", story_id, who, model=key, role=role, reason=kind)
        self._rest(key, role, story_id, who, kind)
        return False

    def _no_credit(self, provider: str, detail: str, story_id: str | None, who: str) -> None:
        """`provider` answered 402: every model of it is skipped for `billing_pause_s`, and the
        founder hears it once (`on_billing`). The calls go on through the other providers."""
        loop = asyncio.get_running_loop()
        first = self._unpaid.get(provider, 0) <= loop.time()
        # An empty account stays empty until someone tops it up: on tamagotchi (SP-024) Xiaomi
        # refused every half hour for a whole day. Each refusal in a row doubles the pause.
        n = self._refusals[provider] = self._refusals.get(provider, 0) + 1
        pause = min(self.config.models.billing_pause_s * 2 ** (n - 1), BILLING_PAUSE_MAX_S)
        self._unpaid[provider] = loop.time() + pause
        if not first:
            return
        self._event(
            "llm.billing",
            story_id,
            who,
            provider=provider,
            paused_s=pause,
            error=detail[:300],
        )
        if self.on_billing is not None:
            try:
                self.on_billing(provider, detail)
            except Exception:  # noqa: BLE001 - a notice must never stop the call going on
                log.exception("could not report the missing credit of %s", provider)

    def _event(self, type_: str, story_id: str | None, agent: str, **payload: Any) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(type_, story_id=story_id, agent=agent, **payload)
        except Exception:  # noqa: BLE001 - telling about a retry must never stop the retry
            log.exception("could not emit %s", type_)

    async def _one_pass(
        self,
        tier: str,
        cands: list[ModelCandidate],
        role: str,
        messages: list[Message],
        agent: str | None,
        story_id: str | None,
        tools: list[dict[str, Any]] | None,
        json_mode: bool,
        max_tokens: int | None,
        complexity: str | None,
        temperature: float | None,
        reasoning_effort: str | None,
        calls: _CallLog,
    ) -> RoutedCall | None:
        """Try each candidate once (with per-candidate retries). Returns the RoutedCall, or None
        when none answered; `calls` keeps every attempt for the trace."""
        loop = asyncio.get_running_loop()
        who = agent or role
        current = self.tracer.current()
        trace_story = current.story_id if current is not None else story_id

        def keep(text: str) -> str | None:
            refs = self.tracer.messages(trace_story, [Message("assistant", text)])
            return refs[0] if refs else None

        # same candidates, same tier: one that ran away for this role is tried last for a while
        cands = sorted(
            cands,
            key=lambda c: self._rested.get((f"{c.provider}/{c.model}", role), 0) > loop.time(),
        )
        thought_out: set[str] = set()  # models whose output room ran out on this very call
        for i, cand in enumerate(cands):
            key = f"{cand.provider}/{cand.model}"
            if same_model(cand) in thought_out and any(
                same_model(c) not in thought_out for c in cands[i + 1 :]
            ):
                # The same model behind another upstream thinks the same way about the same call:
                # three MiMo Pro upstreams ran 96k tokens each, 30 minutes a try, before another
                # model answered (app-batucada SF-004, 21/11). The next model gets it instead.
                calls.errors.append(f"{key}: mesmo modelo já esgotou o espaço nesta chamada")
                continue
            # Another candidate is ready after this one: an error goes to it at once instead of
            # retrying here (the Founder, 19/10: a direct API that fails hands the call to
            # OpenRouter on the first error, and is tried again only after a rest).
            backup = any(self._resting_until(c) <= loop.time() for c in cands[i + 1 :])
            if self._unpaid.get(cand.provider, 0) > loop.time():
                calls.errors.append(f"{key}: conta sem saldo")
                continue
            if self._cooldown.get(key, 0) > loop.time():
                calls.errors.append(f"{key}: em cooldown")
                continue
            try:
                prov = self.provider(cand.provider)
            except LLMError as exc:
                calls.errors.append(str(exc))
                continue
            if hasattr(prov, "available") and not prov.available():  # type: ignore[attr-defined]
                calls.errors.append(f"{key}: sem chave de API")
                continue
            effort = slot_effort(cand, reasoning_effort)
            if effort == NO_THINKING:
                effort = self.no_thinking(cand)  # what "no reasoning" is on this model
            if cand.plain_effort or key in self._no_effort:
                effort = ""  # a "direct" slot runs at the maker's default, or model rejects effort
            budget = min(
                max(self._room(effort, max_tokens, cand), self._fitted.get((key, role), 0)),
                self._ceiling(cand),
            )
            cuts = 0
            retry = 0
            stormed = False  # one more try on another upstream after a storm, then the next model
            while True:
                calls.count += 1
                attempt: dict[str, Any] = {"model": key, "max_tokens": budget}
                if effort:
                    attempt["effort"] = effort
                calls.attempts.append(attempt)
                started = loop.time()
                streamed = bool(getattr(prov, "streams", False))
                live = dict(model=key, role=role, tier=tier, effort=effort or "")
                self._live("start", story_id, who, **live)
                extra: dict[str, Any] = (
                    {"on_progress": self._progress(story_id, who, key, role, started, live)}
                    if streamed
                    else {}
                )
                if getattr(prov, "routes_upstreams", False):
                    await self._read_prices(prov, cand.model)
                if getattr(prov, "routes_upstreams", False) and (
                    skip := self._skipped_upstreams(cand.provider, cand.model)
                ):
                    extra["ignore_upstreams"] = skip
                    attempt["ignored_upstreams"] = skip
                # each call sets its own wait: nothing to reset
                token_wait.set(self.token_wait(key) if streamed else 0.0)
                self.calling[role] += 1
                try:
                    # A streamed call has no wall-clock limit: it fails on silence and its output
                    # room ends a runaway (ADR-0016 §4); the others keep `call_timeout_s`.
                    resp = await asyncio.wait_for(
                        prov.complete(
                            cand.model,
                            messages,
                            tools=tools,
                            temperature=temperature
                            if temperature is not None
                            else (cand.temperature or self.config.models.temperature),
                            max_tokens=budget,
                            json_mode=json_mode,
                            reasoning_effort=effort,
                            **extra,
                        ),
                        timeout=None if streamed else self.config.models.call_timeout_s,
                    )
                except TimeoutError:
                    limit = self.config.models.call_timeout_s
                    calls.errors.append(f"{key}: sem resposta em {limit:.0f}s")
                    attempt.update(outcome="timeout", ms=int((loop.time() - started) * 1000))
                    log.warning("%s não respondeu em %.0fs; próximo modelo", key, limit)
                    self._event(
                        "llm.fallthrough", story_id, who, model=key, role=role, reason="timeout"
                    )
                    # a hung upstream tends to stay hung for a while: rest it like a 5xx
                    self._cooldown[key] = loop.time() + limit
                    resp = None
                    break  # next candidate
                except QuotaExhausted as exc:
                    calls.errors.append(str(exc))
                    attempt.update(
                        outcome="quota",
                        status=exc.status,
                        retry_after=exc.retry_after,
                        ms=int((loop.time() - started) * 1000),
                    )
                    self._event(
                        "llm.fallthrough",
                        story_id,
                        who,
                        model=key,
                        role=role,
                        reason="billing" if exc.billing else "quota",
                        status=exc.status,
                    )
                    if exc.billing:
                        self._no_credit(cand.provider, str(exc), story_id, who)
                        resp = None
                        break  # next candidate, of another provider
                    # Honour the provider's hint; otherwise a 429 is a per-minute rate limit,
                    # anything else (503 overloaded) deserves a longer pause.
                    pause = exc.retry_after or (60.0 if exc.status == 429 else 300.0)
                    self._cooldown[key] = loop.time() + pause
                    resp = None
                    break  # next candidate
                except LoopDetected as exc:
                    # Cut on strong evidence of a loop (ADR-0016 §3): what it wrote was billed,
                    # and its tail is what tells the next reader what the loop looked like.
                    cost = self._record(exc.partial, cand, tier, role, agent, story_id)
                    calls.spent += cost
                    calls.errors.append(str(exc))
                    attempt.update(
                        outcome="storm" if exc.storm else "loop",
                        output_tokens=exc.partial.output_tokens,
                        cost_usd=round(cost, 6),
                        ms=int((loop.time() - started) * 1000),
                        loop=exc.sample[:300],
                        **({"served_by": exc.partial.served_by} if exc.partial.served_by else {}),
                        **_cut_tail(exc.partial, keep),
                    )
                    if exc.storm:
                        if self._stormed(
                            exc.partial, exc.sample, prov, cand, key, role, story_id, who, stormed
                        ):
                            stormed = True
                            continue  # the same model through another upstream
                        resp = None
                        break
                    log.warning("%s entrou em loop; cortado e próximo modelo", key)
                    self._event(
                        "llm.loop",
                        story_id,
                        who,
                        model=key,
                        role=role,
                        tokens=exc.partial.output_tokens,
                        sample=exc.sample[:200],
                    )
                    self._event(
                        "llm.fallthrough", story_id, who, model=key, role=role, reason="loop"
                    )
                    self._rest(key, role, story_id, who, "loop")
                    resp = None
                    break  # next candidate, same effort
                except LLMError as exc:
                    calls.errors.append(str(exc))
                    attempt.update(
                        outcome="error",
                        status=exc.status,
                        error=str(exc)[:300],
                        ms=int((loop.time() - started) * 1000),
                    )
                    # The model refused the effort parameter itself: retried here without it, and
                    # sent without it until the next reset (`_no_effort`). The candidate is config
                    # shared by every call and the panel, so it is not changed.
                    if effort and rejects_effort(exc):
                        self._no_effort.add(key)
                        effort = ""
                        budget = min(
                            max(self._room(effort, max_tokens, cand), self._fitted.get((key, role), 0)),
                            self._ceiling(cand),
                        )
                        self._event(
                            "llm.retry",
                            story_id,
                            who,
                            model=key,
                            role=role,
                            error=f"reasoning_effort rejeitado ({str(exc)[:100]}); reenviando sem a tag",
                            lost_s=round(loop.time() - started, 1),
                        )
                        continue
                    if context_overflow(exc):
                        # the request does not fit: the next model gets the same one; the caller
                        # compacts its history and calls again
                        self._event("llm.context_overflow", story_id, who, model=key, role=role)
                        raise ContextOverflow(str(exc), status=exc.status) from exc
                    if region_blocked(exc):
                        # the account allows no model hosted there: nothing changes until the
                        # founder does, so the model rests for hours and the call goes on
                        self._event(
                            "llm.fallthrough",
                            story_id,
                            who,
                            model=key,
                            role=role,
                            reason="region",
                            status=exc.status,
                        )
                        self._cooldown[key] = loop.time() + REGION_REST_S
                        resp = None
                        break
                    if model_not_found(exc) and self.on_model_gone:
                        # The provider does not have this id. Retrying cannot fix a name, so the
                        # founder hears about it once and the candidate is skipped meanwhile.
                        self.on_model_gone(cand, str(exc))
                    # No connection at all is our network, not the model: a backup through the
                    # same provider fails the same way, so the call is tried here again and the
                    # model is not rested (SP-039: the Mac woke offline, one ConnectError rested
                    # MiMo for five minutes and the Worker ran on Claude Haiku through the same
                    # OpenRouter, ten times the price and with no cache)
                    elsewhere = backup and (
                        not exc.offline
                        or any(
                            c.provider != cand.provider and self._resting_until(c) <= loop.time()
                            for c in cands[i + 1 :]
                        )
                    )
                    # The Founder's rule (19/10): with another candidate ready, the failed one is not
                    # retried. Through OpenRouter the same model tried again is another upstream,
                    # already "another ready": one more try there before the backup. SP-040: one
                    # 502 on MiMo Flash sent the Worker to Claude Haiku, rested MiMo for five
                    # minutes, and 28 calls ran at ten times the cost (no cache on the backup)
                    tries = (
                        self.max_retries
                        if not elsewhere
                        else ERROR_RETRIES_WITH_BACKUP
                        if getattr(prov, "routes_upstreams", False)
                        else 0
                    )
                    # In the middle of a task the model holds the session's cache: wait and try it
                    # again before giving it up (the Founder, 05/11), whatever is ready after it
                    session = current_session()
                    held = self._last_call.get(session) if session else None
                    waits = list(self.config.models.mid_task_retry_s or [])
                    if (
                        exc.retryable
                        and not exc.offline
                        and held is not None
                        and held[0] == cand.model
                        and retry < len(waits)
                    ):
                        self._event(
                            "llm.retry",
                            story_id,
                            who,
                            model=key,
                            role=role,
                            error=str(exc)[:200],
                            lost_s=round(loop.time() - started, 1),
                            wait_s=waits[retry],
                            mid_task=True,
                        )
                        await asyncio.sleep(waits[retry] * MID_TASK_WAIT_SCALE)
                        retry += 1
                        continue
                    if exc.retryable and retry < tries:
                        # said, not silent: a stream the provider dropped after 15 min of
                        # reasoning restarted from zero with no trace of why (contas Sprint 2)
                        self._event(
                            "llm.retry",
                            story_id,
                            who,
                            model=key,
                            role=role,
                            error=str(exc)[:200],
                            lost_s=round(loop.time() - started, 1),
                        )
                        await asyncio.sleep(0.5 * (2**retry))
                        retry += 1
                        continue
                    self._event(
                        "llm.fallthrough",
                        story_id,
                        who,
                        model=key,
                        role=role,
                        reason="error",
                        status=exc.status,
                    )
                    if elsewhere:
                        self._cooldown[key] = loop.time() + self.config.models.error_rest_s
                    resp = None
                    break
                finally:
                    self._live("end", story_id, who)  # answered, failed or cancelled
                    self.calling[role] -= 1
                    if self.calling[role] <= 0:
                        del self.calling[role]
                lost: dict[str, int] = {}
                try:  # every provider's loss; the upstream board only where upstreams are routed
                    lost = self._measure_cache(
                        cand,
                        messages,
                        resp,
                        story_id,
                        who,
                        board=bool(getattr(prov, "routes_upstreams", False)),
                    )
                except Exception:  # noqa: BLE001 - a measure never costs the call its answer
                    log.exception("cache measure failed for %s", key)
                cost = self._record(
                    resp,
                    cand,
                    tier,
                    role,
                    agent,
                    story_id,
                    cache_loss=self._loss_usd(cand, resp.served_by or "", lost),
                )
                calls.spent += cost
                if getattr(prov, "routes_upstreams", False) and overcounted(
                    resp.input_tokens, messages, tools
                ):
                    # Judged only on a session's first call on this upstream. Later in the same
                    # session the count grows past what is sent on every upstream of a reasoning
                    # model (SP-040: MiMo Pro from 0.35 to 1.8 tokens per character over a story,
                    # back to 0.35 on the first call after a switch, mostly read from the cache):
                    # the upstream keeps something of its own; measured, never a reason to leave.
                    here = upstream_slug(resp.served_by or "")
                    first = self._before_upstream.get(current_session(), "") != here
                    self._event(
                        "llm.overcounted" if first else "llm.hidden_context",
                        story_id,
                        who,
                        model=key,
                        role=role,
                        served_by=resp.served_by or None,
                        tokens=resp.input_tokens,
                        cached=resp.cached_tokens,
                        chars=sent_chars(messages, tools),
                        first_call=first,
                    )
                    if first:
                        self._avoid_upstream(cand.provider, resp.served_by, story_id, who, key)
                self._refusals.pop(cand.provider, None)  # it answered: the account has credit
                # The output room ran out even when the provider calls it `tool_calls`: a storm on
                # tamagotchi ended at exactly 96000 tokens that way (ADR-0036 §2). An answer that
                # says it stopped is believed: some providers leave reasoning out of `max_tokens`.
                cut = resp.truncated or (
                    resp.output_tokens >= budget
                    and resp.finish_reason.lower() not in ("stop", "end_turn", "")
                )
                storm = tool_storm(
                    [(c.name, json.dumps(c.arguments, sort_keys=True)) for c in resp.tool_calls]
                )
                # garbage instead of an answer: the upstream, not the model's thinking
                garbage = "" if storm or cut else garbled(resp.content or "", messages)
                if not storm and not cut and not garbage:
                    self._answer_ms.setdefault(key, collections.deque(maxlen=30)).append(
                        resp.duration_ms or int((loop.time() - started) * 1000)
                    )
                attempt.update(
                    outcome="storm" if storm else "cut" if cut else "garbled" if garbage else "ok",
                    finish_reason=resp.finish_reason,
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    cost_usd=round(cost, 6),
                    ms=resp.duration_ms or int((loop.time() - started) * 1000),
                    **({"served_by": resp.served_by} if resp.served_by else {}),
                    **(
                        {"reasoning_tokens": resp.reasoning_tokens} if resp.reasoning_tokens else {}
                    ),
                    **(
                        _cut_tail(resp, keep)
                        if cut or resp.reasoning_tokens > LONG_REASONING_TOKENS
                        else {}
                    ),
                )
                if storm:
                    # a whole answer that is a storm (not streamed, or written in one chunk)
                    calls.errors.append(f"{key}: chamadas de ferramenta em massa ({storm})")
                    if self._stormed(resp, storm, prov, cand, key, role, story_id, who, stormed):
                        stormed = True
                        continue
                    resp = None
                    break
                if garbage:
                    calls.errors.append(f"{key}: resposta ilegível de {resp.served_by or key}")
                    if self._stormed(
                        resp, garbage, prov, cand, key, role, story_id, who, stormed, "garbled"
                    ):
                        stormed = True
                        continue
                    resp = None
                    break
                if not cut:
                    if cuts:
                        self._fitted[(key, role)] = budget
                    break
                # Cut mid-answer: the text or tool call is unusable. More room, never less
                # thinking (ADR-0016): the effort was chosen for what the call decides. At the
                # ceiling the next candidate gets the same call.
                bigger = min(budget * 2, self._ceiling(cand))
                if cuts >= self.config.models.truncation_retries or bigger == budget:
                    calls.errors.append(f"{key}: {budget} tokens{TRUNCATED_SUFFIX}")
                    self._event(
                        "llm.fallthrough",
                        story_id,
                        who,
                        model=key,
                        role=role,
                        reason="cut",
                        max_tokens=budget,
                    )
                    self._rest(key, role, story_id, who, "cut")
                    thought_out.add(same_model(cand))
                    resp = None
                    break
                log.warning(
                    "%s cortou a resposta em %d tokens; nova tentativa com %d", key, budget, bigger
                )
                self._event(
                    "llm.cut",
                    story_id,
                    who,
                    model=key,
                    role=role,
                    max_tokens=budget,
                    next_max_tokens=bigger,
                    effort=effort or None,
                )
                cuts += 1
                calls.cuts += 1
                budget = bigger
            if resp is not None:
                return RoutedCall(
                    response=resp,
                    tier=tier,
                    candidate=cand,
                    cost_usd=round(calls.spent, 6),
                    attempts=calls.count,
                    cuts=calls.cuts,
                    effort=effort or "",
                )
        return None

    def _record(
        self,
        resp: LLMResponse,
        cand: ModelCandidate,
        tier: str,
        role: str,
        agent: str | None,
        story_id: str | None,
        *,
        cache_loss: str = "",
    ) -> float:
        """Meter one answered call, cut or not: a truncated answer was still paid for. What the
        provider says it charged wins over the price table (OpenRouter's `usage.cost`).
        `cache_loss`: what the call paid for prompt the cache should have served, by cause."""
        if not self.tracker:
            return resp.cost_usd or 0.0
        span = self.tracer.current()
        return self.tracker.record(
            UsageRecord(
                agent=agent or role,
                role=role,
                provider=cand.provider,
                model=cand.model,
                tier=tier,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                cached_tokens=resp.cached_tokens,
                duration_ms=resp.duration_ms,
                story_id=story_id,
                reported_cost=resp.cost_usd,
                served_by=resp.served_by,
                finish_reason=resp.finish_reason,
                span_id=span.id if span else "",
                cache_loss=cache_loss,
                list_cost_usd=resp.list_cost_usd or 0.0,
                allowance_usd=resp.allowance_usd,
            )
        )

    async def aclose(self) -> None:
        for p in self._providers.values():
            await p.aclose()
