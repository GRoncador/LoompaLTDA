"""When each key last worked, or last failed (Founder, 06/11): the settings screen shows it under
the key, so a key need not be tested every time to know it works. Three things say it, the most
recent wins: the last key test (kept hub-wide, as the keys are), the factory's last answered call
through that provider, and the factory's last call that provider refused or dropped."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FILE = "key_checks.json"
# why a call fell through, as the founder reads it; reasons that are not the provider's fault
# (a loop the model wrote, an answer cut short) are not a key problem and are left out
REASONS = {
    "error": "o provedor devolveu um erro",
    "quota": "limite de uso atingido",
    "billing": "conta sem saldo",
    "region": "modelo fora das regiões que a conta permite",
    "timeout": "o provedor não respondeu a tempo",
}


def _path(home: Path | None = None) -> Path:
    from loompa.llm.modelsdev import hub_cache_dir

    return (home or hub_cache_dir()) / FILE


def _read(home: Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads(_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record_test(name: str, result: dict[str, Any], home: Path | None = None) -> None:
    """Keep a key test's outcome (ok, detail, latency) with the time it ran."""
    data = _read(home)
    data[name] = {
        "ok": bool(result.get("ok")),
        "detail": str(result.get("detail") or ""),
        "latency_ms": int(result.get("latency_ms") or 0),
        "model": str(result.get("model") or ""),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    path = _path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{time.time_ns()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


def forget(name: str, home: Path | None = None) -> None:
    """A deleted key's history goes with it."""
    data = _read(home)
    if data.pop(name, None) is not None:
        _path(home).write_text(json.dumps(data), encoding="utf-8")


def _when(value: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)


def status(store: Any, factory: str, names: list[str], home: Path | None = None) -> dict:
    """name -> the latest of: the key test, the factory's last answered call, its last refused
    call. Each says `kind` ("test" | "use"), `ok`, `at` (ISO), `detail` (pt-BR), and the speed:
    `latency_ms` for a test, `tok_s` for a call."""
    tests = _read(home)
    calls = store.last_call_by_provider(factory) if store is not None else {}
    failures: dict[str, dict[str, Any]] = {}
    for f in store.recent_call_failures(factory) if store is not None else []:
        reason = str(f.get("reason") or "")
        provider = str(f.get("model") or "").split("/", 1)[0]
        if reason in REASONS and provider and provider not in failures:
            failures[provider] = f
    out: dict[str, dict[str, Any]] = {}
    for name in names:
        seen: list[dict[str, Any]] = []
        if t := tests.get(name):
            seen.append({"kind": "test", **t})
        if c := calls.get(name):
            secs = (c.get("duration_ms") or 0) / 1000
            seen.append(
                {
                    "kind": "use",
                    "ok": True,
                    "at": c["created_at"],
                    "model": c["model"],
                    "detail": "",
                    "tok_s": round(c["output_tokens"] / secs)
                    if secs and c["output_tokens"]
                    else None,
                }
            )
        if f := failures.get(name):
            status_ = f.get("status")
            seen.append(
                {
                    "kind": "use",
                    "ok": False,
                    "at": f["created_at"],
                    "model": str(f.get("model") or "").split("/", 1)[-1],
                    "detail": REASONS[str(f["reason"])]
                    + (f" (código {status_})" if status_ else ""),
                }
            )
        if seen:
            out[name] = max(seen, key=lambda s: _when(s["at"]))
    return out
