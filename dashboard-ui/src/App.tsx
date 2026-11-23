import type { SettingsTab } from "./types";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, BackendOfflineError } from "./api";
import { useSocket } from "./useSocket";
import type { ConversationKind, FactoryRef, LoompaEvent, Message, Overview, QuickStoryResult, StoryActivity } from "./types";
import Header from "./components/Header";
import Office from "./components/Office";
import Inbox from "./components/Inbox";
import Kanban from "./components/Kanban";
import ChatModal from "./components/ChatModal";
import AgentDrawer from "./components/AgentDrawer";
import StoryDrawer from "./components/StoryDrawer";
import NewFactoryModal from "./components/NewFactoryModal";
import EventTicker from "./components/EventTicker";
import WonkaBar, { useWonka } from "./components/WonkaBar";
import ClosingBar from "./components/ClosingBar";
import SettingsModal from "./components/SettingsModal";
import FinanceModal from "./components/FinanceModal";
import DeliveriesModal, { type DeliveriesAt } from "./components/DeliveriesModal";
import FactoryModal from "./components/FactoryModal";
import DesignModal from "./components/DesignModal";
import GrowthModal from "./components/GrowthModal";
import PublishModal from "./components/PublishModal";
import VaultModal from "./components/VaultModal";
import PhoenixModal from "./components/PhoenixModal";
import { Icon } from "./components/Icon";
import { PanelStrip, usePanels, WindowButton } from "./components/Panels";

export default function App() {
  const [factories, setFactories] = useState<FactoryRef[]>([]);
  const [slug, setSlug] = useState<string | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [events, setEvents] = useState<LoompaEvent[]>([]);
  const [ready, setReady] = useState<{ id: string; kind?: ConversationKind; failed: boolean; proposal?: boolean } | null>(null);
  const [chat, setChat] = useState<{ kind: ConversationKind; resumeId?: string; text?: string; epicId?: string } | null>(null);
  const chatRef = useRef(chat);
  useEffect(() => { chatRef.current = chat; }, [chat]);
  const [newFactoryOpen, setNewFactoryOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState<false | SettingsTab>(false);
  const [financeOpen, setFinanceOpen] = useState(false);
  const [factoryOpen, setFactoryOpen] = useState(false); // the factory's self-diagnosis (8.4)
  const [design, setDesign] = useState<{ story?: string | null } | null>(null); // the design gate (ADR-0039)
  const [growthOpen, setGrowthOpen] = useState(false); // marketing drafts (plan 17)
  const [publishOpen, setPublishOpen] = useState(false); // staging, production, upkeep (plan 18)
  const [vaultOpen, setVaultOpen] = useState(false); // documents vault (ADR-0050)
  const [phoenixOpen, setPhoenixOpen] = useState(false); // trace viewer (ADR-0023)
  // Entregas (28/10): open, on which tab and item (none = the current sprint, epic or phase)
  const [deliveries, setDeliveries] = useState<DeliveriesAt | null>(null);
  const setSprintsAt = (id: string) => setDeliveries({ tab: "sprints", id: id || null });
  const [agentName, setAgentName] = useState<string | null>(null);
  const [storyId, setStoryId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  // a request that never got an answer means the backend is gone; anything else is shown as-is
  const fail = (e: unknown) => {
    if (e instanceof BackendOfflineError) setOffline(true);
    else setError(String(e));
  };
  // live activity per story, advanced by events between overview refreshes (Fase 8.5)
  const [live, setLive] = useState<Record<string, StoryActivity>>({});
  const [now, setNow] = useState(() => Date.now());
  const overviewRef = useRef<Overview | null>(null);
  overviewRef.current = overview;

  const loadFactories = useCallback(async () => {
    try {
      const r = await api.factories();
      setFactories(r.factories);
      setSlug((s) => s ?? r.active ?? r.factories[0]?.slug ?? null);
    } catch (e) { fail(e); }
  }, []);

  const refresh = useCallback(async () => {
    if (!slug) return;
    try { setOverview(await api.overview(slug)); setError(null); setOffline(false); } catch (e) { fail(e); }
  }, [slug]);

  useEffect(() => { loadFactories(); }, [loadFactories]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => { const t = setInterval(refresh, 15000); return () => clearInterval(t); }, [refresh]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 5000); return () => clearInterval(t); }, []);
  useEffect(() => { setLive({}); }, [slug]);

  const onEvent = useCallback((e: LoompaEvent) => {
    // the call in flight speaks every 2 s: it moves the card, never the event ticker
    if (e.type !== "llm.live" && e.type !== "tool.live") setEvents((prev) => [...prev.slice(-199), e]);
    const sid = e.story_id;
    if (sid && e.type !== "scheduler.dispatch") {
      setLive((prev) => ({ ...prev, [sid]: advance(prev[sid] ?? snapshot(overviewRef.current, sid), e) }));
      setNow(Date.now());
    }
    if ((e.type === "meeting.proposal_ready" || e.type === "conversation.ready") && e.payload?.conversation_id) {
      const id = String(e.payload.conversation_id);
      const kind = (e.payload.kind as ConversationKind) ?? "meeting";
      // already open in front of the founder: no bar over it
      const open = chatRef.current;
      if (!(open && (open.resumeId === id || (!open.resumeId && open.kind === kind)))) {
        setReady({ id, kind, failed: !!e.payload.failed, proposal: e.payload.proposal !== false });
      }
    }
    if (["meeting.proposal_ready", "conversation.ready", "story.stage", "story.created", "inbox.new", "inbox.answered", "inbox.reviewed", "inbox.instruction", "inbox.instructed", "agent.state", "llm.call", "story.merged", "engine.started", "engine.stopped", "engine.pausing", "engine.paused", "engine.resumed", "story.paused", "scheduler.dispatch", "kaizen.learning", "story.promoted", "scheduler.paused", "settings.updated", "sprint.started", "sprint.done", "sprint.closing", "sprint.report", "finding.decided", "inbox.decided", "conversation.opened", "conversation.turn", "conversation.committed", "conversation.discarded", "backlog.status", "backlog.priority", "backlog.pinned", "backlog.reranked", "sprint.proposed", "sprint.planned", "sprint.adjusted", "sprint.cancelled", "meeting.mode", "story.withdrawn", "story.restarted", "story.stalled"].includes(e.type)) {
      refresh();
    }
    // a call starting or ending: who is at work changes in the office (the overview's `calling`)
    if (e.type === "llm.live" && (e.payload?.phase === "start" || e.payload?.phase === "end")) refresh();
  }, [refresh]);
  const connected = useSocket(slug, onEvent);
  const panels = usePanels();
  // every card by id, for the story drawer to tell which dependencies are already released
  const wonka = useWonka(slug);
  const storiesById = useMemo(() => new Map((overview?.columns ?? []).flatMap((c) => c.stories).map((s) => [s.id, s] as const)), [overview]);

  const switchFactory = async (s: string) => { setSlug(s); await api.activate(s).catch(() => {}); };
  const engineAction = async (action: "start" | "pause" | "stop") => {
    if (!slug) return;
    await api.engine(slug, action);
    refresh();
  };
  const reply = async (m: Message, option_key: string | null, text: string | null, decisions: Record<string, string> = {}, answers: Record<string, string> = {}) => {
    if (!slug) return;
    // a note answered elsewhere meanwhile (another tab, the CLI) comes back 409: the refresh shows it closed
    try { await api.reply(slug, m.id, { option_key, text, decisions, answers }); } catch (e) { if (!String(e).startsWith("409")) fail(e); }
    refresh();
  };
  // the quick story: the Product Owner files it, or opens a review chat explaining why not
  const createStory = async (title: string): Promise<QuickStoryResult | null> => {
    if (!slug) return null;
    try {
      const r = await api.createStory(slug, title, "");
      if (r.status === "refused" && r.conversation) setChat({ kind: "review", resumeId: r.conversation.id });
      setError(null);
      return r;
    } catch (e) { fail(e); return null; } finally { refresh(); }
  };

  // A conversation opened by any way (the bar on top, the meeting icon, the note's button): the
  // bar announcing it goes away, and its notes in the inbox are read (Founder, 08/11)
  useEffect(() => {
    if (!chat || !slug) return;
    const open = (overview?.conversations ?? []).find((c) => c.kind === chat.kind && c.status === "open");
    const id = chat.resumeId ?? open?.id ?? (ready && ready.kind === chat.kind ? ready.id : undefined);
    if (ready && (ready.id === id || (!chat.resumeId && ready.kind === chat.kind))) setReady(null);
    const ids = (overview?.inbox ?? [])
      .filter((m) => m.conversation_id && (m.conversation_id === id || m.conversation_id === ready?.id) && !m.read_at)
      .map((m) => m.id);
    if (ids.length) api.markRead(slug, ids).then(refresh).catch(() => undefined);
    // only when a conversation opens: the overview refreshing meanwhile does not count
  }, [chat, slug]);

  const resumeConversation = useCallback((id: string) => {
    const found = overview?.conversations.find((c) => c.id === id);
    const kind = found?.kind ?? "meeting";
    setChat({ kind, resumeId: id });
  }, [overview]);


  return (
    <div className="flex h-screen flex-col">
      {offline && (
        <div role="alert" className="flex items-center justify-center gap-2 bg-red-900/60 px-4 py-2 text-center text-sm text-red-100">
          <Icon name="radio" className="h-4 w-4 shrink-0" />
          <span>Sem conexão com o terminal. Tentando reconectar…</span>
        </div>
      )}
      <Header
        factories={factories} slug={slug} overview={overview} connected={connected}
        onSwitch={switchFactory} onNewFactory={() => setNewFactoryOpen(true)} onEngine={engineAction} onSettings={() => setSettingsOpen("providers")} onFinance={() => setFinanceOpen(true)} onSprints={() => setDeliveries({ tab: "sprints" })} onFactory={() => setFactoryOpen(true)} onDesign={() => setDesign({})} onDocuments={() => setVaultOpen(true)} onPhoenix={() => setPhoenixOpen(true)} onGrowth={overview?.factory.kind === "commercial" ? () => setGrowthOpen(true) : undefined} onPublish={() => setPublishOpen(true)}
        designPending={(overview?.inbox ?? []).filter((m) => m.status === "pending" && ((m.screens?.length ?? 0) > 0 || (m.questions?.length ?? 0) > 0)).length}
      />
      <ClosingBar closing={overview?.factory.closing} />
      <WonkaBar slug={slug} act={wonka} live={live} onOpenStory={setStoryId} />
      {ready && (
        <div className="flex items-center gap-3 bg-sky-900/60 px-4 py-2 text-sm text-sky-100">
          <span>
            {ready.kind === "brainstorm"
              ? (ready.failed ? "O Gerente de Produto não conseguiu concluir a reflexão do brainstorm." : "O brainstorm está pronto para conferir ideias e pareceres.")
              : (ready.failed ? "O Product Owner não conseguiu montar a sugestão do próximo sprint." : ready.proposal === false ? "O Product Owner respondeu na reunião." : "A sugestão do Product Owner para o próximo sprint está pronta.")}
          </span>
          <button className="btn-primary px-2 py-0.5 text-xs" onClick={() => { resumeConversation(ready.id); setReady(null); }}>
            {ready.kind === "brainstorm" ? <><Icon name="lightbulb" /> Abrir o brainstorm</> : <><Icon name="calendar" /> Abrir a reunião</>}
          </button>
          <button className="ml-auto text-xs text-sky-300 hover:text-white" onClick={() => setReady(null)}><Icon name="x" /></button>
        </div>
      )}
      {error && <div className="bg-red-900/60 px-4 py-2 text-sm text-red-100">{error}</div>}
      <main className="panels grid flex-1 grid-cols-1 gap-3 overflow-hidden p-3" style={panels.style}>
        <section ref={panels.refs.office} data-fold={panels.fold("office") ?? undefined} className="panel card relative flex min-h-[320px] flex-col overflow-hidden lg:min-h-0">
          <div className="flex items-center gap-2 border-b border-line px-3 py-2">
            <WindowButton on={panels.max === "office"} label="o Escritório" onClick={() => panels.toggle("office")} />
            <h2 className="flex items-center gap-1.5 whitespace-nowrap text-sm font-semibold"><Icon name="building" className="h-4 w-4 text-slate-400" />Escritório</h2>
          </div>
          <Office
            input={overview ? {
              factory: overview.factory.slug, inFlight: (overview.factory.in_flight ?? []).map((f) => f.story), agents: overview.agents, columns: overview.columns, inbox: overview.inbox,
              engineState: overview.factory.engine_state, engine: overview.factory.engine,
              exhausted: overview.finance.exhausted, wonka, sprint: overview.sprint?.id ?? null,
            } : null}
            live={live}
            onSelect={setAgentName}
          />
          <PanelStrip active={panels.fold("office") === "strip"} icon="building" title="Escritório" label="o Escritório" onClick={() => panels.toggle("office")} />
        </section>
        <section ref={panels.refs.inbox} data-fold={panels.fold("inbox") ?? undefined} className="panel card relative flex min-h-[320px] flex-col overflow-hidden lg:min-h-0">
          <Inbox windowButton={<WindowButton on={panels.max === "inbox"} label="a Caixa de Entrada" onClick={() => panels.toggle("inbox")} />} messages={overview?.inbox ?? []} onReply={reply} onArchive={async (m) => { if (slug) { await api.archive(slug, m.id); refresh(); } }} onOpenStory={setStoryId} onOpenSprint={setSprintsAt} onOpenMeeting={resumeConversation} onOpenSettings={setSettingsOpen} />
          <PanelStrip active={panels.fold("inbox") === "strip"} icon="inbox" title="Caixa de Entrada" label="a Caixa de Entrada" onClick={() => panels.toggle("inbox")} />
        </section>
        <section ref={panels.refs.kanban} data-fold={panels.fold("kanban") ?? undefined} className="panel card flex min-h-[260px] flex-col overflow-hidden lg:col-span-2 lg:min-h-0">
          <Kanban
            windowButton={<WindowButton on={panels.max === "kanban"} label="o Kanban" onClick={() => panels.toggle("kanban")} />}
            onOpenSprint={setSprintsAt}
            columns={overview?.columns ?? []} slots={overview?.factory.slots ?? 0} busy={(overview?.factory.in_flight ?? []).length} inFlight={(overview?.factory.in_flight ?? []).map((f) => f.story)} agents={overview?.factory.engine ? overview.agents : []} sprint={overview?.sprint ?? null} nextSprint={overview?.next_sprint ?? null} conversations={overview?.conversations ?? []} live={live} now={now} storyCap={overview?.finance.story_cap_usd ?? 0} engine={overview?.factory.engine_state ? overview.factory.engine_state === "running" : !!overview?.factory.engine}
            pausing={overview?.factory.engine_state === "pausing" ? (overview.factory.in_flight ?? []).map((f) => f.story) : []}
            kickoff={!!overview?.factory.kickoff} readiness={overview?.factory.readiness ?? []} wonkaStories={(wonka?.running ?? []).map((r) => r.story_id)}
            epics={overview?.epics ?? {}} runningEpics={overview?.epics_running ?? []} phase={overview?.phase ?? null} onProduct={(tab, id) => setDeliveries({ tab, id })}
            onChat={(kind, resumeId, text) => setChat({ kind, resumeId, text })} onOpen={setStoryId}
            onCreate={createStory}
            onReorder={async (ids, dragged) => { if (slug) { try { await api.reorderBacklog(slug, ids, dragged); } catch (e) { fail(e); } refresh(); } }}
            onUnpin={async (id) => { if (slug) { try { await api.unpin(slug, id); } catch (e) { fail(e); } refresh(); } }}
          />
        </section>
      </main>
      <EventTicker events={events} agents={overview?.agents ?? []} factory={overview?.factory.name ?? ""} />
      {chat && slug && <ChatModal key={chat.resumeId ?? chat.kind} slug={slug} kind={chat.kind} resumeId={chat.resumeId} initialText={chat.text} epicId={chat.epicId} kickoff={!!overview?.factory.kickoff} commercial={overview?.factory.kind === "commercial"} onBrainstorm={(text) => setChat({ kind: "brainstorm", text })} onClose={() => { setChat(null); refresh(); }} />}
      {financeOpen && slug && <FinanceModal slug={slug} onClose={() => setFinanceOpen(false)} />}
      {factoryOpen && slug && <FactoryModal slug={slug} onClose={() => setFactoryOpen(false)} onOpenSprint={(id) => { setFactoryOpen(false); setSprintsAt(id); }} onOpenStory={setStoryId} />}
      {growthOpen && slug && <GrowthModal slug={slug} onClose={() => { setGrowthOpen(false); refresh(); }} />}
      {publishOpen && slug && <PublishModal slug={slug} onClose={() => { setPublishOpen(false); refresh(); }} />}
      {phoenixOpen && slug && <PhoenixModal slug={slug} onClose={() => setPhoenixOpen(false)} />}
      {vaultOpen && slug && (
        <VaultModal
          slug={slug}
          onClose={() => setVaultOpen(false)}
          onOpenChat={(text) => {
            setVaultOpen(false);
            setChat({ kind: "docs", text });
          }}
          onOpenConversation={(id) => {
            setVaultOpen(false);
            setChat({ kind: "docs", resumeId: id });
          }}
        />
      )}
      {design && slug && <DesignModal slug={slug} story={design.story} onReply={reply} onOpenStory={setStoryId} onClose={() => { setDesign(null); refresh(); }} />}
      {deliveries && slug && <DeliveriesModal slug={slug} at={deliveries} phases={overview?.factory.kind === "commercial"} onClose={() => { setDeliveries(null); refresh(); }} onOpenStory={setStoryId} onBrainstorm={(text, epicId) => { setDeliveries(null); setChat({ kind: "brainstorm", text, epicId }); }} />}
      {settingsOpen && slug && <SettingsModal slug={slug} initialTab={settingsOpen} onClose={() => { setSettingsOpen(false); refresh(); }} />}
      {newFactoryOpen && <NewFactoryModal onClose={async (created) => { setNewFactoryOpen(false); await loadFactories(); if (created) setSlug(created); }} />}
      {agentName && slug && <AgentDrawer slug={slug} name={agentName} onClose={() => setAgentName(null)} onOpenStory={setStoryId} />}
      {storyId && slug && <StoryDrawer slug={slug} id={storyId} stories={storiesById} live={live[storyId] ?? null} onOpenStory={setStoryId} onClose={() => setStoryId(null)} onOpenSprint={(id) => { setStoryId(null); setSprintsAt(id); }} onOpenDesign={(id) => { setStoryId(null); setDesign({ story: id }); }} />}
    </div>
  );
}

function snapshot(ov: Overview | null, sid: string): StoryActivity | undefined {
  for (const c of ov?.columns ?? []) {
    const s = c.stories.find((x) => x.id === sid);
    if (s) return s.activity ?? undefined;
  }
  return undefined;
}

/** The stream's new pieces added to what the call wrote so far, merging a piece of the same kind. */
function appendNews(have: [string, string][], news: unknown): [string, string][] {
  if (!Array.isArray(news) || news.length === 0) return have;
  const out = have.map((x) => [x[0], x[1]] as [string, string]);
  for (const n of news) {
    if (!Array.isArray(n)) continue;
    const [kind, text] = [String(n[0]), String(n[1] ?? "")];
    if (out.length && out[out.length - 1][0] === kind) out[out.length - 1][1] += text;
    else out.push([kind, text]);
  }
  return out;
}

/** One event moves a story's live line: a new task resets the count, a tool call adds one. */
function advance(base: StoryActivity | undefined, e: LoompaEvent): StoryActivity {
  const p = e.payload ?? {};
  if (e.type === "story.stalled") return { ...(base ?? { last_event: e.type, last_agent: "", last_at: new Date().toISOString() }), stalled: true };
  const next: StoryActivity = { ...(base ?? {}), last_event: e.type, last_agent: e.agent ?? "", last_at: new Date().toISOString(), stalled: false };
  if (e.type === "worker.task_started") {
    Object.assign(next, { task: Number(p.task), task_text: String(p.text ?? ""), origin: String(p.origin ?? ""), calls: 0, rounds: 0, last_tool: null, last_target: null, task_since: next.last_at });
  } else if (e.type === "worker.pass") {
    // a new pass of the task numbers its rounds from 1, as the trace does
    Object.assign(next, { rounds: 0, pass_label: String(p.label ?? "") });
  } else if (e.type === "worker.task_finished") {
    Object.assign(next, { task: null, task_text: null, calls: null, rounds: 0, last_tool: null, last_target: null, task_since: null });
  } else if (e.type === "story.stage") {
    // a node ended: the next step's model calls count from zero (a task resets on its own)
    if (!next.task) next.rounds = 0;
    // the engine repeats the stage after every node: only a new one restarts the clock
    if (p.stage && p.stage !== next.stage) Object.assign(next, { stage: String(p.stage), stage_since: next.last_at });
  } else if (e.type === "llm.live") {
    // the call in flight (never stored): who, on which model, tier and effort, and its tokens
    if (p.phase === "end") {
      Object.assign(next, { live: false, thinking: null, call_since: null, live_mode: null, live_tool: null, live_path: null, live_tail: null, live_text: null });
    } else {
      const fresh = p.phase === "start" || !next.live;
      Object.assign(next, {
        live: true, thinking: Number(p.tokens ?? 0), call_since: fresh ? next.last_at : next.call_since,
        model: String(p.model ?? "").replace(/^openrouter\//, ""), model_agent: e.agent ?? "",
        tier: p.tier ? String(p.tier) : next.tier, effort: String(p.effort ?? ""),
        live_mode: p.mode ? String(p.mode) : fresh ? null : next.live_mode,
        live_tool: p.tool ? String(p.tool) : null, live_path: p.path ? String(p.path) : null,
        live_tail: p.tail != null ? String(p.tail) : fresh ? null : next.live_tail,
        // the whole stream of this call, piece by piece as it arrives (the backstage scrolls it)
        live_text: appendNews(fresh ? [] : next.live_text ?? [], p.news),
        tool_running: null,
      });
    }
    return next;
  } else if (e.type === "tool.live") {
    // a tool executing between two model calls (never stored): "rodando os testes · 40 s"
    if (p.phase === "output") {
      // the terminal's output as it runs (27/10): appended, its last 60k characters kept
      if (next.tool_running) next.tool_running = { ...next.tool_running, output: ((next.tool_running.output ?? "") + String(p.text ?? "")).slice(-60_000) };
      return next;
    }
    next.tool_running = p.phase === "start"
      ? { tool: String(p.tool ?? ""), path: p.path ? String(p.path) : undefined, query: p.query ? String(p.query) : undefined, since: next.last_at }
      : null;
    return next;
  } else if (e.type === "agent.state") {
    // the Loompa's own words for what it is doing; it goes quiet when the agent stops
    next.detail = ["WORKING", "TESTING"].includes(String(p.state)) ? String(p.detail ?? "") || null : null;
  } else if (e.type === "tool.call") {
    Object.assign(next, { calls: (next.calls ?? 0) + 1, last_tool: String(p.tool ?? ""), last_target: String(p.path ?? p.query ?? "") || null });
  }
  if ((e.type === "llm.call" || e.type === "llm.progress") && p.model) {
    // a streaming call is the current one: the card follows whoever makes it (SP-016)
    if ((e.agent ?? "") !== (next.model_agent ?? "")) next.tier = null;
    Object.assign(next, { model: String(p.model), model_agent: e.agent ?? "" });
  }
  if (e.type === "llm.call") {
    if (p.tier) next.tier = String(p.tier);
    next.effort = String(p.effort ?? "");
    next.rounds = (next.rounds ?? 0) + 1;
    Object.assign(next, { live: false, thinking: null, call_since: null });
  }
  // the 30 s heartbeat of a stream only fills in when the live counter is not there
  if (e.type === "llm.progress" && !next.live) next.thinking = Number(p.tokens ?? 0);
  return next;
}
