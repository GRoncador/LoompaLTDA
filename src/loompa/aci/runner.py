"""Bounded subprocess execution for Tier 3 tooling (tests, linters, formatters)."""

from __future__ import annotations

import asyncio
import os
import shlex
import shutil
import signal
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CommandResult:
    command: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_ms: int = 0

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


async def _streamed(
    proc: asyncio.subprocess.Process, on_output: Callable[[str], None]
) -> tuple[bytes, bytes]:
    """`communicate()`, telling each piece of output as it comes. A listener that fails is
    dropped: the run never depends on who watches it."""
    chunks: dict[str, list[bytes]] = {"out": [], "err": []}
    alive = [True]

    async def pump(stream: asyncio.StreamReader | None, key: str) -> None:
        if stream is None:
            return
        while piece := await stream.read(4096):
            chunks[key].append(piece)
            if alive[0]:
                try:
                    on_output(piece.decode("utf-8", "replace"))
                except Exception:  # noqa: BLE001
                    alive[0] = False

    await asyncio.gather(pump(proc.stdout, "out"), pump(proc.stderr, "err"))
    await proc.wait()
    return b"".join(chunks["out"]), b"".join(chunks["err"])


def _kill(proc: asyncio.subprocess.Process) -> None:
    """The command and everything it started."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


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
) -> CommandResult:
    """Run `command` in `cwd`. `on_output` hears the output as it arrives (stdout and stderr
    together), for the panel's live terminal (27/10); the result holds all of it either way."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    _forget_bytecode(cwd)
    merged_env = {
        **{k: v for k, v in os.environ.items() if k not in FORCES_COLOR},
        "CI": "1",
        "NO_COLOR": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONPYCACHEPREFIX": str(PYC_CACHE),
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
    try:
        if on_output is None:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        else:
            out, err = await asyncio.wait_for(_streamed(proc, on_output), timeout=timeout)
        timed_out = False
    except TimeoutError:
        _kill(proc)
        out, err = await proc.communicate()
        timed_out = True
    except asyncio.CancelledError:
        # the story was cancelled mid-run (the stall watchdog, Ctrl-C): nothing may keep running
        _kill(proc)
        raise
    duration = int((loop.time() - start) * 1000)
    return CommandResult(
        command=command,
        returncode=proc.returncode if proc.returncode is not None else -1,
        stdout=out.decode("utf-8", "replace")[-max_output:],
        stderr=err.decode("utf-8", "replace")[-max_output:],
        timed_out=timed_out,
        duration_ms=duration,
    )
