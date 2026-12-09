"""Operational commands: meeting, run, inbox, kaizen, memory, report, dashboard."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from pathlib import Path

import click
import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from loompa.comms import FounderAnswer, MessageKind
from loompa.dependencies import board_column
from loompa.engine import KANBAN_COLUMNS, EngineContext, Scheduler, Stage
from loompa.engine.lock import EngineLock, EngineRefused
from loompa.factory import Factory
from loompa.llm import ModelRouter
from loompa.sprints import SprintBoard, SprintError, SprintStatus
from loompa.store import Store


def build_context(f: Factory, *, dry_run: bool = False) -> EngineContext:
    router = None
    if dry_run:
        from loompa.agents.dryrun import dry_run_provider

        provider = dry_run_provider()
        router = ModelRouter(
            f.config, providers=dict.fromkeys(f.config.providers, provider) | {"dry-run": provider}
        )
    return EngineContext.build(f, router=router, dry_run=dry_run)


from loompa.cli.main import app, resolve_factory  # noqa: E402
from loompa.config import ConfigStore  # noqa: E402

console = Console()
inbox_app = typer.Typer(help="Caixa de Entrada do Founder (decisões em lote).")
app.add_typer(inbox_app, name="inbox")
memory_app = typer.Typer(help="Memória organizacional (RAG local).")
app.add_typer(memory_app, name="memory")
sprint_app = typer.Typer(help="Sprints: lotes de histórias que a fábrica executa juntos.")
app.add_typer(sprint_app, name="sprint")


def print_runtime_status(f: Factory, out: Console) -> None:
    if not f.paths.state_db.is_file():
        return
    store = Store(f.paths.state_db)
    stories = store.list_stories(f.slug)
    # the engine runs in another process: with it on, the stories its Loompas are working on
    # leave "A fazer" as the panel shows them; with it off, nothing is running
    running: set[str] = set()
    if EngineLock(f.paths.loompa / "engine.lock").holder():
        running = {
            a["story_id"] for a in store.list_agents() if a["story_id"] and a["state"] != "IDLE"
        }
    counts: dict[str, int] = {}
    for s in stories:
        col = board_column(s, running)
        counts[col] = counts.get(col, 0) + 1
    table = Table(title="Kanban", show_header=True)
    for _key, label in KANBAN_COLUMNS:
        table.add_column(label, justify="center")
    table.add_row(*[str(counts.get(key, 0)) for key, _ in KANBAN_COLUMNS])
    out.print(table)
    inbox = store.list_messages(f.slug, status="pending")
    pending = [m for m in inbox if m.requires_action]
    deliveries = [m for m in inbox if m.kind == MessageKind.DELIVERY]
    totals = store.usage_totals(f.slug)
    out.print(
        f"Decisões pendentes: [bold]{len(pending)}[/bold] · Entregas para revisar: "
        f"[bold]{len(deliveries)}[/bold] · Gasto acumulado: US$ {totals['cost_usd']:.2f} em "
        f"{totals['calls']} consultas"
    )
    store.close()


# ---------------------------------------------------------------------------- meeting


@app.command()
def meeting(
    goals: list[str] = typer.Argument(
        None, help="Metas do dia (texto livre; separe com ';' ou linhas)."
    ),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    file: Path | None = typer.Option(
        None, "--file", help="Arquivo de texto com as metas (ex.: transcrição de voz)."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Sem chamadas de IA (simulação)."),
    run_after: bool = typer.Option(False, "--run", help="Já inicia a execução após a reunião."),
) -> None:
    """Metas do dia: um brainstorm de um turno; o Product Owner grava os cards no backlog."""
    f = resolve_factory(factory)
    text = file.read_text(encoding="utf-8") if file else " ".join(goals or [])
    if not text.strip():
        text = typer.prompt("Metas de hoje")
    ctx = build_context(f, dry_run=dry_run)
    from loompa.agents import MasterAgent

    ctx.index_memory()
    from loompa.conversations import ConversationError

    try:
        result = asyncio.run(MasterAgent(ctx).meeting(text))
    except ConversationError as exc:  # e.g. a new factory opens with its kickoff brainstorm
        console.print(f"[yellow]{exc}[/yellow] Use [bold]loompa chat brainstorm[/bold].")
        raise typer.Exit(code=1) from None
    table = Table(title="Histórias criadas")
    table.add_column("id", style="cyan")
    table.add_column("título")
    table.add_column("épico")
    table.add_column("prio")
    for s in result["stories"]:
        table.add_row(s["id"], s["title"], s["epic"], str(s["priority"]))
    console.print(table)
    for q in result["clarifications"]:
        console.print(f"[yellow]?[/yellow] {q}  (enviado à Caixa de Entrada)")
    if run_after:
        from loompa.agents import MasterAgent as Master

        if result["stories"]:
            sprint = Master(ctx).start_sprint([s["id"] for s in result["stories"]])
            console.print(
                f"[green]✔[/green] {sprint.id} iniciado com {len(sprint.story_ids)} histórias"
            )
        asyncio.run(_run(ctx, until_idle=True))
    elif result["stories"]:
        console.print("Histórias no backlog. Para executar: [bold]loompa sprint start[/bold]")
    ctx.close()


# -------------------------------------------------------------------------------- run


async def _run(
    ctx: EngineContext, *, until_idle: bool, max_parallel: int | None = None, poll: float = 1.0
) -> list[str]:
    def printer(ev: dict) -> None:
        t = ev["type"]
        p = ev.get("payload", {})
        sid = ev.get("story_id") or ""
        if t == "story.stage":
            console.print(f"[dim]{sid}[/dim] → [cyan]{p.get('stage')}[/cyan]")
        elif t == "inbox.new":
            console.print(f"[magenta]📬 {p.get('kind')}[/magenta] {p.get('title')}")
        elif t in ("story.escalated", "story.retry"):
            console.print(f"[yellow]{t}[/yellow] {sid} {p}")
        elif t == "llm.call":
            console.print(
                f"[dim]{ev.get('agent')} · {p.get('model')} · ${p.get('cost_usd', 0):.4f}[/dim]"
            )
        elif t == "scheduler.paused":
            console.print(f"[red]Esteira pausada: {p.get('reason')}[/red]")

    ctx.listeners.append(printer)
    if not ctx.dry_run:  # plan 9.3: a day-old models.dev table is fetched again (best effort)
        from loompa.llm import aa_rank
        from loompa.llm.modelsdev import refresh_if_stale

        await refresh_if_stale()
        await aa_rank.weekly(ctx)  # plan 9.4: a week-old AA list, and a notice when picks change
        try:
            from loompa.llm import trial

            trial.at_start(ctx)  # ADR-0066: end or propose the trial slot, on the founder's go
        except Exception:  # noqa: BLE001 - a question never keeps the line from starting
            pass
    sched = Scheduler(ctx, max_parallel=max_parallel)
    task = asyncio.create_task(sched.run(until_idle=until_idle, poll_interval=poll))
    presses = 0

    def on_interrupt() -> None:
        """First Ctrl-C pauses (the model calls in flight finish, nothing is redone); the second
        stops at once, like the panel's pause and stop."""
        nonlocal presses
        presses += 1
        if presses == 1:
            sched.pause()
            console.print(
                "[yellow]Pausando: as chamadas em andamento terminam e cada história para onde "
                "estiver. Ctrl-C de novo para parar já.[/yellow]"
            )
        else:
            task.cancel()

    loop = asyncio.get_running_loop()
    with contextlib.suppress(NotImplementedError):  # not on Windows: Ctrl-C stops at once there
        loop.add_signal_handler(signal.SIGINT, on_interrupt)
    try:
        while not task.done():
            await asyncio.sleep(0.5)
            if sched.state == "paused":  # drained: nothing in flight to lose
                task.cancel()
        return await task
    except (KeyboardInterrupt, asyncio.CancelledError):
        console.print(
            "[yellow]"
            + ("Pausado" if sched.state == "paused" else "Interrompido")
            + " — estado salvo; rode `loompa run` para retomar.[/yellow]"
        )
        return sched.completed
    finally:
        with contextlib.suppress(NotImplementedError, ValueError):
            loop.remove_signal_handler(signal.SIGINT)


@app.command()
def run(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simula o pipeline sem chamadas de IA."),
    watch: bool = typer.Option(
        False, "--watch", "-w", help="Continua rodando e pega novas histórias/respostas."
    ),
    parallel: int | None = typer.Option(None, "--parallel", "-p", help="Histórias simultâneas."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Execução contínua em lote: despacha as histórias em worktrees isolados."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(name)s %(levelname)s %(message)s",
    )
    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=dry_run)
    ctx.index_memory()
    console.print(
        Panel.fit(
            f"[bold]{f.config.factory.name}[/bold] · execução {'simulada' if dry_run else 'real'} · paralelismo {parallel or f.config.schedule.max_parallel}"
        )
    )
    if not dry_run:
        from loompa.engine.awake import BATTERY_WARNING, on_battery

        if on_battery():
            console.print(f"[yellow]![/yellow] {BATTERY_WARNING}")
        from loompa.llm.vision_catalog import NO_VISION, lacks_vision

        if lacks_vision(f.config):
            console.print(f"[yellow]![/yellow] {NO_VISION}")
    running = SprintBoard(ctx.store, f.slug).running()
    waiting = len(ctx.store.list_stories(f.slug, stage=Stage.BACKLOG))
    if running is not None:  # one sprint at a time (ADR-0018): the backlog waits for the next
        console.print(
            f"[dim]{running.id} em andamento: {len(running.story_ids)} histórias. "
            + (
                "Use --watch para seguir rodando enquanto alguma espera você.[/dim]"
                if not watch
                else "[/dim]"
            )
        )
    elif waiting:
        console.print(
            f"[dim]{waiting} histórias esperam no backlog; uma reunião de sprint as coloca para rodar.[/dim]"
        )
    try:
        done = asyncio.run(_run(ctx, until_idle=not watch, max_parallel=parallel))
    except EngineRefused as refused:
        console.print(f"[red]✘[/red] {refused}")
        ctx.close()
        raise typer.Exit(1) from None
    console.print(f"[green]✔[/green] ciclo encerrado · {len(done)} histórias processadas")
    print_runtime_status(f, console)
    ctx.close()


# ----------------------------------------------------------------------------- sprint


@sprint_app.command("start")
def sprint_start(
    ids: list[str] = typer.Argument(
        None, help="Histórias do backlog (padrão: o rascunho do sprint ou o backlog do Founder)."
    ),
    goal: str = typer.Option("", "--goal", "-g", help="Meta do sprint em uma frase."),
    limit: int | None = typer.Option(None, "--limit", "-n", help="No máximo N histórias."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Sem chamadas de IA (simulação)."),
    run_after: bool = typer.Option(False, "--run", help="Já executa o sprint."),
) -> None:
    """Começa um sprint: o Product Owner admite as histórias e a esteira passa a rodá-las."""
    from loompa.agents import MasterAgent

    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=dry_run)
    try:
        sprint = MasterAgent(ctx).start_sprint(ids or None, goal=goal, limit=limit)
    except SprintError as exc:
        console.print(f"[red]{exc}[/red]")
        ctx.close()
        raise typer.Exit(code=1) from None
    console.print(
        f"[green]✔[/green] {sprint.id} iniciado · {len(sprint.story_ids)} histórias: "
        + ", ".join(sprint.story_ids)
    )
    if run_after:
        asyncio.run(_run(ctx, until_idle=True))
    ctx.close()


@sprint_app.command("add")
def sprint_add(
    ids: list[str] = typer.Argument(..., help="Histórias do backlog para o próximo sprint."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Monta o rascunho do próximo sprint sem começá-lo."""
    f = resolve_factory(factory)
    store = Store(f.paths.state_db)
    board = SprintBoard(store, f.slug)
    try:
        for sid in ids:
            sprint = board.add(sid)
    except SprintError as exc:
        console.print(f"[red]{exc}[/red]")
        store.close()
        raise typer.Exit(code=1) from None
    console.print(f"[green]✔[/green] {sprint.id} (aberto): {', '.join(sprint.story_ids)}")
    store.close()


def running_engine(f: Factory) -> str | None:
    """The process of an engine that holds the lock and is not paused: a restart would race it.
    Paused from the panel, the restart may run, as the meeting does (SP-022, finding 44)."""
    from loompa.agents.master import engine_paused

    holder = EngineLock(f.paths.loompa / "engine.lock").holder()
    if not holder or not f.paths.state_db.is_file():
        return holder
    store = Store(f.paths.state_db)
    try:
        return None if engine_paused(store, f.slug) else holder
    finally:
        store.close()


@sprint_app.command("restart")
def sprint_restart(
    ids: list[str] = typer.Argument(
        ..., help="Histórias (ou um sprint, SP-…) a recomeçar do zero."
    ),
    reason: str = typer.Option("", "--reason", "-r", help="Orientação para a nova tentativa."),
    keep_notes: bool = typer.Option(
        False, "--manter-notas", help="Leva as respostas dadas durante a execução para a nova."
    ),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Recomeça histórias do zero. Se já rodou algum modelo ou gastou algo, a original é
    encerrada com o histórico e uma cópia (S-061 → S-061B) recomeça; se não, a mesma volta ao
    início."""
    f = resolve_factory(factory)
    holder = running_engine(f)
    if holder:
        console.print(
            f"[red]✘[/red] a esteira está rodando (processo {holder}); pause-a no painel ou "
            "pare-a antes."
        )
        raise typer.Exit(1)
    ctx = build_context(f)

    async def go() -> None:
        sched = Scheduler(ctx)
        for sid in ids:
            is_sprint = ctx.store.get_sprint(sid.upper()) is not None or sid.upper().startswith(
                "SP-"
            )
            if is_sprint:
                try:
                    runs = await sched.restart_sprint(sid.upper(), reason)
                except (KeyError, ValueError, RuntimeError) as exc:
                    console.print(f"[red]✘[/red] {sid}: {exc}")
                    continue
                console.print(
                    f"[green]✔[/green] {sid} volta ao início"
                    if runs == sid.upper()
                    else f"[green]✔[/green] {sid} encerrado com o histórico e o gasto; "
                    f"{runs} recomeça do zero"
                )
                continue
            try:
                state = await sched.restart_story(sid, reason, keep_notes=keep_notes)
            except (KeyError, ValueError) as exc:
                console.print(f"[red]✘[/red] {sid}: {exc}")
                continue
            if state.story_id == sid:
                console.print(f"[green]✔[/green] {sid} volta ao início (nada tinha rodado)")
            else:
                console.print(
                    f"[green]✔[/green] {sid} encerrada com o histórico e o gasto; "
                    f"{state.story_id} recomeça do zero no lugar dela"
                )
        await ctx.aclose()

    asyncio.run(go())


@sprint_app.command("status")
def sprint_status(factory: str | None = typer.Option(None, "--factory", "-f")) -> None:
    """Sprints da fábrica e o andamento de cada história."""
    f = resolve_factory(factory)
    if not f.paths.state_db.is_file():
        console.print("Nenhum sprint ainda.")
        return
    store = Store(f.paths.state_db)
    board = SprintBoard(store, f.slug)
    sprints = board.sprints()
    if not sprints:
        console.print("Nenhum sprint ainda. Comece com [bold]loompa sprint start[/bold].")
    label = {
        "open": "montado",
        "running": "rodando",
        "closed": "encerrado",
        "cancelled": "cancelado",
    }
    for sp in sprints:
        counts = board.progress(sp)
        console.print(
            f"[bold]{sp.id}[/bold] · {label[sp.status.value]} · {counts['done']}/{counts['total']} concluídas"
            + (f" · {counts['waiting']} aguardando decisão" if counts["waiting"] else "")
            + (f" · meta: {sp.goal}" if sp.goal else "")
        )
        if sp.status in (SprintStatus.CLOSED, SprintStatus.CANCELLED):
            continue
        table = Table(show_header=True, box=None)
        for col in ("id", "título", "etapa"):
            table.add_column(col)
        for sid in sp.story_ids:
            row = store.get_story(sid)
            if row:
                table.add_row(sid, row["title"][:60], row["stage"])
        console.print(table)
    store.close()


@sprint_app.command("report")
def sprint_report_cmd(
    sprint_id: str | None = typer.Argument(None, help="O sprint (padrão: o atual ou o último)."),
    rewrite: bool = typer.Option(
        False, "--rewrite", help="Mede de novo e reescreve o relatório salvo, com novo resumo."
    ),
    as_json: bool = typer.Option(False, "--json", help="Os números medidos, em JSON."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Sem chamadas de IA: o resumo é escrito pelos números."
    ),
) -> None:
    """Relatório de um sprint: o que foi feito, quanto tempo, quanto custou e o que não estava previsto."""
    import json

    from rich.markdown import Markdown

    from loompa import sprint_report

    f = resolve_factory(factory)
    if not f.paths.state_db.is_file():
        console.print("Nenhum sprint ainda.")
        raise typer.Exit(1)
    ctx = build_context(f, dry_run=dry_run)
    board = SprintBoard(ctx.store, f.slug)
    sprints = board.sprints()
    sprint = (
        board.get(sprint_id)
        if sprint_id
        else (board.running() or next((s for s in reversed(sprints) if s.started_at), None))
    )
    if sprint is None:
        console.print(f"[red]{sprint_id or 'nenhum sprint começou ainda'}[/red]")
        ctx.close()
        raise typer.Exit(1)
    finished = sprint.status in (SprintStatus.CLOSED, SprintStatus.CANCELLED)
    saved = None if rewrite else sprint_report.load(f.paths.reports, sprint.id)
    if saved is not None and finished:
        report, summary = saved, str(saved.get("summary") or "")
    elif finished:
        from loompa.agents import MasterAgent

        report, summary = asyncio.run(MasterAgent(ctx).write_sprint_report(sprint))
    else:  # still running or planned: measured as of now, nothing saved
        report, summary = sprint_report.measure(ctx.store, f.slug, sprint), ""
    if as_json:
        console.print_json(json.dumps({**report, "summary": summary}, ensure_ascii=False))
    else:
        console.print(Markdown(sprint_report.render_markdown(report, summary)))
        if finished:
            md, _ = sprint_report.report_paths(f.paths.reports, sprint.id)
            console.print(f"[dim]{md}[/dim]")
    ctx.close()


# ------------------------------------------------------------------------------ inbox


@inbox_app.command("list")
def inbox_list(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    all_: bool = typer.Option(False, "--all", "-a", help="Inclui respondidas."),
) -> None:
    """Lista as mensagens da Caixa de Entrada em linguagem executiva."""
    f = resolve_factory(factory)
    store = Store(f.paths.state_db)
    msgs = store.list_messages(f.slug, status=None if all_ else "pending")
    if not msgs:
        console.print("Caixa de entrada vazia. 🎉")
        return
    for m in msgs:
        # escaped: rich read "[opt1]" as a style tag and printed the labels without the keys
        # that `inbox reply -o` takes (tamagotchi SP-022, finding 37)
        body = f"[bold]{escape(m.title)}[/bold]\n\n{escape(m.context)}"
        if m.impact:
            body += f"\n\n[italic]{escape(m.impact)}[/italic]"
        if m.options:
            body += "\n\n" + "\n".join(
                f"  {escape(f'[{o.key}]')} {escape(o.label)}{' ★' if o.recommended else ''}"
                for o in m.options
            )
            body += f"\n  [dim]responder: loompa inbox reply {m.id} -o <chave>[/dim]"
        for d in m.decisions:
            body += f"\n\n[bold]{d.id}[/bold] {escape(d.title)}" + (
                f"\n{escape(d.context)}" if d.context else ""
            )
            body += "\n" + "\n".join(
                f"  {d.id}={o.key}  {escape(o.label)}{' ★' if o.recommended else ''}"
                for o in d.options
            )
            if d.chosen:
                body += f"\n  [green]decidido:[/green] {d.chosen}"
        if m.answer:
            body += (
                f"\n\n[green]Respondido:[/green] {m.answer.option_key or ''} {m.answer.text or ''}"
            )
        console.print(
            Panel(
                body,
                title=f"{m.kind.value.upper()} · {m.id} · {m.sender}"
                + (f" · {m.story_id}" if m.story_id else ""),
                subtitle=m.created_at.strftime("%d/%m %H:%M"),
            )
        )
    store.close()


@inbox_app.command("reply")
def inbox_reply(
    message_id: str,
    option: str | None = typer.Option(
        None, "--option", "-o", help="Chave da opção (ex.: approve, retry, skip)."
    ),
    text: str | None = typer.Option(None, "--text", "-t", help="Resposta livre / orientação."),
    decision: list[str] = typer.Option(
        None,
        "--decision",
        "-d",
        help="Decisão sobre um card sugerido, no formato S-007=sprint|backlog|drop (repetível).",
    ),
    answers: list[str] = typer.Option(
        None,
        "--answer",
        "-a",
        help="Resposta a uma pergunta de um lote, no formato q1=1 ou q1=texto livre (repetível).",
    ),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Responde uma mensagem; a história correspondente é destravada automaticamente."""
    decisions: dict[str, str] = {}
    for item in decision or []:
        card, sep, choice = item.partition("=")
        if not sep or not card.strip() or not choice.strip():
            console.print(f"[red]Decisão inválida: {item!r}. Use S-007=sprint|backlog|drop.[/red]")
            raise typer.Exit(code=1)
        decisions[card.strip()] = choice.strip()
    f = resolve_factory(factory)
    by_question = {
        q.strip(): a.strip()
        for item in answers or []
        for q, sep, a in [item.partition("=")]
        if sep and q.strip()
    }
    if option is None and not text and not decisions and not by_question:
        option = _ask_option(f, message_id)
    ctx = build_context(f, dry_run=dry_run)
    # an approval can merge the delivery right here, which took over two minutes in tamagotchi
    # (13/10) with nothing on screen: say so before, so the terminal does not look stuck
    console.print(
        "[dim]Registrando a resposta… se ela levar uma entrega à versão principal, "
        "isso pode levar alguns minutos.[/dim]"
    )
    state = Scheduler(ctx).answer(
        message_id,
        FounderAnswer(option_key=option, text=text, decisions=decisions, answers=by_question),
    )
    if state is None:
        console.print("[green]✔[/green] resposta registrada")
    else:
        console.print(f"[green]✔[/green] {state.story_id} → [cyan]{state.stage}[/cyan]")
    ctx.close()
    exit_now()


def _ask_option(f: Factory, message_id: str) -> str | None:
    """A reply with nothing in it, to a message with options: ask which one. Without it, the
    founder answered in text and "deixar para depois" was read as guidance (SP-022, finding 37)."""
    store = Store(f.paths.state_db)
    try:
        msg = store.get_message(message_id)
    finally:
        store.close()
    if msg is None or not msg.options:
        return None
    for o in msg.options:
        console.print(f"  {escape(f'[{o.key}]')} {escape(o.label)}{' ★' if o.recommended else ''}")
    keys = [o.key for o in msg.options]
    default = next((o.key for o in msg.options if o.recommended), None)
    return typer.prompt("Qual opção?", type=click.Choice(keys), default=default)


def exit_now(code: int = 0) -> None:
    """Leave without the interpreter's teardown, once everything is saved and printed. An answer
    that indexes the memory starts onnxruntime's threads (fastembed), and on macOS their C++
    teardown aborted after the answer was recorded: "libc++abi: ... recursive_mutex lock failed"
    under every `inbox reply` of tamagotchi SP-018 (14/10), which read as a failure."""
    import os
    import sys

    from loompa.memory.embedders import HASH_ONLY_ENV

    if "onnxruntime" not in sys.modules or os.environ.get(HASH_ONLY_ENV):
        return  # nothing native to tear down (and the tests run the command in-process)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


@inbox_app.command("batch")
def inbox_batch(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Revisão de fim de dia: responde todas as pendências em sequência."""
    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=dry_run)
    sched = Scheduler(ctx)
    pending = [
        m
        for m in ctx.store.list_messages(f.slug, status="pending")
        if m.requires_action or m.options
    ]
    if not pending:
        console.print("Nada pendente. 🎉")
        return
    for m in pending:
        console.print(
            Panel(
                f"[bold]{m.title}[/bold]\n\n{m.context}\n\n[italic]{m.impact}[/italic]",
                title=f"{m.kind.value.upper()} · {m.story_id or ''}",
            )
        )
        for o in m.options:
            console.print(f"  [{o.key}] {o.label}{' ★' if o.recommended else ''}")
        default = next(
            (o.key for o in m.options if o.recommended), m.options[0].key if m.options else ""
        )
        choice = typer.prompt("Opção (ou 'pular')", default=default)
        if choice == "pular":
            continue
        decisions: dict[str, str] = {}
        for d in m.decisions:
            console.print(f"  [bold]{d.id}[/bold] {d.title}")
            for o in d.options:
                console.print(f"    [{o.key}] {o.label}{' ★' if o.recommended else ''}")
            d_default = next((o.key for o in d.options if o.recommended), "backlog")
            decisions[d.id] = typer.prompt(f"  {d.id}", default=d_default)
        text = (
            typer.prompt("Orientação adicional", default="", show_default=False)
            if m.allow_free_text
            else None
        )
        state = sched.answer(
            m.id,
            FounderAnswer(
                option_key=choice if choice else None, text=text or None, decisions=decisions
            ),
        )
        console.print(f"  [green]✔[/green] {state.stage if state else 'ok'}")
    ctx.close()
    exit_now()


# ----------------------------------------------------------------------- kaizen/report


@app.command()
def report(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(True, "--dry-run/--live"),
) -> None:
    """Relatório executivo do dia (Master + Finance + Kaizen) enviado à Caixa de Entrada."""
    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=dry_run)
    from loompa.agents import MasterAgent

    msg = MasterAgent(ctx).end_of_day_report()
    console.print(Panel(msg.context, title=msg.title))
    ctx.close()


@app.command()
def kaizen(factory: str | None = typer.Option(None, "--factory", "-f")) -> None:
    """Mostra os aprendizados capturados (learnings.md + cards gerados)."""
    f = resolve_factory(factory)
    store = Store(f.paths.state_db)
    rows = store.list_learnings()
    if not rows:
        console.print("Nenhum aprendizado registrado ainda.")
        return
    table = Table(title="Loop Kaizen")
    table.add_column("quando")
    table.add_column("origem")
    table.add_column("tipo")
    table.add_column("título")
    table.add_column("card")
    for r in rows[:50]:
        table.add_row(
            r["created_at"][:16],
            r["story_id"] or "",
            r["kind"],
            r["title"][:70],
            r["created_story_id"] or "",
        )
    console.print(table)
    store.close()


@app.command()
def costs(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    days: int = typer.Option(7, "--days", "-d", help="Janela em dias."),
) -> None:
    """Onde o dinheiro foi: papéis, tiers, modelos, escaladas, Kaizen, devoluções e defeitos."""
    from loompa.finance.cost_report import cost_report

    f = resolve_factory(factory)
    store = Store(f.paths.state_db)
    r = cost_report(store, f.config.factory.slug, days)
    from loompa.finance.house import MIN_TASKS, house_scores
    from loompa.llm.task_cost import K_TASKS

    house = [h for h in house_scores(store, f.config.factory.slug, f.config, days) if h.tasks]
    store.close()
    console.print(
        Panel.fit(
            f"US$ {r['cost_usd']:.2f} em {r['calls']} chamadas nos últimos {days} dias "
            f"({r['real_cost_calls']} com custo informado pelo provedor ou pela tabela)",
            title=f"Custos · {f.config.factory.name}",
        )
    )

    def groups(title: str, items: list[dict], first: str, top: int = 12) -> None:
        table = Table(title=title)
        for col in (first, "US$", "%", "chamadas", "US$/chamada", "cache"):
            table.add_column(col, justify="left" if col == first else "right")
        for g in items[:top]:
            table.add_row(
                str(g["key"]),
                f"{g['cost_usd']:.3f}",
                f"{100 * g['share']:.1f}",
                str(g["calls"]),
                f"{g['per_call']:.4f}",
                f"{100 * g['cache_hit']:.0f}%",
            )
        console.print(table)

    plan = r["subscription"]
    if plan["calls"]:
        from loompa.finance.plans import plan_usage

        lines = [
            f"Assinatura: {plan['calls']} chamadas pelo plano mensal, que custariam "
            f"US$ {plan['list_cost_usd']:.2f} pela tabela."
        ]
        for u in plan_usage(f.config):  # the account's plan over every factory of the hub
            month = next((w for w in u.windows if w.key == "1m"), None)
            week = next((w for w in u.windows if w.key == "1w"), None)
            if month is None or not month.limit_usd:
                continue
            share = plan["allowance_usd"] / month.limit_usd
            lines.append(
                f"Esta fábrica, nos {days} dias: {100 * share:.0f}% do limite do mês de "
                f"{u.label} (~US$ {u.price_usd * min(share, 1):.2f} do preço, fora do teto). "
                f"Todas as fábricas: mês {100 * month.fraction:.0f}%"
                + (f", semana {100 * week.fraction:.0f}%" if week else "")
                + "."
            )
        console.print("\n".join(lines))
    groups("Por origem", r["by_origin"], "origem")
    groups("Por papel", r["by_role"], "papel")
    groups("Por papel e tier", r["by_role_tier"], "papel · tier")
    groups("Por modelo", r["by_model"], "modelo")
    from loompa.finance.split import pct

    stories = Table(title="Histórias mais caras")
    for col in ("história", "estágio", "US$ via API", "planos (cota do mês)", "chamadas"):
        stories.add_column(col)
    for s in r["by_story"]:
        split = s.get("cost_split") or {}
        stories.add_row(
            f"{s['key']} {s['title'][:40]}",
            s["stage"],
            f"{split.get('api_usd', s['cost_usd']):.3f}",
            ", ".join(
                f"{pct(p['quota_fraction'])} {p['label']} (API US$ {p['list_cost_usd']:.2f})"
                for p in split.get("plans") or []
            )
            or "—",
            str(s["calls"]),
        )
    console.print(stories)

    sw = r["provider_switches"]
    console.print(
        f"Troca de provedor na OpenRouter: {sw['switched']['calls']} chamadas trocaram "
        f"(cache {100 * sw['switched']['cache_hit']:.0f}%), {sw['stayed']['calls']} ficaram "
        f"(cache {100 * sw['stayed']['cache_hit']:.0f}%)."
    )
    esc = r["escalations"]
    rate = f"{100 * esc['rescue_rate']:.0f}%" if esc["rescue_rate"] is not None else "sem casos"
    console.print(
        f"Escaladas ao tier 1: {len(esc['stories'])} histórias, {esc['done']} entregues, "
        f"{esc['cancelled']} canceladas, {esc['gave_up']} pediram orientação · resgate {rate} · "
        f"US$ {esc['tier1_cost_usd']:.3f} no tier 1."
    )
    if r["effort_ab"]:
        ab = Table(title="Experimento de esforço (tarefas principais em retentativa ou tier 1)")
        for col in (
            "braço",
            "tarefas",
            "concluídas",
            "voltaram ao padrão",
            "US$/tarefa",
            "ferramentas",
        ):
            ab.add_column(col)
        for arm, a in r["effort_ab"].items():
            ab.add_row(
                arm,
                str(a["tasks"]),
                f"{100 * a['done']:.0f}%",
                f"{100 * a['raised']:.0f}%",
                f"{a['cost_per_task']:.4f}",
                f"{a['tool_calls']:.1f}",
            )
        console.print(ab)
    else:
        console.print("Experimento de esforço: nenhuma tarefa no período.")
    if house:
        ht = Table(
            title="Nota da casa: o Worker com cada modelo (o US$ por tarefa entregue pesa na "
            f"sugestão tanto quanto o do hub a partir de {K_TASKS} tarefas; amostra pequena abaixo "
            f"de {MIN_TASKS})"
        )
        # the model id whole (it folds), the steps rounded: a step shared between models counts
        # by its share of the calls, and "191.07135…" read as noise (SP-029, finding 151)
        ht.add_column("modelo", overflow="fold", min_width=24)
        for col in ("tarefas", "concluídas", "US$/entregue", "min/tarefa", ""):
            ht.add_column(col)
        for h in sorted(house, key=lambda h: -h.tasks):
            d = h.as_dict()
            ht.add_row(
                h.model,
                str(round(h.tasks)),
                f"{d['done_rate']:.0%}",
                f"{d['cost_per_done']:.4f}" if d["cost_per_done"] is not None else "—",
                f"{d['minutes_per_task']}",
                "▼ abaixo dos outros" if h.flagged else ("" if h.enough else "amostra pequena"),
            )
        console.print(ht)
    names = {"product": "produto", "test": "teste", "flow": "fluxo"}
    kz = Table(title="Kaizen por classe (pelo título do card)")
    for col in ("classe", "cards", "US$"):
        kz.add_column(col)
    for key, k in r["kaizen_split"].items():
        kz.add_row(names[key], str(k["cards"]), f"{k['cost_usd']:.3f}")
    console.print(kz)
    rv = Table(title="Devolução por revisão (rodadas)")
    for col in ("revisão", "aprovadas", "devolvidas", "taxa"):
        rv.add_column(col)
    for label, v in r["review_returns"].items():
        rate = f"{100 * v['rate']:.0f}%" if v["rate"] is not None else "—"
        rv.add_row(label, str(v["approved"]), str(v["returned"]), rate)
    console.print(rv)
    for m in r["mutation_samples"]:
        console.print(
            f"Defeitos plantados no fechamento do {m['sprint_id']}: "
            + (
                f"os testes pegaram {m['caught']} de {m['planted']}."
                if m["planted"]
                else f"não medido ({m['skipped'] or 'sem amostra'})."
            )
        )
    console.print(
        f"Teto por história atingido: {r['cost_caps']} · planos em outra linguagem: "
        f"{r['foreign_plans']} · chamadas no tier grátis: {r['free_tier_calls']} "
        f"({r['free_tier_fallbacks']} caíram para o tier 2)."
    )
    ind = r["indicators"]
    up = Table(title="Cache por fornecedor (o que cada um devolveu do cache, por modelo)")
    for col in ("modelo", "fornecedor", "chamadas", "cache", "perdido pelo fornecedor", "US$"):
        up.add_column(col)
    for c in ind["cache_by_upstream"]:
        up.add_row(
            c["model"], c["upstream"], str(c["calls"]), f"{100 * c['cache_hit']:.0f}%",
            f"{100 * c['lost']:.0f}%", f"{c['cost_usd']:.3f}",
        )
    console.print(up)
    lost = ind["cache_lost"]

    def pct(v: float | None) -> str:
        return "sem medida" if v is None else f"{100 * v:.0f}%"

    console.print(
        f"Cache perdido, em % do gasto ({lost['measured_calls']} chamadas medidas; as do plano "
        f"pelo preço de tabela): pelo "
        f"fornecedor {pct(lost['upstream'])} · histórico reescrito pela fábrica "
        f"{pct(lost['rewritten'])} · expirado (mais de 5 min) {pct(lost['expired'])} · troca de "
        f"modelo ou fornecedor {pct(lost['switched'])} · lido do cache na 1ª chamada do laço "
        f"{pct(lost['first_call_cache'])}."
    )
    console.print(
        f"Retrabalho: primeira passada {pct(ind['first_pass'])} do gasto · tentativas depois da "
        f"primeira {pct(ind['retries_share'])} · execuções de tarefa por entrega "
        f"{ind['task_runs_per_delivery']} · rodadas só de leitura {pct(ind['exploration'])} do "
        "gasto do Worker."
    )
    console.print(
        f"Indicadores da análise de custos ({ind['deliveries']} entregas): reserva cara "
        f"{100 * ind['reserve_share']:.0f}% do gasto · chamadas acima de 4 min "
        f"{100 * ind['slow_time_share']:.0f}% do tempo · devoluções por rastreabilidade "
        f"{ind['traceability_returns_per_delivery']} por entrega · ajustes de lista fechada "
        f"{ind['closed_list_fixes_per_delivery']} por entrega · paradas "
        f"{ind['stops_per_delivery']} por entrega · fornecedores tirados por cache "
        f"{ind['upstreams_left_out_for_cache']} · prompt de sistema trocado no meio do laço "
        f"{ind['system_changed_in_a_loop']}."
    )


@app.command()
def ask(
    role: str = typer.Argument(..., help="compliance | metrics | storyteller"),
    request: list[str] = typer.Argument(..., help="Pedido em linguagem livre."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    out: Path | None = typer.Option(None, "--out", help="Salva o resultado neste arquivo."),
) -> None:
    """Loompas de suporte sob demanda (LGPD, métricas/SQL, copy & documentação)."""
    from loompa.agents.support import SupportAgent

    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=dry_run)
    try:
        agent = SupportAgent(ctx, role)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None
    msg = asyncio.run(agent.ask(" ".join(request)))
    console.print(Panel(msg.context, title=msg.title))
    if out:
        out.write_text(f"# {msg.title}\n\n{msg.context}\n", encoding="utf-8")
        console.print(f"[green]✔[/green] salvo em {out}")
    ctx.close()


# ----------------------------------------------------------------------------- memory


@memory_app.command("index")
def memory_index(factory: str | None = typer.Option(None, "--factory", "-f")) -> None:
    """Indexa constituição, ADRs, learnings, specs e docs na memória local."""
    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=True)
    stats = ctx.index_memory()
    console.print(
        f"[green]✔[/green] memória: {stats['documents']} documentos · {stats['chunks']} trechos"
    )
    ctx.close()


@memory_app.command("search")
def memory_search(
    query: str,
    factory: str | None = typer.Option(None, "--factory", "-f"),
    k: int = typer.Option(5, "--top", "-k"),
) -> None:
    """Consulta semântica na memória organizacional."""
    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=True)
    for h in ctx.memory.search(query, top_k=k):
        console.print(
            Panel(h.chunk.text[:600], title=f"[{h.chunk.kind}] {h.chunk.title} · {h.score:.2f}")
        )
    ctx.close()


# --------------------------------------------------------------------------- dashboard


@app.command()
def dashboard(
    host: str | None = typer.Option(None, "--host"),
    port: int | None = typer.Option(None, "--port"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Motor em modo simulado."),
    no_engine: bool = typer.Option(
        False, "--no-engine", help="Só a interface; não executa histórias."
    ),
) -> None:
    """Painel da fábrica em localhost (escritório 2D + inbox + kanban + multi-fábrica)."""
    import uvicorn

    from loompa.dashboard.app import create_app, server_config

    ref_host = host or "127.0.0.1"
    ref_port = port or 8765
    # the factories in the projects folder, as they were (09/12): a folder copied there or a
    # hub lost with the machine shows up without a command
    for ref in ConfigStore().discover():
        console.print(f"[green]✔[/green] Fábrica encontrada: [bold]{ref.name}[/bold] ({ref.path})")
    try:
        f = resolve_factory(None)
        ref_host = host or f.config.dashboard.host
        ref_port = port or f.config.dashboard.port
    except typer.Exit:
        pass
    url = f"http://{ref_host}:{ref_port}"
    # a terminal link (OSC 8) where the terminal supports it: a click opens the browser
    console.print(Panel.fit(f"[bold]Loompa LTDA[/bold] → [link={url}]{url}[/link]"))
    # the same address in plain text, outside the box: terminals that do not draw OSC 8 links
    # (Terminal.app) still detect it, so Cmd+click works there
    console.print(url, highlight=False)
    uvicorn.Server(
        server_config(create_app(dry_run=dry_run, run_engine=not no_engine), ref_host, ref_port)
    ).run()
