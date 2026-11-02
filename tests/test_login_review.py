"""Screens behind the product's sign-in, reviewed without going around its security (plan,
"Revisão de telas atrás de login")."""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from loompa import session as sess
from loompa.comms import FounderMessage, MessageKind, Option
from loompa.design import screen_setup
from loompa.run_contract import ContractError, parse
from test_engine import factory  # noqa: F401

LOGIN = """interface: web
start: [npm, start]
login:
  command: [python, login.py]
  env: [TEST_USER_EMAIL, TEST_USER_PASSWORD]
"""


def test_the_contract_names_the_login_command_and_only_the_secrets_names():
    c = parse(LOGIN)
    assert c.login == ["python", "login.py"] and c.login_env == [
        "TEST_USER_EMAIL",
        "TEST_USER_PASSWORD",
    ]
    with pytest.raises(ContractError, match="NAMES"):
        parse(LOGIN.replace("TEST_USER_PASSWORD", "hunter2-plain"))
    with pytest.raises(ContractError, match="may not run"):
        parse(LOGIN.replace("[python, login.py]", "[curl, https://x]"))


def test_a_screen_marks_it_needs_a_session_and_never_carries_a_password():
    assert screen_setup({"session": True, "password": "x"}) == {"session": True}
    assert screen_setup({"session": "yes"}) == {}


def test_only_this_machine_s_cookies_and_origins_enter_the_browser():
    state = sess.parse_state(
        json.dumps(
            {
                "cookies": [
                    {"name": "sid", "value": "1", "domain": "localhost", "httpOnly": True},
                    {"name": "track", "value": "2", "domain": ".ads.example.com"},
                ],
                "origins": [
                    {
                        "origin": "http://127.0.0.1:5173",
                        "localStorage": [{"name": "t", "value": "a"}],
                    },
                    {
                        "origin": "https://prod.example.com",
                        "localStorage": [{"name": "t", "value": "b"}],
                    },
                ],
            }
        )
    )
    assert [c["name"] for c in state.cookies] == ["sid"]
    assert state.storage_for("http://127.0.0.1:5173/conta") == {"t": "a"}
    assert state.storage_for("https://prod.example.com/") == {}


async def test_the_factory_signs_in_only_here_with_the_account_from_the_secrets(
    tmp_path, monkeypatch
):
    script = tmp_path / "login.py"
    script.write_text(
        "import json, os\n"
        "assert os.environ['LOOMPA_BASE_URL'].startswith('http://127.0.0.1')\n"
        "assert 'OPENROUTER_API_KEY' not in os.environ\n"
        "print('signing in as', os.environ['TEST_USER_EMAIL'], os.environ['TEST_USER_PASSWORD'])\n"
        "json.dump({'cookies': [{'name': 'sid', 'value': 'ok', 'domain': '127.0.0.1'}]},"
        " open(os.environ['LOOMPA_SESSION_FILE'], 'w'))\n"
    )
    contract = parse(LOGIN.replace("[python, login.py]", f"[{sys.executable}, login.py]"))
    secrets = {"TEST_USER_EMAIL": "teste@local", "TEST_USER_PASSWORD": "s3cret-password"}
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-should-not-leak-000000000000")
    made = tmp_path / "outside-the-repo"

    def mkdtemp(prefix: str) -> str:
        made.mkdir()
        return str(made)

    monkeypatch.setattr(sess.tempfile, "mkdtemp", mkdtemp)
    async with sess.signed_in(tmp_path, contract, "http://127.0.0.1:5173", secrets) as s:
        assert s.cookies[0]["value"] == "ok" and (made / "session.json").is_file()
    assert not made.exists()  # the session is gone when the comparison ends
    with pytest.raises(sess.SignInError, match="only on this machine"):
        await sess.sign_in(tmp_path, contract, "https://meu-produto.com", secrets, tmp_path)
    with pytest.raises(sess.SignInError, match="TEST_USER_PASSWORD"):
        await sess.sign_in(
            tmp_path, contract, "http://127.0.0.1:1", {"TEST_USER_EMAIL": "a"}, tmp_path
        )


async def test_a_failing_login_never_shows_the_password(tmp_path):
    script = tmp_path / "login.py"
    script.write_text(
        "import os, sys\nprint('bad password', os.environ['TEST_USER_PASSWORD'])\nsys.exit(3)\n"
    )
    contract = parse(LOGIN.replace("[python, login.py]", f"[{sys.executable}, login.py]"))
    secrets = {"TEST_USER_EMAIL": "teste@local", "TEST_USER_PASSWORD": "s3cret-password"}
    with pytest.raises(sess.SignInError) as err:
        await sess.sign_in(tmp_path, contract, "http://127.0.0.1:1", secrets, tmp_path)
    assert "s3cret-password" not in str(err.value) and "exited 3" in str(err.value)


def _approved(root: Path, setup: dict) -> None:
    folder = root / ".loompa" / "design" / "SF-1" / "approved" / "conta"
    folder.mkdir(parents=True)
    for v in ("desktop", "mobile"):
        (folder / f"main.{v}.png").write_bytes(b"png")
    manifest = {
        "screens": [
            {
                "id": "conta",
                "title": "Minha conta",
                "dir": "conta",
                "states": ["main"],
                "route": "/conta",
                "setup": setup,
            }
        ]
    }
    (folder.parent / "manifest.json").write_text(json.dumps(manifest))


async def test_a_screen_behind_login_is_never_skipped_in_silence(tmp_path, monkeypatch):
    from loompa.design import check

    root, wt = tmp_path / "factory", tmp_path / "wt"
    wt.mkdir()
    _approved(root, {"session": True})
    (wt / "loompa.run.yaml").write_text("interface: web\nstart: [npm, start]\n")
    looked: list = []

    @asynccontextmanager
    async def served(worktree, cmd):
        yield SimpleNamespace(base="http://127.0.0.1:5173/")

    async def look_at(targets, session=None):
        looked.append((targets, session))
        return [SimpleNamespace(shots={}, a11y=[]) for _ in targets]

    monkeypatch.setattr(check, "served", served)
    monkeypatch.setattr(check, "look_at", look_at)
    kw = dict(smoke_cmd="npm start", shots_dir=tmp_path, threshold=0.12, viewer=None)
    state = SimpleNamespace(story_id="SF-1")
    out = await check.check_design(root, wt, state, "", **kw)
    assert out.behind_login == ["Minha conta"] and looked == []  # asked, not photographed
    # with the product's own login: opened signed in
    (wt / "loompa.run.yaml").write_text(
        LOGIN.replace("[python, login.py]", f"[{sys.executable}, login.py]")
    )
    (wt / "login.py").write_text(
        "import json, os\njson.dump({'cookies': [{'name': 'sid', 'value': 'ok', 'domain': '127.0.0.1'}]},"
        " open(os.environ['LOOMPA_SESSION_FILE'], 'w'))\n"
    )
    secrets = {"TEST_USER_EMAIL": "a@b", "TEST_USER_PASSWORD": "s3cret-password"}
    out = await check.check_design(root, wt, state, "", secrets=secrets, **kw)
    assert not out.behind_login and looked[-1][1].cookies[0]["name"] == "sid"


def test_the_delivery_asks_and_the_answer_files_the_login_card(monkeypatch):
    from loompa.agents.deployer import LOGIN_STORY_OPTION, login_question
    from loompa.agents.inspector import BEHIND_LOGIN_KEY

    state = SimpleNamespace(extra={BEHIND_LOGIN_KEY: ["Minha conta"]})
    msg = FounderMessage(
        factory="f",
        kind=MessageKind.DELIVERY,
        title="Entrega pronta para revisão",
        context="Resumo.",
        options=[
            Option(key="approve", label="Aprovar e liberar"),
            Option(key="changes", label="Pedir ajustes"),
        ],
    )
    login_question(msg, state)
    assert msg.context.startswith("Atenção: “Minha conta” fica atrás do login")
    assert [o.key for o in msg.options] == ["approve", LOGIN_STORY_OPTION, "changes"]
    assert msg.options[0].label == "Aprovar sem conferir essas telas"


async def test_the_founder_s_answer_records_the_decision_and_files_the_card(factory):  # noqa: F811
    from loompa.agents.deployer import LOGIN_DECISION_KEY, LOGIN_STORY_OPTION
    from loompa.agents.inspector import BEHIND_LOGIN_KEY
    from loompa.comms import FounderAnswer
    from loompa.engine import load_state
    from loompa.engine.graph import BlockedReason, apply_founder_answer
    from test_engine import make_ctx, seed_story

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Tela da conta")
    state = load_state(ctx, sid)
    state.extra[BEHIND_LOGIN_KEY] = ["Minha conta"]
    state.blocked_reason = BlockedReason.DELIVERY
    msg = FounderMessage(factory=ctx.slug, kind=MessageKind.DELIVERY, title="t", context="c")
    state = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key=LOGIN_STORY_OPTION))
    decision = state.extra[LOGIN_DECISION_KEY]
    assert decision["choice"] == "story" and state.stage.value == "DONE"
    card = ctx.store.get_story(decision["card"])
    assert card["stage"] == "BACKLOG" and "loompa.run.yaml" in card["description"]
    await ctx.aclose()
