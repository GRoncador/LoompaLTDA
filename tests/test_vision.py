"""The vision slot: suggestion, bench and what a seen deviation does (plan: tier de leitura de
imagem, 15/10). No network: the catalogue, the AA list and the answers are fixtures."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from loompa.bench import vision
from loompa.config.schema import LoompaConfig
from loompa.llm import vision_catalog
from loompa.llm.providers import MockProvider
from test_dashboard import client  # noqa: F401


def _item(oid: str, inputs: list[str], prompt: str = "0.000001", completion: str = "0.000002"):
    return {
        "id": oid,
        "name": oid,
        "architecture": {"input_modalities": inputs, "output_modalities": ["text"]},
        "pricing": {"prompt": prompt, "completion": completion},
    }


CATALOG = [
    _item("acme/seer-pro", ["text", "image"], "0.000002", "0.00001"),  # strong, dear
    _item("acme/seer-flash", ["text", "image"], "0.0000002", "0.0000008"),  # strong enough, cheap
    _item("acme/seer-mini", ["text", "image"], "0.0000001", "0.0000002"),  # weak
    _item("acme/seer-flash:batch", ["text", "image"]),  # answers hours later
    _item("acme/writer", ["text"]),  # reads no picture, even if it ranks first
    _item("acme/seer-new", ["text", "image"]),  # in the catalogue, not rated yet
]


def _rated(score: float, usd: float) -> dict:
    return {"general": {"score": score, "task_usd": usd, "task_value": round(score / usd, 1),
                        "task_basis": "estimate", "unit": "tarefa"}}  # fmt: skip


TABLE = {
    "acme/seer-pro": _rated(60, 0.30),
    "acme/seer-flash": _rated(52, 0.05),
    "acme/seer-mini": _rated(25, 0.01),
    "acme/writer": _rated(70, 0.01),
}


def test_the_suggestion_is_the_tier2_rule_among_the_models_that_take_images():
    """No measurement of the factory's own: any founder gets a list, and it follows the catalogue."""
    out = vision_catalog.suggest(TABLE, CATALOG)
    ids = [p["openrouter_id"] for p in out["picks"]]
    assert out["basis"] == "ranking" and "50%" in out["note"]
    assert ids == ["acme/seer-flash", "acme/seer-pro"]  # mini is under half the best score
    assert out["considered"] == 3  # the writer reads no picture, the new one has no score yet
    # a new model that reads images and is rated comes in without any bench
    out = vision_catalog.suggest({**TABLE, "acme/seer-new": _rated(58, 0.02)}, CATALOG)
    assert out["picks"][0]["openrouter_id"] == "acme/seer-new"


def test_the_vision_bench_brakes_a_model_that_failed_it_but_does_not_shrink_the_list():
    measured = {
        "openrouter/acme/seer-flash": {
            "accuracy": 0.625, "correct": 5, "cases": 8, "invented": 0, "cost_per_case_usd": 0.001,
        },
        "openrouter/acme/seer-pro": {
            "accuracy": 1.0, "correct": 8, "cases": 8, "invented": 0, "cost_per_case_usd": 0.01,
        },
        "plan_go/seer-pro": {  # the same model through another provider: pooled
            "accuracy": 0.75, "correct": 6, "cases": 8, "invented": 0, "cost_per_case_usd": 0.03,
        },
    }  # fmt: skip
    out = vision_catalog.suggest(TABLE, CATALOG, measured, configured=["acme/seer-pro"])
    assert [p["openrouter_id"] for p in out["picks"]] == ["acme/seer-pro", "acme/seer-flash"]
    pro = out["picks"][0]
    assert pro["configured"] is True
    assert (pro["bench"]["correct"], pro["bench"]["cases"]) == (14, 16)
    assert pro["bench"]["cost_per_case_usd"] == 0.02


def test_a_factory_without_vision_says_so():
    cfg = LoompaConfig()
    assert vision_catalog.lacks_vision(cfg)
    cfg.design.gate = "off"
    assert not vision_catalog.lacks_vision(cfg)


def test_the_bench_scores_the_verdict_the_named_problem_and_invented_ones():
    cases = {c.id: c for c in vision.load_cases()}
    lcd = cases["sf003-r2-lcd-lost-green"]
    assert vision.score(
        lcd, {"ok": False, "issues": [{"problem": "The LCD lost its green background"}]}
    )[2]
    # a problem reported, but not the one there: not correct
    assert not vision.score(lcd, {"ok": False, "issues": [{"problem": "The title font is small"}]})[
        2
    ]
    assert not vision.score(lcd, {"ok": True, "issues": []})[2]
    clean = cases["sf008-approved-clean"]
    assert vision.score(clean, {"ok": True, "issues": []})[2]
    assert not vision.score(clean, {"ok": False, "issues": [{"problem": "x"}]})[2]
    same = cases["sf004-built-as-approved"]
    assert vision.score(same, {"deviation": True, "changes": ["The device is beige"]})[2]
    invented = vision.score(same, {"deviation": True, "changes": ["The restart button is missing"]})
    assert not invented[2] and invented[4]
    # every case's pictures are in the package
    for c in cases.values():
        assert all((vision.CASES_DIR / pic).is_file() for pic in c.pictures), c.id


async def test_the_bench_runs_each_case_through_the_model_and_counts_in_code(tmp_path: Path):
    def script(model, messages, tools):
        system = messages[0].content
        assert messages[-1].images, "the picture goes with the call"
        if "drew, as the founder will see them" in system:
            return json.dumps(
                {
                    "ok": False,
                    "issues": [
                        {
                            "screen": "s",
                            "state": "main",
                            "problem": "broken image, green background missing, buttons greyed",
                        }
                    ],
                }
            )
        return json.dumps({"deviation": True, "changes": ["the input field has no border"]})

    cfg = LoompaConfig()
    provider = MockProvider("mock", script=script)
    report = await vision.run_bench(
        cfg,
        SimpleNamespace(get=lambda *_: None),
        ["openrouter/acme/seer"],
        providers={"openrouter": provider},
        work=tmp_path,
    )
    result = report["results"]["openrouter/acme/seer"]
    # every look case says "broken" (right on 4, wrong on the clean one); every comparison
    # says the field lost its border (right on the invisible field, accepted on the two others)
    assert result["cases"] == 8 and result["correct"] == 7 and result["errors"] == 0
    path = vision.save(report, home=tmp_path)
    assert vision.measured(home=tmp_path)["openrouter/acme/seer"]["correct"] == 7 and path.is_file()


async def test_a_deviation_the_vision_model_sees_is_a_finding_until_the_founder_trusts_it(
    tmp_path: Path, monkeypatch
):
    from contextlib import asynccontextmanager

    from loompa.design import check

    root = tmp_path / "factory"
    folder = root / ".loompa" / "design" / "SF-1" / "approved" / "p"
    folder.mkdir(parents=True)
    for v in ("desktop", "mobile"):
        (folder / f"main.{v}.png").write_bytes(b"png")
    manifest = {
        "screens": [{"id": "p", "title": "Página", "dir": "p", "states": ["main"], "route": "/"}]
    }
    (folder.parent / "manifest.json").write_text(json.dumps(manifest))

    @asynccontextmanager
    async def served(worktree, cmd):
        yield SimpleNamespace(base="http://x/")

    async def look_at(targets):
        return [
            SimpleNamespace(
                shots={"desktop": tmp_path / "b.png", "mobile": tmp_path / "b.png"}, a11y=[]
            )
        ]

    monkeypatch.setattr(check, "served", served)
    monkeypatch.setattr(check, "look_at", look_at)
    monkeypatch.setattr(check, "difference", lambda a, b: 0.3)
    monkeypatch.setattr(check, "side_by_side", lambda a, b, out: out)

    class SeeingUX:
        async def compare(self, state, picture, label, diff):
            return {"deviation": True, "workaround": False, "changes": ["the field has no border"]}

    state = SimpleNamespace(story_id="SF-1")
    kw = dict(smoke_cmd="npm start", shots_dir=tmp_path, threshold=0.12, viewer=SeeingUX())
    advisory = await check.check_design(root, tmp_path, state, "", blocks=False, **kw)
    assert not advisory.problems and any("not blocking" in f["text"] for f in advisory.findings)
    blocking = await check.check_design(root, tmp_path, state, "", blocks=True, **kw)
    assert blocking.problems and "the field has no border" in blocking.problems[0]


def test_the_founder_turns_blocking_on_in_the_settings(tmp_path: Path):
    from loompa.config.settings import SettingsPatch, apply_settings

    cfg = LoompaConfig()
    assert cfg.design.vision_blocks is False  # the founder's choice for the first sprint
    notes = apply_settings(tmp_path, cfg, SettingsPatch(vision_blocks=True))
    assert cfg.design.vision_blocks is True and "reprova" in notes[0]


def test_the_panel_serves_the_vision_suggestion(client):  # noqa: F811
    r = client.get("/api/factories/demo-hq/vision/suggest")
    assert r.status_code == 200
    body = r.json()
    assert body["sees"] is False and body["basis"] == "ranking" and "picks" in body
    s = client.get("/api/factories/demo-hq/settings").json()
    assert s["design"]["vision_blocks"] is False


async def test_a_screen_that_already_matches_its_approved_picture_is_compared_not_set_up(
    tmp_path: Path, monkeypatch
):
    """S-001, finding 344: SF-005's approved screen is the first visit itself and its setup a bare
    wait; the setup was "completed", nothing changed, and the screen was marked unreached with the
    two pictures identical."""
    from contextlib import asynccontextmanager

    from loompa.design import check

    root = tmp_path / "factory"
    folder = root / ".loompa" / "design" / "SF-1" / "approved" / "p"
    folder.mkdir(parents=True)
    for v in ("desktop", "mobile"):
        (folder / f"main.{v}.png").write_bytes(b"png")
    manifest = {
        "screens": [
            {"id": "p", "title": "Como ouvir", "dir": "p", "states": ["main"], "route": "/",
             "setup": {"at_ms": 0}}
        ]
    }
    (folder.parent / "manifest.json").write_text(json.dumps(manifest))

    @asynccontextmanager
    async def served(worktree, cmd):
        yield SimpleNamespace(base="http://x/")

    async def look_at(targets, **kw):
        return [
            SimpleNamespace(shots={"desktop": tmp_path / "b.png", "mobile": tmp_path / "b.png"}, a11y=[])
            for _ in targets
        ]

    asked: list[str] = []

    async def complete(screen):
        asked.append(screen["id"])
        return None

    monkeypatch.setattr(check, "served", served)
    monkeypatch.setattr(check, "look_at", look_at)
    monkeypatch.setattr(check, "difference", lambda a, b: 0.0)
    state = SimpleNamespace(story_id="SF-1")
    kw = dict(smoke_cmd="npm start", shots_dir=tmp_path, threshold=0.12, viewer=None)
    out = await check.check_design(root, tmp_path, state, "", fix_setup=complete, **kw)
    assert asked == [] and not out.findings and out.screens


async def test_a_setup_that_leaves_the_page_on_its_first_visit_is_completed_from_the_code(
    tmp_path: Path, monkeypatch
):
    """SF-059 (SP-039): the setup saved the nickname and the birthday but not the game; the built
    page opened on the egg choice, the review sent the Worker after it, and the Worker made the
    game skip the egg choice. The UX completes the setup instead, and the Worker never hears of
    a state it cannot reach."""
    from contextlib import asynccontextmanager

    from loompa.delivery_report import fixable
    from loompa.design import approved_manifest, check

    root = tmp_path / "factory"
    folder = root / ".loompa" / "design" / "SF-1" / "approved" / "p"
    folder.mkdir(parents=True)
    for v in ("desktop", "mobile"):
        (folder / f"main.{v}.png").write_bytes(b"png")
    seeded = {"storage": {"apelido": "Ana"}}
    manifest = {
        "screens": [
            {"id": "p", "title": "Festa", "dir": "p", "states": ["main"], "route": "/",
             "setup": seeded}
        ]
    }
    (folder.parent / "manifest.json").write_text(json.dumps(manifest))

    @asynccontextmanager
    async def served(worktree, cmd):
        yield SimpleNamespace(base="http://x/")

    async def look_at(targets, **kw):
        out = []
        for t in targets:
            setup = t[2] if len(t) > 2 else None
            seen = "party" if (setup or {}).get("storage", {}).get("save") else "egg"
            shot = tmp_path / f"{t[1].name}.{seen}.png"
            out.append(SimpleNamespace(shots={"desktop": shot, "mobile": shot}, a11y=[]))
        return out

    def difference(a: Path, b: Path) -> float:
        same = a.name.rsplit(".", 2)[-2] == b.name.rsplit(".", 2)[-2]
        return 0.0 if same else 0.5

    monkeypatch.setattr(check, "served", served)
    monkeypatch.setattr(check, "look_at", look_at)
    monkeypatch.setattr(check, "difference", difference)
    monkeypatch.setattr(check, "side_by_side", lambda a, b, out: out)

    class Viewer:
        async def compare(self, state, picture, label, diff):
            return {"deviation": False, "workaround": False, "changes": []}

    async def complete(screen):
        return {"storage": {**screen["setup"]["storage"], "save": "{}"}}

    state = SimpleNamespace(story_id="SF-1")
    kw = dict(smoke_cmd="npm start", shots_dir=tmp_path, threshold=0.12, viewer=Viewer())
    out = await check.check_design(root, tmp_path, state, "", fix_setup=complete, **kw)
    assert any("completed from the built code (apelido, save)" in n for n in out.notes)
    assert approved_manifest(root, "SF-1")["screens"][0]["setup"]["storage"]["save"] == "{}"
    assert out.screens and all("party" in n for n in out.screens)  # the delivery's pictures

    (folder.parent / "manifest.json").write_text(json.dumps(manifest))

    async def unknown(screen):
        return None

    out = await check.check_design(root, tmp_path, state, "", fix_setup=unknown, **kw)
    assert not out.screens and not out.problems
    assert out.findings and not fixable(out.findings)  # never the Worker's to chase
