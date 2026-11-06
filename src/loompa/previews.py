"""The founder's test servers (ADR-0047): the product on localhost from the main checkout, or
from one story's worktree while its delivery waits for the founder's decision.

Nobody edits either tree while a server runs there: a story's server stops as soon as the story
is saved in any other state (`on_story_saved`, called by `save_state`), and the main one stops
while the Deployer merges or the Publisher builds (`main_busy`). The servers are process groups
listed in a registry file, so the engine can stop them by pid even from another process. What a
server writes never reaches a commit: the generated folders must be ignored by git before it
starts, and the untracked files it leaves are removed when it stops. A server that cannot start
becomes a finding for the Product Owner's triage, never an error on the founder's screen."""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
from loompa.engine.state import BlockedReason, Stage, StoryState
from loompa.run_contract import CONTRACT, ContractError, RunContract, resolve
from loompa.run_contract import install as install_deps
from loompa.smoke import START_TIMEOUT_S

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

log = logging.getLogger("loompa.previews")

MAIN = "main"
TOGETHER = "together"  # every delivery waiting for the founder, merged on the base
MAX_SERVERS = 3  # the main checkout and two stories
TTL = timedelta(minutes=60)  # after the last time the founder opened it
TESTABLE = {BlockedReason.DELIVERY, BlockedReason.WAIVER}  # the Inspector passed, nobody edits
# folders a stack generates while it serves or builds; each one on disk must be ignored by git
GENERATED = (
    "node_modules",
    "dist",
    "build",
    "out",
    ".vite",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".parcel-cache",
    ".turbo",
    ".cache",
    ".angular",
    "__pycache__",
    "target",
)
# left out of every commit the factory makes (`WorktreeManager.JUNK`)
NEVER_COMMITTED = frozenset(
    {"node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
)
FINDINGS_KV = "previews:findings"  # kind -> the backlog card the founder asked for
EVIDENCE_KV = "previews:evidence"  # kind -> the technical signal, for the card if he asks
REF = "preview:"  # + kind: the inbox note that offers the fix
# the servers this process started, so they go down with it even when the dashboard's lifespan
# is cancelled on the way out (uvicorn does that with websockets open)
_SPAWNED: dict[int, Path] = {}
_AT_EXIT: list[bool] = []

# pt-BR, for the founder: what is wrong in one plain sentence, the rest goes to a Loompa
NO_COMMAND = (
    "Este produto ainda não diz como roda no computador. Deixei uma nota na Caixa de Entrada."
)
NOT_IGNORED = (
    "Abrir agora sujaria a próxima entrega com pastas geradas. Deixei uma nota na Caixa de Entrada."
)
DID_NOT_START = "A versão não abriu. Deixei uma nota na Caixa de Entrada."
BUSY = "Indisponível por um momento: integrando entregas na versão principal."
NOT_TESTABLE = "Esta história só pode ser testada enquanto espera a sua decisão sobre a entrega."
GONE = "A pasta desta entrega não está mais no disco."
CONFLICT = (
    "Estas entregas mexem nas mesmas partes e não dá para juntá-las sem escolher um lado. "
    "Teste cada uma separada e aceite uma primeiro."
)
NO_SCREEN = "Este produto não tem tela para abrir: ele declara que roda sem interface."
FEW = "Juntas só faz sentido com duas ou mais entregas esperando a sua decisão."


class PreviewError(ValueError):
    """Why a test server did not start, in plain pt-BR for the founder."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _parse(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return _now()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, timeout=60, check=False
    )


def untracked(root: Path) -> set[str]:
    """Files git would offer to add: what a commit-all would pick up."""
    res = _git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return {p for p in res.stdout.split("\0") if p} if res.returncode == 0 else set()


def not_ignored(root: Path) -> list[str]:
    """The generated folders on disk in this tree that a commit would pick up. The ones the
    factory's commits always leave out (`WorktreeManager.JUNK`: `node_modules`, the caches) are
    not a risk, and a folder that does not exist is not either: tamagotchi has a `package.json`
    with no dependencies, never a `node_modules`, and was refused for it."""
    names = [n for n in GENERATED if n not in NEVER_COMMITTED and (root / n).is_dir()]
    if not names:
        return []
    # a file inside, so a `folder/` pattern matches
    probes = {f"{n}/.loompa-probe": n for n in names}
    res = _git(root, "check-ignore", *probes)
    ignored = {line.strip() for line in res.stdout.splitlines()}
    return [n for p, n in probes.items() if p not in ignored]


def _halt(item: dict[str, Any]) -> None:
    """Stop one server's process group and remove what it left untracked in its tree."""
    pid = int(item.get("pid") or 0)
    _SPAWNED.pop(pid, None)
    if pid and _alive(pid):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGTERM)
        end = time.monotonic() + 5
        while _alive(pid) and time.monotonic() < end:
            time.sleep(0.1)
            with contextlib.suppress(ChildProcessError, OSError):
                os.waitpid(pid, os.WNOHANG)  # reap our own child so it stops being "alive"
        if _alive(pid):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pid, signal.SIGKILL)
    if item.get("checkout"):  # the deliveries together: the whole checkout goes
        _git(Path(item["repo"]), "worktree", "remove", "--force", item["checkout"])
        _git(Path(item["repo"]), "worktree", "prune")
        return
    root = Path(item.get("root") or "")
    if not item.get("root") or not root.is_dir():
        return
    for rel in sorted(untracked(root) - set(item.get("untracked") or [])):
        path = root / rel
        with contextlib.suppress(OSError):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
        log.info("removed %s left by a test server in %s", rel, root)


def _stop_spawned() -> None:
    for pid, registry in list(_SPAWNED.items()):
        try:
            data = json.loads(registry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        mine = [t for t, item in data.items() if int(item.get("pid") or 0) == pid]
        for target in mine:
            _halt(data.pop(target))
        if not mine:
            _halt({"pid": pid})
        with contextlib.suppress(OSError):
            registry.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _story(target: str) -> str | None:
    return None if target in (MAIN, TOGETHER) else target


def _shown(item: dict[str, Any]) -> dict[str, Any]:
    return {k: item[k] for k in ("url", "until", "stories", "left_out") if k in item}


def testable(state: StoryState) -> bool:
    return state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason in TESTABLE


class Previews:
    """One factory's test servers. Cheap to build; the registry lives in a file."""

    def __init__(self, ctx: EngineContext):
        self.ctx = ctx

    # --------------------------------------------------------------- registry
    @property
    def dir(self) -> Path:
        return self.ctx.factory.paths.logs / "previews"  # ignored by git (`GITIGNORE_LINES`)

    @property
    def _registry(self) -> Path:
        return self.dir / "registry.json"

    @property
    def _busy(self) -> Path:
        return self.dir / "main.busy"

    def load(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self._registry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self._registry.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self._registry)

    def busy(self) -> bool:
        """The Deployer or the Publisher is writing to the main checkout. A marker whose owner
        died is stale."""
        try:
            pid = int(json.loads(self._busy.read_text(encoding="utf-8")).get("pid", 0))
        except (OSError, ValueError, AttributeError):
            return False
        if pid and _alive(pid):
            return True
        self._busy.unlink(missing_ok=True)
        return False

    @contextlib.contextmanager
    def main_busy(self, why: str) -> Iterator[None]:
        """Around a write to the main checkout: its server stops and cannot start until the
        write is done."""
        self.dir.mkdir(parents=True, exist_ok=True)
        self._busy.write_text(json.dumps({"pid": os.getpid(), "why": why, "at": _iso(_now())}))
        try:
            self.stop(MAIN)
            yield
        finally:
            self._busy.unlink(missing_ok=True)

    # ------------------------------------------------------------------ view
    def overview(self) -> dict[str, Any]:
        """What the panel's Testar menu shows."""
        self.expire()
        running = self.load()
        local: dict[str, Any] = {"running": False, "url": "", "until": "", "reason": ""}
        if MAIN in running:
            local.update(running=True, url=running[MAIN]["url"], until=running[MAIN]["until"])
        elif self.busy():
            local["reason"] = BUSY
        stories = []
        for state in self._waiting():
            item = running.get(state.story_id) or {}
            stories.append(
                {
                    "id": state.story_id,
                    "title": state.title,
                    "running": bool(item),
                    "url": item.get("url", ""),
                    "until": item.get("until", ""),
                }
            )
        from loompa.publishing import Publisher

        pub = Publisher(self.ctx)
        staged = pub.current("staging") if pub.active else None
        both = running.get(TOGETHER) or {}
        return {
            "interface": self._interface(),
            "local": local,
            "staging": {"url": (staged or {}).get("url", ""), "active": pub.active},
            "stories": stories,
            "together": {
                "available": len(stories) >= 2,
                "running": bool(both),
                "url": both.get("url", ""),
                "until": both.get("until", ""),
                "stories": both.get("stories", []),
                "left_out": both.get("left_out", []),
                # a delivery arrived since: opening again rebuilds it with the new one
                "stale": bool(both)
                and set(both.get("stories", [])) | set(both.get("left_out", []))
                != {s["id"] for s in stories},
            },
        }

    def _interface(self) -> str:
        """What the main version declares: `web`, `none`, or `missing` (no contract yet)."""
        try:
            run = resolve(self.ctx.root, self.ctx.config.quality.smoke_command)
        except ContractError:
            return "missing"
        return "missing" if run is None else run.interface

    def _waiting(self) -> list[StoryState]:
        """The deliveries waiting for the founder, with their tree on disk."""
        out = []
        for row in self.ctx.store.list_stories(self.ctx.slug, stage=Stage.AWAITING_FOUNDER.value):
            state = StoryState.from_row(row)
            if testable(state) and state.worktree and state.branch:
                out.append(state)
        return out

    def _combine(self) -> tuple[Path, list[str], list[str]]:
        from loompa.agents.deployer import DeployerAgent

        waiting = self._waiting()
        if len(waiting) < 2:
            raise PreviewError(FEW)
        path = self.ctx.worktrees.dir / f"_preview-{TOGETHER}"
        merged, left_out = DeployerAgent(self.ctx).combine_for_preview(
            path, {s.story_id: s.branch for s in waiting}
        )
        if len(merged) < 2:
            self.ctx.worktrees.drop_checkout(path)
            raise PreviewError(CONFLICT)
        return path, merged, left_out

    # ----------------------------------------------------------------- start
    def _target(self, target: str) -> Path:
        if target == MAIN:
            if self.busy():
                raise PreviewError(BUSY)
            return self.ctx.root
        row = self.ctx.store.get_story(target)
        if row is None:
            raise KeyError(target)
        state = StoryState.from_row(row)
        if not testable(state):
            raise PreviewError(NOT_TESTABLE)
        path = Path(state.worktree) if state.worktree else None
        if path is None or not path.is_dir():
            raise PreviewError(GONE)
        return path

    async def start(self, target: str) -> dict[str, Any]:
        """Start (or renew) the test server of `target`: `main`, a story id or `together`.
        Returns `{url, until}` (plus `stories` and `left_out` for `together`); raises
        `PreviewError` with the founder's sentence."""
        self.expire()
        running = self.load()
        if target == TOGETHER and running.get(TOGETHER) and self.overview()["together"]["stale"]:
            self.stop(TOGETHER)  # the set of deliveries changed: rebuild it
            running = self.load()
        if item := running.get(target):
            if target != TOGETHER:
                self._target(target)  # still allowed (a story may have moved on meanwhile)
            item["until"] = _iso(_now() + TTL)
            self._save(running)
            return _shown(item)
        extra: dict[str, Any] = {}
        if target == TOGETHER:
            root, merged, left_out = self._combine()
            extra = {
                "checkout": str(root),
                "repo": str(self.ctx.root),
                "stories": merged,
                "left_out": left_out,
            }
        else:
            root = self._target(target)
        try:
            run = await self._ready_to_run(root, throwaway=bool(extra))
        except PreviewError:
            if extra:
                self.ctx.worktrees.drop_checkout(root)
            raise
        self._make_room(running)
        port = _free_port()
        url = f"http://127.0.0.1:{port}/"
        argv = run.start_argv(port)
        command = " ".join(argv)
        from loompa import product_env as penv
        from loompa.product_env import product_env

        penv.ask(self.ctx, root)  # the product names keys of its own (27.3.3)

        self.dir.mkdir(parents=True, exist_ok=True)
        logfile = self.dir / f"{target.lower()}.log"
        before = untracked(root)
        with logfile.open("wb") as out:
            proc = subprocess.Popen(  # noqa: S603 - the product's own start command
                argv,
                cwd=root,
                env={**os.environ, **product_env(root).values, "PORT": str(port)},
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,  # the whole group goes down with it (npm starts node)
            )
        item = {
            "pid": proc.pid,
            "root": str(root),
            "url": url,
            "command": command,
            "started": _iso(_now()),
            "until": _iso(_now() + TTL),
            "untracked": sorted(before),
            **extra,
        }
        running = self.load()
        running[target] = item
        self._save(running)
        _SPAWNED[proc.pid] = self._registry
        if not _AT_EXIT:
            atexit.register(_stop_spawned)
            _AT_EXIT.append(True)
        if not await self._answers(url + run.ready.lstrip("/"), proc):
            tail = logfile.read_text(encoding="utf-8", errors="replace")[-600:]
            self.stop(target)
            self._finding("did_not_start", f"`{command}` did not serve {url}: {tail.strip()}")
            raise PreviewError(DID_NOT_START)
        self.ctx.emit("preview.started", story_id=_story(target), url=url)
        return _shown(item)

    async def _ready_to_run(self, root: Path, *, throwaway: bool) -> RunContract:
        """The tree's run contract with its dependencies installed, or `PreviewError` with the
        founder's sentence (and a finding for the Product Owner when something must be fixed)."""
        try:
            run = resolve(root, self.ctx.config.quality.smoke_command)
        except ContractError as exc:
            self._finding("no_command", str(exc))
            raise PreviewError(NO_COMMAND) from None
        if run is None:
            self._finding("no_command", "")
            raise PreviewError(NO_COMMAND)
        if not run.opens:
            raise PreviewError(NO_SCREEN)  # declared: nothing to open, nothing to fix
        if not throwaway and (loose := not_ignored(root)):  # a throw-away checkout never commits
            self._finding("not_ignored", ", ".join(loose))
            raise PreviewError(NOT_IGNORED)
        if failed := await install_deps(root, run):
            self._finding("did_not_start", failed)
            raise PreviewError(DID_NOT_START)
        return run

    async def _answers(self, url: str, proc: subprocess.Popen[bytes]) -> bool:
        end = time.monotonic() + START_TIMEOUT_S
        async with httpx.AsyncClient(timeout=5) as client:
            while time.monotonic() < end and proc.poll() is None:
                with contextlib.suppress(httpx.HTTPError):
                    if (await client.get(url)).status_code == 200:
                        return True
                await asyncio.sleep(0.3)
        return False

    def _make_room(self, running: dict[str, dict[str, Any]]) -> None:
        if len(running) < MAX_SERVERS:
            return
        stories = sorted((k for k in running if k != MAIN), key=lambda k: running[k]["started"])
        for target in stories[: len(running) - MAX_SERVERS + 1]:
            self.stop(target)

    # ------------------------------------------------------------------ stop
    def stop(self, target: str) -> bool:
        """Stop `target`'s server and remove what it left untracked in the tree."""
        running = self.load()
        item = running.pop(target, None)
        if item is None:
            return False
        self._save(running)
        _halt(item)
        self.ctx.emit("preview.stopped", story_id=_story(target))
        return True

    def stop_all(self) -> None:
        for target in list(self.load()):
            self.stop(target)

    def expire(self) -> None:
        """Servers past their time, and entries whose process is gone."""
        now = _now()
        for target, item in self.load().items():
            if _parse(item.get("until", "")) <= now or not _alive(int(item.get("pid") or 0)):
                self.stop(target)

    # -------------------------------------------------------------- findings
    def _finding(self, kind: str, evidence: str) -> None:
        """A note in the founder's inbox that offers the fix; the card exists only if he asks
        (the founder, 12/10: a click on Testar filed S-114 with nobody asked, from a false
        premise). Once per kind while the note waits or the card it became is open."""
        filed = self._kv(FINDINGS_KV)
        if (sid := filed.get(kind)) and (row := self.ctx.store.get_story(sid)):
            if row.get("stage") not in (Stage.DONE.value, Stage.CANCELLED.value):
                return
        if any(
            m.technical_ref == REF + kind
            for m in self.ctx.store.list_messages(self.ctx.slug, "pending")
        ):
            return
        evidence_by_kind = self._kv(EVIDENCE_KV)
        evidence_by_kind[kind] = evidence[-1500:]
        self.ctx.store.set(EVIDENCE_KV, json.dumps(evidence_by_kind))
        why, fix = NOTE_TEXT[kind]
        self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.DECISION,
                sender="Inspector Loompa",
                title="O teste local não abriu",
                context=(
                    f"{why}\n\nSe você pedir a correção:\n"
                    "• o Product Owner avalia e põe um card no backlog\n"
                    f"• {fix}\n"
                    "• ele entra numa próxima sprint, como qualquer card"
                ),
                impact="Nada muda até você decidir. O resto da fábrica segue normalmente.",
                options=[
                    Option(key="fix", label="Pedir correção ao Product Owner", recommended=True),
                    Option(key="leave", label="Deixar como está"),
                ],
                allow_free_text=False,
                technical_ref=REF + kind,
            )
        )
        self.ctx.emit("preview.noted", kind=kind)

    def on_answer(self, msg: FounderMessage, answer: FounderAnswer) -> Any:
        """The founder's answer to the note: "fix" files the card through the Product Owner's
        triage, beside the reply; anything else leaves it."""
        ref = msg.technical_ref or ""
        if not ref.startswith(REF) or answer.option_key != "fix":
            return None
        kind = ref.removeprefix(REF)
        if kind not in NOTE_TEXT:
            return None
        return self._to_backlog(kind, self._kv(EVIDENCE_KV).get(kind, ""))

    def _kv(self, key: str) -> dict[str, Any]:
        try:
            data = json.loads(self.ctx.store.get(key) or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    async def _to_backlog(self, kind: str, evidence: str) -> None:
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.backlog import TRIAGE_KEY, Triage

        title, detail = FINDING_TEXT[kind]
        po = ProductOwnerAgent(self.ctx)
        holder = StoryState(story_id="PREVIEW", title="Teste local pelo painel")
        try:
            verdicts = (
                {}
                if self.ctx.dry_run
                else await po.triage_findings(
                    holder,
                    [{"key": "F1", "label": "Teste local", "title": title, "detail": detail}],
                )
            )
            v = verdicts.get("F1") or Triage(reviewed=bool(verdicts))
            if v.process_only:
                return
            story_id = (
                v.duplicate_of
                or po.add_item(
                    v.title or title,
                    (v.description or detail)
                    + "\n\nPedido pelo fundador depois que o botão Testar não abriu o produto."
                    + (f"\n\nSinal técnico:\n{evidence}" if evidence else ""),
                    priority=200,
                    origin="preview",
                    kind=v.kind or "bugfix",
                    extra={TRIAGE_KEY: v.record(original=title, rewritten=bool(v.title))},
                    after=v.after,
                    judged=v.reviewed,
                ).story_id
            )
        except Exception:  # noqa: BLE001 - the founder already has the sentence; log the rest
            log.exception("could not file the preview finding %s", kind)
            return
        try:
            filed = json.loads(self.ctx.store.get(FINDINGS_KV) or "{}")
        except ValueError:
            filed = {}
        filed[kind] = story_id
        self.ctx.store.set(FINDINGS_KV, json.dumps(filed))
        self.ctx.emit("preview.finding", story_id=story_id, kind=kind)


# the inbox note: why it did not open, and what the fix would be
NOTE_TEXT = {
    "no_command": (
        "O produto ainda não diz como roda no computador, então não há como abri-lo para teste.",
        "o Developer escreve o arquivo que diz como instalar e iniciar o produto",
    ),
    "not_ignored": (
        "Abrir o produto agora criaria pastas que entrariam na próxima entrega.",
        "o Developer marca essas pastas para ficarem fora das entregas",
    ),
    "did_not_start": (
        "O produto foi iniciado, mas não respondeu a tempo.",
        "o Developer descobre por quê e corrige",
    ),
}
# the card the founder asks for (pt-BR: backlog cards are the founder's)
FINDING_TEXT = {
    "no_command": (
        "Deixar o produto abrível localmente",
        "O fundador quer testar o produto no próprio computador, mas o produto não declara como "
        f"roda. Escrever o {CONTRACT} na raiz (como instalar e iniciar, ou que não tem tela), o "
        "mesmo que o Inspetor usa para abrir o produto.",
    ),
    "not_ignored": (
        "Ignorar no git as pastas geradas ao rodar o produto",
        "Abrir o produto para teste criaria pastas que entrariam no próximo commit. Acrescentar "
        "essas pastas ao .gitignore.",
    ),
    "did_not_start": (
        "O produto não abre localmente",
        "O comando de iniciar o produto não respondeu na porta indicada quando o fundador "
        "tentou testar. Descobrir por quê e corrigir.",
    ),
}


def on_story_saved(ctx: EngineContext, state: StoryState) -> None:
    """`save_state`'s hook: a story that left the founder's decision loses its test server
    before anything else touches its worktree."""
    previews = Previews(ctx)
    if testable(state) or not previews._registry.is_file():  # the common case: no server at all
        return
    running = previews.load()
    if state.story_id in running:
        previews.stop(state.story_id)
    both = running.get(TOGETHER) or {}
    if state.story_id in both.get("stories", []):
        previews.stop(TOGETHER)  # what the founder tests together no longer holds
