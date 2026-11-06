"""Plan 27.3.10: the opening's operational questions (git, who publishes) and the checklist the
first Sprint Meeting waits for."""

import json

import pytest

from conftest import git
from loompa import opening
from loompa.agents import Conversations
from loompa.comms import FounderAnswer
from loompa.conversations import ConversationError, ConversationKind
from loompa.factory import Factory, bootstrap_factory
from loompa.kickoff import DONE_KEY
from test_engine import make_ctx

WORKFLOW = (
    "on:\n  push:\n    branches: [main]\njobs:\n  d:\n    steps:\n"
    "      - uses: FirebaseExtended/action-hosting-deploy@v0\n"
)


def _ctx(git_repo, hub, tmp_path):
    wf = git_repo / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "deploy.yml").write_text(WORKFLOW)
    bootstrap_factory(git_repo, name="Op", store=hub, force_mode="brownfield")
    bare = tmp_path / "o.git"
    git("init", "-q", "--bare", str(bare), cwd=tmp_path)
    git("remote", "add", "origin", str(bare), cwd=git_repo)
    return make_ctx(Factory.open(git_repo))


def _note(ctx, ref):
    return next(m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == ref)


def test_the_operational_questions_are_asked_once_and_set_the_config(git_repo, hub, tmp_path):
    ctx = _ctx(git_repo, hub, tmp_path)
    assert {"visibility", "git", "deploy"} <= set(opening.ask_all(ctx))
    assert opening.ask_all(ctx) == []  # once
    for ref in (opening.REF_GIT, opening.REF_DEPLOY):
        assert not _note(ctx, ref).executive_audit()
    assert "Firebase" in _note(ctx, opening.REF_DEPLOY).context

    opening.on_answer(ctx, _note(ctx, opening.REF_GIT), FounderAnswer(option_key="pull_request"))
    assert ctx.config.git.remote == "pull_request"
    opening.on_answer(ctx, _note(ctx, opening.REF_DEPLOY), FounderAnswer(option_key="factory"))
    assert ctx.config.publish.platform == "firebase"
    ctx.close()


async def test_the_first_meeting_waits_for_the_required_answers(git_repo, hub, tmp_path):
    from loompa import visibility

    ctx = _ctx(git_repo, hub, tmp_path)
    ctx.store.set(DONE_KEY, "1")  # the opening brainstorm is behind us
    ctx.store.set("kickoff:owed", "")
    opening.ask_all(ctx)
    lacking = opening.pending_required(ctx)
    assert "Decidido o que vai ao GitHub" in lacking and "Decidido quem publica" in lacking
    with pytest.raises(ConversationError, match="Antes do primeiro sprint"):
        Conversations(ctx).open(ConversationKind.MEETING)
    opening.on_answer(ctx, _note(ctx, opening.REF_GIT), FounderAnswer(option_key="local"))
    opening.on_answer(ctx, _note(ctx, opening.REF_DEPLOY), FounderAnswer(option_key="keep"))
    visibility.set_visibility(ctx, "private")
    assert opening.pending_required(ctx) == []
    assert ctx.config.publish.platform == "local"
    ctx.close()


def test_a_factory_nobody_asked_is_not_held(git_repo, hub, tmp_path):
    """Made before these questions existed: nothing it was never asked holds it."""
    ctx = _ctx(git_repo, hub, tmp_path)
    ctx.store.set(DONE_KEY, "1")
    assert opening.pending_required(ctx) == []
    ctx.close()


def test_status_and_panel_get_the_same_checklist(git_repo, hub, tmp_path):
    ctx = _ctx(git_repo, hub, tmp_path)
    keys = [i["key"] for i in opening.readiness(ctx)]
    assert keys[0] == "kickoff" and "run" in keys
    json.dumps(opening.readiness(ctx))  # the panel sends it as is
    ctx.close()
