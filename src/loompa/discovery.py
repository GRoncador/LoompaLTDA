"""Discovery inside the opening brainstorm of a commercial product (plan 16.2, ADR-0041).

The founder asks for it in the brainstorm (`/descoberta`, or the panel's button). Two steps:

1. the Analyst is consulted on competitors and alternatives, with the brainstorm's citation
   filter: a URL survives only if a web tool returned it (ADR-0020);
2. the product manager writes a one-page Lean Canvas, the competitors with their sources, and
   hypotheses "acreditamos que X; saberemos pela métrica Y", inventing no number.

The result goes to the founder as a decision. Only with "gravar" do the documents land in
`.loompa/company/` (13.2): the Lean Canvas in `business.md` when that file is still the template,
`competitors.md` and `hypotheses.md` when they are. A document the founder already wrote is
never overwritten; the message says which were kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

from loompa import cuts
from loompa.comms import FounderMessage, MessageKind, Option
from loompa.company import BY_KIND, company_dir, ensure_templates, filled
from loompa.conversations import Turn
from loompa.factory_kind import profile
from loompa.lifecycle import DISCOVERY_REF

if TYPE_CHECKING:
    from loompa.agents.conversation import ConversationBoard
    from loompa.conversations import Conversation
    from loompa.engine.context import EngineContext

COMPETITORS_QUESTION = (
    "Quem são os principais concorrentes e alternativas para este produto (inclusive o que as "
    "pessoas usam hoje no lugar dele), o que cada um faz e onde este produto pode ser diferente? "
    "Cite as fontes."
)


log = logging.getLogger(__name__)


class DiscoveryError(ValueError):
    pass


def check(ctx: EngineContext, conv: Conversation) -> None:
    if not profile(ctx.config).market_discovery:
        raise DiscoveryError("a descoberta de mercado é para produtos comerciais (Configurações)")
    if not conv.draft.direction and not conv.draft.items:
        raise DiscoveryError("conte a ideia primeiro: a descoberta parte da visão do produto")


# Live 20/11: the research took ten minutes and held the founder's chat the whole time. It runs
# in the background now, on a copy of the conversation, and joins it when done.
_RUNNING: dict[str, asyncio.Task[FounderMessage | None]] = {}

READY_TEXT = (
    "A pesquisa de mercado ficou pronta: o parecer do Analista está acima e o Lean Canvas, os "
    "concorrentes e as hipóteses estão na Caixa de Entrada, para você gravar ou descartar."
)
OPENING_READY_TEXT = (
    "A pesquisa de mercado ficou pronta: o parecer do Analista está acima. Os concorrentes que "
    "ele achou entram nos documentos da empresa quando você gravar o plano; se algo muda um "
    "campo do plano, eu proponho aqui."
)
FAILED_TEXT = (
    "A pesquisa de mercado não terminou desta vez. Você pode pedir de novo pelo botão de "
    "descoberta quando quiser."
)


def start_discovery(ctx: EngineContext, board: ConversationBoard, conv: Conversation) -> None:
    """Start the discovery in the background. Raises at once what would refuse it."""
    check(ctx, conv)
    if (task := _RUNNING.get(conv.id)) is not None and not task.done():
        raise DiscoveryError("a pesquisa de mercado desta conversa ainda está rodando")
    snapshot = conv.model_copy(deep=True)
    task = asyncio.create_task(_join(ctx, board, snapshot))
    _RUNNING[conv.id] = task


async def wait(conversation_id: str) -> FounderMessage | None:
    """The discovery started for this conversation, once done (tests, the CLI)."""
    task = _RUNNING.get(conversation_id)
    return await task if task is not None else None


class _Copy:
    """The board the background discovery writes through: nothing reaches the store until the
    live conversation is read again at the end."""

    def __init__(self, board: ConversationBoard) -> None:
        self._board = board

    def save(self, conv: Conversation) -> Conversation:
        return conv

    def __getattr__(self, name: str) -> Any:
        return getattr(self._board, name)


async def _join(
    ctx: EngineContext, board: ConversationBoard, snap: Conversation
) -> FounderMessage | None:
    turns, opinions = len(snap.turns), len(snap.draft.consults)
    msg: FounderMessage | None = None
    ok = False
    try:
        msg = await run_discovery(ctx, _Copy(board), snap)  # type: ignore[arg-type]
        ok = True
    except Exception:  # noqa: BLE001 - the founder gets a plain line, the log the detail
        log.exception("discovery for %s failed", snap.id)
    live = board.get(snap.id)
    if live is None or not live.open:
        return msg
    if live.draft.kickoff is not None and snap.draft.kickoff is not None:
        live.draft.kickoff.competitors = snap.draft.kickoff.competitors
    for o in snap.draft.consults[opinions:]:  # their keys are the live session's next ones
        o.key = f"O{live.draft.next_opinion}"
        live.draft.next_opinion += 1
        live.draft.consults.append(o)
    live.turns += snap.turns[turns:]
    if snap.limits:
        live.limits = snap.limits
    text = (
        FAILED_TEXT if not ok else OPENING_READY_TEXT if live.draft.kickoff is not None
        else READY_TEXT
    )  # fmt: skip
    live.turns.append(Turn(who="agent", name="Product Manager Loompa", text=text))
    board.save(live)
    return msg


def opinion_body(text: str) -> str:
    """An opinion's text without its "Parecer preliminar (O1)" heading, for a document."""
    first, _, rest = text.partition("\n")
    return rest.strip() if first.startswith("Parecer preliminar") else text.strip()


async def run_discovery(
    ctx: EngineContext, board: ConversationBoard, conv: Conversation
) -> FounderMessage | None:
    """Inside an opening the discovery ends at the Analyst's opinion: the plan the founder is
    building is the Lean Canvas, its hypotheses step the hypotheses, and its second OK writes
    the documents, so a second canvas in the inbox only competed with the conversation (founder,
    20/11). Returns None there; elsewhere the inbox decision as before."""
    from loompa.agents.brainstorm import consult, opinion_text, render_brainstorm
    from loompa.agents.product_manager import ProductManagerAgent

    check(ctx, conv)
    opinion = await consult(ctx, board, conv, "analyst", COMPETITORS_QUESTION, asked_by="founder")
    competitors = "" if opinion.failed else opinion_text(opinion)
    if conv.draft.kickoff is not None:
        if opinion.failed:
            raise DiscoveryError("o Analista não conseguiu pesquisar agora")
        conv.draft.kickoff.competitors = opinion_body(competitors)
        ctx.emit("lifecycle.discovery", conversation_id=conv.id, message_id="")
        return None
    drafted = await ProductManagerAgent(ctx).discovery(render_brainstorm(conv.draft), competitors)
    hypotheses = "\n".join(f"- {h}" for h in drafted["hypotheses"])
    docs = {
        "business": f"# Modelo de negócio\n\n{drafted['canvas']}\n",
        "competitors": f"# Concorrentes e alternativas\n\n{drafted['competitors']}\n",
        "hypotheses": f"# Hipóteses\n\n{hypotheses}\n",
    }
    ensure_templates(ctx.factory.paths.loompa)
    kept = [BY_KIND[k].file for k in docs if filled(ctx.factory.paths.loompa, k)]
    msg = FounderMessage(
        factory=ctx.slug,
        kind=MessageKind.DECISION,
        sender="Product Manager Loompa",
        title="Descoberta do produto: Lean Canvas, concorrentes e hipóteses",
        context=(
            cuts.cut(drafted["canvas"], 2500)
            + "\n\nConcorrentes:\n"
            + cuts.cut(drafted["competitors"], 1500)
            + "\n\nHipóteses:\n"
            + cuts.cut(hypotheses, 1200)
            + (f"\n\nVocê já escreveu {', '.join(kept)}: esses ficam como estão." if kept else "")
        ),
        impact="Gravados, esses documentos passam a orientar o Product Owner, o Master e o PM.",
        options=[
            Option(key="save", label="Gravar nos documentos da empresa", recommended=True),
            Option(key="discard", label="Descartar"),
        ],
        technical_ref=DISCOVERY_REF,
    )
    msg = ctx.inbox(msg)
    ctx.store.set(f"{DISCOVERY_REF}:{msg.id}", json.dumps(docs, ensure_ascii=False))
    ctx.emit("lifecycle.discovery", conversation_id=conv.id, message_id=msg.id)
    return msg


def save_discovery(ctx: EngineContext, message_id: str) -> list[str]:
    docs: dict[str, Any] = json.loads(ctx.store.get(f"{DISCOVERY_REF}:{message_id}") or "{}")
    folder = company_dir(ctx.factory.paths.loompa)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for kind, text in docs.items():
        if kind not in BY_KIND or filled(ctx.factory.paths.loompa, kind):
            continue
        (folder / BY_KIND[kind].file).write_text(text, encoding="utf-8")
        written.append(BY_KIND[kind].file)
    ctx.emit("lifecycle.discovery_saved", files=written)
    return written
