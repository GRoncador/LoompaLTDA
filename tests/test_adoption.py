"""Adopting any technology (plan Phase 19, ADR-0046): the `adopt` op, the viability study, the
decision written down, the chain of stories, the hub's knowledge, and learned recipes that run
only approved, without a shell, and reach production only after a staging rehearsal."""

from __future__ import annotations

import asyncio

import pytest

from loompa.adoption import REF_DECIDE, TECH_SECTION, Adopter, knowledge, knowledge_path, learn
from loompa.agents.conversation import Conversations
from loompa.comms import FounderAnswer
from loompa.conversations import ConversationKind, Draft, apply_ops
from loompa.engine import Scheduler
from loompa.engine.scheduler import SIDE_TASKS
from loompa.engine.state import Stage
from loompa.factory import Factory
from loompa.platforms import PlatformError, Release, RunResult
from loompa.platforms.recipe import RecipeError, RecipePlatform, parse_recipe, recipe_path
from loompa.publishing import REF_PROMOTE, REF_RECIPE, REF_STEP, Publisher, PublishRefused
from test_engine import factory, git, make_ctx  # noqa: F401

RECIPE = """
name: vercel
label: Vercel
binaries: [npx]
static: true
env: {VERCEL_TOKEN: VERCEL_TOKEN}
steps:
  - key: token
    title: Dar à fábrica uma chave só para publicar
    why: Com ela a fábrica publica a versão de teste sozinha.
    steps: [Abra a página de tokens., Crie um token e cole aqui.]
    links: [{label: Tokens, url: "https://vercel.com/account/tokens"}]
    field: Token
    env: VERCEL_TOKEN
commands:
  deploy_staging: {run: [npx, --yes, vercel, deploy, "{artefact}", --yes],
                   url: 'https://\\S+\\.vercel\\.app'}
  promote: {run: [npx, --yes, vercel, promote, "{url}", --yes]}
  rollback: {run: [npx, --yes, vercel, rollback, "{url}", --yes]}
  status: {run: [npx, --yes, vercel, ls], live: Ready}
"""


async def drain() -> None:
    while SIDE_TASKS:
        await asyncio.gather(*list(SIDE_TASKS))


def pending(ctx, prefix: str):
    return [
        m
        for m in ctx.store.list_messages(ctx.slug, "pending")
        if (m.technical_ref or "").startswith(prefix)
    ]


def deliver(ctx, story_id: str, **research) -> None:
    row = ctx.store.get_story(story_id)
    state = row.get("state") or {}
    state.setdefault("extra", {})["research"] = {
        "summary": "Serve e cabe no orçamento.",
        "recommendation": "Seguir.",
        "sources": ["https://example.com/doc"],
        **research,
    }
    ctx.store.update_story(story_id, stage=Stage.DONE.value, state=state)


def test_an_unknown_platform_becomes_a_study_not_a_refusal():
    draft = Draft()
    rep = apply_ops(draft, [{"op": "publish", "platform": "Vercel", "reason": "clientes"}], {})
    assert not rep.ignored and not draft.publish
    assert draft.adopt == [{"technology": "Vercel", "area": "hosting", "why": "clientes"}]
    apply_ops(draft, [{"op": "adopt", "technology": "Supabase", "area": "database"}], {})
    apply_ops(draft, [{"op": "adopt", "technology": "vercel", "drop": True}], {})
    assert [a["technology"] for a in draft.adopt] == ["Supabase"]


async def test_a_brainstorm_opens_the_epic_and_the_viability_study(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    learn("Supabase", "incidentes", "- a cota gratuita pausa o banco após 7 dias", factory="outra")
    chats = Conversations(ctx)
    adopt = {"op": "adopt", "technology": "Supabase", "area": "database", "why": "login e banco"}
    meeting = chats.open(ConversationKind.MEETING)
    report = chats.edit(meeting.id, [adopt])  # a new idea: not the Sprint Meeting's (ADR-0062)
    assert report.changes == [] and "Product Manager" in report.ignored[0]
    chats.discard(meeting.id)
    conv = chats.open(ConversationKind.BRAINSTORM)
    chats.edit(conv.id, [{"op": "add", "title": "Login com banco"}, adopt])
    await chats.approve(conv.id)
    await chats.commit(conv.id)
    (item,) = Adopter(ctx).all()
    story = ctx.store.get_story(item["viability_story"])
    assert story["state"]["kind"] == "research" and "Supabase" in story["title"]
    assert "pausa o banco" in story["description"]  # what another factory learned
    assert story["epic_id"] == item["epic_id"]
    assert "Estudo de viabilidade" in chats.board.require(conv.id, open_only=False).turns[-1].text
    again = await Adopter(ctx).start("supabase", area="database")
    assert again["id"] == item["id"]  # the open study, not a second one
    await ctx.aclose()


async def test_yes_writes_the_decision_and_files_the_chain(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ad = Adopter(ctx)
    item = await ad.start("Vercel", area="hosting", why="clientes")
    assert ad.tick() == []  # the study is not delivered yet
    deliver(ctx, item["viability_story"])
    assert ad.tick() == [item["id"]]
    ask = pending(ctx, REF_DECIDE)[0]
    assert "Seguir" in ask.context and not ask.executive_audit()
    await Scheduler(ctx).aanswer(ask.id, FounderAnswer(option_key="go"))
    await drain()
    done = ad.get(item["id"])
    assert done["status"] == "adopting" and len(done["chain"]) == 3  # plan, install, recipe
    rows = {s["id"]: s for s in ctx.store.list_stories(ctx.slug)}
    plan, install, recipe = (rows[i] for i in done["chain"])
    assert install["depends_on"] == [plan["id"]]
    assert recipe["depends_on"] == [install["id"]]
    assert ".loompa/platforms/vercel.yaml" in recipe["description"]
    constitution = factory.paths.constitution.read_text()
    assert TECH_SECTION in constitution and "Vercel para hospedagem: adotado" in constitution
    assert (factory.paths.decisions / done["adr"]).is_file()
    assert "decisão: seguir" in knowledge("Vercel") and "Serve e cabe" in knowledge("Vercel")
    await ctx.aclose()


async def test_no_is_recorded_too_and_closes_the_epic(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ad = Adopter(ctx)
    item = await ad.start("MongoDB", area="database")
    deliver(ctx, item["viability_story"])
    ad.tick()
    await ad.decide(item["id"], False, note="caro demais")
    assert ad.get(item["id"])["status"] == "rejected"
    assert "MongoDB para banco de dados: não adotado" in factory.paths.constitution.read_text()
    assert ctx.store.get_epic(item["epic_id"])["status"] == "dropped"
    await ctx.aclose()


@pytest.mark.parametrize(
    ("change", "complaint"),
    [
        (("binaries: [npx]", "binaries: [npx, rm]"), "never allowed"),
        (("binaries: [npx]", "binaries: [bash]"), "never allowed"),
        (("{artefact}", "{home}"), "unknown placeholder"),
        (("  status: {run: [npx, --yes, vercel, ls], live: Ready}\n", ""), "'status' is required"),
        (("[npx, --yes, vercel, rollback", "[vercel, rollback"), "not in binaries"),
        (("env: {VERCEL_TOKEN: VERCEL_TOKEN}", "env: {VERCEL_TOKEN: abc123}"), "names only"),
    ],
)
def test_a_recipe_breaking_a_rule_is_refused(change, complaint):
    with pytest.raises(RecipeError, match=complaint):
        parse_recipe(RECIPE.replace(*change))


def test_a_valid_recipe_reads_in_plain_words():
    r = parse_recipe(RECIPE, name="vercel")
    assert r.binaries == ["npx"] and r.steps[0]["env"] == "VERCEL_TOKEN"
    assert any("versão de teste" in line for line in r.plain())


class Calls:
    def __init__(self, replies):
        self.argv, self.envs, self.replies = [], [], list(replies)

    def __call__(self, argv, cwd, env, timeout):  # noqa: ANN001
        self.argv.append(list(argv))
        self.envs.append(dict(env))
        return self.replies.pop(0) if self.replies else RunResult(0, "Ready", "")


def write_recipe(root, text=RECIPE) -> None:
    path = recipe_path(root, "vercel")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_the_recipe_runs_only_the_approved_text_and_without_a_shell(tmp_path):
    from loompa.config.schema import PublishConfig

    write_recipe(tmp_path)
    digest = parse_recipe(RECIPE).digest
    calls = Calls([RunResult(0, "Preview: https://app-abc123.vercel.app")])
    cfg = PublishConfig(platform="vercel")
    p = RecipePlatform(cfg, tmp_path, {"VERCEL_TOKEN": "tok"}, runner=calls, approved=digest)
    rel = p.deploy("staging", "f" * 40, artefact=tmp_path / "kept")
    assert rel.url == "https://app-abc123.vercel.app"
    assert calls.argv[0] == ["npx", "--yes", "vercel", "deploy", str(tmp_path / "kept"), "--yes"]
    assert calls.envs[0] == {"VERCEL_TOKEN": "tok"}  # the secret only in the environment
    write_recipe(tmp_path, RECIPE.replace("vercel, ls", "vercel, list"))  # edited after approval
    edited = RecipePlatform(cfg, tmp_path, {}, runner=calls, approved=digest)
    with pytest.raises(PlatformError, match="not the approved one"):
        edited.promote(Release(env="staging", id="x", url="u", sha="s"))
    unapproved = RecipePlatform(cfg, tmp_path, {}, runner=calls)
    with pytest.raises(PlatformError):
        unapproved.deploy("staging", "s")


async def test_a_merged_recipe_asks_approval_then_rehearses_before_production(
    factory: Factory, monkeypatch
):
    ctx = make_ctx(factory)  # not the dry-run: the recipe itself runs, on a fake runner
    write_recipe(ctx.root)
    git("add", ".loompa/platforms/vercel.yaml", cwd=ctx.root)
    git("commit", "-qm", "feat: vercel recipe", cwd=ctx.root)
    pub = Publisher(ctx)
    pub.note_merge(git("rev-parse", "HEAD", cwd=ctx.root))
    card = pending(ctx, REF_RECIPE)[0]
    assert "npx" in card.context and not card.executive_audit()
    await Scheduler(ctx).aanswer(card.id, FounderAnswer(option_key="approve"))
    await drain()
    assert ctx.config.publish.platform == "vercel" and pub.learned
    step = pending(ctx, REF_STEP)[0]
    assert step.guide["field"] == "Token"

    calls = Calls([RunResult(0, "https://app-v1.vercel.app"), RunResult(0, "promoted")])
    monkeypatch.setattr(
        "loompa.publishing.make_platform",
        lambda name, cfg, root, secrets, **kw: RecipePlatform(
            cfg, root, secrets, runner=calls, approved=kw.get("approved", "")
        ),
    )

    async def ok(self, rel):  # noqa: ANN001
        return {"ok": True, "problems": [], "at": "", "shots": []}

    monkeypatch.setattr(Publisher, "check", ok)
    monkeypatch.setattr(Publisher, "_build", lambda self, adapter, sha: ctx.root)
    pub.save_value("vercel.token", "tok")
    assert pub.verify_step("vercel.token").ok and pub.ready()
    data = pub.load()
    data["recipes"]["vercel"]["proven"] = False
    pub.save(data)
    rel = {
        "id": "early",
        "env": "staging",
        "url": "u",
        "sha": "s",
        "at": "",
        "status": "staged",
        "accepted": {"at": "", "by": "founder"},
    }
    data["releases"].append(rel)
    pub.save(data)
    with pytest.raises(PublishRefused, match="rehearsal"):
        await pub.promote("early")  # accepted, but the recipe never ran on staging
    pub.note_merge(git("rev-parse", "HEAD", cwd=ctx.root))
    staged = await pub.deploy_staging()
    assert pub.recipe_state("vercel")["proven"]
    assert "receita ensaiada" in knowledge("vercel")
    assert pending(ctx, REF_PROMOTE)
    pub.accept(staged["id"])
    live = await pub.promote(staged["id"])
    assert live["env"] == "production" and any(a[3] == "promote" for a in calls.argv)
    await ctx.aclose()


def test_knowledge_lives_in_the_hub_shared_by_factories():
    learn("Fly.io", "decisão: seguir", "Área: hospedagem.", factory="a")
    learn("fly.io", "incidentes", "- máquina parada", factory="b")
    assert knowledge_path("Fly.io") == knowledge_path("fly-io")
    text = knowledge("Fly.io")
    assert "· a ·" in text and "· b ·" in text
