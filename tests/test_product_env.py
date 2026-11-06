"""Plan 27.3.3: the product's own variables (`env:` in loompa.run.yaml, names only) reach its
install, start, tests and smoke from the secrets files, for the environment the founder chose;
nothing passes while undecided, a production-looking key stays out on `test`, and command output
never carries a value."""

from pathlib import Path

import pytest

from loompa import product_env, run_contract
from loompa.aci.runner import run_command
from loompa.comms import FounderAnswer
from loompa.config.store import load_config, save_config
from test_engine import factory  # noqa: F401

CONTRACT = "interface: none\nenv: [SUPABASE_URL, STRIPE_SECRET_KEY]\n"


def test_the_contract_takes_names_only():
    assert run_contract.parse(CONTRACT).env == ["SUPABASE_URL", "STRIPE_SECRET_KEY"]
    with pytest.raises(run_contract.ContractError):
        run_contract.parse("interface: none\nenv: [sk_test_abc]\n")
    with pytest.raises(run_contract.ContractError):
        run_contract.parse("interface: none\nenv: {SUPABASE_URL: x}\n")


def test_resolve_follows_the_founders_choice():
    secrets = {"SUPABASE_URL": "https://x.supabase.co", "STRIPE_SECRET_KEY": "sk_live_123456"}
    names = ["SUPABASE_URL", "STRIPE_SECRET_KEY", "RESEND_API_KEY"]
    assert product_env.resolve(names, "undecided", secrets).values == {}
    assert product_env.resolve(names, "none", secrets).values == {}
    test = product_env.resolve(names, "test", secrets)
    assert test.values == {"SUPABASE_URL": "https://x.supabase.co"}
    assert test.held == ["STRIPE_SECRET_KEY"] and test.missing == ["RESEND_API_KEY"]
    prod = product_env.resolve(names, "production", secrets)
    assert prod.values["STRIPE_SECRET_KEY"] == "sk_live_123456"
    assert product_env.looks_live("DATABASE_URL_PROD", "postgres://x")
    assert product_env.services_of(["NEXT_PUBLIC_SUPABASE_URL", "STRIPE_KEY", "X_Y"]) == [
        "Supabase",
        "Stripe",
    ]


async def _probe(root: Path) -> str:
    res = await run_command("python -c \"import os;print(os.environ.get('SUPABASE_URL'))\"", root)
    return res.stdout.strip()


async def test_commands_get_the_values_masked_and_worktrees_find_their_factory(factory):
    from test_engine import make_ctx

    root = factory.root
    (root / "loompa.run.yaml").write_text(CONTRACT)
    from loompa.config.secrets import factory_secrets_path

    factory_secrets_path(root).write_text("SUPABASE_URL=https://abc.supabase.co\n")
    assert await _probe(root) == "None"  # undecided: nothing passes
    cfg = load_config(root)
    cfg.checks.target = "test"
    save_config(root, cfg)
    assert await _probe(root) == "***"  # passed, and masked in what a model reads

    ctx = make_ctx(factory)
    git = ctx.worktrees.as_role("deployer")
    git.git("add", "loompa.run.yaml")
    git.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "contract")
    wt = ctx.worktrees.create("S-201", title="env")
    assert product_env.factory_root(wt.path) == root.resolve()
    assert product_env.product_env(wt.path).values == {"SUPABASE_URL": "https://abc.supabase.co"}
    ctx.close()


async def test_the_founder_is_asked_once_and_the_answer_asks_for_the_missing_keys(factory):
    from test_engine import make_ctx

    (factory.root / "loompa.run.yaml").write_text(CONTRACT)
    ctx = make_ctx(factory)
    assert product_env.ask(ctx, ctx.root)
    assert not product_env.ask(ctx, ctx.root)  # once
    asked = [
        m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == product_env.REF_TARGET
    ]
    assert len(asked) == 1 and not asked[0].executive_audit()
    assert "Supabase, Stripe" in asked[0].context
    assert product_env.on_answer(ctx, asked[0], FounderAnswer(option_key="test"))
    assert ctx.config.checks.target == "test"
    cards = [
        m
        for m in ctx.store.list_messages(ctx.slug)
        if (m.technical_ref or "").startswith(product_env.REF_KEY)
    ]
    assert {c.guide["step"] for c in cards} == {"env:SUPABASE_URL", "env:STRIPE_SECRET_KEY"}
    assert all(not c.executive_audit() for c in cards)
    assert product_env.ask_keys(ctx, ctx.root) == []  # still pending: not asked twice

    assert product_env.verify_step(ctx, "env:SUPABASE_URL") == (
        False,
        "a chave ainda não foi colada",
    )
    product_env.save_value(ctx, "env:STRIPE_SECRET_KEY", "sk_live_999999")
    ok, why = product_env.verify_step(ctx, "env:STRIPE_SECRET_KEY")
    assert not ok and "produção" in why
    product_env.save_value(ctx, "env:SUPABASE_URL", "https://abc.supabase.co")
    assert product_env.verify_step(ctx, "env:SUPABASE_URL") == (True, "")
    with pytest.raises(KeyError):
        product_env.save_value(ctx, "env:OTHER_NAME", "x")  # only what the contract names
    ctx.close()
