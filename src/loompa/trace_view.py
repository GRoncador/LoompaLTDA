"""The story's trace as the panel reads it (plan 11.4).

`loompa trace` has shown each round of the tool loop in the terminal since Fase 8.1; this turns
the same file into JSON for the story window, so the founder can watch what the Loompa asked the
model, which tools it called with which arguments and what came back — the way an agent CLI shows
its own run. The trace file stays the source: nothing new is recorded for this.

Two levels, because a story's trace is big: `outline` is the tree with the numbers of each span,
and `detail` opens one span with its messages resolved from the hashes they are stored under.
Text is clipped here, not in the browser.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from loompa.trace import Trace, TraceNode, read_trace, trace_dir

MAX_SPANS = 4000  # a long story's trace: enough for the whole run, bounded for the browser
MAX_TEXT = 40_000  # one message shown in the window

# what each kind of span carries that is worth a line in the panel
KEEP = {
    "node": ("tier", "next", "attempt"),
    "task": ("text", "origin", "tier", "outcome"),
    "round": ("label", "calls"),
    "llm": (
        "agent",
        "provider",
        "model",
        "responded",
        "served_by",
        "finish_reason",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
        "cost_usd",
        "cuts",
        "free_fallback",
    ),
    "tool": ("agent", "args", "ok", "chars", "repeat", "note", "error"),
}


def _clip(value: Any, limit: int = 400) -> Any:
    if isinstance(value, str):
        return value[:limit] + ("…" if len(value) > limit else "")
    if isinstance(value, dict):
        return {k: _clip(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [_clip(v, limit) for v in value[:20]]
    return value


def _attempts(attrs: dict[str, Any]) -> list[dict[str, Any]]:
    """Every try of one call: the candidates that failed or were cut before the answer."""
    out = []
    for a in attrs.get("attempts") or []:
        if not isinstance(a, dict):
            continue
        out.append(
            {
                "model": a.get("model"),
                "outcome": a.get("outcome"),
                "error": _clip(a.get("error"), 200),
                "output_tokens": a.get("output_tokens"),
                "cost_usd": a.get("cost_usd"),
            }
        )
    return out


def _paused(span: dict[str, Any]) -> dict[str, Any]:
    """A span the founder's pause closed, as a pause: traces written before 27/10 recorded it as
    an error ("EnginePaused"), and the backstage showed a red line for a pause."""
    if span.get("status") == "error" and str(span.get("error") or "").startswith("EnginePaused"):
        return {**span, "status": "paused", "error": None}
    return span


def _failed(span: dict[str, Any], attrs: dict[str, Any]) -> bool:
    """A span that went wrong: an error status, an error text, a model try that failed or was
    cut, a task that did not finish."""
    if span.get("status") == "paused" or attrs.get("outcome") == "paused":
        return False  # the founder's pause is not a failure
    if span.get("status") not in (None, "ok") or span.get("error") or attrs.get("error"):
        return True
    if any(
        isinstance(t, dict) and t.get("outcome") not in (None, "ok")
        for t in attrs.get("attempts") or []
    ):
        return True
    return attrs.get("outcome") not in (None, "finished", "done", "paused")


def _tries(attrs: dict[str, Any]) -> list[dict[str, Any]]:
    """Every try of a model call in full: the error, and what it wrote (its answer's and its
    reasoning's last characters) before it failed or was cut."""
    out = []
    for t in attrs.get("attempts") or []:
        if not isinstance(t, dict):
            continue
        out.append(
            {
                k: _clip(t.get(k), 4000)
                for k in (
                    "model", "outcome", "status", "error", "finish_reason", "output_tokens",
                    "cost_usd", "ms", "served_by", "tail", "reasoning_tail",
                )
                if t.get(k) is not None
            }
        )
    return out


def _span(node: TraceNode, depth: int) -> dict[str, Any]:
    s, a = _paused(node.span), node.attrs
    out: dict[str, Any] = {
        "id": s.get("id"),
        "depth": depth,
        "kind": node.kind,
        "name": s.get("name"),
        "start": s.get("start"),
        "ms": s.get("ms"),
        "status": s.get("status"),
        # a step that failed opens too: its error and what the model wrote before it (27/10)
        "has_detail": bool(a.get("messages") or a.get("response") or a.get("result") or a.get("thought"))
        or _failed(s, a),
    }
    if s.get("error"):
        out["error"] = _clip(s["error"], 300)
    out["attrs"] = {k: _clip(a[k]) for k in KEEP.get(node.kind, ()) if a.get(k) is not None}
    if node.kind == "llm" and a.get("attempts"):
        out["attempts"] = _attempts(a)
    return out


def version(root: Path, story_id: str) -> str:
    """What the trace file looks like right now. The window polls every few seconds while a
    Loompa works, and a story's file only ever grows: when this did not change, nothing was
    written and the answer is three bytes instead of the whole outline."""
    path = trace_dir(root) / f"{story_id}.jsonl"
    try:
        st = path.stat()
    except OSError:
        return "0-0"
    return f"{int(st.st_mtime_ns)}-{st.st_size}"


def outline(root: Path, story_id: str, *, known: str | None = None) -> dict[str, Any]:
    """The whole trace flattened depth-first, each span with its numbers.

    Order: as it happened, parents before their children — the way a run reads. `known` is the
    `version` the window already has: the same one means nothing new was written.
    """
    now = version(root, story_id)
    if known and known == now:
        return {"version": now, "unchanged": True}
    trace = read_trace(trace_dir(root) / f"{story_id}.jsonl")
    rows: list[dict[str, Any]] = []
    for top in trace.tree():
        stack: list[tuple[TraceNode, int]] = [(top, 0)]
        while stack:
            node, depth = stack.pop()
            rows.append(_span(node, depth))
            stack.extend((child, depth + 1) for child in reversed(node.children))
    calls = [s for s in trace.spans if s.get("kind") == "llm"]
    tools = [s for s in trace.spans if s.get("kind") == "tool"]
    return {
        "version": now,
        "unchanged": False,
        # the oldest spans are the ones to drop: the window reads towards the end
        "spans": rows[-MAX_SPANS:],
        "truncated": len(rows) > MAX_SPANS,
        "totals": {
            "calls": len(calls),
            "tools": len(tools),
            "cost_usd": round(
                sum(float((s.get("attrs") or {}).get("cost_usd") or 0) for s in calls), 4
            ),
            "cuts": sum(int((s.get("attrs") or {}).get("cuts") or 0) for s in calls),
            "model_ms": sum(int(s.get("ms") or 0) for s in calls),
            "tool_ms": sum(int(s.get("ms") or 0) for s in tools),
        },
    }


def _message(trace: Trace, h: str) -> dict[str, Any] | None:
    msg = trace.messages.get(h)
    if msg is None:
        return None
    return {
        "role": msg.get("role", "?"),
        "name": msg.get("name"),
        "content": _clip(msg.get("content") or "", MAX_TEXT),
        "tool_calls": [
            {"name": c.get("name"), "arguments": _clip(c.get("arguments"), 2000)}
            for c in (msg.get("tool_calls") or [])
        ],
    }


def detail(root: Path, story_id: str, span_id: str) -> dict[str, Any] | None:
    """One span with its prompt, its answer and the tool result, resolved from the hashes."""
    trace = read_trace(trace_dir(root) / f"{story_id}.jsonl")
    span = trace.find(span_id)
    if span is None:
        return None
    span = _paused(span)
    attrs = dict(span.get("attrs") or {})
    tries = _tries(attrs)
    attrs.pop("attempts", None)
    hashes = attrs.pop("messages", None) or []
    thought = attrs.pop("thought", None)
    response = attrs.pop("response", None)
    result = attrs.pop("result", None)
    return {
        "id": span.get("id"),
        "kind": span.get("kind"),
        "name": span.get("name"),
        "start": span.get("start"),
        "ms": span.get("ms"),
        "status": span.get("status"),
        "error": span.get("error") or attrs.get("error"),
        "failed": _failed(span, dict(span.get("attrs") or {})),
        "attempts": tries,
        "attrs": _clip(attrs, 2000),
        "messages": [m for m in (_message(trace, h) for h in hashes) if m],
        "response": _message(trace, response) if response else None,
        # the round's whole reasoning, when the provider sent it (kept since 27/10)
        "thought": _message(trace, thought) if thought else None,
        "result": _message(trace, result) if result else None,
    }
