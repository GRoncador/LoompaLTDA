"""Platform adapters (plan 18.1, ADR-0044): command shapes from the supplier docs, parsing of
their output, and founder texts that pass the executive audit. No network: a fake runner and a
fake HTTP stand in for the CLIs and the REST APIs."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from loompa.comms import audit_executive_text
from loompa.config.schema import PublishConfig
from loompa.platforms import (
    CloudflarePlatform,
    FakePlatform,
    FirebasePlatform,
    PlatformError,
    Release,
    RunResult,
    make_platform,
)


class Calls:
    def __init__(self, replies: list[RunResult] | None = None):
        self.argv: list[list[str]] = []
        self.envs: list[dict[str, str]] = []
        self.replies = list(replies or [])

    def __call__(self, argv, cwd, env, timeout):  # noqa: ANN001
        self.argv.append(list(argv))
        self.envs.append(dict(env))
        return self.replies.pop(0) if self.replies else RunResult(0, "", "")


class Http:
    def __init__(self, table: dict[tuple[str, str], tuple[int, object]]):
        self.table = table
        self.seen: list[tuple[str, str, dict]] = []

    def __call__(self, method, url, headers):  # noqa: ANN001
        self.seen.append((method, url, dict(headers)))
        for (m, frag), reply in self.table.items():
            if m == method and frag in url:
                return reply
        return 404, {}


def _fb(tmp_path: Path, calls: Calls, **cfg) -> FirebasePlatform:
    cred = tmp_path / "sa.json"
    cred.write_text("{}")
    conf = PublishConfig(platform="firebase", project="meu-produto-1a2b", **cfg)
    return FirebasePlatform(
        conf, tmp_path, {"FIREBASE_SERVICE_ACCOUNT": str(cred)}, runner=calls, slug="p"
    )


def test_firebase_staging_is_a_preview_channel_and_production_clones_its_version(tmp_path):
    out = json.dumps(
        {
            "status": "success",
            "result": {
                "meu-produto-1a2b": {
                    "site": "meu-produto-1a2b",
                    "url": "https://meu-produto-1a2b--staging-x1.web.app",
                    "version": "abc123",
                    "expireTime": "2026-11-11T00:00:00Z",
                }
            },
        }
    )
    calls = Calls([RunResult(0, "i  deploying\n" + out)])
    fb = _fb(tmp_path, calls)
    rel = fb.deploy("staging", "f00d" * 10)
    argv = calls.argv[0]
    assert "hosting:channel:deploy" in argv and "staging" in argv and "--json" in argv
    assert calls.envs[0]["GOOGLE_APPLICATION_CREDENTIALS"].endswith("sa.json")
    assert rel.id == "abc123" and rel.url.endswith("web.app")

    prod = fb.promote(rel)
    clone = calls.argv[1]
    assert "hosting:clone" in clone
    assert "meu-produto-1a2b:@abc123" in clone and "meu-produto-1a2b:live" in clone
    assert prod.env == "production" and prod.url == "https://meu-produto-1a2b.web.app"

    fb.rollback(Release(env="production", id="old999", sha="s"))
    assert "meu-produto-1a2b:@old999" in calls.argv[2]


def test_firebase_functions_follow_the_release_and_data_is_a_migration(tmp_path):
    (tmp_path / "functions").mkdir()
    out = json.dumps(
        {"result": {"s": {"site": "s", "url": "https://s--staging.web.app", "version": "v1"}}}
    )
    calls = Calls([RunResult(0, out)])
    fb = _fb(tmp_path, calls, staging_project="meu-produto-stg")
    fb.deploy("staging", "abc")
    assert "functions" in calls.argv[1]
    assert "meu-produto-stg" in calls.argv[1]
    fb.promote(Release(env="staging", id="v1", sha="abc"))
    assert any("functions" in a and "meu-produto-1a2b" in a for a in calls.argv[2:])
    migs = fb.migrations(["src/app.js", "firestore.rules"])
    assert [m.key for m in migs] == ["firestore:rules"]
    assert any(r.key == "firebase.blaze" for r in fb.requirements())


def test_firebase_refuses_to_deploy_production_directly(tmp_path):
    with pytest.raises(PlatformError):
        _fb(tmp_path, Calls()).deploy("production", "abc")


def test_firebase_verify_checks_the_project_id_and_the_key(tmp_path):
    fb = _fb(tmp_path, Calls([RunResult(1, "", "403")]))
    assert fb.verify("firebase.project").ok
    bad = FirebasePlatform(PublishConfig(project="X"), tmp_path, {}, runner=Calls())
    assert not bad.verify("firebase.project").ok
    assert not bad.verify("firebase.credentials").ok
    check = fb.verify("firebase.credentials")
    assert not check.ok and "papel" in check.missing


def test_firebase_cost_is_unknown_and_says_why(tmp_path):
    c = _fb(tmp_path, Calls()).costs(datetime.now(UTC), datetime.now(UTC))
    assert not c.known and "alerta" in c.reason


def _cf(tmp_path: Path, calls: Calls, http: Http, **cfg) -> CloudflarePlatform:
    conf = PublishConfig(platform="cloudflare", project="meu-site", **cfg)
    secrets = {"CLOUDFLARE_API_TOKEN": "tok", "CLOUDFLARE_ACCOUNT_ID": "a" * 32}
    return CloudflarePlatform(conf, tmp_path, secrets, runner=calls, http=http, slug="meu-site")


def test_pages_staging_keeps_the_folder_and_production_uploads_the_same(tmp_path):
    built = tmp_path / "kept"
    built.mkdir()
    calls = Calls(
        [
            RunResult(
                0, "✨ Deployment complete! Take a peek over at https://1a2b3c4d.meu-site.pages.dev"
            ),
            RunResult(0, "✨ Deployment complete! https://9f8e7d6c.meu-site.pages.dev"),
        ]
    )
    http = Http({("GET", "/pages/projects/meu-site"): (200, {"success": True})})
    cf = _cf(tmp_path, calls, http)
    rel = cf.deploy("staging", "abc123", artefact=built)
    assert calls.argv[0][-9:] == [
        "deploy",
        str(built),
        "--project-name",
        "meu-site",
        "--branch",
        "staging",
        "--commit-hash",
        "abc123",
        "--commit-dirty=true",
    ]
    assert calls.envs[0] == {"CLOUDFLARE_API_TOKEN": "tok", "CLOUDFLARE_ACCOUNT_ID": "a" * 32}
    assert rel.id == "1a2b3c4d" and rel.artefact == str(built)
    prod = cf.promote(rel)
    assert str(built) in calls.argv[1] and "main" in calls.argv[1]
    assert prod.id == "9f8e7d6c" and prod.url == "https://meu-site.pages.dev"


def test_pages_rollback_uses_the_full_production_id(tmp_path):
    full = "9f8e7d6c-0000-4000-8000-000000000000"
    http = Http(
        {
            ("POST", "/rollback"): (200, {"success": True, "result": {"id": full}}),
            ("GET", "/deployments"): (
                200,
                {"result": [{"id": full, "environment": "production", "url": "u"}]},
            ),
        }
    )
    cf = _cf(tmp_path, Calls(), http)
    cf.rollback(Release(env="production", id="9f8e7d6c", sha="s"))
    assert any(m == "POST" and f"/deployments/{full}/rollback" in u for m, u, _ in http.seen)


def test_pages_promote_refuses_without_the_kept_folder(tmp_path):
    cf = _cf(tmp_path, Calls(), Http({}))
    with pytest.raises(PlatformError):
        cf.promote(Release(env="staging", id="x", sha="s", artefact=str(tmp_path / "gone")))


def test_workers_upload_a_version_and_deploy_exactly_it(tmp_path):
    vid = "0a1b2c3d-1111-4222-8333-444455556666"
    calls = Calls(
        [
            RunResult(
                0,
                f"Worker Version ID: {vid}\nVersion Preview URL: https://0a1b2c3d-meu-site.x.workers.dev\n"
                "Version Preview Alias URL: https://staging-meu-site.x.workers.dev",
            ),
            RunResult(0, "ok"),
            RunResult(0, json.dumps({"versions": [{"version_id": vid, "percentage": 100}]})),
        ]
    )
    cf = _cf(tmp_path, calls, Http({}), cloudflare_kind="workers")
    rel = cf.deploy("staging", "abcdef1234567890")
    assert "versions" in calls.argv[0] and "--preview-alias" in calls.argv[0]
    assert rel.id == vid and rel.url.startswith("https://staging-")
    cf.promote(rel)
    assert f"{vid}@100%" in calls.argv[1] and "-y" in calls.argv[1]
    assert not cf.builds_static()


def test_cloudflare_token_verify_and_costs(tmp_path):
    http = Http(
        {
            ("GET", "/user/tokens/verify"): (200, {"result": {"status": "active"}}),
            ("GET", "/billable/usage"): (
                200,
                {
                    "result": [
                        {"BilledCost": 1.5, "x_ProductFamilyName": "Workers"},
                        {"BilledCost": 0.25, "x_ProductFamilyName": "Workers"},
                        {"ConsumedQuantity": 3},
                    ]
                },
            ),
            ("GET", "/accounts/"): (200, {}),
        }
    )
    cf = _cf(tmp_path, Calls(), http)
    assert cf.verify("cloudflare.token").ok
    assert cf.verify("cloudflare.account").ok
    c = cf.costs(datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 12, tzinfo=UTC))
    assert c.known and c.usd == 1.75 and c.lines == [("Workers", 1.75)]
    denied = _cf(tmp_path, Calls(), Http({("GET", "/billable/usage"): (403, {"success": False})}))
    assert not denied.costs(datetime.now(UTC), datetime.now(UTC)).known


@pytest.mark.parametrize("name", ["firebase", "cloudflare", "fake"])
def test_founder_steps_pass_the_executive_audit(tmp_path, name):
    (tmp_path / "functions").mkdir()
    p = make_platform(
        name,
        PublishConfig(project="meu-produto-1a2b", budget_usd_month=20),
        tmp_path,
        {},
        slug="meu-produto",
    )
    founder = [r for r in p.requirements() if r.owner == "founder"]
    assert founder and any(r.owner == "factory" for r in p.requirements())
    for r in founder:
        text = "\n".join([r.title, r.why, *r.steps, r.key_label])
        assert audit_executive_text(text) == [], (r.key, audit_executive_text(text))
        assert all(link.url.startswith("https://") for link in r.links)


def test_fake_platform_round_trip(tmp_path):
    p = FakePlatform(PublishConfig(), tmp_path, {"LOOMPA_FAKE_DEPLOY_TOKEN": "x"})
    assert p.verify("fake.token").ok
    rel = p.deploy("staging", "abc")
    assert p.status("staging").version == rel.id
    prod = p.promote(rel)
    assert p.status("production").live and prod.id == rel.id
