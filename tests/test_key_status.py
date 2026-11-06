"""Under each key, its latest sign of life (Founder, 06/11)."""

from __future__ import annotations

import json

from loompa.key_status import forget, record_test, status
from loompa.store import Store


def test_the_newest_of_test_use_and_failure_wins(tmp_path):
    store = Store(":memory:")
    record_test("opencode_go", {"ok": True, "detail": "conexão ok", "latency_ms": 917}, tmp_path)
    got = status(store, "f", ["opencode_go", "openrouter"], tmp_path)
    assert got["opencode_go"]["kind"] == "test" and got["opencode_go"]["latency_ms"] == 917
    assert "openrouter" not in got  # never tested nor used: nothing to say

    store.record_usage(
        factory="f",
        agent="w",
        role="worker",
        provider="openrouter",
        model="x/m",
        tier="tier2",
        input_tokens=10,
        output_tokens=200,
        cost_usd=0.0,
        duration_ms=4000,
        created_at="2999-01-01T00:00:00+00:00",
    )
    used = status(store, "f", ["openrouter"], tmp_path)["openrouter"]
    assert used == {**used, "kind": "use", "ok": True, "tok_s": 50, "model": "x/m"}

    store._x(
        "INSERT INTO events (factory, type, payload_json, created_at) VALUES (?,?,?,?)",
        (
            "f",
            "llm.fallthrough",
            json.dumps({"model": "openrouter/x/m", "reason": "billing", "status": 402}),
            "2999-01-02T00:00:00+00:00",
        ),
    )
    failed = status(store, "f", ["openrouter"], tmp_path)["openrouter"]
    assert not failed["ok"] and failed["detail"] == "conta sem saldo (código 402)"


def test_a_loop_is_not_a_key_problem_and_a_deleted_key_forgets(tmp_path):
    store = Store(":memory:")
    store._x(
        "INSERT INTO events (factory, type, payload_json, created_at) VALUES (?,?,?,?)",
        ("f", "llm.fallthrough", json.dumps({"model": "xiaomi/m", "reason": "loop"}), "2026-11-06"),
    )
    assert status(store, "f", ["xiaomi"], tmp_path) == {}
    record_test("xiaomi", {"ok": False, "detail": "chave recusada pelo provedor"}, tmp_path)
    assert status(store, "f", ["xiaomi"], tmp_path)["xiaomi"]["ok"] is False
    forget("xiaomi", tmp_path)
    assert status(store, "f", ["xiaomi"], tmp_path) == {}
