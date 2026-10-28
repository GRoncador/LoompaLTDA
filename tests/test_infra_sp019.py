"""Infrastructure (tamagotchi SP-019, 15/10): an offline machine waits without spending tries or a
stronger model, a network failure never lifts the tier, the message names who waits, and the
factory's own lines in the product's .gitignore never block its merge. No network."""

from __future__ import annotations

from types import SimpleNamespace

import httpx

from loompa.agents import ops
from loompa.agents.ops import INCIDENT_KEY, TIER_LIFT_KEY, OpsAgent
from loompa.engine.state import StoryState


def _agent():
    seen: list[tuple[str, dict]] = []
    ctx = SimpleNamespace(
        emit=lambda t, **k: seen.append((t, k)),
        config=SimpleNamespace(schedule=SimpleNamespace(ops_max_recoveries=3, ops_retry_base_s=60)),
        slug="f",
        woke_at=None,
    )
    agent = OpsAgent.__new__(OpsAgent)
    agent.ctx, agent.name = ctx, "Ops Loompa"
    agent.set_state = lambda *a, **k: None
    return agent, seen


def test_an_offline_machine_waits_without_counting_a_try(monkeypatch):
    monkeypatch.setattr(ops, "online", lambda timeout=3.0: False)
    agent, seen = _agent()
    state = StoryState(story_id="SB-002", title="t")
    for _ in range(10):
        assert agent.on_failure(state, "dev", httpx.ConnectError("nodename")) == ops.OFFLINE_WAIT_S
    assert INCIDENT_KEY not in state.extra and TIER_LIFT_KEY not in state.extra
    assert all(k.get("offline") for _, k in seen)


def test_a_network_failure_online_counts_but_never_lifts_the_tier():
    agent, _ = _agent()
    state = StoryState(story_id="SB-002", title="t")
    # the network gets more tries than other failures before the founder hears (ADR-0074 §2)
    tries = agent.limit_for(network=True)
    assert tries > agent.max_recoveries
    for _ in range(tries):
        assert agent.on_failure(state, "dev", httpx.ConnectError("reset")) is not None
    assert TIER_LIFT_KEY not in state.extra
    assert agent.on_failure(state, "dev", httpx.ConnectError("reset")) is None  # then: founder
    reason = agent.executive_reason(state)
    assert "modelo de IA mais forte" not in reason


def test_the_message_of_a_story_others_wait_on_does_not_say_the_rest_goes_on():
    from loompa.dependencies import note_dependents

    msg = SimpleNamespace(
        story_id="SB-002", impact="Enquanto isso, as demais entregas seguem normalmente."
    )
    store = SimpleNamespace()
    import loompa.dependencies as deps

    orig = deps.rows_by_id
    deps.rows_by_id = lambda store, slug: {
        "SB-002": {"stage": "AWAITING_FOUNDER", "depends_on": [], "state": {}},
        "SF-010": {"stage": "PLAN", "depends_on": ["SB-002"], "state": {}},
        "S-072": {"stage": "BACKLOG", "depends_on": ["SB-002"], "state": {}},  # waits for nothing now
    }
    try:
        note_dependents(store, "f", msg)
    finally:
        deps.rows_by_id = orig
    assert "seguem normalmente" not in msg.impact and "SF-010" in msg.impact
    assert "S-072" not in msg.impact  # SP-031: a backlog story was said to wait on the answer


def test_the_factorys_own_ignores_never_dirty_a_versioned_gitignore(tmp_path):
    import subprocess

    from loompa.factory import add_ignored

    (tmp_path / ".gitignore").write_text("node_modules/\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", ".gitignore"], cwd=tmp_path, check=True)
    add_ignored(tmp_path, [".loompa/design/*/round-*/", "node_modules/"])
    assert (tmp_path / ".gitignore").read_text() == "node_modules/\n"
    exclude = (tmp_path / ".git" / "info" / "exclude").read_text()
    assert ".loompa/design/*/round-*/" in exclude and exclude.count("node_modules/") == 0
    add_ignored(tmp_path, [".loompa/design/*/round-*/"])  # once
    assert (tmp_path / ".git" / "info" / "exclude").read_text().count("round-*") == 1


def test_the_factorys_unsaved_ignore_lines_move_out_of_the_way_of_a_merge(git_repo):
    import subprocess

    from loompa.worktrees.manager import DEPLOYER_ROLE, WorktreeManager

    gi = git_repo / ".gitignore"
    gi.write_text("node_modules/\n")
    subprocess.run(["git", "add", ".gitignore"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-qm", "gi"], cwd=git_repo, check=True)
    gi.write_text("node_modules/\n\n# Loompa LTDA runtime state\n.loompa/design/base/\n")
    wm = WorktreeManager(git_repo, actor=DEPLOYER_ROLE)
    assert wm.move_factory_ignores({".loompa/design/base/"})
    assert gi.read_text() == "node_modules/\n"
    assert ".loompa/design/base/" in (git_repo / ".git" / "info" / "exclude").read_text()
    gi.write_text("node_modules/\nmeu-arquivo.txt\n")  # the founder's own line: never moved
    assert not wm.move_factory_ignores({".loompa/design/base/"})
    assert "meu-arquivo.txt" in gi.read_text()
