"""Plan 27.3.2: a repository that already lives in Firebase and publishes from GitHub is seen as
such at the opening, and the Firebase adapter keeps its project and its `firebase.json`."""

import json
from pathlib import Path

import pytest

from loompa.config.schema import PublishConfig
from loompa.factory import bootstrap_factory
from loompa.onboarding import BrownfieldScanner
from loompa.onboarding.scanner import draft_constitution_from_audit
from loompa.platforms.firebase import FirebasePlatform

WORKFLOW_MERGE = """\
name: Deploy to Firebase Hosting on merge
on:
  push:
    branches:
      - main
jobs:
  build_and_deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: FirebaseExtended/action-hosting-deploy@v0
        with:
          channelId: live
"""
WORKFLOW_PR = """\
name: Deploy to Firebase Hosting on PR
on: pull_request
jobs:
  build_and_preview:
    runs-on: ubuntu-latest
    steps:
      - uses: FirebaseExtended/action-hosting-deploy@v0
"""
WORKFLOW_TESTS = """\
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: npm test
"""


def _firebase_repo(root: Path) -> Path:
    root.mkdir(exist_ok=True)
    (root / "firebase.json").write_text(
        json.dumps({"hosting": {"public": "build"}, "functions": {"source": "functions"}})
    )
    (root / ".firebaserc").write_text(json.dumps({"projects": {"default": "loja-prod-1a2b"}}))
    (root / "firestore.rules").write_text("rules_version = '2';\n")
    (root / "functions").mkdir()
    (root / "functions" / "index.js").write_text("exports.x = 1;\n")
    (root / "package.json").write_text(
        json.dumps({"dependencies": {"firebase": "^11", "react": "^19"}})
    )
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "firebase-hosting-merge.yml").write_text(WORKFLOW_MERGE)
    (wf / "firebase-hosting-pull-request.yml").write_text(WORKFLOW_PR)
    (wf / "tests.yml").write_text(WORKFLOW_TESTS)
    return root


def test_the_scanner_sees_firebase_and_the_workflows_that_publish(tmp_path):
    audit = BrownfieldScanner(_firebase_repo(tmp_path / "loja")).scan()
    fb = audit.firebase
    assert fb and fb.project == "loja-prod-1a2b" and fb.hosting_public == "build" and fb.functions
    assert {"firebase.json", ".firebaserc", "firestore.rules"} <= set(fb.files)
    assert "Firestore (Firebase)" in audit.stack.databases
    assert "Firebase" in audit.stack.frameworks
    by_path = {w.path.rsplit("/", 1)[-1]: w for w in audit.deploy_workflows}
    assert set(by_path) == {"firebase-hosting-merge.yml", "firebase-hosting-pull-request.yml"}
    assert by_path["firebase-hosting-merge.yml"].on_push == ["main"]
    assert by_path["firebase-hosting-pull-request.yml"].on_pull_request
    from loompa.comms import audit_executive_text

    told = [w for w in audit.warnings if "GitHub" in w]
    assert len(told) == 2 and any("a cada envio para main" in w for w in told)
    assert not [v for w in told for v in audit_executive_text(w)]
    text = draft_constitution_from_audit(audit, "Loja")
    assert "loja-prod-1a2b" in text and "firestore.rules" in text and "Deploy existente" in text


def test_a_repo_without_firebase_has_none(brownfield_repo):
    audit = BrownfieldScanner(brownfield_repo).scan()
    assert audit.firebase is None and not audit.deploy_workflows


def test_the_opening_takes_the_project_it_already_has(tmp_path, hub):
    import subprocess

    root = _firebase_repo(tmp_path / "loja")
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    result = bootstrap_factory(root, store=hub)
    pub = result.factory.config.publish
    assert pub.project == "loja-prod-1a2b" and pub.output_dir == "build"
    assert pub.platform == "local"  # publishing stays the founder's decision


def test_the_adapter_confirms_an_existing_project_and_keeps_firebase_json(tmp_path):
    root = _firebase_repo(tmp_path / "loja")
    adapter = FirebasePlatform(PublishConfig(platform="firebase"), root, {}, slug="loja")
    assert adapter.project == "loja-prod-1a2b"
    reqs = {r.key: r for r in adapter.requirements()}
    assert reqs["firebase.project"].title == "Confirmar o projeto do Firebase"
    assert "sem reescrevê-la" in reqs["firebase.files"].title
    assert adapter.verify("firebase.project").ok

    fresh = tmp_path / "novo"
    fresh.mkdir()
    new = FirebasePlatform(PublishConfig(platform="firebase"), fresh, {}, slug="novo")
    assert new.project == ""
    assert {r.key: r for r in new.requirements()}["firebase.project"].title.startswith("Criar")


def test_other_hosting_and_cloud_services_are_seen_by_their_files_and_libraries(tmp_path):
    root = tmp_path / "app"
    (root / "supabase").mkdir(parents=True)
    (root / "supabase" / "config.toml").write_text('project_id = "app-abc"\n')
    (root / "vercel.json").write_text("{}")
    (root / "fly.toml").write_text("app = 'app-api'\n")
    (root / "app.json").write_text('{"name": "not heroku"}')  # a common name: needs its signs
    (root / "template.yaml").write_text("Resources: {}\n")  # not SAM without its header
    (root / "package.json").write_text(
        json.dumps({"dependencies": {"stripe": "1", "@sentry/react": "1", "react": "19"}})
    )
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "deploy.yml").write_text(
        "on:\n  push:\n    branches: [main]\njobs:\n  d:\n    steps:\n"
        "      - run: npx vercel deploy --prod\n"
    )
    audit = BrownfieldScanner(root).scan()
    by = {s.name: s for s in audit.services}
    assert set(by) == {"Supabase", "Vercel", "Fly.io", "Stripe", "Sentry"}
    assert by["Supabase"].project == "app-abc" and by["Fly.io"].project == "app-api"
    assert by["Stripe"].libraries == ["stripe"]
    assert [(w.target, w.on_push) for w in audit.deploy_workflows] == [("Vercel", ["main"])]
    text = draft_constitution_from_audit(audit, "App")
    assert "Serviço externo em uso: Supabase" in text and "`app-abc`" in text

    from loompa.comms import audit_executive_text
    from loompa.onboarding import executive_onboarding_summary

    line = next(
        ln for ln in executive_onboarding_summary(audit, "App").splitlines() if "de fora" in ln
    )
    assert "Supabase (dados e login)" in line and not audit_executive_text(line)


def test_the_cloudflare_adapter_keeps_an_existing_wrangler_config(tmp_path):
    from loompa.platforms.cloudflare import CloudflarePlatform

    (tmp_path / "wrangler.toml").write_text('name = "app"\n')
    cfg = PublishConfig(platform="cloudflare", cloudflare_kind="workers")
    reqs = {r.key: r for r in CloudflarePlatform(cfg, tmp_path, {}, slug="app").requirements()}
    assert "sem reescrevê-la" in reqs["cloudflare.files"].title


def test_the_opening_report_promises_only_what_the_code_does(tmp_path):
    """Plan 27.3.4 (B9): no "answer 'confirmo'" with no message behind it, no base suite or
    linter some Loompa was said to bring, no memory indexing that never ran."""
    from loompa.comms import audit_executive_text
    from loompa.onboarding import executive_onboarding_summary

    root = tmp_path / "bare"
    root.mkdir()
    (root / "app.py").write_text("print(1)\n")
    audit = BrownfieldScanner(root).scan()
    text = executive_onboarding_summary(audit, "Bare")
    for gone in ("confirmo", "Indexou", "suíte base", "proporá", "começará"):
        assert gone not in text
    assert "conversa de abertura" in text
    body = "\n".join(ln.lstrip("#- ") for ln in text.splitlines())
    assert not audit_executive_text(body)


def test_a_monorepos_packages_join_the_gate(tmp_path):
    """Plan 27.3.7 (B6): `functions/` had its own tests and lint, outside the gate."""
    root = tmp_path / "mono"
    (root / "functions").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}}))
    (root / "functions" / "package.json").write_text(
        json.dumps({"scripts": {"test": "jest", "lint": "eslint ."}})
    )
    audit = BrownfieldScanner(root).scan()
    assert audit.subpackages == ["functions"]
    assert audit.suggested_commands["test"] == "npm run test && npm --prefix functions run test"
    assert audit.suggested_commands["lint"] == "npm --prefix functions run lint"

    from loompa.kickoff import run_hints

    assert any("functions/" in h for h in run_hints(root))


async def test_a_chained_command_runs_part_by_part_and_stops_at_the_first_failure(tmp_path):
    from loompa.aci.runner import run_command

    ok = await run_command('python -c "print(1)" && python -c "print(2)"', tmp_path)
    assert ok.ok and ok.stdout.split() == ["1", "2"]
    bad = await run_command('python -c "import sys; sys.exit(3)" && python -c "print(2)"', tmp_path)
    assert bad.returncode == 3 and "2" not in bad.stdout


async def test_a_contracts_install_chains_its_packages(tmp_path):
    from loompa import run_contract

    with pytest.raises(run_contract.ContractError):
        run_contract.parse('interface: none\ninstall: [npm, ci, "&&", rm, -rf, x]\n')
    (tmp_path / "functions").mkdir()
    contract = run_contract.parse(
        "interface: none\n"
        "install: [python, -c, \"open('a','w').close()\", \"&&\","
        " python, -c, \"open('b','w').close()\"]\n"
    )
    assert await run_contract.install(tmp_path, contract) == ""
    assert (tmp_path / "a").is_file() and (tmp_path / "b").is_file()
