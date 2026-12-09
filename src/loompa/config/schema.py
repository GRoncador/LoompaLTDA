"""Pydantic schemas for `.loompa/config.yaml` and the global hub registry."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Mode = Literal["greenfield", "brownfield"]
# Plan 16.1: a commercial product gets the whole life cycle (market discovery, phases with exit
# criteria, growth) and the full design gate; a personal one skips the market and growth, has one
# phase ("in use") and the light design gate. Factories made before the field migrate as personal,
# which changes nothing they already do. What each kind turns on lives in `loompa.factory_kind`.
FactoryKind = Literal["personal", "commercial"]
# Roles are an open set: any agent role maps to a tier through `models.roles`, defaulting to
# tier2. `ROLES` lists the ones shipped today (used for defaults and the dashboard office).
Role = str
ROLES: tuple[str, ...] = (
    "master",
    "product",
    "product_owner",
    "architect",
    "analyst",
    "worker",
    "inspector",
    "deployer",
    "ops",
    "finance",
    "compliance",
    "metrics",
    "storyteller",
    "kaizen",
    "ux",
    "designer",
    "product_manager",
)


def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return value or "factory"


class FactoryConfig(BaseModel):
    name: str = ""
    slug: str = ""
    mode: Mode = "greenfield"
    kind: FactoryKind = "personal"
    language: str = "pt-BR"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("slug", mode="before")
    @classmethod
    def _slug(cls, v: str) -> str:
        return slugify(v) if v else ""


class ProductConfig(BaseModel):
    """The epic portfolio (ADR-0067): how many epics are built at once, when the PM reviews the
    order, and when an epic's spending reaches the founder."""

    # epics in progress at once; the next in the founder's order is pulled when one leaves
    epic_wip: int = Field(2, ge=1, le=10)
    # the PM reviews the portfolio every this many closed sprints; 0 = only on request
    portfolio_review_sprints: int = Field(3, ge=0, le=20)
    # a running epic with no delivery in this many closed sprints is called stalled in the review
    stall_sprints: int = Field(3, ge=1, le=20)
    # the share of an epic's budget that sends the founder a note (once per budget)
    epic_budget_alert: float = Field(0.8, ge=0.1, le=1)
    # the share of a sprint's cards the Product Owner gives the epics in progress when enough of
    # their cards are ready; the rest goes to bugs, upkeep and small improvements (ADR-0068 §6)
    epic_share: float = Field(0.7, ge=0, le=1)
    # ask the founder for the phase metric's value when none came in this many closed sprints;
    # 0 = never (ADR-0069 §8)
    facts_reminder_sprints: int = Field(2, ge=0, le=20)
    # the share of a phase's budget that sends the founder a note (once per budget)
    phase_budget_alert: float = Field(0.8, ge=0.1, le=1)


class PromptAB(BaseModel):
    """One live prompt experiment: `variant` (a name in `loompa.prompt_ab.VARIANTS`) of `prompt`
    (worker.SYSTEM, architect.SYSTEM) for `share` of the stories."""

    prompt: str
    variant: str
    share: float = Field(0.5, ge=0, le=1)


class ScheduleConfig(BaseModel):
    max_parallel: int = Field(3, ge=1, le=32)
    # How many of the factory's own findings a delivery may offer to put into the running sprint
    # (ADR-0036 §7): tamagotchi SP-013 started with 3 stories and ran 8, one approval pulling in
    # four. Beyond this, a finding is offered for the backlog only; 0 never offers the sprint.
    kaizen_sprint_cap: int = Field(2, ge=0)
    tier2_max_attempts: int = Field(2, ge=1)
    tier1_max_attempts: int = Field(2, ge=1)
    worker_max_iterations: int = Field(40, ge=1)
    # A pass of the Worker also ends when its working time (the model's and the tools' own,
    # kept across pauses) reaches this many minutes; 0 = no limit. The plan tasks of app-batucada
    # SF-004 took 6-41 minutes; one fix pass ran six hours inside its 40 calls (21/11).
    worker_pass_minutes: int = Field(90, ge=0)
    # tasks of one story run at once, in waves of independent tasks (ADR-0095): 1 is one after
    # another (the default until measured), 2 lets two tasks with disjoint files run together
    parallel_tasks: int = Field(1, ge=1, le=2)
    worker_keep_tool_results: int = Field(6, ge=1)
    # A tool loop's history stays whole up to this many characters, so the prompt cache hits on
    # every round; past it the old results are compacted once. 0 = compact every round, as
    # before (contas Sprint 2: the 16k file budget sent the Worker back to re-read).
    context_compact_chars: int = Field(200_000, ge=0)
    # The same ceiling in the model's own tokens, whichever comes first. Code with line numbers
    # and Portuguese measured 2 to 3 characters per token, not 4: 200k characters let Worker
    # histories reach 100k tokens before anything was compacted (tamagotchi, 20/10).
    context_compact_tokens: int = Field(64_000, ge=0)
    # The size a story's plan and spec are written to (09/11): the Architect and the Spec Loompa
    # hear it in their prompts, and one past it is sent back once to be tightened. Every Worker
    # call of the story carries both whole (35 recent tamagotchi plans: max 18k, specs max 16k).
    plan_max_chars: int = Field(20_000, ge=2_000)
    spec_max_chars: int = Field(16_000, ge=2_000)
    # The streak of reads without a change after which the Worker is told to stop exploring.
    worker_explore_nudge: int = Field(10, ge=0)  # 0 = never
    # Lookups with no write in a task, runs in between included, after which the Worker is told
    # to write now with what it read (ADR-0064 §3); 0 = never.
    worker_write_budget: int = Field(12, ge=0)
    # Lookups answered from memory (nothing changed since the same call) after which the task
    # stops with a diagnosis instead of running to the tool-call limit (Fase 8.5); 0 = never.
    worker_repeat_limit: int = Field(6, ge=0)
    # Tool rounds a role may use before it must answer (ADR-0009); 0 = one-shot, no tools.
    # roles whose tool loops call with reasoning off (reasoning_effort "none"), like
    # `worker.thinking_off` for the Worker: MiMo's reasoning is on or off, and its supplier
    # advises it off for tool calls. The founder turned it on for the UX on 22/11 (finding 358:
    # SF-011's draws spent 32-52k reasoning tokens per call, 7-22 minutes, to read two files)
    thinking_off_roles: list[str] = Field(default_factory=list)
    agent_tool_iterations: int = Field(8, ge=0)  # Architect, Product
    research_max_iterations: int = Field(14, ge=0)  # Analyst: search, extract, read
    work_hours: str = "09:00-17:30"
    ops_max_recoveries: int = Field(3, ge=0)  # transient crashes the Ops Loompa retries per story
    ops_retry_base_s: float = Field(60.0, ge=0)  # first wait; doubles each retry, capped at 10 min
    # A running story with no event for this long is stalled (Fase 8.1): the Ops Loompa restarts
    # it from its last checkpoint. Above the longest silent step (a 15-minute test run), and the
    # Mac sleeping never counts: silence is measured on the clock that stops in sleep. 0 = off.
    stall_minutes: float = Field(20.0, ge=0)
    # How much ceremony a story gets (Fase 7, 7.5). `auto`: SIMPLE runs yolo, COMPLEX (or a plan
    # touching schemas, migrations or contracts) runs preflight, the rest standard.
    autonomy: Literal["auto", "yolo", "standard", "preflight"] = "auto"
    # Experiment (cost review 2026-10-03): this share of the main tasks that run at the default
    # effort today (a later attempt, or tier 1) runs at `low` instead, which goes back to the
    # default on the first sign of trouble. `loompa costs` compares the two arms; 0 = off.
    # Off since 2026-10-04: the Worker's model (MiMo) ignores effort labels, measured; the
    # experiment could not answer while it runs there. Raise it again to measure another model.
    effort_ab_low_share: float = Field(0.0, ge=0, le=1)
    # Live prompt A/B (plan 14.3, ADR-0035): each entry runs a variant of `loompa.prompt_ab` for
    # `share` of the stories; `loompa prompts ab` compares the two arms. Empty = off.
    prompt_ab: list[PromptAB] = Field(default_factory=list)


class WorkerConfig(BaseModel):
    # harness: the whole run (every pending task) is one session of the founder's harness
    # (ADR-0096), with the harness's own tools under Loompa's permissions. The OpenCode backend
    # (ADR-0007) was removed on 22/11: a factory saved with it runs on Loompa's own Worker.
    backend: Literal["aci", "harness"] = "aci"

    @field_validator("backend", mode="before")
    @classmethod
    def _retired_backend(cls, v: object) -> object:
        return "aci" if v == "opencode" else v
    simple_effort: bool = False
    # the Worker's tool loop asks its model to think not at all (reasoning_effort "none"), even
    # on a slot whose effort is fixed: MiMo's reasoning is on or off, never a level, and its
    # supplier advises it off for tool calls (measured 22/11; founder's A/B for sprint 2)
    thinking_off: bool = False


class HarnessConfig(BaseModel):
    """Sessions done by the coding harness the founder opens (ADR-0096). A new factory ships with
    it on for every role (`defaults.yaml`, founder's decision of 09/12); a bare `LoompaConfig()`
    (a probe, a test) stays on the router. Which roles go there stays his choice, like any route."""

    enabled: bool = False
    # which harness (`loompa.harness.plans`): only Claude Code is available now
    plan: str = "claude_code"
    # roles whose sessions go to the harness; the Worker goes there through `worker.backend`
    roles: list[str] = Field(default_factory=list)
    # the harness's model for each tier of Loompa's (Claude Code's names)
    models: dict[str, str] = Field(
        default_factory=lambda: {"tier1": "opus", "tier2": "sonnet", "tier3": "haiku"}
    )
    # the subagent's effort for each tier; a role whose reasoning the founder switched off
    # (`worker.thinking_off`, `schedule.thinking_off_roles`) runs at `low`
    efforts: dict[str, str] = Field(
        default_factory=lambda: {"tier1": "high", "tier2": "medium", "tier3": "low"}
    )
    # the effort of a call whose reasoning the founder switched off: a harness may have no "off"
    off_effort: str = "low"
    # a session's time cap: the Worker's whole run, and any other role's session
    worker_minutes: int = Field(180, ge=5)
    minutes: int = Field(30, ge=1)
    # a job no session took in this long is given back to the engine as failed
    claim_minutes: int = Field(120, ge=1)


BudgetPeriod = Literal["weekly", "monthly"]
# What the factory does once the cap is reached. Binary on purpose: either every agent drops to
# the free tier and the line keeps moving, or the line stops until the next period.
OnExceed = Literal["pause", "tier3"]


class BudgetConfig(BaseModel):
    """The spending cap of one period. A week by default: a founder notices a bad week, and a
    month of drift is a month of drift."""

    period: BudgetPeriod = "weekly"
    cap_usd: float = Field(5.0, ge=0)
    warn_at_fraction: float = Field(0.8, ge=0, le=1)
    on_exceed: OnExceed = "pause"
    # One story past this without finishing pauses for the founder (finance/story_cap.py); 0 = off.
    story_cap_usd: float = Field(1.0, ge=0)
    # The percentile of similar deliveries a story pauses past (finance/story_cap.py, 25/10): 0.9 =
    # dearer than 9 in 10 of them. The founder picks 0.8, 0.9 or 0.95 in the settings.
    story_percentile: float = Field(0.9, ge=0.5, le=0.99)

    @model_validator(mode="before")
    @classmethod
    def _from_legacy(cls, data: Any) -> Any:
        """config.yaml files written before the weekly budget carry `monthly_cap_usd`/`hard_stop`.
        Their numbers were chosen for a month, so the period stays monthly and nothing changes
        under the founder until they open the budget tab."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        cap = data.pop("monthly_cap_usd", None)
        hard_stop = data.pop("hard_stop", None)
        if cap is not None and "cap_usd" not in data:
            data["cap_usd"] = cap
            data.setdefault("period", "monthly")
        if hard_stop is not None and "on_exceed" not in data:
            data["on_exceed"] = "pause" if hard_stop else "tier3"
        return data


# "none" turns thinking off (an AA "Non-reasoning" variant, plan 9.4); a provider that refuses it
# falls through to the next candidate.
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "max")


class TrialSlot(BaseModel):
    cluster: str
    provider: str = "openrouter"
    model: str
    name: str = ""  # as the ranking shows it
    reasoning_effort: str = ""
    every: int = Field(10, ge=2)
    budget_usd: float = Field(1.0, gt=0)
    started_at: str = ""


class ModelCandidate(BaseModel):
    provider: str
    model: str
    temperature: float | None = None
    # The model's own output limit: below `models.max_output_ceiling` it caps the slot, above it
    # the slot may grow (and starts) up to it.
    max_output_tokens: int | None = None
    # How much a reasoning model may think before answering. On such a model the output budget
    # pays for the thinking *and* the answer, so a short task with a small `max_output_tokens`
    # can spend all of it reasoning and return nothing. Empty keeps the provider's default.
    reasoning_effort: str = ""
    # Which way a slot on OpenRouter reaches its model when the maker's own API has a key (plan
    # 9.6): "auto" = maker's API first, OpenRouter as the reserve of the same model; "openrouter"
    # = never the maker's API; "direct" = never OpenRouter (a failure goes to the next model, and
    # without the maker's key the slot is skipped). "" follows `models.default_route`.
    route: Literal["", "auto", "openrouter", "direct"] = ""
    # Plan 9.4 (decided 2026-10-04): "fixed" sends `reasoning_effort` on every call, whatever the
    # task asks, because a rating is only true at the effort it was measured at (a slot filled from
    # the AA suggestion is fixed); "" or "auto" keeps the per-task policy of ADR-0016. Escalation
    # still works by tier, and a cut answer still gets more room, never another effort.
    effort_mode: Literal["", "auto", "fixed"] = ""
    # Set by the router on a "direct" slot whose maker does not take the call's effort.
    plain_effort: bool = Field(False, exclude=True)

    @field_validator("reasoning_effort")
    @classmethod
    def _known_effort(cls, v: str) -> str:
        if v and v not in REASONING_EFFORTS:
            raise ValueError(f"reasoning_effort deve ser um de {', '.join(REASONING_EFFORTS)}")
        return v


CLUSTERS: tuple[str, ...] = ("strategy", "engineering", "routine")
TIERS: tuple[str, ...] = ("tier1", "tier2", "tier3")
# The single cluster every role shares when `models.clusters_enabled` is off: one 3-tier list to
# fill instead of three, ranked on the plain mean of the three indices.
GENERAL_CLUSTER = "general"
ALL_CLUSTERS: tuple[str, ...] = (*CLUSTERS, GENERAL_CLUSTER)

CLUSTER_ROLES: dict[str, tuple[str, ...]] = {
    "strategy": ("master", "architect", "product", "product_owner", "analyst", "product_manager"),
    # Wonka reads Loompa's own code (ADR-0074 §7): engineering, on the hub's model when one is set
    "engineering": ("worker", "inspector", "ux", "wonka"),
    # the Designer's text calls only word the prompt for an image model: not engineering (28/10)
    "routine": ("deployer", "storyteller", "compliance", "metrics", "designer"),
}

ROLE_CLUSTERS: dict[str, str] = {
    role: cluster for cluster, roles in CLUSTER_ROLES.items() for role in roles
}


class RoleTask(BaseModel):
    """A named call a role makes that does not deserve its role's default tier.

    They are declared here, not discovered: an agent asks for a tier by task key, so the settings
    screen can show exactly the ones that exist instead of every prompt in the codebase. Tasks
    with the same profile share a key rather than getting one each."""

    key: str  # "<role>.<task>"
    role: str
    label: str  # pt-BR, founder-facing
    hint: str  # why this task is not the role's default tier
    default_tier: str
    # ADR-0053 §1: complexity steps one tier up from default_tier when True.
    step_on_complex: bool = False

    @property
    def complex_tier(self) -> str:
        return "tier1" if self.step_on_complex else ""


ROLE_TASKS: tuple[RoleTask, ...] = (
    RoleTask(
        key="master.exec_options",
        role="master",
        label="Opções para um bloqueio",
        hint="o Founder lê e escolhe por este texto; no tier 3 gratuito veio pior e mais lento (bancada, 06/10)",
        default_tier="tier2",
    ),
    RoleTask(
        key="master.wording",
        role="master",
        label="Textos de reunião e relatório",
        hint="redige fatos já contados no código para o Founder; no tier 3 gratuito o relatório veio quebrado",
        default_tier="tier2",
    ),
    RoleTask(
        key="master.docs_chat",
        role="master",
        label="Conversar sobre documentos",
        hint="explica documentos e sugere ajustes no chat de documentos; não precisa do tier de decisão",
        default_tier="tier2",
    ),
    RoleTask(
        key="architect.plan",
        role="architect",
        label="Planejar a história",
        hint="histórias complexas no tier de decisão; as demais no tier 2, e a escalada replaneja no tier 1",
        default_tier="tier2",
        step_on_complex=True,
    ),
    RoleTask(
        key="architect.preflight",
        role="architect",
        label="Pré-voo de riscos",
        hint="confere um plano já feito contra fatos medidos no código; só roda em história complexa, no tier de decisão",
        default_tier="tier2",
        step_on_complex=True,
    ),
    RoleTask(
        key="architect.amend",
        role="architect",
        label="Ajustar o plano durante o desenvolvimento",
        hint="acrescenta caminhos e tarefas a um plano que já existe; em história complexa no tier de decisão",
        default_tier="tier2",
        step_on_complex=True,
    ),
    RoleTask(
        key="architect.lesson",
        role="architect",
        label="Registrar uma lição na constituição",
        hint="redige a regra que uma correção já encontrou",
        default_tier="tier2",
    ),
    RoleTask(
        key="architect.team_decision",
        role="architect",
        label="Decidir a pergunta técnica de um Programador",
        hint="lê a pergunta e o código; responde ele mesmo o que é de construção e deixa ao fundador só o que é de produto",
        default_tier="tier2",
    ),
    RoleTask(
        key="architect.diagnose",
        role="architect",
        label="Diagnosticar uma falha antes de te perguntar",
        hint="lê as tentativas, os testes e o código e escolhe o que muda; começa um tier acima, porque a escada já falhou (ADR-0074)",
        default_tier="tier1",
    ),
    RoleTask(
        key="architect.cost_opinion",
        role="architect",
        label="Dar parecer sobre uma história que passou do custo previsto",
        hint="diz se o gasto extra se justifica e o que fazer; um tier acima do padrão (ADR-0074)",
        default_tier="tier1",
    ),
    RoleTask(
        key="wonka.review",
        role="wonka",
        label="Revisar a fábrica numa parada (Wonka)",
        hint="lê o código do próprio Loompa para dizer se a falha é da fábrica; tier 1, poucas chamadas (ADR-0074)",
        default_tier="tier1",
    ),
    RoleTask(
        key="architect.kaizen_urgent",
        role="architect",
        label="Julgar um achado que pode furar a fila",
        hint="lê o código do achado (bug de usuário ou achado alto) e diz se a história em curso o exige",
        default_tier="tier2",
    ),
    RoleTask(
        key="architect.kaizen_batch",
        role="architect",
        label="Julgar os achados do fechamento da sprint",
        hint="uma leitura de código por sprint para todos os achados da fila: vira card, repetido, resolvido ou descartado",
        default_tier="tier2",
    ),
    RoleTask(
        key="product_owner.classify",
        role="product_owner",
        label="Classificar histórias",
        hint="uma leitura por sprint: tamanho, riscos e se muda uma tela; não precisa do tier de decisão",
        default_tier="tier2",
    ),
    RoleTask(
        key="product_owner.plan_review",
        role="product_owner",
        label="Revisar plano e tarefas",
        hint="confere se as tarefas entregam todos os critérios; só é chamado quando o plano pede",
        default_tier="tier2",
        step_on_complex=True,
    ),
    RoleTask(
        key="product_owner.spec_review",
        role="product_owner",
        label="Revisar a spec",
        hint="confere a spec contra critérios dados; em história complexa no tier de decisão",
        default_tier="tier2",
        step_on_complex=True,
    ),
    RoleTask(
        key="product_owner.card_review",
        role="product_owner",
        label="Revisar cards antigos do backlog",
        hint="lê o código de hoje para dizer se cada card ainda vale; muitas leituras, pouco texto",
        default_tier="tier2",
    ),
    RoleTask(
        key="product_owner.doc_impact",
        role="product_owner",
        label="Ver o que uma edição de documento afeta",
        hint="lê a mudança e uma lista montada em código (cards, épicos, documentos) e propõe o que mais muda; tier de rotina",
        default_tier="tier3",
    ),
    RoleTask(
        key="product_owner.groom",
        role="product_owner",
        label="Revisar o backlog na conversa",
        hint="relê os cards contra o código de hoje e propõe ajustes; muitas leituras, pouco texto",
        default_tier="tier2",
    ),
    RoleTask(
        key="worker.self_check",
        role="worker",
        label="Autoconferência do Worker",
        hint="um falso 'faltando' custa uma rodada inteira do Worker; e lê código do produto",
        default_tier="tier2",
    ),
    RoleTask(
        key="worker.simple",
        role="worker",
        label="Tarefas simples de código (SIMPLE)",
        hint="ajustes pontuais, css, fixtures e textos; começa no tier 3 e escala se falhar",
        default_tier="tier3",
    ),
    RoleTask(
        key="worker.complex",
        role="worker",
        label="Tarefas complexas de código (COMPLEX)",
        hint="começa no tier 2 e escala ao tier 1 se falhar (ou fixada no tier 1)",
        default_tier="tier2",
    ),
    RoleTask(
        key="deployer.summary",
        role="deployer",
        label="Resumo da entrega",
        hint="reescreve as notas do Worker para o Founder; custa centavos de real por sprint no tier 2",
        default_tier="tier2",
    ),
    RoleTask(
        key="deployer.upkeep",
        role="deployer",
        label="Manutenção periódica do produto no ar",
        hint="agrupa sinais de logs, status e custos e propõe o que fazer; uma vez por semana",
        default_tier="tier2",
    ),
    RoleTask(
        key="architect.platform",
        role="architect",
        label="Sugerir onde publicar",
        hint="compara as plataformas do catálogo com o produto e o orçamento; raro",
        default_tier="tier2",
    ),
)

ROLE_TASKS_BY_KEY: dict[str, RoleTask] = {t.key: t for t in ROLE_TASKS}


class _SyncedDict(dict):
    def __init__(self, owner: Any, initial: dict | None = None):
        super().__init__(initial or {})
        self._owner = owner

    def __setitem__(self, key: str, value: Any):
        super().__setitem__(key, value)
        owner = getattr(self, "_owner", None)
        if owner is not None:
            owner._on_tier_updated(key, value)


class ModelsConfig(BaseModel):
    matrix: dict[str, dict[str, list[ModelCandidate]]] = Field(default_factory=dict)
    tiers: dict[str, list[ModelCandidate]] = Field(default_factory=dict)
    roles: dict[str, str] = Field(default_factory=dict)
    # `<role>.<task>` -> tier, for the calls in ROLE_TASKS whose profile differs from the role's
    # default. A key that is absent uses the task's `default_tier`.
    role_tasks: dict[str, str] = Field(default_factory=dict)

    @field_validator("role_tasks", mode="before")
    @classmethod
    def _moved_tasks(cls, value: Any) -> Any:
        """A task that changed owner keeps the tier the founder set (ADR-0076: the Master's
        classification is the Product Owner's)."""
        if isinstance(value, dict) and "master.classify" in value:
            value = dict(value)
            value.setdefault("product_owner.classify", value.pop("master.classify"))
        return value
    # The models a call goes to when it carries pictures (plan 15.1: the UX Loompa looks at the
    # screens it drew, and compares the built page with the approved one). Most text models refuse
    # an image, so these are tried first, in order, whatever the role; empty = the role's models.
    vision: list[ModelCandidate] = Field(default_factory=list)
    temperature: float = 0.2
    # Output room is a backstop, not an estimate (ADR-0016): a call pays only for what it writes,
    # and room that is too small cuts it and pays for the discarded attempt. `low` calls get the
    # light room, every other call the full one; a cut doubles it up to the ceiling, then the next
    # candidate at the same effort, `truncation_retries` times per model.
    light_output_tokens: int = Field(16384, ge=256)
    full_output_tokens: int = Field(96000, ge=256)
    max_output_ceiling: int = Field(96000, ge=256)
    truncation_retries: int = Field(2, ge=0, le=5)
    # Legacy, no longer used to size calls (ADR-0016); kept so older config files still load.
    max_output_tokens: int = 4096
    output_scale: dict[str, float] = Field(
        default_factory=lambda: {"SIMPLE": 1.0, "STANDARD": 1.5, "COMPLEX": 3.0}
    )
    # A streamed call fails (retryable) when nothing at all arrives for `stream_idle_s` (the
    # connection is gone), or when the server keeps saying it is processing (keep-alive comments)
    # but no token comes for `stream_token_idle_s`. Live, a healthy judge call waited ~100 s for
    # its first token while the provider worked. No wall-clock limit: the output room ends a
    # runaway.
    stream_idle_s: float = Field(300.0, ge=10)
    stream_token_idle_s: float = Field(900.0, ge=10)
    # Wall-clock limit for a call to a provider that is not streamed.
    call_timeout_s: float = Field(600.0, ge=10)
    # A provider that answers 402 (no credit left) is skipped, every model of it, this long; the
    # call goes on at once through the next candidate (OpenRouter). 6 h (ADR-0036 §1) kept a
    # topped-up account idle for hours (the Founder, 19/10); a retry costs one instant refusal,
    # and the inbox note is sent once until a call through it answers again.
    billing_pause_s: float = Field(1800.0, ge=60)
    # A candidate that failed with another one ready after it is skipped this long: the call went
    # to the next one on the first error, not after retries here.
    error_rest_s: float = Field(300.0, ge=10)
    # In the middle of a task (the session already called this model, its prompt is cached), a
    # retryable error is tried again on the same model after each of these waits before the call
    # goes to the next candidate and the cache is lost (the Founder, 05/11: 10 s, 30 s, 1 min,
    # 2 min). A task's first call has no cache to lose and hands on at once (the Founder, 19/10).
    mid_task_retry_s: list[float] = Field(default_factory=lambda: [10.0, 30.0, 60.0, 120.0])
    # Off: every role shares the `general` cluster, one 3-tier list instead of three.
    clusters_enabled: bool = True
    tier1_ceiling: float = Field(1.25, ge=0.0)
    tier1_ceilings: dict[str, float] = Field(default_factory=dict)
    tier2_floor: float = Field(0.75, ge=0.0, le=1.0)
    tier3_floor: float = Field(0.0, ge=0.0)
    # The route of every slot that has no `route` of its own (plan 9.6).
    default_route: Literal["auto", "openrouter"] = "auto"
    # A trial slot the founder approved (ADR-0066): a promising model whose cost here is still
    # mostly an API estimate gets the tier-2 calls of one story in `every` (stories that are not
    # COMPLEX), first in the list with the slot's own models behind it, until `budget_usd` is
    # spent or its estimate is measured. None = no trial.
    trial: TrialSlot | None = None
    trials: dict[str, TrialSlot] = Field(default_factory=dict)

    def _on_tier_updated(self, tier: str, cands: list[ModelCandidate]) -> None:
        if not hasattr(self, "matrix") or not self.matrix:
            self.matrix = {c: {} for c in ALL_CLUSTERS}
        for cluster in ALL_CLUSTERS:
            if cluster not in self.matrix:
                self.matrix[cluster] = {}
            self.matrix[cluster][tier] = [c.model_copy() for c in cands]

    def _sync_matrix_from_tiers(self, tiers_dict: dict[str, list[ModelCandidate]]) -> None:
        if not hasattr(self, "matrix") or not self.matrix:
            self.matrix = {c: {} for c in ALL_CLUSTERS}
        for cluster in ALL_CLUSTERS:
            if cluster not in self.matrix:
                self.matrix[cluster] = {}
            for t, cands in tiers_dict.items():
                self.matrix[cluster][t] = [c.model_copy() for c in cands]

    def _sync_tiers_from_matrix(
        self, matrix_dict: dict[str, dict[str, list[ModelCandidate]]]
    ) -> None:
        if not matrix_dict:
            return
        general = matrix_dict.get(GENERAL_CLUSTER, {})
        t1 = (
            general.get("tier1")
            or matrix_dict.get("strategy", {}).get("tier1")
            or matrix_dict.get("engineering", {}).get("tier1")
            or []
        )
        t2 = (
            general.get("tier2")
            or matrix_dict.get("engineering", {}).get("tier2")
            or matrix_dict.get("strategy", {}).get("tier2")
            or []
        )
        t3 = (
            general.get("tier3")
            or matrix_dict.get("routine", {}).get("tier3")
            or matrix_dict.get("engineering", {}).get("tier3")
            or []
        )
        synced = {
            "tier1": [c.model_copy() for c in t1],
            "tier2": [c.model_copy() for c in t2],
            "tier3": [c.model_copy() for c in t3],
        }
        super().__setattr__("tiers", _SyncedDict(self, synced))

    def set_fallback_tiers(self, tiers: dict[str, list[ModelCandidate]]) -> None:
        """Replace the flat fallback tiers *from* the matrix, without the usual tiers -> matrix
        sync: assigning `tiers` copies one list into every cluster, which wiped the clusters'
        differences when the settings saved a matrix (8fd1ec8)."""
        super().__setattr__("tiers", _SyncedDict(self, tiers))

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "tiers" and isinstance(value, dict) and not isinstance(value, _SyncedDict):
            synced = _SyncedDict(self, value)
            super().__setattr__("tiers", synced)
            self._sync_matrix_from_tiers(value)
            return
        super().__setattr__(name, value)
        if name == "matrix" and isinstance(value, dict):
            if not self.tiers:
                self._sync_tiers_from_matrix(value)

    def model_post_init(self, __context: Any) -> None:
        if not self.matrix and self.tiers:
            self.matrix = {
                cluster: {
                    "tier1": [c.model_copy() for c in self.tiers.get("tier1", [])],
                    "tier2": [c.model_copy() for c in self.tiers.get("tier2", [])],
                    "tier3": [c.model_copy() for c in self.tiers.get("tier3", [])]
                    if "tier3" in self.tiers
                    else [
                        c.model_copy()
                        for c in self.tiers.get("tier2", [])
                        if c.model.endswith(":free") or c.model == "openrouter/free"
                    ],
                }
                for cluster in ALL_CLUSTERS
            }
        elif self.matrix and not self.tiers:
            self._sync_tiers_from_matrix(self.matrix)
        if not isinstance(self.tiers, _SyncedDict):
            super().__setattr__("tiers", _SyncedDict(self, self.tiers))

    def cluster_for_role(self, role: str) -> str:
        if not self.clusters_enabled:
            return GENERAL_CLUSTER
        return ROLE_CLUSTERS.get(role, "routine")

    def tier_for(self, role: str) -> str:
        return self.roles.get(role) or "tier2"

    def tier_for_task(self, role: str, task: str | None) -> str:
        """The tier of one named call: what the founder set for it, else the task's own default,
        else the role's. An unknown task is the role's tier, never an error."""
        if not task:
            return self.tier_for(role)
        key = task if "." in task else f"{role}.{task}"
        declared = ROLE_TASKS_BY_KEY.get(key)
        if declared is None:
            return self.tier_for(role)
        return self.role_tasks.get(key) or declared.default_tier

    def task_tier(self, role: str, task: str | None, complexity: str | None) -> str | None:
        """The tier a declared task asks for on a story of `complexity`; None when `task` is not
        one of ROLE_TASKS. The founder's choice is the task's *default*, not a fixed tier: on a
        COMPLEX story a task with the complexity rule climbs one tier from it (tier 3 → 2,
        2 → 1, 1 stays). Gustavo, 18/10 (ADR-0063 §1)."""
        if not task:
            return None
        key = task if "." in task else f"{role}.{task}"
        declared = ROLE_TASKS_BY_KEY.get(key)
        if declared is None:
            return None
        tier = self.role_tasks.get(key) or declared.default_tier
        if declared.step_on_complex and str(complexity or "").upper() == "COMPLEX":
            from loompa.llm.router import TIER_ABOVE

            return TIER_ABOVE.get(tier, tier)
        return tier

    def candidates_for_cluster_tier(self, cluster: str, tier: str) -> list[ModelCandidate]:
        if self.matrix and cluster in self.matrix:
            cands = self.matrix[cluster].get(tier, [])
            if cands:
                return cands
        return self.tiers.get(tier, [])

    def candidates_for(self, role: str, tier: str | None = None) -> list[ModelCandidate]:
        cluster = self.cluster_for_role(role)
        resolved_tier = tier or self.tier_for(role)
        return self.candidates_for_cluster_tier(cluster, resolved_tier)

class PlanConfig(BaseModel):
    """A flat monthly plan's price and the allowance of each model (plan 25.8c). OpenCode Go
    gives each model a monthly dollar allowance at list price; the 5-hour window holds 20% of
    it and the week 50% (opencode.ai/docs/go, read 2026-11-06)."""

    price_usd: float = 0.0
    label: str = ""  # the plan's name for the founder ("OpenCode Go"); "" = provider and plan
    limits_usd: dict[str, float] = Field(default_factory=dict)  # own model id -> US$ per month
    # The monthly pool `opencode.allowance` counts in, shared by every model: each call reports
    # its list price times pool / the model's limit (US$ 60 on Go, measured 08/11). 0 = read it
    # from the calls (`finance.plans.pool_of`).
    allowance_usd: float = 0.0
    # window -> (hours, share of the monthly allowance)
    windows: dict[str, tuple[float, float]] = Field(
        default_factory=lambda: {"5h": (5.0, 0.2), "1w": (168.0, 0.5), "1m": (720.0, 1.0)}
    )


class ProviderConfig(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    kind: Literal["openai_compatible", "anthropic", "mock"] = "openai_compatible"
    base_url: str = ""
    api_key_env: str = ""  # NAME of the variable; the value lives in the secrets files
    extra_headers: dict[str, str] = Field(default_factory=dict)
    label: str = ""
    console_url: str = ""  # where the founder creates the key
    account_url: str = ""  # the account's console once a key exists (usage, credit); "" = console_url
    # The vendor's own list of model ids. A provider that is not OpenRouter has no catalogue this
    # factory can read, so the settings screen links here instead of offering a picker.
    models_url: str = ""
    # A cheap, long-lived id to test the key with when this provider is in no tier yet. Empty
    # means the founder has to name a model first: guessing an id would make a working key look
    # broken, which is worse than asking.
    probe_model: str = ""
    # OpenAI-compatible providers stream their answers (ADR-0016 §4): no wall-clock limit, only
    # silence, and progress while the model writes. Off reads each answer whole.
    stream: bool = True
    # BYOK: the OpenRouter ids this provider serves with its own key, mapped to its own id. With
    # the key set, the router tries it before OpenRouter for those models (one provider keeps the
    # prompt cache, no OpenRouter fee) and OpenRouter stays the fallback. Without a key, nothing.
    byok_models: dict[str, str] = Field(default_factory=dict)
    # Whether this API takes `reasoning_effort` as sent: true, false, or the labels it was seen to
    # take (Xiaomi takes low/medium/high and refuses `minimal` with a 400). A call whose effort the
    # provider does not take skips it and goes through OpenRouter, which translates it, instead of
    # running at the provider's default thinking (ADR-0016: the effort is part of the call).
    takes_effort: bool | list[str] = True
    # Plan 9.3: how models.dev names this provider (empty = the Loompa name, or the table in
    # llm/modelsdev.py), and the explicit identity rule for its models that carry no canonical id
    # there: `id_prefix + own id` is the OpenRouter id (Xiaomi: "xiaomi/" + "mimo-v2.6-pro").
    models_dev_id: str = ""
    id_prefix: str = ""
    # OpenRouter only: upstreams (slugs, as in `provider.ignore`: "makora", "io-net") never to be
    # routed to, whatever the model. The router adds one for some hours on its own when it
    # writes a tool-call storm (ADR-0036 §2); this list is the founder's permanent choice.
    ignore_upstreams: list[str] = Field(default_factory=list)
    # OpenRouter only: how it picks among a model's upstreams (`provider.sort`). Empty = its own
    # default, weighted by price: on tamagotchi (SP-036) MiMo Pro went to DeepInfra, 11% cheaper
    # and the slowest (36 tok/s against 48-60), and one small task took four hours.
    upstream_sort: Literal["", "price", "throughput", "latency"] = ""
    # Plan 25.8: a flat monthly plan that serves calls through an API key (OpenCode Go: "go" or
    # "go_plus"; empty = pay per call). Its calls count what the answer says was charged (0
    # inside the plan, the balance with Extra Usage on) and keep the list price beside it
    # (`usage.list_cost_usd`), and the router tries it before any other provider of the model. When its 5h/week/month window runs out it answers a quota error and the
    # call falls through to the next provider (OpenRouter); a slot with `route: direct` waits.
    subscription: str = ""
    # The header that carries the conversation's id (`llm_session`), when the API wants one:
    # OpenCode Go refuses a call without `x-opencode-session` and routes and caches by it.
    session_header: str = ""
    # The plans this provider sells, by `subscription` name (plan 25.8c)
    plans: dict[str, PlanConfig] = Field(default_factory=dict)
    # Own ids (fnmatch patterns) never routed to, whatever the identity table pairs: OpenCode's
    # free models answer 403 outside OpenCode itself, even with a key.
    refuse_ids: list[str] = Field(default_factory=list)

    def takes(self, effort: str | None) -> bool:
        if not effort or self.takes_effort is True:
            return True
        return isinstance(self.takes_effort, list) and effort in self.takes_effort

    @field_validator("api_key_env")
    @classmethod
    def _env_name_only(cls, v: str) -> str:
        from loompa.config.secrets import looks_like_secret

        if looks_like_secret(v):
            raise ValueError("api_key_env deve ser o NOME da variável, nunca a chave")
        return v


class ToolProviderConfig(BaseModel):
    """An external tool (web search, ...) that needs its own key."""

    enabled: bool = True
    api_key_env: str = ""
    base_url: str = ""
    console_url: str = ""
    account_url: str = ""  # the account's console once a key exists; "" = console_url


class McpServerConfig(ToolProviderConfig):
    """An MCP server whose tools some roles may call (ADR-0009). Like every other key, the
    secret is only named here (`api_key_env`); the value comes from the secrets files."""

    transport: Literal["http", "stdio"] = "http"
    url: str = ""  # streamable-HTTP endpoint
    command: str = ""  # stdio: executable that speaks MCP on stdin/stdout
    args: list[str] = Field(default_factory=list)
    # How the key reaches the server: `bearer` = Authorization header, `query` = URL parameter
    # named `auth_name`, `env` = environment variable `auth_name` (stdio), `none` = no key.
    auth: Literal["bearer", "query", "env", "none"] = "bearer"
    auth_name: str = ""
    headers: dict[str, str] = Field(default_factory=dict)  # static and never secret
    roles: list[str] = Field(default_factory=lambda: ["analyst"])  # who may call its tools
    allow: list[str] = Field(default_factory=list)  # tool-name globs; empty = every tool
    # Narrows `allow` for one role (intersection): the Worker reads a URL but does not search.
    role_allow: dict[str, list[str]] = Field(default_factory=dict)
    timeout_s: float = Field(60.0, gt=0)
    cost_per_call_usd: float | None = None  # estimated cost per call when provider doesn't report (ADR-0054 §2)


# Roles that read the web: the Analyst researches, the Architect weighs technologies, the Worker
# only reads a documentation URL. Everyone else asks the Analyst or works from what it handed over.
TAVILY_ROLES = ["analyst", "architect", "worker"]
TAVILY_ROLE_ALLOW = {"worker": ["tavily_extract"]}
TAVILY_MCP_URL = "https://mcp.tavily.com/mcp/"
# Search and extract answer a research question; crawl/map/research burn credits on their own.
# Exact names, not globs: `*search*` also matched `tavily_research`, and a glob silently admits
# whatever the vendor adds next. A renamed tool shows up as an empty allow list in the probe.
TAVILY_MCP_ALLOW = ["tavily_search", "tavily_extract"]
_TAVILY_LEAKY_ALLOW = ["*search*", "*extract*"]  # the old default, corrected on load
TAVILY_DEFAULT_PARAMETERS = (
    '{"include_images": false, "include_raw_content": false, "max_results": 5}'
)


def _tavily_default() -> McpServerConfig:
    return McpServerConfig(
        api_key_env="TAVILY_API_KEY",
        base_url="https://api.tavily.com",
        console_url="https://app.tavily.com",
        account_url="https://app.tavily.com/home",
        url=TAVILY_MCP_URL,
        allow=list(TAVILY_MCP_ALLOW),
        roles=list(TAVILY_ROLES),
        role_allow={r: list(a) for r, a in TAVILY_ROLE_ALLOW.items()},
        headers={"DEFAULT_PARAMETERS": TAVILY_DEFAULT_PARAMETERS},
        cost_per_call_usd=0.0,
    )


def _artificial_analysis_default() -> ToolProviderConfig:
    """Plan 9.4: the Artificial Analysis free API, the source of the model ratings once its key is
    set (100 requests a day; one call returns every model; attribution required)."""
    return ToolProviderConfig(
        api_key_env="ARTIFICIAL_ANALYSIS_API_KEY",
        base_url="https://artificialanalysis.ai/api/v2",
        console_url="https://artificialanalysis.ai/",
    )


class ToolsConfig(BaseModel):
    tavily: McpServerConfig = Field(default_factory=_tavily_default)
    artificial_analysis: ToolProviderConfig = Field(default_factory=_artificial_analysis_default)
    mcp: dict[str, McpServerConfig] = Field(default_factory=dict)  # any other MCP server

    @model_validator(mode="after")
    def _builtin_defaults(self) -> ToolsConfig:
        # config.yaml files written before MCP existed only carry Tavily's key fields
        if self.tavily.transport == "http" and not self.tavily.url:
            self.tavily.url = TAVILY_MCP_URL
        if not self.tavily.allow:
            self.tavily.allow = list(TAVILY_MCP_ALLOW)
        elif self.tavily.allow == _TAVILY_LEAKY_ALLOW:
            # Factories onboarded before 2026-09-20 carry the glob that also admitted
            # `tavily_research`. Nobody chose it deliberately — it was the default — so it is
            # corrected on load instead of leaving those factories with the expensive tool.
            self.tavily.allow = list(TAVILY_MCP_ALLOW)
        if self.tavily.roles == ["analyst"]:
            # the old default, from when only the Analyst browsed (ADR-0009)
            self.tavily.roles = list(TAVILY_ROLES)
            self.tavily.role_allow = {r: list(a) for r, a in TAVILY_ROLE_ALLOW.items()}
        return self

    def servers(self) -> dict[str, McpServerConfig]:
        return {"tavily": self.tavily, **self.mcp}


class Price(BaseModel):
    input: float = 0.0
    output: float = 0.0
    cached_input: float = 0.0


class CodeRabbitConfig(BaseModel):
    enabled: bool = False
    mode: Literal["cli", "webhook"] = "cli"
    # webhook mode: GitHub signs each call with this secret (the NAME of the variable; the value
    # lives in the secrets files). Reviews from `bot_login` that ask for changes send the
    # delivery back to the Worker, at most `max_rounds` times per story.
    webhook_secret_env: str = "GITHUB_WEBHOOK_SECRET"
    bot_login: str = "coderabbitai[bot]"
    max_rounds: int = Field(2, ge=0, le=5)


class QualityConfig(BaseModel):
    test_command: str = ""
    lint_command: str = ""
    typecheck_command: str = ""
    format_command: str = ""
    coverage_min: int = Field(0, ge=0, le=100)
    # defects planted on purpose at each sprint close, to see how many the tests catch (plan
    # 20.18, `loompa/mutation.py`); 0 turns the sample off
    mutation_sample: int = Field(5, ge=0, le=30)
    # starts the product for the browser smoke test (`loompa/smoke.py`): None finds `npm start` in
    # a web page with a start script, "" turns the smoke test off
    smoke_command: str | None = None
    coderabbit: CodeRabbitConfig = Field(default_factory=CodeRabbitConfig)
    require_spec_before_code: bool = True


# Multilingual (the founder's documents are pt-BR), 220 MB, 384 dimensions; with the BM25 ranking it
# found the right document for 16 of 20 questions against 11 with hashed n-grams (plan 13.1).
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class MemoryConfig(BaseModel):
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    chunk_size: int = Field(800, ge=100)
    top_k: int = Field(6, ge=1)


class DeciderConfig(BaseModel):
    """A decision model for narrow typed questions (plan 13.6, `loompa/decider.py`). `off`:
    never called. `shadow`: answers beside the current path and only goes to the trace, to be
    compared. `decide`: answers above `threshold` stand, the rest stay with the LLM. The Founder
    moves a factory from shadow to decide; nothing does it alone."""

    mode: Literal["off", "shadow", "decide"] = "off"
    provider: str = "openrouter"  # whose key and credits pay for it
    model: str = "typesafe/jev-1.13"
    threshold: float = Field(0.9, ge=0.5, le=1.0)
    timeout_s: float = Field(20.0, gt=0)


class ImagesConfig(BaseModel):
    """The Image cluster (plan 15.13, ADR-0040): OpenRouter image models, tried in order."""

    # exploring cheaply: flat drafts, several options (Seedream 5.0 Flash: US$ 0.018 a picture)
    draft: list[str] = Field(default_factory=lambda: ["bytedance-seed/seedream-5-0-flash"])
    # the approved piece at high quality (FLUX 3 at 1k: US$ 0.048)
    final: list[str] = Field(default_factory=lambda: ["black-forest-labs/flux-3-image"])
    final_ceiling_usd: float = Field(0.15, ge=0)  # the final slot's price cap per picture
    # redraws the chosen logo as a vector only when tracing it in code fails its check
    vector_model: str = "recraft/recraft-v4.1-vector"
    # at most this many pictures a story may ask for (drafts, finals and retries together)
    per_story: int = Field(24, ge=0)
    # the logo and identity in the visual base: `auto` on a commercial product only
    logo: Literal["auto", "on", "off"] = "auto"


class DesignConfig(BaseModel):
    """The design gate (plan Phase 15, ADR-0039)."""

    # `auto` follows the factory's kind (16.1): full on a commercial product, light on a personal
    # one. `full`: the states the spec asks for and, for the first screen of a new epic, two
    # alternatives. `light`: one screen per story, its main state. `off`: no screens before code.
    gate: Literal["auto", "full", "light", "off"] = "auto"
    # A small change on a page the product already has (a line, a word, one control in a pattern
    # the page already uses: the UX says so, code checks the rest) draws no screens: the founder
    # sees the built page once, at delivery. Gustavo, 10/11: drawing SF-064D's one line cost more
    # than building it, and he approves the built page anyway.
    skip_small: bool = True
    # A built page whose picture differs from the approved one by more than this share of pixels
    # (after both are shrunk, see `loompa.design.compare`) is looked at by a model with vision.
    diff_threshold: float = Field(0.12, ge=0, le=1)
    # Whether the vision model's "the built page deviates from the approved screen" fails the
    # story. Off, it is a finding for the founder at delivery: the founder's choice for the first
    # sprint with vision (15/10), to see how often the model is right before it can send work back.
    vision_blocks: bool = False
    # The Figma personal token's environment variable (15.9): read only, never written to config.
    figma_token_env: str = "FIGMA_TOKEN"
    images: ImagesConfig = Field(default_factory=ImagesConfig)


PublishTarget = Literal["local", "undecided", "firebase", "cloudflare"]  # the built-in choices


class PublishConfig(BaseModel):
    """Where the product is published (plan Phase 18, ADR-0044). `local` until the founder
    decides otherwise in a meeting, the chat or the opening brainstorm; `undecided` means they
    want it online and the platform is still to be chosen. Only names live here: credentials are
    variables in the secrets files (`*_env`), never values."""

    # local | undecided | a built-in adapter (firebase, cloudflare) | a learned recipe's name
    # (`.loompa/platforms/<name>.yaml`, plan 19.4, ADR-0046)
    platform: str = "local"
    # Firebase: the project that holds the site (staging is its `staging` preview channel) and,
    # optionally, a separate project for the staging Functions. Cloudflare: the Pages project or
    # the Worker's name.
    project: str = ""
    site: str = ""  # Firebase Hosting site id; the project id when empty
    staging_project: str = ""  # Firebase: Functions go here on staging when set
    cloudflare_kind: Literal["pages", "workers"] = "pages"
    production_branch: str = "main"  # Cloudflare Pages: the branch that is production
    build_command: str = ""  # run before a deploy, in the repository (e.g. `npm run build`)
    output_dir: str = "dist"  # the built folder a static deploy uploads
    # the variable that holds the path of Firebase's service account file, and Cloudflare's
    credentials_env: str = "FIREBASE_SERVICE_ACCOUNT"
    token_env: str = "CLOUDFLARE_API_TOKEN"
    account_env: str = "CLOUDFLARE_ACCOUNT_ID"
    billing_account: str = ""  # Google billing account id, to check the budget alert in code
    budget_usd_month: float = Field(0.0, ge=0)  # the hosting budget; 0 = none set yet
    # the post-deploy check: the page that must answer, and smoke + screenshots against it
    check_path: str = "/"
    # the public address, when a learned recipe's promote does not print it
    production_url: str = ""


GitRemote = Literal["local", "pull_request", "push"]


class GitConfig(BaseModel):
    """What the factory does with the repository's `origin` (plan 27.3.1). `local` by default:
    deliveries are merged in this checkout and nothing goes to GitHub, so a factory opened on a
    repository with deploy workflows on push or on PR never fires them on its own.
    `pull_request` pushes each delivery's branch and opens a PR (the old behaviour, which every
    factory had once `gh` was logged in); `push` pushes the base branch after each merge."""

    remote: GitRemote = "local"
    # fetch the base from `origin` before a story's worktree is made, and tell the founder when
    # `origin` has commits the local base lacks (a teammate, Dependabot): the story would start
    # from an old base. Read-only: the local branch is never moved.
    fetch: bool = True
    # who can read the repository (plan 27.3.9): asked at the opening; `shared` or `public`
    # keeps `.loompa/company/` out of git
    visibility: Literal["unknown", "private", "shared", "public"] = "unknown"


ChecksTarget = Literal["undecided", "none", "test", "production"]


class ChecksConfig(BaseModel):
    """Which environment the factory's checks (install, start, tests, smoke, Testar) run against
    when the product's run contract names variables of its own (plan 27.3.3, B5). `undecided`
    until the founder answers: nothing is passed. `none`: never pass them. `test`: the values in
    the secrets files are test or staging keys, and one that looks like a production key is held
    back. `production`: the founder chose to check against the real services."""

    target: ChecksTarget = "undecided"
    asked: bool = False  # the question went to the inbox once


class UpkeepConfig(BaseModel):
    """Periodic upkeep of a published product (ADR-0044 §6): never real time."""

    every_days: float = Field(7.0, ge=0)  # 0 = only after a deploy


class DashboardConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(8765, ge=1, le=65535)


class OtlpConfig(BaseModel):
    """The copy of the trace by OTLP/HTTP (`loompa/trace_export.py`), to Phoenix on this machine
    by default (Founder, 27/10); off when `endpoint` is empty. `headers` maps a header to the NAME
    of a variable in the secrets files, never to its value."""

    endpoint: str = "http://localhost:6006/v1/traces"  # Phoenix; Langfuse or any OTLP viewer
    # the panel starts Phoenix (`uvx`) when the endpoint is local and nothing answers
    autostart: bool = True
    headers: dict[str, str] = Field(default_factory=dict)
    project: str = ""  # the viewer's project; the factory slug when empty


class TraceConfig(BaseModel):
    """The per-story trace (`loompa/trace.py`). Always on; only how long it is kept is a choice:
    long enough to compare a sprint with the one before it."""

    retention_days: int = Field(30, ge=1)
    otlp: OtlpConfig = Field(default_factory=OtlpConfig)


class StackProfile(BaseModel):
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    test_frameworks: list[str] = Field(default_factory=list)
    linters: list[str] = Field(default_factory=list)
    ci: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)


# Providers that were shipped once and are not offered any more. A factory keeps one only while
# it is actually using it: a key it holds, or a model in some tier. Otherwise the list on the
# settings screen would keep growing with names nobody chose.
RETIRED_PROVIDERS: tuple[str, ...] = ("groq",)


# Bumped when a default changes in a way an existing config.yaml must pick up (every save writes
# the whole config, so an old default would otherwise stay forever); see config/store.py.
CONFIG_REVISION = 11


class LoompaConfig(BaseModel):
    revision: int = 0
    factory: FactoryConfig = Field(default_factory=FactoryConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    worker: WorkerConfig = Field(default_factory=WorkerConfig)
    harness: HarnessConfig = Field(default_factory=HarnessConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    pricing: dict[str, Price] = Field(default_factory=dict)
    quality: QualityConfig = Field(default_factory=QualityConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    decider: DeciderConfig = Field(default_factory=DeciderConfig)
    design: DesignConfig = Field(default_factory=DesignConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    trace: TraceConfig = Field(default_factory=TraceConfig)
    publish: PublishConfig = Field(default_factory=PublishConfig)
    git: GitConfig = Field(default_factory=GitConfig)
    checks: ChecksConfig = Field(default_factory=ChecksConfig)
    upkeep: UpkeepConfig = Field(default_factory=UpkeepConfig)
    stack: StackProfile = Field(default_factory=StackProfile)
    product: ProductConfig = Field(default_factory=ProductConfig)

    @model_validator(mode="after")
    def _drop_unused_retired_providers(self) -> LoompaConfig:
        in_use = {
            c.provider
            for tier_map in self.models.matrix.values()
            for cands in tier_map.values()
            for c in cands
        } | {c.provider for cands in self.models.tiers.values() for c in cands}
        for name in RETIRED_PROVIDERS:
            if name in self.providers and name not in in_use:
                del self.providers[name]
        return self

    def price_for(self, model: str) -> Price:
        return self.pricing.get(model) or self.pricing.get("default") or Price()


class FactoryRef(BaseModel):
    """Entry in the global hub registry (~/.loompa/factories.yaml)."""

    slug: str
    name: str
    path: Path
    registered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WonkaBudget(BaseModel):
    """What Wonka may spend in one period, for every factory of the hub together (ADR-0075 §3):
    set once, never per factory."""

    usd: float = Field(default=2.0, ge=0)
    period: BudgetPeriod = "weekly"


class WonkaHarness(BaseModel):
    """Wonka in the founder's harness session (ADR-0096), one setting for the hub: used in a
    factory whose harness mode is on; elsewhere his models (`wonka_models`) as before. On by
    default since 09/12, like the factory's harness mode."""

    enabled: bool = True
    model: str = "opus"  # Claude Code's name: opus is Opus 5.5
    effort: str = "medium"


class HubRegistry(BaseModel):
    active: str | None = None
    # The one folder every factory of this founder lives in, chosen once (first `loompa init`,
    # `loompa projects-dir` or the dashboard's first "Nova fábrica"): a new factory is then only
    # a folder name inside it, never a path typed or pasted by hand.
    projects_dir: Path | None = None
    factories: list[FactoryRef] = Field(default_factory=list)
    # Wonka's own models, the same for every factory (ADR-0074 §7): tried first, then the
    # factory's engineering tier 1. Empty: the factory's tier 1 alone.
    wonka_models: list[ModelCandidate] = Field(default_factory=list)
    wonka_budget: WonkaBudget = Field(default_factory=WonkaBudget)
    wonka_harness: WonkaHarness = Field(default_factory=WonkaHarness)
    # How a new factory reaches its models, chosen once in `loompa install`: "harness" (the
    # founder's Claude Code session, ADR-0096) or "api" (keys). Unset: the shipped default.
    model_access: Literal["harness", "api"] | None = None
    # `loompa install` ran on this machine (its first-run questions are not asked again)
    installed_at: datetime | None = None

    def get(self, slug: str) -> FactoryRef | None:
        return next((f for f in self.factories if f.slug == slug), None)

    def upsert(self, ref: FactoryRef) -> None:
        self.factories = [f for f in self.factories if f.slug != ref.slug] + [ref]
        if self.active is None:
            self.active = ref.slug

    def remove(self, slug: str) -> bool:
        before = len(self.factories)
        self.factories = [f for f in self.factories if f.slug != slug]
        if self.active == slug:
            self.active = self.factories[0].slug if self.factories else None
        return len(self.factories) != before
