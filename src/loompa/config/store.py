"""Loading, saving and locating factory configuration and the global hub registry."""

from __future__ import annotations

import os
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from loompa.config.schema import (
    CONFIG_REVISION,
    FactoryRef,
    HubRegistry,
    LoompaConfig,
    ModelCandidate,
    WonkaBudget,
    WonkaHarness,
)
from loompa.config.secrets import find_secrets

LOOMPA_DIR = ".loompa"
CONFIG_FILE = "config.yaml"
HUB_ENV = "LOOMPA_HOME"


def _defaults_text() -> str:
    return resources.files("loompa.config").joinpath("defaults.yaml").read_text(encoding="utf-8")


def default_config() -> LoompaConfig:
    return LoompaConfig.model_validate(yaml.safe_load(_defaults_text()))


DEFAULT_PROJECTS_DIR = Path("~/Projects")


def default_projects_dir() -> Path:
    return DEFAULT_PROJECTS_DIR.expanduser()


def _last_used(root: Path) -> float:
    """When the factory last worked: its state database, else its config."""
    for name in ("state.db", CONFIG_FILE):
        path = root / LOOMPA_DIR / name
        if path.is_file():
            return path.stat().st_mtime
    return 0.0


def find_factory_root(start: Path | None = None) -> Path | None:
    """Walk upwards from `start` until a directory containing `.loompa/config.yaml` is found."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / LOOMPA_DIR / CONFIG_FILE).is_file():
            return candidate
    return None


# Defaults a file written before ADR-0016 carries word for word (every save writes the whole
# config): kept, they would override the new policy — a 32k ceiling under the 96k room, a single
# tier-1 attempt under the three tries before the founder. A value someone changed stays.
_PRE_ADR16_DEFAULTS = {
    ("models", "max_output_ceiling"): 32768,
    ("schedule", "tier1_max_attempts"): 1,
}


# Revision 1 (cost review, 2026-10-03): defaults a file written before it carries word for word,
# by path. Dropped, the new default applies; a value someone changed stays.
_REVISION_1_DEFAULTS = {
    ("roles", "master"): "tier1",
    ("roles", "storyteller"): "tier2",
    ("role_tasks", "master.exec_options"): "tier2",
    ("role_tasks", "deployer.summary"): "tier2",
}


# Revision 6 (2026-10-06): the prompt bench measured the founder's text on the free tier 3 against
# tier 2 (nemotron-3-ultra free vs mimo-v2.6-flash, 12 real cases each, blind judge from a third
# maker): invalid JSON in up to 27% of sprint reports, 2-4x slower, and the judge preferred tier 2
# in three of four prompts, for about US$ 0.0002 a call. The old tier-3 default is dropped.
_REVISION_6_TIER3_TASKS = ("master.exec_options", "master.wording", "deployer.summary")


# Revision 2 (2026-10-03): provider fields a real call settled, dropped when still the old guess.
_REVISION_2_PROVIDERS = {("xiaomi", "takes_effort"): False}
# Revision 3 (2026-10-03): a hand-written BYOK pair models.dev showed to be two models (OpenRouter's
# pinned qwen3.8-max-0902 against Alibaba's moving qwen3.8-max alias).
_REVISION_3_BYOK = {("alibaba", "qwen/qwen3.8-max-0902"): "qwen3.8-max"}


def _upgrade(data: dict) -> dict:
    models = data.get("models")
    if not isinstance(models, dict):
        return data
    if "full_output_tokens" not in models:
        for (section, key), old in _PRE_ADR16_DEFAULTS.items():
            block = data.get(section)
            if isinstance(block, dict) and block.get(key) == old:
                del block[key]
    if int(data.get("revision") or 0) < 1:
        for (section, key), old in _REVISION_1_DEFAULTS.items():
            block = models.get(section)
            if isinstance(block, dict) and block.get(key) == old:
                del block[key]
    if int(data.get("revision") or 0) < 2:
        providers = data.get("providers")
        for (name, key), old in _REVISION_2_PROVIDERS.items():
            block = providers.get(name) if isinstance(providers, dict) else None
            if isinstance(block, dict) and block.get(key) == old:
                del block[key]
    if int(data.get("revision") or 0) < 3:
        providers = data.get("providers")
        for (name, or_id), own in _REVISION_3_BYOK.items():
            block = providers.get(name) if isinstance(providers, dict) else None
            pairs = block.get("byok_models") if isinstance(block, dict) else None
            if isinstance(pairs, dict) and pairs.get(or_id) == own:
                del pairs[or_id]
    if int(data.get("revision") or 0) < 4:  # 2026-10-04: the effort A/B ended (ADR-0024)
        schedule = data.get("schedule")
        if isinstance(schedule, dict) and schedule.get("effort_ab_low_share") == 0.5:
            del schedule["effort_ab_low_share"]
    if int(data.get("revision") or 0) < 5:  # 2026-10-05: English-only embedder (plan 13.1)
        memory = data.get("memory")
        if isinstance(memory, dict) and memory.get("embedding_model") == "BAAI/bge-small-en-v1.5":
            del memory["embedding_model"]
    if int(data.get("revision") or 0) < 6:  # 2026-10-06: founder text on tier 2 (plan 14.2)
        tasks = models.get("role_tasks")
        if isinstance(tasks, dict):
            for key in _REVISION_6_TIER3_TASKS:
                if tasks.get(key) == "tier3":
                    del tasks[key]
    if int(data.get("revision") or 0) < 7:  # 2026-10-12: relative tiers, worker.simple_effort (ADR-0053 §7)
        worker = data.get("worker")
        if isinstance(worker, dict) and "simple_effort" not in worker:
            worker["simple_effort"] = False
        roles = models.get("roles")
        if isinstance(roles, dict) and "worker" not in roles:
            roles["worker"] = "tier2"
    if int(data.get("revision") or 0) < 8:  # 2026-10-18: saved task tiers equal to the default (ADR-0063 §1)
        from loompa.config.schema import ROLE_TASKS_BY_KEY

        tasks = models.get("role_tasks")
        if isinstance(tasks, dict):
            for key in list(tasks):
                declared = ROLE_TASKS_BY_KEY.get(key)
                if declared is not None and tasks[key] == declared.default_tier:
                    del tasks[key]
    if int(data.get("revision") or 0) < 9 and models.get("billing_pause_s") == 21600.0:
        del models["billing_pause_s"]  # 2026-10-19: a 402 rests the provider 30 min, not 6 h
    if int(data.get("revision") or 0) < 10:  # 2026-10-27: Phoenix on by default (ADR-0023)
        otlp = (data.get("trace") or {}).get("otlp") if isinstance(data.get("trace"), dict) else None
        if isinstance(otlp, dict) and otlp.get("endpoint") == "":
            del otlp["endpoint"]
    if int(data.get("revision") or 0) < 11 and "harness" not in data:
        # 2026-12-09: a new factory ships in the harness mode (ADR-0096); one saved before it
        # existed keeps running on the router until the founder turns it on
        data["harness"] = {"enabled": False, "roles": []}
        worker = data.setdefault("worker", {})
        if isinstance(worker, dict):
            worker.setdefault("backend", "aci")
    data["revision"] = max(int(data.get("revision") or 0), CONFIG_REVISION)
    return data


def load_config(root: Path) -> LoompaConfig:
    path = root / LOOMPA_DIR / CONFIG_FILE
    data = _upgrade(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    # Layer user config over defaults so new keys get sane values after upgrades.
    merged = _deep_merge(yaml.safe_load(_defaults_text()), data)
    return LoompaConfig.model_validate(merged)


class SecretInConfigError(ValueError):
    """Raised when a value shaped like an API key is about to be written to config.yaml."""


def save_config(root: Path, config: LoompaConfig) -> Path:
    path = root / LOOMPA_DIR / CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    data = config.model_dump(mode="json")
    leaks = find_secrets(data)
    if leaks:
        raise SecretInConfigError(
            "config.yaml nunca guarda chaves; use o arquivo de segredos. Campos: "
            + ", ".join(leaks)
        )
    path.write_text(
        "# Loompa LTDA factory configuration (see loompa/config/defaults.yaml for docs)\n"
        + yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class ConfigStore:
    """Global hub: registry of every factory the Founder manages on this machine."""

    def __init__(self, home: Path | None = None):
        env = os.environ.get(HUB_ENV)
        self.home = home or (Path(env) if env else Path.home() / LOOMPA_DIR)
        self.registry_path = self.home / "factories.yaml"

    def load(self) -> HubRegistry:
        if not self.registry_path.is_file():
            return HubRegistry()
        data = yaml.safe_load(self.registry_path.read_text(encoding="utf-8")) or {}
        return HubRegistry.model_validate(data)

    def save(self, registry: HubRegistry) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.registry_path.write_text(
            yaml.safe_dump(registry.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )

    def register(self, root: Path, config: LoompaConfig) -> FactoryRef:
        registry = self.load()
        ref = FactoryRef(slug=config.factory.slug, name=config.factory.name, path=root.resolve())
        registry.upsert(ref)
        self.save(registry)
        return ref

    def projects_dir(self) -> Path:
        """The folder every factory lives in: the one the founder chose, else `~/Projects`
        (09/12: installing asks nothing; `loompa projects-dir` changes it)."""
        return self.load().projects_dir or default_projects_dir()

    def discover(self, folder: Path | None = None) -> list[FactoryRef]:
        """Register every factory found in the projects folder (one level down: a folder with
        `.loompa/config.yaml`), under the slug its own config keeps, so its stories, sprints and
        records are found as they were. A slug already registered at a folder that still exists
        is left alone; one whose folder is gone follows the factory to where it is now. The
        active factory, when none is set, is the one used last. Returns the refs added."""
        folder = Path(folder or self.projects_dir()).expanduser()
        if not folder.is_dir():
            return []
        registry = self.load()
        had_active = registry.active is not None  # `upsert` makes the first one active
        added: list[FactoryRef] = []
        found: list[tuple[float, str]] = []
        for child in sorted(folder.iterdir()):
            config_path = child / LOOMPA_DIR / CONFIG_FILE
            if child.name.startswith(".") or not config_path.is_file():
                continue
            try:
                factory = (yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}).get("factory")
            except (OSError, yaml.YAMLError):
                continue
            slug = str((factory or {}).get("slug") or "").strip()
            if not slug:
                continue
            found.append((_last_used(child), slug))
            known = registry.get(slug)
            if known is not None and (Path(known.path).resolve() == child.resolve() or Path(known.path).is_dir()):
                continue
            ref = FactoryRef(slug=slug, name=str(factory.get("name") or child.name), path=child.resolve())
            registry.upsert(ref)
            added.append(ref)
        changed = bool(added)
        if not had_active and found:
            registry.active = max(found)[1]
            changed = True
        if changed:
            self.save(registry)
        return added

    def set_projects_dir(self, path: Path) -> Path:
        """Record the folder every new factory goes in; created when it does not exist."""
        path = Path(path).expanduser()
        if not path.is_absolute():
            raise ValueError("Use o caminho completo da pasta, começando por / ou ~.")
        if path.exists() and not path.is_dir():
            raise ValueError(f"{path} é um arquivo, não uma pasta.")
        path.mkdir(parents=True, exist_ok=True)
        registry = self.load()
        registry.projects_dir = path.resolve()
        self.save(registry)
        return registry.projects_dir

    def wonka_models(self) -> list[ModelCandidate]:
        return list(self.load().wonka_models)

    def set_wonka_models(self, models: list[ModelCandidate]) -> list[ModelCandidate]:
        """Wonka's models for every factory (ADR-0074 §7); an empty list clears them."""
        registry = self.load()
        registry.wonka_models = list(models)
        self.save(registry)
        return registry.wonka_models

    def wonka_harness(self) -> WonkaHarness:
        return self.load().wonka_harness

    def set_wonka_harness(self, **fields: Any) -> WonkaHarness:
        """Wonka in the harness mode, one for the hub: on or off, his model and effort."""
        registry = self.load()
        data = registry.wonka_harness.model_dump() | {k: v for k, v in fields.items() if v is not None}
        registry.wonka_harness = WonkaHarness.model_validate(data)
        self.save(registry)
        return registry.wonka_harness

    def wonka_budget(self) -> WonkaBudget:
        return self.load().wonka_budget

    def set_wonka_budget(self, usd: float | None = None, period: str | None = None) -> WonkaBudget:
        """Wonka's budget, one for the hub (ADR-0075 §3)."""
        registry = self.load()
        data = registry.wonka_budget.model_dump()
        if usd is not None:
            data["usd"] = usd
        if period is not None:
            data["period"] = period
        registry.wonka_budget = WonkaBudget.model_validate(data)
        self.save(registry)
        return registry.wonka_budget

    def set_active(self, slug: str) -> FactoryRef:
        registry = self.load()
        ref = registry.get(slug)
        if ref is None:
            raise KeyError(f"unknown factory: {slug}")
        registry.active = slug
        self.save(registry)
        return ref

    def active(self) -> FactoryRef | None:
        registry = self.load()
        return registry.get(registry.active) if registry.active else None

    def resolve(self, slug: str | None = None, cwd: Path | None = None) -> Path | None:
        """Resolve the factory root: explicit slug > cwd ancestor > active factory."""
        if slug:
            ref = self.load().get(slug)
            return ref.path if ref else None
        found = find_factory_root(cwd)
        if found:
            return found
        ref = self.active()
        return ref.path if ref else None
