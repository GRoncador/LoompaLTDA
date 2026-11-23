"""Sessions run by a coding harness the founder opens (Claude Code), following Loompa's flow
(ADR-0096, plan 26.2).

The engine does not change: the graph, the gates, the prompts' material and the panel stay
Loompa's. A role routed to the harness writes its session as a *job* in the factory's store and
waits; the founder's own harness session takes it through Loompa's MCP server, does it (itself
for a short call, a subagent for a working session), and hands back the answer. Hooks in that
session ask the panel before each tool use (the role's permissions, enforced in code) and report
each one after it, so the dashboard follows the work as it happens.

Loompa never starts the harness, never reads its credentials and never calls its models: the
founder opens the session, and the harness works with its own tools.
"""

from typing import Any

__all__ = ["Job", "JobBoard", "check"]


def __getattr__(name: str) -> Any:
    # lazy: the hook (`loompa.harness.hook`) runs twice per tool use and needs none of this
    if name in ("Job", "JobBoard"):
        from loompa.harness import jobs

        return getattr(jobs, name)
    if name == "check":
        from loompa.harness.policy import check

        return check
    raise AttributeError(name)
