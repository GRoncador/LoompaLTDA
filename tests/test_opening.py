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
    assert opening.pending_required(ctx) == ["Decidido o teto de gasto"]
    opening.on_answer(ctx, _note(ctx, opening.REF_BUDGET), FounderAnswer(option_key="w5"))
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


def test_the_budget_is_asked_once_with_what_the_other_factories_spend(git_repo, hub, tmp_path):
    """Plan 27.3.12 (A5): each factory was born with US$ 5 a week without anyone choosing."""
    ctx = _ctx(git_repo, hub, tmp_path)
    assert opening.ask_budget(ctx) and not opening.ask_budget(ctx)
    note = _note(ctx, opening.REF_BUDGET)
    assert not note.executive_audit() and any(o.recommended for o in note.options)
    assert opening.on_answer(ctx, note, FounderAnswer(option_key="w10"))
    assert ctx.config.budget.cap_usd == 10.0 and ctx.config.budget.period == "weekly"
    assert opening.on_answer(ctx, note, FounderAnswer(text="US$ 7,50 por semana"))
    assert ctx.config.budget.cap_usd == 7.5
    assert not opening.on_answer(ctx, note, FounderAnswer(text="não sei"))
    ctx.close()


def test_doctor_names_the_tools_the_product_declares(git_repo, hub, tmp_path):
    """Plan 27.3.12 (A6): the doctor checked keys only, never node, uv or the Firebase CLI."""
    from loompa.cli.setup import product_tools

    (git_repo / "loompa.run.yaml").write_text(
        'interface: none\ninstall: [python, -V, "&&", surely-not-installed-xyz, i]\n'
    )
    bootstrap_factory(git_repo, name="Tools", store=hub, force_mode="brownfield")
    f = Factory.open(git_repo)
    f.config.quality.test_command = "python -m pytest -q"
    f.config.publish.platform = "firebase"
    found = {prog: ok for prog, _why, ok in product_tools(f)}
    assert found["python"] is True and found["surely-not-installed-xyz"] is False
    assert "firebase" in found


async def test_a_commercial_opening_walks_the_whole_product_plan(git_repo, hub):
    """Plan 27.3.12 (A2): the company documents stayed empty templates after the opening; since
    ADR-0089 the commercial opening walks the product plan, whose fields fill them on save."""
    from loompa.agents.brainstorm import GUIDED_OPENING_RULES
    from loompa.agents.dryrun import dry_run_script

    seen: list[str] = []

    def script(model, messages, tools):
        seen.append("\n".join(m.content or "" for m in messages if isinstance(m.content, str)))
        return dry_run_script(model, messages, tools)

    (git_repo / "main.py").unlink(missing_ok=True)
    for kind, expected in (("comercial", True), ("pessoal", False)):
        root = git_repo.parent / f"k-{kind}"
        root.mkdir()
        bootstrap_factory(root, name=f"K {kind}", store=hub, force_mode="greenfield", kind=kind)
        ctx = make_ctx(Factory.open(root), script)
        chats = Conversations(ctx)
        conv = chats.open(ConversationKind.BRAINSTORM)
        assert conv.draft.kickoff is not None
        seen.clear()
        await chats.say(conv.id, "Vendo bolos por encomenda para festas.")
        assert any("Opening roadmap" in t for t in seen)  # both kinds are guided
        assert any("- early_adopters: the narrow group" in t for t in seen) is expected
        assert any(GUIDED_OPENING_RULES.splitlines()[2][:40] in t for t in seen) is expected
        await ctx.aclose()
