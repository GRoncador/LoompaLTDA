"""Notes about Loompa itself, in every factory's inbox (ADR-0075 §6).

A fault Wonka found in Loompa's code, or his budget running out, is about the factory and holds
for every factory of the hub: the founder reads it in whichever inbox he opens. The note is
copied into each registered factory's inbox under the same id (`FounderMessage.shared`), and
reading, answering, archiving or withdrawing it in one applies to every copy. The store calls
`mirror` from its own methods, so the CLI, the panel and any other door behave the same.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from loompa.comms import FounderMessage

log = logging.getLogger(__name__)


def _other_stores(here: Path | None) -> Iterator[tuple[str, Any]]:
    """Every registered factory's store but the one at `here`, opened and closed in turn."""
    from loompa.config.store import ConfigStore
    from loompa.store import Store

    mine = here.resolve() if here is not None else None
    for ref in ConfigStore().load().factories:
        db = Path(ref.path) / ".loompa" / "state.db"
        if not (db.parent / "config.yaml").is_file() or db.resolve() == mine:
            continue  # a factory moved or deleted: its folder is not ours to create
        store = Store(db)
        try:
            yield ref.slug, store
        finally:
            store.close()


def broadcast(ctx: Any, msg: FounderMessage) -> FounderMessage:
    """Send `msg` to this factory's inbox, with the usual audit, and a copy to every other one."""
    msg.shared = True
    msg = ctx.inbox(msg)
    for slug, store in _other_stores(ctx.store.path):
        try:
            store.put_message(msg.model_copy(update={"factory": slug}))
        except Exception:  # noqa: BLE001 - a factory's broken store never keeps the others' note
            log.exception("could not copy note %s to %s", msg.id, slug)
    return msg


def mirror(here: Path, msg: FounderMessage) -> None:
    """What happened to a shared note here (read, answered, archived, withdrawn, reworded)
    happens to its copies."""
    for slug, store in _other_stores(here):
        with contextlib.suppress(Exception):
            copy = store.get_message(msg.id)
            if copy is None:
                continue
            store.put_message(msg.model_copy(update={"factory": slug}))


def reword(ctx: Any, message_id: str, context: str) -> FounderMessage | None:
    """A shared note that is still waiting, said again with what changed since (the budget note
    when another symptom repeats): every copy, no new note."""
    msg = ctx.store.get_message(message_id)
    if msg is None or msg.answer is not None or msg.status.value != "pending":
        return None
    msg.context = context
    msg.read_at = None  # news on it: unread again, in every inbox
    ctx.store.put_message(msg)
    mirror(ctx.store.path, msg)
    return msg
