"""Founder-facing view and edits of a factory's providers, models, tiers, budget and tool keys.

Shared by the CLI (`loompa init`, `loompa providers`) and the dashboard settings screen so both
apply exactly the same rules: keys go to the secrets files, config.yaml keeps names only, and
every response only ever says whether a key is configured.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from loompa.config.schema import (
    GENERAL_CLUSTER,
    ROLE_TASKS,
    ROLE_TASKS_BY_KEY,
    ROLES,
    TIERS,
    LoompaConfig,
    ModelCandidate,
    ProviderConfig,
    ToolProviderConfig,
)
from loompa.config.secrets import (
    Secrets,
    factory_secrets_path,
    hub_secrets_path,
    looks_like_secret,
    write_dotenv_value,
)

Scope = str  # "hub" | "factory"


def store_key(root: Path, env_name: str, value: str | None, *, scope: Scope = "hub") -> Path:
    """Write (or clear) one key in the chosen secrets file. Returns the file written."""
    if scope not in ("hub", "factory"):
        raise ValueError("scope deve ser 'hub' ou 'factory'")
    path = factory_secrets_path(root) if scope == "factory" else hub_secrets_path()
    return write_dotenv_value(path, env_name, value)


# The order the settings screen lists providers in: OpenRouter first because one key there
# reaches every model, then the houses a founder already knows by name. Anything a factory adds
# by hand keeps its own order after these.
PROVIDER_ORDER: tuple[str, ...] = (
    "opencode_go",  # the flat plan goes first: inside its allowance a call costs nothing (06/11)
    "openrouter",
    "gemini",
    "anthropic",
    "openai",
    "xai",
    "deepseek",
    "xiaomi",
    "zai",
    "alibaba",
    "moonshot",
    "minimax",
    "ollama",
)


# OpenCode Go (a flat plan, the cheapest while its allowance lasts) and OpenRouter (every model,
# and the reserve when the plan's window runs out): the Founder's pair, 06/11
RECOMMENDED = frozenset({"opencode_go", "openrouter"})


def _provider_rank(name: str) -> tuple[int, str]:
    return (
        (PROVIDER_ORDER.index(name), "") if name in PROVIDER_ORDER else (len(PROVIDER_ORDER), name)
    )


def forget_key_checks(name: str) -> None:
    from loompa.key_status import forget

    forget(name)


def describe_settings(config: LoompaConfig, secrets: Secrets) -> dict[str, Any]:
    """Everything the settings screen shows. Contains no secret values."""
    from loompa.llm.providers import is_openrouter_endpoint

    providers = []
    for name in sorted(config.providers, key=_provider_rank):
        p = config.providers[name]
        providers.append(
            {
                "name": name,
                "label": p.label or name,
                "kind": p.kind,
                "base_url": p.base_url,
                "api_key_env": p.api_key_env,
                "console_url": p.console_url,
                "account_url": p.account_url or p.console_url,
                "models_url": p.models_url,
                "needs_key": bool(p.api_key_env),
                "recommended": name in RECOMMENDED,
                # BYOK: the OpenRouter models this key takes over (tried first, OpenRouter behind)
                "byok_models": sorted(p.byok_models),
                # OpenRouter's own routing among a model's upstreams (`provider.sort`), and the
                # upstreams left out for good; empty for a provider that routes nothing
                "upstream_sort": p.upstream_sort,
                "ignore_upstreams": list(p.ignore_upstreams),
                "routes_upstreams": is_openrouter_endpoint(p.base_url or ""),
                "key": secrets.status(p.api_key_env)
                if p.api_key_env
                else {
                    "env": "",
                    "configured": True,
                    "label": "não precisa de chave",
                    "source": None,
                },
            }
        )
    t = config.tools.tavily
    from loompa.factory_kind import KIND_HINT, KIND_LABEL, KINDS

    return {
        "factory": {
            "name": config.factory.name,
            "kind": config.factory.kind,
            "kinds": [{"key": k, "label": KIND_LABEL[k], "hint": KIND_HINT[k]} for k in KINDS],
        },
        "design": {
            "gate": config.design.gate,
            "diff_threshold": config.design.diff_threshold,
            "figma_token_env": config.design.figma_token_env,
            "figma_key": secrets.status(config.design.figma_token_env),
            "vision": [c.model_dump() for c in config.models.vision],
            "vision_blocks": config.design.vision_blocks,
            "images": config.design.images.model_dump(),
        },
        "providers": providers,
        "models": {
            "tier1_ceiling": config.models.tier1_ceiling,
            "tier1_ceilings": config.models.tier1_ceilings,
            "tier2_floor": config.models.tier2_floor,
            "clusters_enabled": config.models.clusters_enabled,
            "default_route": config.models.default_route,
        },
        "tiers": {
            tier: [c.model_dump() for c in cands] for tier, cands in config.models.tiers.items()
        },
        "matrix": {
            cluster: {tier: [c.model_dump() for c in cands] for tier, cands in tier_map.items()}
            for cluster, tier_map in config.models.matrix.items()
        },
        "role_clusters": {
            r: config.models.cluster_for_role(r)
            for r in sorted(set(ROLES) | set(config.models.roles))
        },
        "roles": {
            r: config.models.tier_for(r) for r in sorted(set(ROLES) | set(config.models.roles))
        },
        "role_tasks": [
            {
                "key": t.key,
                "role": t.role,
                "label": t.label,
                "hint": t.hint,
                "tier": config.models.tier_for_task(t.role, t.key),
            }
            for t in ROLE_TASKS
        ],
        "budget": config.budget.model_dump(),
        "schedule": {"max_parallel": config.schedule.max_parallel},
        "worker": {"backend": config.worker.backend},
        # ADR-0096: the roles done by the founder's harness session, and its model by tier
        "harness": harness_view(config),
        "tools": {
            name: {
                "enabled": tool.enabled,
                "api_key_env": tool.api_key_env,
                "console_url": tool.console_url,
                "account_url": tool.account_url or tool.console_url,
                "key": secrets.status(tool.api_key_env),
            }
            for name, tool in (
                ("tavily", t),
                ("artificial_analysis", config.tools.artificial_analysis),
            )
        },
        "secrets_files": {
            "hub": str(hub_secrets_path()),
            "factory": ".loompa/.env",
        },
    }


UPSTREAM_SORT_LABEL = {
    "price": "preço",
    "throughput": "velocidade",
    "latency": "tempo até a primeira resposta",
}


class ProviderPatch(BaseModel):
    kind: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    label: str | None = None
    api_key: str | None = None  # written to the secrets file, never to config
    clear_key: bool = False
    scope: Scope = "hub"
    upstream_sort: Literal["", "price", "throughput", "latency"] | None = None  # OpenRouter
    ignore_upstreams: list[str] | None = None  # OpenRouter slugs, the founder's permanent list


class ToolPatch(BaseModel):
    enabled: bool | None = None
    api_key: str | None = None
    clear_key: bool = False
    scope: Scope = "hub"


class BudgetPatch(BaseModel):
    period: str | None = None
    cap_usd: float | None = None
    warn_at_fraction: float | None = None
    on_exceed: str | None = None
    story_cap_usd: float | None = None
    story_percentile: float | None = None


class HarnessPatch(BaseModel):
    """The harness page (ADR-0096 §9). The Worker is one of the roles: it goes to the harness
    with `worker.backend: harness`, so its tasks keep the Worker's own flow."""

    enabled: bool | None = None
    plan: str | None = None
    roles: list[str] | None = None
    session_roles: list[str] | None = None
    models: dict[str, str] | None = None
    efforts: dict[str, str] | None = None
    off_effort: str | None = None
    claim_minutes: int | None = Field(None, ge=1)
    minutes: int | None = Field(None, ge=1)
    worker_minutes: int | None = Field(None, ge=5)


def harness_view(config: LoompaConfig) -> dict[str, Any]:
    """What the harness page shows: the plan, the roles done by the session, the model and effort
    per tier, and the plans to come."""
    from loompa.harness.plans import PLANS, plan

    h = config.harness
    chosen = plan(h.plan)
    roles = sorted({*h.roles, *(["worker"] if config.worker.backend == "harness" else [])})
    return {
        "enabled": h.enabled or config.worker.backend == "harness",
        "plan": chosen.key,
        "plans": [
            {"key": p.key, "label": p.label, "available": p.available, "note": p.note,
             "models": list(p.models), "efforts": list(p.efforts)}
            for p in PLANS.values()
        ],  # fmt: skip
        "roles": roles,
        "session_roles": list(h.session_roles),
        "all_roles": sorted(config.models.roles),
        "models": dict(h.models),
        "efforts": dict(h.efforts),
        "off_effort": h.off_effort,
        "claim_minutes": h.claim_minutes,
        "minutes": h.minutes,
        "worker_minutes": h.worker_minutes,
    }


def apply_harness(config: LoompaConfig, patch: HarnessPatch, notes: list[str]) -> None:
    from loompa.harness.plans import PLANS

    h = config.harness
    if patch.plan is not None:
        chosen = PLANS.get(patch.plan)
        if chosen is None or not chosen.available:
            raise ValueError(f"o harness '{patch.plan}' ainda não está disponível")
        h.plan = chosen.key
    chosen = PLANS[h.plan]
    for tier, model in (patch.models or {}).items():
        if tier not in ("tier1", "tier2", "tier3") or (chosen.models and model not in chosen.models):
            raise ValueError(f"modelo '{model}' não existe no {chosen.label}")
        h.models[tier] = model
    for tier, effort in (patch.efforts or {}).items():
        if tier not in ("tier1", "tier2", "tier3") or (chosen.efforts and effort not in chosen.efforts):
            raise ValueError(f"esforço '{effort}' não existe no {chosen.label}")
        h.efforts[tier] = effort
    if patch.off_effort is not None:
        if chosen.efforts and patch.off_effort not in chosen.efforts:
            raise ValueError(f"esforço '{patch.off_effort}' não existe no {chosen.label}")
        h.off_effort = patch.off_effort
    if patch.roles is not None:
        known = set(config.models.roles)
        unknown = [r for r in patch.roles if r not in known]
        if unknown:
            raise ValueError(f"papéis desconhecidos: {', '.join(unknown)}")
        h.roles = sorted(r for r in patch.roles if r != "worker")
        config.worker.backend = "harness" if "worker" in patch.roles else "aci"  # type: ignore[assignment]
    if patch.session_roles is not None:
        h.session_roles = sorted(patch.session_roles)
    for name in ("claim_minutes", "minutes", "worker_minutes"):
        if (value := getattr(patch, name)) is not None:
            setattr(h, name, value)
    if patch.enabled is not None:
        h.enabled = patch.enabled
        if not patch.enabled and config.worker.backend == "harness":
            config.worker.backend = "aci"  # type: ignore[assignment]
    notes.append("modo harness " + ("ligado" if h.enabled else "desligado"))


class SettingsPatch(BaseModel):
    providers: dict[str, ProviderPatch] = Field(default_factory=dict)
    remove_providers: list[str] = Field(default_factory=list)
    matrix: dict[str, dict[str, list[ModelCandidate]]] | None = None
    tiers: dict[str, list[ModelCandidate]] | None = None
    roles: dict[str, str] | None = None
    role_tasks: dict[str, str] | None = None
    clusters_enabled: bool | None = None
    tier1_ceiling: float | None = None
    tier1_ceilings: dict[str, float] | None = None
    tier2_floor: float | None = None
    default_route: Literal["auto", "openrouter"] | None = None
    budget: BudgetPatch | None = None
    max_parallel: int | None = None
    worker_backend: str | None = None  # "aci" | "harness" (ADR-0096)
    harness: HarnessPatch | None = None
    tools: dict[str, ToolPatch] = Field(default_factory=dict)
    factory_kind: str | None = None  # "personal" | "commercial" (16.1)
    design_gate: Literal["auto", "full", "light", "off"] | None = None  # ADR-0039
    vision: list[ModelCandidate] | None = None  # the models that look at pictures (15.1)
    vision_blocks: bool | None = None  # a deviation the vision model sees fails the story
    figma_key: str | None = None  # written to the secrets file, never to config (15.9)
    clear_figma_key: bool = False
    images: dict[str, Any] | None = None  # the Image cluster's slots (15.13)


def apply_settings(root: Path, config: LoompaConfig, patch: SettingsPatch) -> list[str]:
    """Mutate `config` in place and write keys to the secrets files. Returns a list of
    founder-readable change notes. The caller saves config.yaml and reloads secrets."""
    notes: list[str] = []
    if patch.factory_kind is not None:
        from loompa.factory_kind import KIND_LABEL, parse_kind

        kind = parse_kind(patch.factory_kind)
        if kind is None:
            raise ValueError("o tipo da fábrica deve ser pessoal ou comercial")
        if kind != config.factory.kind:
            config.factory.kind = kind
            notes.append(f"fábrica {KIND_LABEL[kind]}")
    if patch.design_gate is not None and patch.design_gate != config.design.gate:
        config.design.gate = patch.design_gate
        notes.append(
            {
                "auto": "telas antes do código conforme o tipo da fábrica",
                "full": "telas antes do código no modo completo",
                "light": "telas antes do código no modo leve",
                "off": "sem telas antes do código",
            }[patch.design_gate]
        )
    if patch.vision is not None:
        unknown = {c.provider for c in patch.vision} - set(config.providers)
        if unknown:
            raise ValueError("provedores desconhecidos: " + ", ".join(sorted(unknown)))
        vision = [c for c in patch.vision if c.model.strip()]
        if [c.model_dump() for c in vision] != [c.model_dump() for c in config.models.vision]:
            config.models.vision = vision
            notes.append("modelos com visão atualizados")
    if patch.vision_blocks is not None and patch.vision_blocks != config.design.vision_blocks:
        config.design.vision_blocks = patch.vision_blocks
        notes.append(
            "desvio de tela visto pelo modelo reprova a história"
            if patch.vision_blocks
            else "desvio de tela visto pelo modelo vira aviso, sem reprovar"
        )
    if patch.images is not None:
        from loompa.config.schema import ImagesConfig

        merged = ImagesConfig.model_validate({**config.design.images.model_dump(), **patch.images})
        if merged != config.design.images:
            config.design.images = merged
            notes.append("modelos de imagem atualizados")
    if patch.clear_figma_key:
        for scope in ("hub", "factory"):
            store_key(root, config.design.figma_token_env, None, scope=scope)
        notes.append("token do Figma removido")
    elif patch.figma_key:
        store_key(root, config.design.figma_token_env, patch.figma_key.strip(), scope="hub")
        notes.append("token do Figma guardado")
    for name, pp in patch.providers.items():
        cfg = config.providers.get(name) or ProviderConfig()
        if pp.kind is not None:
            cfg.kind = pp.kind  # type: ignore[assignment]
        if pp.base_url is not None:
            cfg.base_url = pp.base_url.strip()
        if pp.label is not None:
            cfg.label = pp.label.strip()
        if pp.api_key_env is not None:
            if looks_like_secret(pp.api_key_env):
                raise ValueError("api_key_env deve ser o nome da variável, não a chave")
            cfg.api_key_env = pp.api_key_env.strip()
        if pp.upstream_sort is not None and pp.upstream_sort != cfg.upstream_sort:
            cfg.upstream_sort = pp.upstream_sort
            notes.append(
                f"{name}: fornecedor escolhido por "
                + UPSTREAM_SORT_LABEL.get(pp.upstream_sort, "preço (padrão)")
            )
        if pp.ignore_upstreams is not None:
            from loompa.llm.providers import upstream_slug

            skip = sorted({upstream_slug(u) for u in pp.ignore_upstreams if upstream_slug(u)})
            if skip != sorted(cfg.ignore_upstreams):
                cfg.ignore_upstreams = skip
                notes.append(
                    f"{name}: fornecedores deixados de fora: " + (", ".join(skip) or "nenhum")
                )
        config.providers[name] = cfg
        if pp.clear_key and cfg.api_key_env:
            for scope in ("hub", "factory"):
                store_key(root, cfg.api_key_env, None, scope=scope)
            forget_key_checks(name)  # the old key's tests say nothing about the next one
            notes.append(f"chave de {name} removida")
        elif pp.api_key:
            if not cfg.api_key_env:
                raise ValueError(f"defina api_key_env para {name} antes de guardar a chave")
            store_key(root, cfg.api_key_env, pp.api_key.strip(), scope=pp.scope)
            forget_key_checks(name)
            notes.append(
                f"chave de {name} guardada ({'esta fábrica' if pp.scope == 'factory' else 'hub'})"
            )
    for name in patch.remove_providers:
        if config.providers.pop(name, None) is not None:
            notes.append(f"provedor {name} removido")
    if (
        patch.clusters_enabled is not None
        and patch.clusters_enabled != config.models.clusters_enabled
    ):
        config.models.clusters_enabled = patch.clusters_enabled
        notes.append(
            "modelos separados por cluster de agentes"
            if patch.clusters_enabled
            else "um cluster geral para todos os agentes"
        )
    if patch.matrix is not None:
        cleaned_matrix = {
            cluster: {t: [c for c in cs if c.model.strip()] for t, cs in tier_map.items()}
            for cluster, tier_map in patch.matrix.items()
        }
        unknown = {
            c.provider
            for cluster_tiers in cleaned_matrix.values()
            for cs in cluster_tiers.values()
            for c in cs
        } - set(config.providers)
        if unknown:
            raise ValueError("provedores desconhecidos na matriz: " + ", ".join(sorted(unknown)))
        config.models.matrix = cleaned_matrix
        # Keep the flat fallback tiers in sync. With the cluster split off, `general` is the list
        # every role actually uses, so it is what the fallback must mirror.
        m = config.models.matrix
        prefer = (
            [GENERAL_CLUSTER, "engineering", "strategy", "routine"]
            if not config.models.clusters_enabled
            else ["engineering", "strategy", "routine", GENERAL_CLUSTER]
        )

        def _first(tier: str) -> list[ModelCandidate]:
            for cluster in prefer:
                cands = m.get(cluster, {}).get(tier, [])
                if cands:
                    return [c.model_copy() for c in cands]
            return []

        config.models.set_fallback_tiers({t: _first(t) for t in TIERS})
        notes.append("matriz de modelos atualizada")
    if patch.tiers is not None:
        unknown = {c.provider for cs in patch.tiers.values() for c in cs} - set(config.providers)
        if unknown:
            raise ValueError("provedores desconhecidos nos tiers: " + ", ".join(sorted(unknown)))
        config.models.tiers = {t: list(cs) for t, cs in patch.tiers.items() if cs}
        if not patch.matrix:
            for cluster in ("strategy", "engineering", "routine"):
                if cluster not in config.models.matrix:
                    config.models.matrix[cluster] = {}
                for t, cs in config.models.tiers.items():
                    config.models.matrix[cluster][t] = [c.model_copy() for c in cs]
        notes.append("tiers atualizados")
    if patch.roles is not None:
        valid_tiers = set(config.models.tiers) | set(TIERS)
        bad = {t for t in patch.roles.values() if t not in valid_tiers}
        if bad:
            raise ValueError("tiers inexistentes no mapa de papéis: " + ", ".join(sorted(bad)))
        config.models.roles.update({r: t for r, t in patch.roles.items() if r})
        notes.append("mapa papel→tier atualizado")
    if patch.role_tasks is not None:
        valid_tiers = set(config.models.tiers) | set(TIERS)
        unknown = set(patch.role_tasks) - set(ROLE_TASKS_BY_KEY)
        if unknown:
            raise ValueError("tarefas desconhecidas: " + ", ".join(sorted(unknown)))
        bad = {t for t in patch.role_tasks.values() if t not in valid_tiers}
        if bad:
            raise ValueError("tiers inexistentes no mapa de tarefas: " + ", ".join(sorted(bad)))
        # only a tier that differs from the task's default is a choice worth keeping: an equal
        # one saved by the screen would switch off the complexity rule (ADR-0063 §1)
        for key, tier in patch.role_tasks.items():
            if tier == ROLE_TASKS_BY_KEY[key].default_tier:
                config.models.role_tasks.pop(key, None)
            else:
                config.models.role_tasks[key] = tier
        notes.append("tiers por tarefa atualizados")
    if patch.tier1_ceiling is not None:
        config.models.tier1_ceiling = patch.tier1_ceiling
        notes.append(f"teto de custo Tier 1: US$ {patch.tier1_ceiling:.2f}/M")
    if patch.tier1_ceilings is not None:
        config.models.tier1_ceilings.update(patch.tier1_ceilings)
        notes.append("tetos de custo Tier 1 por cluster atualizados")
    if patch.tier2_floor is not None:
        config.models.tier2_floor = patch.tier2_floor
    if patch.default_route is not None and patch.default_route != config.models.default_route:
        config.models.default_route = patch.default_route
        notes.append(
            "rota padrão: API do fabricante primeiro"
            if patch.default_route == "auto"
            else "rota padrão: só OpenRouter"
        )

    if patch.budget is not None:
        fields = patch.budget.model_dump(exclude_none=True)
        if fields.get("period") not in (None, "weekly", "monthly"):
            raise ValueError("período do orçamento deve ser 'weekly' ou 'monthly'")
        if fields.get("on_exceed") not in (None, "pause", "tier3"):
            raise ValueError("comportamento ao estourar deve ser 'pause' ou 'tier3'")
        if fields.get("story_percentile") not in (None, 0.8, 0.9, 0.95):
            raise ValueError("o percentil por história deve ser 80, 90 ou 95")
        for k, v in fields.items():
            setattr(config.budget, k, v)
        notes.append("orçamento atualizado")
    if patch.max_parallel is not None:
        config.schedule.max_parallel = patch.max_parallel
    if patch.harness is not None:
        apply_harness(config, patch.harness, notes)
    if patch.worker_backend is not None:
        if patch.worker_backend not in ("aci", "harness"):
            raise ValueError("worker_backend deve ser 'aci' ou 'harness'")
        config.worker.backend = patch.worker_backend  # type: ignore[assignment]
        notes.append(f"backend do Worker: {patch.worker_backend}")
    tools: dict[str, tuple[ToolProviderConfig, str]] = {
        "tavily": (config.tools.tavily, "do Tavily"),
        "artificial_analysis": (config.tools.artificial_analysis, "da Artificial Analysis"),
    }
    for name, tp in patch.tools.items():
        if name not in tools:
            raise ValueError(f"ferramenta desconhecida: {name}")
        tool, of = tools[name]
        if tp.enabled is not None:
            tool.enabled = tp.enabled
        if tp.clear_key:
            for scope in ("hub", "factory"):
                store_key(root, tool.api_key_env, None, scope=scope)
            forget_key_checks(name)
            notes.append(f"chave {of} removida")
        elif tp.api_key:
            store_key(root, tool.api_key_env, tp.api_key.strip(), scope=tp.scope)
            forget_key_checks(name)
            notes.append(f"chave {of} guardada")
    return notes
