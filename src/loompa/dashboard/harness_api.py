"""The panel's side of the harness (ADR-0096 §5): what Loompa's MCP server and the session's
hooks call. Everything goes through here, in the panel's process, so every step reaches the
dashboard's live feed (`ctx.emit`), not only the database."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from loompa.harness import JobBoard, check
from loompa.harness.jobs import LONG_POLL_S, Sessions
from loompa.llm.providers import extract_json


class NextBody(BaseModel):
    wait_s: float = Field(0, ge=0, le=LONG_POLL_S)
    session: str = ""  # the MCP server's id for its harness session
    cwd: str = ""  # the folder the session was opened in


class HelloBody(BaseModel):
    session: str
    cwd: str = ""


class FinishBody(BaseModel):
    answer: Any
    usage: dict[str, Any] = Field(default_factory=dict)


class FailBody(BaseModel):
    error: str = Field(..., min_length=1, max_length=2000)


class ProgressBody(BaseModel):
    note: str = Field(..., min_length=1, max_length=300)


class HookBody(BaseModel):
    event: str  # PreToolUse | PostToolUse, as the harness names them
    payload: dict[str, Any] = Field(default_factory=dict)


def _answer(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        data = extract_json(str(raw))
    except ValueError:
        raise HTTPException(400, "the answer is not one JSON object") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "the answer is not one JSON object")
    return data


def _path_of(tool_input: dict[str, Any]) -> str:
    return str(
        tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path") or ""
    )


def harness_on(ctx: Any) -> bool:
    return bool(ctx.config.harness.enabled or ctx.config.worker.backend == "harness")


def _same_folder(a: str, b: str) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def session_warnings(ctx: Any, session: str, cwd: str) -> list[str]:
    """What a harness session should hear about itself (English: its model reads it)."""
    out = []
    if not harness_on(ctx):
        out.append(
            "The harness is off in this factory: no job will come to this session. The founder "
            "turns it on in the factory's settings (harness.enabled, harness.roles, "
            "worker.backend: harness)."
        )
    if cwd and not _same_folder(cwd, ctx.root):
        out.append(
            f"This session is open in {cwd}, not in the factory's folder {ctx.root}. Tell the "
            "founder to close it and open it there with the command `loompa harness setup` shows: "
            "the folder's own instructions and settings would mix with the factory's."
        )
    others = [s for s in Sessions(ctx.store).open() if s["id"] != session]
    if others:
        out.append(
            f"{len(others)} other harness session(s) are open for this factory. Each job goes to "
            "one session only, but every open session spends the plan's quota and a correction "
            "cannot reach a subagent of another session. Tell the founder to keep one."
        )
    return out


def harness_queue(ctx: Any) -> dict[str, Any] | None:
    """The harness for the panel's header (pt-BR notes: the founder reads them): on or off, the
    sessions open, the queue, and what is not right (no session while work waits, two sessions,
    a session in another folder, a session while the harness is off)."""
    jobs = JobBoard(ctx.store).all(status=("queued", "claimed"))
    sessions = Sessions(ctx.store).open()
    on = harness_on(ctx)
    if not on and not sessions and not jobs:
        return None
    waiting = [j for j in jobs if j.status == "queued"]
    notes = []
    if on and waiting and not sessions:
        notes.append(
            "há trabalho esperando e nenhuma sessão do harness aberta: abra a sessão do Claude "
            "Code com o comando de `loompa harness setup` e digite /mcp__loompa__run"
        )
    if len(sessions) > 1:
        notes.append(
            f"{len(sessions)} sessões do harness abertas: cada trabalho vai para uma só, mas todas "
            "gastam a cota do plano; feche as que sobram"
        )
    if any(s.get("cwd") and not _same_folder(s["cwd"], ctx.root) for s in sessions):
        notes.append("uma sessão do harness foi aberta fora da pasta da fábrica: feche e abra na pasta certa")
    if not on and sessions:
        notes.append("há uma sessão do harness aberta, mas o harness está desligado nesta fábrica")
    return {
        "on": on,
        "sessions": len(sessions),
        "queued": len(waiting),
        "working": len(jobs) - len(waiting),
        "oldest": min((j.created_at for j in waiting), default=""),
        "notes": notes,
    }


def _cd_of(tool_input: dict[str, Any]) -> str:
    """The folder a shell command starts with (`cd <folder> && ...`), to find its job."""
    command = str(tool_input.get("command") or "").lstrip()
    if not command.startswith("cd "):
        return ""
    return command[3:].split("&&", 1)[0].split(";", 1)[0].strip().strip("'\"")


def register(app: FastAPI, hub: Any) -> None:
    @app.post("/api/factories/{slug}/harness/next")
    async def harness_next(slug: str, body: NextBody) -> dict[str, Any]:
        """The oldest waiting job, claimed for the caller; `{"job": null}` when none waits."""
        ctx = hub.get(slug).ctx
        board = JobBoard(ctx.store)
        Sessions(ctx.store).seen(body.session, cwd=body.cwd)
        warnings = session_warnings(ctx, body.session, body.cwd)
        waited = 0.0
        while True:
            job = board.claim_next(body.session) if harness_on(ctx) else None
            if job is not None or waited >= body.wait_s:
                break
            await asyncio.sleep(1.0)
            waited += 1.0
        if job is None:
            return {"job": None, "warnings": warnings}
        ctx.emit("harness.claimed", story_id=job.story_id or None, agent=job.agent, job=job.id)
        # the brief goes to a file the session's subagent reads: through the dispatching
        # session's context, every working session's 20-60k tokens would fill it in a sprint
        folder = Path(ctx.root) / ".loompa" / "harness" / "jobs"
        folder.mkdir(parents=True, exist_ok=True)
        brief_file = folder / f"{job.id}.md"
        goes_on = board.agent_of(job.thread, body.session)
        brief_file.write_text(job.brief_more if goes_on and job.brief_more else job.brief, encoding="utf-8")
        return {
            "job": job.public()
            | {
                "brief_file": str(brief_file),
                "continue_agent": board.agent_of(job.thread, body.session),
            },
            "warnings": warnings,
        }

    @app.post("/api/factories/{slug}/harness/setup")
    def harness_setup(slug: str) -> dict[str, Any]:
        """The session's files under `.loompa/harness/` and the command that opens it, for the
        harness page (the founder runs it in his terminal: Loompa never starts the harness)."""
        import shutil

        from loompa.harness import setup
        from loompa.harness.plans import plan

        ctx = hub.get(slug).ctx
        chosen = plan(ctx.config.harness.plan)
        folder, command = setup.write(Path(ctx.root), ctx.slug)
        return {
            "folder": str(folder),
            "command": command,
            "installed": bool(chosen.binary and shutil.which(chosen.binary)),
            "binary": chosen.binary,
            "slash": "/mcp__loompa__run",
        }

    @app.post("/api/factories/{slug}/harness/hello")
    def harness_hello(slug: str, body: HelloBody) -> dict[str, Any]:
        """A harness session saying it is alive (its MCP server, its wait): what it should know."""
        ctx = hub.get(slug).ctx
        Sessions(ctx.store).seen(body.session, cwd=body.cwd)
        return {"warnings": session_warnings(ctx, body.session, body.cwd), "on": harness_on(ctx)}

    @app.get("/api/factories/{slug}/harness/jobs")
    def harness_jobs(slug: str, session: str = "") -> dict[str, Any]:
        """The open jobs (the background wait reads them; it also says its session is alive)."""
        ctx = hub.get(slug).ctx
        Sessions(ctx.store).seen(session)
        board = JobBoard(ctx.store)
        jobs = board.all(status=("queued", "claimed")) if harness_on(ctx) else []
        stop = [
            {"job_id": j.id, "agent_id": j.agent_id, "why": j.error} for j in board.cancelled_for(session)
        ]
        return {"jobs": [j.public() | {"brief": ""} for j in jobs], "cancelled": stop}

    @app.post("/api/factories/{slug}/harness/jobs/{job_id}/finish")
    def harness_finish(slug: str, job_id: str, body: FinishBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        job = JobBoard(ctx.store).finish(job_id, _answer(body.answer), body.usage)
        if job is None:
            raise HTTPException(409, "this job is not open: it ended or was given back")
        ctx.emit("harness.done", story_id=job.story_id or None, agent=job.agent, job=job.id)
        return {"ok": True}

    @app.post("/api/factories/{slug}/harness/jobs/{job_id}/fail")
    def harness_fail(slug: str, job_id: str, body: FailBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        job = JobBoard(ctx.store).fail(job_id, body.error)
        if job is None:
            raise HTTPException(409, "this job is not open: it ended or was given back")
        ctx.emit("harness.failed", story_id=job.story_id or None, agent=job.agent, job=job.id)
        return {"ok": True}

    @app.post("/api/factories/{slug}/harness/jobs/{job_id}/agent")
    def harness_agent(slug: str, job_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """The subagent the dispatching session started for a job."""
        job = JobBoard(hub.get(slug).ctx.store).remember(job_id, str(body.get("agent_id") or ""))
        if job is None:
            raise HTTPException(404, "no such job, or no agent id")
        return {"ok": True}

    @app.post("/api/factories/{slug}/harness/jobs/{job_id}/tool")
    async def harness_tool(slug: str, job_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """One of the role's own Loompa tools, run in the factory under the role's profile
        (ADR-0009): memory, cut documents, the analyst, the web, the filtered test run."""
        from loompa.harness.bridge import NATIVE_TOOLS, TOOLBOXES

        name = str(body.get("name") or "")
        args = body.get("arguments") if isinstance(body.get("arguments"), dict) else {}
        if name in NATIVE_TOOLS:
            return {"ok": False, "output": f"`{name}`: use your own file tools for this"}
        toolbox = TOOLBOXES.get(job_id)
        if toolbox is None:
            return {
                "ok": False,
                "output": "this job's Loompa tools are not here: the job ended, or the engine runs "
                "in another process than the panel",
            }
        res = await toolbox.call(name, args)
        ctx = hub.get(slug).ctx
        job = JobBoard(ctx.store).get(job_id)
        if job is not None:
            ctx.emit("tool.call", story_id=job.story_id or None, agent=job.agent, tool=name,
                     ok=res.ok, harness=True)  # fmt: skip
        return {"ok": res.ok, "output": res.output}

    @app.post("/api/factories/{slug}/harness/jobs/{job_id}/progress")
    def harness_progress(slug: str, job_id: str, body: ProgressBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        job = JobBoard(ctx.store).get(job_id)
        if job is None or job.status != "claimed":
            raise HTTPException(409, "this job is not being worked on")
        ctx.agent_state(
            job.agent,
            job.role,
            "WORKING",
            story_id=job.story_id or None,
            model=f"harness:{job.model or 'sessão'}",
            detail=body.note[:120],
        )
        return {"ok": True}

    @app.post("/api/factories/{slug}/harness/hook")
    def harness_hook(slug: str, body: HookBody) -> dict[str, Any]:
        """A tool use of the session: before it, Loompa's permission (allow or the reason it is
        refused); after it, the event the dashboard shows."""
        ctx = hub.get(slug).ctx
        tool = str(body.payload.get("tool_name") or "")
        tool_input = dict(body.payload.get("tool_input") or {})
        path = _path_of(tool_input)
        board = JobBoard(ctx.store)
        agent_id = str(body.payload.get("agent_id") or "")
        # a tool use inside a subagent carries its id and type; one without is the dispatching
        # session's own (Claude Code's hook input)
        dispatcher = not agent_id and not body.payload.get("agent_type")
        job = None if dispatcher else (board.by_agent(agent_id) or board.active_for(path or _cd_of(tool_input)))
        if body.event == "PreToolUse":
            allowed, reason = check(job, tool, tool_input, dispatcher=dispatcher)
            if not allowed:
                ctx.emit(
                    "harness.refused",
                    story_id=job.story_id if job and job.story_id else None,
                    agent=job.agent if job else "harness",
                    tool=tool,
                    reason=reason,
                )
            return {"allow": allowed, "reason": reason}
        if job is not None:
            board.touch(job)  # its subagent is at work
        if job is not None and not tool.startswith("mcp__loompa__"):
            rel = ""
            if path:
                try:
                    rel = Path(path).resolve().relative_to(Path(job.cwd).resolve()).as_posix()
                except (ValueError, OSError):
                    rel = path
            response = body.payload.get("tool_response")
            failed = isinstance(response, dict) and bool(response.get("is_error") or response.get("error"))
            ctx.emit(
                "tool.call",
                story_id=job.story_id or None,
                agent=job.agent,
                tool=tool,
                ok=not failed,
                path=rel,
                command=str(tool_input.get("command") or "")[:200],
                harness=True,
            )
            # the story's trace, as the native tool loop writes it (the story's drawer reads it)
            with ctx.tracer.span(
                "tool", tool, story_id=job.story_id or None, agent=job.agent, job=job.id,
                args={"path": rel, "command": str(tool_input.get("command") or "")[:300]},
                ok=not failed, harness=True,
            ) as sp:  # fmt: skip
                if failed:
                    sp.status = "error"
        return {"allow": True, "reason": ""}
