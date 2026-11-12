"""The factory's self-diagnosis (Fase 8.3 and 8.4). No network."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from loompa.agents import MasterAgent
from loompa.cli.main import app as cli
from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
from loompa.engine import Scheduler
from loompa.factory import Factory
from loompa.factory_health import HealthBook, Window, detect, export_markdown, hub_book
from loompa.sprints import SprintBoard
from loompa.store import Store
from test_dashboard import client  # noqa: F401
from test_engine import factory, make_ctx  # noqa: F401

runner = CliRunner(env={"COLUMNS": "220"})
BASE = "/api/factories/demo-hq"
T0 = "2026-10-01T10:00:00+00:00"
T1 = "2026-10-01T20:00:00+00:00"


def ev(i: int, type_: str, story: str | None = None, **payload) -> dict:
    return {
        "id": i,
        "story_id": story,
        "agent": "",
        "type": type_,
        "payload": payload,
        "created_at": T0,
    }


def window(tmp_path: Path, events=(), usage=(), messages=(), **kw) -> Window:
    return Window(
        slug="f",
        root=tmp_path,
        since=T0,
        until=T1,
        events=list(events),
        usage=list(usage),
        messages=list(messages),
        **kw,
    )


def by_signal(findings) -> dict:
    return {f.signal: f for f in findings}


def test_signals_measure_what_sprint_one_found(tmp_path: Path):
    """The thresholds come from contas Sprint 1: finished tasks never passed 4 repeats, the judge
    took 15-21 min on the stories the founder noticed, a self-check failing 8-10 times."""
    events = [
        *(ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(1, 4)),
        ev(4, "llm.cut", "S-001", model="m2", role="worker"),  # one cut is not a pattern
        ev(5, "story.task_unfinished", "S-030", task=3, ended_by="limit"),
        ev(6, "worker.task", "S-030", task=3, repeats=22, ended_by="limit", tool_calls=47),
        ev(7, "worker.task", "S-031", task=2, repeats=4, ended_by="done", tool_calls=30),
        ev(8, "worker.task_finished", "S-031", task=5, duration_s=35 * 60),
        *(ev(10 + i, "worker.dod_incomplete", "S-005") for i in range(3)),
        ev(20, "worker.dod_incomplete", "S-006"),
        *(ev(30 + i, "worktree.sync_failed", "S-007") for i in range(2)),
        ev(40, "story.stalled", "S-031", silent_min=50, last_event="tool.call"),
        *(ev(50 + i, "backlog.duplicate", None, title="gastos.json deixado") for i in range(4)),
        *(ev(60 + i, "tool.call", "S-001", tool="read_file", tokens=900) for i in range(3)),
        ev(70, "tool.call", "S-001", tool="search", tokens=100),
    ]
    usage = [
        {
            "story_id": "S-002",
            "role": "inspector",
            "model": "m",
            "duration_ms": 21 * 60000,
            "cost_usd": 0.1,
        },
        {
            "story_id": "S-003",
            "role": "inspector",
            "model": "m",
            "duration_ms": 5 * 60000,
            "cost_usd": 0.1,
        },
        {
            "story_id": "S-002",
            "role": "worker",
            "model": "m",
            "duration_ms": 1000,
            "cost_usd": 1.0,
            "finish_reason": "length",
        },
    ]
    question = FounderMessage(
        factory="f",
        kind=MessageKind.DECISION,
        title="Remover o worktree?",
        context="c",
        options=[Option(key="a", label="Rodar o checklist T1")],
    )
    found = by_signal(detect(window(tmp_path, events, usage, [question])))
    assert found["llm.cuts"].key == "m1/worker" and found["llm.cuts"].impact["calls"] == 3
    assert found["worker.task_limit"].stories == ["S-030"]
    assert found["worker.task_limit"].evidence[0]["command"] == "loompa trace S-030 --task 3"
    # the cut task emitted both events: counted once, with its calls
    assert len(found["worker.task_limit"].evidence) == 1
    assert found["worker.task_limit"].evidence[0]["calls"] == 47
    assert found["worker.repeats"].stories == ["S-030"]  # S-031's 4 repeats are normal
    assert found["inspector.slow"].stories == ["S-002"]
    assert found["worker.slow_task"].evidence[0]["minutes"] == 35.0
    assert found["worker.dod"].stories == ["S-005"]
    assert found["worktrees.sync"].severity == "high"
    assert found["scheduler.stalled"].impact["minutes"] == 50.0
    assert "4x" in found["kaizen.duplicates"].detail
    # expected, not findings (plan 8.6.3): the Worker holding the cost, read_file the tokens
    assert "finance.role_share" not in found and "finance.tool_share" not in found
    assert set(found["comms.jargon"].evidence[0]["words"]) == {"worktree", "checklist", "t1"}
    assert detect(window(tmp_path)) == []  # a quiet window finds nothing
    assert found["worker.task_limit"].signature == "worker.task_limit:limit"


def test_a_trace_shows_rereads_and_an_ignored_guard_provisionally(tmp_path: Path):
    traces = tmp_path / ".loompa" / "traces"
    traces.mkdir(parents=True)
    spans = [
        {
            "t": "span",
            "id": "t1",
            "parent": None,
            "story": "S-031",
            "kind": "task",
            "name": "T5",
            "start": T0,
            "attrs": {"task": 5},
        }
    ]
    for i in range(4):
        spans.append(
            {
                "t": "span",
                "id": f"x{i}",
                "parent": "t1",
                "story": "S-031",
                "kind": "tool",
                "name": "read_file",
                "start": T0,
                "attrs": {
                    "args": {"path": "app.py"},
                    **({"note": "you read this already"} if i == 1 else {}),
                },
            }
        )
    (traces / "S-031.jsonl").write_text("\n".join(json.dumps(s) for s in spans))
    found = by_signal(detect(window(tmp_path, [ev(1, "worker.task", "S-031", repeats=0)])))
    assert found["trace.rereads"].provisional and found["trace.rereads"].evidence[0]["times"] == 4
    assert found["trace.guard_ignored"].impact["calls"] == 2  # two more reads after the warning


def test_the_hub_keeps_the_trend_and_confirms_a_fix(tmp_path: Path):
    book = HealthBook(tmp_path)
    cut = [ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(3)]
    w1 = window(tmp_path, cut, sprint_id="SP-001")
    first = book.record("contas", w1, detect(w1))
    assert first["new"] == ["llm.cuts:m1/worker"]
    assert book.resolve("llm.cuts:m1/worker", "abc1234")
    later = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    w2 = Window(slug="f", root=tmp_path, since=later, until=later, sprint_id="SP-002")
    assert book.record("contas", w2, detect(w2))["confirmed"] == ["llm.cuts:m1/worker"]
    # back in all six stories of a window: the fix did not work (six, enough to tell)
    six = [ev(i, "llm.cut", f"S-00{i}", model="m1", role="worker") for i in range(1, 7)]
    w3 = Window(
        slug="f", root=tmp_path, since=later, until=later + "Z", sprint_id="SP-003", events=six
    )
    assert book.record("contas", w3, detect(w3))["back"] == ["llm.cuts:m1/worker"]
    (row,) = book.findings(status="open")
    assert row["status"] == "open" and [t["seen"] for t in row["trend"]] == [True, False, True]
    assert row["factories"] == ["contas"] and row["evidence"]
    md = export_markdown(book.findings(status=None))
    assert "llm.cuts:m1/worker" in md and "loompa trace S-001" in md
    assert "visto em: contas SP-001, contas SP-003" in md  # the sprints, not the scan day


async def test_a_sprint_close_scans_the_factory_and_the_report_points_to_it(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    master = MasterAgent(ctx)
    await master.meeting("Página de login")
    master.start_sprint()
    await Scheduler(ctx).run()
    (msg,) = [m for m in ctx.store.list_messages(factory.slug, "pending") if m.kind == "delivery"]
    msg.title = "Revise o merge do worktree"  # jargon the founder should never have read
    ctx.store.put_message(msg)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="approve"))
    assert SprintBoard(ctx.store, factory.slug).get("S-001").status == "closed"
    scans = hub_book().scans(factory.slug)
    assert len(scans) == 1 and scans[0]["sprint_id"] == "S-001"
    report = json.loads((factory.paths.reports / "S-001.json").read_text())
    assert any(f["signature"] == "comms.jargon:jargon" for f in report["factory"])
    assert "Achados da fábrica neste sprint" in (factory.paths.reports / "S-001.md").read_text()
    await ctx.aclose()


def test_the_cli_lists_shows_resolves_and_exports(git_repo: Path, hub, monkeypatch, tmp_path):
    monkeypatch.chdir(git_repo)
    assert runner.invoke(cli, ["init", ".", "--yes", "--name", "Saude"]).exit_code == 0
    w = window(tmp_path, [ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(3)])
    hub_book().record("saude", w, detect(w))
    r = runner.invoke(cli, ["factory-health"])
    assert r.exit_code == 0 and "llm.cuts:m1/worker" in r.stdout
    r = runner.invoke(cli, ["factory-health", "show", "llm.cuts"])
    assert r.exit_code == 0 and "loompa trace S-001" in r.stdout
    r = runner.invoke(cli, ["factory-health", "resolve", "llm.cuts", "--commit", "abc1234"])
    assert r.exit_code == 0 and "resolvido" in r.stdout
    assert "Nenhum achado aberto" in runner.invoke(cli, ["factory-health"]).stdout
    out = tmp_path / "factory-improvements.md"
    assert runner.invoke(cli, ["factory-health", "--all", "--export", str(out)]).exit_code == 0
    assert "abc1234" in out.read_text()
    r = runner.invoke(cli, ["factory-health", "scan", "--dry-run"])
    assert r.exit_code == 0 and "achados" in r.stdout


def test_the_api_serves_the_factory_tab_and_product_findings(client: TestClient, git_repo: Path):  # noqa: F811
    w = Window(
        slug="demo-hq",
        root=Path("."),
        since=T0,
        until=T1,
        events=[ev(1, "story.stalled", "S-001", silent_min=12)],
    )
    hub_book().record("demo-hq", w, detect(w))
    r = client.get("/api/factory-health")
    (row,) = r.json()["findings"]
    assert row["signature"] == "scheduler.stalled:stalled" and r.json()["scans"]
    assert (
        client.post(
            f"/api/factory-health/{row['signature']}/resolve", json={"commit": "x1"}
        ).status_code
        == 200
    )
    assert client.get("/api/factory-health").json()["findings"] == []
    assert client.post(f"/api/factory-health/{row['signature']}/reopen").status_code == 200
    assert client.post(f"{BASE}/factory-health/scan", json={}).status_code == 200

    store = Store(git_repo / ".loompa" / "state.db")  # what the Kaizen loop caught today
    for title in ("gastos.json deixado na raiz", "Gastos.JSON deixado na raiz!", "Validar datas"):
        store.add_learning(story_id="S-001", kind="tech_debt", title=title)
    store.close()
    found = client.get(f"{BASE}/product-findings").json()
    assert sorted(f["title"] for f in found) == ["Validar datas", "gastos.json deixado na raiz"]
    assert client.get(f"{BASE}/overview").json()["kaizen_today"] == 2


def test_a_runaway_and_a_slow_model_in_a_role_are_found(tmp_path: Path):
    """contas Sprint 2: as Product Owner, deepseek-v4-flash-0731 looped or hit the ceiling on most
    calls (mean ~9 min) while ling-3.0-flash answered in about a minute."""
    events = [
        ev(1, "llm.loop", "S-044", model="ds", role="product_owner"),
        ev(2, "llm.fallthrough", "S-044", model="ds", role="product_owner", reason="cut"),
        ev(3, "llm.fallthrough", "S-045", model="ds", role="worker", reason="error"),
    ]
    usage = [
        {"story_id": "S-044", "role": "product_owner", "model": m, "duration_ms": s * 1000}
        for m, s in [
            ("ds", 600),
            ("ds", 500),
            ("ds", 640),
            ("ling", 60),
            ("ling", 80),
            ("ling", 70),
        ]
    ]
    found = by_signal(detect(window(tmp_path, events, usage)))
    assert (
        found["llm.runaway"].key == "ds/product_owner" and found["llm.runaway"].impact["calls"] == 2
    )
    slow = found["llm.slow_model"]
    assert slow.key == "ds/product_owner" and "contra 70 s de ling" in slow.detail


def test_a_model_in_a_lifted_tier_is_not_slow_against_the_tier_below(tmp_path: Path):
    """tamagotchi SP-034: the inspector ran mimo-pro at tier 1 on COMPLEX stories (~400 s) and
    mimo-flash at tier 2 on the others (~50 s); a different tier is not the same slot."""
    usage = [
        {"story_id": "S-1", "role": "inspector", "model": m, "tier": t, "duration_ms": s * 1000}
        for m, t, s in [("pro", "tier1", 400)] * 3 + [("flash", "tier2", 50)] * 3
    ]
    assert "llm.slow_model" not in by_signal(detect(window(tmp_path, [], usage)))


def test_a_salvaged_task_is_not_counted_as_cut(tmp_path: Path):
    """Plan 8.6.1: a run stopped by the limit that was done anyway (2595d1f) is finished. Only
    the run it saved is discounted: an earlier cut run of the same task still counts."""
    saved_only = [
        ev(1, "worker.task", "S-041", task=7, ended_by="limit", tool_calls=69),
        ev(2, "worker.salvaged", "S-041", task=7, ended_by="limit"),
    ]
    assert "worker.task_limit" not in by_signal(detect(window(tmp_path, saved_only)))

    mixed = [
        ev(1, "worker.task", "S-045", task=1, ended_by="limit", tool_calls=55),
        ev(2, "story.task_unfinished", "S-045", task=1),
        ev(3, "worker.task", "S-041", task=7, ended_by="limit", tool_calls=40),
        ev(4, "worker.task", "S-041", task=7, ended_by="limit", tool_calls=69),
        ev(5, "worker.salvaged", "S-041", task=7, ended_by="limit"),
    ]
    found = by_signal(detect(window(tmp_path, mixed)))["worker.task_limit"]
    assert [(e["story"], e["calls"]) for e in found.evidence] == [("S-045", 55), ("S-041", 40)]
    assert "1 pararam no limite já prontas" in found.detail


def test_a_fix_is_judged_over_enough_stories_against_windows_before_its_commit(
    tmp_path: Path, monkeypatch
):
    """tamagotchi SP-044..048: 7c65261 was committed on 02/11 and marked a week later, so the
    sprints of that week, already fixed, were read as "before"; and with 2 to 4 stories a
    sprint, one story moved the rate from 0.33 to 0.67 and reopened fixes that had worked."""
    import loompa.factory_health as fh

    book = HealthBook(tmp_path)
    sig = "llm.cuts:m1/worker"
    monkeypatch.setattr(fh, "commit_time", lambda commit: "2026-10-10T00:00:00.000+00:00")

    def scan(since: str, until: str, touched: int, stories: int):
        events = [
            *(ev(100 * k + i, "llm.cut", f"S-{since[5:10]}-{k}", model="m1", role="worker")
              for k in range(touched) for i in range(3)),
            *(ev(9000 + k, "worker.task", f"S-{since[5:10]}-o{k}") for k in range(stories - touched)),
        ]  # fmt: skip
        w = Window(slug="f", root=tmp_path, since=since, until=until, events=events)
        return book.record("tamagotchi", w, detect(w))

    scan("2026-10-01T00:00:00+00:00", "2026-10-02T00:00:00+00:00", 1, 3)
    scan("2026-10-03T00:00:00+00:00", "2026-10-04T00:00:00+00:00", 1, 3)
    # the week between the commit and the mark: neither before nor after
    scan("2026-10-11T00:00:00+00:00", "2026-10-12T00:00:00+00:00", 2, 3)
    assert book.resolve(sig, "7c65261")
    assert book.get(sig)["fixed_at"] == "2026-10-10T00:00:00.000+00:00"
    after = datetime.now(UTC) + timedelta(days=1)

    def at(hours: int) -> str:
        return (after + timedelta(hours=hours)).isoformat()

    # one story of two: 0.5 against 0.33 before, but two stories say nothing yet
    assert scan(at(0), at(1), 1, 2)["pending"] == [sig]
    row = book.get(sig)
    assert row["status"] == "resolved" and row["effect"] == ""
    scan(at(2), at(3), 0, 4)  # absent from a sprint of four
    # one of two again: 2 of 8 stories after the fix against 2 of 6 before
    changes = scan(at(4), at(5), 1, 2)
    assert changes["reduced"] == [sig] and not changes["back"]
    row = book.get(sig)
    assert row["status"] == "resolved" and row["effect"] == "0.33>0.25"
    # a fix that did not work still reopens, over enough stories
    changes = scan(at(6), at(7), 6, 6)
    assert changes["back"] == [sig] and book.get(sig)["status"] == "open"


def test_a_finding_absent_from_two_scans_vanishes_and_comes_back(tmp_path: Path):
    """Plan 8.6.9: one-off findings (S-001's red base) stayed open forever, and marking them
    with a commit would invent the fix. Absent twice in a row in the same factory: vanished."""
    book = HealthBook(tmp_path)
    cut = [ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(3)]
    sig = "llm.cuts:m1/worker"

    def scan(slug: str, sprint: str, events=()):
        w = window(tmp_path, events, sprint_id=sprint)
        return book.record(slug, w, detect(w))

    assert scan("contas", "SP-001", cut)["new"] == [sig]
    assert scan("tamagotchi", "SP-001")["vanished"] == []  # never seen there
    assert scan("contas", "SP-002")["vanished"] == []  # absent once
    assert scan("contas", "SP-003")["vanished"] == [sig]
    assert book.findings(status="open") == []
    (row,) = book.findings(status=None)
    assert row["status"] == "vanished" and not row["resolved_commit"]
    assert "sumiu sem correção" in export_markdown([row])
    assert scan("contas", "SP-004", cut)["back"] == [sig]
    assert book.findings(status="open")[0]["status"] == "open"


def test_a_finding_still_seen_elsewhere_does_not_vanish(tmp_path: Path):
    book = HealthBook(tmp_path)
    cut = [ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(3)]
    for slug, sprint, events in [
        ("contas", "SP-001", cut),
        ("contas", "SP-002", ()),
        ("tamagotchi", "SP-001", cut),
        ("contas", "SP-003", ()),
    ]:
        w = window(tmp_path, events, sprint_id=sprint)
        assert book.record(slug, w, detect(w))["vanished"] == []


def test_a_hypothesis_is_dated_and_rewritten_when_the_evidence_moves(tmp_path: Path):
    """Plan 8.6.2: the Ops hypothesis was written once and kept citing an old sprint's numbers."""
    book = HealthBook(tmp_path)
    sig = "llm.cuts:m1/worker"

    def cuts(n: int, sprint: str):
        w = window(
            tmp_path,
            [ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(n)],
            sprint_id=sprint,
        )
        return book.record("contas", w, detect(w))

    assert cuts(3, "SP-001")["new"] == [sig]
    book.annotate({sig: {"hypothesis": "h", "fix": "f"}}, window="SP-001")
    assert cuts(3, "SP-002")["changed"] == []  # same numbers: the hypothesis stands
    assert cuts(5, "SP-003")["changed"] == [sig]
    (row,) = book.findings()
    assert row["hypothesis_window"] == "SP-001" and row["hypothesis_at"]
    assert f"hipótese (escrita em {row['hypothesis_at'][:10]}, SP-001): h" in export_markdown([row])


def test_an_old_hub_database_gains_the_new_columns(tmp_path: Path):
    import sqlite3

    from loompa.factory_health import SCHEMA

    old = SCHEMA.replace("    scan_id INTEGER,\n", "")
    conn = sqlite3.connect(tmp_path / "factory_health.db")
    conn.executescript(old)
    conn.execute(
        "INSERT INTO scans (factory, sprint_id, window_start, window_end, found, at) "
        "VALUES ('contas', 'SP-001', 'a', 'b', 1, '2026-10-01T00:00:00.000+00:00')"
    )
    conn.execute(
        "INSERT INTO sightings (signature, factory, sprint_id, window_start, window_end, "
        "finding_json, seen_at) VALUES ('x', 'contas', 'SP-001', 'a', 'b', '{}', "
        "'2026-10-01T00:00:00.000+00:00')"
    )
    conn.commit()
    conn.close()
    with HealthBook(tmp_path)._conn() as c:
        assert c.execute("SELECT scan_id FROM sightings").fetchone()[0] == 1


def test_severity_comes_from_the_measured_impact(tmp_path: Path):
    """Plan 8.6.3: "raciocínio sem fim" was always high with two calls and the fall-through
    working; a signal without a measured impact keeps its own severity."""
    two = [
        ev(1, "llm.loop", "S-044", model="ds", role="product_owner"),
        ev(2, "llm.loop", "S-044", model="ds", role="product_owner"),
    ]
    assert by_signal(detect(window(tmp_path, two)))["llm.runaway"].severity == "low"
    stalled = [ev(1, "story.stalled", "S-031", silent_min=70)]
    assert by_signal(detect(window(tmp_path, stalled)))["scheduler.stalled"].severity == "high"
    sync = [ev(i, "worktree.sync_failed", "S-007") for i in range(2)]
    found = by_signal(detect(window(tmp_path, sync)))["worktrees.sync"]
    assert found.severity == "high" and found.impact == {"times": 2}


def test_reads_per_task_against_the_baseline_and_a_role_that_is_not_the_worker(tmp_path: Path):
    def read(i: int) -> dict:
        return {
            **ev(i, "tool.call", "S-001", tool="read_file", tokens=10),
            "agent": "Worker Loompa",
        }

    tasks = [ev(900, "worker.task", "S-001", task=1), ev(901, "worker.task", "S-001", task=2)]
    calm = by_signal(detect(window(tmp_path, [*tasks, *(read(i) for i in range(40))])))
    assert "worker.reads_per_task" not in calm
    busy = [*tasks, *(read(i) for i in range(70))]
    found = by_signal(detect(window(tmp_path, busy)))["worker.reads_per_task"]
    assert found.impact["calls"] == 20 and "35 leituras por tarefa" in found.detail
    usage = [
        {"story_id": "S-1", "role": "inspector", "model": "m", "cost_usd": 0.9},
        {"story_id": "S-1", "role": "worker", "model": "m", "cost_usd": 0.1},
    ]
    assert by_signal(detect(window(tmp_path, usage=usage)))["finance.role_share"].key == "inspector"


def test_only_the_record_of_a_merged_story_counts_as_unrecorded(git_repo: Path):
    """Plan 8.6.5: the founder's `config.yaml` and the spec of a story in flight are not the
    factory forgetting to record; the spec of a merged story left out of git is."""
    import subprocess

    loompa = git_repo / ".loompa"
    for rel in ("config.yaml", "specs/S-001/spec.md", "specs/S-002/spec.md"):
        (loompa / rel).parent.mkdir(parents=True, exist_ok=True)
        (loompa / rel).write_text("x\n")
    (loompa / "decisions").mkdir()
    (loompa / "decisions" / "0003-s-001-login.md").write_text("adr\n")
    subprocess.run(["git", "add", ".loompa/config.yaml"], cwd=git_repo, check=True)
    stories = {
        "S-001": {"stage": "DONE", "state_json": json.dumps({"merged_sha": "abc"})},
        "S-002": {"stage": "DEV", "state_json": "{}"},
    }
    found = by_signal(detect(window(git_repo, stories=stories)))["factory.loompa_dirty"]
    assert found.evidence[0]["files"] == [
        ".loompa/decisions/0003-s-001-login.md",
        ".loompa/specs/S-001/spec.md",
    ]
    # tamagotchi (02/11): every kind of story id, a cancelled story and approved screens count
    # too; the signal saw none of SF-/SR-/SX- and 350 files piled up
    for rel in ("specs/SF-036/spec.md", "design/SX-001/approved/manifest.json"):
        (loompa / rel).parent.mkdir(parents=True, exist_ok=True)
        (loompa / rel).write_text("x\n")
    stories |= {"SF-036": {"stage": "CANCELLED"}, "SX-001": {"stage": "DONE"}}
    found = by_signal(detect(window(git_repo, stories=stories)))["factory.loompa_dirty"]
    assert {".loompa/specs/SF-036/spec.md", ".loompa/design/SX-001/approved/manifest.json"} <= set(
        found.evidence[0]["files"]
    )


async def test_the_audit_and_the_detector_share_one_jargon_list(factory: Factory):
    """Plan 8.6.7: a S-041 option said "versão guardada no branch" after the detector already
    knew the word and the founder-text audit did not."""
    from loompa.comms import audit_executive_text
    from loompa.comms.executive import TECH_WORDS

    for pattern in TECH_WORDS:
        word = pattern.replace(r"\b", "").split("(")[0].replace("?", "")
        assert audit_executive_text(f"a {word} b"), word
        assert by_signal(detect(window(Path("."), messages=[_ask(word)])))["comms.jargon"]
    ctx = make_ctx(factory)
    msg = ctx.inbox(_ask("branch"))
    assert msg.options[0].label == "Manter a versão guardada no ramo de trabalho"
    assert msg.executive_audit() == []
    await ctx.aclose()


def _ask(word: str) -> FounderMessage:
    return FounderMessage(
        factory="f",
        kind=MessageKind.DECISION,
        title="Como seguir?",
        context="c",
        options=[Option(key="a", label=f"Manter a versão guardada no {word}")],
    )


def test_context_is_measured_against_the_compaction_budget(tmp_path: Path):
    """Plan 8.6.4: the history grows whole up to the compaction budget on purpose (cache), so
    7k -> 61k tokens is expected; a history past the budget is not. What the loop sent is
    compared with the budget it applied, both from the round: the tokens billed carry the
    provider's own copy of the reasoning (SF-070 T3, SP-048: 58k sent under a 64k budget, 126k
    billed), and the budget is the loop's ratio, not 4 characters a token (Wonka, SP-048)."""
    traces = tmp_path / ".loompa" / "traces"
    traces.mkdir(parents=True)

    def task(rounds: list[tuple[int, int, int | None]]) -> None:
        """Each round: tokens billed, tokens sent, the budget the loop applied."""
        spans = [
            {"t": "span", "id": "t1", "parent": None, "story": "S-031", "kind": "task",
             "name": "T5", "start": T0, "attrs": {"task": 5}},
        ]
        for i, (billed, sent, budget) in enumerate(rounds):
            spans += [
                {"t": "span", "id": f"r{i}", "parent": "t1", "story": "S-031", "kind": "round",
                 "name": str(i + 1), "start": T0,
                 "attrs": {"sent_tokens": sent, "provider_tokens": billed - sent,
                           **({"budget_tokens": budget} if budget else {})}},
                {"t": "span", "id": f"l{i}", "parent": f"r{i}", "story": "S-031", "kind": "llm",
                 "name": "call", "start": T0, "attrs": {"input_tokens": billed}},
            ]
        (traces / "S-031.jsonl").write_text("\n".join(json.dumps(s) for s in spans))

    events = [ev(1, "worker.task", "S-031", repeats=0)]
    # SF-070 T3: billed 126k, of which 68k the provider's reasoning; sent 58k under 64k
    task([(30_000, 30_000, 64_000), (96_000, 47_000, 64_000), (126_000, 58_000, 64_000)])
    assert "trace.context_growth" not in by_signal(detect(window(tmp_path, events)))
    # SF-070 T5: sent 86k past 1.25 x 64k: the compaction did not hold
    task([(40_000, 40_000, 64_000), (140_000, 86_000, 64_000)])
    found = by_signal(detect(window(tmp_path, events)))["trace.context_growth"]
    assert "S-031 T5: 40k → 86k tokens enviados (orçamento 64k)" in found.detail
    assert found.evidence[0]["sent"] == 86_000 and found.evidence[0]["budget"] == 64_000
    # at ~4 characters a token the characters budget is the smaller (200k / 4 = 50k): the round
    # says so, and 66k is past it
    task([(40_000, 40_000, 50_000), (66_000, 66_000, 50_000)])
    assert "orçamento 50k" in by_signal(detect(window(tmp_path, events)))["trace.context_growth"].detail
    # a round written before it said its budget: the loop's rule at its first ratio
    task([(40_000, 40_000, None), (70_000, 70_000, None)])
    w = window(
        tmp_path, events, limits={"context_compact_chars": 200_000, "context_compact_tokens": 64_000}
    )
    assert "trace.context_growth" not in by_signal(detect(w))  # 70k under 1.25 x 64k
    w.limits["context_compact_tokens"] = 40_000
    assert "orçamento 40k" in by_signal(detect(w))["trace.context_growth"].detail


def test_tool_call_storms_are_found_by_the_upstream_that_wrote_them(tmp_path: Path):
    """tamagotchi 07-09/10: 32 storms, all from one OpenRouter upstream (ADR-0036 §2)."""
    events = [
        ev(1, "llm.storm", "S-082", model="openrouter/m", served_by="Makora", calls=5331),
        ev(2, "llm.storm", "S-089", model="openrouter/m", served_by="Makora", calls=4918),
    ]
    found = by_signal(detect(window(tmp_path, events)))
    assert found["llm.storm"].key == "Makora" and found["llm.storm"].impact["calls"] == 2
    assert "Makora" in found["llm.storm"].title


def test_hygiene_counts_what_was_left_once_per_story_and_warnings_apart(tmp_path: Path):
    """tamagotchi SP-048 (Wonka): "6 limpezas" were six warnings about copied test lines and
    non-blocking Inspector notes; nothing had been left behind. Only the files removed, the issues
    that block a delivery (each once per story) and the Worker rounds the cleanup alone asked for
    count; warnings are said apart."""
    copy = "tests/a.test.js: lines 1–9 repeat `tests/b.test.js` lines 3–11, a test file"
    sp048 = [
        ev(1, "worker.hygiene", "SF-069", task=1, issues=[copy], blocking=[], warnings=1),
        ev(2, "inspector.hygiene", "SF-069", blocking=[], warnings=1),
        ev(3, "worker.hygiene", "SF-070", task=1, issues=[copy], blocking=[], warnings=1),
        ev(4, "worker.hygiene", "SF-070", task=4, issues=[copy, copy], blocking=[], warnings=2),
        ev(5, "inspector.hygiene", "SF-070", blocking=[], warnings=3),
        # a round asked by the copies and by the hygiene check together: it would run anyway
        ev(6, "worker.dod_incomplete", "SF-069", task=1, missing=["Diff hygiene: x", "Story copies: y"]),
    ]  # fmt: skip
    assert "hygiene.leftovers" not in by_signal(detect(window(tmp_path, sp048)))

    runs = "tests/s.test.js: a test starts the project's test runner"
    left = [
        *sp048,
        # the same two files removed after three tasks (S-077) are two items
        *(
            ev(10 + i, "worker.residue_dropped", "S-077", task=i, files=["i/a.png", "i/b.png"])
            for i in range(3)
        ),
        # flagged by the Worker, then dropped by it: one item
        ev(20, "worker.hygiene", "S-080", task=2, issues=["o.json: created by a test run"],
           blocking=["o.json: created by a test run"], warnings=0),
        ev(21, "worker.residue_dropped", "S-080", task=2, files=["o.json"]),
        # the same blocking issue in two review rounds (S-106, SB-018): one item
        ev(22, "inspector.hygiene", "SB-018", blocking=[runs], warnings=0),
        ev(23, "inspector.hygiene", "SB-018", blocking=[runs], warnings=0),
        # a model round asked by the cleanup alone (a whitespace-only change to revert)
        ev(24, "worker.dod_incomplete", "S-081", task=3, missing=["Diff hygiene: w"], only_hygiene=True),
    ]  # fmt: skip
    found = by_signal(detect(window(tmp_path, left)))["hygiene.leftovers"]
    assert found.stories == ["S-077", "S-080", "S-081", "SB-018"]
    assert "3 arquivo(s) deixado(s)" in found.detail
    assert "1 item(ns) que travavam a entrega" in found.detail
    assert "1 rodada(s) extra(s) do Worker" in found.detail
    assert "8 aviso(s)" in found.detail and found.impact == {"rounds": 1}
    assert {e["story"] for e in found.evidence} == set(found.stories)
    assert any(e.get("command") == "loompa trace S-081 --task 3" for e in found.evidence)
