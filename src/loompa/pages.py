"""The pages several cards of a sprint share (ADR-0093).

The Sprint Meeting names them (`record`). The first active card of a page draws it whole, for
every card; the others wait for that drawing. Each card's approved screens are then its slice of
the page: the approved page without the blocks of the cards after it (`cut`). Everything here is
code; the only model calls are the UX's own drawing and questions.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from loompa import cuts
from loompa.engine.state import TERMINAL, Stage

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

KEY = "pages:{}"  # store kv: the sprint's pages, [{"page": str, "stories": [ids in build order]}]
PAGE_DIR = "page"  # under the owner's design folder: the approved page, whole
ATTR = "data-story"  # the element that holds a later card's block on the page
WAIT_PAGE = "design_page"  # WAIT_KEY note: this card waits for its page's owner to get it approved
WAIT_SPECS = "design_page_specs"  # WAIT_KEY note: the owner waits for the page's specs
GONE = (*TERMINAL, Stage.BACKLOG)


def clean(groups: Any) -> list[dict[str, Any]]:
    """The groups as the factory keeps them: a name, two or more ids, none in two groups."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for g in groups if isinstance(groups, list) else []:
        if not isinstance(g, dict):
            continue
        ids = [str(s).strip().upper() for s in g.get("stories") or [] if str(s).strip()]
        ids = [s for s in dict.fromkeys(ids) if s not in seen]
        if len(ids) < 2:
            continue
        seen.update(ids)
        out.append({"page": cuts.cut(str(g.get("page") or "").strip(), 120) or ids[0], "stories": ids})
    return out


def record(ctx: EngineContext, sprint_id: str, groups: Any) -> list[dict[str, Any]]:
    kept = clean(groups)
    ctx.store.set(KEY.format(sprint_id), json.dumps(kept, ensure_ascii=False))
    if kept:
        ctx.emit("sprint.pages", sprint_id=sprint_id, pages=kept)
    return kept


def of_sprint(ctx: EngineContext, sprint_id: str) -> list[dict[str, Any]]:
    try:
        return clean(json.loads(ctx.store.get(KEY.format(sprint_id)) or "[]"))
    except ValueError:
        return []


def group_of(ctx: EngineContext, story_id: str) -> dict[str, Any] | None:
    """The page of the running sprint this card is on, with only the cards still in it (gone
    ones dropped, so the next one draws), or None."""
    from loompa.sprints import SprintBoard

    running = SprintBoard(ctx.store, ctx.slug).running()
    if running is None or story_id not in running.story_ids:
        return None
    for g in of_sprint(ctx, running.id):
        if story_id not in g["stories"]:
            continue
        live = []
        for sid in g["stories"]:
            row = ctx.store.get_story(sid)
            if row is not None and row["stage"] not in GONE and sid in running.story_ids:
                live.append(sid)
        if story_id in live and len(live) >= 2:
            return {**g, "stories": live, "owner": live[0]}
    return None


def later(group: Mapping[str, Any], story_id: str) -> list[str]:
    """The cards built after this one on its page."""
    ids = list(group.get("stories") or [])
    return ids[ids.index(story_id) + 1 :] if story_id in ids else []


def cut(html: str, drop: list[str]) -> str:
    """The page without the blocks of `drop` (each element marked `data-story="<id>"`, all of
    them, nested content included)."""
    from loompa.design import apply_html_patch

    for sid in drop:
        for _ in range(50):  # a block may be drawn more than once on a page
            out = apply_html_patch(html, f'[{ATTR}="{sid}"]', "", action="replace")
            if out is None:
                break
            html = out
    return html


# a card still in these phases has no approved spec yet: its spec is written at `spec` and passes
# its review before the next phase (`spec_ready` is set when it is written, before the review)
SPEC_PHASES = ("", "intake", "spec", "spec_review", "compliance_review")


def specs_pending(rows: Mapping[str, Mapping[str, Any]], members: list[str], me: str) -> list[str]:
    """The cards of the page whose spec is not approved yet (gone ones do not count)."""
    out = []
    for sid in members:
        row = rows.get(sid)
        if sid == me or row is None or row["stage"] in GONE:
            continue
        if str((row.get("state") or {}).get("phase") or "") in SPEC_PHASES:
            out.append(sid)
    return out


def page_ready(rows: Mapping[str, Mapping[str, Any]], owner: str) -> bool:
    """The owner's page is approved and kept whole (or the owner is gone: the card goes on)."""
    row = rows.get(owner)
    if row is None or row["stage"] in GONE:
        return True
    d = ((row.get("state") or {}).get("extra") or {}).get("design") or {}
    return bool(d.get("approved")) and not d.get("page_cut")


def still_waiting(rows: Mapping[str, Mapping[str, Any]], row: Mapping[str, Any], note: Mapping[str, Any]) -> bool:
    """A card parked at design for its page (`dependencies.still_waiting`)."""
    if note.get(WAIT_PAGE):
        return not page_ready(rows, str(note[WAIT_PAGE]))
    members = [str(s) for s in note.get(WAIT_SPECS) or []]
    return bool(specs_pending(rows, members, str(row.get("id") or "")))


def ranges(ctx: EngineContext, stories: list[str]) -> dict[str, tuple[int, int]]:
    """Each story's acceptance criteria as page numbers, in build order: (offset, how many).
    The first story's criterion 1 is page number 1; the next story's criterion 1 follows the
    first story's last one (finding 362: SF-011's UX numbered the page by itself and skipped
    SF-012, and the page's screens could not be given to the story that builds them)."""
    out: dict[str, tuple[int, int]] = {}
    at = 0
    for sid in stories:
        row = ctx.store.get_story(sid) or {}
        n = len((row.get("state") or {}).get("acceptance") or [])
        out[sid] = (at, n)
        at += n
    return out


def owner_of(screen: Mapping[str, Any], stories: list[str], spans: Mapping[str, tuple[int, int]]) -> str:
    """The story a page's screen belongs to: the one it names, else the first whose page numbers
    it shows, else the first story."""
    named = str(screen.get("story") or "").upper()
    if named in stories:
        return named
    shown = {int(c) for c in screen.get("criteria") or []}
    for sid in stories:
        at, n = spans.get(sid, (0, 0))
        if shown & set(range(at + 1, at + n + 1)):
            return sid
    return stories[0] if stories else ""


def own_criteria(criteria: list[int], span: tuple[int, int]) -> list[int]:
    """Page numbers back to the story's own numbers, the other stories' dropped."""
    at, n = span
    return [c - at for c in criteria if at < c <= at + n]


def brief(ctx: EngineContext, group: Mapping[str, Any], me: str) -> str:
    """What the owner's UX reads about the page: every card on it, in build order, with its
    request, its criteria and the founder's notes."""
    lines = [
        f"## This page holds {len(group['stories'])} stories of the sprint "
        f"(“{group.get('page', '')}”), built in this order",
        "Draw the page once, whole, as it looks when all of them are built: one drawing is the "
        "contract of every story below, so they cannot drift apart. Ask your questions for all of "
        "them at once. Wrap the block each later story adds in one element with "
        f'`{ATTR}="<story id>"` (the first story\'s parts need no mark): code cuts each story\'s '
        "own picture from the page by removing the blocks of the stories after it.",
        "A screen of the page (a route) belongs to the story whose work first shows it: give it "
        '`"story": "<story id>"`. A screen only a later story adds is that story\'s, and the '
        "stories before it are not built or checked against it. Number each screen's `criteria` "
        "with the page numbers below, never your own: they say which story each criterion is.",
    ]
    spans = ranges(ctx, list(group["stories"]))
    for i, sid in enumerate(group["stories"], 1):
        row = ctx.store.get_story(sid) or {}
        st = row.get("state") or {}
        who = " (this story)" if sid == me else ""
        lines.append(f"\n### {i}. {sid}{who}: {row.get('title', sid)}")
        if desc := str(row.get("description") or st.get("description") or "").strip():
            lines.append(cuts.cut(desc, 1500, what="the card"))
        criteria = [str(c) for c in st.get("acceptance") or []]
        if criteria:
            at = spans[sid][0]
            lines.append(f"Acceptance criteria (page numbers {at + 1} to {at + len(criteria)}):")
            lines += [f"{at + k}. {c}" for k, c in enumerate(criteria, 1)]
        notes = [str(n) for n in st.get("founder_notes") or []]
        if notes:
            lines.append("The founder's notes (the later one wins):")
            lines += [f"- {cuts.cut(n, 600)}" for n in notes]
    return "\n".join(lines) + "\n\n"
