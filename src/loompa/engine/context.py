"""Runtime context shared by nodes and agents for one factory."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loompa.aci import ACI
from loompa.comms import FounderMessage
from loompa.company import DOCS as COMPANY_DOCS
from loompa.company import filled as company_text
from loompa.config import LoompaConfig, Secrets
from loompa.config.secrets import install_log_redaction, redact_secrets
from loompa.factory import Factory
from loompa.finance import CostTracker
from loompa.llm import ModelRouter
from loompa.mcp import McpHub
from loompa.memory import MemoryStore, get_embedder
from loompa.memory.sources import answered_documents
from loompa.store import Store, now_iso
from loompa.trace import Tracer
from loompa.worktrees import WorktreeManager

log = logging.getLogger("loompa.engine")

Listener = Callable[[dict[str, Any]], None]


_BOARD_REBUILT: set[str] = set()  # factories whose calls went back on the cache board


@dataclass
class EngineContext:
    factory: Factory
    store: Store
    memory: MemoryStore
    router: ModelRouter
    tracker: CostTracker
    worktrees: WorktreeManager
    dry_run: bool = False
    listeners: list[Listener] = field(default_factory=list)
    secrets: Secrets = field(default_factory=Secrets)
    tracer: Tracer = field(default_factory=Tracer)
    closed: bool = False
    woke_at: float | None = None  # time.monotonic() when the engine last saw the machine wake
    _mcp: McpHub | None = field(default=None, repr=False)
    # `ask_analyst` calls per story (or per tool loop outside a story): two at most
    analyst_asks: dict[str, int] = field(default_factory=dict, repr=False)
    # Answered calls per story, by (role, agent, provider/model, tier), until a step takes its own:
    # what each task or round really ran on, for the house record (Founder, 20/10)
    step_calls: dict[str, dict[tuple[str, str, str, str], int]] = field(
        default_factory=dict, repr=False
    )
    # The model call in flight per story, for the panel only (never stored): agent, model, tier,
    # effort, tokens so far and when it began. A reloaded panel reads it with the overview.
    live_calls: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    live_tools: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)  # the same, tools
    # A conversation's finished calls (`conv:<id>`, the last 30), so its window shows every step
    # of a turn, not only the call still running
    live_done: dict[str, list[dict[str, Any]]] = field(default_factory=dict, repr=False)
    # The Product Owner's classification batch per sprint (ADR-0076 §1): its lock, the stories
    # sent and the answers, read by `node_intake`; kept here, so it lives as long as the engine
    classify_batches: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def mcp(self) -> McpHub:
        """The factory's MCP servers (web search for the Analyst); built on first use."""
        if self._mcp is None:
            self._mcp = McpHub(self.config, self.secrets)
        return self._mcp

    @mcp.setter
    def mcp(self, hub: McpHub) -> None:
        self._mcp = hub

    @property
    def config(self) -> LoompaConfig:
        return self.factory.config

    @property
    def slug(self) -> str:
        return self.factory.slug

    @property
    def root(self) -> Path:
        return self.factory.root

    # ---------------------------------------------------------------- factory
    @classmethod
    def build(
        cls,
        factory: Factory,
        *,
        router: ModelRouter | None = None,
        store: Store | None = None,
        memory: MemoryStore | None = None,
        dry_run: bool = False,
    ) -> EngineContext:
        store = store or Store(factory.paths.state_db)
        tracker = CostTracker(store, factory.config, factory.slug)
        secrets = Secrets.load(factory.root)
        install_log_redaction(secrets.values_for_redaction())
        if memory is None:
            embedder = get_embedder(
                factory.config.memory.embedding_model, prefer_local_hash=dry_run
            )
            memory = MemoryStore(
                factory.paths.memory_db, embedder, chunk_size=factory.config.memory.chunk_size
            )
        ctx = cls(
            factory=factory,
            store=store,
            memory=memory,
            router=router or ModelRouter(factory.config, tracker=tracker, secrets=secrets),
            tracker=tracker,
            worktrees=WorktreeManager(factory.root, factory.paths.worktrees),
            dry_run=dry_run,
            secrets=secrets,
            tracer=Tracer(factory.paths.traces),
        )
        ctx._redact_traces()
        ctx._export_traces()
        ctx._remember_rested()
        ctx.tracer.prune(factory.config.trace.retention_days)
        if not ctx.router.tracer.enabled:
            ctx.router.tracer = ctx.tracer
        if router is not None and router.tracker is None:
            router.tracker = tracker
        if ctx.router.on_call is None:
            ctx.router.on_call = ctx._on_llm_call
        if ctx.router.on_model_gone is None:
            ctx.router.on_model_gone = ctx._on_model_gone
        if ctx.router.on_event is None:
            ctx.router.on_event = ctx.emit
        if getattr(ctx.router, "on_live", "absent") is None:
            ctx.router.on_live = ctx._on_live
        if getattr(ctx.router, "on_billing", "absent") is None:
            ctx.router.on_billing = ctx._on_billing
        return ctx

    def reload_secrets(self) -> Secrets:
        """Re-read the secrets files and rebuild provider adapters (settings changed)."""
        self.secrets = Secrets.load(self.factory.root)
        install_log_redaction(self.secrets.values_for_redaction())
        self._redact_traces()
        self.router.reset_providers(self.secrets)
        if self._mcp is not None:
            self._mcp.secrets = self.secrets
        return self.secrets

    def _redact_traces(self) -> None:
        """The trace passes through the same redaction as the logs: this machine's keys, and
        anything shaped like one that a file or a tool result carried in."""
        values = self.secrets.values_for_redaction()
        self.tracer.set_redaction(lambda text: redact_secrets(text, values))
        if self.tracer.exporter is not None:
            self.tracer.exporter.redact = lambda text: redact_secrets(text, values)

    def _remember_rested(self) -> None:
        """A candidate rested for a role (it ran away there) stays rested across an engine
        restart: contas Sprint 2 restarted and the Product Owner went back to its runaway."""
        from datetime import UTC, datetime, timedelta

        from loompa.llm.upstreams import PROBATION_DAYS
        from loompa.store import now_iso

        # an upstream left out after a tool-call storm stays out longer (ADR-0036 §2), one that
        # loses the cache for days (cost analysis of November, C1): read back by type over the
        # longest exclusion, or a restart forgot every cache exclusion older than six hours
        # (SP-040: Cohere left out at 18:51, back after a restart at night, learned again)
        since = (datetime.now(UTC) - timedelta(hours=6)).isoformat()
        longest = (datetime.now(UTC) - timedelta(days=max(PROBATION_DAYS))).isoformat()
        rested = [
            e
            for e in self.store.events_between(self.slug, since, now_iso())
            if e["type"] in ("llm.rested", "llm.overcounted")
        ]
        rested += [
            e
            for e in self.store.events_of_type(self.slug, "llm.upstream_avoided", limit=500)
            if e["created_at"] >= longest
        ]
        rested.sort(key=lambda e: e["created_at"])
        if rested and hasattr(self.router, "remember_rested"):
            self.router.remember_rested(rested, now_iso())
        if hasattr(self.router, "rebuild_cache_board") and self.slug not in _BOARD_REBUILT:
            # the board is one per process: each factory's calls go back on it once
            _BOARD_REBUILT.add(self.slug)
            rows = self.store.usage_window(self.slug, longest, now_iso())
            avoided = [e for e in rested if e["type"] == "llm.upstream_avoided"]
            self.router.rebuild_cache_board(rows, avoided)

    def _export_traces(self) -> None:
        """The optional OTLP copy of the trace (`trace.otlp`, off by default). Without the
        `trace` extra it says so once in the log and the local trace goes on."""
        from loompa.trace_export import OtlpExporter, OtlpUnavailable

        values = self.secrets.values_for_redaction()
        try:
            self.tracer.exporter = OtlpExporter.from_config(
                self.config.trace.otlp,
                factory=self.slug,
                secrets=self.secrets,
                redact=lambda text: redact_secrets(text, values),
            )
        except OtlpUnavailable as exc:
            log.warning("trace.otlp.endpoint is set but the export is not installed: %s", exc)

    def _on_billing(self, provider: str, detail: str) -> None:
        from loompa.models_sync import ModelWatch

        try:
            ModelWatch(self).billing_refused(provider)
        except Exception:  # noqa: BLE001 - a notice must never break the call that is failing
            log.exception("could not report the missing credit of %s", provider)

    def _on_llm_call(self, role: str, agent: str, routed: Any) -> None:
        if routed.story_id:
            c = routed.candidate
            key = (role, agent, f"{c.provider}/{c.model}", routed.tier)
            calls = self.step_calls.setdefault(routed.story_id, {})
            calls[key] = calls.get(key, 0) + 1
        self._watch_aliases(role, agent, routed)
        self._credit_back(routed.candidate.provider)
        resp = routed.response
        self.emit(
            "llm.call",
            story_id=routed.story_id,
            agent=agent,
            role=role,
            model=routed.candidate.model,
            tier=routed.tier,
            **({"effort": routed.effort} if getattr(routed, "effort", "") else {}),
            cost_usd=routed.cost_usd,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
            cached_tokens=resp.cached_tokens,
            # why the answer ended: `length`/`max_tokens` is a cut (only the log said so before)
            finish_reason=resp.finish_reason,
            duration_ms=resp.duration_ms,
            span_id=routed.span_id,
            **({"cuts": routed.cuts} if routed.cuts else {}),
            **({"served_by": resp.served_by} if resp.served_by else {}),
        )

    def take_calls(
        self, story_id: str, *, role: str = "", agent: str = ""
    ) -> list[dict[str, Any]]:
        """The calls of `story_id` made by `role` (or an agent whose name starts with `agent`)
        since the last take, per model and tier; they are taken, so the next step starts at 0."""
        calls = self.step_calls.get(story_id) or {}
        out: dict[tuple[str, str], int] = {}
        for key in list(calls):
            r, a, model, tier = key
            if (role and r != role) or (agent and not a.startswith(agent)):
                continue
            out[(model, tier)] = out.get((model, tier), 0) + calls.pop(key)
        return [{"model": m, "tier": t, "calls": n} for (m, t), n in sorted(out.items())]

    def step_outcome(
        self, state: Any, step: str, role: str, ok: bool, calls: list[dict[str, Any]]
    ) -> None:
        """One judged step (a plan, a design round, a report) and the models that made it."""
        if calls:
            self.emit(
                "step.outcome", story_id=state.story_id, step=step, role=role, ok=ok, calls=calls
            )

    def _on_model_gone(self, candidate: Any, detail: str) -> None:
        from loompa.models_sync import ModelWatch

        try:
            ModelWatch(self).model_gone(candidate.provider, candidate.model)
        except Exception:  # noqa: BLE001 - a notice must never break the call that is failing
            log.exception("could not report a model the provider does not have")

    def _credit_back(self, provider: str) -> None:
        from loompa.models_sync import ModelWatch

        try:
            ModelWatch(self).billing_back(provider)
        except Exception:  # noqa: BLE001 - a notice must never cost the call that already answered
            log.exception("could not clear the missing credit of %s", provider)

    def _watch_aliases(self, role: str, agent: str, routed: Any) -> None:
        from loompa.models_sync import AliasWatch

        try:
            AliasWatch(self).observe(role, agent, routed)
        except Exception:  # noqa: BLE001 - a notice must never cost the call that already answered
            log.exception("could not check whether a model alias moved")

    # ----------------------------------------------------------------- events
    def _on_live(self, phase: str, *, story_id: str, agent: str, **payload: Any) -> None:
        """The call in flight (`ModelRouter.on_live`): kept in `live_calls` and told to the panel
        as `llm.live`, never written to the store (one every 2 s while a call streams)."""
        if phase == "end":
            if (self.live_calls.get(story_id) or {}).get("agent") == agent:
                call = self.live_calls.pop(story_id, None)
                if call and story_id.startswith("conv:"):
                    done = self.live_done.setdefault(story_id, [])
                    done.append({**call, "ended": now_iso()})
                    del done[:-30]
        else:
            now = now_iso()
            was = self.live_calls.get(story_id) or {}
            same = phase == "tokens" and was.get("agent") == agent
            since = was.get("since") if same else now
            # the whole stream of the call so far, for a backstage opened in the middle of it
            text = [list(x) for x in was.get("text") or []] if same else []
            for kind, piece in payload.get("news") or []:
                if text and text[-1][0] == kind:
                    text[-1][1] += piece
                else:
                    text.append([kind, piece])
            self.live_calls[story_id] = {
                "text": text,
                "agent": agent,
                "model": payload.get("model", ""),
                "tier": payload.get("tier", ""),
                "effort": payload.get("effort", ""),
                "tokens": int(payload.get("tokens") or 0),
                "since": since,
                "mode": payload.get("mode", ""),
                "tool": payload.get("tool", ""),
                "path": payload.get("path", ""),
            }
        self.broadcast("llm.live", story_id=story_id, agent=agent, phase=phase, **payload)

    def tool_live(
        self, phase: str, *, story_id: str | None, agent: str, tool: str, **facts: Any
    ) -> None:
        """A tool running for a story (`start` / `end`), for the panel only: "rodando os testes
        há 40 s" instead of silence between two model calls. Never stored."""
        if not story_id:
            return
        import time

        entry = self.live_tools.get(story_id) or {}
        if phase == "output":
            # the terminal's output as it runs: kept (its last 60k characters) for a backstage
            # opened in the middle, and sent at most once a second
            if not entry:
                return
            text = str(facts.get("text") or "")
            entry["output"] = (entry.get("output", "") + text)[-60_000:]
            entry["pending"] = entry.get("pending", "") + text
            if time.monotonic() - entry.get("sent", 0.0) < 1.0:
                return
            facts = {"text": entry.pop("pending")}
            entry["sent"] = time.monotonic()
        elif phase == "start":
            self.live_tools[story_id] = {"agent": agent, "tool": tool, "since": now_iso(), **facts}
        elif entry.get("tool") == tool:
            if entry.get("pending"):
                self.broadcast(
                    "tool.live", story_id=story_id, agent=agent, phase="output", tool=tool,
                    text=entry.pop("pending"),
                )
            self.live_tools.pop(story_id, None)
        self.broadcast("tool.live", story_id=story_id, agent=agent, phase=phase, tool=tool, **facts)

    def broadcast(
        self, type_: str, *, story_id: str | None = None, agent: str = "", **payload: Any
    ) -> None:
        """An event for the panel's listeners only: not stored, no id."""
        event = {
            "id": None,
            "factory": self.slug,
            "type": type_,
            "story_id": story_id,
            "agent": agent,
            "payload": payload,
        }
        for listener in list(self.listeners):
            try:
                listener(event)
            except Exception:  # noqa: BLE001
                log.exception("listener failed")

    def emit(
        self, type_: str, *, story_id: str | None = None, agent: str = "", **payload: Any
    ) -> None:
        event_id = self.store.emit(self.slug, type_, story_id=story_id, agent=agent, **payload)
        event = {
            "id": event_id,
            "factory": self.slug,
            "type": type_,
            "story_id": story_id,
            "agent": agent,
            "payload": payload,
        }
        for listener in list(self.listeners):
            try:
                listener(event)
            except Exception:  # noqa: BLE001
                log.exception("listener failed")

    def agent_state(
        self,
        name: str,
        role: str,
        state: str,
        *,
        story_id: str | None = None,
        model: str = "",
        detail: str = "",
    ) -> None:
        self.store.set_agent(name, role, state, story_id=story_id, model=model, detail=detail)
        self.emit(
            "agent.state",
            story_id=story_id,
            agent=name,
            role=role,
            state=state,
            model=model,
            detail=detail,
        )

    def inbox(self, msg: FounderMessage) -> FounderMessage:
        if msg.story_id and msg.kind.value in ("blocked", "decision", "delivery"):
            from loompa.dependencies import note_dependents

            note_dependents(self.store, self.slug, msg)  # one answer may unblock several
        violations = msg.executive_audit()
        if violations:  # never let technical noise through, even from an LLM rewrite
            from loompa.comms import sanitize_for_founder

            msg.context = sanitize_for_founder(msg.context, max_chars=msg.context_room())
            msg.impact = sanitize_for_founder(msg.impact)
            msg.title = sanitize_for_founder(msg.title, max_chars=160)
            for d in msg.decisions:
                d.title = sanitize_for_founder(d.title, max_chars=160)
                d.context = sanitize_for_founder(d.context)
            # the options too: "versão guardada no branch" reached the founder (plan 8.6.7)
            for q in msg.questions:
                q.text = sanitize_for_founder(q.text, max_chars=300)
                q.why = sanitize_for_founder(q.why, max_chars=300)
            for o in [
                *msg.options,
                *(o for d in msg.decisions for o in d.options),
                *(o for q in msg.questions for o in q.options),
            ]:
                o.label = sanitize_for_founder(o.label, max_chars=160)
                o.description = sanitize_for_founder(o.description, max_chars=400)
        msg.tidy_title()  # a title set after the message was built is kept short too
        # then "SF-031 pronta para revisão": the id the inbox links to the story, after the cut,
        # so a title that fit is never pushed into the body by the id
        msg.name_story()
        msg.factory = self.slug
        if msg.story_id and not msg.sprint_id:
            # a note about a story of the running sprint carries the sprint: the inbox shows it
            # in the header, the same way on every note (Founder, 25/10)
            try:
                from loompa.sprints import SprintBoard

                sprint = SprintBoard(self.store, self.slug).running()
                if sprint and msg.story_id in sprint.story_ids:
                    msg.sprint_id = sprint.id
            except Exception:  # noqa: BLE001 - a note is never held back for its label
                pass
        self.store.put_message(msg)
        self.emit(
            "inbox.new",
            story_id=msg.story_id,
            agent=msg.sender,
            message_id=msg.id,
            kind=msg.kind.value,
            title=msg.title,
        )
        return msg

    # ------------------------------------------------------------------- misc
    def aci_for(
        self,
        root: Path,
        allowed_paths: list[str] | None = None,
        *,
        diff_base: str | None = None,
        story: str | None = None,
    ) -> ACI:
        """`story`: its spec, plan and checklist can be read, not changed, under
        `aci.tools.STORY_DOCS` (they live with the factory, outside the worktree)."""
        q = self.config.quality
        aci = ACI(
            root,
            test_command=q.test_command,
            lint_command=q.lint_command,
            typecheck_command=q.typecheck_command,
            format_command=q.format_command,
            allowed_paths=allowed_paths,
            diff_base=diff_base,
        )
        if story:
            from loompa.aci.tools import STORY_DOCS
            from loompa.speckit import story_dir

            paths = story_dir(self.factory.root, story)
            aci.story_docs = {
                f"{STORY_DOCS}{doc.name}": doc
                for doc in (paths.spec, paths.plan, paths.tasks)
                if doc.is_file()
            }
        return aci

    def index_memory(self) -> dict[str, int]:
        """(Re)index constitution, ADRs, learnings, specs and docs into organizational memory."""
        p = self.factory.paths
        n = 0
        n += self.memory.index_file(p.constitution, kind="constitution", doc_id="constitution.md")
        # the register is not precedent (plan 20.15): the lessons notebook is indexed per lesson
        n += self.memory.index_directory(p.decisions, kind="adr", relative_to=p.loompa)
        # the product decisions (ADR-0080) are their own kind, found when the question is "why"
        n += self.memory.index_directory(
            p.decisions / "produto", kind="decision", relative_to=p.loompa
        )
        n += self.memory.index_directory(p.specs, kind="spec", relative_to=p.loompa)
        for doc in COMPANY_DOCS:  # the founder's documents, by their own kind (13.2)
            text = company_text(p.loompa, doc.kind)
            if text:
                n += self.memory.upsert_document(
                    f"company/{doc.file}", text, kind=doc.kind, title=doc.file
                )
            else:
                self.memory.delete_document(f"company/{doc.file}")
        # client contracts (13.5): searchable only by the roles whose profile reads `contract`
        for pattern in ("*.md", "*.txt"):
            for f in sorted((p.company / "contracts").glob(pattern)):
                n += self.memory.index_file(f, kind="contract", doc_id=str(f.relative_to(p.loompa)))
        # what was decided and delivered (13.3): sprint reports and the founder's answers
        n += self.memory.index_directory(p.reports, kind="report", relative_to=p.loompa)
        for doc_id, kind, title, text in answered_documents(
            self.store.list_messages(self.slug, limit=5000)
        ):
            n += self.memory.upsert_document(doc_id, text, kind=kind, title=title)
        # growth pieces (plan 17, ADR-0042)
        growth_folder = p.loompa / "design" / "growth"
        if growth_folder.is_dir():
            for g_dir in sorted(growth_folder.glob("G-*")):
                if g_dir.is_dir():
                    for gf in sorted(g_dir.glob("*.md")):
                        n += self.memory.index_file(
                            gf, kind="growth", doc_id=f"growth/{g_dir.name}/{gf.name}"
                        )
        # design visual base and approved screens (plan 15, ADR-0039)
        design_folder = p.loompa / "design"
        if design_folder.is_dir():
            tokens = design_folder / "tokens.json"
            if tokens.is_file():
                n += self.memory.index_file(tokens, kind="design", doc_id="design/tokens.json")
            for story_dir in sorted(design_folder.glob("S-*")):
                approved_dir = story_dir / "approved"
                if approved_dir.is_dir():
                    from loompa.design import approved_html

                    html = approved_html(self.root, story_dir.name)
                    if html:
                        n += self.memory.upsert_document(
                            f"design/{story_dir.name}/approved.md",
                            html,
                            kind="design",
                            title=f"Design {story_dir.name} (telas aprovadas)",
                        )
        for name in ("docs", "doc", "adr", "adrs"):
            n += self.memory.index_directory(self.root / name, kind="doc", relative_to=self.root)
        for name in ("README.md", "CONTRIBUTING.md", "ARCHITECTURE.md"):
            n += self.memory.index_file(self.root / name, kind="doc", doc_id=name)
        return {"chunks": n, **self.memory.stats()}

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.tracer.close()  # what the OTLP export still holds
        rt = getattr(self, "_graph_runtime", None)
        if rt is not None:
            import asyncio

            try:
                asyncio.get_running_loop()
            except RuntimeError:
                asyncio.run(rt.close())
            self._graph_runtime = None  # type: ignore[attr-defined]
        self.store.close()
        self.memory.close()

    async def aclose(self) -> None:
        if self.closed:
            return
        self.closed = True
        rt = getattr(self, "_graph_runtime", None)
        if rt is not None:
            await rt.close()
            self._graph_runtime = None  # type: ignore[attr-defined]
        self.store.close()
        self.memory.close()
