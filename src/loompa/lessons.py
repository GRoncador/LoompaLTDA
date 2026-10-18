"""The lessons notebook (plan 20.15 to 20.17, ADR-0057).

`learnings.md` is the register: everything a story noted, a line each, kept for the record. It used
to be indexed as precedent, so the Architect and the Worker read 231 lines of it on every story,
findings fixed weeks earlier included. The notebook is what comes back as precedent instead: few
rules, each one short, with the evidence that proves it (a story or a card), the code it is about
(its scope), counters for how often it was used and whether it helped, and two ways out. A lesson
leaves when the code it names has changed (its scope hash moved), or when no story used it for
`UNUSED_CLOSES` sprint closes. A lesson that comes back in `REPEAT_SPRINTS` different sprints is
proposed to the founder for the constitution (20.17): the founder decides, as for every rule.

The judgment that writes the notebook is the sprint close's (`KaizenAgent.close_batch`, 20.16): one
call adds, edits, merges and retires, and this module checks each operation in code before it lands.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

LESSON_CAP = 40  # the notebook is short on purpose: a long list stops being read
UNUSED_CLOSES = 3  # sprint closes in which no story used it: the lesson leaves
REPEAT_SPRINTS = 3  # different sprints in which a new finding repeated it: a proposal (20.17)
MAX_TEXT = 260  # a rule of two sentences, not an essay
MIN_TEXT = 20
MAX_SCOPE = 5  # paths a lesson is about
HASH_FILES = 200  # files of one scope folder that are hashed: a big folder is judged by its head
PROMOTE_REF = "lesson:promote:"  # + the lesson id, in the founder message's `technical_ref`
SIMILAR = 0.6  # word overlap (Jaccard) above which two lessons say the same thing
SKIP = {".git", ".loompa", "node_modules", ".venv", "__pycache__", "dist", "build"}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _words(text: str) -> set[str]:
    return {
        w for w in "".join(c if c.isalnum() else " " for c in text.lower()).split() if len(w) > 2
    }


def scope_hash(root: Path, scope: Iterable[str]) -> str:
    """A fingerprint of the code a lesson is about: it moves when that code changes. A folder is
    fingerprinted by its files (up to `HASH_FILES`), so a lesson on `src/x/` leaves when any of
    them changes."""
    digest = hashlib.sha256()
    for rel in sorted(scope):
        target = root / rel
        if target.is_file():
            files = [target]
        elif target.is_dir():
            files = sorted(p for p in target.rglob("*") if p.is_file())[:HASH_FILES]
        else:
            files = []
        for path in files:
            parts = path.relative_to(root).parts
            if any(part in SKIP for part in parts):
                continue
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def similar(a: str, b: str) -> float:
    left, right = _words(a), _words(b)
    return len(left & right) / len(left | right) if left and right else 0.0


class Notebook:
    """The factory's lessons: the only writer of the `lessons` table."""

    def __init__(self, ctx: EngineContext):
        self.ctx = ctx
        self.store = ctx.store
        self.slug = ctx.slug
        self.root = ctx.root

    # ------------------------------------------------------------------ reading
    def active(self) -> list[dict[str, Any]]:
        return self.store.lesson_rows(self.slug, "active")

    def get(self, lesson_id: str) -> dict[str, Any] | None:
        row = self.store.get_lesson(lesson_id)
        return row if row and row["factory"] == self.slug else None

    def _checked_text(self, text: str) -> str:
        clean = " ".join(str(text or "").split())[:MAX_TEXT]
        return clean if len(clean) >= MIN_TEXT else ""

    def _checked_scope(self, scope: Iterable[str]) -> list[str]:
        kept: list[str] = []
        for raw in scope:
            rel = str(raw or "").strip().removeprefix("./").rstrip("/")
            if rel and not rel.startswith("..") and (self.root / rel).exists() and rel not in kept:
                kept.append(rel)
        return kept[:MAX_SCOPE]

    # ------------------------------------------------------------------ writing
    def add(self, *, text: str, evidence: Iterable[str], scope: Iterable[str] = ()) -> str | None:
        """A new lesson, or None when the check refuses it: no evidence, a text outside the size
        limits, or a lesson the notebook already has."""
        clean = self._checked_text(text)
        proof = [str(e).strip() for e in evidence if str(e).strip()][:5]
        if not clean or not proof:
            return None
        if any(similar(clean, row["text"]) >= SIMILAR for row in self.active()):
            return None
        if len(self.active()) >= LESSON_CAP:
            self._retire(self._weakest(), "o caderno está cheio: sai a menos usada")
        files = self._checked_scope(scope)
        now = _now()
        row = {
            "id": self.store.next_lesson_id(self.slug),
            "factory": self.slug,
            "text": clean,
            "evidence": proof,
            "scope": files,
            "scope_hash": scope_hash(self.root, files) if files else "",
            "status": "active",
            "retired_reason": "",
            "used": 0,
            "used_at_close": 0,
            "unused_closes": 0,
            "repeat_sprints": [],
            "promoted": 0,
            "created_at": now,
            "updated_at": now,
        }
        self.store.put_lesson(row)
        self._index(row)
        self.ctx.emit("lesson.added", lesson_id=row["id"], scope=files[:3])
        return row["id"]

    def edit(self, lesson_id: str, text: str) -> bool:
        row = self.get(lesson_id)
        clean = self._checked_text(text)
        if row is None or row["status"] != "active" or not clean:
            return False
        row["text"] = clean
        row["updated_at"] = _now()
        self.store.put_lesson(row)
        self._index(row)
        self.ctx.emit("lesson.edited", lesson_id=lesson_id)
        return True

    def merge(self, lesson_ids: Iterable[str], text: str) -> str | None:
        """Two or more lessons that say the same thing become one: the first id keeps the text
        and the evidence of all of them, and the rest leave."""
        ids = [
            i
            for i in dict.fromkeys(lesson_ids)
            if (row := self.get(i)) and row["status"] == "active"
        ]
        if len(ids) < 2 or not self._checked_text(text):
            return None
        keep = self.get(ids[0])
        keep["text"] = self._checked_text(text)
        keep["evidence"] = list(dict.fromkeys(e for i in ids for e in self.get(i)["evidence"]))[:10]
        keep["updated_at"] = _now()
        self.store.put_lesson(keep)
        self._index(keep)
        for other in ids[1:]:
            self._retire(other, f"junta-se a {ids[0]}")
        return ids[0]

    def retire(self, lesson_id: str, reason: str) -> bool:
        row = self.get(lesson_id)
        if row is None or row["status"] != "active":
            return False
        self._retire(lesson_id, reason)
        return True

    def touch(self, lesson_id: str) -> None:
        """A story's prompt got this lesson as precedent: it was used."""
        row = self.get(lesson_id)
        if row is None or row["status"] != "active":
            return
        row["used"] += 1
        row["updated_at"] = _now()
        self.store.put_lesson(row)

    def touch_hits(self, doc_ids: Iterable[str]) -> None:
        for doc_id in dict.fromkeys(doc_ids):
            if doc_id.startswith("lesson/"):
                self.touch(doc_id.removeprefix("lesson/"))

    def repeat(self, lesson_id: str, sprint_id: str) -> None:
        """A new finding of this sprint repeats the lesson. Counted once per sprint; the third
        different sprint asks the founder whether it belongs in the constitution (20.17)."""
        row = self.get(lesson_id)
        if row is None or row["status"] != "active" or sprint_id in row["repeat_sprints"]:
            return
        row["repeat_sprints"].append(sprint_id)
        row["updated_at"] = _now()
        self.store.put_lesson(row)
        if len(row["repeat_sprints"]) >= REPEAT_SPRINTS and not row["promoted"]:
            self._propose(row)

    def sweep(self) -> list[str]:
        """At each sprint close: a lesson whose code changed leaves, and one no story used for
        `UNUSED_CLOSES` closes leaves too. Returns the ids that left."""
        gone: list[str] = []
        for row in self.active():
            if row["scope"] and scope_hash(self.root, row["scope"]) != row["scope_hash"]:
                self._retire(row["id"], "o código que ela cita mudou")
                gone.append(row["id"])
                continue
            if row["used"] > row["used_at_close"]:
                row["unused_closes"] = 0
            else:
                row["unused_closes"] += 1
            row["used_at_close"] = row["used"]
            if row["unused_closes"] >= UNUSED_CLOSES:
                self._retire(row["id"], f"nenhuma história a usou em {UNUSED_CLOSES} fechamentos")
                gone.append(row["id"])
            else:
                self.store.put_lesson(row)
        return gone

    # ------------------------------------------------------------------ the founder
    def on_answer(self, msg: FounderMessage, answer: FounderAnswer) -> bool:
        """The founder's answer to a proposal to promote a lesson. False when it is not one."""
        ref = msg.technical_ref or ""
        if not ref.startswith(PROMOTE_REF):
            return False
        row = self.get(ref.removeprefix(PROMOTE_REF))
        if row is None:
            return True
        if answer.option_key == "promote":
            from loompa.agents.architect import ArchitectAgent

            if ArchitectAgent(self.ctx).append_constitution_lesson(row["text"], row["id"]):
                row["promoted"] = 1
            else:
                row["promoted"] = 2  # the constitution refused the wording: kept in the notebook
        elif answer.option_key == "drop":
            self._retire(row["id"], "o Founder pediu para retirar")
            return True
        else:
            row["promoted"] = 2  # kept in the notebook, not asked again
        row["updated_at"] = _now()
        self.store.put_lesson(row)
        return True

    def _propose(self, row: dict[str, Any]) -> None:
        self.ctx.inbox(
            FounderMessage(
                factory=self.slug,
                kind=MessageKind.DECISION,
                sender="Product Owner Loompa",
                title="Uma lição voltou em três sprints: levar para a constituição?",
                context=(
                    f"“{row['text']}”\n\nEssa lição apareceu de novo em {len(row['repeat_sprints'])} "
                    "sprints diferentes. A constituição é o que todas as equipes leem antes de "
                    "começar uma história."
                ),
                impact="Nada muda até você decidir. Se levar, a regra entra na constituição do projeto.",
                options=[
                    Option(key="promote", label="Levar para a constituição", recommended=True),
                    Option(key="keep", label="Manter só no caderno"),
                    Option(key="drop", label="Retirar a lição"),
                ],
                technical_ref=PROMOTE_REF + row["id"],
            )
        )

    # ------------------------------------------------------------------ the rest
    def _weakest(self) -> str:
        rows = self.active()
        rows.sort(key=lambda r: (r["used"], r["created_at"]))
        return rows[0]["id"]

    def _retire(self, lesson_id: str, reason: str) -> None:
        row = self.get(lesson_id)
        if row is None:
            return
        row["status"] = "retired"
        row["retired_reason"] = reason
        row["updated_at"] = _now()
        self.store.put_lesson(row)
        self.ctx.memory.delete_document(f"lesson/{lesson_id}")
        self.ctx.emit("lesson.retired", lesson_id=lesson_id, reason=reason[:200])

    def _index(self, row: dict[str, Any]) -> None:
        body = f"# {row['id']}\n\n{row['text']}\n\nEvidência: {', '.join(row['evidence'])}\n" + (
            f"Código: {', '.join(row['scope'])}\n" if row["scope"] else ""
        )
        self.ctx.memory.upsert_document(
            f"lesson/{row['id']}", body, kind="learning", title=row["text"][:80]
        )

    def export(self) -> Path:
        """`.loompa/lessons.md`: the notebook as a person reads it. Generated, never edited."""
        lines = [
            "# Caderno de lições",
            "",
            "Regras curtas que as próximas histórias recebem como precedente. Gerado a cada "
            "fechamento de sprint. O registro do que foi anotado fica em `learnings.md`.",
            "",
        ]
        helped_by = helped(self.store, self.slug)
        for row in self.active():
            lines += [
                f"## {row['id']}",
                row["text"],
                "",
                f"- Evidência: {', '.join(row['evidence'])}",
                f"- Código: {', '.join(row['scope']) or '—'}",
                f"- Usada {row['used']} vezes; ajudou {helped_by.get(row['id'], 0)} história(s) a "
                f"terminar uma tarefa; {len(row['repeat_sprints'])} sprint(s) em que voltou",
                "",
            ]
        path = self.ctx.factory.paths.loompa / "lessons.md"
        path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        return path

    def facts(self) -> str:
        """The notebook as the batch judge reads it: ids, text, evidence, scope and counters."""
        rows = self.active()
        if not rows:
            return "- (none yet)"
        helped_by = helped(self.store, self.slug)
        return "\n".join(
            f'- {r["id"]}: "{r["text"]}" · evidence {", ".join(r["evidence"])} · scope '
            f"{', '.join(r['scope']) or '—'} · used {r['used']}x · helped "
            f"{helped_by.get(r['id'], 0)} stories finish a task · repeated in "
            f"{len(r['repeat_sprints'])} sprint(s)"
            for r in rows
        )


USED = "lesson.used"


def touch_precedents(ctx: EngineContext, hits: Iterable[Any], story_id: str | None = None) -> None:
    """Count the lessons a prompt just received (the counter the notebook's sweep reads), and
    record which story got them, for `helped`."""
    doc_ids = [getattr(getattr(h, "chunk", None), "doc_id", "") for h in hits]
    Notebook(ctx).touch_hits(doc_ids)
    lessons = sorted({d.removeprefix("lesson/") for d in doc_ids if d.startswith("lesson/")})
    if lessons and story_id:
        ctx.emit(USED, story_id=story_id, lessons=lessons)


def helped(store: Any, factory: str) -> dict[str, int]:
    """Per lesson, the stories that got it as precedent and then finished a task: the lesson
    was cited and the work went on (the notebook's "ajudou", ADR-0064). Counted from events, so
    nothing needs migrating: a story counts once per lesson."""
    used: dict[str, set[str]] = {}  # story -> lessons it got so far
    out: dict[str, set[str]] = {}
    events = [
        *store.events_of_type(factory, USED, limit=20_000),
        *store.events_of_type(factory, "worker.task_finished", limit=20_000),
    ]
    for e in sorted(events, key=lambda e: int(e.get("id") or 0)):
        story = e.get("story_id") or ""
        if e["type"] == USED:
            used.setdefault(story, set()).update(e["payload"].get("lessons") or [])
        elif e["payload"].get("outcome") == "finished":
            for lesson in used.get(story, ()):
                out.setdefault(lesson, set()).add(story)
    return {lesson: len(stories) for lesson, stories in out.items()}
