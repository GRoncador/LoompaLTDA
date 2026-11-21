"""Greenfield Initializer: bootstrap an empty directory into a factory-ready repo."""

from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from loompa.config.schema import StackProfile
from loompa.speckit import render_constitution


@dataclass
class StackPreset:
    key: str
    label: str
    profile: StackProfile
    allowed_libraries: list[str]
    commands: dict[str, str]
    files: dict[str, str] = field(default_factory=dict)


def _py_gitignore() -> str:
    return "__pycache__/\n*.py[cod]\n.venv/\n.pytest_cache/\n.ruff_cache/\n.env\n.loompa/worktrees/\n.loompa/*.db*\n"


def _py_build_system() -> str:
    # Without a build system `uv run` treats the project as virtual and never installs `src/`,
    # so the skeleton's own test fails to import the package on the very first run.
    return '\n[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n\n[tool.hatch.build.targets.wheel]\npackages = ["src/{pkg}"]\n'


def _py_ruff_immutable(calls: list[str]) -> str:
    # ruff's default rules include B008, which flags `Path = typer.Option(...)` (only immutable
    # annotations like `str` are exempt): every Typer/FastAPI parameter would fail the lint gate.
    names = ", ".join(f'"{c}"' for c in calls)
    return f"\n[tool.ruff.lint.flake8-bugbear]\nextend-immutable-calls = [{names}]\n"


def _run_contract(interface: str, install: list[str], start: list[str] | None = None) -> str:
    """The skeleton's `loompa.run.yaml` (ADR-0048, plan 27.3.5 G3): without it the Inspector
    refuses a delivery of a product with screens, and nothing else wrote one."""
    import json

    lines = [f"interface: {interface}", f"install: {json.dumps(install)}"]
    if start:
        lines += [f"start: {json.dumps(start)}", "ready: /"]
    return "\n".join(lines) + "\n"


def _node_gitignore() -> str:
    return "node_modules/\ndist/\n.env\n.loompa/worktrees/\n.loompa/*.db*\n"


STACK_PRESETS: dict[str, StackPreset] = {
    "python-fastapi": StackPreset(
        key="python-fastapi",
        label="Python + FastAPI + PostgreSQL",
        profile=StackProfile(
            languages=["Python"],
            frameworks=["FastAPI", "Pydantic", "SQLAlchemy"],
            package_managers=["uv"],
            test_frameworks=["pytest"],
            linters=["ruff", "mypy"],
            databases=["PostgreSQL"],
        ),
        allowed_libraries=[
            "fastapi",
            "uvicorn",
            "pydantic",
            "sqlalchemy",
            "alembic",
            "httpx",
            "pytest",
            "ruff",
            "mypy",
        ],
        commands={
            "test": "uv run pytest -q",
            "lint": "uv run ruff check .",
            "format": "uv run ruff format .",
            "typecheck": "uv run mypy src",
        },
        files={
            ".gitignore": _py_gitignore(),
            "loompa.run.yaml": _run_contract("none", ["uv", "sync"]),
            "pyproject.toml": '[project]\nname = "{slug}"\nversion = "0.1.0"\nrequires-python = ">=3.11"\ndependencies = ["fastapi", "uvicorn[standard]", "pydantic", "sqlalchemy", "alembic"]\n\n[dependency-groups]\ndev = ["pytest", "httpx", "ruff", "mypy"]\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'
            + _py_ruff_immutable(
                [
                    "fastapi.Depends",
                    "fastapi.Query",
                    "fastapi.Path",
                    "fastapi.Body",
                    "fastapi.Header",
                ]
            )
            + _py_build_system(),
            "src/{pkg}/__init__.py": "",
            "src/{pkg}/main.py": 'from fastapi import FastAPI\n\napp = FastAPI(title="{name}")\n\n\n@app.get("/health")\ndef health() -> dict[str, str]:\n    return {{"status": "ok"}}\n',
            "tests/test_health.py": 'from fastapi.testclient import TestClient\n\nfrom {pkg}.main import app\n\n\ndef test_health() -> None:\n    assert TestClient(app).get("/health").json() == {{"status": "ok"}}\n',
        },
    ),
    "python-cli": StackPreset(
        key="python-cli",
        label="Python CLI (Typer)",
        profile=StackProfile(
            languages=["Python"],
            frameworks=["Typer"],
            package_managers=["uv"],
            test_frameworks=["pytest"],
            linters=["ruff"],
        ),
        allowed_libraries=["typer", "rich", "pydantic", "pytest", "ruff"],
        commands={
            "test": "uv run pytest -q",
            "lint": "uv run ruff check .",
            "format": "uv run ruff format .",
        },
        files={
            ".gitignore": _py_gitignore(),
            "loompa.run.yaml": _run_contract("none", ["uv", "sync"]),
            "pyproject.toml": '[project]\nname = "{slug}"\nversion = "0.1.0"\nrequires-python = ">=3.11"\ndependencies = ["typer", "rich"]\n\n[project.scripts]\n{slug} = "{pkg}.cli:app"\n\n[dependency-groups]\ndev = ["pytest", "ruff"]\n'
            + _py_ruff_immutable(["typer.Option", "typer.Argument"])
            + _py_build_system(),
            "src/{pkg}/__init__.py": "",
            # The callback keeps Typer in subcommand mode: with a single command and no callback,
            # `hello` would become the root command and `{slug} hello` an unexpected argument.
            "src/{pkg}/cli.py": 'import typer\n\napp = typer.Typer(help="{name}", no_args_is_help=True)\n\n\n@app.callback()\ndef main() -> None:\n    """{name}"""\n\n\n@app.command()\ndef hello(name: str = "world") -> None:\n    typer.echo(f"hello {{name}}")\n',
            "tests/test_cli.py": 'from typer.testing import CliRunner\n\nfrom {pkg}.cli import app\n\n\ndef test_hello() -> None:\n    result = CliRunner().invoke(app, ["hello"])\n    assert result.exit_code == 0 and "hello world" in result.stdout\n',
        },
    ),
    "node-react": StackPreset(
        key="node-react",
        label="TypeScript + React (Vite)",
        profile=StackProfile(
            languages=["TypeScript"],
            frameworks=["React", "Vite"],
            package_managers=["npm"],
            test_frameworks=["Vitest"],
            linters=["ESLint"],
        ),
        allowed_libraries=[
            "react",
            "react-dom",
            "vite",
            "@vitejs/plugin-react",
            "vitest",
            "eslint",
            "@eslint/js",
            "typescript-eslint",
            "globals",
            "typescript",
            "@types/react",
            "@types/react-dom",
        ],
        commands={"test": "npm test", "lint": "npm run lint", "typecheck": "npx tsc --noEmit"},
        # verified 06/11 (plan 27.3.5, G2): npm install, npm test, npm run lint, tsc --noEmit
        # and vite build all pass on this skeleton as written
        files={
            ".gitignore": _node_gitignore(),
            "loompa.run.yaml": _run_contract(
                "web", ["npm", "install"], ["npm", "run", "dev", "--", "--port", "{{port}}", "--strictPort"]
            ),
            'package.json': '{{\n  "name": "{slug}",\n  "private": true,\n  "version": "0.1.0",\n  "type": "module",\n  "scripts": {{\n    "dev": "vite",\n    "build": "tsc --noEmit && vite build",\n    "test": "vitest run",\n    "lint": "eslint .",\n    "typecheck": "tsc --noEmit"\n  }},\n  "dependencies": {{ "react": "^18.3.1", "react-dom": "^18.3.1" }},\n  "devDependencies": {{\n    "@eslint/js": "^9.17.0",\n    "@types/react": "^18.3.12",\n    "@types/react-dom": "^18.3.1",\n    "@vitejs/plugin-react": "^4.3.4",\n    "eslint": "^9.17.0",\n    "globals": "^15.14.0",\n    "typescript": "~5.6.3",\n    "typescript-eslint": "^8.18.2",\n    "vite": "^5.4.11",\n    "vitest": "^2.1.8"\n  }}\n}}\n',
            'index.html': '<!doctype html>\n<html lang="pt-BR">\n  <head>\n    <meta charset="UTF-8" />\n    <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n    <title>{name}</title>\n  </head>\n  <body>\n    <div id="root"></div>\n    <script type="module" src="/src/main.tsx"></script>\n  </body>\n</html>\n',
            'vite.config.ts': 'import react from "@vitejs/plugin-react";\nimport {{ defineConfig }} from "vite";\n\nexport default defineConfig({{ plugins: [react()] }});\n',
            'tsconfig.json': '{{\n  "compilerOptions": {{\n    "target": "ES2022",\n    "lib": ["ES2022", "DOM", "DOM.Iterable"],\n    "module": "ESNext",\n    "moduleResolution": "bundler",\n    "jsx": "react-jsx",\n    "strict": true,\n    "noEmit": true,\n    "skipLibCheck": true,\n    "isolatedModules": true,\n    "types": ["vite/client"]\n  }},\n  "include": ["src", "vite.config.ts"]\n}}\n',
            'eslint.config.js': 'import js from "@eslint/js";\nimport globals from "globals";\nimport tseslint from "typescript-eslint";\n\nexport default tseslint.config(\n  {{ ignores: ["dist", "node_modules", ".loompa"] }},\n  {{\n    files: ["**/*.{{ts,tsx}}"],\n    extends: [js.configs.recommended, ...tseslint.configs.recommended],\n    languageOptions: {{ globals: globals.browser }},\n  }},\n);\n',
            'src/main.tsx': 'import {{ StrictMode }} from "react";\nimport {{ createRoot }} from "react-dom/client";\nimport App from "./App";\n\ncreateRoot(document.getElementById("root")!).render(\n  <StrictMode>\n    <App />\n  </StrictMode>,\n);\n',
            'src/App.tsx': 'import {{ title }} from "./title";\n\nexport default function App() {{\n  return <h1>{{title()}}</h1>;\n}}\n',
            'src/title.ts': 'export function title(): string {{\n  return "{name}";\n}}\n',
            'src/title.test.ts': 'import {{ expect, test }} from "vitest";\nimport {{ title }} from "./title";\n\ntest("the page has the product\'s name", () => {{\n  expect(title()).toBe("{name}");\n}});\n',
            "README.md": "# {name}\n",
        },
    ),
    "custom": StackPreset(
        key="custom",
        label="Custom (define in constitution)",
        profile=StackProfile(),
        allowed_libraries=[],
        commands={},
        # the folders every stack's install or build generates: app-batucada (20/11) had none and
        # its first task committed node_modules
        files={
            ".gitignore": ".env\n.loompa/worktrees/\n.loompa/*.db*\nnode_modules/\ndist/\n"
            "coverage/\n.venv/\n__pycache__/\n"
        },
    ),
}


class GreenfieldInitializer:
    def __init__(
        self, root: Path, *, name: str, slug: str, preset: str = "custom", mission: str = ""
    ):
        self.root = Path(root)
        self.name = name
        self.slug = slug
        self.pkg = slug.replace("-", "_")
        self.preset = STACK_PRESETS.get(preset, STACK_PRESETS["custom"])
        self.mission = mission

    def write_skeleton(self, *, overwrite: bool = False) -> list[Path]:
        written: list[Path] = []
        for rel, content in self.preset.files.items():
            path = self.root / rel.format(pkg=self.pkg, slug=self.slug)
            if path.exists() and not overwrite:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                content.format(pkg=self.pkg, slug=self.slug, name=self.name), encoding="utf-8"
            )
            written.append(path)
        return written

    def constitution(self) -> str:
        p = self.preset.profile
        stack = [f"Linguagem: {lang}" for lang in p.languages]
        stack += [f"Framework: {f}" for f in p.frameworks]
        stack += [f"Banco de dados: {d}" for d in p.databases]
        stack += [f"Gerenciador de pacotes: {pm}" for pm in p.package_managers]
        quality = [f"`{k}`: `{v}`" for k, v in self.preset.commands.items()]
        return render_constitution(
            name=self.name,
            mission=self.mission,
            stack=stack or ["_(a definir)_"],
            allowed_libraries=self.preset.allowed_libraries,
            conventions=[
                "Estrutura `src/` + `tests/`",
                "Commits semânticos",
                "Branch protegido: `main`",
            ],
            quality=quality or ["_(definir comandos de teste e lint)_"],
            rules=[],
        )

    def ensure_git(self, default_branch: str = "main") -> bool:
        """Initialise git if needed. Returns True when a new repo was created."""
        if (self.root / ".git").exists():
            return False
        subprocess.run(
            ["git", "init", "-q", "-b", default_branch, str(self.root)], check=True, timeout=30
        )
        return True


def detect_test_command(root: Path) -> str:
    """The command that runs the tests a repository has today, or "" when it has none.

    A factory started from the `custom` preset knows no stack, so its quality gate has no test
    command and the judge never runs tests (tamagotchi-retro, Sprint 1: every story merged with
    the gate skipped while the stories themselves wrote pytest and node tests). Read once the
    first tests exist: pytest for `tests/test_*.py` (through uv when the project uses it), the
    `test` script of package.json, both when the product has both."""
    root = Path(root)
    parts: list[str] = []
    tests = root / "tests"
    if tests.is_dir() and any(tests.rglob("test_*.py")):
        uv = (root / "uv.lock").is_file() or (root / "pyproject.toml").is_file()
        parts.append("uv run pytest -q" if uv else "python3 -m pytest -q")
    pkg = root / "package.json"
    if pkg.is_file():
        import json

        try:
            scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}
        except (OSError, ValueError):
            scripts = {}
        test = str(scripts.get("test") or "")
        if test and "no test specified" not in test:
            parts.append("npm test --silent")
    return " && ".join(parts)


def test_command_for(configured: str, root: Path) -> str:
    """The configured test command, or the one the checkout's own tests call for when none is
    configured yet (before the first merge teaches the factory one)."""
    return configured or detect_test_command(root)


_SHELL_OPS = ("&&", "||", "|", ";", ">", "<", "$(", "`")


def with_selector(command: str, selector: str, root: Path) -> str:
    """The test command narrowed to `selector` (test files or names).

    Appending the files is not enough when the command already names a folder: tamagotchi's
    `npm test` is `node --test tests/`, so `npm test tests/x.test.js` ran `node --test tests/
    tests/x.test.js`, the whole suite every time (SP-020, 16/10: a 424 KB output for one file).
    For node's runner and pytest, the folders the command names give way to the selector, and an
    npm `test` script that is one plain runner call is run directly. Anything else (a chain, a
    custom script) gets the selector appended, as before."""
    selector = (selector or "").strip()
    if not selector:
        return command
    if any(op in command for op in _SHELL_OPS):
        return f"{command} {selector}"
    try:
        argv = shlex.split(command)
    except ValueError:
        return f"{command} {selector}"
    if argv[:2] in (["npm", "test"], ["npm", "t"]) or argv[:3] == ["npm", "run", "test"]:
        script = _npm_test_script(root)
        if not script or any(op in script for op in _SHELL_OPS):
            return f"{command} {selector}"
        try:
            argv = shlex.split(script)
        except ValueError:
            return f"{command} {selector}"
    runner = (argv[:1] == ["node"] and "--test" in argv) or any(
        Path(a).name in ("pytest", "py.test") or a == "pytest" for a in argv
    )
    if not runner:
        return f"{command} {selector}"
    kept = [a for a in argv if a.startswith("-") or not (Path(root) / a).is_dir()]
    try:
        return shlex.join([*kept, *shlex.split(selector)])
    except ValueError:
        return f"{command} {selector}"


# Node's own runner, made to end (SP-031: suites sat silent until the factory's 900 s limit): a
# test that hangs fails alone with its name. Not `--test-force-exit`: it ends a file once the
# tests known so far are done, and a file that awaits before declaring the rest (a browser
# loaded at the top) lost them, neither run nor counted: tamagotchi's base went red three
# sprints in a row (SB-014..016) on browser tests every story's check had silently left out.
# A run kept alive by an open server is cut by the runner's idle limit and isolated per file.
NODE_TEST_FLAGS = ("--test-timeout=120000",)
_node_flags_ok: dict[str, bool] = {}


def _node_supports(flags: tuple[str, ...]) -> bool:
    import subprocess

    key = ",".join(flags)
    if key not in _node_flags_ok:
        try:
            out = subprocess.run(
                ["node", "--help"], capture_output=True, text=True, timeout=10
            ).stdout
            _node_flags_ok[key] = all(f.split("=")[0] in out for f in flags)
        except (OSError, subprocess.SubprocessError):
            _node_flags_ok[key] = False
    return _node_flags_ok[key]


def hardened(command: str, root: Path) -> str:
    """The test command with node's per-test timeout and force exit when it is node's runner
    (directly, or an npm `test` script that is one plain runner call) and the node here knows
    the flags. Any other command is returned as it is: the factory's own limits still apply."""
    if any(op in command for op in _SHELL_OPS):
        return command
    try:
        argv = shlex.split(command)
    except ValueError:
        return command
    if argv[:2] in (["npm", "test"], ["npm", "t"]) or argv[:3] == ["npm", "run", "test"]:
        script = _npm_test_script(root)
        if not script or any(op in script for op in _SHELL_OPS):
            return command
        try:
            argv = shlex.split(script)
        except ValueError:
            return command
    if not (argv[:1] == ["node"] and "--test" in argv) or not _node_supports(NODE_TEST_FLAGS):
        return command
    missing = [f for f in NODE_TEST_FLAGS if not any(a.split("=")[0] == f.split("=")[0] for a in argv)]
    i = argv.index("--test") + 1
    return shlex.join([*argv[:i], *missing, *argv[i:]])


def node_test_files(command: str, root: Path) -> list[str]:
    """The test files node's runner would take from the folders `command` names (`*.test.js`
    and the like), for running them one at a time after a hang. Empty for another runner."""
    try:
        argv = shlex.split(hardened(command, root))
    except ValueError:
        return []
    if not (argv[:1] == ["node"] and "--test" in argv):
        return []
    files: list[str] = []
    for a in argv:
        d = Path(root) / a
        if not a.startswith("-") and d.is_dir():
            for pat in ("*.test.js", "*.test.mjs", "*.test.cjs", "*.spec.js", "test-*.js"):
                files += sorted(str(f.relative_to(root)) for f in d.rglob(pat) if "node_modules" not in f.parts)
    return list(dict.fromkeys(files))


def _npm_test_script(root: Path) -> str:
    import json

    try:
        scripts = json.loads((Path(root) / "package.json").read_text(encoding="utf-8")).get(
            "scripts"
        )
    except (OSError, ValueError):
        return ""
    return str((scripts or {}).get("test") or "")
