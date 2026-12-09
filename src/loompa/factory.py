"""Factory: a single product/repository managed by Loompa LTDA (`<repo>/.loompa/`)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from loompa.company import ensure_templates
from loompa.config import (
    LOOMPA_DIR,
    ConfigStore,
    LoompaConfig,
    default_config,
    load_config,
    save_config,
)
from loompa.config.schema import slugify
from loompa.design import GITIGNORE_LINES as DESIGN_GITIGNORE
from loompa.factory_kind import parse_kind
from loompa.onboarding import (
    BrownfieldScanner,
    GreenfieldInitializer,
    RepoAudit,
    detect_mode,
    draft_constitution_from_audit,
    executive_onboarding_summary,
)
from loompa.quality import ensure_quality_section
from loompa.worktrees import WorktreeManager
from loompa.worktrees.manager import default_worktrees_dir

LEARNINGS_HEADER = """# Learnings — Loop Kaizen

> Descobertas, bugs colaterais e oportunidades registradas automaticamente pelos Loompas.
> Cada item gera um card no Backlog; lições estruturais migram para a Constituição.

"""


@dataclass
class FactoryPaths:
    root: Path

    @property
    def loompa(self) -> Path:
        return self.root / LOOMPA_DIR

    @property
    def config(self) -> Path:
        return self.loompa / "config.yaml"

    @property
    def constitution(self) -> Path:
        return self.loompa / "constitution.md"

    @property
    def learnings(self) -> Path:
        return self.loompa / "learnings.md"

    @property
    def decisions(self) -> Path:
        return self.loompa / "decisions"

    @property
    def specs(self) -> Path:
        return self.loompa / "specs"

    @property
    def worktrees(self) -> Path:
        return default_worktrees_dir(self.root)

    @property
    def logs(self) -> Path:
        return self.loompa / "logs"

    @property
    def traces(self) -> Path:
        return self.loompa / "traces"

    @property
    def reports(self) -> Path:
        return self.loompa / "reports"

    @property
    def company(self) -> Path:
        """The founder's canonical documents, read whole by the roles that need them (13.2)."""
        return self.loompa / "company"

    @property
    def state_db(self) -> Path:
        return self.loompa / "state.db"

    @property
    def memory_db(self) -> Path:
        return self.loompa / "memory.db"

    @property
    def onboarding_report(self) -> Path:
        return self.loompa / "onboarding_report.md"

    @property
    def audit_json(self) -> Path:
        return self.loompa / "audit.json"

    def ensure(self) -> None:
        for d in (self.loompa, self.decisions, self.specs, self.worktrees, self.logs):
            d.mkdir(parents=True, exist_ok=True)


@dataclass
class Factory:
    root: Path
    config: LoompaConfig

    @property
    def paths(self) -> FactoryPaths:
        return FactoryPaths(self.root)

    @property
    def slug(self) -> str:
        return self.config.factory.slug

    @classmethod
    def open(cls, root: Path) -> Factory:
        root = Path(root).resolve()
        return cls(root=root, config=load_config(root))

    def save(self) -> None:
        save_config(self.root, self.config)

    def constitution_text(self) -> str:
        p = self.paths.constitution
        return p.read_text(encoding="utf-8") if p.is_file() else ""


@dataclass
class BootstrapResult:
    factory: Factory
    mode: str
    audit: RepoAudit | None
    created_git: bool
    skeleton_files: list[Path]
    report: str
    initial_commit: str | None = None  # sha of the first commit `init` made, if any
    # the folder already was a factory: registered again as it was, nothing scanned or rewritten
    reattached: bool = False


GITIGNORE_LINES = (
    ".loompa/worktrees/",
    ".loompa/*.db",
    ".loompa/*.db-*",
    ".loompa/logs/",
    ".loompa/traces/",  # prompts and product code, per story (`loompa trace`)
    ".loompa/.env",  # per-factory API keys: never committed
    ".loompa/engine.lock",
    ".loompa/engine.paused",  # the founder's pause, kept across a restart: runtime, not a record
    ".loompa/company/contracts/",  # clients' personal data and clauses: never in the repo (LGPD)
    *DESIGN_GITIGNORE,  # the design gate's rounds and proposals (plan 15.5)
)


def ensure_gitignore(root: Path) -> None:
    add_ignored(Path(root), GITIGNORE_LINES)


def _tracked(root: Path, rel: str) -> bool:
    import subprocess

    try:
        return (
            subprocess.run(
                ["git", "ls-files", "--error-unmatch", rel],
                cwd=root,
                capture_output=True,
                timeout=10,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def _exclude_file(root: Path) -> Path | None:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "rev-parse", "--git-path", "info/exclude"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not out:
        return None
    path = Path(out) if Path(out).is_absolute() else Path(root) / out
    return path


def add_ignored(root: Path, lines: list[str] | tuple[str, ...]) -> None:
    """Make git ignore `lines` in `root`. A product that already versions its .gitignore gets
    them in `.git/info/exclude`, which git reads and never commits: written into the .gitignore,
    they were a change nobody saved, and the merge of an approved story stopped on it, with the
    Deployer guarding them as the founder's work (tamagotchi SF-016, 15/10). A repository with
    no versioned .gitignore yet gets the file, as before (the bootstrap commits it)."""
    gi = root / ".gitignore"
    existing = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    target = _exclude_file(root) if existing and _tracked(root, ".gitignore") else None
    if target is not None:
        held = target.read_text(encoding="utf-8") if target.is_file() else ""
        have = set(existing.splitlines()) | set(held.splitlines())
        missing = [ln for ln in lines if ln not in have]
        if missing:
            target.parent.mkdir(parents=True, exist_ok=True)
            sep = "" if not held or held.endswith("\n") else "\n"
            target.write_text(
                held + sep + "# Loompa LTDA runtime state\n" + "\n".join(missing) + "\n",
                encoding="utf-8",
            )
        return
    missing = [ln for ln in lines if ln not in existing.splitlines()]
    if not missing:
        return
    block = "\n".join(missing) + "\n"
    if not existing:
        gi.write_text(block, encoding="utf-8")
    else:
        with gi.open("a", encoding="utf-8") as fh:
            fh.write(
                ("" if existing.endswith("\n") else "\n")
                + "\n# Loompa LTDA runtime state\n"
                + block
            )


def typed_path(text: str) -> Path:
    """A folder path as a person types or pastes it: Finder's "copy as pathname" wraps a name
    with spaces in quotes, a terminal escapes spaces with a backslash, and `~` means home.
    `Path("'/Users/a/b c'")` is a *relative* path: resolved against the dashboard's working
    directory it created the tamagotchi-retro factory under `~/'/Users/…'` (2026-10-01)."""
    return Path(_unquoted(text)).expanduser()


def _unquoted(text: str) -> str:
    raw = text.strip()
    while len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"`":
        raw = raw[1:-1].strip()
    return re.sub(r"\\(.)", r"\1", raw)  # "Tamagotchi\ retrô" -> "Tamagotchi retrô"


def factory_folder(projects_dir: Path, folder: str) -> Path:
    """The root of a factory named only by its folder inside the founder's projects folder.
    One name, one level: quotes a paste brings are dropped, and a slash, `..` or `~` is refused,
    so a factory can no longer land outside that folder (tamagotchi-retro, 2026-10-01)."""
    name = _unquoted(folder)
    if not name or name in (".", "..") or "/" in name or "\\" in name or name.startswith("~"):
        raise ValueError(
            f"Digite só o nome da pasta da fábrica (sem barras): ela fica dentro de {projects_dir}."
        )
    return Path(projects_dir) / name


def _reference_config(store: ConfigStore | None, slug: str) -> LoompaConfig:
    """The config of the hub factory a new one takes its models from (plan 27.3.6, A1)."""
    registry = (store or ConfigStore()).load()
    ref = next((f for f in registry.factories if f.slug == slug), None)
    if ref is None or not (Path(ref.path) / LOOMPA_DIR / "config.yaml").is_file():
        raise ValueError(f"fábrica de referência não encontrada: {slug}")
    return load_config(Path(ref.path))


def inherit_models(config: LoompaConfig, reference: LoompaConfig) -> None:
    """Models, tiers, providers and prices calibrated live in another factory, instead of the
    defaults (plan 27.3.6, A1: the tamagotchi's 23 calibrated fields). Keys are not copied: a
    provider names the variable, the value stays in the secrets files."""
    config.models = reference.models.model_copy(deep=True)
    config.providers = {k: v.model_copy(deep=True) for k, v in reference.providers.items()}
    config.pricing = {k: v.model_copy(deep=True) for k, v in reference.pricing.items()}
    config.worker = reference.worker.model_copy(deep=True)


def reattach_factory(root: Path, *, store: ConfigStore | None = None) -> BootstrapResult | None:
    """A folder that already is a factory (its `.loompa/config.yaml` names a slug) is registered
    again under that slug, with its name, mode, stack, stories, sprints and records as they were:
    `loompa init` there continues where it stopped (09/12, a reinstall on a formatted machine).
    Nothing is scanned or rewritten. None when the folder is not a factory yet."""
    root = Path(root).resolve()
    paths = FactoryPaths(root)
    if not paths.config.is_file():
        return None
    config = load_config(root)
    slug = config.factory.slug.strip()
    if not slug:
        return None
    hub = store or ConfigStore()
    other = hub.load().get(slug)
    if other is not None and Path(other.path).resolve() != root and Path(other.path).is_dir():
        raise ValueError(
            f"Já há uma fábrica '{slug}' registrada em {other.path}. "
            "Remova-a do hub antes de registrar esta pasta."
        )
    hub.register(root, config)
    if hub.load().active is None:
        hub.set_active(slug)
    report = paths.onboarding_report.read_text(encoding="utf-8") if paths.onboarding_report.is_file() else ""
    return BootstrapResult(
        factory=Factory(root=root, config=config),
        mode=config.factory.mode,
        audit=None,
        created_git=False,
        skeleton_files=[],
        report=report,
        reattached=True,
    )


def apply_model_access(config: LoompaConfig, access: str | None) -> None:
    """How a new factory reaches its models, as chosen in `loompa install`: the API keys turn
    the harness mode off; the harness mode is the shipped default (ADR-0096); unset keeps it."""
    if access == "api":
        config.harness.enabled = False
        config.worker.backend = "aci"  # type: ignore[assignment]
    elif access == "harness":
        config.harness.enabled = True
        config.worker.backend = "harness"  # type: ignore[assignment]
        if not config.harness.roles:
            config.harness.roles = sorted(r for r in config.models.roles if r != "worker")


def bootstrap_factory(
    root: Path,
    *,
    name: str | None = None,
    preset: str = "custom",
    mission: str = "",
    kind: str | None = None,
    force_mode: str | None = None,
    store: ConfigStore | None = None,
    overwrite_constitution: bool = False,
    models_from: str | None = None,
) -> BootstrapResult:
    """Implementation of `loompa init`: detect stage, calibrate, create `.loompa/`, register.
    `kind` is the founder's answer (16.1); None keeps what the config has (personal if new)."""
    if (existing := reattach_factory(root, store=store)) is not None:
        return existing
    reference = _reference_config(store, models_from) if models_from else None
    parsed_kind = parse_kind(kind)
    if kind is not None and parsed_kind is None:
        raise ValueError(f"tipo de fábrica desconhecido: {kind} (use pessoal ou comercial)")
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    mode = force_mode or detect_mode(root)
    name = name or root.name
    slug = slugify(name)
    paths = FactoryPaths(root)
    paths.ensure()

    config = load_config(root) if paths.config.is_file() else default_config()
    config.factory.name = name
    config.factory.slug = slug
    config.factory.mode = mode  # type: ignore[assignment]
    if reference is not None:
        inherit_models(config, reference)
    if parsed_kind is not None:
        config.factory.kind = parsed_kind
    apply_model_access(config, (store or ConfigStore()).load().model_access)

    audit: RepoAudit | None = None
    created_git = False
    skeleton: list[Path] = []
    if mode == "greenfield":
        init = GreenfieldInitializer(root, name=name, slug=slug, preset=preset, mission=mission)
        created_git = init.ensure_git()
        skeleton = init.write_skeleton()
        config.stack = init.preset.profile
        for key, cmd in init.preset.commands.items():
            setattr(config.quality, f"{key}_command", cmd)
        constitution = init.constitution()
        report = (
            f"# Relatório de Onboarding — {name}\n\n"
            f"Projeto novo criado com o preset **{init.preset.label}**.\n\n"
            "## Próximo passo\n"
            "- A conversa de abertura com o Product Owner, no painel: a visão do produto, o que "
            "entra na primeira versão e o que fica de fora.\n"
        )
    else:
        audit = BrownfieldScanner(root).scan()
        config.stack = audit.stack
        for key, cmd in audit.suggested_commands.items():
            attr = f"{key}_command"
            if not getattr(config.quality, attr):
                setattr(config.quality, attr, cmd)
        if audit.firebase:  # the project the product already lives in, never a new one (27.3.2)
            if audit.firebase.project and not config.publish.project:
                config.publish.project = audit.firebase.project
            if audit.firebase.hosting_public:
                config.publish.output_dir = audit.firebase.hosting_public
        constitution = draft_constitution_from_audit(audit, name, mission)
        report = executive_onboarding_summary(audit, name)
        paths.audit_json.write_text(audit.model_dump_json(indent=2), encoding="utf-8")

    if overwrite_constitution or not paths.constitution.is_file():
        paths.constitution.write_text(constitution, encoding="utf-8")
    ensure_quality_section(paths.constitution)  # the same code-quality rules every role reads
    ensure_templates(paths.loompa)
    if not paths.learnings.is_file():
        paths.learnings.write_text(LEARNINGS_HEADER, encoding="utf-8")
    paths.onboarding_report.write_text(report, encoding="utf-8")
    ensure_gitignore(root)

    save_config(root, config)
    initial_commit = None
    if mode == "greenfield":
        # Story worktrees branch from HEAD: a greenfield repo leaves `init` with a first commit.
        commit = WorktreeManager(root).as_role("deployer").initial_commit()
        initial_commit = commit.sha if commit else None
    factory = Factory(root=root, config=config)
    (store or ConfigStore()).register(root, config)
    return BootstrapResult(
        factory=factory,
        mode=mode,
        audit=audit,
        created_git=created_git,
        skeleton_files=skeleton,
        initial_commit=initial_commit,
        report=report,
    )
