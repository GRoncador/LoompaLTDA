"""Bounded subprocess execution for Tier 3 tooling (tests, linters, formatters)."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shlex
import shutil
import signal
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class CommandResult:
    command: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_ms: int = 0
    idle: bool = False  # ended because nothing came out for `idle_timeout` seconds
    # the command ended but something it started kept running and holding the output open (a
    # server or a browser a test did not close); it was ended so the run could finish
    leftover: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    @property
    def output(self) -> str:
        return (self.stdout + ("\n" + self.stderr if self.stderr else "")).strip()


# Their mere presence turns colour ON in Rich (Typer's help), ruff and others, whatever the
# value: `FORCE_COLOR=0` here put ANSI codes in every help text a factory's tests read (`contas`
# S-030 failed on them). Output is captured, so NO_COLOR alone says what is meant.
FORCES_COLOR = ("FORCE_COLOR", "CLICOLOR_FORCE", "PY_COLORS")


# Bytecode goes to one cache outside the repository, so nothing lands in the worktree. Libraries
# stay compiled across runs; the folder's own files are compiled afresh each time: pytest's
# assertion-rewrite cache is keyed by (size, mtime in seconds), so a same-length fix written within
# the same second would run stale bytecode. A new cache per run did that too, but recompiled pytest
# and every library on each call (~0.6s of every run).
PYC_CACHE = Path(tempfile.gettempdir()) / f"loompa-pyc-{os.getuid()}"
# a factory's own environment inside the folder does not change between two runs
_KEEP_COMPILED = {".venv", "venv", "node_modules"}


def _forget_bytecode(cwd: Path) -> None:
    """Drop the cached bytecode of the files under `cwd` (as given and resolved: macOS reaches
    /tmp as /private/tmp, and the cache mirrors whichever path Python imported from)."""
    for root in {cwd.absolute(), cwd.resolve()}:
        mirror = PYC_CACHE / root.relative_to(root.anchor)
        if not mirror.is_dir():
            continue
        for child in mirror.iterdir():
            if child.name not in _KEEP_COMPILED:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)


LEFTOVER_GRACE_S = 2.0  # after the command ended, the rest of its output arrives within this


class _Silent(Exception):
    """Nothing came out of the run for its idle timeout."""


async def _streamed(
    proc: asyncio.subprocess.Process,
    on_output: Callable[[str], None] | None,
    chunks: dict[str, list[bytes]],
    idle_timeout: float | None = None,
    flags: dict[str, bool] | None = None,
) -> tuple[bytes, bytes]:
    """`communicate()`, telling each piece of output as it comes and filling `chunks` (the
    caller keeps them when the run is ended). A listener that fails is dropped: the run never
    depends on who watches it. With `idle_timeout`, raises `_Silent` after that long silent."""
    loop = asyncio.get_running_loop()
    alive = [on_output is not None]
    last = [loop.time()]

    async def pump(stream: asyncio.StreamReader | None, key: str) -> None:
        if stream is None:
            return
        while piece := await stream.read(4096):
            chunks[key].append(piece)
            last[0] = loop.time()
            if alive[0] and on_output is not None:
                try:
                    on_output(piece.decode("utf-8", "replace"))
                except Exception:  # noqa: BLE001
                    alive[0] = False

    work = asyncio.ensure_future(
        asyncio.gather(pump(proc.stdout, "out"), pump(proc.stderr, "err"))
    )
    # a pump cancelled with a leftover process holding the output ends in CancelledError, which
    # filled the panel's log with "exception was never retrieved" (SP-032): read it here
    work.add_done_callback(lambda f: f.cancelled() or f.exception())
    try:
        while not work.done():
            done, _ = await asyncio.wait({work}, timeout=1)
            if done:
                break
            # `proc.wait()` resolves only once the output closes; the exit code is set at once
            if proc.returncode is not None:
                # the command is over: what it still had to say comes within a moment; past
                # that, whatever holds the output open was left behind by it, and goes
                done, _ = await asyncio.wait({work}, timeout=LEFTOVER_GRACE_S)
                if not done:
                    if flags is not None:
                        flags["leftover"] = True
                    _kill(proc)
                    await asyncio.wait({work}, timeout=LEFTOVER_GRACE_S)
                break
            if idle_timeout and loop.time() - last[0] > idle_timeout:
                raise _Silent
        if work.done():
            await work
    finally:
        if not work.done():
            work.cancel()
    await _reap(proc)
    return b"".join(chunks["out"]), b"".join(chunks["err"])


async def _reap(proc: asyncio.subprocess.Process) -> None:
    """Wait for the command's end, bounded: a process outside its group that still holds the
    output would make `wait()` last forever."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(proc.wait(), timeout=LEFTOVER_GRACE_S * 2)


def _kill(proc: asyncio.subprocess.Process) -> None:
    """The command and everything it started."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


async def _chain(tokens: list[str], cwd: Path, *, timeout: int, **kw: Any) -> CommandResult:
    """`a && b`: no shell runs a command, so a chain is run part by part, stopping at the first
    that fails (plan 27.3.7: a monorepo's packages; `detect_test_command` already chained
    pytest and npm, and the `&&` went to pytest as an argument). The time limit is the whole
    chain's."""
    parts: list[list[str]] = [[]]
    for tok in tokens:
        if tok == "&&":
            parts.append([])
        else:
            parts[-1].append(tok)
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    outs: list[str] = []
    errs: list[str] = []
    last: CommandResult | None = None
    total = 0
    for argv in (p for p in parts if p):
        left = max(1, int(end - loop.time()))
        last = await run_command(shlex.join(argv), cwd, timeout=left, **kw)
        outs.append(last.stdout)
        errs.append(last.stderr)
        total += last.duration_ms
        if not last.ok:
            break
    command = " && ".join(shlex.join(p) for p in parts if p)
    if last is None:
        return CommandResult(command=command, returncode=0, stdout="", stderr="")
    return CommandResult(
        command=command,
        returncode=last.returncode,
        stdout="".join(outs),
        stderr="".join(errs),
        timed_out=last.timed_out,
        duration_ms=total,
        idle=last.idle,
        leftover=last.leftover,
    )


def _masked(text: str, product: dict[str, str]) -> str:
    if not product:
        return text
    from loompa.product_env import redact

    return redact(text, product)


async def run_command(
    command: str,
    cwd: Path,
    *,
    timeout: int = 600,
    # every reader cuts what it shows; the summarizers need the whole thing. At 200 KB the tail
    # of a 424 KB TAP run kept the counts and lost every failing test's name (tamagotchi SB-004,
    # 16/10). The cap is only a guard against a runaway log
    max_output: int = 20_000_000,
    env: dict[str, str] | None = None,
    on_output: Callable[[str], None] | None = None,
    idle_timeout: float | None = None,
) -> CommandResult:
    """Run `command` in `cwd`. `on_output` hears the output as it arrives (stdout and stderr
    together), for the panel's live terminal (27/10); the result holds all of it either way.
    `idle_timeout`: end it when nothing comes out for that long (a hung run, SP-031: suites
    that sat silent until the 900 s limit). A run ended either way keeps what it wrote."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = []
    if "&&" in tokens:
        return await _chain(
            tokens, cwd, timeout=timeout, max_output=max_output, env=env,
            on_output=on_output, idle_timeout=idle_timeout,
        )  # fmt: skip
    loop = asyncio.get_running_loop()
    start = loop.time()
    _forget_bytecode(cwd)
    # the product's own variables (plan 27.3.3): never for git, which reads none of them
    product: dict[str, str] = {}
    if not command.lstrip().startswith("git "):
        from loompa.product_env import product_env

        product = product_env(Path(cwd)).values
    if product and on_output is not None:
        from loompa.product_env import redact

        heard = on_output
        on_output = lambda piece: heard(redact(piece, product))  # noqa: E731
    merged_env = {
        **{k: v for k, v in os.environ.items() if k not in FORCES_COLOR},
        "CI": "1",
        "NO_COLOR": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONPYCACHEPREFIX": str(PYC_CACHE),
        **product,
        **(env or {}),
    }
    if (
        Path(merged_env.get("VIRTUAL_ENV") or "/nonexistent").resolve()
        == Path(sys.prefix).resolve()
    ):
        # Loompa's own virtualenv is not the factory's: `uv run` warned about it on every
        # command and the warning ended up in what agents read
        merged_env.pop("VIRTUAL_ENV", None)
    try:
        proc = await asyncio.create_subprocess_exec(
            *shlex.split(command),
            cwd=str(cwd),
            stdin=asyncio.subprocess.DEVNULL,  # nothing a check runs may wait for input
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=merged_env,
            # its own process group: `uv run pytest` is uv plus the python it starts, and killing
            # only uv left the tests running and holding the pipes open
            start_new_session=True,
        )
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        return CommandResult(
            command=command,
            returncode=127,
            stdout="",
            stderr=f"could not run `{command}`: {exc}",
        )
    # always read as it comes, never `communicate()`: that waits for the output to close, and a
    # process a test started and left running keeps it open after the command itself ended
    # (SP-031: suites done in 64 s sat until the 900 s limit, and one stuck for 44 minutes)
    got: dict[str, list[bytes]] = {"out": [], "err": []}
    idle = False
    flags = {"leftover": False}
    try:
        out, err = await asyncio.wait_for(
            _streamed(proc, on_output, got, idle_timeout, flags), timeout=timeout
        )
        timed_out = False
    except _Silent:
        _kill(proc)
        await _reap(proc)
        out, err = b"".join(got["out"]), b"".join(got["err"])
        timed_out = idle = True
    except TimeoutError:
        _kill(proc)
        await _reap(proc)
        out, err = b"".join(got["out"]), b"".join(got["err"])
        timed_out = True
    except asyncio.CancelledError:
        # the story was cancelled mid-run (the stall watchdog, Ctrl-C): nothing may keep running
        _kill(proc)
        raise
    duration = int((loop.time() - start) * 1000)
    return CommandResult(
        command=command,
        returncode=proc.returncode if proc.returncode is not None else -1,
        stdout=_masked(out.decode("utf-8", "replace"), product)[-max_output:],
        stderr=_masked(err.decode("utf-8", "replace"), product)[-max_output:],
        timed_out=timed_out,
        duration_ms=duration,
        idle=idle,
        leftover=flags["leftover"],
    )
