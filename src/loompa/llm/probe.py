"""Connection tests for providers and tools: one minimal call, a founder-readable verdict.

Used by `loompa init`, `loompa providers test` and the dashboard settings screen. Never
returns or logs the key; error text is trimmed and never includes the request."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace

import httpx

from loompa.config.schema import LoompaConfig, McpServerConfig, ToolProviderConfig
from loompa.llm.providers import (
    LLMError,
    Message,
    QuotaExhausted,
    build_provider,
    model_not_found,
    region_blocked,
    resolve_key,
)


@dataclass
class ProbeResult:
    name: str
    ok: bool
    detail: str  # pt-BR, founder-facing
    model: str = ""
    latency_ms: int = 0
    # The technical cause behind `detail`, already redacted: an error class, a status line. It is
    # never shown by the wizard — `loompa providers test` prints it when a founder needs to say
    # what actually failed. `detail` alone cannot carry it and stay plain language.
    reason: str = ""

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


# The smallest real call that still proves the whole path: the key is accepted, the model exists
# on this provider, and an answer comes back. Measured against the live catalogue on 2026-09-21:
# one token of output instead of eight cuts the cost of a test by 40-60% and returns sooner.
#
# What it deliberately does not do is read the answer. At this budget a model often stops on
# `length` with no text at all (it already did at eight tokens), so success is "the provider
# produced something" — a finish reason, a token count or text — not "it said ok". Two things seen
# in that same run and worth remembering: some models arrive with a large provider-side system
# prompt, so the input is not ours to shrink, and some ignore a ceiling this low and answer
# anyway. Neither breaks the test; both mean the saving is real but not guaranteed per model.
PROBE_PROMPT = "hi"
# 16, not 1: OpenAI's models refuse a ceiling below 16 (`integer_below_min_value`), also behind
# OpenCode Go, so a working key read as an error (06/11); 15 tokens more cost a fraction of a cent
PROBE_MAX_TOKENS = 16


def _first_model(config: LoompaConfig, provider: str) -> str:
    """Which model to test a key with: one this factory actually uses, else the provider's own
    cheap default. A provider that is in no tier yet still has a key worth testing."""
    for tier in ("tier2", "tier1", "tier3"):
        for cand in config.models.tiers.get(tier, []):
            if cand.provider == provider:
                return cand.model
    for tier_map in config.models.matrix.values():
        for cands in tier_map.values():
            for cand in cands:
                if cand.provider == provider:
                    return cand.model
    cfg = config.providers.get(provider)
    return cfg.probe_model if cfg else ""


async def probe_provider(
    config: LoompaConfig,
    name: str,
    *,
    secrets: Mapping[str, str] | None = None,
    model: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> ProbeResult:
    cfg = config.providers.get(name)
    if cfg is None:
        return ProbeResult(name, False, "provedor não está na configuração desta fábrica")
    model = model or _first_model(config, name)
    if not model:
        return ProbeResult(
            name,
            False,
            "escolha um modelo deste provedor na aba Modelos para testar a conexão",
        )
    if cfg.api_key_env and not resolve_key(cfg.api_key_env, secrets):
        return ProbeResult(name, False, "chave não configurada", model=model)
    prov = build_provider(name, cfg, client=client, secrets=secrets)
    start = time.monotonic()
    try:
        resp = await prov.complete(
            model,
            [Message("user", PROBE_PROMPT)],
            temperature=0.0,
            max_tokens=PROBE_MAX_TOKENS,
        )
    except QuotaExhausted as exc:
        if exc.billing:
            # a key that works on an account with no credit: every call fails until it is topped
            # up (tamagotchi, 07/10: 256 refusals in two days and nobody knew)
            return ProbeResult(
                name,
                False,
                "chave válida, mas a conta está sem saldo; recarregue no site do provedor",
                model=model,
            )
        return ProbeResult(
            name, True, "chave válida; o provedor está com limite de uso no momento", model=model
        )
    except LLMError as exc:
        status = exc.status
        text = str(exc).lower()
        if status in (401, 403) or (status == 400 and "api key" in text or "api_key" in text):
            detail = "chave recusada pelo provedor"
        elif region_blocked(exc):
            detail = (
                "chave válida, mas a conta só aceita modelos hospedados nos EUA e na Europa, e "
                f"{model} fica fora deles; no site do provedor, em Privacy › Regions, escolha Global"
            )
        elif model_not_found(exc):
            hint = re.search(r"use models/([\w.\-]+)", str(exc))
            detail = f"este provedor não tem o modelo {model}" + (
                f"; ele sugere {hint.group(1)}" if hint else "; confira o nome na lista dele"
            )
        elif status and status >= 500:
            detail = "provedor indisponível no momento"
        elif "rede" in str(exc):
            detail = "sem conexão com o provedor"
        else:
            detail = "o provedor devolveu um erro inesperado"
        return ProbeResult(name, False, detail, model=model)
    except Exception:  # noqa: BLE001
        return ProbeResult(name, False, "falha inesperada ao falar com o provedor", model=model)
    finally:
        if client is None:
            await prov.aclose()
    ms = int((time.monotonic() - start) * 1000)
    if resp.finish_reason or resp.text or resp.output_tokens:
        return ProbeResult(name, True, "conexão ok", model=model, latency_ms=ms)
    return ProbeResult(name, False, "o provedor respondeu vazio", model=model, latency_ms=ms)


RETRY_DELAY_S = 3.0

# The MCP connection failed and the REST endpoint accepted the same key, so the key is good and
# something else is wrong. `_explain` gives an exception name and message; these substrings are a
# best-effort reading of it, not a documented contract — whatever matches nothing keeps the
# generic sentence, and `ProbeResult.reason` always carries the untranslated cause.
_MCP_CAUSES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("modulenotfounderror", "no module named", "importerror"),
        "esta instalação do Loompa está incompleta e não consegue falar com servidores de busca; "
        "reinstale o Loompa e tente de novo",
    ),
    (
        ("401", "403", "unauthorized", "forbidden", "invalid api key"),
        "o servidor de busca ainda não aceita esta chave (chave recém-criada pode levar alguns "
        "minutos, ou o plano não inclui o servidor MCP)",
    ),
    (("sem resposta", "timeout", "timed out"), "o servidor de busca não respondeu a tempo"),
    (("429", "rate limit", "too many"), "o servidor de busca está com limite de uso no momento"),
    (
        ("connect", "network", "dns", "nodename", "name or service", "ssl", "certificate"),
        "não consegui chegar ao servidor de busca",
    ),
    (("500", "502", "503", "504", "bad gateway"), "o servidor de busca está fora do ar"),
)


def _mcp_cause(reason: str) -> str:
    low = reason.lower()
    for needles, plain in _MCP_CAUSES:
        if any(n in low for n in needles):
            return plain
    return "não consegui abrir o servidor de busca"


async def probe_tavily(
    cfg: McpServerConfig,
    *,
    secrets: Mapping[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
    hub: object | None = None,
    retry_delay_s: float = RETRY_DELAY_S,
) -> ProbeResult:
    """Tavily as the Analyst uses it: through its MCP server. When that fails, the REST search
    endpoint says whether the key itself is the problem or only the MCP connection."""
    from loompa.mcp import McpHub, probe_server

    key = resolve_key(cfg.api_key_env, secrets)
    if not key:
        from loompa.mcp.oauth import has_login

        if not has_login(cfg.url):
            return ProbeResult("tavily", False, "chave não configurada nem login feito")
    config = LoompaConfig()
    config.tools.tavily = cfg
    mcp_hub = hub if isinstance(hub, McpHub) else McpHub(config, secrets)
    result = await probe_server(mcp_hub, "tavily")
    if not result.ok:
        # A key pasted seconds after it was created can already work on the REST API while the
        # MCP gateway still refuses it. One extra try costs three seconds and spares the founder
        # a verdict that blames the configuration for a race.
        if retry_delay_s > 0:
            await asyncio.sleep(retry_delay_s)
        result = await probe_server(mcp_hub, "tavily")
    if result.ok:
        return ProbeResult(
            "tavily", True, "busca web ok (servidor MCP)", latency_ms=result.latency_ms
        )
    if not key:  # signed in with the account: no key to tell apart on the REST API
        return ProbeResult(
            "tavily", False, f"login feito, mas {_mcp_cause(result.reason)}", reason=result.reason
        )
    rest = await _probe_tavily_rest(cfg, key, client)
    if rest.ok:
        return ProbeResult(
            "tavily",
            False,
            f"a chave é válida, mas {_mcp_cause(result.reason)}",
            latency_ms=rest.latency_ms,
            reason=result.reason,
        )
    return replace(rest, reason=result.reason)


async def probe_artificial_analysis(
    cfg: ToolProviderConfig,
    *,
    secrets: Mapping[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
) -> ProbeResult:
    """Plan 9.4: one call to the free API (it returns every model, and counts one of the 100 a
    day). Says how many models came with a rating; never shows the key."""
    key = resolve_key(cfg.api_key_env, secrets)
    if not key:
        return ProbeResult("artificial_analysis", False, "chave não configurada")
    # the free list: it checks the key on any plan (the legacy path answers 410 since 04/11)
    url = f"{(cfg.base_url or 'https://artificialanalysis.ai/api/v2').rstrip('/')}/language/models/free"
    own = client is None
    client = client or httpx.AsyncClient()
    started = time.monotonic()
    try:
        resp = await client.get(url, headers={"x-api-key": key}, timeout=30.0)
    except httpx.HTTPError as exc:
        return ProbeResult(
            "artificial_analysis",
            False,
            "sem conexão com a Artificial Analysis",
            reason=type(exc).__name__,
        )
    finally:
        if own:
            await client.aclose()
    ms = int((time.monotonic() - started) * 1000)
    if resp.status_code in (401, 403):
        return ProbeResult(
            "artificial_analysis",
            False,
            "chave recusada pela Artificial Analysis",
            reason=f"HTTP {resp.status_code}",
        )
    if resp.status_code == 429:
        return ProbeResult(
            "artificial_analysis",
            True,
            "chave válida; limite diário de consultas atingido",
            reason="HTTP 429",
        )
    if resp.status_code >= 400:
        return ProbeResult(
            "artificial_analysis",
            False,
            "a Artificial Analysis devolveu um erro inesperado",
            reason=f"HTTP {resp.status_code}",
        )
    try:
        body = resp.json()
        models = body.get("data") if isinstance(body, dict) else body
        n = len(models) if isinstance(models, list) else 0
    except ValueError:
        n = 0
    return ProbeResult(
        "artificial_analysis", True, f"chave válida: {n} modelos na lista", latency_ms=ms
    )


async def _probe_tavily_rest(
    cfg: McpServerConfig, key: str, client: httpx.AsyncClient | None
) -> ProbeResult:
    own = client is None
    client = client or httpx.AsyncClient(timeout=30.0)
    start = time.monotonic()
    try:
        resp = await client.post(
            f"{(cfg.base_url or 'https://api.tavily.com').rstrip('/')}/search",
            json={"query": "loompa ltda", "max_results": 1, "search_depth": "basic"},
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
    except httpx.HTTPError:
        return ProbeResult("tavily", False, "sem conexão com o serviço de busca")
    finally:
        if own:
            await client.aclose()
    ms = int((time.monotonic() - start) * 1000)
    if resp.status_code in (401, 403):
        return ProbeResult("tavily", False, "chave recusada pelo serviço de busca")
    if resp.status_code == 429:
        return ProbeResult("tavily", True, "chave válida; limite de uso atingido no momento")
    if resp.status_code >= 400:
        return ProbeResult("tavily", False, "o serviço de busca devolveu um erro inesperado")
    return ProbeResult("tavily", True, "busca web ok", latency_ms=ms)
