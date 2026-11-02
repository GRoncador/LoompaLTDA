"""The sprint report (Plano 8.2) and the Sprints tab's data (10.8): measured in code from the
events and the usage table, saved when a sprint ends, with the Master's summary on top. No
network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest import mock

from typer.testing import CliRunner

from loompa import sprint_report
from loompa.agents import MasterAgent, ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.engine import Stage
from loompa.factory import Factory
from loompa.llm import Message
from loompa.sprints import SprintBoard
from test_dashboard import client  # noqa: F401
from test_engine import factory, make_ctx  # noqa: F401

BASE = "/api/factories/demo-hq"


def sprint_with_history(ctx, *, traced: bool = True) -> tuple[str, str, str]:
    """S-001 with two planned stories and one that joined mid-sprint; a, the slow one, was
    retried, escalated, blocked once and the founder asked for changes on its delivery."""
    po = ProductOwnerAgent(ctx)
    a, b = (po.add_item(t).story_id for t in ("Login", "Relatório"))
    MasterAgent(ctx).start_sprint([a, b], goal="Entrar e ver o mês")
    emit = ctx.emit
    for sid in (a, b):
        emit("story.stage", story_id=sid, stage="SPEC")
        emit("story.stage", story_id=sid, stage="DEV")
    emit("story.retry", story_id=a, tier="tier2", attempt=1)
    emit("story.escalated", story_id=a, to_tier="tier1", after_attempts=2)
    emit("story.retry", story_id=a, node="dev", cause="rede", recoveries=1)  # an Ops recovery
    emit("story.blocked", story_id=a, reason="question", message_id="m1")
    emit("inbox.answered", story_id=a, message_id="m1", option="opt1")
    emit("inbox.answered", story_id=a, message_id="m2", option="changes")
    emit("inspector.verdict", story_id=a, verdict="FAIL", findings=2)
    emit("inspector.verdict", story_id=a, verdict="PASS", findings=0)
    if traced:
        for n, origin in ((1, "plan"), (2, "plan"), (3, "inspector")):
            emit(
                "worker.task_finished",
                story_id=a,
                task=n,
                origin=origin,
                outcome="finished",
                duration_s=30,
            )
        emit("llm.cut", story_id=a, model="m")
    else:
        emit("worker.task", story_id=a, task=1, ended_by="done", tool_calls=4)
    for sid, cost in ((a, 0.3), (b, 0.1), (None, 0.05)):
        ctx.store.record_usage(
            factory=ctx.slug,
            story_id=sid,
            agent="Worker Loompa",
            role="worker",
            provider="p",
            model="m",
            tier="tier2",
            input_tokens=1000,
            output_tokens=100,
            cost_usd=cost,
            duration_ms=2000,
            span_id="abc" if traced else "",
            cost_source="reported" if traced else "",
        )
    # a card joins the running sprint in a meeting; Kaizen files a finding for later
    c = po.add_item("Exportar").story_id
    board = SprintBoard(ctx.store, ctx.slug)
    board.add(c, "S-001")
    emit("sprint.adjusted", sprint_id="S-001", joined=[c], withdrawn=[], restarted=[])
    later = po.add_item("[Débito técnico] limpar", origin="kaizen").story_id
    emit("kaizen.learning", story_id=a, kind="tech_debt", title="limpar", created_story_id=later)
    for sid in (a, b, c):
        emit("story.stage", story_id=sid, stage="DONE")
        ctx.store.update_story(sid, stage=Stage.DONE.value)
    return a, b, c


async def test_the_report_measures_each_story_and_what_was_not_planned(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    a, b, c = sprint_with_history(ctx)
    await MasterAgent(ctx).close_finished_sprints()

    report = sprint_report.load(factory.paths.reports, "S-001")
    assert report is not None and report["summary"]
    t = report["totals"]
    assert (t["stories"], t["planned"], t["joined"], t["delivered"]) == (3, 2, 1, 3)
    # the factory's call outside any story counts for the period, not for the stories
    assert t["cost_usd"] == 0.4 and t["factory_cost_usd"] == 0.45
    assert t["retries"] == 1 and t["escalations"] == 1 and t["recoveries"] == 1
    assert t["changes_asked"] == 1 and t["rework"] == 2 and t["tasks_done"] == 3 and t["cuts"] == 1
    story_a = next(s for s in report["stories"] if s["id"] == a)
    assert story_a["blocks"] == {"question": 1} and story_a["founder_answers"] == 2
    assert story_a["review_rounds"] == 2 and story_a["tasks"]["by_origin"] == {
        "plan": 2,
        "inspector": 1,
    }
    assert report["unplanned"]["joined"] == [{"id": c, "title": "Exportar", "how": "pedido seu"}]
    assert report["unplanned"]["tasks_added"] == {"inspector": 1}
    assert report["unplanned"]["extra_review_rounds"] == 1
    assert [x["origin"] for x in report["later"]["cards"]] == ["kaizen"]
    # the burn-up ends with everything done
    assert report["timeline"][-1]["DONE"] == 3

    md = (factory.paths.reports / "S-001.md").read_text()
    assert "# Relatório do S-001" in md and "Entrar e ver o mês" in md and "não medido" not in md
    assert (factory.paths.reports / ".gitignore").read_text().strip().endswith("*")

    # the inbox note carries the summary and leads to the report
    note = next(
        m for m in ctx.store.list_messages(ctx.slug) if m.title == "Sprint S-001 concluído"
    )
    assert note.sprint_id == "S-001" and note.context == report["summary"]
    assert "Entregas › Sprints" in note.impact and note.executive_audit() == []
    await ctx.aclose()


async def test_the_close_says_which_step_it_is_on_and_clears_when_done(factory: Factory):
    """02/11: the board showed SP-037 finished while the mutation sample, Wonka and the report
    ran for minutes, and the founder took it for a line with nothing going on."""
    import asyncio

    from loompa.agents.master import CLOSING_KEY, closing
    from loompa.engine import Scheduler

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    seen: list[dict[str, Any]] = []
    real_inbox = ctx.inbox

    def inbox(msg):  # the report's note: the panel still shows the close until it is out
        seen.append(closing(ctx) or {})
        return real_inbox(msg)

    ctx.inbox = inbox
    order: list[str] = []

    async def wonka(ctx_, sprint_id):  # the report is out before Wonka reads anything (SP-037)
        order.append("wonka" if any(s.get("step") == "report" for s in seen) else "too early")

    from loompa.factory_review import sessions

    with mock.patch("loompa.factory_review.after_scan", wonka):
        await Scheduler(ctx).close_sprints()
        await asyncio.gather(*sessions(ctx.slug))  # its own task: the close did not wait for it
    assert order == ["wonka"]
    steps = [
        e["payload"]["step"] for e in ctx.store.events_of_type(ctx.slug, "sprint.closing", limit=20)
    ]
    assert {"kaizen", "mutation", "health", "report"} <= set(steps)
    assert seen and seen[0]["sprint_id"] == "S-001" and seen[0]["label"] == "escrevendo o relatório"
    assert closing(ctx) is None and not ctx.store.get(CLOSING_KEY)  # done: nothing shown
    await ctx.aclose()


async def test_an_epic_is_not_counted_as_a_delivery(factory: Factory):
    """tamagotchi S-001: "4 de 5 entregues" counted S-002, split into an epic with no code of
    its own; its parts are the deliveries."""
    ctx = make_ctx(factory, dry_run=True)
    a, b, c = sprint_with_history(ctx)
    ctx.emit("story.split", story_id=a, children=[b])
    await MasterAgent(ctx).close_finished_sprints()
    report = sprint_report.load(factory.paths.reports, "S-001")
    t = report["totals"]
    assert (t["stories"], t["delivered"], t["split"]) == (3, 2, 1)
    assert next(s for s in report["stories"] if s["id"] == a)["result"] == "split"
    assert "split into an epic" in sprint_report.summary_facts(report)
    assert "dividida em épico" in (factory.paths.reports / "S-001.md").read_text()
    await ctx.aclose()


async def test_a_sprint_before_the_trace_says_not_measured(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx, traced=False)
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    report = sprint_report.measure(ctx.store, ctx.slug, sprint)
    assert report["measured"]["traced"] is False
    assert report["unplanned"]["tasks_added"] is None and report["totals"]["cuts"] is None
    assert report["totals"]["tasks_done"] == 1  # the old task events still count runs
    md = sprint_report.render_markdown(report)
    assert "não medido" in md and "rodou antes do rastro" in md
    await ctx.aclose()


async def test_the_report_says_how_many_planted_defects_the_tests_caught(factory: Factory):
    """Plan 20.18: the close's sample reaches the report, in words the founder reads."""
    from loompa.comms import audit_executive_text

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    assert "Qualidade dos testes" not in sprint_report.render_markdown(
        sprint_report.measure(ctx.store, ctx.slug, sprint)
    )
    ctx.emit("quality.mutation_sample", sprint_id="S-002", planted=5, caught=1)
    ctx.emit("quality.mutation_sample", sprint_id="S-001", planted=5, caught=4)
    md = sprint_report.render_markdown(sprint_report.measure(ctx.store, ctx.slug, sprint))
    line = next(x for x in md.splitlines() if "defeitos plantados" in x)
    assert "4 de 5" in line and audit_executive_text(line) == []
    ctx.emit("quality.mutation_sample", sprint_id="S-001", planted=0, caught=0, skipped="base_red")
    md = sprint_report.render_markdown(sprint_report.measure(ctx.store, ctx.slug, sprint))
    assert "não medido, porque a versão principal" in md
    await ctx.aclose()


async def test_the_next_sprint_is_compared_with_the_one_before(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    master = MasterAgent(ctx)
    await master.close_finished_sprints()
    d = ProductOwnerAgent(ctx).add_item("Gráfico").story_id
    master.start_sprint([d])
    ctx.store.update_story(d, stage=Stage.DONE.value)
    await master.close_finished_sprints()
    report = sprint_report.load(factory.paths.reports, "S-002")
    assert report["previous"]["id"] == "S-001" and report["previous"]["totals"]["delivered"] == 3
    assert "Comparação com o S-001" in sprint_report.render_markdown(report)
    await ctx.aclose()


def summary_says(text: str):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "master" and "Sprint report" in messages[0].content:
            return json.dumps({"summary": text})
        return dry_run_script(model, messages, tools)

    return script


async def test_the_masters_summary_is_audited(factory: Factory):
    ctx = make_ctx(factory, summary_says("Entregamos tudo; o atraso veio de /Users/x/app.py."))
    sprint_with_history(ctx)
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    _, summary = await MasterAgent(ctx).write_sprint_report(sprint)
    assert "/Users" not in summary and summary.startswith("O S-001 entregou")  # code wrote it
    good = make_ctx(factory, summary_says("O S-001 entregou as três histórias."))
    _, summary = await MasterAgent(good).write_sprint_report(sprint)
    assert summary == "O S-001 entregou as três histórias."
    await ctx.aclose()
    await good.aclose()


async def test_a_cancelled_sprint_is_reported_too(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    sprint = SprintBoard(ctx.store, ctx.slug).close("S-001", cancelled=True)
    report, _ = await MasterAgent(ctx).write_sprint_report(sprint)
    assert report["sprint"]["status"] == "cancelled"
    assert (factory.paths.reports / "S-001.md").is_file()
    await ctx.aclose()


def test_the_sprints_tab_and_the_card_marker(client):
    ctx = client.app.state.hub.get("demo-hq").ctx
    a, _, _ = sprint_with_history(ctx)
    listed = client.get(f"{BASE}/sprints").json()
    assert listed[0]["id"] == "S-001" and listed[0]["totals"]["stories"] == 3
    live = client.get(f"{BASE}/sprints/S-001/report").json()  # still running: measured now
    assert (
        live["saved"] is False
        and live["summary"] == ""
        and "# Relatório do S-001" in live["markdown"]
    )
    cards = [c for col in client.get(f"{BASE}/overview").json()["columns"] for c in col["stories"]]
    assert next(c for c in cards if c["id"] == a)["sprint_id"] == "S-001"
    assert client.get(f"{BASE}/stories/{a}").json()["sprints"] == ["S-001"]
    assert client.get(f"{BASE}/sprints/SP-404/report").status_code == 404


def test_the_cli_prints_and_saves_the_report(factory: Factory):
    import asyncio

    from loompa.cli import ops
    from loompa.cli.main import app

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    SprintBoard(ctx.store, ctx.slug).close("S-001")
    asyncio.run(ctx.aclose())
    reopen = lambda *_a, **_k: Factory.open(Path(factory.paths.root))  # noqa: E731
    with mock.patch.object(ops, "resolve_factory", reopen):
        r = CliRunner().invoke(app, ["sprint", "report", "--dry-run"], env={"COLUMNS": "160"})
    assert r.exit_code == 0, r.output
    assert "Relatório do S-001" in r.output and "Resumo executivo" in r.output
    assert (factory.paths.reports / "S-001.json").is_file()


async def test_a_story_retired_as_covered_is_not_reported_as_returned_work(factory: Factory):
    """tamagotchi SP-005: S-034/S-035 left the sprint and were retired as covered by S-033; the
    report counted them as returned to the backlog and the summary said the goal was missed."""
    ctx = make_ctx(factory, dry_run=True)
    a, b, c = sprint_with_history(ctx)
    po = ProductOwnerAgent(ctx)
    x = po.add_item("Ações de cuidado").story_id
    board = SprintBoard(ctx.store, ctx.slug)
    board.add(x, "S-001")
    board.withdraw(x)
    ctx.emit("sprint.adjusted", sprint_id="S-001", joined=[], withdrawn=[x], restarted=[])
    ctx.store.update_story(x, stage=Stage.CANCELLED.value)
    ctx.emit("backlog.retired", story_id=x, reason="coberta pela S-001")
    await MasterAgent(ctx).close_finished_sprints()
    report = sprint_report.load(factory.paths.reports, "S-001")
    assert next(s for s in report["stories"] if s["id"] == x)["result"] == "retired"
    assert report["totals"]["withdrawn"] == 0 and report["totals"]["retired"] == 1
    assert "NOT missing work" in sprint_report.summary_facts(report)
    md = (factory.paths.reports / "S-001.md").read_text()
    assert "aposentada (coberta pela S-001)" in md and "Devolvidas ao backlog" not in md
    await ctx.aclose()


async def test_a_pause_while_a_sprint_closes_never_leaves_it_without_its_report(factory: Factory):
    """SP-010 (06/10): the founder paused as the last story merged; the summary's model call
    raised the pause, which went past every `except Exception`, and the sprint stayed closed
    with no report and no inbox note."""
    ctx = make_ctx(factory, summary_says("O S-001 entregou as três histórias."))
    sprint_with_history(ctx)
    ctx.router.holding = True  # the pause: no new model call starts
    await MasterAgent(ctx).close_finished_sprints()
    report = sprint_report.load(factory.paths.reports, "S-001")
    assert report is not None and report["summary"].startswith("O S-001 entregou")  # in code
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.title == "Sprint S-001 concluído"]
    assert len(notes) == 1
    await ctx.aclose()


async def test_a_close_cut_short_is_reported_on_the_next_pass(factory: Factory):
    from loompa.agents.master import REPORT_PENDING

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    SprintBoard(ctx.store, ctx.slug).close("S-001")  # closed, then the process died
    ctx.store.set(REPORT_PENDING + "S-001", "1")
    master = MasterAgent(ctx)
    await master.close_finished_sprints()
    assert sprint_report.load(factory.paths.reports, "S-001") is not None
    await master.close_finished_sprints()  # owed once: no second note
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.title == "Sprint S-001 concluído"]
    assert len(notes) == 1
    await ctx.aclose()


async def test_a_close_killed_during_the_kaizen_batch_still_owes_its_report(factory: Factory):
    """tamagotchi SP-020 (16/10): the engine was restarted while the close's Kaizen batch was
    judging; the sprint stayed closed with no report, no health scan and no inbox note, because
    the report was marked owed only after the batch."""
    import asyncio

    from loompa.agents import master as master_mod
    from loompa.agents.kaizen import KaizenAgent

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)

    async def killed(self, sprint_id=""):
        raise asyncio.CancelledError  # the process going away, past every `except`

    with mock.patch.object(KaizenAgent, "close_batch", killed):
        try:
            await MasterAgent(ctx).close_finished_sprints()
        except asyncio.CancelledError:
            pass
    assert SprintBoard(ctx.store, ctx.slug).get("S-001").status == "closed"
    assert ctx.store.get(master_mod.REPORT_PENDING + "S-001")  # still owed
    batches: list[str] = []

    async def judged(self, sprint_id=""):
        batches.append(sprint_id)
        return {}

    with (
        mock.patch.object(master_mod, "REPORT_STALE_S", -1.0),  # the dead pass's claim is stale
        mock.patch.object(KaizenAgent, "close_batch", judged),
    ):
        await MasterAgent(ctx).close_finished_sprints()
    assert batches == ["S-001"]  # the next pass judges the batch again
    assert sprint_report.load(factory.paths.reports, "S-001") is not None
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.title == "Sprint S-001 concluído"]
    assert len(notes) == 1
    await ctx.aclose()


async def test_a_summary_that_denies_a_measured_fact_is_replaced(factory: Factory):
    """SP-010: 'nenhum retrabalho nem espera pelo fundador' over 1h32 of founder wait."""
    ctx = make_ctx(factory, summary_says("Tudo certo, sem bloqueios nem espera pelo fundador."))
    sprint_with_history(ctx)
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    report, summary = await MasterAgent(ctx).write_sprint_report(sprint)
    assert report["totals"]["blocks"] > 0
    assert summary.startswith("O S-001 entregou")  # the summary written in code
    assert sprint_report.denies_facts(report, "Houve 1 bloqueio e nenhum retrabalho.") == (
        ["rework"] if report["totals"]["rework"] else []
    )
    await ctx.aclose()


async def test_two_passes_closing_the_same_sprint_send_one_report(factory: Factory):
    """ADR-0036 §10, tamagotchi SP-011 and SP-012: two "Sprint concluído" notes 11 and 35 seconds
    apart, with different texts; the second pass found the report still owed while the first was
    writing it."""
    import asyncio

    from loompa.agents.master import REPORT_PENDING

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    SprintBoard(ctx.store, ctx.slug).close("S-001")
    ctx.store.set(REPORT_PENDING + "S-001", "1")
    real = MasterAgent.write_sprint_report

    async def slow(self, *a, **kw):  # the summary's model call takes a while
        await asyncio.sleep(0.05)
        return await real(self, *a, **kw)

    with mock.patch.object(MasterAgent, "write_sprint_report", slow):
        await asyncio.gather(
            MasterAgent(ctx).close_finished_sprints(), MasterAgent(ctx).close_finished_sprints()
        )
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.title == "Sprint S-001 concluído"]
    assert len(notes) == 1
    await ctx.aclose()


def test_a_claim_has_exactly_one_winner():
    from loompa.store import Store

    store = Store(":memory:")
    store.set("k", "1")
    assert store.claim("k", "1", "writing:a") is True
    assert store.claim("k", "1", "writing:b") is False and store.get("k") == "writing:a"


async def test_a_sprint_started_without_a_goal_gets_one_from_its_stories(factory: Factory):
    """SP-013 started with an empty goal after "vamos ao próximo sprint!"."""
    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    a, b = (po.add_item(t).story_id for t in ("Tornar o jogo um PWA", "Gerar link."))
    sprint = MasterAgent(ctx).start_sprint([a, b], goal="  ")
    assert sprint.goal == "Entregar: Tornar o jogo um PWA e Gerar link."
    await ctx.aclose()


def test_the_summary_in_code_counts_right_and_says_when_the_computer_slept():
    report = {
        "sprint": {"id": "SP-011", "goal": "Esvaziar o backlog (S-058, S-064 e S-059)."},
        "totals": {
            "delivered": 4,
            "stories": 4,
            "duration_s": 36120,
            "asleep_s": 26340,
            "active_s": 9780,
            "cost_per_delivered_usd": 0.134,
            "joined": 1,
            "rework": 1,
            "escalations": 0,
            "founder_wait_s": 0,
        },
    }
    text = sprint_report.fallback_summary(report)
    assert "(S-058, S-064 e S-059)." in text and ".." not in text
    assert "1 história entrou no meio do sprint" in text and "Houve 1 retrabalho." in text
    assert "O computador ficou dormindo 7h19 desse tempo; ativo, foram 2h43." in text


def test_a_storys_time_leaves_out_its_waits_and_the_sleep():
    """tamagotchi S-017 (13/10): "S-105 took longest, 11h48", the whole sprint; it waited ~4h for
    S-103 and ~4h for a Mac asleep, and worked about 1h15."""
    from loompa.sprints import Sprint
    from loompa.store import Store

    def ev(at: str, type_: str, **payload: Any) -> dict[str, Any]:
        return {"created_at": f"2026-10-14T{at}:00+00:00", "type": type_, "payload": payload}

    store = Store(":memory:")
    store.upsert_story({"id": "S-105", "factory": "f", "title": "Junção", "stage": "DONE"})
    evs = [
        ev("00:00", "story.stage", stage="SPEC"),
        ev("00:10", "story.waiting", pending=["S-103"]),
        ev("04:10", "story.stage", stage="PLAN", node="gate_open"),  # 4h waiting for S-103
        ev("05:00", "story.stage", stage="DEV"),
        ev("07:00", "story.stage", stage="DONE"),
    ]
    slept = [ev(f"0{h}:30", "engine.slept", minutes=30, running=["S-105"]) for h in (5, 6)]
    slept.append(ev("06:45", "engine.slept", minutes=30, running=["S-999"]))  # not this story
    sprint = Sprint(id="SP-017", factory="f", story_ids=["S-105"])
    s = sprint_report._story(
        store, "S-105", sprint, evs, [], planned=True, end=evs[-1]["created_at"],
        traced=True, split_children=set(), slept=slept,
    )  # fmt: skip
    assert s["wall_s"] == 7 * 3600
    assert s["dependency_wait_s"] == 4 * 3600 and s["asleep_s"] == 3600
    assert s["active_s"] == 2 * 3600
    # tamagotchi SP-036: SF-054 showed "17h11 of work", ten hours of it the line paused; a
    # restart comes back paused, so only `engine.resumed` ends the pause
    held = sprint_report.paused_windows(
        [
            ev("05:00", "engine.paused"),
            ev("05:20", "engine.started"),
            ev("05:30", "engine.resumed"),
            ev("06:50", "engine.paused"),
        ],
        end="2026-10-14T08:00:00+00:00",
    )
    s = sprint_report._story(
        store, "S-105", sprint, evs, [], planned=True, end=evs[-1]["created_at"],
        traced=True, split_children=set(), slept=slept, paused=held,
    )  # fmt: skip
    assert s["paused_s"] == 40 * 60 and s["active_s"] == 2 * 3600 - 40 * 60


def test_a_summary_that_claims_the_goal_is_refused():
    for text in (
        "A meta foi atingida: a suíte deixou de sustentar regra de fábrica.",
        "Cumprimos a meta do sprint com 4 entregas.",
        "O sprint alcançou o objetivo.",
    ):
        assert sprint_report.claims_goal(text), text
    assert not sprint_report.claims_goal(
        "Entregamos as 4 histórias; a meta era o jogo voltar a abrir offline."
    )


def test_the_report_counts_the_lines_the_delivered_stories_changed(tmp_path: Path):
    import subprocess

    from loompa.store import Store

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "sw.js").write_text("a\n")
    git("add", "-A")
    git("commit", "-qm", "base")
    (tmp_path / "sw.js").write_text("b\nc\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "sw.test.js").write_text("1\n2\n3\n")
    git("add", "-A")
    git("commit", "-qm", "story")
    store = Store(":memory:")
    store.upsert_story(
        {"id": "SB-001", "factory": "f", "title": "x", "stage": "DONE",
         "state": {"merged_sha": git("rev-parse", "HEAD")}}
    )  # fmt: skip
    lines = sprint_report.lines_changed(tmp_path, [{"id": "SB-001", "result": "delivered"}], store)
    assert lines == {"product_added": 2, "product_removed": 1, "tests_added": 3, "tests_removed": 0}


async def test_kaizen_cards_filed_right_after_the_close_count_for_the_sprint(factory: Factory):
    """tamagotchi SP-018 (14/10): the last delivery's Kaizen batch filed two cards four minutes
    after the close, and the report counted one new card instead of three."""
    from datetime import UTC, datetime, timedelta

    from loompa.sprints import Sprint

    ctx = make_ctx(factory, dry_run=True)
    sprint_with_history(ctx)
    closed = (datetime.now(UTC) - timedelta(minutes=4)).isoformat()
    ctx.store._x("UPDATE sprints SET status='closed', closed_at=? WHERE id='S-001'", (closed,))
    late = ProductOwnerAgent(ctx).add_item("[Oportunidade] copiar o resumo", origin="kaizen")
    ctx.emit("kaizen.learning", story_id=None, kind="opportunity", title="x",
             created_story_id=late.story_id)  # fmt: skip
    ProductOwnerAgent(ctx).add_item("Pedido de outro sprint")  # not Kaizen: not counted
    sprint = Sprint.model_validate(ctx.store.get_sprint("S-001"))
    report = sprint_report.measure(ctx.store, ctx.slug, sprint, previous=False)
    origins = [c["origin"] for c in report["later"]["cards"]]
    assert origins.count("kaizen") == 2 and late.story_id in {c["id"] for c in report["later"]["cards"]}
    assert len(origins) == 2
    await ctx.aclose()
