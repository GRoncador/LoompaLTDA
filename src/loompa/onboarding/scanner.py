"""Brownfield Scanner: audits an existing repository to calibrate the factory.

Deterministic (Tier 3, $0.00): inspects manifests, configs, tests, CI, docker, migrations,
git history and produces a `RepoAudit` plus a draft `constitution.md`. The Architect Loompa
may later refine the draft with an LLM, but the factory works without one.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from collections import Counter
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from loompa.config.schema import StackProfile
from loompa.speckit import render_constitution

_SKIP_DIRS = {
    ".git",
    ".loompa",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "target",
    "coverage",
    ".tox",
    ".idea",
    ".vscode",
}
_LANG_BY_EXT = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".swift": "Swift",
    ".dart": "Dart",
    ".sql": "SQL",
    ".sh": "Shell",
}
_FRAMEWORK_HINTS = {
    "firebase": "Firebase",
    "firebase-functions": "Firebase Functions",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic",
    "typer": "Typer",
    "click": "Click",
    "celery": "Celery",
    "langgraph": "LangGraph",
    "langchain": "LangChain",
    "react": "React",
    "next": "Next.js",
    "vue": "Vue",
    "nuxt": "Nuxt",
    "svelte": "Svelte",
    "express": "Express",
    "nestjs": "NestJS",
    "@nestjs/core": "NestJS",
    "fastify": "Fastify",
    "tailwindcss": "Tailwind CSS",
    "prisma": "Prisma",
    "@prisma/client": "Prisma",
    "drizzle-orm": "Drizzle",
    "phaser": "Phaser",
    "vite": "Vite",
    "gin": "Gin",
    "echo": "Echo",
    "actix-web": "Actix",
    "axum": "Axum",
    "rails": "Rails",
}
_TEST_HINTS = {
    "pytest": "pytest",
    "unittest": "unittest",
    "jest": "Jest",
    "vitest": "Vitest",
    "mocha": "Mocha",
    "cypress": "Cypress",
    "playwright": "Playwright",
    "@playwright/test": "Playwright",
    "rspec": "RSpec",
}
_LINT_HINTS = {
    "ruff": "ruff",
    "black": "black",
    "flake8": "flake8",
    "mypy": "mypy",
    "pyright": "pyright",
    "isort": "isort",
    "eslint": "ESLint",
    "prettier": "Prettier",
    "biome": "Biome",
    "@biomejs/biome": "Biome",
}
_DB_HINTS = {
    "firebase-admin": "Firestore (Firebase)",
    "@google-cloud/firestore": "Firestore (Firebase)",
    "google-cloud-firestore": "Firestore (Firebase)",
    "psycopg": "PostgreSQL",
    "psycopg2": "PostgreSQL",
    "asyncpg": "PostgreSQL",
    "pg": "PostgreSQL",
    "mysqlclient": "MySQL",
    "pymysql": "MySQL",
    "mysql2": "MySQL",
    "sqlite": "SQLite",
    "aiosqlite": "SQLite",
    "better-sqlite3": "SQLite",
    "redis": "Redis",
    "ioredis": "Redis",
    "pymongo": "MongoDB",
    "mongoose": "MongoDB",
    "motor": "MongoDB",
    "alembic": "PostgreSQL/SQL (Alembic)",
}


class ManifestInfo(BaseModel):
    path: str
    kind: str
    dependencies: list[str] = Field(default_factory=list)
    dev_dependencies: list[str] = Field(default_factory=list)
    scripts: dict[str, str] = Field(default_factory=dict)


# Firebase files at the repository's root (plan 27.3.2, B4)
FIREBASE_FILES = (
    "firebase.json",
    ".firebaserc",
    "firestore.rules",
    "firestore.indexes.json",
    "storage.rules",
    "database.rules.json",
)
# what in a workflow's text says it publishes the product, and to where
_DEPLOY_SIGNS = (
    (
        re.compile(r"action-hosting-deploy|firebase(-tools)?\s+deploy|firebase\s+hosting:", re.I),
        "Firebase",
    ),
    (re.compile(r"vercel", re.I), "Vercel"),
    (re.compile(r"netlify", re.I), "Netlify"),
    (re.compile(r"wrangler|cloudflare/pages-action", re.I), "Cloudflare"),
    (re.compile(r"\bgh-pages\b|actions/deploy-pages", re.I), "GitHub Pages"),
    (re.compile(r"flyctl|superfly/", re.I), "Fly.io"),
    (re.compile(r"render\.com/deploy|api\.render\.com", re.I), "Render"),
    (re.compile(r"railway\s+up|railwayapp/", re.I), "Railway"),
    (re.compile(r"heroku", re.I), "Heroku"),
    (re.compile(r"supabase\s+(db|functions)\s", re.I), "Supabase"),
    (
        re.compile(r"static-web-apps-deploy|azure/webapps-deploy|azure/functions-action", re.I),
        "Azure",
    ),
    (
        re.compile(r"google-github-actions/deploy-|gcloud\s+(run|app|functions)\s+deploy", re.I),
        "Google Cloud",
    ),
    (
        re.compile(
            r"aws-actions/|amplify\s+publish|serverless\s+deploy|cdk\s+deploy|sam\s+deploy|aws\s+s3\s+sync",
            re.I,
        ),
        "AWS",
    ),
)

# The servers and cloud services a web product commonly already uses (plan 27.3.2): a file or
# folder at the repository's root that is the service's own configuration. Seen at the opening
# so the factory uses what exists instead of creating a new account, project or config.
_SERVICE_FILES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Firebase", "hospedagem e dados", FIREBASE_FILES),
    ("Vercel", "hospedagem", ("vercel.json", ".vercel/project.json")),
    ("Netlify", "hospedagem", ("netlify.toml", "netlify/functions")),
    ("Cloudflare", "hospedagem", ("wrangler.toml", "wrangler.json", "wrangler.jsonc")),
    ("Fly.io", "hospedagem", ("fly.toml",)),
    ("Render", "hospedagem", ("render.yaml",)),
    ("Railway", "hospedagem", ("railway.json", "railway.toml")),
    ("Heroku", "hospedagem", ("Procfile", "app.json", "heroku.yml")),
    ("AWS Amplify", "hospedagem", ("amplify.yml", "amplify")),
    (
        "AWS (Serverless Framework)",
        "servidor",
        ("serverless.yml", "serverless.yaml", "serverless.ts"),
    ),
    ("AWS CDK", "servidor", ("cdk.json",)),
    ("AWS SAM", "servidor", ("samconfig.toml", "template.yaml", "template.yml")),
    ("Google Cloud", "servidor", ("app.yaml", "cloudbuild.yaml", "cloudbuild.yml")),
    ("Azure", "servidor", ("staticwebapp.config.json", "azure.yaml", "host.json")),
    ("Supabase", "dados e login", ("supabase/config.toml", "supabase/migrations")),
    ("Kubernetes", "servidor", ("k8s", "kubernetes", "helm", "Chart.yaml", "skaffold.yaml")),
    ("Terraform", "infraestrutura", ("main.tf", "terraform", "infra/main.tf")),
)
# a file whose name is too common to tell the service alone: it counts only with this text
_SERVICE_FILE_SIGNS = {
    "app.json": re.compile(r'"(buildpacks|formation|addons)"'),
    "template.yaml": re.compile(r"AWS::Serverless|AWSTemplateFormatVersion"),
    "template.yml": re.compile(r"AWS::Serverless|AWSTemplateFormatVersion"),
    "app.yaml": re.compile(r"^\s*runtime\s*:", re.M),
    "host.json": re.compile(r'"extensionBundle"|"functionTimeout"'),
}
# a library the product calls that is itself an outside service
_SERVICE_DEPS = {
    "@supabase/supabase-js": ("Supabase", "dados e login"),
    "supabase": ("Supabase", "dados e login"),
    "@vercel/postgres": ("Vercel Postgres", "dados"),
    "@vercel/kv": ("Vercel KV", "dados"),
    "@neondatabase/serverless": ("Neon", "dados"),
    "@planetscale/database": ("PlanetScale", "dados"),
    "@libsql/client": ("Turso", "dados"),
    "@upstash/redis": ("Upstash", "dados"),
    "mongodb": ("MongoDB", "dados"),
    "@aws-sdk/client-s3": ("AWS S3", "arquivos"),
    "@aws-sdk/client-dynamodb": ("AWS DynamoDB", "dados"),
    "boto3": ("AWS", "servidor"),
    "@google-cloud/storage": ("Google Cloud Storage", "arquivos"),
    "google-cloud-storage": ("Google Cloud Storage", "arquivos"),
    "cloudinary": ("Cloudinary", "arquivos"),
    "appwrite": ("Appwrite", "dados e login"),
    "pocketbase": ("PocketBase", "dados e login"),
    "@clerk/clerk-js": ("Clerk", "login"),
    "@clerk/nextjs": ("Clerk", "login"),
    "@auth0/auth0-react": ("Auth0", "login"),
    "@auth0/nextjs-auth0": ("Auth0", "login"),
    "auth0": ("Auth0", "login"),
    "stripe": ("Stripe", "pagamentos"),
    "@stripe/stripe-js": ("Stripe", "pagamentos"),
    "mercadopago": ("Mercado Pago", "pagamentos"),
    "@sentry/browser": ("Sentry", "monitoramento"),
    "@sentry/react": ("Sentry", "monitoramento"),
    "@sentry/nextjs": ("Sentry", "monitoramento"),
    "@sentry/node": ("Sentry", "monitoramento"),
    "sentry-sdk": ("Sentry", "monitoramento"),
    "resend": ("Resend", "e-mail"),
    "@sendgrid/mail": ("SendGrid", "e-mail"),
    "sendgrid": ("SendGrid", "e-mail"),
    "twilio": ("Twilio", "mensagens"),
    "posthog-js": ("PostHog", "métricas"),
    "openai": ("OpenAI", "IA"),
    "@anthropic-ai/sdk": ("Anthropic", "IA"),
    "anthropic": ("Anthropic", "IA"),
}


class ExternalService(BaseModel):
    """An outside service the product already uses (plan 27.3.2): seen by its configuration
    files at the root or by a library the product calls."""

    name: str
    kind: str
    files: list[str] = Field(default_factory=list)
    libraries: list[str] = Field(default_factory=list)
    project: str = ""  # the app/project name the configuration names, when it says


class FirebaseInfo(BaseModel):
    """A product that already lives in Firebase (plan 27.3.2): its files, the project
    `.firebaserc` names as default, the folder Hosting serves, and whether it has Functions."""

    files: list[str] = Field(default_factory=list)
    project: str = ""
    hosting_public: str = ""
    functions: bool = False


class DeployWorkflow(BaseModel):
    """A CI workflow that publishes the product (plan 27.3.2, B3): where to and on what event."""

    path: str
    target: str
    on_push: list[str] = Field(default_factory=list)  # branches; ["*"] when any
    on_pull_request: bool = False


class GitInfo(BaseModel):
    is_repo: bool = False
    commits: int = 0
    contributors: int = 0
    default_branch: str = ""
    last_commit_iso: str = ""
    dirty: bool = False


class RepoAudit(BaseModel):
    root: str
    file_count: int = 0
    language_files: dict[str, int] = Field(default_factory=dict)
    top_level: list[str] = Field(default_factory=list)
    manifests: list[ManifestInfo] = Field(default_factory=list)
    stack: StackProfile = Field(default_factory=StackProfile)
    test_dirs: list[str] = Field(default_factory=list)
    test_file_count: int = 0
    lint_configs: list[str] = Field(default_factory=list)
    ci_files: list[str] = Field(default_factory=list)
    docker: list[str] = Field(default_factory=list)
    migrations: list[str] = Field(default_factory=list)
    schemas: list[str] = Field(default_factory=list)
    docs: list[str] = Field(default_factory=list)
    coverage_hint: str = "desconhecida"
    git: GitInfo = Field(default_factory=GitInfo)
    suggested_commands: dict[str, str] = Field(default_factory=dict)
    firebase: FirebaseInfo | None = None
    # folders below the root with a package of their own (`functions/`, `apps/web/`): their
    # tests and lint join the root's in the gate (plan 27.3.7, B6)
    subpackages: list[str] = Field(default_factory=list)
    services: list[ExternalService] = Field(default_factory=list)
    deploy_workflows: list[DeployWorkflow] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def primary_language(self) -> str:
        return (
            max(self.language_files, key=self.language_files.get)
            if self.language_files
            else "desconhecida"
        )


class BrownfieldScanner:
    def __init__(self, root: Path, *, max_files: int = 20000):
        self.root = Path(root).resolve()
        self.max_files = max_files

    # ------------------------------------------------------------------ walk
    def _walk(self):
        count = 0
        stack = [self.root]
        while stack:
            current = stack.pop()
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name)
            except (PermissionError, FileNotFoundError):
                continue
            for entry in entries:
                if entry.is_dir():
                    if entry.name not in _SKIP_DIRS and not entry.is_symlink():
                        stack.append(entry)
                elif entry.is_file():
                    count += 1
                    if count > self.max_files:
                        return
                    yield entry

    def scan(self) -> RepoAudit:
        audit = RepoAudit(root=str(self.root))
        langs: Counter[str] = Counter()
        test_dirs: set[str] = set()
        for file in self._walk():
            audit.file_count += 1
            rel = file.relative_to(self.root)
            lang = _LANG_BY_EXT.get(file.suffix.lower())
            if lang:
                langs[lang] += 1
            name = file.name.lower()
            parts = [p.lower() for p in rel.parts]
            if any(
                p in ("tests", "test", "__tests__", "spec", "specs") for p in parts[:-1]
            ) or re.match(r"^(test_.*|.*_test|.*\.(test|spec))\.(py|ts|tsx|js|jsx|go|rs)$", name):
                audit.test_file_count += 1
                test_dirs.add(str(rel.parent))
            self._classify(audit, rel, name)
        audit.language_files = dict(langs.most_common())
        audit.stack.languages = [lang for lang, _ in langs.most_common(4)]
        audit.test_dirs = sorted(test_dirs)[:12]
        audit.top_level = sorted(
            p.name + ("/" if p.is_dir() else "")
            for p in self.root.iterdir()
            if p.name not in _SKIP_DIRS
        )[:40]
        self._manifests(audit)
        self._firebase(audit)
        self._services(audit)
        self._deploy_workflows(audit)
        self._git(audit)
        self._commands(audit)
        self._dedupe(audit)
        return audit

    def _classify(self, audit: RepoAudit, rel: Path, name: str) -> None:
        s = str(rel)
        if name in (
            "pyproject.toml",
            "package.json",
            "requirements.txt",
            "go.mod",
            "cargo.toml",
            "gemfile",
            "pom.xml",
            "build.gradle",
            "composer.json",
        ):
            audit.manifests.append(ManifestInfo(path=s, kind=name))
        if name in (
            "ruff.toml",
            ".ruff.toml",
            ".flake8",
            "setup.cfg",
            "mypy.ini",
            ".eslintrc",
            ".eslintrc.js",
            ".eslintrc.json",
            ".eslintrc.cjs",
            "eslint.config.js",
            "eslint.config.mjs",
            ".prettierrc",
            "biome.json",
            "tox.ini",
            ".pylintrc",
            "pyrightconfig.json",
        ):
            audit.lint_configs.append(s)
        if ".github/workflows" in s or name in (
            ".gitlab-ci.yml",
            ".travis.yml",
            "jenkinsfile",
            ".circleci",
        ):
            audit.ci_files.append(s)
            audit.stack.ci.append("GitHub Actions" if ".github" in s else name)
        if name.startswith("dockerfile") or name in (
            "docker-compose.yml",
            "docker-compose.yaml",
            "compose.yaml",
            "compose.yml",
        ):
            audit.docker.append(s)
        if (
            any(seg in ("migrations", "alembic", "migrate") for seg in rel.parts[:-1])
            or name == "alembic.ini"
        ):
            if len(audit.migrations) < 20:
                audit.migrations.append(s)
        if name.endswith(
            (
                ".prisma",
                ".graphql",
                ".proto",
                "openapi.yaml",
                "openapi.yml",
                "openapi.json",
                "schema.sql",
            )
        ) or name in ("schema.py", "models.py"):
            if len(audit.schemas) < 20:
                audit.schemas.append(s)
        if rel.parts[0].lower() in ("docs", "doc", "adr", "adrs") or name in (
            "readme.md",
            "contributing.md",
            "architecture.md",
            "changelog.md",
        ):
            if len(audit.docs) < 30:
                audit.docs.append(s)
        if name in (".coveragerc", "coverage.xml", "lcov.info") or "coverage" in name:
            audit.coverage_hint = "há relatórios/config de cobertura no repositório"

    # ------------------------------------------------------------- manifests
    def _manifests(self, audit: RepoAudit) -> None:
        for m in audit.manifests:
            path = self.root / m.path
            try:
                if m.kind == "pyproject.toml":
                    self._pyproject(m, path)
                elif m.kind == "package.json":
                    self._package_json(m, path)
                elif m.kind == "requirements.txt":
                    m.dependencies = [
                        re.split(r"[<>=!~\[; ]", line.strip(), maxsplit=1)[0].lower()
                        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()
                        if line.strip() and not line.startswith(("#", "-"))
                    ]
                elif m.kind == "go.mod":
                    m.dependencies = re.findall(
                        r"^\s*([\w./\-]+) v[\w.\-]+",
                        path.read_text(encoding="utf-8", errors="ignore"),
                        re.M,
                    )
                elif m.kind == "cargo.toml":
                    data = tomllib.loads(path.read_text(encoding="utf-8", errors="ignore"))
                    m.dependencies = list((data.get("dependencies") or {}).keys())
            except Exception as exc:  # noqa: BLE001 - scanner must never crash onboarding
                audit.warnings.append(f"não consegui ler {m.path}: {type(exc).__name__}")
            for dep in [*m.dependencies, *m.dev_dependencies]:
                key = dep.lower()
                if key in _FRAMEWORK_HINTS:
                    audit.stack.frameworks.append(_FRAMEWORK_HINTS[key])
                if key in _TEST_HINTS:
                    audit.stack.test_frameworks.append(_TEST_HINTS[key])
                if key in _LINT_HINTS:
                    audit.stack.linters.append(_LINT_HINTS[key])
                if key in _DB_HINTS:
                    audit.stack.databases.append(_DB_HINTS[key])
        for cfg in audit.lint_configs:
            base = Path(cfg).name.lower()
            for hint, label in _LINT_HINTS.items():
                if hint in base:
                    audit.stack.linters.append(label)

    def _pyproject(self, m: ManifestInfo, path: Path) -> None:
        data = tomllib.loads(path.read_text(encoding="utf-8", errors="ignore"))
        project = data.get("project", {})
        deps = list(project.get("dependencies", []))
        for group in (project.get("optional-dependencies") or {}).values():
            deps.extend(group)
        dev = []
        for group in (data.get("dependency-groups") or {}).values():
            dev.extend(d for d in group if isinstance(d, str))
        poetry = (data.get("tool") or {}).get("poetry") or {}
        deps.extend(k for k in (poetry.get("dependencies") or {}) if k != "python")
        for group in (poetry.get("group") or {}).values():
            dev.extend((group.get("dependencies") or {}).keys())
        m.dependencies = [re.split(r"[<>=!~\[; ]", d, maxsplit=1)[0].lower() for d in deps]
        m.dev_dependencies = [re.split(r"[<>=!~\[; ]", d, maxsplit=1)[0].lower() for d in dev]
        tool = data.get("tool") or {}
        for name in ("ruff", "black", "mypy", "pytest", "isort", "pyright"):
            if name in tool:
                m.dev_dependencies.append(name)
        if "uv" in tool or (self.root / "uv.lock").exists():
            m.scripts["package_manager"] = "uv"
        elif poetry:
            m.scripts["package_manager"] = "poetry"
        else:
            m.scripts["package_manager"] = "pip"

    def _package_json(self, m: ManifestInfo, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        m.dependencies = list((data.get("dependencies") or {}).keys())
        m.dev_dependencies = list((data.get("devDependencies") or {}).keys())
        m.scripts = {k: str(v) for k, v in (data.get("scripts") or {}).items()}
        parent = path.parent
        if (parent / "pnpm-lock.yaml").exists():
            m.scripts["package_manager"] = "pnpm"
        elif (parent / "yarn.lock").exists():
            m.scripts["package_manager"] = "yarn"
        elif (parent / "bun.lockb").exists() or (parent / "bun.lock").exists():
            m.scripts["package_manager"] = "bun"
        else:
            m.scripts["package_manager"] = "npm"

    # -------------------------------------------------------------- firebase
    def _firebase(self, audit: RepoAudit) -> None:
        files = [n for n in FIREBASE_FILES if (self.root / n).is_file()]
        if not files:
            return
        info = FirebaseInfo(files=files, functions=(self.root / "functions").is_dir())
        try:
            rc = json.loads((self.root / ".firebaserc").read_text(encoding="utf-8"))
            info.project = str((rc.get("projects") or {}).get("default") or "")
        except (OSError, ValueError, AttributeError):
            pass
        try:
            fb = json.loads((self.root / "firebase.json").read_text(encoding="utf-8"))
            hosting = fb.get("hosting")
            hosting = hosting[0] if isinstance(hosting, list) and hosting else hosting
            if isinstance(hosting, dict):
                info.hosting_public = str(hosting.get("public") or "")
            if "functions" in fb:
                info.functions = True
        except (OSError, ValueError, AttributeError):
            pass
        audit.firebase = info
        if any(n.endswith(("rules", "indexes.json")) for n in files if n.startswith("firestore")):
            audit.stack.databases.append("Firestore (Firebase)")
        if "Firebase" not in audit.stack.frameworks:
            audit.stack.frameworks.append("Firebase")
        if info.functions:
            audit.stack.frameworks.append("Firebase Functions")

    def _services(self, audit: RepoAudit) -> None:
        found: dict[str, ExternalService] = {}
        for name, kind, paths in _SERVICE_FILES:
            for rel in paths:
                path = self.root / rel
                if not path.exists():
                    continue
                sign = _SERVICE_FILE_SIGNS.get(rel)
                if sign:
                    try:
                        if not sign.search(path.read_text(encoding="utf-8", errors="ignore")):
                            continue
                    except OSError:
                        continue
                svc = found.setdefault(name, ExternalService(name=name, kind=kind))
                svc.files.append(rel + ("/" if path.is_dir() else ""))
        for m in audit.manifests:
            for dep in [*m.dependencies, *m.dev_dependencies]:
                hit = _SERVICE_DEPS.get(dep.lower())
                if hit:
                    svc = found.setdefault(hit[0], ExternalService(name=hit[0], kind=hit[1]))
                    if dep not in svc.libraries:
                        svc.libraries.append(dep)
        if "Firebase" in found and audit.firebase:
            found["Firebase"].project = audit.firebase.project
        names = (
            ("Cloudflare", ("wrangler.toml",), r'^\s*name\s*=\s*"([^"]+)"'),
            ("Fly.io", ("fly.toml",), r"^\s*app\s*=\s*['\"]([^'\"]+)"),
            ("Supabase", ("supabase/config.toml",), r'^\s*project_id\s*=\s*"([^"]+)"'),
        )
        for name, files, rx in names:
            if name not in found:
                continue
            for rel in files:
                try:
                    hit = re.search(rx, (self.root / rel).read_text(encoding="utf-8"), re.M)
                except OSError:
                    continue
                if hit:
                    found[name].project = hit.group(1)
                    break
        audit.services = list(found.values())

    def _deploy_workflows(self, audit: RepoAudit) -> None:
        for rel in audit.ci_files:
            if ".github/workflows" not in rel or not rel.endswith((".yml", ".yaml")):
                continue
            try:
                text = (self.root / rel).read_text(encoding="utf-8", errors="ignore")
                data = yaml.safe_load(text)
            except (OSError, yaml.YAMLError):
                continue
            target = next((t for rx, t in _DEPLOY_SIGNS if rx.search(text)), "")
            if not target or not isinstance(data, dict):
                continue
            # YAML 1.1 reads a bare `on:` key as True
            on = data.get("on", data.get(True))
            wf = DeployWorkflow(path=rel, target=target)
            events = (
                on
                if isinstance(on, dict)
                else dict.fromkeys([on] if isinstance(on, str) else (on or []))
            )
            if "push" in events:
                push = events["push"] or {}
                wf.on_push = (
                    [str(b) for b in (push.get("branches") or ["*"])]
                    if isinstance(push, dict)
                    else ["*"]
                )
            wf.on_pull_request = "pull_request" in events or "pull_request_target" in events
            if wf.on_push or wf.on_pull_request:
                audit.deploy_workflows.append(wf)
        for wf in audit.deploy_workflows:
            if wf.on_push:
                where = "qualquer branch" if "*" in wf.on_push else ", ".join(wf.on_push)
                audit.warnings.append(
                    f"o GitHub publica o produto no {wf.target} sozinho a cada envio para {where}: "
                    "a fábrica não envia nada ao GitHub, a menos que isso seja pedido"
                )
            if wf.on_pull_request:
                audit.warnings.append(
                    f"o GitHub abre uma versão de teste no {wf.target} a cada pedido de revisão: "
                    "a fábrica não abre pedidos de revisão, a menos que isso seja pedido"
                )

    # ------------------------------------------------------------------- git
    def _git(self, audit: RepoAudit) -> None:
        if not (self.root / ".git").exists():
            return
        audit.git.is_repo = True

        def run(*args: str) -> str:
            try:
                return subprocess.run(
                    ["git", "-C", str(self.root), *args], capture_output=True, text=True, timeout=20
                ).stdout.strip()
            except (FileNotFoundError, subprocess.TimeoutExpired):
                return ""

        audit.git.commits = int(run("rev-list", "--count", "HEAD") or 0)
        audit.git.contributors = len(
            [line for line in run("shortlog", "-sn", "HEAD").splitlines() if line.strip()]
        )
        audit.git.default_branch = run("rev-parse", "--abbrev-ref", "HEAD")
        audit.git.last_commit_iso = run("log", "-1", "--format=%cI")
        audit.git.dirty = bool(run("status", "--porcelain"))

    # -------------------------------------------------------------- commands
    def _commands(self, audit: RepoAudit) -> None:
        cmds = audit.suggested_commands
        py = next(
            (m for m in audit.manifests if m.kind in ("pyproject.toml", "requirements.txt")), None
        )
        js = next((m for m in audit.manifests if m.kind == "package.json"), None)
        if py:
            pm = py.scripts.get("package_manager", "pip")
            prefix = "uv run " if pm == "uv" else ("poetry run " if pm == "poetry" else "")
            if (
                "pytest" in audit.stack.test_frameworks
                or "pytest" in py.dev_dependencies
                or audit.test_file_count
            ):
                cmds["test"] = f"{prefix}pytest -q"
            if "ruff" in audit.stack.linters:
                cmds["lint"] = f"{prefix}ruff check ."
                cmds["format"] = f"{prefix}ruff format ."
            elif "flake8" in audit.stack.linters:
                cmds["lint"] = f"{prefix}flake8"
            if "mypy" in audit.stack.linters:
                cmds["typecheck"] = f"{prefix}mypy ."
            elif "pyright" in audit.stack.linters:
                cmds["typecheck"] = f"{prefix}pyright"
            audit.stack.package_managers.append(pm)
        if js:
            pm = js.scripts.get("package_manager", "npm")
            runner = f"{pm} run" if pm != "npm" else "npm run"
            if "test" in js.scripts:
                cmds.setdefault("test", f"{runner} test")
            if "lint" in js.scripts:
                cmds.setdefault("lint", f"{runner} lint")
            if "typecheck" in js.scripts:
                cmds.setdefault("typecheck", f"{runner} typecheck")
            elif "typescript" in js.dev_dependencies:
                cmds.setdefault("typecheck", "npx tsc --noEmit")
            audit.stack.package_managers.append(pm)
        self._subpackages(audit)

    def _subpackages(self, audit: RepoAudit) -> None:
        """Each package below the root (a monorepo's `functions/`, `apps/*`) joins the gate: its
        test, lint and typecheck are chained after the root's, run from the root by the package
        manager's own folder flag (no shell, plan 27.3.7)."""
        cmds = audit.suggested_commands
        seen: set[str] = set()
        for m in audit.manifests:
            folder = str(Path(m.path).parent)
            if folder == "." or folder in seen or len(Path(folder).parts) > 2:
                continue
            seen.add(folder)
            pm = m.scripts.get("package_manager", "")
            own: dict[str, str] = {}
            if m.kind == "package.json":
                run = {
                    "pnpm": f"pnpm --dir {folder} run",
                    "yarn": f"yarn --cwd {folder}",
                    "bun": f"bun run --cwd {folder}",
                }.get(pm, f"npm --prefix {folder} run")
                for key in ("test", "lint", "typecheck"):
                    script = m.scripts.get(key, "")
                    if script and "no test specified" not in script:
                        own[key] = f"{run} {key}"
            elif m.kind == "pyproject.toml":
                deps = {*m.dependencies, *m.dev_dependencies}
                pre = f"uv run --directory {folder} " if pm == "uv" else ""
                if pre and "pytest" in deps:
                    own["test"] = f"{pre}pytest -q"
                if pre and "ruff" in deps:
                    own["lint"] = f"{pre}ruff check ."
            if not own:
                continue
            audit.subpackages.append(folder)
            for key, cmd in own.items():
                cmds[key] = f"{cmds[key]} && {cmd}" if cmds.get(key) else cmd

    @staticmethod
    def _dedupe(audit: RepoAudit) -> None:
        s = audit.stack
        for field in (
            "languages",
            "frameworks",
            "package_managers",
            "test_frameworks",
            "linters",
            "ci",
            "databases",
        ):
            seen: list[str] = []
            for item in getattr(s, field):
                if item not in seen:
                    seen.append(item)
            setattr(s, field, seen)
        if not audit.test_file_count and not s.test_frameworks:
            audit.warnings.append(
                "nenhum teste automatizado encontrado: cada história traz os testes do que muda, "
                "e o que já existe segue sem testes até uma história pedir"
            )
        if not s.linters:
            audit.warnings.append(
                "nenhuma ferramenta de estilo configurada: as checagens rodam sem ela"
            )
        if audit.git.dirty:
            audit.warnings.append("há alterações não commitadas no repositório")


def draft_constitution_from_audit(audit: RepoAudit, name: str, mission: str = "") -> str:
    s = audit.stack
    stack = [f"Linguagem principal: {audit.primary_language}"]
    stack += [f"Framework: {f}" for f in s.frameworks]
    stack += [f"Banco de dados: {d}" for d in s.databases]
    stack += [f"Gerenciador de pacotes: {p}" for p in s.package_managers]
    allowed: list[str] = []
    for m in audit.manifests:
        allowed.extend(sorted(set(m.dependencies))[:40])
    conventions = []
    if audit.test_dirs:
        conventions.append(f"Testes vivem em: {', '.join(audit.test_dirs[:5])}")
    if s.linters:
        conventions.append(f"Estilo verificado por: {', '.join(s.linters)}")
    if audit.ci_files:
        conventions.append(f"CI existente: {', '.join(audit.ci_files[:3])}")
    if audit.migrations:
        conventions.append("Alterações de banco passam por migrations (nunca editar schema à mão)")
    if audit.schemas:
        conventions.append(f"Contratos/schemas em: {', '.join(audit.schemas[:5])}")
    if audit.docker:
        conventions.append(f"Ambiente containerizado: {', '.join(audit.docker[:3])}")
    fb = audit.firebase
    if fb:
        conventions.append(
            "Firebase: o produto já vive no projeto "
            + (f"`{fb.project}`" if fb.project else "configurado em `.firebaserc`")
            + f" (arquivos: {', '.join(fb.files)}); não criar outro projeto nem reescrever "
            "`firebase.json`"
        )
        data = [n for n in fb.files if n.endswith(("rules", "rules.json", "indexes.json"))]
        if data:
            conventions.append(
                f"Regras e índices do banco ({', '.join(data)}) são migração de dados: "
                "cada mudança é uma história com aceite próprio, nunca parte de outro deploy"
            )
    for svc in audit.services:
        if svc.name == "Firebase":
            continue  # said above, with its data rules
        where = ", ".join(f"`{f}`" for f in [*svc.files, *svc.libraries][:4])
        conventions.append(
            f"Serviço externo em uso: {svc.name} ({svc.kind}"
            + (f", projeto `{svc.project}`" if svc.project else "")
            + f"; {where}): usar o que existe, sem criar outra conta ou projeto nem reescrever "
            "a configuração dele"
        )
    for wf in audit.deploy_workflows:
        events = []
        if wf.on_push:
            events.append(f"a cada push em {', '.join(wf.on_push)}")
        if wf.on_pull_request:
            events.append("a cada pull request (versão de teste)")
        conventions.append(
            f"Deploy existente: `{wf.path}` publica no {wf.target} {' e '.join(events)}"
        )
    quality = [f"`{k}`: `{v}`" for k, v in audit.suggested_commands.items()]
    quality.append(f"Cobertura atual: {audit.coverage_hint}")
    rules = [
        "Não introduzir bibliotecas ‘alienígenas’: qualquer dependência nova exige ADR.",
        "Respeitar a arquitetura existente mapeada no onboarding; refatorações amplas viram história própria.",
    ]
    return render_constitution(
        name=name,
        mission=mission,
        stack=stack,
        allowed_libraries=sorted(set(allowed)),
        conventions=conventions,
        quality=quality,
        rules=rules,
    )
