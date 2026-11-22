"""The founder's word to a story that has no open note (S-001, finding 349).

An instruction rides on a note (ADR-0073), and a story that is working has none: in S-001 the
founder could not tell SF-006 that its speed is a percentage until it stopped on its own. Here the
founder leaves a word on the card. The story stops at its next step, before any model call of
that step, with a note that quotes the word, and the Master reads the word into actions as for
any instruction; the founder confirms them, and only then they run. Nothing in flight is lost: the
step that was running finishes first.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from loompa.comms.executive import FounderMessage, MessageKind, Option, with_subject
from loompa.engine.state import TERMINAL, BlockedReason, Stage, StoryState

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

log = logging.getLogger(__name__)

KEY = "founder_word:{}"
MAX_WORD = 4000
GO_ON = "continue"  # the note's own option: the story goes on as it was, the word as a note
STATE_KEY = "founder_word"  # state.extra: the word the open note quotes, for its own option
STEP_PT = {
    "intake": "a classificação",
    "spec": "a especificação",
    "spec_review": "a revisão da especificação",
    "design": "as telas",
    "plan": "o plano",
    "plan_review": "a revisão do plano",
    "dev": "o código",
    "test": "a revisão de qualidade",
    "review": "a entrega",
    "research": "a pesquisa",
    "write": "o documento",
}


class WordRefused(ValueError):
    """Why the word cannot be left on this story, in the founder's words."""


def leave(ctx: EngineContext, story_id: str, text: str) -> None:
    """Keep the founder's word for the story's next step. A second word before the first is read
    joins it, in the order given."""
    text = " ".join(str(text or "").split())[:MAX_WORD]
    if len(text) < 3:
        raise WordRefused("Escreva o que você quer dizer à história.")
    row = ctx.store.get_story(story_id)
    if row is None:
        raise WordRefused(f"Não achei a história {story_id}.")
    state = StoryState.from_row(row)
    if state.stage in TERMINAL:
        raise WordRefused("Esta história já terminou: o que mudar nela vira um card novo.")
    if state.stage == Stage.BACKLOG:
        raise WordRefused("Esta história está no backlog: o que mudar nela se diz numa reunião.")
    if state.stage == Stage.AWAITING_FOUNDER:
        raise WordRefused(
            "Esta história já tem uma nota esperando você: escreva nela, em “Enviar como "
            "instrução”."
        )
    earlier = ctx.store.get(KEY.format(story_id)) or ""
    ctx.store.set(KEY.format(story_id), f"{earlier}\n{text}".strip())
    ctx.emit("founder.word_left", story_id=story_id, chars=len(text))


def waiting(ctx: EngineContext, story_id: str) -> str:
    """The word left for this story and not read yet, or ""."""
    return ctx.store.get(KEY.format(story_id)) or ""


def take(ctx: EngineContext, story_id: str) -> str:
    """The word, and it is no longer waiting (of two takers, one gets it)."""
    word = waiting(ctx, story_id)
    if word and ctx.store.claim(KEY.format(story_id), word, ""):
        return word
    return ""


def stop_for(ctx: EngineContext, state: StoryState, step: str) -> tuple[StoryState, str] | None:
    """Before `step` runs: the story stopped with a note that quotes the founder's word, and the
    word; None when no word waits. The caller projects the state, then has the word read."""
    if state.stage in TERMINAL or not waiting(ctx, state.story_id):
        return None
    word = take(ctx, state.story_id)
    if not word:
        return None
    where = STEP_PT.get(step, "o próximo passo")
    msg = ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            story_id=state.story_id,
            kind=MessageKind.BLOCKED,
            sender="Master Loompa",
            title="Sua orientação para esta história",
            context=with_subject(
                state.title,
                f"A história parou antes de {where} para ler o que você escreveu:\n• “{word}”",
            ),
            impact="Só esta história espera. As demais seguem normalmente.",
            options=[
                Option(
                    key=GO_ON,
                    label="Seguir como estava, com a sua orientação",
                    description="A história retoma de onde parou e leva o que você escreveu.",
                    recommended=True,
                )
            ],
            allow_free_text=True,
        )
    )
    state.extra[STATE_KEY] = word
    state.blocked_reason = BlockedReason.QUESTION
    state.blocked_message_id = msg.id
    state.resume_phase = step
    state.resume_stage = state.stage
    state.stage = Stage.AWAITING_FOUNDER
    ctx.emit("story.blocked", story_id=state.story_id, reason="founder_word", message_id=msg.id)
    return state, word


async def read(ctx: EngineContext, message_id: str, word: str) -> None:
    """The Master's reading of the word, for the founder to confirm (ADR-0073). Without it the
    note waits with its option and the founder's own instruction box."""
    from loompa.instructions import Instructions

    try:
        await Instructions(ctx).read(message_id, word)
    except Exception:  # noqa: BLE001 - the note still waits, with the word quoted
        log.exception("could not read the founder's word on %s", message_id)
