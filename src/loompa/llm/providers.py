"""Provider adapters. One OpenAI-compatible HTTP adapter covers DeepSeek, Gemini (OpenAI
endpoint), OpenRouter, Groq, Ollama and vLLM; a native Anthropic adapter is optional."""

from __future__ import annotations

import collections
import json
import os
import re
import time
import unicodedata
import uuid
import zlib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

import httpx

from loompa import __version__
from loompa.config.schema import ProviderConfig

# Our own name on every call (plan 25.8): OpenCode Go refuses generic HTTP-library user agents.
USER_AGENT = f"loompa/{__version__}"


def resolve_key(env_name: str, secrets: Mapping[str, str] | None = None) -> str:
    """Key value for `env_name`: secrets files first, process environment as fallback."""
    if not env_name:
        return ""
    if secrets is not None:
        val = secrets.get(env_name)
        if val:
            return val
    return os.environ.get(env_name, "")


class EnginePaused(BaseException):  # noqa: N818 - a signal, not an error
    """The founder paused the line: no new model call starts, the ones in flight finish. A
    BaseException on purpose, like `CancelledError`: every `except Exception` an agent keeps for
    an advisory call (triage, review) would otherwise read the pause as "the model is down" and
    take its fallback path."""


class LLMError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retryable: bool = False,
        offline: bool = False,
    ):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.offline = offline  # no connection was made at all: our network, not the model


def _network_error(name: str, exc: Exception) -> LLMError:
    return LLMError(
        f"{name}: falha de rede ({type(exc).__name__})",
        retryable=True,
        offline=isinstance(exc, httpx.ConnectError | httpx.ConnectTimeout),
    )


class ContextOverflow(LLMError):
    """The request is longer than the model's context window. Another model or a retry gets the
    same request, so the caller compacts its history and calls again (20/10)."""


# How providers word it: OpenAI `context_length_exceeded`, Anthropic "prompt is too long",
# OpenRouter "maximum context length", Google "input token count … exceeds the maximum"
_OVERFLOW = re.compile(
    r"context[_ ]length|context window|maximum context|prompt is too long|input is too long|"
    r"too many (?:input )?tokens|reduce the length|exceeds the maximum|token count .* exceeds",
    re.IGNORECASE,
)


def context_overflow(exc: LLMError) -> bool:
    return exc.status in (None, 400, 413, 422) and bool(_OVERFLOW.search(str(exc)))


class LoopDetected(LLMError):
    """A streamed answer caught repeating itself (ADR-0016 §3): cut on strong evidence only.
    `partial` is what was written up to the cut, so the attempt is still metered and traced.
    `storm`: the repetition was tool calls, not text (ADR-0036 §2)."""

    def __init__(self, message: str, *, partial: LLMResponse, sample: str, storm: bool = False):
        super().__init__(message, retryable=False)
        self.partial = partial
        self.sample = sample
        self.storm = storm


# A tool-call storm (ADR-0036 §2): one answer asking for more tool calls than any real step needs,
# or the same call over and over. Measured on tamagotchi (07-09/10, 2429 answers): every answer
# that was not degenerate asked for fewer than 20 calls, and 1918 of them for 1 to 5. The 32
# degenerate ones, all from one upstream of one model, asked for 2,500 to 5,300 each, up to 96%
# of them repeats, writing to the 96k ceiling for 5 to 18 minutes.
STORM_CALLS = 40
STORM_REPEATS = 10


def tool_storm(calls: list[tuple[str, str]]) -> str:
    """Why `calls` (name, raw arguments) is a storm, or "" when it is not."""
    if len(calls) > STORM_CALLS:
        return f"{len(calls)} tool calls in one answer"
    if not calls:
        return ""
    (name, args), n = collections.Counter(calls).most_common(1)[0]
    if n >= STORM_REPEATS:
        return f"the same tool call {n} times in one answer: {name} {args[:120]}"
    return ""


GARBLE_MIN_CHARS = 150  # an answer shorter than this is not judged
GARBLE_SHARE = 0.2  # past this share of characters the conversation never used, it is garbage


def _char_kind(ch: str) -> str:
    """The family a character belongs to: ASCII, or the first word of its Unicode name (LATIN,
    CJK, IDEOGRAPHIC, CYRILLIC, FULLWIDTH…): a script for letters, a family for punctuation."""
    if ord(ch) < 128:
        return "ASCII"
    try:
        return unicodedata.name(ch).split()[0]
    except ValueError:
        return "?"


def garbled(text: str, messages: list[Message]) -> str:
    """Why an answer is garbage, or "": most of its characters belong to families the
    conversation never used (Chinese commas and ideographs, Cyrillic, Cherokee in a talk in
    Portuguese and English). Language-agnostic: a talk in Chinese has those in the request. SP-040:
    MiMo Flash on one upstream answered the UX's screens with soups like "义不存在，指是一通常字",
    three times in a row, and the round ended with no screen; 6,980 sound answers of tamagotchi's
    traces have none past 2% (the three garbled ones: 23%, 43%, 44%)."""
    chars = [c for c in text if not c.isspace()]
    if len(chars) < GARBLE_MIN_CHARS:
        return ""
    seen = {_char_kind(c) for m in messages for c in (m.content or "") if not c.isspace()}
    strange = [c for c in chars if _char_kind(c) not in seen]
    share = len(strange) / len(chars)
    if share < GARBLE_SHARE:
        return ""
    return f"{share:.0%} of the answer in characters the conversation never used: " + "".join(
        strange[:40]
    )


def upstream_slug(served_by: str) -> str:
    """OpenRouter's slug for the upstream it names in `provider` ("Io Net" -> "io-net"), the
    form `provider.ignore` takes (checked against /models/<id>/endpoints, 09/10)."""
    return re.sub(r"[^a-z0-9]+", "-", (served_by or "").lower()).strip("-")


# How each provider says "I do not have that model". A 404 is the documented answer, but the one
# that matters in practice is OpenRouter's, which returns 400 with a sentence. Checked against
# the real API: `{"error":{"message":"x/y is not a valid model ID","code":400}}`.
_NO_SUCH_MODEL = (
    "not a valid model",
    "no endpoints found",
    "model not found",
    "unknown model",
    "does not exist",
    "no such model",
    "invalid model",
)


def model_not_found(exc: LLMError) -> bool:
    """Whether the provider answered that this model id is not one of its own.

    Retrying cannot fix a name, so the router skips the candidate and the founder hears about it
    once (`loompa.models_sync.ModelWatch`)."""
    if exc.status == 404:
        return True
    text = str(exc).lower()
    return exc.status == 400 and any(phrase in text for phrase in _NO_SUCH_MODEL)


def region_blocked(exc: LLMError) -> bool:
    """OpenCode's 400 for a model hosted outside the regions the account allows ("This Go model
    is hosted outside Europe and the United States. Select Global ..."): the account's setting,
    not the call, so retrying cannot help until the founder changes it."""
    return exc.status == 400 and "hosted outside" in str(exc).lower()


class QuotaExhausted(LLMError):
    """Rate limit / quota. `retry_after` (seconds) is the provider's own hint when it gave one."""

    def __init__(
        self, message: str, *, status: int | None = None, retry_after: float | None = None
    ):
        super().__init__(message, status=status, retryable=True)
        self.retry_after = retry_after

    @property
    def billing(self) -> bool:
        """402: the account has no credit left. Not a rate limit: nothing changes until someone
        tops it up, so it is paused for hours and the founder is told (ADR-0036 §1)."""
        return self.status == 402


def _retry_after_seconds(resp: httpx.Response) -> float | None:
    """Best-effort: `Retry-After` header, Gemini's `retryDelay: "23s"` detail, or an
    OpenAI-style "try again in 12.3s" message. None when the provider gave no hint.

    Never raises. It is evaluated while a `QuotaExhausted` is being built, so an exception
    here replaces the quota error with itself and escapes the router's fall-through: a rate
    limit then kills the call instead of pausing the model."""
    header = resp.headers.get("retry-after")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass
    try:
        body = resp.json()
    except ValueError:
        return None
    # Google's OpenAI-compatible endpoint wraps the error in a list: `[{"error": {...}}]`.
    if isinstance(body, list):
        body = next((item for item in body if isinstance(item, dict)), {})
    err = (body.get("error") or {}) if isinstance(body, dict) else {}
    if isinstance(err, dict):
        for detail in err.get("details") or []:
            delay = detail.get("retryDelay") if isinstance(detail, dict) else None
            if isinstance(delay, str) and delay.endswith("s"):
                try:
                    return float(delay[:-1])
                except ValueError:
                    pass
        m = re.search(r"try again in ([\d.]+)\s*(ms|s)", str(err.get("message", "")))
        if m:
            secs = float(m.group(1))
            return secs / 1000 if m.group(2) == "ms" else secs
    return None


def _error_message(resp: httpx.Response) -> str:
    """The provider's own sentence for a refusal (`{"error": {"message": ...}}`), or "". Never
    raises, for the same reason as `_retry_after_seconds`."""
    try:
        body = resp.json()
    except ValueError:
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    msg = err.get("message") if isinstance(err, dict) else err
    return str(msg).strip() if isinstance(msg, str) else ""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    # Provider metadata that must come back with the call. Gemini 3 attaches a thought signature
    # (`extra_content`) to every function call it makes and answers 400 if the next request does
    # not return it. Opaque to everyone but the adapter that produced it.
    extra: dict[str, Any] | None = field(default=None, repr=False, compare=False)


@dataclass
class Message:
    role: str  # system | user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None
    cache: bool = False  # stable prefix block: providers with explicit prompt caching mark it
    # Pictures that go with a user message, as `data:image/...;base64,` URLs (plan 15.1: the UX
    # looks at its own screens). Sent only to the models in `models.vision`, when there are any.
    images: list[str] = field(default_factory=list)


def has_images(messages: list[Message]) -> bool:
    return any(m.images for m in messages)


def image_data_url(data: bytes, media_type: str = "image/png") -> str:
    import base64

    return f"data:{media_type};base64,{base64.b64encode(data).decode()}"


def _split_data_url(url: str) -> tuple[str, str]:
    """`data:image/png;base64,AAAA` -> ("image/png", "AAAA")."""
    head, _, data = url.partition(",")
    return head.removeprefix("data:").split(";", 1)[0] or "image/png", data


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall]
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    finish_reason: str = ""
    duration_ms: int = 0
    raw: dict[str, Any] | None = None
    # What the provider says the call cost in USD, when it says it (OpenRouter's `usage.cost`);
    # None means the factory's price table decides.
    cost_usd: float | None = None
    served_by: str = ""  # who actually ran it behind a router (OpenRouter's `provider`)
    reasoning_tokens: int = 0  # part of `output_tokens` the model spent thinking
    # The call at the list price, when the provider says it (OpenCode's `opencode.list_cost`)
    list_cost_usd: float | None = None
    # What the call counted toward the plan's monthly allowance (OpenCode's `opencode.allowance`)
    allowance_usd: float | None = None

    @property
    def text(self) -> str:
        return self.content or ""

    @property
    def truncated(self) -> bool:
        """The model ran out of output budget mid-answer (OpenAI `length`, Anthropic
        `max_tokens`, Gemini `MAX_TOKENS`): the text or the tool call is incomplete."""
        return self.finish_reason.lower() in ("length", "max_tokens")


class LLMProvider:
    name: str = "base"
    # A streamed provider has no wall-clock limit: it fails when nothing arrives for a while,
    # and reports progress (`on_progress`) while it writes (ADR-0016 §4).
    streams: bool = False

    async def complete(
        self,
        model: str,
        messages: list[Message],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        json_mode: bool = False,
        reasoning_effort: str = "",
    ) -> LLMResponse:
        raise NotImplementedError

    async def aclose(self) -> None:
        return None


def _openai_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("parameters", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]


# Documented bypass for function calls Gemini did not make itself (a history that came from
# another model, or from a scripted provider).
SKIP_SIGNATURE_VALIDATION = "skip_thought_signature_validator"


def is_google_endpoint(base_url: str) -> bool:
    return "googleapis.com" in base_url


# The conversation a call belongs to (one tool loop). OpenRouter routes every call of a session to
# the provider that served the first one, so the provider's prompt cache keeps hitting; without
# it the key is a hash of the first two messages, which a rewritten opening would change.
_session: ContextVar[str] = ContextVar("loompa_llm_session", default="")
# The router's wait for a token on this call, when it knows the model (0: the provider's own)
token_wait: ContextVar[float] = ContextVar("loompa_token_wait", default=0.0)


# The tool loop a call belongs to. A session spans every loop of one agent on one story (cost
# analysis of November, C2), so what must hold inside one loop (the system block unchanged, the
# loops a cache miss happened on) is told by this one.
_loop: ContextVar[str] = ContextVar("loompa_llm_loop", default="")


def current_session() -> str:
    """The session the calls made here belong to ("" outside one)."""
    return _session.get()


def current_loop() -> str:
    """The tool loop the calls made here belong to ("" outside one)."""
    return _loop.get()


@contextmanager
def llm_session(key: str, loop: str = "") -> Iterator[None]:
    """Calls made inside belong to the session `key` (at most 256 characters) and, when given,
    to the tool loop `loop`."""
    token = _session.set(key[:256])
    loop_token = _loop.set(loop)
    try:
        yield
    finally:
        _loop.reset(loop_token)
        _session.reset(token)


def is_openrouter_endpoint(base_url: str) -> bool:
    return "openrouter.ai" in base_url


# The founder's "faster" and "less waiting" are preferences, not an order: `provider.sort`
# switches OpenRouter's default routing off, and that routing is what keeps a conversation on the
# upstream that holds its prompt cache. Sorted by throughput, SP-039 sent all of MiMo Flash to
# Cohere, which lost 20-40% of the cache every day. A preference only moves the upstreams below it
# to the end of the line. The factory's own measures (SP-032..039, tokens per second of answers
# over 3k tokens): MiMo Pro on DeepInfra and Xiaomi 36-37, the others 55-80; MiMo Flash 48-195.
MIN_TOKENS_PER_S = 40
MAX_FIRST_TOKEN_S = 5


def upstream_preference(choice: str) -> dict[str, Any]:
    """The `provider` fields for the founder's route choice (Settings, OpenRouter's route)."""
    if choice == "throughput":
        return {"preferred_min_throughput": {"p50": MIN_TOKENS_PER_S}}
    if choice == "latency":
        return {"preferred_max_latency": {"p50": MAX_FIRST_TOKEN_S}}
    if choice == "price":
        return {"sort": "price"}  # the founder's explicit choice: the cheapest per token
    return {}


def _openai_tool_call(tc: ToolCall, *, google: bool, dummy_signature: bool) -> dict[str, Any]:
    call: dict[str, Any] = {
        "id": tc.id,
        "type": "function",
        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
    }
    # Other OpenAI-compatible servers may reject unknown message fields, so only Google gets it.
    extra = tc.extra
    if google and extra is None and dummy_signature:
        extra = {"google": {"thought_signature": SKIP_SIGNATURE_VALIDATION}}
    if google and extra:
        call["extra_content"] = extra
    return call


def _openai_messages(
    messages: list[Message], *, google: bool = False, dummy_signature: bool = False
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
        elif m.role == "assistant" and m.tool_calls:
            out.append(
                {
                    "role": "assistant",
                    "content": m.content or None,
                    "tool_calls": [
                        _openai_tool_call(tc, google=google, dummy_signature=dummy_signature)
                        for tc in m.tool_calls
                    ],
                }
            )
        elif m.images and m.role == "user":
            out.append(
                {
                    "role": "user",
                    # pictures before the text that refers to them, as the providers' vision
                    # guides recommend (the Anthropic branch below does the same)
                    "content": [
                        *({"type": "image_url", "image_url": {"url": u}} for u in m.images),
                        {"type": "text", "text": m.content},
                    ],
                }
            )
        else:
            out.append({"role": m.role, "content": m.content})
    return out


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        val = json.loads(raw or "{}")
        return val if isinstance(val, dict) else {"value": val}
    except json.JSONDecodeError:
        return {"_raw": raw}


def _cached_tokens(usage: Mapping[str, Any]) -> int:
    """Cached prompt tokens. `prompt_tokens_details` is `{"cached_tokens": N}` on OpenAI-shaped
    servers and `prompt_cache_hit_tokens` on DeepSeek; anything else counts as zero."""
    details = usage.get("prompt_tokens_details")
    cached = (
        (details.get("cached_tokens") if isinstance(details, dict) else None)
        or usage.get("prompt_cache_hit_tokens")
        or 0
    )
    return int(cached or 0)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def reported_cost(usage: Mapping[str, Any]) -> float | None:
    """The call's cost as the provider billed it, or None when it does not say.

    OpenRouter puts it in `usage.cost` (USD) on every answer; it is the price of the provider
    that served the call, which the public catalogue does not tell (checked live on 2026-09-30:
    one model is served by 29 providers between US$ 0.04 and 0.66). With the founder's own key
    at the upstream provider (BYOK), `cost` is only OpenRouter's fee and the inference is billed
    upstream: `cost_details.upstream_inference_cost` is added."""
    cost = _number(usage.get("cost"))
    if cost is None:
        return None
    if usage.get("is_byok"):
        details = usage.get("cost_details")
        upstream = (
            _number(details.get("upstream_inference_cost")) if isinstance(details, dict) else None
        )
        cost += upstream or 0.0
    return max(cost, 0.0)


def list_cost(data: Mapping[str, Any]) -> float | None:
    """OpenCode's `opencode.list_cost`: the call at list price, peak hours included. The docs put
    the `opencode` block next to the usage data; both places are read."""
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    for block in (usage.get("opencode"), data.get("opencode")):
        if isinstance(block, dict) and (value := _number(block.get("list_cost"))) is not None:
            return max(value, 0.0)
    return None


def allowance(data: Mapping[str, Any]) -> float | None:
    """OpenCode Go's `opencode.allowance`: how much the call counted toward the plan's monthly
    limit. The docs give neither its unit nor its shape; the limits are dollar amounts, so a
    number is read as US$, and a block as its first dollar-looking field."""
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    for block in (usage.get("opencode"), data.get("opencode")):
        if not isinstance(block, dict) or "allowance" not in block:
            continue
        raw = block["allowance"]
        if isinstance(raw, dict):
            raw = next(
                (raw[k] for k in ("used", "usd", "cost", "amount", "value") if k in raw), None
            )
        if (value := _number(raw)) is not None:
            return max(value, 0.0)
    return None


def _reasoning_tokens(usage: Mapping[str, Any]) -> int:
    details = usage.get("completion_tokens_details")
    value = details.get("reasoning_tokens") if isinstance(details, dict) else None
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else 0


def _parse_openai_response(data: Any, model: str, provider: str, duration_ms: int) -> LLMResponse:
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    usage = data.get("usage") or {}
    served_by = data.get("provider")
    tool_calls = [
        ToolCall(
            tc.get("id") or f"call_{i}",
            tc["function"]["name"],
            _parse_args(tc["function"].get("arguments")),
            extra=tc["extra_content"] if isinstance(tc.get("extra_content"), dict) else None,
        )
        for i, tc in enumerate(msg.get("tool_calls") or [])
        if tc.get("function")
    ]
    return LLMResponse(
        content=msg.get("content") or "",
        tool_calls=tool_calls,
        model=data.get("model") or model,
        provider=provider,
        input_tokens=int(usage.get("prompt_tokens") or 0),
        output_tokens=int(usage.get("completion_tokens") or 0),
        cached_tokens=_cached_tokens(usage),
        finish_reason=choice.get("finish_reason") or "",
        duration_ms=duration_ms,
        raw=data,
        cost_usd=reported_cost(usage),
        served_by=served_by if isinstance(served_by, str) else "",
        reasoning_tokens=_reasoning_tokens(usage),
        list_cost_usd=list_cost(data),
        allowance_usd=allowance(data),
    )


# The loop detector (ADR-0016 §3) cuts only on strong evidence: in the last LOOP_WINDOW characters
# of what the model writes, one sentence pattern (literal text, with code spans, numbers and quotes
# masked) making up most of the lines. Text with almost no sentences to count (a degenerate
# repetition of words) is judged by how well it compresses instead.
# Calibrated live (2026-10-01): real reasoning compressed ~2.7x with no pattern above 2 lines; the
# second smoke run's loop ("doesn't use `tibetan`. Good." for hundreds of scripts) had one pattern
# in 99% of its lines and compressed 38x. A compression rule for all text was tried and dropped the
# same day: it cut a converging plan at 17x (it had re-written the same code snippet a few times
# while deliberating). Deliberation is thinking; the output room bounds it.
# A loop can also be a cycle of a few sentences: `contas` Sprint 2's Product Owner wrote 96k tokens
# of 'Need maybe "description" for C1 "…". Good.' over three alternating lines (a period inside the
# quotes also splits one sentence in two), each ~33% of the window, so no single pattern passed
# the share. The rule counts every line whose pattern repeats LOOP_CYCLE_MIN times or more.
LOOP_WINDOW = 12000
LOOP_CHECK_EVERY = 4000
LOOP_MIN_REPEATS = 30
LOOP_MIN_SHARE = 0.5
LOOP_CYCLE_MIN = 8  # a pattern counts toward a cycle from this many repeats in the window
LOOP_FEW_SENTENCES = 5  # below this, the text has too few sentences for the pattern rule
LOOP_MIN_RATIO = 30.0
_SENTENCES = re.compile(r"[\n.!?]+")


def _pattern(sentence: str) -> str:
    s = re.sub(r"`[^`]*`", "`x`", sentence.lower())
    s = re.sub(r"\d+(?:\.\d+)?", "0", s)
    s = re.sub(r"'[^'\n]*'|\"[^\"\n]*\"", "'x'", s)
    return re.sub(r"\s+", " ", s).strip()


def _tail(parts: list[str], size: int = LOOP_WINDOW) -> str:
    """The last `size` characters of a list of stream deltas, without joining all of it."""
    out: list[str] = []
    n = 0
    for piece in reversed(parts):
        out.append(piece)
        n += len(piece)
        if n >= size:
            break
    return "".join(reversed(out))[-size:]


def repetition(text: str) -> str:
    """Why the end of `text` is a loop, or "" when it is not (see LOOP_* above)."""
    window = text[-LOOP_WINDOW:]
    if len(window) < LOOP_WINDOW // 2:
        return ""
    lines = [x for x in _SENTENCES.split(window) if len(x.strip()) >= 20]
    if len(lines) >= LOOP_FEW_SENTENCES:
        counts = collections.Counter(_pattern(x) for x in lines)
        pattern, n = counts.most_common(1)[0]
        if n >= LOOP_MIN_REPEATS and n / len(lines) >= LOOP_MIN_SHARE:
            return f"one sentence pattern {n} times in {len(lines)}: {pattern[:120]}"
        cycle = [(p, k) for p, k in counts.most_common() if k >= LOOP_CYCLE_MIN]
        looped = sum(k for _, k in cycle)
        if looped >= LOOP_MIN_REPEATS and looped / len(lines) >= LOOP_MIN_SHARE:
            return (
                f"a cycle of {len(cycle)} sentence patterns, {looped} of {len(lines)} lines: "
                f"{pattern[:120]}"
            )
        return ""
    raw = window.encode()
    ratio = len(raw) / max(1, len(zlib.compress(raw, 6)))
    if ratio >= LOOP_MIN_RATIO:
        return f"text with no sentences compresses {ratio:.0f}x: {window[-120:]}"
    return ""


LIVE_TAIL = 1200  # characters of the stream the backstage shows live, like an agent CLI
_PATH_ARG = re.compile(r'"path"\s*:\s*"([^"]+)"')


class _StreamedAnswer:
    """An OpenAI-shaped answer assembled from its server-sent chunks: content, reasoning and
    tool-call deltas (merged by index), the finish reason, and the usage of the last chunk."""

    def __init__(self) -> None:
        self.content: list[str] = []
        self.reasoning: list[str] = []
        self.calls: dict[int, dict[str, Any]] = {}
        self.finish = ""
        self.usage: dict[str, Any] = {}
        self.opencode: dict[str, Any] = {}
        self.model = ""
        self.provider = ""
        self.error: Any = None
        self.done = False
        # characters written so far (content, reasoning, tool arguments): a chunk carries several
        # tokens, so counting chunks read 7k for a call that wrote 18k (live, 2026-10-01)
        self.chars = 0
        self._checked = 0
        # the calls whose deltas are over (a later index started), as (name, arguments)
        self._finished: list[tuple[str, str]] = []
        # what the last token was: reasoning ("thinking"), the answer ("answering") or the
        # arguments of a tool call ("tool"), for the panel's live line (Founder, 27/10)
        self.mode = ""
        # everything it wrote, in order, as (kind, text) pieces: "thinking", "answering" or
        # "tool:<name>". The panel gets what is new since its last look (`now`), so the backstage
        # can show the whole stream from its start, not only its tail (Founder, 27/10)
        self.log: list[list[str]] = []
        self._sent = (0, 0)  # (piece, characters of it) the panel already has

    @property
    def tokens(self) -> int:
        """Roughly the tokens written so far (four characters each)."""
        return self.chars // 4

    def looping(self) -> str:
        """Every LOOP_CHECK_EVERY characters, whether the answer is repeating itself."""
        if self.chars - self._checked < LOOP_CHECK_EVERY:
            return ""
        self._checked = self.chars
        return repetition(_tail(self.reasoning)) or repetition(_tail(self.content))

    def storm(self) -> str:
        """Whether the tool calls written so far are a storm (`tool_storm`). Checked as each call
        ends: the storm must be cut minutes before the output ceiling ends it."""
        return tool_storm(self._finished)

    def feed(self, line: str) -> bool:
        """Read one line of the stream; True when it carried tokens (progress)."""
        line = line.strip()
        if not line.startswith("data:"):  # blank separators and ": keep-alive" comments
            return False
        data = line[5:].strip()
        if data == "[DONE]":
            self.done = True
            return False
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError:
            return False
        if not isinstance(chunk, dict):
            return False
        if chunk.get("error"):
            self.error, self.done = chunk["error"], True
            return False
        self.model = chunk.get("model") or self.model
        if isinstance(chunk.get("provider"), str):
            self.provider = chunk["provider"]
        if isinstance(chunk.get("usage"), dict):
            self.usage = chunk["usage"]
        if isinstance(chunk.get("opencode"), dict):
            self.opencode = chunk["opencode"]
        got = False
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                self.content.append(delta["content"])
                self.chars += len(delta["content"])
                got, self.mode = True, "answering"
                self._write("answering", delta["content"])
            thought = delta.get("reasoning") or delta.get("reasoning_content")
            if isinstance(thought, str) and thought:
                self.reasoning.append(thought)
                self.chars += len(thought)
                got, self.mode = True, "thinking"
                self._write("thinking", thought)
            for tc in delta.get("tool_calls") or []:
                if self._merge_call(tc):
                    got, self.mode = True, "tool"
                    fn = (tc.get("function") or {})
                    name = self.calls[max(self.calls)]["function"]["name"]
                    self._write(f"tool:{name}", fn.get("arguments") or "", new=bool(fn.get("name")))
            if choice.get("finish_reason"):
                self.finish = choice["finish_reason"]
        return got

    def _merge_call(self, tc: dict[str, Any]) -> bool:
        index = int(tc.get("index", len(self.calls)))
        if index not in self.calls and self.calls:
            last = self.calls[max(self.calls)]["function"]
            self._finished.append((last["name"], last["arguments"]))
        cur = self.calls.setdefault(
            index,
            {"id": None, "type": "function", "function": {"name": "", "arguments": ""}},
        )
        if tc.get("id"):
            cur["id"] = tc["id"]
        fn = tc.get("function") or {}
        name = fn.get("name") or ""
        if name:
            have = cur["function"]["name"]
            # most servers send the name once; one that repeats it whole must not double it
            cur["function"]["name"] = name if not have or name.startswith(have) else have + name
        if fn.get("arguments"):
            cur["function"]["arguments"] += fn["arguments"]
            self.chars += len(fn["arguments"])
        if isinstance(tc.get("extra_content"), dict):  # Gemini's thought signature
            cur["extra_content"] = tc["extra_content"]
        return bool(name or fn.get("arguments"))

    def _write(self, kind: str, text: str, *, new: bool = False) -> None:
        if self.log and self.log[-1][0] == kind and not new:
            self.log[-1][1] += text
        else:
            self.log.append([kind, text])

    def news(self) -> list[list[str]]:
        """The pieces written since the last call, as (kind, text): the panel appends them."""
        piece, at = self._sent
        out: list[list[str]] = []
        for i in range(piece, len(self.log)):
            kind, text = self.log[i]
            start = at if i == piece else 0
            if len(text) > start or (i > piece and not text):
                out.append([kind, text[start:]])
        if self.log:
            self._sent = (len(self.log) - 1, len(self.log[-1][1]))
        return out

    def now(self) -> dict[str, Any]:
        """What the model is writing right now, for the panel only: the kind of token, the tool
        and the file it is preparing, and the last characters of that stream."""
        out: dict[str, Any] = {"mode": self.mode}
        if self.mode == "tool" and self.calls:
            fn = self.calls[max(self.calls)]["function"]
            out["tool"] = fn["name"]
            if m := _PATH_ARG.search(fn["arguments"]):
                out["path"] = m.group(1)[:200]
            out["tail"] = fn["arguments"][-LIVE_TAIL:]
        elif self.mode in ("thinking", "answering"):
            out["tail"] = _tail(self.reasoning if self.mode == "thinking" else self.content, LIVE_TAIL)
        out["news"] = self.news()
        return out

    def as_response(self) -> dict[str, Any]:
        """The same shape a non-streamed call returns, so one parser reads both."""
        msg: dict[str, Any] = {"role": "assistant", "content": "".join(self.content) or None}
        if self.reasoning:
            msg["reasoning"] = "".join(self.reasoning)
        if self.calls:
            msg["tool_calls"] = [
                {**c, "id": c["id"] or f"call_{i}"} for i, c in sorted(self.calls.items())
            ]
        data: dict[str, Any] = {
            "model": self.model,
            "choices": [{"message": msg, "finish_reason": self.finish}],
            "usage": self.usage,
        }
        if self.provider:
            data["provider"] = self.provider
        if self.opencode:
            data["opencode"] = self.opencode
        return data


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        name: str,
        cfg: ProviderConfig,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 180.0,
        secrets: Mapping[str, str] | None = None,
        idle_s: float = 300.0,
        token_idle_s: float = 900.0,
    ):
        self.name = name
        self.cfg = cfg
        self.base_url = cfg.base_url.rstrip("/")
        self.google = is_google_endpoint(self.base_url)
        self.api_key = resolve_key(cfg.api_key_env, secrets)
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._owned = client is None
        self.idle_s = idle_s
        self.token_idle_s = token_idle_s

    @property
    def streams(self) -> bool:  # type: ignore[override]
        # Gemini's endpoint stays whole: its streamed thought signatures were never checked
        # against a real key, and a broken signature fails every tool call (ADR-0016 §4).
        return self.cfg.stream and not self.google

    def available(self) -> bool:
        return bool(self.api_key) or not self.cfg.api_key_env

    @property
    def routes_upstreams(self) -> bool:
        """OpenRouter serves each model through several upstreams and takes `provider.ignore`."""
        return is_openrouter_endpoint(self.base_url)

    async def endpoints(self, model: str) -> Any:
        """OpenRouter's `GET /models/<model>/endpoints`: each upstream of the model with its
        prices (public, no key)."""
        resp = await self._client.get(f"{self.base_url}/models/{model}/endpoints", timeout=10)
        resp.raise_for_status()
        return resp.json()

    async def complete(
        self,
        model,
        messages,
        *,
        tools=None,
        temperature=0.2,
        max_tokens=4096,
        json_mode=False,
        reasoning_effort="",
        on_progress: Callable[[int], None] | None = None,
        ignore_upstreams: list[str] | None = None,
    ) -> LLMResponse:
        try:
            return await self._complete(
                model,
                messages,
                tools,
                temperature,
                max_tokens,
                json_mode,
                reasoning_effort,
                dummy_signature=False,
                on_progress=on_progress,
                ignore_upstreams=ignore_upstreams,
            )
        except LLMError as exc:
            # Gemini 3 refuses a function call in the history that it did not sign. That happens
            # when the loop switched providers halfway (the router fell through). Say once that
            # the signature check may be skipped for those calls; nothing changes otherwise.
            if not (
                self.google
                and exc.status == 400
                and "thought_signature" in str(exc)
                and any(tc.extra is None for m in messages for tc in m.tool_calls)
            ):
                raise
            return await self._complete(
                model,
                messages,
                tools,
                temperature,
                max_tokens,
                json_mode,
                reasoning_effort,
                dummy_signature=True,
                on_progress=on_progress,
                ignore_upstreams=ignore_upstreams,
            )

    async def _complete(
        self,
        model,
        messages,
        tools,
        temperature,
        max_tokens,
        json_mode,
        reasoning_effort,
        *,
        dummy_signature: bool,
        on_progress: Callable[[int], None] | None = None,
        ignore_upstreams: list[str] | None = None,
    ) -> LLMResponse:
        if not self.available():
            raise LLMError(f"chave de API ausente: defina {self.cfg.api_key_env}", retryable=True)
        payload: dict[str, Any] = {
            "model": model,
            "messages": _openai_messages(
                messages, google=self.google, dummy_signature=dummy_signature
            ),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = _openai_tools(tools)
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        if self.routes_upstreams:
            skip = sorted({*self.cfg.ignore_upstreams, *(ignore_upstreams or [])})
            routing: dict[str, Any] = {"ignore": skip} if skip else {}
            routing.update(upstream_preference(self.cfg.upstream_sort))
            if routing:
                payload["provider"] = routing
            if model.startswith("anthropic/"):
                # Claude caches only on request: OpenRouter's top-level `cache_control` moves
                # the breakpoint to the last cacheable block as a tool loop grows
                payload["cache_control"] = {"type": "ephemeral"}
        headers = {
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            **self.cfg.extra_headers,
        }
        if _session.get() and is_openrouter_endpoint(self.base_url):
            headers["x-session-id"] = _session.get()
        if self.cfg.session_header:
            # outside a session the call is a conversation of its own
            headers[self.cfg.session_header] = _session.get() or f"ses_{uuid.uuid4().hex}"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        start = time.monotonic()
        if self.streams:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
            return await self._streamed(model, payload, headers, start, on_progress)
        try:
            resp = await self._client.post(
                f"{self.base_url}/chat/completions", json=payload, headers=headers
            )
        except httpx.HTTPError as exc:
            raise _network_error(self.name, exc) from exc
        duration = int((time.monotonic() - start) * 1000)
        self._raise_for_status(resp, model)
        return self._parse(resp.json(), model, duration)

    async def _streamed(
        self,
        model: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        start: float,
        on_progress: Callable[[int], None] | None,
    ) -> LLMResponse:
        """A streamed call: no wall-clock limit, only silence. No byte at all for `idle_s` (the
        read timeout: the connection is gone) or keep-alive comments without a token for
        `token_idle_s` (the server says it is working, but nothing comes) fail it as retryable.
        A server answering with plain JSON is read whole, as before."""
        idle, token_idle = self.idle_s, token_wait.get() or self.token_idle_s
        answer = _StreamedAnswer()
        try:
            async with self._client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=httpx.Timeout(connect=30.0, read=idle, write=60.0, pool=30.0),
            ) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    self._raise_for_status(resp, model)
                if "text/event-stream" not in resp.headers.get("content-type", ""):
                    body = await resp.aread()
                    duration = int((time.monotonic() - start) * 1000)
                    return self._parse(json.loads(body or b"{}"), model, duration)
                last_token = time.monotonic()
                async for line in resp.aiter_lines():
                    now = time.monotonic()
                    if answer.feed(line):
                        last_token = now
                        if on_progress is not None:
                            on_progress(answer.tokens, answer.now)
                        if why := answer.looping():
                            raise self._loop(model, answer, payload, start, why)
                        if why := answer.storm():
                            raise self._loop(model, answer, payload, start, why, storm=True)
                    elif now - last_token > token_idle:
                        raise LLMError(
                            f"{self.name}/{model}: nenhum token por {token_idle:.0f}s",
                            retryable=True,
                        )
                    if answer.done:
                        break
        except httpx.TimeoutException as exc:
            raise LLMError(
                f"{self.name}/{model}: nada recebido por {idle:.0f}s", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise _network_error(self.name, exc) from exc
        if answer.error is not None:
            err = answer.error if isinstance(answer.error, dict) else {"message": answer.error}
            code = err.get("code")
            raise LLMError(
                f"{self.name}/{model}: erro no meio da resposta: {str(err.get('message'))[:200]}",
                status=code if isinstance(code, int) else None,
                retryable=True,
            )
        duration = int((time.monotonic() - start) * 1000)
        return self._parse(answer.as_response(), model, duration)

    def _loop(
        self,
        model: str,
        answer: _StreamedAnswer,
        payload: dict[str, Any],
        start: float,
        why: str,
        *,
        storm: bool = False,
    ) -> LoopDetected:
        """What was written until the cut, metered on estimates: the stream ends before the
        usage chunk, and the provider bills the tokens anyway."""
        partial = self._parse(answer.as_response(), model, int((time.monotonic() - start) * 1000))
        partial.finish_reason = "storm" if storm else "loop"
        partial.output_tokens = partial.output_tokens or answer.tokens
        if not storm:
            partial.reasoning_tokens = partial.reasoning_tokens or answer.tokens
        partial.input_tokens = partial.input_tokens or len(json.dumps(payload["messages"])) // 4
        what = "chamadas de ferramenta em massa" if storm else "raciocínio em loop"
        return LoopDetected(
            f"{self.name}/{model}: {what}, cortado ({why[:160]})",
            partial=partial,
            sample=why,
            storm=storm,
        )

    def _raise_for_status(self, resp: httpx.Response, model: str) -> None:
        if resp.status_code == 429 or resp.status_code in (402, 503):
            said = _error_message(resp) if resp.status_code == 402 else ""
            raise QuotaExhausted(
                f"{self.name}/{model}: cota/limite ({resp.status_code})"
                + (f": {said[:160]}" if said else ""),
                status=resp.status_code,
                retry_after=_retry_after_seconds(resp),
            )
        if resp.status_code >= 500:
            raise LLMError(
                f"{self.name}/{model}: erro do servidor ({resp.status_code})",
                status=resp.status_code,
                retryable=True,
            )
        if resp.status_code >= 400:
            raise LLMError(f"{self.name}/{model}: {resp.text[:300]}", status=resp.status_code)

    def _parse(self, data: Any, model: str, duration: int) -> LLMResponse:
        try:
            return _parse_openai_response(data, model, self.name, duration)
        except (AttributeError, TypeError, KeyError, IndexError) as exc:
            # A 200 whose shape we cannot read is provider trouble like any other: make it an
            # LLMError so the router falls through to the next candidate instead of letting a
            # raw AttributeError kill the call. The payload goes in the message: these are
            # provider quirks, and the body is the only way to see what changed.
            raise LLMError(
                f"{self.name}/{model}: resposta em formato inesperado "
                f"({type(exc).__name__}: {exc}); corpo: {json.dumps(data, ensure_ascii=False)[:400]}",
                retryable=True,
            ) from exc

    async def aclose(self) -> None:
        if self._owned:
            await self._client.aclose()


class AnthropicProvider(LLMProvider):
    def __init__(
        self,
        name: str,
        cfg: ProviderConfig,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 180.0,
        secrets: Mapping[str, str] | None = None,
    ):
        self.name = name
        self.cfg = cfg
        self.base_url = (cfg.base_url or "https://api.anthropic.com").rstrip("/")
        self.api_key = resolve_key(cfg.api_key_env or "ANTHROPIC_API_KEY", secrets)
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._owned = client is None

    def available(self) -> bool:
        return bool(self.api_key)

    async def complete(
        self,
        model,
        messages,
        *,
        tools=None,
        temperature=0.2,
        max_tokens=4096,
        json_mode=False,
        reasoning_effort="",  # Anthropic expresses thinking as a budget, not an effort label
    ) -> LLMResponse:
        if not self.available():
            raise LLMError("chave de API ausente: defina ANTHROPIC_API_KEY", retryable=True)
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        conv: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "tool":
                block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
                if conv and conv[-1]["role"] == "user" and isinstance(conv[-1]["content"], list):
                    conv[-1]["content"].append(block)
                else:
                    conv.append({"role": "user", "content": [block]})
            elif m.role == "assistant" and m.tool_calls:
                content: list[dict[str, Any]] = []
                if m.content:
                    content.append({"type": "text", "text": m.content})
                content += [
                    {"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments}
                    for tc in m.tool_calls
                ]
                conv.append({"role": "assistant", "content": content})
            elif m.images and m.role == "user":
                blocks: list[dict[str, Any]] = []
                for url in m.images:
                    media, data = _split_data_url(url)
                    blocks.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": media, "data": data},
                        }
                    )
                conv.append(
                    {"role": "user", "content": [*blocks, {"type": "text", "text": m.content}]}
                )
            else:
                conv.append({"role": m.role, "content": m.content})
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": conv,
        }
        if system:
            if any(m.role == "system" and m.cache for m in messages):
                payload["system"] = [
                    {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
                ]
            else:
                payload["system"] = system
        if tools:
            payload["tools"] = [
                {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "input_schema": t.get("parameters", {"type": "object", "properties": {}}),
                }
                for t in tools
            ]
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            **self.cfg.extra_headers,
        }
        start = time.monotonic()
        try:
            resp = await self._client.post(
                f"{self.base_url}/v1/messages", json=payload, headers=headers
            )
        except httpx.HTTPError as exc:
            raise _network_error(self.name, exc) from exc
        duration = int((time.monotonic() - start) * 1000)
        if resp.status_code in (429, 529):
            raise QuotaExhausted(
                f"{self.name}/{model}: limite ({resp.status_code})",
                status=resp.status_code,
                retry_after=_retry_after_seconds(resp),
            )
        if resp.status_code >= 500:
            raise LLMError(
                f"{self.name}/{model}: erro do servidor", status=resp.status_code, retryable=True
            )
        if resp.status_code >= 400:
            raise LLMError(f"{self.name}/{model}: {resp.text[:300]}", status=resp.status_code)
        data = resp.json()
        text_parts, tool_calls = [], []
        for block in data.get("content") or []:
            if block.get("type") == "text":
                text_parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                tool_calls.append(
                    ToolCall(block.get("id", ""), block.get("name", ""), block.get("input") or {})
                )
        usage = data.get("usage") or {}
        cached = int(usage.get("cache_read_input_tokens") or 0)
        return LLMResponse(
            content="".join(text_parts),
            tool_calls=tool_calls,
            model=data.get("model") or model,
            provider=self.name,
            input_tokens=int(usage.get("input_tokens") or 0) + cached,
            output_tokens=int(usage.get("output_tokens") or 0),
            cached_tokens=cached,
            finish_reason=data.get("stop_reason") or "",
            duration_ms=duration,
            raw=data,
        )

    async def aclose(self) -> None:
        if self._owned:
            await self._client.aclose()


class MockProvider(LLMProvider):
    """Scripted provider for tests and `loompa run --dry-run`.

    `script` is a callable receiving (model, messages, tools) and returning either a string,
    a list of ToolCall, or a full LLMResponse. Token counts are estimated from text length.
    """

    def __init__(
        self,
        name: str = "mock",
        script: Callable[[str, list[Message], list[dict[str, Any]] | None], Any] | None = None,
    ):
        self.name = name
        self.script = script
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        model,
        messages,
        *,
        tools=None,
        temperature=0.2,
        max_tokens=4096,
        json_mode=False,
        reasoning_effort="",
    ) -> LLMResponse:
        self.calls.append(
            {
                "model": model,
                "messages": messages,
                "tools": tools,
                "json_mode": json_mode,
                "reasoning_effort": reasoning_effort,
                "max_tokens": max_tokens,
            }
        )
        result = self.script(model, messages, tools) if self.script else "ok"
        if isinstance(result, LLMResponse):
            return result
        if isinstance(result, Exception):
            raise result
        prompt_chars = sum(len(m.content) for m in messages)
        if isinstance(result, list):
            return LLMResponse(
                content="",
                tool_calls=result,
                model=model,
                provider=self.name,
                input_tokens=prompt_chars // 4,
                output_tokens=40 * len(result),
                finish_reason="tool_calls",
            )
        return LLMResponse(
            content=str(result),
            tool_calls=[],
            model=model,
            provider=self.name,
            input_tokens=prompt_chars // 4,
            output_tokens=max(1, len(str(result)) // 4),
            finish_reason="stop",
        )


def build_provider(
    name: str,
    cfg: ProviderConfig,
    *,
    client: httpx.AsyncClient | None = None,
    secrets: Mapping[str, str] | None = None,
    idle_s: float = 300.0,
    token_idle_s: float = 900.0,
) -> LLMProvider:
    if cfg.kind == "anthropic":
        return AnthropicProvider(name, cfg, client=client, secrets=secrets)
    if cfg.kind == "mock":
        return MockProvider(name)
    return OpenAICompatibleProvider(
        name, cfg, client=client, secrets=secrets, idle_s=idle_s, token_idle_s=token_idle_s
    )


_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.S)
# Cyrillic letters drawn like Latin ones. A model writing Portuguese now and then slips one into a
# word: SF-059's plan (SP-039) named the test "festа" with a Cyrillic а, a name no test written in
# Latin letters could carry, and the Worker was sent back three times for it.
LOOK_ALIKES = str.maketrans("аеорсухіјѕАВЕКМНОРСТХІЈЅ", "aeopcyxijsABEKMHOPCTXIJS")
_WORD = re.compile(r"[^\W\d_]+")
_CYRILLIC = re.compile(r"[\u0400-\u04ff]")
_LATIN = re.compile(r"[A-Za-z\u00c0-\u024f]")


def latin_words(text: str) -> str:
    """`text` with the look-alikes of every word that mixes Latin and Cyrillic letters made Latin.
    A word all in Cyrillic is left as it is."""

    def fix(m: re.Match[str]) -> str:
        word = m.group(0)
        if _CYRILLIC.search(word) and _LATIN.search(word):
            return word.translate(LOOK_ALIKES)
        return word

    return _WORD.sub(fix, text) if _CYRILLIC.search(text) else text


def extract_json(text: str) -> Any:
    """Best-effort JSON extraction from a model reply (fenced or bare)."""
    text = latin_words((text or "").strip())
    m = _JSON_BLOCK.search(text)
    candidates = [m.group(1)] if m else []
    candidates.append(text)
    start = text.find("{")
    if start >= 0:
        candidates.append(text[start : text.rfind("}") + 1])
    start = text.find("[")
    if start >= 0:
        candidates.append(text[start : text.rfind("]") + 1])
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    raise ValueError("resposta do modelo não contém JSON válido")
