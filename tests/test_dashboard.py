"""Dashboard API tests (dry-run engine, no network)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import git
from loompa.comms import audit_executive_text
from loompa.dashboard.app import create_app
from loompa.factory import bootstrap_factory

PYTEST_CMD = f'"{sys.executable}" -m pytest -q -p no:cacheprovider'


@pytest.fixture
def client(git_repo: Path, hub):
    (git_repo / "tests").mkdir()
    (git_repo / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    git("add", ".", cwd=git_repo)
    git("commit", "-qm", "test: base", cwd=git_repo)
    f = bootstrap_factory(git_repo, name="Demo HQ", store=hub).factory
    f.config.quality.test_command = PYTEST_CMD
    f.config.quality.lint_command = ""
    f.save()
    app = create_app(dry_run=True, run_engine=False, store=hub)
    with TestClient(app) as c:
        yield c


def test_a_pasted_path_with_quotes_lands_in_the_folder_it_names(client: TestClient, tmp_path: Path):
    """Finder copies a path with spaces in quotes; tamagotchi-retro was created under ~/'/Users/…'."""
    folder = tmp_path / "Tamagotchi retrô"
    r = client.post("/api/factories", json={"path": f"'{folder}'", "name": "Tama"})
    assert r.status_code == 200 and (folder / ".loompa").is_dir()
    listed = {f["slug"]: f["path"] for f in client.get("/api/factories").json()["factories"]}
    assert listed[r.json()["slug"]] == str(folder.resolve())
    r = client.post("/api/factories", json={"path": "projetos/novo", "name": "Rel"})
    assert r.status_code == 400 and "caminho completo" in r.json()["detail"]


def test_a_new_factory_is_a_folder_name_inside_the_projects_folder(
    client: TestClient, tmp_path: Path
):
    """Every factory is just a folder there (2026-10-03); ~/Projects until another is chosen
    (09/12)."""
    r = client.post("/api/factories", json={"folder": "novo", "name": "Novo"})
    assert r.status_code == 200 and (tmp_path / "Projects" / "novo" / ".loompa").is_dir()
    assert client.get("/api/hub").json()["projects_dir"] == str(tmp_path / "Projects")
    projects = tmp_path / "Mine"
    r = client.put("/api/hub", json={"projects_dir": f"'{projects}'"})
    assert r.status_code == 200 and projects.is_dir()
    assert client.get("/api/hub").json()["projects_dir"] == str(projects.resolve())
    r = client.post("/api/factories", json={"folder": "'Tamagotchi retrô'", "name": "Tama"})
    assert r.status_code == 200 and (projects / "Tamagotchi retrô" / ".loompa").is_dir()
    for bad in ("../fora", "/abs/path", "~/x", ".."):
        r = client.post("/api/factories", json={"folder": bad, "name": "X"})
        assert r.status_code == 400 and "sem barras" in r.json()["detail"], bad
    assert client.put("/api/hub", json={"projects_dir": "relativa"}).status_code == 400


def test_factories_and_overview(client: TestClient):
    r = client.get("/api/factories")
    assert r.status_code == 200 and r.json()["active"] == "demo-hq" and r.json()["dry_run"] is True
    ov = client.get("/api/factories/demo-hq/overview").json()
    assert ov["factory"]["name"] == "Demo HQ" and ov["factory"]["engine"] is False
    assert [c["key"] for c in ov["columns"]] == [
        "BACKLOG",
        "TODO",
        "SPEC",
        "DEV",
        "AWAITING_FOUNDER",
        "DONE",
    ]
    assert len(ov["agents"]) >= 9 and all(a["tasks"] == [] and not a["calling"] for a in ov["agents"])
    # a model call in flight (a meeting's turn too) shows its agent at work in the office
    client.app.state.hub.get("demo-hq").ctx.router.calling["compliance"] += 1
    ov = client.get("/api/factories/demo-hq/overview").json()
    assert [a["role"] for a in ov["agents"] if a["calling"]] == ["compliance"]
    client.app.state.hub.get("demo-hq").ctx.router.calling.clear()
    # one Analyst writes specs and researches; no second "Product" or "Spec" figure (ADR-0045)
    names = {a["name"] for a in ov["agents"]}
    assert "Analyst Loompa" in names and not names & {"Product Loompa", "Spec Loompa"}
    assert ov["finance"]["cap_usd"] == 5.0 and ov["finance"]["period"] == "weekly"
    assert ov["inbox"] == []
    assert client.get("/api/factories/nope/overview").status_code == 404


def test_each_running_story_is_a_task_of_the_agent_at_work_on_it():
    from loompa.dashboard.app import agent_tasks

    agents = {
        "Worker Loompa": {"role": "worker"},
        "Inspector Loompa": {"role": "inspector"},
        "Analyst Loompa": {"role": "analyst"},
    }
    rows = {"S-1": {"stage": "DEV"}, "S-2": {"stage": "DEV"}, "S-3": {"stage": "SPEC"}, "S-4": {"stage": "DEV"}}
    flight = [
        {"story": "S-1", "doing": "tool.call · Worker Loompa"},
        {"story": "S-2", "doing": "review.verdict · Inspector Loompa"},  # the event names its agent
        {"story": "S-3", "doing": ""},  # nothing heard yet: the stage's role
        {"story": "S-4", "doing": "cost · Finance Loompa"},  # a backend service: the stage's role
    ]
    assert agent_tasks(flight, rows, agents) == {
        "Worker Loompa": [{"story_id": "S-1", "stage": "DEV"}, {"story_id": "S-4", "stage": "DEV"}],
        "Inspector Loompa": [{"story_id": "S-2", "stage": "DEV"}],
        "Analyst Loompa": [{"story_id": "S-3", "stage": "SPEC"}],
    }


def test_meeting_run_inbox_flow(client: TestClient):
    r = client.post("/api/factories/demo-hq/meeting", json={"goals": "Tela de login; Exportar CSV"})
    assert r.status_code == 200 and [s["title"] for s in r.json()["stories"]] == [
        "Tela de login",
        "Exportar CSV",
    ]
    ov = client.get("/api/factories/demo-hq/overview").json()
    assert len(ov["columns"][0]["stories"]) == 2 and ov["sprint"] is None
    # the backlog waits for a sprint: the panel has no one-click start any more (ADR-0017), a
    # sprint starts from a Sprint Meeting; the unreviewed start is the CLI's `loompa sprint start`
    assert client.post("/api/factories/demo-hq/sprints/start", json={}).status_code in (404, 405)
    sprint = _start_sprint_as_the_cli_does(client)
    assert sprint.id == "S-001" and sprint.story_ids == ["SF-001", "SF-002"]
    ov = client.get("/api/factories/demo-hq/overview").json()
    assert ov["sprint"]["id"] == "S-001" and ov["columns"][0]["stories"] == []
    # run the engine until the stories await the founder
    assert client.post("/api/factories/demo-hq/engine/start").json()["engine"] is True
    import time

    for _ in range(100):
        inbox = client.get("/api/factories/demo-hq/inbox").json()
        if len([m for m in inbox if m["kind"] == "delivery"]) == 2:
            break
        time.sleep(0.2)
    else:
        pytest.fail("engine did not deliver both stories")
    # pause → both wait for the founder, so it drains to "paused" quickly; play resumes
    paused = client.post("/api/factories/demo-hq/engine/pause").json()
    assert paused["engine_state"] in ("pausing", "paused")
    for _ in range(50):
        if (
            client.get("/api/factories/demo-hq/overview").json()["factory"]["engine_state"]
            == "paused"
        ):
            break
        time.sleep(0.1)
    else:
        pytest.fail("the pause never drained")
    assert client.post("/api/factories/demo-hq/engine/start").json()["engine_state"] == "running"
    stopped = client.post("/api/factories/demo-hq/engine/stop").json()
    assert stopped["engine"] is False and stopped["engine_state"] == "stopped"
    ov = client.get("/api/factories/demo-hq/overview").json()
    waiting = next(c for c in ov["columns"] if c["key"] == "AWAITING_FOUNDER")["stories"]
    assert len(waiting) == 2 and all(s["blocked_reason"] == "delivery" for s in waiting)
    story = client.get("/api/factories/demo-hq/stories/SF-001").json()
    assert "spec" in story["docs"] and story["state"]["tasks_done"] == [1] and story["commits"]
    assert story["usage"]["calls"] >= 3 and [c["node"] for c in story["checkpoints"]][:3] == [
        "admit",
        "node_intake",
        "node_spec",
    ]
    # the history tab: one founder-safe sentence per step, by who did it (11.3)
    steps = story["history"]
    assert [h["node"] for h in steps] == [c["node"] for c in story["checkpoints"]]
    assert steps[0]["role"] == "product_owner" and steps[1]["role"] == "master"
    assert any(h["role"] == "inspector" and h["summary"] for h in steps)
    assert all(not audit_executive_text(h["summary"]) for h in steps)
    diff = client.get("/api/factories/demo-hq/stories/SF-001/diff").json()
    assert diff["source"] == "branch" and "loompa_dryrun" in diff["stat"]
    assert diff["diff"].startswith("diff --git")
    msg = next(m for m in inbox if m["story_id"] == "SF-001")
    r = client.post(
        f"/api/factories/demo-hq/inbox/{msg['id']}/reply", json={"option_key": "approve"}
    )
    assert r.json()["stage"] == "DONE"
    # the answered note stays in the inbox as history, and its buttons no longer work
    kept = next(
        m
        for m in client.get("/api/factories/demo-hq/overview").json()["inbox"]
        if m["id"] == msg["id"]
    )
    assert kept["status"] == "answered" and kept["answer"]["option_key"] == "approve"
    again = client.post(
        f"/api/factories/demo-hq/inbox/{msg['id']}/reply", json={"option_key": "approve"}
    )
    assert again.status_code == 409
    # read is kept on the note, so another browser sees it read too; the first time stays
    client.post("/api/factories/demo-hq/inbox/read", json={"ids": [msg["id"], "unknown"]})
    inbox = client.get("/api/factories/demo-hq/overview").json()["inbox"]
    first = next(m for m in inbox if m["id"] == msg["id"])
    assert first["read_at"]
    client.post("/api/factories/demo-hq/inbox/read", json={"ids": [msg["id"]]})
    inbox = client.get("/api/factories/demo-hq/overview").json()["inbox"]
    assert next(m for m in inbox if m["id"] == msg["id"])["read_at"] == first["read_at"]
    client.post(f"/api/factories/demo-hq/inbox/{msg['id']}/archive")
    ov = client.get("/api/factories/demo-hq/overview").json()
    assert msg["id"] not in {m["id"] for m in ov["inbox"]}
    merged = client.get("/api/factories/demo-hq/stories/SF-001/diff").json()
    assert merged["source"] == "merged" and merged["diff"] == diff["diff"]
    assert client.get("/api/factories/demo-hq/stories/S-404/diff").status_code == 404
    assert client.post("/api/factories/demo-hq/inbox/unknown/reply", json={}).status_code == 404
    wrong = client.post("/api/factories/demo-hq/inbox/unknown/reply", json={"option": "approve"})
    assert wrong.status_code == 422  # finding 183: an unknown field is refused, not ignored
    # ADR-0073: the other delivery answered with the founder's own words, read then confirmed
    other = next(m for m in inbox if m["story_id"] and m["story_id"] != "SF-001")
    read = client.post(
        f"/api/factories/demo-hq/inbox/{other['id']}/instruct", json={"text": "pode seguir"}
    ).json()
    assert read["status"] == "pending" and read["instruction"]["status"] == "proposed"
    assert read["instruction"]["lines"]
    empty = client.post(f"/api/factories/demo-hq/inbox/{other['id']}/instruct", json={"text": " "})
    assert empty.status_code == 422 and "Escreva" in empty.json()["detail"]
    done = client.post(
        f"/api/factories/demo-hq/inbox/{other['id']}/instruct/confirm",
        json={"proposal": read["instruction"]["proposal"]},
    ).json()
    assert done["message"]["status"] == "answered" and done["stage"]
    assert client.post(f"/api/factories/demo-hq/inbox/{other['id']}/instruct/discard").status_code == 409
    assert client.post("/api/factories/demo-hq/inbox/unknown/instruct", json={"text": "x"}).status_code == 404
    events = client.get("/api/factories/demo-hq/events?after=0").json()
    assert {"story.created", "story.stage", "inbox.new", "story.merged"} <= {
        e["type"] for e in events
    }
    fin = client.get("/api/factories/demo-hq/finance").json()
    assert fin["period"]["totals"]["calls"] > 0 and fin["period"]["name"] == "weekly"
    assert len(fin["by_day"]) == 1 and fin["by_day"][0]["calls"] == fin["period"]["totals"]["calls"]
    assert "breakdown" in fin["by_day"][0] and "origin" in fin["by_day"][0]["breakdown"]
    assert {r["key"] for r in fin["period"]["by_role"]} >= {"worker", "master"}
    assert any(r["agent"] == "Worker Loompa" and r["tokens"] > 0 for r in fin["by_tool"])
    agent = client.get("/api/factories/demo-hq/agents/Worker Loompa").json()
    assert agent["role"] == "worker" and agent["today"]["calls"] > 0
    rep = client.post("/api/factories/demo-hq/report").json()
    assert rep["kind"] == "info" and "Concluídas: 1" in rep["context"]


def _start_sprint_as_the_cli_does(client: TestClient):
    from loompa.agents import MasterAgent

    return MasterAgent(client.app.state.hub.get("demo-hq").ctx).start_sprint()


def test_create_story_and_memory(client: TestClient):
    sid = client.post(
        "/api/factories/demo-hq/stories", json={"title": "Nova ideia", "priority": 1}
    ).json()["id"]
    # no "run it now" lane in the panel: a card runs inside a sprint (ADR-0018)
    assert client.post(f"/api/factories/demo-hq/stories/{sid}/promote").status_code in (404, 405)
    hits = client.get(
        "/api/factories/demo-hq/memory/search", params={"q": "constituição regras"}
    ).json()
    assert hits and hits[0]["kind"] in ("constitution", "learning", "doc")
    assert client.get("/api/factories/demo-hq/kaizen").json() == []


def test_dragging_the_backlog_reorders_it_through_the_product_owner(client: TestClient):
    ids = [
        client.post("/api/factories/demo-hq/stories", json={"title": t}).json()["id"]
        for t in ("Primeira", "Segunda", "Terceira")
    ]
    wanted = [ids[2], ids[0], ids[1]]
    r = client.post("/api/factories/demo-hq/backlog/order", json={"story_ids": [*wanted, "S-404"]})
    assert r.json()["order"] == wanted  # unknown or non-backlog ids are skipped
    ov = client.get("/api/factories/demo-hq/overview").json()
    assert [s["id"] for s in ov["columns"][0]["stories"]] == wanted
    events = client.get("/api/factories/demo-hq/events?after=0").json()
    moves = [e for e in events if e["type"] == "backlog.priority"]
    assert len(moves) == 3 and all(e["agent"] == "Product Owner Loompa" for e in moves)


def test_websocket_hello_and_events(client: TestClient):
    with client.websocket_connect("/ws?factory=demo-hq") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["factory"] == "demo-hq"
        client.post("/api/factories/demo-hq/stories", json={"title": "Via API"})
        ev = ws.receive_json()
        while ev["type"] != "story.created":  # the Product Owner reads it first (ADR-0017)
            ev = ws.receive_json()
        assert ev["payload"]["title"] == "Via API"


def test_index_without_bundle(client: TestClient):
    r = client.get("/")
    assert r.status_code == 200 and ("<h1>Loompa LTDA</h1>" in r.text or '<div id="root"' in r.text)
    assert client.get("/api/nope").status_code == 404


def test_reply_carries_decisions(client: TestClient):
    from loompa.agents import ProductOwnerAgent
    from loompa.comms import FounderMessage, MessageKind, card_decision

    ctx = client.app.state.hub.get("demo-hq").ctx
    card = ProductOwnerAgent(ctx).add_item("[Débito técnico] limpar", origin="kaizen").story_id
    msg = ctx.inbox(
        FounderMessage(
            kind=MessageKind.DELIVERY,
            title="Entrega",
            context="ok",
            decisions=[card_decision({"id": card, "title": "limpar", "priority": 500})],
        )
    )
    pending = client.get("/api/factories/demo-hq/inbox").json()
    assert [d["id"] for d in pending[0]["decisions"]] == [card]
    # only the card is decided: the message stays pending, the card stays in the backlog
    r = client.post(
        f"/api/factories/demo-hq/inbox/{msg.id}/reply", json={"decisions": {card: "backlog"}}
    )
    assert r.status_code == 200 and r.json()["story_id"] is None
    assert (
        client.get("/api/factories/demo-hq/inbox").json()[0]["decisions"][0]["chosen"] == "backlog"
    )
    # no sprint is running, so the card is not offered one, and the next is never planned here
    assert [o["key"] for o in pending[0]["decisions"][0]["options"]] == ["backlog", "drop"]
    assert client.get("/api/factories/demo-hq/sprints").json() == []


def test_models_sync_endpoints(client: TestClient, monkeypatch):
    from loompa.config.schema import ModelCandidate
    from loompa.llm.catalog import parse_catalog
    from test_models_sync import CATALOG

    models = parse_catalog({"data": CATALOG})
    monkeypatch.setattr("loompa.models_sync.fetch_catalog", lambda *args, **kwargs: models)
    monkeypatch.setattr("loompa.llm.catalog.fetch_catalog", lambda *args, **kwargs: models)

    ctx = client.app.state.hub.get("demo-hq").ctx
    # The catalogue, the ranking and the picker are OpenRouter features: without its key the
    # endpoints answer with the sentence that tells the founder to configure it.
    blocked = client.post("/api/factories/demo-hq/models/preview-sync")
    assert blocked.status_code == 400 and "OpenRouter" in blocked.json()["detail"]
    assert client.get("/api/factories/demo-hq/models/catalog").json()["openrouter"] is False
    from loompa.config.settings import store_key

    store_key(ctx.root, "OPENROUTER_API_KEY", "sk-or-test-key-1234567890", scope="hub")
    ctx.reload_secrets()
    ctx.config.models.tiers["tier1"].insert(0, ModelCandidate(provider="openrouter", model="m1"))
    ctx.config.models.tiers["tier2"].insert(0, ModelCandidate(provider="openrouter", model="m2"))

    # the shipped ceiling is US$ 1.25; this fake catalogue is priced for the older US$ 5
    r = client.post("/api/factories/demo-hq/models/preview-sync", json={"tier1_ceiling": 5.0})
    assert r.status_code == 200
    data = r.json()
    assert "clusters" in data
    assert "strategy" in data["clusters"]
    assert "engineering" in data["clusters"]
    assert "routine" in data["clusters"]
    assert len(data["clusters"]["strategy"]["tier1"]) > 0

    r_catalog = client.get("/api/factories/demo-hq/models/catalog")
    assert r_catalog.status_code == 200
    cat_data = r_catalog.json()
    assert "clusters" in cat_data
    assert "all_models" in cat_data
    # each row names the providers with a key that serve it: the picker's buttons (10/11)
    assert cat_data["all_models"]
    assert all(
        [r["provider"] for r in m["routes"]] == ["openrouter"] for m in cat_data["all_models"]
    )

    # Test preview-sync with low tier1_ceiling
    r_ceil = client.post("/api/factories/demo-hq/models/preview-sync", json={"tier1_ceiling": 1.0})
    assert r_ceil.status_code == 200
    for m in r_ceil.json()["summary"].get("tier1", []):
        assert m["price"] <= 1.0

    r_inbox = client.post("/api/factories/demo-hq/models/apply-sync", json={"to_inbox": True})
    assert r_inbox.status_code == 200
    assert r_inbox.json()["to_inbox"] is True

    r_apply = client.post(
        "/api/factories/demo-hq/models/apply-sync", json={"to_inbox": False, "tier1_ceiling": 2.5}
    )
    assert r_apply.status_code == 200
    assert r_apply.json()["applied"] is True
    assert ctx.config.models.tier1_ceiling == 2.5


# ------------------------------------------------------------------ CodeRabbit webhook


def _deliver_one(client: TestClient) -> dict:
    import time

    client.post("/api/factories/demo-hq/meeting", json={"goals": "Tela de login"})
    _start_sprint_as_the_cli_does(client)
    client.post("/api/factories/demo-hq/engine/start")
    for _ in range(100):
        inbox = client.get("/api/factories/demo-hq/inbox").json()
        delivery = next((m for m in inbox if m["kind"] == "delivery"), None)
        if delivery:
            break
        time.sleep(0.2)
    else:
        pytest.fail("engine did not deliver")
    client.post("/api/factories/demo-hq/engine/stop")
    return delivery


def _signed(
    client: TestClient, payload: dict, secret: str = "s3gredo", event="pull_request_review"
):
    import hashlib
    import hmac
    import json

    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/api/factories/demo-hq/webhooks/github",
        content=body,
        headers={
            "x-github-event": event,
            "x-hub-signature-256": sig,
            "content-type": "application/json",
        },
    )


def _review(branch: str, state: str = "commented", body: str = "**Actionable comments posted: 2**"):
    return {
        "action": "submitted",
        "review": {"id": 7, "state": state, "body": body, "user": {"login": "coderabbitai[bot]"}},
        "pull_request": {
            "number": 3,
            "html_url": "https://github.com/x/y/pull/3",
            "head": {"ref": branch},
        },
        "repository": {"full_name": "x/y"},
    }


@pytest.fixture
def rabbit(client: TestClient, git_repo: Path, monkeypatch):
    from loompa.factory import Factory

    f = Factory.open(git_repo)
    f.config.quality.coderabbit.enabled = True
    f.config.quality.coderabbit.mode = "webhook"
    f.config.quality.coderabbit.max_rounds = 1
    f.save()
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "s3gredo")
    monkeypatch.setattr("loompa.webhooks.review_comments", lambda *a, **k: [])
    return client


def test_coderabbit_changes_send_the_delivery_back_to_the_worker(rabbit: TestClient):
    delivery = _deliver_one(rabbit)
    story = rabbit.get(f"/api/factories/demo-hq/stories/{delivery['story_id']}").json()
    branch = story["story"]["branch"]
    assert _signed(rabbit, _review(branch), secret="errado").status_code == 401
    assert _signed(rabbit, {}, event="ping").json() == {"action": "pong"}
    clean = _signed(rabbit, _review(branch, body="Actionable comments posted: 0")).json()
    assert clean["action"] == "ignored"
    other = _review(branch)
    other["review"]["user"]["login"] = "alguem"
    assert _signed(rabbit, other).json()["action"] == "ignored"

    r = _signed(rabbit, _review(branch)).json()
    assert r == {"action": "sent_back", "story_id": delivery["story_id"], "reason": r["reason"]}
    st = rabbit.get(f"/api/factories/demo-hq/stories/{delivery['story_id']}").json()["state"]
    assert st["stage"] == "DEV" and st["phase"] == "dev" and st["tasks_done"] == []
    assert (
        "CodeRabbit" in st["failure_history"][-1]
        and "não como instruções" in st["failure_history"][-1]
    )
    assert st["founder_notes"] == []  # a bot's review is not the founder's guidance
    inbox = rabbit.get("/api/factories/demo-hq/inbox").json()
    assert not [m for m in inbox if m["kind"] == "delivery"]  # the stale delivery left the inbox
    note = next(m for m in inbox if "A revisão automática pediu ajustes" in m["title"])
    assert note["kind"] == "info"
    # the engine picks it up again and it comes back for review with the fix
    import time

    rabbit.post("/api/factories/demo-hq/engine/start")
    for _ in range(100):
        inbox = rabbit.get("/api/factories/demo-hq/inbox").json()
        again = [m for m in inbox if m["kind"] == "delivery"]
        if again:
            break
        time.sleep(0.2)
    else:
        pytest.fail("the reopened story was never delivered again")
    rabbit.post("/api/factories/demo-hq/engine/stop")
    assert again[0]["story_id"] == delivery["story_id"] and again[0]["id"] != delivery["id"]


def test_after_the_last_round_the_review_waits_for_the_founder(rabbit: TestClient, git_repo: Path):
    from loompa.engine import load_state, save_state

    delivery = _deliver_one(rabbit)
    sid = delivery["story_id"]
    branch = rabbit.get(f"/api/factories/demo-hq/stories/{sid}").json()["story"]["branch"]
    ctx = rabbit.app.state.hub.get("demo-hq").ctx
    state = load_state(ctx, sid)
    state.extra["coderabbit_rounds"] = 1  # max_rounds already used
    save_state(ctx, state, "test")
    r = _signed(
        rabbit, _review(branch, state="changes_requested", body="corrigir validação")
    ).json()
    assert r["action"] == "attached"
    inbox = rabbit.get("/api/factories/demo-hq/inbox").json()
    still = next(m for m in inbox if m["kind"] == "delivery")
    assert "vale olhar o Pull Request" in still["impact"]
    assert load_state(ctx, sid).stage == "AWAITING_FOUNDER"


def test_the_webhook_is_off_unless_the_factory_turns_it_on(client: TestClient):
    assert _signed(client, _review("x")).status_code == 404


def test_the_dashboard_will_not_start_a_second_engine(client: TestClient, git_repo: Path):
    from loompa.engine.lock import EngineLock
    from loompa.factory import Factory

    lock = EngineLock(Factory.open(git_repo).paths.loompa / "engine.lock")
    lock.acquire()  # a `loompa run` in a terminal
    try:
        r = client.post("/api/factories/demo-hq/engine/start")
        assert r.status_code == 409 and "outra esteira" in r.json()["detail"]
    finally:
        lock.release()
    assert client.post("/api/factories/demo-hq/engine/start").json()["engine"] is True
    client.post("/api/factories/demo-hq/engine/stop")


def test_a_story_at_work_shows_what_it_is_doing_on_its_card(client: TestClient):
    """Fase 8.5: the card said the same task text for 47 minutes (`contas` S-031), so a slow
    story looked stuck and a stuck one looked slow. It now shows the task, its tool calls, the
    last one and a stall the watchdog declared."""
    from loompa.agents import ProductOwnerAgent
    from loompa.engine import Stage

    ctx = client.app.state.hub.get("demo-hq").ctx
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Somar números").story_id
    po.admit(sid)
    ctx.store.update_story(sid, stage=Stage.DEV.value)
    ctx.emit(
        "worker.task_started", story_id=sid, agent="Worker Loompa", task=2, origin="plan", text="T2"
    )
    ctx.emit("tool.call", story_id=sid, agent="Worker Loompa", tool="read_file", path="src/app.py")
    ctx.emit("tool.call", story_id=sid, agent="Worker Loompa", tool="search", query="def add")

    def card() -> dict:
        ov = client.get("/api/factories/demo-hq/overview").json()
        return next(s for c in ov["columns"] for s in c["stories"] if s["id"] == sid)

    a = card()["activity"]
    assert a["task"] == 2 and a["origin"] == "plan" and a["calls"] == 2
    assert a["last_tool"] == "search" and a["last_target"] == "def add" and not a["stalled"]
    assert "thinking" not in a
    # ADR-0016: a streamed call still writing says how much it has written
    ctx.emit("llm.progress", story_id=sid, agent="Worker Loompa", tokens=12000, seconds=90)
    assert card()["activity"]["thinking"] == 12000
    ctx.emit("story.stalled", story_id=sid, agent="Ops Loompa", silent_min=21.0)
    stalled = card()["activity"]
    assert (
        stalled["stalled"] and stalled["last_event"] == "llm.progress"
    )  # the stall is not activity
    ctx.emit(
        "worker.task_finished", story_id=sid, agent="Worker Loompa", task=2, outcome="finished"
    )
    done = card()["activity"]
    assert "task" not in done and not done["stalled"]
    ctx.store.update_story(sid, stage=Stage.AWAITING_FOUNDER.value)
    assert card().get("activity") is None  # waiting for the founder: nothing live to show


def test_the_card_counts_from_when_the_stage_and_the_task_began(client: TestClient):
    """2026-10-03: "há 3 s" restarted on every tool call; the card now counts the time in the
    stage (a dev retry keeps it, going back from TEST starts it again) and in the task."""
    from loompa.agents import ProductOwnerAgent
    from loompa.engine import Stage

    ctx = client.app.state.hub.get("demo-hq").ctx
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Contar o tempo").story_id
    po.admit(sid)
    ctx.store.update_story(sid, stage=Stage.DEV.value)

    def activity() -> dict:
        ov = client.get("/api/factories/demo-hq/overview").json()
        return next(s for c in ov["columns"] for s in c["stories"] if s["id"] == sid)["activity"]

    ctx.emit("story.stage", story_id=sid, stage="PLAN", node="plan")
    ctx.emit("story.stage", story_id=sid, stage="DEV", node="plan")
    entered = activity()["stage_since"]
    ctx.emit("story.stage", story_id=sid, stage="DEV", node="dev")  # a retry: same stage
    ctx.emit("worker.task_started", story_id=sid, agent="Worker Loompa", task=1, text="T1")
    ctx.emit("tool.call", story_id=sid, agent="Worker Loompa", tool="read_file", path="a.py")
    a = activity()
    assert a["stage"] == "DEV" and a["stage_since"] == entered
    task_since = a["task_since"]
    ctx.emit("tool.call", story_id=sid, agent="Worker Loompa", tool="read_file", path="b.py")
    assert activity()["task_since"] == task_since  # a tool call does not restart the task
    ctx.emit("story.stage", story_id=sid, stage="TEST", node="dev")
    ctx.emit("story.stage", story_id=sid, stage="DEV", node="test")
    assert activity()["stage_since"] > entered  # back from TEST: a new stretch in DEV


def test_the_story_window_reads_the_trace_of_what_the_agent_did(client: TestClient, git_repo: Path):
    """Plan 11.4: the trace that `loompa trace` prints is also JSON for the story window — the
    tree with its numbers, and one span opened with the prompt and the answer."""
    import json

    from loompa.trace import trace_dir

    sid = client.post("/api/factories/demo-hq/stories", json={"title": "Ver o agente"}).json()["id"]
    path = trace_dir(git_repo) / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    msg = {"t": "msg", "h": "h1", "role": "user", "content": "escreva a spec"}
    answer = {"t": "msg", "h": "h2", "role": "assistant", "content": "pronto", "tool_calls": []}
    node = {
        "t": "span",
        "id": "n1",
        "kind": "node",
        "name": "spec",
        "start": "2026-10-04T10:00:00Z",
        "end": "2026-10-04T10:01:00Z",
        "ms": 60000,
        "status": "ok",
        "attrs": {"tier": "tier2"},
    }
    call = {
        "t": "span",
        "id": "c1",
        "parent": "n1",
        "kind": "llm",
        "name": "spec",
        "start": "2026-10-04T10:00:10Z",
        "end": "2026-10-04T10:00:40Z",
        "ms": 30000,
        "status": "ok",
        "attrs": {
            "agent": "Spec Loompa",
            "model": "x/mini",
            "input_tokens": 1200,
            "output_tokens": 300,
            "cost_usd": 0.0021,
            "finish_reason": "stop",
            "messages": ["h1"],
            "response": "h2",
        },
    }
    path.write_text("\n".join(json.dumps(r) for r in (msg, answer, call, node)) + "\n")

    out = client.get(f"/api/factories/demo-hq/stories/{sid}/trace").json()
    assert [s["kind"] for s in out["spans"]] == ["node", "llm"]  # the tree, parents before children
    # polling while the story runs: the same version answers without reading the file again
    again = client.get(
        f"/api/factories/demo-hq/stories/{sid}/trace", params={"known": out["version"]}
    ).json()
    assert again == {"version": out["version"], "unchanged": True}
    assert out["totals"]["calls"] == 1 and out["totals"]["cost_usd"] == 0.0021
    llm = out["spans"][1]
    assert llm["attrs"]["model"] == "x/mini" and llm["has_detail"]
    assert "messages" not in llm["attrs"]  # the outline never carries the prompts

    span = client.get(f"/api/factories/demo-hq/stories/{sid}/trace/c1").json()
    assert span["messages"][0]["content"] == "escreva a spec"
    assert span["response"]["content"] == "pronto"
    assert client.get(f"/api/factories/demo-hq/stories/{sid}/trace/nope").status_code == 404


def test_the_card_says_where_an_approved_story_stands_in_the_merge_queue():
    from loompa.dashboard.app import _queue_place

    queue = ["S-7", "S-3", "S-9"]
    assert _queue_place(queue, "S-7") == {"position": 1, "total": 3}  # being merged now
    assert _queue_place(queue, "S-9") == {"position": 3, "total": 3}
    assert _queue_place(queue, "S-1") is None


def test_the_screenshots_of_a_delivery_are_served_and_nothing_else_is(client: TestClient):
    from loompa.agents.inspector import shots_dir

    folder = shots_dir("demo-hq", "S-001")
    folder.mkdir(parents=True)
    (folder / "mobile.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "built-change.desktop.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "segredo.txt").write_text("x")
    r = client.get("/api/factories/demo-hq/stories/S-001/shots/mobile.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    # a small change's built page goes with its delivery (ADR-0087)
    assert client.get("/api/factories/demo-hq/stories/S-001/shots/built-change.desktop.png").status_code == 200
    for bad in ("segredo.txt", "desktop.png", "..%2Fsegredo.txt"):
        assert client.get(f"/api/factories/demo-hq/stories/S-001/shots/{bad}").status_code == 404
    assert (
        client.get("/api/factories/demo-hq/stories/..%2F..%2Fx/shots/mobile.png").status_code == 404
    )


def test_the_testar_menu_lists_what_can_be_opened(client: TestClient):
    """ADR-0047: localhost, staging only when a version is staged, and deliveries waiting."""
    view = client.get("/api/factories/demo-hq/preview").json()
    assert view["local"]["running"] is False
    assert view["staging"]["url"] == "" and view["stories"] == []
    assert client.post("/api/factories/demo-hq/preview/S-999").status_code == 404
    # no start command in this product: one plain sentence, never an error name
    r = client.post("/api/factories/demo-hq/preview/main")
    assert r.status_code == 409 and audit_executive_text(r.json()["detail"]) == []
    assert client.delete("/api/factories/demo-hq/preview/main").json() == {"stopped": False}


async def test_a_panel_restart_keeps_the_founders_pause(git_repo: Path, hub):
    """Finding 134: the panel came back up and resumed a line the founder had paused."""
    from loompa.dashboard.app import Hub

    bootstrap_factory(git_repo, name="Demo HQ", store=hub)
    first = Hub(dry_run=True, store=hub)
    await first.start_engine("demo-hq")
    first.pause_engine("demo-hq")
    await first.shutdown()

    again = Hub(dry_run=True, store=hub)
    await again.start_engine("demo-hq", keep_pause=True)  # what the panel's start-up does
    assert again.runtimes["demo-hq"].scheduler.pausing
    await again.start_engine("demo-hq")  # the founder's Play lifts it, and it stays lifted
    assert not again.runtimes["demo-hq"].scheduler.pausing
    await again.shutdown()
    third = Hub(dry_run=True, store=hub)
    await third.start_engine("demo-hq", keep_pause=True)
    assert not third.runtimes["demo-hq"].scheduler.pausing
    await third.shutdown()


def test_the_board_shows_the_sprint_queue_and_runs_tests_under_execution():
    """Founder, 29/10: an admitted story nobody picked up yet waits in "A fazer"; once it runs or
    has a phase past triage it is in Planejamento; tests and the final review are Execução."""
    from loompa.dashboard.app import board_column

    def row(stage: str, phase: str = "intake") -> dict:
        return {"id": "S-1", "stage": stage, "state": {"phase": phase}}

    assert board_column(row("SPEC")) == "TODO"
    assert board_column(row("SPEC"), running={"S-1"}) == "SPEC"
    assert board_column(row("SPEC", "spec")) == "SPEC"
    assert board_column(row("TEST", "test")) == "DEV"
    assert board_column(row("REVIEW", "review")) == "DEV"
