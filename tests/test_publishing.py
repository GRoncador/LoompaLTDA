"""Publishing (plan Phase 18, ADR-0044): the decision in a conversation, guided founder steps,
staging after a merge, production only by acceptance, data migrations, rollback, periodic
upkeep and the hosting bill. The dry-run uses the simulated platform: no network, no keys."""

from __future__ import annotations

import asyncio
import json

import pytest

from loompa.agents.conversation import Conversations
from loompa.comms import FounderAnswer, MessageKind, MessageStatus
from loompa.config.secrets import factory_secrets_path, read_dotenv
from loompa.conversations import ConversationKind, Draft, apply_ops
from loompa.engine import Scheduler
from loompa.engine.scheduler import SIDE_TASKS
from loompa.factory import Factory
from loompa.platforms import FakePlatform
from loompa.publishing import (
    REF_MIGRATION,
    REF_PLATFORM,
    REF_PROMOTE,
    REF_ROLLBACK,
    REF_STEP,
    Publisher,
    PublishRefused,
    group_signals,
)
from test_engine import factory, git, make_ctx  # noqa: F401


def pending(ctx, prefix: str):
    return [
        m
        for m in ctx.store.list_messages(ctx.slug, "pending")
        if (m.technical_ref or "").startswith(prefix)
    ]


def provider(ctx) -> dict:
    return json.loads((ctx.root / ".loompa" / "publish" / "fake-provider.json").read_text())


def set_provider(ctx, **fields) -> None:
    path = ctx.root / ".loompa" / "publish" / "fake-provider.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(path.read_text()) if path.is_file() else {"n": 0, "logs": [], "fail": []}
    path.write_text(json.dumps(data | fields))


async def ready_publisher(ctx, platform: str = "cloudflare") -> Publisher:
    pub = Publisher(ctx)
    await pub.decide(platform, where="test")
    pub.save_value("fake.token", "qualquer")
    assert pub.verify_step("fake.token").ok
    return pub


async def drain() -> None:
    while SIDE_TASKS:
        await asyncio.gather(*list(SIDE_TASKS))


def test_the_publish_op_records_the_catalogue_and_studies_the_rest():
    draft = Draft()
    apply_ops(draft, [{"op": "publish", "platform": "heroku"}], {})
    assert not draft.publish and draft.adopt[0]["technology"] == "heroku"  # ADR-0046
    apply_ops(draft, [{"op": "publish", "platform": "Firebase", "budget": "20"}], {})
    assert draft.publish == {"platform": "firebase", "reason": "", "budget": 20.0}
    apply_ops(draft, [{"op": "publish", "platform": ""}], {})
    assert draft.publish == {}


async def test_a_brainstorm_decides_and_the_po_files_the_environment_story(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    chats = Conversations(ctx)
    publish = {"op": "publish", "platform": "cloudflare", "budget": 10}
    meeting = chats.open(ConversationKind.MEETING)
    report = chats.edit(meeting.id, [publish])  # a new idea: not the Sprint Meeting's (ADR-0062)
    assert report.changes == [] and "Product Manager" in report.ignored[0]
    chats.discard(meeting.id)
    conv = chats.open(ConversationKind.BRAINSTORM)
    chats.edit(conv.id, [{"op": "add", "title": "Colocar no ar"}, publish])
    assert ctx.config.publish.platform == "local"  # nothing happens in the turn
    await chats.approve(conv.id)
    await chats.commit(conv.id)
    assert ctx.config.publish.platform == "cloudflare" and ctx.config.publish.budget_usd_month == 10
    pub = Publisher(ctx)
    story = ctx.store.get_story(pub.load()["story_id"])
    assert "publicação" in story["title"].lower()
    assert "Fora desta história" in story["description"]  # founder steps are not the story's
    card = pending(ctx, REF_STEP)[0]
    assert card.guide["field"] and card.guide["step"] == "fake.token"
    assert not card.executive_audit()
    assert "Publicação" in chats.board.require(conv.id, open_only=False).turns[-1].text
    await ctx.aclose()


async def test_a_pasted_value_goes_to_the_secrets_file_and_verify_closes_the_card(
    factory: Factory,
):
    ctx = make_ctx(factory, dry_run=True)
    pub = Publisher(ctx)
    await pub.decide("firebase")
    card = pending(ctx, REF_STEP)[0]
    assert not pub.verify_step("fake.token").ok
    assert pending(ctx, REF_STEP)[0].guide["missing"]  # the same card says what is missing
    pub.save_value("fake.token", "segredo-123")
    assert read_dotenv(factory_secrets_path(ctx.root))["LOOMPA_FAKE_DEPLOY_TOKEN"] == "segredo-123"
    assert "segredo-123" not in json.dumps(ctx.store.events_since(0, 5000, ctx.slug))
    assert pub.verify_step("fake.token").ok
    assert ctx.store.get_message(card.id).status == MessageStatus.ANSWERED
    assert pub.ready()
    await ctx.aclose()


async def test_staging_after_a_merge_then_production_only_by_acceptance(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    sha = git("rev-parse", "HEAD", cwd=ctx.root)
    pub.note_merge(sha)
    assert pub.staging_due()
    rec = await pub.deploy_staging()
    assert rec["status"] == "staged" and rec["check"]["ok"] and not pub.staging_due()
    with pytest.raises(PublishRefused):
        await pub.promote(rec["id"])  # no acceptance recorded: code refuses
    ask = pending(ctx, REF_PROMOTE)[0]
    assert ask.guide["links"][0]["url"] == rec["url"] and not ask.executive_audit()
    await Scheduler(ctx).aanswer(ask.id, FounderAnswer(option_key="publish"))
    await drain()
    live = pub.current("production")
    assert live["id"] == rec["id"] and live["accepted"]  # the same version staging checked
    assert provider(ctx)["live"]["id"] == rec["id"]
    await ctx.aclose()


async def test_a_newer_staging_replaces_the_pending_question(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    for n in (1, 2):
        pub.note_merge(f"{n}" * 40)
        await pub.deploy_staging()
    asks = pending(ctx, REF_PROMOTE)
    assert len(asks) == 1 and asks[0].technical_ref.endswith("v2")
    await ctx.aclose()


async def test_a_data_migration_waits_for_its_own_acceptance(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    (ctx.root / "db.rules").write_text("allow read;\n")
    git("add", "db.rules", cwd=ctx.root)
    git("commit", "-qm", "feat: rules", cwd=ctx.root)
    pub = await ready_publisher(ctx)
    pub.note_merge(git("rev-parse", "HEAD", cwd=ctx.root))
    rec = await pub.deploy_staging()
    await Scheduler(ctx).aanswer(
        pending(ctx, REF_PROMOTE)[0].id, FounderAnswer(option_key="publish")
    )
    await drain()
    assert pub.current("production") is None  # waits for the migration's own answer
    mig = pending(ctx, REF_MIGRATION)[0]
    assert mig.technical_ref == f"{REF_MIGRATION}{rec['id']}|rules"
    await Scheduler(ctx).aanswer(mig.id, FounderAnswer(option_key="apply"))
    await drain()
    assert provider(ctx)["migrations"] == ["rules"]
    assert pub.current("production")["id"] == rec["id"]
    await ctx.aclose()


async def test_a_worse_production_check_proposes_going_back(factory: Factory, monkeypatch):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    for n in (1, 2):
        pub.note_merge(f"{n}" * 40)
        rec = await pub.deploy_staging()
        pub.accept(rec["id"])
        if n == 2:

            async def failing(self, rel):  # noqa: ANN001
                return {"ok": rel.env != "production", "problems": ["down"], "at": "", "shots": []}

            monkeypatch.setattr(Publisher, "check", failing)
        await pub.promote(rec["id"])
    back = pending(ctx, REF_ROLLBACK)[0]
    assert back.technical_ref == REF_ROLLBACK + "v1" and not back.executive_audit()
    await Scheduler(ctx).aanswer(back.id, FounderAnswer(option_key="rollback"))
    await drain()
    assert provider(ctx)["live"]["id"] == "v1"
    await ctx.aclose()


async def test_upkeep_files_each_problem_once(
    factory: Factory,
):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    pub.note_merge("a" * 40)
    await pub.deploy_staging()
    set_provider(
        ctx,
        logs=[
            {
                "at": "2999-01-01T00:00:00",
                "severity": "error",
                "source": "worker",
                "message": "TypeError at request 1234",
            }
        ],
    )
    first = await pub.upkeep()
    assert len(first) == 1 and first[0]["story_id"]
    card = ctx.store.get_story(first[0]["story_id"])
    assert card["origin"] == "upkeep" and card["epic"] == "manutenção"
    set_provider(
        ctx,
        logs=[
            {
                "at": "2999-01-02T00:00:00",
                "severity": "error",
                "source": "worker",
                "message": "TypeError at request 98765",
            }
        ],
    )
    again = await pub.upkeep()
    assert again[0]["signature"] == first[0]["signature"] and again[0]["count"] == 2
    upkeep_cards = [s for s in ctx.store.list_stories(ctx.slug) if s.get("origin") == "upkeep"]
    assert len(upkeep_cards) == 1  # the register counts it again; no second card
    await ctx.aclose()


async def test_a_severe_problem_also_reaches_the_founder(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    await pub._file_signals(
        [{"source": "uptime", "severity": "error", "message": "production address answers 503"}]
    )
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.title.startswith("Problema")]
    assert len(notes) == 1 and not notes[0].executive_audit()
    await ctx.aclose()


async def test_a_failed_staging_deploy_is_a_card_and_a_plain_note(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    set_provider(ctx, fail=["deploy"])
    pub.note_merge("b" * 40)
    assert await pub.deploy_staging() is None
    assert not pub.staging_due()  # the same sha is not retried in a loop
    notes = [m for m in ctx.store.list_messages(ctx.slug) if "falhou" in m.title]
    assert notes and not notes[0].executive_audit()
    assert any(s.get("origin") == "upkeep" for s in ctx.store.list_stories(ctx.slug))
    await ctx.aclose()


async def test_hosting_bill_over_budget_is_one_note_a_month(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    pub = await ready_publisher(ctx)
    ctx.config.publish.budget_usd_month = 1.0
    set_provider(ctx, cost=50.0)
    pub.read_costs()
    pub.read_costs()
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.kind == MessageKind.FINANCE]
    assert len(notes) == 1 and not notes[0].executive_audit()
    assert pub.hosting()["usd"] == 50.0 and pub.hosting()["projected"] >= 50.0
    await ctx.aclose()


async def test_undecided_asks_where_and_the_answer_decides(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    await Publisher(ctx).decide("undecided")
    ask = pending(ctx, REF_PLATFORM)[0]
    assert {o.key for o in ask.options} == {"firebase", "cloudflare", "local"}
    assert next(o for o in ask.options if o.recommended).key == "cloudflare"
    await Scheduler(ctx).aanswer(ask.id, FounderAnswer(option_key="firebase"))
    await drain()
    assert ctx.config.publish.platform == "firebase"
    assert pending(ctx, REF_STEP)
    await ctx.aclose()


async def test_the_line_files_an_owed_decision_and_deploys_staging(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.publish.platform = "cloudflare"  # as `loompa init --publish cloudflare` leaves it
    pub = Publisher(ctx)
    assert pub.decision_owed()
    await Scheduler(ctx).run(until_idle=True, poll_interval=0.01, max_cycles=20)
    assert not pub.decision_owed() and pending(ctx, REF_STEP)
    pub.save_value("fake.token", "x")
    pub.verify_step("fake.token")
    pub.note_merge("c" * 40)
    await Scheduler(ctx).run(until_idle=True, poll_interval=0.01, max_cycles=20)
    assert pub.current("staging") and pending(ctx, REF_PROMOTE)
    await ctx.aclose()


def test_code_grouping_is_stable_across_ids_and_counts():
    a = group_signals([{"source": "uptime", "severity": "error", "message": "answers 503 at 12"}])
    b = group_signals([{"source": "uptime", "severity": "error", "message": "answers 503 at 99"}])
    assert a[0]["signature"] == b[0]["signature"] and a[0]["severity"] == "high"


def test_fake_platform_is_what_the_dry_run_uses(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.publish.platform = "firebase"
    assert isinstance(Publisher(ctx).adapter(), FakePlatform)
    ctx.close()


async def test_a_story_deferred_by_the_opening_is_filed_once_the_door_opens(
    factory: Factory, monkeypatch
):
    import loompa.kickoff as kickoff

    ctx = make_ctx(factory, dry_run=True)
    monkeypatch.setattr(kickoff, "needs_kickoff", lambda c: True)
    pub = Publisher(ctx)
    await pub.decide("cloudflare")
    assert not pub.load().get("story_id") and not pub.story_owed()  # still gated
    monkeypatch.setattr(kickoff, "needs_kickoff", lambda c: False)
    assert pub.story_owed()
    await Scheduler(ctx).run(until_idle=True, poll_interval=0.01, max_cycles=20)
    assert pub.load()["story_id"] and not pub.story_owed()
    await ctx.aclose()
