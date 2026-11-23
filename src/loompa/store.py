"""SQLite persistence for one factory: stories, checkpoints, events, inbox, usage, agents.

One file (`.loompa/state.db`), plain rows a human can query. Synchronous `sqlite3` guarded by
a lock: every operation is a few milliseconds on a local file, so the asyncio engine calls it
directly without a thread pool.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loompa.comms import FounderAnswer, FounderMessage, MessageStatus

# What a call counts against a story's cap (ADR-0088): the dollars it was charged, plus, for a call
# a flat plan served, its share of the plan's monthly quota at the plan's price, both as they were
# when it was made.
SPEND_SQL = (
    "cost_usd + CASE WHEN cost_source = 'subscription' AND plan_pool_usd > 0 "
    "THEN allowance_usd * plan_price_usd / plan_pool_usd ELSE 0 END"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    epic TEXT NOT NULL DEFAULT '',
    epic_id TEXT NOT NULL DEFAULT '',
    epic_fit TEXT NOT NULL DEFAULT '',
    epic_why TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 100,
    priority_pinned INTEGER NOT NULL DEFAULT 0,
    depends_on TEXT NOT NULL DEFAULT '[]',
    origin TEXT NOT NULL DEFAULT 'founder',
    state_json TEXT NOT NULL DEFAULT '{}',
    attempts_tier2 INTEGER NOT NULL DEFAULT 0,
    attempts_tier1 INTEGER NOT NULL DEFAULT 0,
    branch TEXT NOT NULL DEFAULT '',
    worktree TEXT NOT NULL DEFAULT '',
    blocked_message_id TEXT,
    cost_usd REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id TEXT NOT NULL,
    node TEXT NOT NULL,
    stage TEXT NOT NULL,
    state_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_checkpoints_story ON checkpoints(story_id, id);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    factory TEXT NOT NULL,
    story_id TEXT,
    agent TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_id ON events(id);
CREATE INDEX IF NOT EXISTS ix_events_story ON events(story_id, id);
CREATE TABLE IF NOT EXISTS inbox (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    story_id TEXT,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    message_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    answered_at TEXT
);
CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    factory TEXT NOT NULL,
    story_id TEXT,
    agent TEXT NOT NULL,
    role TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    tier TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    served_by TEXT NOT NULL DEFAULT '',
    finish_reason TEXT NOT NULL DEFAULT '',
    cost_source TEXT NOT NULL DEFAULT '',
    span_id TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    conversation_id TEXT NOT NULL DEFAULT '',
    cache_loss TEXT NOT NULL DEFAULT '',
    list_cost_usd REAL NOT NULL DEFAULT 0,
    allowance_usd REAL NOT NULL DEFAULT 0,
    plan_cost_usd REAL NOT NULL DEFAULT 0,
    plan TEXT NOT NULL DEFAULT '',
    plan_label TEXT NOT NULL DEFAULT '',
    plan_pool_usd REAL NOT NULL DEFAULT 0,
    plan_price_usd REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_usage_created ON usage(created_at);
CREATE TABLE IF NOT EXISTS agents (
    name TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'IDLE',
    story_id TEXT,
    model TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id TEXT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_story_id TEXT,
    promoted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    lane TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sprints (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    goal TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    story_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    started_at TEXT,
    closed_at TEXT
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    data_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- The lessons notebook (plan 20.15, ADR-0057): short, evidenced, scoped rules with counters. Its
-- rows are the factory's memory of what it learned; `learnings` is the register of what it noted.
CREATE TABLE IF NOT EXISTS lessons (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    text TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '[]',
    scope TEXT NOT NULL DEFAULT '[]',
    scope_hash TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    retired_reason TEXT NOT NULL DEFAULT '',
    used INTEGER NOT NULL DEFAULT 0,
    used_at_close INTEGER NOT NULL DEFAULT 0,
    unused_closes INTEGER NOT NULL DEFAULT 0,
    repeat_sprints TEXT NOT NULL DEFAULT '[]',
    promoted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS phases (
    factory TEXT NOT NULL,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    goal TEXT NOT NULL DEFAULT '',
    exit_criterion TEXT NOT NULL DEFAULT '',
    measure TEXT NOT NULL DEFAULT '',
    facts TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned',
    started_at TEXT,
    ended_at TEXT,
    metric TEXT NOT NULL DEFAULT '',
    target REAL,
    unit TEXT NOT NULL DEFAULT '',
    deadline TEXT NOT NULL DEFAULT '',
    budget_usd REAL NOT NULL DEFAULT 0,
    history TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (factory, key)
);
CREATE TABLE IF NOT EXISTS phase_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    factory TEXT NOT NULL,
    phase TEXT NOT NULL,
    value REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS epics (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    name TEXT NOT NULL,
    goal TEXT NOT NULL DEFAULT '',
    metric TEXT NOT NULL DEFAULT '',
    phase TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'next',
    why TEXT NOT NULL DEFAULT '',
    rank INTEGER NOT NULL DEFAULT 0,
    hypothesis TEXT NOT NULL DEFAULT '',
    done_when TEXT NOT NULL DEFAULT '',
    budget_usd REAL NOT NULL DEFAULT 0,
    objective_id TEXT NOT NULL DEFAULT '',
    reach TEXT NOT NULL DEFAULT '',
    impact REAL NOT NULL DEFAULT 0,
    confidence REAL NOT NULL DEFAULT 0,
    effort_usd REAL NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL DEFAULT '',
    deadline TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS objectives (
    id TEXT PRIMARY KEY,
    factory TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    key_results TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS upkeep (
    factory TEXT NOT NULL,
    signature TEXT NOT NULL,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'low',
    count INTEGER NOT NULL DEFAULT 1,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    story_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    PRIMARY KEY (factory, signature)
);
"""


log = logging.getLogger("loompa.store")

# SQLite returns SQLITE_BUSY without honouring `busy_timeout` in two cases: a deferred
# transaction trying to upgrade to a write lock, and a WAL snapshot that another connection
# has moved on from. Both are transient; retrying the statement is the documented remedy.
LOCK_RETRIES = 6
LOCK_BACKOFF_S = 0.05


def is_lock_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return isinstance(exc, sqlite3.OperationalError) and ("locked" in text or "busy" in text)


def retry_locked(fn: Callable[[], Any], *, what: str = "sqlite") -> Any:
    """Run `fn`, retrying with exponential backoff while SQLite reports a lock."""
    for attempt in range(LOCK_RETRIES + 1):
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if not is_lock_error(exc) or attempt >= LOCK_RETRIES:
                raise
            wait = LOCK_BACKOFF_S * (2**attempt)
            log.warning(
                "%s locked, retrying in %.2fs (%d/%d)", what, wait, attempt + 1, LOCK_RETRIES
            )
            time.sleep(wait)
    raise AssertionError("unreachable")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _row(cur: sqlite3.Cursor, row: tuple) -> dict[str, Any]:
    return {d[0]: row[i] for i, d in enumerate(cur.description)}


ORIGIN_LABELS = {
    "stories": "Histórias",
    "meetings": "Reuniões e conversas",
    "outside_story": "Fora de história",
    "pictures": "Imagens",
    "tools": "Ferramentas",
    "hosting": "Hospedagem",
    # spent judging a story: a diagnosis, a cost opinion, a Wonka reading (ADR-0074 §6)
    "review": "Pareceres da fábrica",
}


def classify_origin(row: dict[str, Any]) -> str:
    """Classify a usage row into one of the canonical origin categories (ADR-0054 §6)."""
    source = str(row.get("source") or "").strip()
    if source in ORIGIN_LABELS:
        return source
    tier = str(row.get("tier") or "")
    if tier == "hosting" or row.get("role") == "hosting":
        return "hosting"
    if tier.startswith("tool") or row.get("role") == "tool":
        return "tools"
    if tier.startswith("image:"):
        return "pictures"
    if row.get("story_id"):
        return "stories"
    return "outside_story"


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(path), check_same_thread=False, isolation_level=None, timeout=30.0
        )
        self._lock = threading.RLock()
        retry_locked(lambda: self._conn.execute("PRAGMA journal_mode=WAL"), what="state.db")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=10000")
        retry_locked(self._migrate, what="state.db migration")
        retry_locked(lambda: self._conn.executescript(SCHEMA), what="state.db schema")

    # Columns added after a table first shipped: a factory's state.db from before gets them on
    # open, with the defaults new rows would have. `CREATE TABLE IF NOT EXISTS` never adds any.
    ADDED_COLUMNS = {
        # the founder dragged the card into place: the Product Owner's ranking leaves it there
        "stories": (
            ("priority_pinned", "INTEGER NOT NULL DEFAULT 0"),
            # the cards this one needs delivered first; only the Product Owner writes it (ADR-0021)
            ("depends_on", "TEXT NOT NULL DEFAULT '[]'"),
            # the product epic the card belongs to (plan 16.5); `epic` stays the group label
            ("epic_id", "TEXT NOT NULL DEFAULT ''"),
            # ADR-0068: "epic" | "outside" | "new" (waits for the founder) | "" (not decided yet),
            # and the one sentence on how the card moves its epic's metric
            ("epic_fit", "TEXT NOT NULL DEFAULT ''"),
            ("epic_why", "TEXT NOT NULL DEFAULT ''"),
        ),
        # the finding's lane (plan 20.12, 20.13): "batch" waits for the sprint's close, "urgent"
        # went to a card at once, "" is what the register held before lanes; the close's verdict
        "learnings": (
            ("lane", "TEXT NOT NULL DEFAULT ''"),
            ("verdict", "TEXT NOT NULL DEFAULT ''"),
        ),
        # the epic portfolio (ADR-0067): order, hypothesis, budget, objective, the PM's scores
        "epics": (
            ("rank", "INTEGER NOT NULL DEFAULT 0"),
            ("hypothesis", "TEXT NOT NULL DEFAULT ''"),
            ("done_when", "TEXT NOT NULL DEFAULT ''"),
            ("budget_usd", "REAL NOT NULL DEFAULT 0"),
            ("objective_id", "TEXT NOT NULL DEFAULT ''"),
            ("reach", "TEXT NOT NULL DEFAULT ''"),
            ("impact", "REAL NOT NULL DEFAULT 0"),
            ("confidence", "REAL NOT NULL DEFAULT 0"),
            ("effort_usd", "REAL NOT NULL DEFAULT 0"),
            ("started_at", "TEXT NOT NULL DEFAULT ''"),
            ("deadline", "TEXT NOT NULL DEFAULT ''"),  # ADR-0069: within its phase's
        ),
        # ADR-0069: the phase's measured exit (metric, target, unit), its box (deadline and
        # budget, only before the product proved itself) and its gate decisions
        "phases": (
            ("metric", "TEXT NOT NULL DEFAULT ''"),
            ("target", "REAL"),
            ("unit", "TEXT NOT NULL DEFAULT ''"),
            ("deadline", "TEXT NOT NULL DEFAULT ''"),
            ("budget_usd", "REAL NOT NULL DEFAULT 0"),
            ("history", "TEXT NOT NULL DEFAULT '[]'"),
        ),
        "usage": (
            ("served_by", "TEXT NOT NULL DEFAULT ''"),
            ("finish_reason", "TEXT NOT NULL DEFAULT ''"),
            ("cost_source", "TEXT NOT NULL DEFAULT ''"),
            ("span_id", "TEXT NOT NULL DEFAULT ''"),
            ("source", "TEXT NOT NULL DEFAULT ''"),
            ("conversation_id", "TEXT NOT NULL DEFAULT ''"),
            # US$ paid at full price for prompt the cache should have served, by cause, as JSON
            # (cost analysis of November, C0): upstream, rewritten, expired, switched; "first"
            # marks a tool loop's first call
            ("cache_loss", "TEXT NOT NULL DEFAULT ''"),
            # plan 25.8: what a call served by a flat plan would cost at the list price
            ("list_cost_usd", "REAL NOT NULL DEFAULT 0"),
            # plan 25.8c: what the call took from the plan's allowance, and that as a share of
            # the plan's price (an estimate: the plan is paid by the month, not by the call)
            ("allowance_usd", "REAL NOT NULL DEFAULT 0"),
            ("plan_cost_usd", "REAL NOT NULL DEFAULT 0"),
            # ADR-0088: which plan served the call ("<provider>:<plan>"), its name, its monthly
            # pool and its price when the call was made: a call's share of the month stays what
            # it was after the config changes (the audit of a story's cost)
            ("plan", "TEXT NOT NULL DEFAULT ''"),
            ("plan_label", "TEXT NOT NULL DEFAULT ''"),
            ("plan_pool_usd", "REAL NOT NULL DEFAULT 0"),
            ("plan_price_usd", "REAL NOT NULL DEFAULT 0"),
        ),
    }

    # Agent names that became another Loompa: the spec writer is the Analyst since ADR-0045. Its
    # old row in `agents` would put a second figure in the office, and its spending would stay
    # under a name nobody sees; the `role` column keeps the spec and the research apart.
    # A tier-1 Worker was "Worker Loompa Sr", a second figure in the office; one Loompa per role,
    # the tier is the only difference (Founder, 27/10).
    RENAMED_AGENTS = {
        "Spec Loompa": "Analyst Loompa",
        "Product Loompa": "Analyst Loompa",
        "Worker Loompa Sr": "Worker Loompa",
        "Worker Loompa Sr (OpenCode)": "Worker Loompa (OpenCode)",
    }

    def _migrate(self) -> None:
        for table, columns in self.ADDED_COLUMNS.items():
            have = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if not have:
                continue  # a new database: the schema below creates the table whole
            for name, decl in columns:
                if name not in have:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
        tables = {
            r[0] for r in self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "stories" in tables:  # ADR-0068: a card linked before the fit was recorded
            self._conn.execute(
                "UPDATE stories SET epic_fit = 'epic' WHERE epic_id != '' AND epic_fit = ''"
            )
        if "epics" in tables:  # ADR-0067: an epic open before the portfolio was being built
            self._conn.execute("UPDATE epics SET status = 'running' WHERE status = 'active'")
        for old, new in self.RENAMED_AGENTS.items():
            if "agents" in tables:
                self._conn.execute("DELETE FROM agents WHERE name = ?", (old,))
            if "usage" in tables:
                self._conn.execute("UPDATE usage SET agent = ? WHERE agent = ?", (new, old))
        # Migrate legacy story kinds (ADR-0052 §5): infra, security, upkeep, debt
        if "stories" in tables:
            rows = self._conn.execute(
                "SELECT id, state_json FROM stories WHERE state_json LIKE '%\"kind\"%'"
            ).fetchall()
            for sid, sj in rows:
                try:
                    st = json.loads(sj or "{}")
                except Exception:
                    continue
                old_kind = str(st.get("kind") or "").lower()
                if old_kind in ("infra", "security", "upkeep", "debt"):
                    st["kind"] = "feature"
                    markers = list(st.get("markers") or [])
                    if old_kind in ("infra", "security", "debt") and old_kind not in markers:
                        markers.append(old_kind)
                    st["markers"] = markers
                    self._conn.execute(
                        "UPDATE stories SET state_json = ? WHERE id = ?",
                        (json.dumps(st, ensure_ascii=False), sid),
                    )

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            # IMMEDIATE takes the write lock up front (and waits for it), so the transaction
            # can never hit the un-retryable "deferred upgrade" SQLITE_BUSY.
            retry_locked(lambda: self._conn.execute("BEGIN IMMEDIATE"), what="state.db tx")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def _q(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            cur = self._conn.execute(sql, params)
            return [_row(cur, r) for r in cur.fetchall()]

        with self._lock:
            return retry_locked(run, what="state.db")

    def _x(self, sql: str, params: tuple = ()) -> int:
        def run() -> int:
            cur = self._conn.execute(sql, params)
            return cur.lastrowid or cur.rowcount

        with self._lock:
            return retry_locked(run, what="state.db")

    # ------------------------------------------------------------------ stories
    def upsert_story(self, story: dict[str, Any]) -> None:
        story = dict(story)
        story.setdefault("created_at", now_iso())
        story["updated_at"] = now_iso()
        story["state_json"] = json.dumps(story.pop("state", {}), ensure_ascii=False, default=str)
        cols = [
            "id",
            "factory",
            "title",
            "description",
            "epic",
            "epic_id",
            "epic_fit",
            "epic_why",
            "stage",
            "priority",
            "priority_pinned",
            "depends_on",
            "origin",
            "state_json",
            "attempts_tier2",
            "attempts_tier1",
            "branch",
            "worktree",
            "blocked_message_id",
            "cost_usd",
            "created_at",
            "updated_at",
        ]
        existing = self.get_story(story["id"])
        if existing:
            for c in cols:
                story.setdefault(
                    c,
                    existing.get(c) if c != "state_json" else json.dumps(existing.get("state", {})),
                )
            story["created_at"] = existing["created_at"]
            if isinstance(story["depends_on"], list):
                story["depends_on"] = json.dumps(story["depends_on"])
        else:
            defaults = {
                "description": "",
                "epic": "",
                "epic_id": "",
                "epic_fit": "",
                "epic_why": "",
                "priority": 100,
                "priority_pinned": 0,
                "depends_on": "[]",
                "origin": "founder",
                "attempts_tier2": 0,
                "attempts_tier1": 0,
                "branch": "",
                "worktree": "",
                "blocked_message_id": None,
                "cost_usd": 0.0,
            }
            for c in cols:
                story.setdefault(c, defaults.get(c))
        placeholders = ",".join("?" for _ in cols)
        self._x(
            f"INSERT OR REPLACE INTO stories ({','.join(cols)}) VALUES ({placeholders})",
            tuple(story[c] for c in cols),
        )

    def update_story(self, story_id: str, **fields: Any) -> None:
        if "state" in fields:
            fields["state_json"] = json.dumps(fields.pop("state"), ensure_ascii=False, default=str)
        if isinstance(fields.get("depends_on"), list):
            fields["depends_on"] = json.dumps(fields["depends_on"])
        fields["updated_at"] = now_iso()
        sets = ", ".join(f"{k} = ?" for k in fields)
        self._x(f"UPDATE stories SET {sets} WHERE id = ?", (*fields.values(), story_id))

    def patch_story_state(self, story_id: str, **fields: Any) -> None:
        """Merge a few keys into the stored state without waiting for the node to end. The
        checkpoint is written only between nodes, so a long `dev` left the dashboard's progress
        bar at 0/N until the whole story moved on (2026-10-04)."""
        row = self.get_story(story_id)
        if row is None:
            return
        self.update_story(story_id, state={**(row.get("state") or {}), **fields})

    def get_story(self, story_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM stories WHERE id = ?", (story_id,))
        return self._hydrate(rows[0]) if rows else None

    def list_stories(
        self, factory: str | None = None, stage: str | None = None
    ) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM stories", []
        clauses = []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if stage:
            clauses.append("stage = ?")
            params.append(stage)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY priority ASC, created_at ASC"
        return [self._hydrate(r) for r in self._q(sql, tuple(params))]

    # --------------------------------------------------- phases and epics (plan 16.3, 16.5)
    def list_phases(self, factory: str) -> list[dict[str, Any]]:
        return self._q("SELECT * FROM phases WHERE factory = ? ORDER BY position", (factory,))

    def upsert_phase(self, factory: str, key: str, **fields: Any) -> None:
        existing = {p["key"]: p for p in self.list_phases(factory)}.get(key)
        if existing is None:
            row = {"factory": factory, "key": key, "name": key, **fields}
            cols = list(row)
            self._x(
                f"INSERT INTO phases ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                tuple(row.values()),
            )
            return
        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            self._x(
                f"UPDATE phases SET {sets} WHERE factory = ? AND key = ?",
                (*fields.values(), factory, key),
            )

    def fold_phase(self, factory: str, old: str, new: str, name: str) -> None:
        """ADR-0090: a phase merged into another. When the new one was never lived, the old row
        becomes it (its goal, exit, metric, box and dates); otherwise the old row stays as
        history. Epics, objectives and readings follow the new key either way."""
        rows = {p["key"]: p for p in self.list_phases(factory)}
        if old not in rows:
            return
        target = rows.get(new)
        unlived = target is None or (
            target["status"] == "planned" and not target["goal"] and not target["exit_criterion"]
        )
        if unlived:
            position = target["position"] if target is not None else rows[old]["position"]
            self._x("DELETE FROM phases WHERE factory = ? AND key = ?", (factory, new))
            self._x(
                "UPDATE phases SET key = ?, name = ?, position = ? WHERE factory = ? AND key = ?",
                (new, name, position, factory, old),
            )
        for table, col in (("epics", "phase"), ("objectives", "phase"), ("phase_readings", "phase")):
            self._x(f"UPDATE {table} SET {col} = ? WHERE factory = ? AND {col} = ?", (new, factory, old))

    def add_reading(self, factory: str, phase: str, value: float, note: str = "") -> None:
        self._x(
            "INSERT INTO phase_readings (factory, phase, value, note, at) VALUES (?, ?, ?, ?, ?)",
            (factory, phase, value, note, now_iso()),
        )

    def list_readings(self, factory: str, phase: str) -> list[dict[str, Any]]:
        return self._q(
            "SELECT * FROM phase_readings WHERE factory = ? AND phase = ? ORDER BY id",
            (factory, phase),
        )

    def list_epics(self, factory: str) -> list[dict[str, Any]]:
        return self._q("SELECT * FROM epics WHERE factory = ? ORDER BY rank, id", (factory,))

    def get_epic(self, epic_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM epics WHERE id = ?", (epic_id,))
        return rows[0] if rows else None

    def upsert_epic(self, epic: dict[str, Any]) -> str:
        epic = dict(epic)
        epic["updated_at"] = now_iso()
        if not epic.get("id"):
            epic["id"] = f"E-{self._next_number('epics', 'E-', epic['factory']):03d}"
        if self.get_epic(epic["id"]) is None:
            epic.setdefault("created_at", epic["updated_at"])
            cols = list(epic)
            self._x(
                f"INSERT INTO epics ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                tuple(epic.values()),
            )
        else:
            fields = {k: v for k, v in epic.items() if k not in ("id", "factory", "created_at")}
            sets = ", ".join(f"{k} = ?" for k in fields)
            self._x(f"UPDATE epics SET {sets} WHERE id = ?", (*fields.values(), epic["id"]))
        return str(epic["id"])

    def list_objectives(self, factory: str) -> list[dict[str, Any]]:
        return self._q("SELECT * FROM objectives WHERE factory = ? ORDER BY id", (factory,))

    def get_objective(self, objective_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM objectives WHERE id = ?", (objective_id,))
        return rows[0] if rows else None

    def upsert_objective(self, obj: dict[str, Any]) -> str:
        obj = dict(obj)
        obj["updated_at"] = now_iso()
        if not obj.get("id"):
            obj["id"] = f"O-{self._next_number('objectives', 'O-', obj['factory']):03d}"
        if self.get_objective(obj["id"]) is None:
            obj.setdefault("created_at", obj["updated_at"])
            cols = list(obj)
            self._x(
                f"INSERT INTO objectives ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                tuple(obj.values()),
            )
        else:
            fields = {k: v for k, v in obj.items() if k not in ("id", "factory", "created_at")}
            sets = ", ".join(f"{k} = ?" for k in fields)
            self._x(f"UPDATE objectives SET {sets} WHERE id = ?", (*fields.values(), obj["id"]))
        return str(obj["id"])

    # ------------------------------------------------ upkeep register (plan 18.7, ADR-0044 §6)
    def list_upkeep(self, factory: str, status: str | None = None) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM upkeep WHERE factory = ?", [factory]
        if status:
            sql += " AND status = ?"
            params.append(status)
        return self._q(sql + " ORDER BY last_seen DESC", tuple(params))

    def record_upkeep(
        self,
        factory: str,
        signature: str,
        *,
        source: str,
        title: str,
        detail: str = "",
        severity: str = "low",
    ) -> tuple[dict[str, Any], bool]:
        """Add a signal to the register, or count it again. Returns the row and whether it is
        new (a signal seen before keeps its story and is not filed twice)."""
        now = now_iso()
        rows = self._q(
            "SELECT * FROM upkeep WHERE factory = ? AND signature = ?", (factory, signature)
        )
        if rows:
            self._x(
                "UPDATE upkeep SET count = count + 1, last_seen = ?, detail = ?, severity = ?,"
                " status = 'open' WHERE factory = ? AND signature = ?",
                (now, detail, severity, factory, signature),
            )
            row = dict(rows[0], count=rows[0]["count"] + 1, last_seen=now, status="open")
            return row, False
        self._x(
            "INSERT INTO upkeep (factory, signature, source, title, detail, severity, first_seen,"
            " last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (factory, signature, source, title, detail, severity, now, now),
        )
        return self._q(
            "SELECT * FROM upkeep WHERE factory = ? AND signature = ?", (factory, signature)
        )[0], True

    def update_upkeep(self, factory: str, signature: str, **fields: Any) -> None:
        if not fields:
            return
        sets = ", ".join(f"{k} = ?" for k in fields)
        self._x(
            f"UPDATE upkeep SET {sets} WHERE factory = ? AND signature = ?",
            (*fields.values(), factory, signature),
        )

    def next_story_id(self, factory: str, kind: str = "feature") -> str:
        from loompa.engine.state import story_prefix

        prefix = story_prefix(kind)
        return f"{prefix}-{self._next_number('stories', f'{prefix}-', factory):03d}"

    def next_restart_id(self, old_id: str, table: str = "stories") -> str:
        """The id of a story (or sprint) started over as a fresh copy: the same number with the
        next letter (SF-061 → SF-061B → SF-061C), so the lineage reads in the id and the original
        keeps its history and cost. `_next_number` reads only the digits, so ordinary ids go on
        from the highest number as before."""
        m = re.fullmatch(r"((?:[A-Z]{1,3})-\d+)([A-Z]?)", old_id)
        if m is None:
            raise ValueError(f"id inesperado: {old_id}")
        base, letter = m.groups()
        nxt = chr(ord(letter or "A") + 1)
        while self._q(f"SELECT 1 FROM {table} WHERE id = ?", (f"{base}{nxt}",)):
            nxt = chr(ord(nxt) + 1)
        return f"{base}{nxt}"

    def _next_number(self, table: str, prefix: str, factory: str) -> int:
        """The highest number already used + 1, never the row count: a deleted row would make
        the count hand out an id that still exists. Compared as integers, because as text
        "S-1000" sorts before "S-999". `:03d` is a minimum width, so S-1000 prints whole."""
        start = len(prefix) + 1
        rows = self._q(
            f"SELECT MAX(CAST(SUBSTR(id, {start}) AS INTEGER)) AS n FROM {table} "
            "WHERE factory = ? AND id LIKE ?",
            (factory, f"{prefix}%"),
        )
        return (rows[0]["n"] or 0) + 1

    @staticmethod
    def _hydrate(row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        st = json.loads(row.pop("state_json") or "{}")
        old_kind = str(st.get("kind") or "").lower()
        if old_kind in ("infra", "security", "upkeep", "debt"):
            st["kind"] = "feature"
            markers = list(st.get("markers") or [])
            if old_kind in ("infra", "security", "debt") and old_kind not in markers:
                markers.append(old_kind)
            st["markers"] = markers
        row["state"] = st
        if "depends_on" in row:
            row["depends_on"] = json.loads(row["depends_on"] or "[]")
        return row

    # -------------------------------------------------------------- checkpoints
    def checkpoint(self, story_id: str, node: str, stage: str, state: dict[str, Any]) -> int:
        return self._x(
            "INSERT INTO checkpoints (story_id, node, stage, state_json, created_at) VALUES (?,?,?,?,?)",
            (story_id, node, stage, json.dumps(state, ensure_ascii=False, default=str), now_iso()),
        )

    def last_checkpoint(self, story_id: str) -> dict[str, Any] | None:
        rows = self._q(
            "SELECT * FROM checkpoints WHERE story_id = ? ORDER BY id DESC LIMIT 1", (story_id,)
        )
        if not rows:
            return None
        row = rows[0]
        row["state"] = json.loads(row.pop("state_json"))
        return row

    def checkpoints(self, story_id: str) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT id, node, stage, created_at FROM checkpoints WHERE story_id = ? ORDER BY id",
            (story_id,),
        )
        return rows

    def checkpoint_states(self, story_id: str) -> list[dict[str, Any]]:
        """Every checkpoint with the state it saved, oldest first (the history tab, 11.3)."""
        rows = self._q(
            "SELECT id, node, stage, state_json, created_at FROM checkpoints WHERE story_id = ? "
            "ORDER BY id",
            (story_id,),
        )
        for r in rows:
            r["state"] = json.loads(r.pop("state_json") or "{}")
        return rows

    # ------------------------------------------------------------------- events
    def story_events(self, story_id: str, types: tuple[str, ...]) -> list[dict[str, Any]]:
        """One story's events of the given types, oldest first."""
        rows = self._q(
            f"SELECT id, type, payload_json, created_at FROM events WHERE story_id = ? AND type IN "
            f"({','.join('?' * len(types))}) ORDER BY id",
            (story_id, *types),
        )
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json") or "{}")
        return rows

    def emit(
        self,
        factory: str,
        type_: str,
        *,
        story_id: str | None = None,
        agent: str = "",
        **payload: Any,
    ) -> int:
        return self._x(
            "INSERT INTO events (factory, story_id, agent, type, payload_json, created_at) VALUES (?,?,?,?,?,?)",
            (
                factory,
                story_id,
                agent,
                type_,
                json.dumps(payload, ensure_ascii=False, default=str),
                now_iso(),
            ),
        )

    def events_since(
        self, after_id: int = 0, limit: int = 200, factory: str | None = None
    ) -> list[dict[str, Any]]:
        if factory:
            rows = self._q(
                "SELECT * FROM events WHERE id > ? AND factory = ? ORDER BY id LIMIT ?",
                (after_id, factory, limit),
            )
        else:
            rows = self._q(
                "SELECT * FROM events WHERE id > ? ORDER BY id LIMIT ?", (after_id, limit)
            )
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json") or "{}")
        return rows

    def events_between(self, factory: str, start: str, end: str) -> list[dict[str, Any]]:
        """Every event of a factory in [start, end], oldest first: a sprint's window (8.2)."""
        rows = self._q(
            "SELECT id, story_id, agent, type, payload_json, created_at FROM events "
            "WHERE factory = ? AND created_at >= ? AND created_at <= ? AND type NOT IN "
            "('llm.progress', 'agent.state') ORDER BY id",
            (factory, start, end),
        )
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json") or "{}")
        return rows

    def has_live_usage(self, factory: str) -> bool:
        """Whether a real provider ever answered here: the dry-run provider answers in 0 ms."""
        return bool(
            self._q("SELECT 1 FROM usage WHERE factory = ? AND duration_ms > 0 LIMIT 1", (factory,))
        )

    def usage_between(self, factory: str, start: str, end: str) -> list[dict[str, Any]]:
        """Every model call of a factory in [start, end]: a sprint's window (8.2)."""
        return self._q(
            "SELECT story_id, role, provider, model, tier, input_tokens, output_tokens, cost_usd, "
            "duration_ms, finish_reason, cost_source, span_id, created_at, source, list_cost_usd, "
            "allowance_usd, plan_cost_usd, plan, plan_label, plan_pool_usd, plan_price_usd "
            "FROM usage WHERE factory = ? AND created_at >= ? AND created_at <= ? ORDER BY id",
            (factory, start, end),
        )

    def model_cost_since(self, factory: str, model: str, since: str) -> float:
        """What the calls of one model cost since `since` (the trial slot's spend, ADR-0066)."""
        rows = self._q(
            "SELECT COALESCE(SUM(cost_usd), 0) AS c FROM usage WHERE factory = ? AND model = ? "
            "AND created_at >= ?",
            (factory, model, since),
        )
        return float(rows[0]["c"]) if rows else 0.0

    def usage_window(self, factory: str, start: str, end: str) -> list[dict[str, Any]]:
        """Every model call of a factory in [start, end] with every column (`loompa costs`)."""
        return self._q(
            "SELECT * FROM usage WHERE factory = ? AND created_at >= ? AND created_at <= ? "
            "ORDER BY id",
            (factory, start, end),
        )

    # -------------------------------------------------------------------- inbox
    def put_message(self, msg: FounderMessage) -> None:
        self._x(
            "INSERT OR REPLACE INTO inbox (id, factory, story_id, kind, status, message_json, created_at, answered_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                msg.id,
                msg.factory,
                msg.story_id,
                msg.kind.value,
                msg.status.value,
                msg.model_dump_json(),
                msg.created_at.isoformat(),
                msg.answer.answered_at.isoformat() if msg.answer else None,
            ),
        )

    def get_message(self, message_id: str) -> FounderMessage | None:
        rows = self._q("SELECT message_json FROM inbox WHERE id = ?", (message_id,))
        return FounderMessage.model_validate_json(rows[0]["message_json"]) if rows else None

    def list_messages(
        self,
        factory: str | None = None,
        status: str | None = None,
        limit: int = 200,
        exclude: str | None = None,
    ) -> list[FounderMessage]:
        sql, params, clauses = "SELECT message_json FROM inbox", [], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if exclude:
            clauses.append("status != ?")
            params.append(exclude)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [
            FounderMessage.model_validate_json(r["message_json"])
            for r in self._q(sql, tuple(params))
        ]

    def answer_message(self, message_id: str, answer: FounderAnswer) -> FounderMessage:
        msg = self.get_message(message_id)
        if msg is None:
            raise KeyError(message_id)
        msg.answer = answer
        msg.status = MessageStatus.ANSWERED
        self.put_message(msg)
        self._mirror(msg)
        return msg

    def _mirror(self, msg: FounderMessage) -> None:
        """A note about Loompa itself changes in every factory's inbox (ADR-0075 §6)."""
        if msg.shared and str(self.path) != ":memory:":
            from loompa.hub_notes import mirror

            mirror(self.path, msg)

    def withdraw_message(self, message_id: str) -> None:
        """The factory no longer needs the answer: the note stays in the inbox as history, with
        its buttons gone. An answered or archived note keeps its status."""
        msg = self.get_message(message_id)
        if msg and msg.status == MessageStatus.PENDING:
            msg.status = MessageStatus.WITHDRAWN
            self.put_message(msg)
            self._mirror(msg)

    def mark_messages_read(self, message_ids: list[str]) -> None:
        """Mark notes read once; a note already read keeps its first time."""
        for message_id in message_ids:
            msg = self.get_message(message_id)
            if msg and msg.read_at is None:
                msg.read_at = datetime.now(UTC)
                self.put_message(msg)
                self._mirror(msg)

    def archive_message(self, message_id: str) -> None:
        msg = self.get_message(message_id)
        if msg:
            msg.status = MessageStatus.ARCHIVED
            self.put_message(msg)
            self._mirror(msg)

    # -------------------------------------------------------------------- usage
    def record_usage(self, **row: Any) -> int:
        row.setdefault("created_at", now_iso())
        cols = list(row)
        return self._x(
            f"INSERT INTO usage ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
            tuple(row.values()),
        )

    def last_call_by_provider(self, factory: str) -> dict[str, dict[str, Any]]:
        """Each provider's most recent answered call here: when, which model, how fast."""
        rows = self._q(
            "SELECT u.provider, u.model, u.created_at, u.output_tokens, u.duration_ms FROM usage u "
            "JOIN (SELECT provider, MAX(id) AS id FROM usage WHERE factory = ? AND tier NOT LIKE "
            "'tool%' AND tier != 'hosting' GROUP BY provider) last ON last.id = u.id",
            (factory,),
        )
        return {r["provider"]: r for r in rows}

    def recent_call_failures(self, factory: str, limit: int = 500) -> list[dict[str, Any]]:
        """The latest calls a provider refused or dropped (`llm.fallthrough`), newest first."""
        rows = self._q(
            "SELECT payload_json, created_at FROM events WHERE factory = ? AND "
            "type = 'llm.fallthrough' ORDER BY id DESC LIMIT ?",
            (factory, limit),
        )
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except ValueError:
                continue
            out.append({**payload, "created_at": r["created_at"]})
        return out

    def usage_totals(
        self, factory: str | None = None, since_iso: str | None = None, story_id: str | None = None
    ) -> dict[str, Any]:
        clauses, params = [], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if since_iso:
            clauses.append("created_at >= ?")
            params.append(since_iso)
        if story_id:
            clauses.append("story_id = ?")
            params.append(story_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._q(
            f"SELECT COALESCE(SUM(cost_usd),0) AS cost_usd, COALESCE(SUM(input_tokens),0) AS input_tokens, "
            f"COALESCE(SUM(output_tokens),0) AS output_tokens, COALESCE(SUM(cached_tokens),0) AS cached_tokens, COUNT(*) AS calls FROM usage{where}",
            tuple(params),
        )
        return rows[0]

    def story_spend(self, factory: str, story_id: str | None = None) -> dict[str, float]:
        """What each story's calls count against its cap, by story id (ADR-0088): the dollars
        paid plus each plan call's share of its plan's price."""
        rows = self._q(
            f"SELECT story_id, SUM({SPEND_SQL}) AS c FROM usage WHERE factory = ? "
            "AND story_id IS NOT NULL" + (" AND story_id = ?" if story_id else "")
            + " GROUP BY story_id",
            (factory, story_id) if story_id else (factory,),
        )
        return {r["story_id"]: round(float(r["c"] or 0), 6) for r in rows}

    def review_costs(self, factory: str, story_id: str | None = None) -> dict[str, float]:
        """What was spent judging each story (source `review`, ADR-0074 §6), by story id, counted
        like the cap counts it (`SPEND_SQL`)."""
        rows = self._q(
            f"SELECT story_id, SUM({SPEND_SQL}) AS c FROM usage WHERE factory = ? AND source = 'review' "
            "AND story_id IS NOT NULL" + (" AND story_id = ?" if story_id else "")
            + " GROUP BY story_id",
            (factory, story_id) if story_id else (factory,),
        )
        return {r["story_id"]: round(float(r["c"] or 0), 6) for r in rows}

    def cost_split_rows(
        self, factory: str, story_id: str | None = None, since: str | None = None
    ) -> list[dict[str, Any]]:
        """Each story's calls grouped the way `finance.split` separates them (ADR-0088): pay per
        call apart from each flat plan, at the pool and price the calls were made at."""
        where, params = ["factory = ?", "story_id IS NOT NULL"], [factory]
        if story_id:
            where.append("story_id = ?")
            params.append(story_id)
        if since:
            where.append("created_at >= ?")
            params.append(since)
        return self._q(
            "SELECT story_id, provider, cost_source, plan, plan_label, plan_pool_usd, "
            "plan_price_usd, COUNT(*) AS calls, SUM(cost_usd) AS cost_usd, "
            "SUM(list_cost_usd) AS list_cost_usd, SUM(allowance_usd) AS allowance_usd, "
            "SUM(plan_cost_usd) AS plan_cost_usd FROM usage WHERE "
            + " AND ".join(where)
            + " GROUP BY story_id, provider, cost_source = 'subscription', plan, plan_label, "
            "plan_pool_usd, plan_price_usd",
            tuple(params),
        )

    def fill_plan_columns(
        self, provider: str, plan: str, label: str, pool: float, price: float
    ) -> None:
        """The plan calls recorded before ADR-0088 kept no plan, pool or price: they get the
        provider's plan as it is configured now, once. Later calls carry their own."""
        self._x(
            "UPDATE usage SET plan = ?, plan_label = ?, plan_pool_usd = ?, plan_price_usd = ? "
            "WHERE provider = ? AND cost_source = 'subscription' AND plan = ''",
            (plan, label, pool, price, provider),
        )

    def review_cost_since(self, factory: str, story_id: str, since: str) -> float:
        """What the `review` calls on one story spent from `since` (an ISO time) on: one Wonka
        reading, live, for the panel's bar."""
        rows = self._q(
            f"SELECT COALESCE(SUM({SPEND_SQL}), 0) AS c FROM usage WHERE factory = ? "
            "AND source = 'review' AND story_id = ? AND created_at >= ?",
            (factory, story_id, since),
        )
        return round(float(rows[0]["c"] or 0), 6)

    def factory_review_cost(self, factory: str) -> float:
        """What Wonka's investigations of the factory itself cost here, outside any story
        (ADR-0075 §4): source `review` with no story."""
        rows = self._q(
            "SELECT COALESCE(SUM(cost_usd), 0) AS c FROM usage WHERE factory = ? "
            "AND source = 'review' AND story_id IS NULL",
            (factory,),
        )
        return round(float(rows[0]["c"] or 0), 6)

    def conversation_cost(self, conversation_id: str) -> dict[str, Any]:
        """What one meeting or brainstorm has spent so far, every role it called."""
        rows = self._q(
            "SELECT COALESCE(SUM(cost_usd),0) AS cost_usd, COUNT(*) AS calls FROM usage "
            "WHERE conversation_id = ?",
            (conversation_id,),
        )
        return {"cost_usd": round(rows[0]["cost_usd"], 6), "calls": rows[0]["calls"]}

    def usage_by(
        self, column: str, factory: str | None = None, since_iso: str | None = None
    ) -> list[dict[str, Any]]:
        assert column in ("agent", "role", "model", "story_id", "tier", "provider", "source")
        clauses, params = [], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if since_iso:
            clauses.append("created_at >= ?")
            params.append(since_iso)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return self._q(
            f"SELECT {column} AS key, SUM(cost_usd) AS cost_usd, SUM(input_tokens) AS input_tokens, "
            f"SUM(output_tokens) AS output_tokens, COUNT(*) AS calls FROM usage{where} GROUP BY {column} ORDER BY cost_usd DESC",
            tuple(params),
        )

    def sync_hosting_usage(
        self,
        factory: str,
        month: str,
        platform: str,
        cost_usd: float,
        known: bool,
    ) -> None:
        """Sync the hosting bill of a published product into the usage table (ADR-0054 §3).
        Idempotent: updates the existing monthly row for the platform or creates it."""
        rows = self._q(
            "SELECT id FROM usage WHERE factory = ? AND source = 'hosting' "
            "AND substr(created_at, 1, 7) = ?",
            (factory, month),
        )
        cost = round(cost_usd, 6) if known else 0.0
        cost_source = "reported" if known else "unmetered"
        if rows:
            self._x(
                "UPDATE usage SET cost_usd = ?, cost_source = ?, provider = ?, model = ?, created_at = ? "
                "WHERE id = ?",
                (cost, cost_source, platform, platform, now_iso(), rows[0]["id"]),
            )
        else:
            self.record_usage(
                factory=factory,
                agent="Hosting",
                role="hosting",
                provider=platform,
                model=platform,
                tier="hosting",
                source="hosting",
                cost_usd=cost,
                cost_source=cost_source,
                created_at=now_iso(),
            )

    def escalated_cost(self, factory: str, since_iso: str | None = None) -> list[dict[str, Any]]:
        """Tier 1 cost of each story after it was escalated, newest escalation first. Tier 1 by
        itself is not an escalation: the Master and the Architect run on it by role."""
        rows = self._q(
            "SELECT u.story_id AS story_id, SUM(u.cost_usd) AS cost_usd, COUNT(*) AS calls, "
            "e.at AS escalated_at FROM usage u JOIN (SELECT story_id, MIN(created_at) AS at "
            "FROM events WHERE factory = ? AND type = 'story.escalated' AND story_id IS NOT NULL "
            "GROUP BY story_id) e ON u.story_id = e.story_id WHERE u.factory = ? "
            "AND u.tier = 'tier1' AND u.created_at >= e.at AND u.created_at >= ? "
            "GROUP BY u.story_id ORDER BY e.at DESC",
            (factory, factory, since_iso or ""),
        )
        return rows

    def events_of_type(self, factory: str, type_: str, limit: int = 2000) -> list[dict[str, Any]]:
        """A factory's latest events of one type, oldest first."""
        rows = self._q(
            "SELECT * FROM (SELECT id, story_id, type, payload_json, created_at FROM events "
            "WHERE factory = ? AND type = ? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (factory, type_, limit),
        )
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json") or "{}")
        return rows

    def story_ids_with_event(self, factory: str, type_: str) -> set[str]:
        rows = self._q(
            "SELECT DISTINCT story_id FROM events WHERE factory = ? AND type = ? "
            "AND story_id IS NOT NULL",
            (factory, type_),
        )
        return {r["story_id"] for r in rows}

    def usage_by_day(
        self, factory: str | None = None, since_iso: str | None = None
    ) -> list[dict[str, Any]]:
        """Cost and calls per UTC day, oldest first, with category breakdowns for the dashboard's cost chart."""
        clauses, params = [], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if since_iso:
            clauses.append("created_at >= ?")
            params.append(since_iso)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        day_rows = self._q(
            f"SELECT substr(created_at, 1, 10) AS day, SUM(cost_usd) AS cost_usd, COUNT(*) AS calls, "
            f"SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens "
            f"FROM usage{where} GROUP BY day ORDER BY day",
            tuple(params),
        )
        slices = self._q(
            f"SELECT substr(created_at, 1, 10) AS day, "
            f"source, role, tier, model, story_id, "
            f"SUM(cost_usd) AS cost_usd, COUNT(*) AS calls "
            f"FROM usage{where} "
            f"GROUP BY day, source, role, tier, model, story_id "
            f"ORDER BY day",
            tuple(params),
        )

        from collections import defaultdict

        day_breakdowns: dict[str, dict[str, dict[str, dict[str, Any]]]] = defaultdict(
            lambda: {
                "origin": defaultdict(lambda: {"cost_usd": 0.0, "calls": 0}),
                "role": defaultdict(lambda: {"cost_usd": 0.0, "calls": 0}),
                "tier": defaultdict(lambda: {"cost_usd": 0.0, "calls": 0}),
                "model": defaultdict(lambda: {"cost_usd": 0.0, "calls": 0}),
            }
        )

        for s in slices:
            day = s["day"]
            cost = float(s["cost_usd"] or 0)
            calls = int(s["calls"] or 0)
            orig = classify_origin(s)

            b_orig = day_breakdowns[day]["origin"][orig]
            b_orig["cost_usd"] += cost
            b_orig["calls"] += calls

            role_key = s["role"] or "outro"
            b_role = day_breakdowns[day]["role"][role_key]
            b_role["cost_usd"] += cost
            b_role["calls"] += calls

            tier_key = s["tier"] or "outro"
            b_tier = day_breakdowns[day]["tier"][tier_key]
            b_tier["cost_usd"] += cost
            b_tier["calls"] += calls

            model_key = s["model"] or "outro"
            b_model = day_breakdowns[day]["model"][model_key]
            b_model["cost_usd"] += cost
            b_model["calls"] += calls

        out = []
        for d in day_rows:
            day = d["day"]
            b = day_breakdowns.get(day)
            breakdown_dict: dict[str, list[dict[str, Any]]] = {}
            if b:
                for dim in ("origin", "role", "tier", "model"):
                    items = []
                    for k, vals in b[dim].items():
                        lbl = ORIGIN_LABELS.get(k, k) if dim == "origin" else k
                        items.append(
                            {
                                "key": k,
                                "label": lbl,
                                "cost_usd": round(vals["cost_usd"], 6),
                                "calls": vals["calls"],
                            }
                        )
                    items.sort(key=lambda x: -x["cost_usd"])
                    breakdown_dict[dim] = items
            d["breakdown"] = breakdown_dict
            out.append(d)
        return out

    def usage_stats(
        self,
        factory: str | None = None,
        *,
        story_id: str | None = None,
        since_iso: str | None = None,
    ) -> list[dict[str, Any]]:
        """Time and cost of the model calls per role and model, with the 90th percentile of the
        latency and how many answers were cut: two tier-2 models compared on the same role."""
        clauses, params = [], []
        for column, value in (("factory", factory), ("story_id", story_id)):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        if since_iso:
            clauses.append("created_at >= ?")
            params.append(since_iso)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._q(
            "SELECT role, model, duration_ms, cost_usd, input_tokens, output_tokens, "
            f"finish_reason, cost_source FROM usage{where}",
            tuple(params),
        )
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in rows:
            groups.setdefault((r["role"], r["model"]), []).append(r)
        out = []
        for (role, model), items in groups.items():
            times = sorted(int(i["duration_ms"] or 0) for i in items)
            out.append(
                {
                    "role": role,
                    "model": model,
                    "calls": len(items),
                    "cost_usd": sum(float(i["cost_usd"] or 0) for i in items),
                    "input_tokens": sum(int(i["input_tokens"] or 0) for i in items),
                    "output_tokens": sum(int(i["output_tokens"] or 0) for i in items),
                    "total_ms": sum(times),
                    "avg_ms": sum(times) // len(times),
                    "p90_ms": times[min(len(times) - 1, int(len(times) * 0.9))],
                    "cuts": sum(1 for i in items if i["finish_reason"] in ("length", "max_tokens")),
                    "reported": sum(1 for i in items if i["cost_source"] == "reported"),
                }
            )
        return sorted(out, key=lambda r: (r["role"], -r["cost_usd"]))

    def story_activity(self, story_id: str) -> dict[str, Any] | None:
        """What a running story is doing right now, from its latest events: the task it is on
        (and who put it there), how many tool calls that task made, the last one, and when the
        story last said anything. The dashboard's live line on the card (Fase 8.5)."""
        last = self._q(
            "SELECT id, type, agent, payload_json, created_at FROM events WHERE story_id = ? "
            "AND type != 'story.stalled' ORDER BY id DESC LIMIT 1",
            (story_id,),
        )
        if not last:
            return None
        out: dict[str, Any] = {
            "last_event": last[0]["type"],
            "last_agent": last[0]["agent"],
            "last_at": last[0]["created_at"],
        }
        if last[0]["type"] == "llm.progress":  # a streamed call still writing (ADR-0016 §4)
            out["thinking"] = json.loads(last[0]["payload_json"] or "{}").get("tokens")
        out.update(self._stage_since(story_id))
        # what the Loompa itself says it is doing ("abrindo o produto no navegador"): better on
        # the card than the event's generic word (11.2)
        said = self._q(
            "SELECT payload_json FROM events WHERE story_id = ? AND type = 'agent.state' "
            "ORDER BY id DESC LIMIT 1",
            (story_id,),
        )
        if said:
            p = json.loads(said[0]["payload_json"] or "{}")
            if p.get("state") in ("WORKING", "TESTING") and p.get("detail"):
                out["detail"] = str(p["detail"])
        # the model actually used last on this story: the tier is a choice, this is the answer.
        # A call still streaming counts, and the card says whose model it is: while the
        # Architect amended a plan in DEV, the card showed the Worker's last finished call
        # ("(T2) Programador", tamagotchi SP-016, 13/10)
        used = self._q(
            "SELECT type, agent, payload_json FROM events WHERE story_id = ? "
            "AND type IN ('llm.call', 'llm.progress') ORDER BY id DESC LIMIT 1",
            (story_id,),
        )
        if used:
            call = json.loads(used[0]["payload_json"] or "{}")
            if call.get("model"):
                out["model"] = str(call["model"])
                out["model_agent"] = used[0]["agent"] or ""
            # a COMPLEX task runs on tier 1 while the story stays on tier 2: the card showed
            # "(T2)" over SB-011's tier-1 Worker (SP-023)
            if call.get("tier"):
                out["tier"] = str(call["tier"])
            out["effort"] = str(call.get("effort") or "")
        started = self._q(
            "SELECT id, payload_json, created_at FROM events WHERE story_id = ? "
            "AND type = 'worker.task_started' ORDER BY id DESC LIMIT 1",
            (story_id,),
        )
        since = 0
        if started:
            p = json.loads(started[0]["payload_json"] or "{}")
            finished = self._q(
                "SELECT 1 FROM events WHERE story_id = ? AND type = 'worker.task_finished' "
                "AND id > ? LIMIT 1",
                (story_id, started[0]["id"]),
            )
            if not finished:
                since = started[0]["id"]
                out.update(task=p.get("task"), task_text=p.get("text"), origin=p.get("origin"))
                out["task_since"] = started[0]["created_at"]  # the card counts from here
        tools = self._q(
            "SELECT COUNT(*) AS n, MAX(id) AS last FROM events WHERE story_id = ? "
            "AND type = 'tool.call' AND id > ?",
            (story_id, since),
        )
        if since and tools and tools[0]["n"]:
            out["calls"] = int(tools[0]["n"])
            row = self._q("SELECT payload_json FROM events WHERE id = ?", (tools[0]["last"],))
            p = json.loads(row[0]["payload_json"] or "{}") if row else {}
            out.update(last_tool=p.get("tool"), last_target=p.get("path") or p.get("query"))
        # the model calls of the task in progress, or of the step running now (since the last
        # node ended) when there is no task: the card's "(12)" counts rounds of the model, not
        # tool calls (Founder, 27/10)
        node = self._q(
            "SELECT MAX(id) AS id FROM events WHERE story_id = ? AND type = 'story.stage'",
            (story_id,),
        )
        # inside a task, from the start of its current pass (the first, a self-check, a fix): the
        # trace numbers each pass's rounds from 1
        passed = self._q(
            "SELECT id, payload_json FROM events WHERE story_id = ? AND type = 'worker.pass' "
            "AND id > ? ORDER BY id DESC LIMIT 1",
            (story_id, since),
        ) if since else []
        if passed:
            out["pass_label"] = json.loads(passed[0]["payload_json"] or "{}").get("label") or ""
        start = passed[0]["id"] if passed else since or (node[0]["id"] if node else None) or 0
        # a pass that ran out of calls goes on in the same conversation, and the trace numbers its
        # rounds from 1 again: the card said "Rodada 62" over a trace at round 15 (SP-032)
        went_on = self._q(
            "SELECT MAX(id) AS id FROM events WHERE story_id = ? AND type = 'worker.continued' "
            "AND id > ?",
            (story_id, start),
        ) if since else []
        if went_on and went_on[0]["id"]:
            start = went_on[0]["id"]
        # only the Worker's own answers: the self-check or an Architect's decision are not rounds
        rounds = self._q(
            "SELECT COUNT(*) AS n FROM events WHERE story_id = ? AND type = 'llm.call' AND id > ?"
            + (" AND agent LIKE 'Worker Loompa%'" if since else ""),
            (story_id, start),
        )
        out["rounds"] = int(rounds[0]["n"]) if rounds else 0
        if since and out.get("task") is not None:
            # which try of the task this is: every new start and every continuation since the
            # last task that finished ("Tarefa 5/8 · passada 3"), so "Rodada 1" again reads right
            done = self._q(
                "SELECT MAX(id) AS id FROM events WHERE story_id = ? AND type = 'worker.task_finished' "
                "AND json_extract(payload_json, '$.outcome') = 'finished'",
                (story_id,),
            )
            # a pause is not a try: only ends that left the task unfinished, and continuations
            tries = self._q(
                "SELECT COUNT(*) AS n FROM events WHERE story_id = ? AND id > ? AND ("
                "(type = 'worker.task_finished' AND json_extract(payload_json, '$.task') = ? "
                "AND json_extract(payload_json, '$.outcome') != 'paused') "
                "OR type = 'worker.continued')",
                (story_id, (done[0]["id"] if done else None) or 0, out["task"]),
            )
            out["pass_no"] = 1 + (int(tries[0]["n"]) if tries else 0)
        stalled = self._q(
            "SELECT payload_json FROM events WHERE story_id = ? AND type = 'story.stalled' "
            "AND id > ? ORDER BY id DESC LIMIT 1",
            (story_id, last[0]["id"]),
        )
        out["stalled"] = bool(stalled)
        return out

    def _stage_since(self, story_id: str) -> dict[str, Any]:
        """The stage a story is in and when it entered it: the first `story.stage` after the last
        one that named another stage. The engine says the stage after every node, so a dev retry
        does not restart the clock; going back from TEST to DEV does."""
        last = self._q(
            "SELECT id, json_extract(payload_json, '$.stage') AS stage FROM events "
            "WHERE story_id = ? AND type = 'story.stage' ORDER BY id DESC LIMIT 1",
            (story_id,),
        )
        if not last or not last[0]["stage"]:
            return {}
        stage = last[0]["stage"]
        before = self._q(
            "SELECT MAX(id) AS id FROM events WHERE story_id = ? AND type = 'story.stage' "
            "AND json_extract(payload_json, '$.stage') != ?",
            (story_id, stage),
        )
        entered = self._q(
            "SELECT created_at FROM events WHERE story_id = ? AND type = 'story.stage' AND id > ? "
            "ORDER BY id LIMIT 1",
            (story_id, (before[0]["id"] if before else None) or 0),
        )
        return {"stage": stage, "stage_since": entered[0]["created_at"]} if entered else {}

    def tool_output_by(
        self, factory: str | None = None, since_iso: str | None = None
    ) -> list[dict[str, Any]]:
        """Tokens that tool results brought into agents' context, per agent and tool."""
        clauses, params = ["type = 'tool.call'"], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if since_iso:
            clauses.append("created_at >= ?")
            params.append(since_iso)
        return self._q(
            "SELECT agent, json_extract(payload_json, '$.tool') AS tool, COUNT(*) AS calls, "
            "COALESCE(SUM(json_extract(payload_json, '$.tokens')), 0) AS tokens FROM events "
            f"WHERE {' AND '.join(clauses)} GROUP BY agent, tool ORDER BY tokens DESC",
            tuple(params),
        )

    # ------------------------------------------------------------------- agents
    def set_agent(
        self,
        name: str,
        role: str,
        state: str,
        *,
        story_id: str | None = None,
        model: str = "",
        detail: str = "",
    ) -> None:
        self._x(
            "INSERT OR REPLACE INTO agents (name, role, state, story_id, model, detail, updated_at) VALUES (?,?,?,?,?,?,?)",
            (name, role, state, story_id, model, detail, now_iso()),
        )

    def list_agents(self) -> list[dict[str, Any]]:
        return self._q("SELECT * FROM agents ORDER BY name")

    # ---------------------------------------------------------------- learnings
    def add_learning(
        self,
        *,
        story_id: str | None,
        kind: str,
        title: str,
        detail: str = "",
        created_story_id: str | None = None,
        lane: str = "",
    ) -> int:
        return self._x(
            "INSERT INTO learnings (story_id, kind, title, detail, created_story_id, created_at, lane) "
            "VALUES (?,?,?,?,?,?,?)",
            (story_id, kind, title, detail, created_story_id, now_iso(), lane),
        )

    def pending_learnings(self, limit: int = 40) -> list[dict[str, Any]]:
        """The batch findings the sprint's close has not judged yet, oldest first (plan 20.13).
        Every sprint's, not only the one that closes: a cancelled sprint's findings wait too."""
        return self._q(
            "SELECT * FROM learnings WHERE lane = 'batch' AND verdict = '' ORDER BY id LIMIT ?",
            (limit,),
        )

    def set_learning_verdict(
        self, row_id: int, verdict: str, created_story_id: str | None = None
    ) -> None:
        self._x(
            "UPDATE learnings SET verdict = ?, created_story_id = COALESCE(?, created_story_id) "
            "WHERE id = ?",
            (verdict, created_story_id, row_id),
        )

    # ------------------------------------------------------------------ lessons
    def lesson_rows(self, factory: str, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self._q(
                "SELECT * FROM lessons WHERE factory = ? AND status = ? ORDER BY id",
                (factory, status),
            )
        else:
            rows = self._q("SELECT * FROM lessons WHERE factory = ? ORDER BY id", (factory,))
        for r in rows:
            for key in ("evidence", "scope", "repeat_sprints"):
                r[key] = json.loads(r[key] or "[]")
        return rows

    def get_lesson(self, lesson_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM lessons WHERE id = ?", (lesson_id,))
        if not rows:
            return None
        row = rows[0]
        for key in ("evidence", "scope", "repeat_sprints"):
            row[key] = json.loads(row[key] or "[]")
        return row

    def put_lesson(self, row: dict[str, Any]) -> None:
        cols = (
            "id", "factory", "text", "evidence", "scope", "scope_hash", "status", "retired_reason",
            "used", "used_at_close", "unused_closes", "repeat_sprints", "promoted", "created_at",
            "updated_at",
        )  # fmt: skip
        values = [
            json.dumps(row[c], ensure_ascii=False) if c in ("evidence", "scope", "repeat_sprints")
            else row[c]
            for c in cols
        ]  # fmt: skip
        self._x(
            f"INSERT OR REPLACE INTO lessons ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            tuple(values),
        )

    def next_lesson_id(self, factory: str) -> str:
        rows = self._q("SELECT id FROM lessons WHERE factory = ?", (factory,))
        numbers = [int(r["id"].split("-")[-1]) for r in rows if r["id"].split("-")[-1].isdigit()]
        return f"L-{(max(numbers) if numbers else 0) + 1:03d}"

    def list_learnings(self, since_iso: str | None = None) -> list[dict[str, Any]]:
        if since_iso:
            return self._q(
                "SELECT * FROM learnings WHERE created_at >= ? ORDER BY id DESC", (since_iso,)
            )
        return self._q("SELECT * FROM learnings ORDER BY id DESC")

    # ------------------------------------------------------------------ sprints
    def next_sprint_id(self, factory: str) -> str:
        # Sprints are numbered with S- (plan 2026-10, ADR-0049). Check both S- and historical SP-
        # so existing factories (e.g. tamagotchi at SP-014) continue seamlessly to S-015 without resetting.
        # TODO(cutover): remove the 'SP-%' check once existing factories have created their first S-xxx sprint.
        rows = self._q(
            "SELECT id FROM sprints WHERE factory = ? AND (id LIKE 'S-%' OR id LIKE 'SP-%')",
            (factory,),
        )
        highest = 0
        for r in rows:
            m = re.match(r"^(?:S|SP)-(\d+)", r["id"])
            if m:
                highest = max(highest, int(m.group(1)))
        # A factory whose stories still carry the old `S-` ids keeps `SP-` for its sprints:
        # tamagotchi's sprint came out as S-017 while story S-017 existed (13/10), and "S-105"
        # would be both a story and a sprint some day. And never a story's id, whatever the prefix.
        stories = {
            r["id"] for r in self._q("SELECT id FROM stories WHERE factory = ?", (factory,))
        }
        prefix = "SP" if any(re.match(r"^S-\d+[A-Z]?$", sid) for sid in stories) else "S"
        n = highest + 1
        while f"{prefix}-{n:03d}" in stories:
            n += 1
        return f"{prefix}-{n:03d}"

    def put_sprint(self, sprint: dict[str, Any]) -> None:
        row = {**sprint, "story_ids_json": json.dumps(sprint["story_ids"])}
        cols = (
            "id",
            "factory",
            "goal",
            "status",
            "story_ids_json",
            "created_at",
            "started_at",
            "closed_at",
        )
        self._x(
            f"INSERT OR REPLACE INTO sprints ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
            tuple(row.get(c) for c in cols),
        )

    @staticmethod
    def _sprint(row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        row["story_ids"] = json.loads(row.pop("story_ids_json") or "[]")
        return row

    def get_sprint(self, sprint_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM sprints WHERE id = ?", (sprint_id,))
        return self._sprint(rows[0]) if rows else None

    def list_sprints(
        self, factory: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        sql, params, clauses = "SELECT * FROM sprints", [], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        return [self._sprint(r) for r in self._q(sql + " ORDER BY created_at, id", tuple(params))]

    # ------------------------------------------------------------ conversations
    def next_conversation_id(self, factory: str) -> str:
        return f"C-{self._next_number('conversations', 'C-', factory):03d}"

    def put_conversation(self, conv: dict[str, Any]) -> None:
        """Insert or replace a chat session. `turns`, `draft`, `result`... travel as one JSON
        document; the columns are only what the listings filter and sort on."""
        row = dict(conv)
        created = row.get("created_at") or now_iso()
        self._x(
            "INSERT OR REPLACE INTO conversations (id, factory, kind, status, title, data_json, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                row["id"],
                row["factory"],
                row["kind"],
                row["status"],
                row.get("title", ""),
                json.dumps(row, ensure_ascii=False, default=str),
                created,
                now_iso(),
            ),
        )

    @staticmethod
    def _conversation(row: dict[str, Any]) -> dict[str, Any]:
        data = json.loads(row["data_json"] or "{}")
        return {**data, "updated_at": row["updated_at"]}

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM conversations WHERE id = ?", (conversation_id,))
        return self._conversation(rows[0]) if rows else None

    def list_conversations(
        self, factory: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        sql, params, clauses = "SELECT * FROM conversations", [], []
        if factory:
            clauses.append("factory = ?")
            params.append(factory)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        rows = self._q(sql + " ORDER BY updated_at DESC, id DESC", tuple(params))
        return [self._conversation(r) for r in rows]

    # ----------------------------------------------------------------------- kv
    def get(self, key: str, default: str | None = None) -> str | None:
        rows = self._q("SELECT value FROM kv WHERE key = ?", (key,))
        return rows[0]["value"] if rows else default

    def set(self, key: str, value: str) -> None:
        self._x("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)", (key, value))

    def keys(self, prefix: str) -> list[str]:
        """The kv keys that start with `prefix`, in order."""
        like = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self._q("SELECT key FROM kv WHERE key LIKE ? ESCAPE '\\' ORDER BY key", (like,))
        return [r["key"] for r in rows]

    def claim(self, key: str, expect: str, new: str) -> bool:
        """Set `key` to `new` only while it holds `expect`: of two processes racing for the same
        work, exactly one gets True (the dashboard and the engine both closed tamagotchi's
        sprints, and each sent its own report, ADR-0036 §10)."""

        def run() -> int:
            cur = self._conn.execute(
                "UPDATE kv SET value = ? WHERE key = ? AND value = ?", (new, key, expect)
            )
            return cur.rowcount

        with self._lock:
            return retry_locked(run, what="state.db") == 1
