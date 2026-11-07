"""Unit and integration tests for the consolidated UX, Designer, Frontend and Visual Inspection system.

Covers:
- ROLE_TASKS declarations for UX and Designer roles
- Bifurcated vision model configuration (vision_fast and vision_deep)
- Worker on-demand UI spec retrieval (get_screen_spec tool)
- Canonical UI archetypes catalog
- Icon library introspection and deterministic resolution
- ROI bounding box and localized visual comparison
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image

from loompa.agents.toolbox import Toolbox, profile_for
from loompa.config.schema import ROLE_TASKS, ROLE_TASKS_BY_KEY, ModelCandidate, ModelsConfig
from loompa.design.archetypes import CANONICAL_ARCHETYPES, archetype_summary
from loompa.design.compare import roi_bounding_box, side_by_side
from loompa.design.icons import detect_icon_library, resolve_canonical_icon


def test_role_tasks_declared_for_ux_and_designer():
    keys = {t.key for t in ROLE_TASKS}
    assert "ux.questions" in keys
    assert "ux.draw" in keys
    assert "ux.propose_base" in keys
    assert "designer.image_prompt" in keys
    assert "designer.brand_asset" in keys

    draw_task = ROLE_TASKS_BY_KEY["ux.draw"]
    assert draw_task.default_tier == "tier2"
    assert draw_task.step_on_complex is True

    base_task = ROLE_TASKS_BY_KEY["ux.propose_base"]
    assert base_task.default_tier == "tier1"


def test_models_config_bifurcated_vision():
    cfg = ModelsConfig()
    cand_default = ModelCandidate(model="gemini-default", provider="google")
    cand_fast = ModelCandidate(model="gemini-flash-vision", provider="google")
    cand_deep = ModelCandidate(model="claude-3-5-sonnet", provider="anthropic")

    cfg.vision = [cand_default]
    assert cfg.vision_models(deep=False) == [cand_default]
    assert cfg.vision_models(deep=True) == [cand_default]

    cfg.vision_fast = [cand_fast]
    cfg.vision_deep = [cand_deep]

    assert cfg.vision_models(deep=False) == [cand_fast]
    assert cfg.vision_models(deep=True) == [cand_deep]


def test_canonical_archetypes_registered():
    assert "settings-master-detail" in CANONICAL_ARCHETYPES
    assert "data-grid" in CANONICAL_ARCHETYPES
    assert "multi-step-form" in CANONICAL_ARCHETYPES
    assert "dashboard-metrics" in CANONICAL_ARCHETYPES

    summary = archetype_summary()
    assert "data-grid" in summary
    assert "settings-master-detail" in summary


def test_icon_introspection_and_resolution(tmp_path: Path):
    # Without package.json
    assert detect_icon_library(tmp_path) is None

    # With lucide-react in package.json
    pkg = tmp_path / "package.json"
    pkg.write_text(json.dumps({"dependencies": {"lucide-react": "^0.450.0"}}))
    assert detect_icon_library(tmp_path) == "lucide-react"

    # Deterministic icon resolution with synonym mapping
    name, svg = resolve_canonical_icon("search")
    assert name == "search" and "<svg" in svg

    name, svg = resolve_canonical_icon("magnifier")
    assert name == "search" and "<svg" in svg

    name, svg = resolve_canonical_icon("gear")
    assert name == "settings" and "<svg" in svg

    # Unknown hallucinated name falls back safely
    name, svg = resolve_canonical_icon("user_verified_super_badge")
    assert name == "check" and "<svg" in svg


def test_roi_bounding_box_and_localized_side_by_side(tmp_path: Path):
    approved = tmp_path / "approved.png"
    built = tmp_path / "built.png"
    out = tmp_path / "side.png"

    # Create two 200x200 white images
    img_a = Image.new("RGB", (200, 200), (255, 255, 255))
    img_b = Image.new("RGB", (200, 200), (255, 255, 255))

    # Add a black box on img_b between (50, 50) and (100, 100)
    for x in range(50, 100):
        for y in range(50, 100):
            img_b.putpixel((x, y), (0, 0, 0))

    img_a.save(approved)
    img_b.save(built)

    roi = roi_bounding_box(approved, built)
    assert roi is not None
    min_x, min_y, max_x, max_y = roi
    assert 40 <= min_x <= 55
    assert 40 <= min_y <= 55
    assert 95 <= max_x <= 110
    assert 95 <= max_y <= 110

    # side_by_side with focus_roi crops to the region of interest
    res = side_by_side(approved, built, out, focus_roi=True)
    assert res.is_file()
    side_img = Image.open(res)
    # Cropped side-by-side must be significantly smaller than original 200+200+gap width
    assert side_img.width < 400


def test_toolbox_get_screen_spec_execution(tmp_path: Path):
    from loompa.design import DesignPaths

    root = tmp_path / "factory"
    paths = DesignPaths.of(root)
    approved_dir = paths.approved("SF-001")
    approved_dir.mkdir(parents=True)

    manifest = {
        "screens": [
            {
                "id": "profile",
                "title": "Perfil do Usuário",
                "route": "/profile",
                "archetype": "settings-master-detail",
                "sections": {
                    "header": {
                        "role": "header",
                        "elements": [{"type": "button", "label": "Salvar", "variant": "primary"}],
                    },
                    "form": {
                        "role": "form",
                        "elements": [{"type": "input", "label": "Nome"}],
                    },
                },
            }
        ]
    }
    (approved_dir / "manifest.json").write_text(json.dumps(manifest))

    mock_aci = MagicMock()
    mock_aci.root = root
    tb = Toolbox(mock_aci, profile_for("worker"))

    # Test reading full spec summary
    res = tb.get_screen_spec({"screen_id": "SF-001"})
    assert res.ok is True
    assert "Perfil do Usuário" in res.output
    assert "settings-master-detail" in res.output

    # Test reading specific section
    res_section = tb.get_screen_spec({"screen_id": "SF-001", "section": "header"})
    assert res_section.ok is True
    assert "Salvar" in res_section.output
    assert "form" not in res_section.output
