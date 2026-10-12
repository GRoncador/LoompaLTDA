"""A platform with no network, for the dry-run and the tests (ADR-0044: everything works with
zero keys). It keeps its "provider" in a JSON file under `.loompa/publish/`, so a release staged
by one process can be promoted by another, as with a real provider."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from loompa.platforms.base import (
    Budget,
    Check,
    Costs,
    Env,
    LogEntry,
    Migration,
    Platform,
    PlatformError,
    Release,
    Requirement,
    Status,
)


class FakePlatform(Platform):
    name = "fake"
    label = "Simulação"

    @property
    def _file(self) -> Path:
        return self.root / ".loompa" / "publish" / "fake-provider.json"

    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"n": 0, "live": None, "staging": None, "logs": [], "cost": 0.0, "fail": []}

    def _save(self, data: dict[str, Any]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _maybe_fail(self, data: dict[str, Any], what: str) -> None:
        if what in data.get("fail", []):
            raise PlatformError(f"simulated {what} failure")

    def credentials(self) -> dict[str, str]:
        return {}

    def requirements(self) -> list[Requirement]:
        return [
            Requirement(
                key="fake.token",
                owner="founder",
                title="Colar a chave de publicação (simulação)",
                why="Na simulação, qualquer texto serve: nada é publicado de verdade.",
                steps=("Cole qualquer texto aqui.", "Clique em pronto, verificar."),
                key_env="LOOMPA_FAKE_DEPLOY_TOKEN",
                key_label="Chave (simulação)",
            ),
            Requirement(
                key="fake.files", owner="factory", title="Arquivos de publicação (simulação)"
            ),
        ]

    def verify(self, key: str) -> Check:
        if key == "fake.token":
            ok = bool(self.secrets.get("LOOMPA_FAKE_DEPLOY_TOKEN"))
            return Check(ok, "" if ok else "A chave ainda não foi colada.")
        raise KeyError(key)

    def builds_static(self) -> bool:
        return False

    def deploy(self, env: Env, sha: str, *, artefact: Path | None = None) -> Release:
        data = self._load()
        self._maybe_fail(data, "deploy")
        data["n"] = int(data.get("n") or 0) + 1
        rel = Release(
            env="staging",
            id=f"v{data['n']}",
            url=f"https://staging.fake.invalid/v{data['n']}",
            sha=sha,
        )
        data["staging"] = rel.as_dict()
        self._save(data)
        return rel

    def promote(self, release: Release) -> Release:
        data = self._load()
        self._maybe_fail(data, "promote")
        rel = Release(
            env="production",
            id=release.id,
            url="https://fake.invalid/",
            sha=release.sha,
            extra={"from": release.id},
        )
        data["live"] = rel.as_dict()
        self._save(data)
        return rel

    def rollback(self, to: Release) -> Release:
        data = self._load()
        rel = Release(
            env="production",
            id=to.id,
            url="https://fake.invalid/",
            sha=to.sha,
            extra={"rollback": True},
        )
        data["live"] = rel.as_dict()
        self._save(data)
        return rel

    def migrations(self, changed: list[str]) -> list[Migration]:
        return [
            Migration(key="rules", title="regras de acesso ao banco de dados", files=[f])
            for f in changed
            if f.endswith(".rules")
        ]

    def apply_migration(self, migration: Migration) -> None:
        data = self._load()
        data.setdefault("migrations", []).append(migration.key)
        self._save(data)

    def status(self, env: Env) -> Status:
        data = self._load()
        rel = data.get("live" if env == "production" else "staging")
        if not rel:
            return Status(env=env, live=False, detail="nothing deployed")
        return Status(env=env, live=True, version=rel["id"], url=rel["url"])

    def logs(self, since: datetime) -> list[LogEntry]:
        return [LogEntry(**e) for e in self._load().get("logs", []) if e["at"] >= since.isoformat()]

    def costs(self, start: datetime, end: datetime) -> Costs:
        return Costs(
            known=True,
            usd=float(self._load().get("cost") or 0),
            start=start.isoformat(),
            end=end.isoformat(),
        )

    def budget(self) -> Budget:
        return Budget(known=True, has_alert=True)
