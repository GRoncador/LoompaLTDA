"""ADR-0084: the design flow for any software product, not only the one it was tuned on. The
product's current theme and kit read in code, Tailwind colour classes held to the tokens, a
focus ring and a dark theme in the base, screens that cannot be compared said so, and a backend's
data reached by the screen's setup or the contract's seed. No network."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from loompa.design import DesignPaths, contrast_problems, screen_setup
from loompa.design.check import NOT_COMPARABLE, check_design, stray_utility_classes
from loompa.design.render import _request
from loompa.design.theme import read_theme, theme_brief
from loompa.engine.state import StoryState
from loompa.run_contract import parse, seed


def _diff(path: str, added: list[str], removed: list[str] | None = None) -> str:
    body = "".join(f"-{line}\n" for line in removed or []) + "".join(f"+{line}\n" for line in added)
    n_old, n_new = len(removed or []), len(added)
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -1,{n_old} +1,{n_new} @@\n{body}"
    )


def _repo(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


# ------------------------------------------------------------------ §2 the product's theme


def test_a_tailwind_product_with_a_kit_is_read_as_it_is(tmp_path: Path):
    (tmp_path / "tailwind.config.ts").write_text(
        "export default { darkMode: 'class', theme: { extend: { colors: {"
        " brand: '#0f766e', 'brand-dark': '#115e59' } } } }"
    )
    (tmp_path / "src" / "components").mkdir(parents=True)
    (tmp_path / "src" / "index.css").write_text(
        ":root { --radius: 0.5rem; --background: #ffffff; }\n"
        "body { font-family: Inter, sans-serif; color: #0f172a; }\n"
    )
    (tmp_path / "components.json").write_text("{}")
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"tailwindcss": "^3.4.0", "lucide-react": "1", "@mui/material": "5"}})
    )
    t = read_theme(tmp_path)
    assert t.tailwind == "3" and t.tailwind_colours["brand"] == "#0f766e" and t.dark_mode
    assert t.variables["--background"] == "#ffffff" and t.fonts == ["Inter, sans-serif"]
    assert t.shadcn and t.ui_kit == ["MUI (Material UI)"] and t.icons == ["lucide-react"]
    assert t.component_dirs == ["src/components"]
    brief = theme_brief(t)
    assert "Tailwind CSS 3" in brief and "brand #0f766e" in brief and "shadcn/ui" in brief


def test_tailwind_4_and_native_apps_are_recognised_and_a_new_product_has_no_brief(tmp_path: Path):
    assert theme_brief(read_theme(tmp_path)) == ""  # greenfield: nothing to start from
    (tmp_path / "app.css").write_text('@import "tailwindcss";\n@theme { --color-brand: #7c3aed; }\n')
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"expo": "51"}}))
    t = read_theme(tmp_path)
    assert t.tailwind == "4" and t.variables["--color-brand"] == "#7c3aed" and t.native == "Expo"
    flutter = tmp_path / "f"
    flutter.mkdir()
    (flutter / "pubspec.yaml").write_text("name: app\n")
    assert read_theme(flutter).native == "Flutter"


# ------------------------------------------------------------------ §3 Tailwind classes


def test_tailwind_colour_classes_are_held_to_the_tokens(tmp_path: Path):
    tokens = {"color": {"primary": "#2563eb", "text": "#111111"}}
    worktree = _repo(tmp_path / "w", {"src/Old.tsx": '<p className="text-slate-500">x</p>'})
    added = [
        '<button className="bg-blue-500 hover:bg-blue-600 text-slate-500">',
        '<div className="bg-[#2563eb] border-[#ff0000] text-[var(--color-text)] bg-primary">',
    ]
    (worktree / "src" / "New.tsx").write_text("\n".join(added))
    found = stray_utility_classes(_diff("src/New.tsx", added), tokens, worktree)
    assert ("src/New.tsx", "bg-blue-500") in found and ("src/New.tsx", "hover:bg-blue-600") in found
    assert ("src/New.tsx", "border-[#ff0000]") in found
    classes = {c for _, c in found}
    assert "text-slate-500" not in classes  # the product already used it: its current look
    assert "bg-[#2563eb]" not in classes and "bg-primary" not in classes  # a token, a theme name
    # a stylesheet is the CSS check's, a test file is no product
    assert stray_utility_classes(_diff("tests/a.test.tsx", added), tokens, worktree) == []


# ------------------------------------------------------------------ §4 tokens


def test_the_focus_ring_and_a_dark_theme_are_checked_for_contrast():
    tokens = {
        "color": {"text": "#111111", "bg": "#ffffff", "surface": "#ffffff", "focus": "#dddddd"},
        "color-dark": {"text": "#444444", "bg": "#111111", "focus": "#60a5fa"},
    }
    problems = contrast_problems(tokens)
    assert any("`focus` on `bg` has" in p and "below 3:1" in p for p in problems)
    assert any("`text` on `bg` in the dark theme" in p for p in problems)
    tokens["color"]["focus"] = "#2563eb"
    tokens["color-dark"]["text"] = "#f5f5f5"
    assert contrast_problems(tokens) == []


# ------------------------------------------------------------------ §5 not comparable


async def test_approved_screens_of_an_app_that_does_not_open_in_a_browser_are_said(tmp_path: Path):
    folder = DesignPaths.of(tmp_path).approved("S-001")
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps({"screens": [{"id": "home", "route": "/", "states": ["main"]}]})
    )
    out = await check_design(
        tmp_path,
        tmp_path,
        StoryState(story_id="S-001", title="Home"),
        "",
        smoke_cmd="",
        shots_dir=tmp_path / "shots",
        threshold=0.1,
        viewer=None,
        web=False,
    )
    assert [f["text"] for f in out.findings] == [NOT_COMPARABLE]
    assert not out.problems


# ------------------------------------------------------------------ §6 a backend's data


def test_a_screen_setup_keeps_its_api_requests_and_drops_what_it_cannot_send():
    raw = {
        "requests": [
            {"method": "post", "path": "/api/todos", "body": {"title": "Buy milk"}},
            {"method": "GET", "path": "/api/me"},
            {"method": "TRACE", "path": "/api/x"},
            {"method": "POST", "path": "https://elsewhere.example/api"},
            {"method": "POST", "path": "//elsewhere.example/api"},
            "nonsense",
        ]
    }
    assert screen_setup(raw)["requests"] == [
        {"method": "POST", "path": "/api/todos", "body": '{"title": "Buy milk"}'},
        {"method": "GET", "path": "/api/me"},
    ]


async def test_the_requests_are_sent_from_the_products_origin_and_never_for_a_drawing():
    calls: list[tuple] = []

    async def call(method, **kw):
        calls.append((method, kw))
        return {}

    async def settle(_s):
        return None

    async def evaluate(expr, await_promise=False):
        calls.append(("evaluate", expr))
        return json.dumps(["request POST /api/todos answered 500"])

    page = SimpleNamespace(call=call, settle=settle, evaluate=evaluate)
    reqs = [{"method": "POST", "path": "/api/todos", "body": "{}"}]
    assert await _request(page, "file:///tmp/screen.html", reqs) == [] and calls == []
    failed = await _request(page, "http://127.0.0.1:5000/todos", reqs)
    assert calls[0] == ("Page.navigate", {"url": "http://127.0.0.1:5000/"})
    assert "/api/todos" in calls[1][1] and failed == ["request POST /api/todos answered 500"]


async def test_the_contract_seed_runs_against_the_started_product(tmp_path: Path):
    marker = tmp_path / "seeded"
    script = f"import os, pathlib; pathlib.Path({str(marker)!r}).write_text(os.environ['PORT'])"
    contract = parse(
        "interface: web\nstart: [npm, start]\n"
        f"seed: [{json.dumps(sys.executable)}, -c, {json.dumps(script)}]\n"
    )
    assert contract.seed and await seed(tmp_path, contract, 5123) == ""
    assert marker.read_text() == "5123"
    broken = parse(f"interface: web\nstart: [npm, start]\nseed: [{json.dumps(sys.executable)}, -c, 'raise SystemExit(3)']\n")
    assert "exited 3" in await seed(tmp_path, broken, 5123)
    assert await seed(tmp_path, parse("interface: web\nstart: [npm, start]\n"), 1) == ""
    await asyncio.sleep(0)
