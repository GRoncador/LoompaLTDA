import { useEffect, useRef, useState, type ReactNode } from "react";
import LoompaSprite from "./LoompaSprite";
import type { Agent, Column, ConversationKind, ConversationSummary, QuickStoryResult, ReadinessItem, SprintSummary, StoryActivity, StoryCard } from "../types";
import { Icon, type IconName } from "./Icon";
import { MarkerBadge } from "./MarkerBadge";
import { loompaName } from "../names";
import { kindOfCard } from "../kinds";
import { pct, shortPlan, splitTip } from "../costSplit";
import { PASS_NAME, busyNow, currentRound, hm, loopsTip, nowState } from "../live";

// One colour story for the whole panel (Founder, 08/11): blue plans, purple builds, amber asks the
// founder, green is delivered; the creative work (design, UX, art, later marketing) is pink. The
// office's post-its, the card's phase tags and its life bar follow the same families.
const TONE_BAR: Record<string, string> = {
  BACKLOG: "bg-slate-600", TODO: "bg-slate-400", SPEC: "bg-blue-500", DEV: "bg-violet-500", TEST: "bg-violet-500", AWAITING_FOUNDER: "bg-amber-500", DONE: "bg-emerald-500",
};

// a dependency releases the card for work once it is delivered, or once the Inspector passed its
// tests and it waits only for the merge (the same condition the gate calls "unmerged")
const TEST_PASSED_STAGES = new Set(["TEST", "REVIEW", "AWAITING_FOUNDER", "DONE"]);
export function released(d: StoryCard | undefined): boolean {
  if (!d) return false;
  if (d.stage === "DONE") return true;
  return TEST_PASSED_STAGES.has(d.stage) && (d.qa_verdict === "PASS" || d.qa_verdict === "CONCERNS");
}

const KIND_LABEL: Record<string, string> = {
  code: "código",
  feature: "código",
  bugfix: "correção",
  research: "pesquisa",
  debt: "débito técnico",
  infra: "infraestrutura",
  design: "design / UX",
  security: "segurança",
  docs: "documentação",
  upkeep: "manutenção",
};

export default function Kanban({ onOpenSprint, columns, slots = 0, busy = 0, agents = [], sprint, nextSprint, conversations, live, now, storyCap = 0, engine = false, pausing = [], kickoff = false, readiness = [], wonkaStories = [], epics = {}, runningEpics = [], phase = null, onProduct, onChat, onOpen, onCreate, onReorder, onUnpin, windowButton }: {
  onOpenSprint: (id: string) => void; kickoff?: boolean; readiness?: ReadinessItem[]; wonkaStories?: string[];
  epics?: Record<string, string>; // product epics by id (plan 16.7)
  runningEpics?: { id: string; name: string }[]; // the epics in progress, for the header
  phase?: { name: string; percent: number; cards: number } | null; onProduct?: (tab: "epics" | "phases", id?: string) => void;
  columns: Column[]; slots?: number; busy?: number; agents?: Agent[]; sprint: SprintSummary | null; nextSprint: { id: string; goal: string; story_ids: string[] } | null;
  conversations: ConversationSummary[]; live: Record<string, StoryActivity>; now: number;
  storyCap?: number; // o teto por história da aba Orçamento (0 = sem teto)
  engine?: boolean; // a esteira está rodando: só então um card pode estar em execução
  pausing?: string[]; // pausando: só as histórias com uma chamada terminando seguem em execução
  onChat: (kind: ConversationKind, resumeId?: string, text?: string) => void; onOpen: (id: string) => void;
  onCreate: (title: string) => Promise<QuickStoryResult | null>; onReorder: (ids: string[], dragged: string | null) => Promise<void>; onUnpin: (id: string) => Promise<void>;
  windowButton?: ReactNode;
}) {
  // every card by id, so a dependency tag can read what its dependency has reached
  const byId = new Map(columns.flatMap((c) => c.stories).map((s) => [s.id, s] as const));
  const [title, setTitle] = useState("");
  const [reading, setReading] = useState(false); // the Product Owner is reading a quick story
  const [filed, setFiled] = useState<{ id: string; title: string; kind: string; rewritten: boolean } | null>(null);
  useEffect(() => { if (!filed) return; const t = setTimeout(() => setFiled(null), 12000); return () => clearTimeout(t); }, [filed]);
  // drag-and-drop priority, backlog only: the preview order while dragging, sent on drop
  const [dragId, setDragId] = useState<string | null>(null);
  const [preview, setPreview] = useState<string[] | null>(null);
  // the mouse over a sprint tag, or over what blocks a card, puts those stories in bold: the
  // titles are plain otherwise, so the board has one weight and the pointer does the pointing
  const [hl, setHl] = useState<{ sprint?: string; ids?: string[] }>({});
  const [showArchived, setShowArchived] = useState(false); // Concluído: the cards a later sprint archived
  const dropped = useRef(false); // dragend fires after drop: only a cancelled drag resets
  const backlog = columns.find((c) => c.key === "BACKLOG")?.stories ?? [];
  // between sprints the work columns are all empty: they fold to a thin strip and Backlog and
  // Concluído share the width; one card in any of them unfolds all four
  const idle = columns.every((c) => c.key === "BACKLOG" || c.key === "DONE" || c.stories.length === 0);
  // while a sprint runs the Backlog folds the same way, showing only its count; a click opens it
  // to look at the cards and a click on its header folds it back
  const running = sprint?.status === "running";
  const [backlogOpen, setBacklogOpen] = useState(false);
  // Concluído folds to the right the same way while the sprint runs (Founder, 29/10)
  const [doneOpen, setDoneOpen] = useState(false);
  useEffect(() => { if (!running) { setBacklogOpen(false); setDoneOpen(false); } }, [running]);
  const folded = (c: Column) => c.key === "BACKLOG" ? running && !backlogOpen : c.key === "DONE" ? running && !doneOpen : idle;
  // a work column with no card takes half the width while the sprint runs, so the cards get the room
  const width = (c: Column) => folded(c) ? "1.75rem" : running && c.stories.length === 0 ? "minmax(75px, 0.5fr)" : "minmax(150px, 1fr)";
  const foldable = (c: Column) => running && (c.key === "BACKLOG" || c.key === "DONE");
  const ordered = (c: Column) => {
    if (c.key === "BACKLOG") {
      if (!preview) return c.stories;
      const byId = new Map(c.stories.map((s) => [s.id, s]));
      return preview.map((id) => byId.get(id)).filter((s): s is StoryCard => !!s);
    }
    // a card a Loompa is working on right now goes to the top of its column: the first cards
    // are the ones running, then the ones next in line (11.2). Archived cards go last (Concluído)
    return [...c.stories].sort((a, b) => Number(!!a.archived) - Number(!!b.archived) || Number(working(b, live, now, engine, pausing, c.key)) - Number(working(a, live, now, engine, pausing, c.key)));
  };
  const dragOver = (overId: string) => {
    if (!dragId || dragId === overId) return;
    const ids = (preview ?? backlog.map((s) => s.id)).filter((id) => id !== dragId);
    ids.splice(ids.indexOf(overId), 0, dragId);
    setPreview(ids);
  };
  const drop = async () => {
    const ids = preview, moved = dragId;
    dropped.current = true;
    setDragId(null);
    if (ids && ids.join() !== backlog.map((s) => s.id).join()) await onReorder(ids, moved);
    setPreview(null);
  };
  // one button is lit, the founder's next step: what they are typing goes to the backlog; an
  // empty backlog asks for a brainstorm (a meeting has nothing to plan); with no sprint running
  // and no meeting open, it is time for a Sprint Meeting; otherwise none of them is lit
  const meetingOpen = conversations.some((c) => c.kind === "meeting");
  const backlogEmpty = backlog.length === 0;
  const next: "backlog" | "brainstorm" | "meeting" | null =
    title.trim() && !reading ? "backlog"
    : kickoff || backlogEmpty ? "brainstorm"
    : readiness.some((i) => i.required && !i.ok) ? null  // the inbox's questions come first
    : !meetingOpen && sprint?.status !== "running" ? "meeting"
    : null;
  const tone = (step: typeof next) => (next === step ? "btn-primary" : "btn-ghost");
  // the founder's quick story goes to the Product Owner first: filed as it reads, or a review chat
  const create = async () => {
    const t = title.trim();
    if (!t || reading) return;
    setReading(true); setFiled(null);
    try {
      const r = await onCreate(t);
      if (!r) return;
      setTitle("");
      if (r.status === "created") {
        const rewritten = !!r.story && r.story.title !== t;
        setFiled({ id: r.id, title: r.story?.title ?? t, kind: r.story?.kind ?? "feature", rewritten });
      }
    } finally { setReading(false); }
  };
  return (
    <>
      {readiness.some((i) => !i.ok) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-3 py-1.5 text-xs">
          <span className="font-semibold text-slate-300">Pronta para o 1º sprint</span>
          {readiness.map((i) => (
            <span key={i.key} className={i.ok ? "text-emerald-300" : i.required ? "text-amber-300" : "text-slate-500"}>
              {i.ok ? "✓" : i.required ? "•" : "·"} {i.label}{!i.ok && !i.required ? " (opcional)" : ""}
            </span>
          ))}
        </div>
      )}
      {/* title on the left, what is active now in the middle, the founder's next steps on the right */}
      <div className="grid grid-cols-1 items-center gap-2 border-b border-line px-3 py-2 md:grid-cols-[1fr_auto_1fr]">
        <div className="flex items-center gap-2">
          {windowButton}
          <h2 className="flex items-center gap-1.5 text-sm font-semibold"><Icon name="clipboard" className="h-4 w-4 text-slate-400" />Kanban</h2>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-2">
          {/* Fase | Épico | Sprint: what is active now (Founder, 28/10) */}
          {phase && (
            <span className="flex items-center gap-1 text-[11px] text-slate-500">Fase:
              <button className="chip bg-violet-900/50 text-violet-200 hover:bg-violet-800/60" title="Fase do produto e o quanto dos cards dos épicos dela já foi entregue · abrir em Entregas › Fases" onClick={() => onProduct?.("phases")}>
                {phase.name}{phase.cards > 0 ? `: ${phase.percent}%` : ""}
              </button>
            </span>
          )}
          {Object.keys(epics).length > 0 && (
            <span className="flex items-center gap-1 text-[11px] text-slate-500">{phase && <span className="text-slate-700">|</span>}Épico:
              {runningEpics.length === 0 ? (
                <button className="chip bg-slate-800 text-slate-400 hover:bg-slate-700" onClick={() => onProduct?.("epics")} title="Nenhum épico em andamento · abrir em Entregas › Épicos">nenhum</button>
              ) : runningEpics.map((e) => (
                <button key={e.id} className="chip max-w-[16rem] truncate bg-fuchsia-900/40 text-fuchsia-200 hover:bg-fuchsia-800/50" title={`${e.id} · ${e.name} · em andamento · abrir em Entregas › Épicos`} onClick={() => onProduct?.("epics", e.id)}>{e.id} · {e.name}</button>
              ))}
            </span>
          )}
          {sprint && (
            <span className="flex items-center gap-1 text-[11px] text-slate-500">{(phase || Object.keys(epics).length > 0) && <span className="text-slate-700">|</span>}Sprint:
              <button className="chip bg-sky-900/50 text-sky-200 hover:bg-sky-800/60" title={`${sprint.goal ? `${sprint.goal} · ` : ""}abrir em Entregas › Sprints`} onClick={() => onOpenSprint(sprint.id)}>
                {sprint.id} · {sprint.status === "open" ? "em planejamento" : "rodando"} · {sprint.progress.done}/{sprint.progress.total}
                {sprint.progress.waiting > 0 ? ` · ${sprint.progress.waiting} aguardando decisão` : ""}
              </button>
            </span>
          )}
          {/* one sprint runs at a time; the next one can be assembled and waits (ADR-0018) */}
          {sprint?.status === "running" && nextSprint && (
            <span className="chip bg-slate-800 text-slate-300" title={`Montado numa reunião; inicia por uma nova reunião quando o ${sprint.id} terminar${nextSprint.goal ? ` · meta: ${nextSprint.goal}` : ""}`}>
              próximo: {nextSprint.id} · {nextSprint.story_ids.length} {nextSprint.story_ids.length === 1 ? "card" : "cards"}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {/* during the opening the banner below is the one door (founder, 20/11): the same
              conversation behind three buttons was noise */}
          {conversations.length > 0 && !kickoff && (
            <details className="relative">
              <summary className="btn-ghost cursor-pointer list-none text-xs" title="Conversas em aberto"><Icon name="message" className="mr-1 inline h-3 w-3 align-[-1px]" />{conversations.length}</summary>
              <ul className="card absolute right-0 z-30 mt-1 w-72 space-y-1 p-2 text-xs">
                {conversations.map((c) => (
                  <li key={c.id}>
                    <button className="w-full rounded px-2 py-1 text-left hover:bg-line" onClick={(e) => { (e.currentTarget.closest("details") as HTMLDetailsElement).open = false; onChat(c.kind, c.id); }}>
                      <span className="text-slate-500">{c.id} · {c.kind === "meeting" ? "reunião" : c.kind === "review" ? "revisão do PO" : c.kind === "docs" ? "documentos" : "brainstorm"}</span>
                      <div className="truncate text-slate-100">{c.title || "(sem título)"}</div>
                      <div className="text-[10px] text-slate-500">{c.kind === "review" ? "pedido aguardando decisão" : `${c.cards} cards`} · {c.turns} mensagens</div>
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {!kickoff && <button className={`${tone("brainstorm")} text-xs`} title="Discutir uma ideia com a fábrica"
            onClick={() => onChat("brainstorm")}><Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Brainstorm</button>}
          {/* a sprint starts only from a meeting, after the Product Owner's proposal (ADR-0017);
              a new factory has one door, its opening brainstorm (ADR-0089) */}
          {!kickoff && <button className={`${tone("meeting")} text-xs`} disabled={backlogEmpty}
            title={kickoff ? "Comece pelo brainstorm de abertura: ele decide o que o produto é e o que vem primeiro"
              : backlogEmpty ? "O Backlog está vazio: comece por um brainstorm ou uma história rápida"
              : "O Gerente de Produto abre com o status do produto; o Product Owner conduz e propõe o sprint a partir do backlog"}
            onClick={() => onChat("meeting")}><Icon name="calendar" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Reunião de Sprint</button>}
        </div>
      </div>
      {kickoff && (
        <div className="mx-3 mt-3 flex flex-wrap items-center gap-3 rounded-md border border-brand/50 bg-raised px-3 py-2 text-xs">
          <Icon name="lightbulb" className="h-4 w-4 text-brand" />
          <div className="min-w-0 flex-1">
            <div className="font-semibold text-slate-100">A fábrica começa pelo brainstorm de abertura</div>
            <div className="text-slate-400">Nele montamos juntos o plano do produto, uma etapa por vez. O backlog, os épicos, as reuniões e o resto do painel abrem quando você gravar o plano.</div>
          </div>
          <button className="btn-primary text-xs" onClick={() => onChat("brainstorm")}><Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{conversations.some((c) => c.kind === "brainstorm") ? "Continuar a abertura" : "Começar a abertura"}</button>
        </div>
      )}
      <div className="scroll-thin grid flex-1 gap-2 overflow-x-auto px-3 pb-3 transition-[grid-template-columns] duration-300"
        style={{ gridTemplateColumns: columns.map(width).join(" ") }}>
        {columns.map((c) => folded(c) ? (
          foldable(c) ? (
            <button key={c.key} type="button" className="mt-3 flex flex-col items-center rounded-md bg-ink/50 pb-1 text-xs font-semibold text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
              title={`Sprint em andamento: clique para ver ${c.key === "BACKLOG" ? "o Backlog" : "os concluídos"}`} onClick={() => (c.key === "BACKLOG" ? setBacklogOpen(true) : setDoneOpen(true))}>
              <span className={`sticky top-0 z-20 block h-1 w-full shrink-0 rounded-t-md ${TONE_BAR[c.key] ?? "bg-slate-600"}`} />
              {/* Concluído folded: this sprint's cards on top, everything (archived too) at the foot */}
              <span className="pt-1" title={c.key === "DONE" ? "Concluídos neste sprint" : undefined}>{c.key === "DONE" ? c.stories.filter((s) => !s.archived).length : c.stories.length}</span>
              <span className="mt-2 [writing-mode:vertical-rl]">{c.label}</span>
              {c.key === "DONE" && <><span className="flex-1" /><span className="pb-0.5 text-[10px] font-normal text-slate-500" title="Todos os concluídos, arquivados incluídos">{c.stories.length}</span></>}
            </button>
          ) : (
          <div key={c.key} className="mt-3 flex flex-col items-center rounded-md bg-ink/50 pb-1 text-xs font-semibold text-slate-500"
            title={`${c.label}: sem cards fora de um sprint`}>
            <span className={`sticky top-0 z-20 block h-1 w-full shrink-0 rounded-t-md ${TONE_BAR[c.key] ?? "bg-slate-600"}`} />
            <span className="pt-1">0</span>
            <span className="mt-2 [writing-mode:vertical-rl]">{c.label}</span>
          </div>
          )
        ) : (
          <div key={c.key} className={`mt-3 flex flex-col rounded-md bg-ink/50 ${running && c.stories.length === 0 ? "min-w-[75px]" : "min-w-[150px]"}`}>
            <div className={`sticky top-0 z-20 h-1 w-full shrink-0 rounded-t-md ${TONE_BAR[c.key] ?? "bg-slate-600"}`} />
            <div className="flex items-center justify-between px-2 py-1 text-xs font-semibold text-slate-300">
              {c.key === "BACKLOG" && running
                ? <button type="button" className="flex items-center gap-1 hover:text-slate-100" title="Encolher o Backlog enquanto o sprint roda" onClick={() => setBacklogOpen(false)}><span aria-hidden>‹</span>{c.label}</button>
                : c.key === "DONE" && running
                ? <button type="button" className="flex items-center gap-1 hover:text-slate-100" title="Encolher o Concluído enquanto o sprint roda" onClick={() => setDoneOpen(false)}>{c.label}<span aria-hidden>›</span></button>
                : <span className="truncate">{c.label}</span>}
              <span className="flex items-center gap-1.5 text-slate-500">
                {/* the WIP limit (Kanban): the sprint's queue waits for these slots */}
                {c.key === "TODO" && running && slots > 0 && (
                  <span className={`rounded px-1 text-[10px] ${busy >= slots ? "bg-amber-500/20 text-amber-300" : "bg-slate-700/60 text-slate-300"}`}
                    title={`Vagas em uso: ${busy} de ${slots} histórias rodando ao mesmo tempo. Os cards de "A fazer" esperam uma vaga.`}>{busy}/{slots} vagas</span>
                )}
                {c.stories.filter((s) => showArchived || !s.archived).length}
              </span>
            </div>
            {/* no scroll of its own: the board scrolls, so a sticky line inside sticks to the board */}
            <div className="flex-1 space-y-1.5 px-2 pb-2 pt-1">
              {/* the quick story owns the Backlog's first slot: the cards start below it */}
              {c.key === "BACKLOG" && !kickoff && (
                <QuickStory title={title} setTitle={setTitle} reading={reading} filed={filed} lit={next === "backlog"}
                  onSubmit={create} onOpenFiled={() => { if (filed) { onOpen(filed.id); setFiled(null); } }} onDismiss={() => setFiled(null)} />
              )}
              {ordered(c).filter((s) => !s.archived).map((s) =>
                c.key === "BACKLOG" ? (
                  <div
                    key={s.id}
                    draggable
                    title="Arraste para mudar a prioridade"
                    className={`cursor-grab ${dragId === s.id ? "opacity-40" : ""}`}
                    onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; dropped.current = false; setDragId(s.id); }}
                    onDragOver={(e) => { e.preventDefault(); dragOver(s.id); }}
                    onDrop={(e) => { e.preventDefault(); drop(); }}
                    onDragEnd={() => { if (!dropped.current) { setDragId(null); setPreview(null); } }}
                  >
                    <Card wonka={wonkaStories.includes(s.id)} s={s} deps={byId} epicName={s.epic_id ? epics[s.epic_id] : undefined} epicsOn={Object.keys(epics).length > 0} cap={storyCap} hl={hl} onHl={setHl} onOpen={onOpen} onUnpin={onUnpin} />
                  </div>
                ) : (
                  <div key={s.id} className={s.archived ? "opacity-60" : undefined}>
                    <Card wonka={wonkaStories.includes(s.id)} s={s} deps={byId} epicName={s.epic_id ? epics[s.epic_id] : undefined} epicsOn={Object.keys(epics).length > 0} cap={storyCap} hl={hl} onHl={setHl} running={working(s, live, now, engine, pausing, c.key)} agent={AT_WORK.has(s.stage) ? holder(agents, s, latest(s.activity, live[s.id])) : null} activity={AT_WORK.has(s.stage) ? latest(s.activity, live[s.id]) : null} now={now} onOpen={onOpen} />
                  </div>
                ),
              )}
              {/* a white line parts the current cards from the archived ones, always; the show/hide
                  button lives on it, the archived cards come in below it, and while they are shown
                  the line sticks to the top so hiding them never needs a scroll back */}
              {c.key === "DONE" && c.stories.some((s) => s.archived) && (
                <>
                  <div className={`flex items-center gap-1.5 py-1 ${showArchived ? "sticky top-1 z-10 bg-ink" : ""}`}>
                    <span className="h-px flex-1 bg-white/80" />
                    <button className="shrink-0 text-[11px] text-white/90 hover:text-white" onClick={() => setShowArchived((v) => !v)}>
                      {`${showArchived ? "ocultar" : "mostrar"} ${c.stories.filter((s) => s.archived).length} arquivadas`}
                      <span aria-hidden className="ml-1">{showArchived ? "⌄" : "›"}</span>
                    </button>
                    <span className="h-px flex-1 bg-white/80" />
                  </div>
                  {showArchived && ordered(c).filter((s) => s.archived).map((s) => (
                    <div key={s.id} className="opacity-60">
                      <Card wonka={wonkaStories.includes(s.id)} s={s} deps={byId} epicName={s.epic_id ? epics[s.epic_id] : undefined} epicsOn={Object.keys(epics).length > 0} cap={storyCap} hl={hl} onHl={setHl} now={now} onOpen={onOpen} />
                    </div>
                  ))}
                </>
              )}
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

/** An approved story waiting behind another in the merge queue: nobody works on it until its
 * turn (ADR-0029). The head of the queue is being merged, so it is at work like any other. */
function behindInQueue(s: StoryCard): boolean {
  return (s.merge_queue?.position ?? 0) > 1;
}

/** A card is being worked on when it sits in a working stage and the factory gave a sign of
 * life on it in the last five minutes. Those cards rise to the top and get the amber ring. */
function working(s: StoryCard, live: Record<string, StoryActivity>, now: number, engine: boolean, pausing: string[] = [], column = ""): boolean {
  // "A fazer": admitted and waiting for a slot, nobody works on it yet (its last event is the
  // admission itself, which lit it for five minutes)
  if (column === "TODO") return false;
  // the belt stopped or paused: nothing is running, however recent the last sign of life was;
  // while it pauses, only a story whose call is still finishing
  if (!engine && !pausing.includes(s.id)) return false;
  if (!AT_WORK.has(s.stage) || s.waiting?.gate === "wait" || behindInQueue(s)) return false;
  const a = latest(s.activity, live[s.id]);
  // a harness job in the queue or waiting for the plan's quota: nothing is thinking (S-003)
  if (!a || a.stalled || a.harness_wait) return false;
  // a model call or a tool (tests, terminal) running right now is work, however long it has
  // been silent (Founder, 27/10: a long test run turned the card off)
  if (a.live || a.tool_running) return true;
  // in the harness mode a subagent at work is always a call in flight: no call, no work
  // (a card waiting while the session served another one stayed amber, 23/11)
  if (a.harness) return false;
  return (now - Date.parse(a.last_at)) / 1000 <= 300;
}

const SEVERITY = ["low", "medium", "high"]; // worst last: the chip names the worst one
const FINDING: Record<string, string> = { SEC: "segurança", PERF: "desempenho", TEST: "testes", ARCH: "arquitetura" };

const BLOCKED_LABEL: Record<string, string> = { delivery: "revisar", question: "dúvida", waiver: "risco", dependency: "dependência saiu" };

// the size the Product Owner gave the card, always on the card: it says what to expect from it
const COMPLEXITY: Record<string, { text: string; cls: string; title: string }> = {
  // a size, not a stage: shades of grey, so it never reads as a column's colour
  SIMPLE: { text: "simples", cls: "bg-slate-800 text-slate-400", title: "História simples: caminho curto, sem muitas etapas" },
  STANDARD: { text: "padrão", cls: "bg-slate-700 text-slate-200", title: "História padrão: o fluxo completo da fábrica" },
  COMPLEX: { text: "complexa", cls: "bg-slate-200 text-slate-900", title: "História complexa: mais tarefas, mais revisão e mais custo" },
};


/** What the cost limit compares: dollars paid plus each plan call's share of its price (ADR-0088). */
function counted_(s: StoryCard): number {
  return s.cost_counted_usd ?? s.cost_usd;
}

/** The cost's hover: what was spent, what stories like this usually cost, where it would pause. */
function costTip(s: StoryCard, over: boolean, limit: number): string {
  // what was spent judging the story is part of its cost, outside its limit (ADR-0074 §6)
  const review = s.cost_review_usd ? ` (inclui US$ ${s.cost_review_usd.toFixed(2)} de pareceres da fábrica, fora do limite)` : "";
  // the limit counts the dollars paid and each plan's share of its price (ADR-0088)
  const counted = counted_(s);
  const plan = counted > s.cost_usd + 0.005 ? `: US$ ${s.cost_usd.toFixed(2)} pagos via API e US$ ${(counted - s.cost_usd).toFixed(2)} como parte do preço do plano` : "";
  const spent = `US$ ${counted.toFixed(2)} gastos${plan}${review}`;
  if (!limit) return `${spent} nesta história`;
  const typical = s.cost_typical != null && (s.cost_basis?.stories ?? 0) > 0 ? `; histórias parecidas custam em geral US$ ${s.cost_typical.toFixed(2)}` : "";
  const was = s.cost_capped && !over ? ". Já passou do limite uma vez (vermelho mesmo com mais orçamento)" : "";
  return over ? `${spent}: passou do previsto (US$ ${limit.toFixed(2)})${typical}` : `${spent}${typical}; para e pergunta acima de US$ ${limit.toFixed(2)}${was}`;
}

/** The cost's colour (Founder, 27/10): grey within what similar stories cost, amber past it, red
 * once past the limit, and it stays red after the founder gives more budget. */
function costTone(s: StoryCard, over: boolean): string {
  if (over || s.cost_capped) return "font-semibold text-red-400";
  if (s.cost_typical != null && (s.cost_basis?.stories ?? 0) > 0 && counted_(s) > s.cost_typical) return "text-amber-400";
  return "text-slate-500";
}

/** The time's colour, the same rule as the cost (finance/story_cap.py): grey-ish within what
 * similar stories take, amber past their typical time, red past the limit of the percentile. */
function timeTone(ms: number, s: StoryCard, running: boolean): string {
  const basis = s.time_basis?.stories ?? 0;
  if (s.time_limit && basis > 0 && ms >= s.time_limit) return "font-semibold text-red-400";
  if (s.time_typical && basis > 0 && ms > s.time_typical) return "text-amber-400";
  return running ? "text-slate-300" : "text-slate-600";
}

/** The time's hover: what it ran, what similar stories take, where it turns red. */
function timeTip(ms: number, s: StoryCard, running: boolean): string {
  const basis = s.time_basis?.stories ?? 0;
  const typical = s.time_typical && basis > 0 ? `; histórias parecidas levam em geral ${hm(s.time_typical)}` : "";
  const limit = s.time_limit && basis > 0 ? `; acima de ${hm(s.time_limit)} fica vermelho` : "";
  return `Tempo rodando: ${hm(ms)} de modelo e ferramentas trabalhando nesta história, sem contar pausas, esperas, perguntas a você ou o computador dormindo${running ? "" : ". Parado agora"}${typical}${limit}`;
}

function Card({ wonka = false, s, agent, activity, now, running = false, cap = 0, hl = {}, onHl, onOpen, onUnpin, epicName, epicsOn = false, deps }: { wonka?: boolean; deps?: Map<string, StoryCard>; epicName?: string; epicsOn?: boolean; s: StoryCard; agent?: Agent | null; activity?: StoryActivity | null; now?: number; running?: boolean; cap?: number; hl?: { sprint?: string; ids?: string[] }; onHl?: (h: { sprint?: string; ids?: string[] }) => void; onOpen: (id: string) => void; onUnpin?: (id: string) => Promise<void> }) {
  const pinned = s.priority_pinned && s.stage === "BACKLOG";
  const kind = kindOfCard(s);
  const open = !["DONE", "CANCELLED"].includes(s.stage);
  // alerts: what needs a look, coloured and kept apart from the card's classification
  const alerts: { text: string; cls: string; title?: string }[] = [];
  if (s.blocked_reason) alerts.push({ text: BLOCKED_LABEL[s.blocked_reason] ?? "bloqueada", cls: "bg-amber-900/60 text-amber-200", title: "Esperando a sua resposta na Caixa de Entrada" });
  // every way the story went back, as one number (Founder, 27/10): the spec sent back, screens
  // redrawn, plans redone, tasks done again, reviews failed, changes you asked. The tooltip says
  // which; the AI service failing and the questions to you are listed there, not counted
  const rework = s.loops?.rework ?? 0;
  if (rework > 0) {
    const stronger = s.current_tier === "tier1" || (s.loops?.kinds ?? []).some((k) => k.key === "stronger");
    alerts.push({
      text: `↻ ${rework} ${rework === 1 ? "retrabalho" : "retrabalhos"}${stronger && open ? " · tier 1" : ""}`,
      cls: !open ? "bg-slate-800 text-slate-400" : rework >= 6 || stronger ? "bg-red-900/60 text-red-200" : rework >= 3 ? "bg-amber-900/60 text-amber-200" : "bg-slate-800 text-slate-300",
      title: loopsTip(s.loops, open) + (stronger ? "\nAgora com os modelos mais fortes (Tier 1)." : ""),
    });
  }
  if (s.merge_queue) {
    const first = s.merge_queue.position === 1;
    alerts.push({
      text: first ? "integrando" : `fila de merge · ${s.merge_queue.position}º`,
      cls: "bg-emerald-900/50 text-emerald-200",
      title: first
        ? "Aprovada: está sendo integrada à versão principal agora (atualizada com o que entrou depois e testada de novo)."
        : `Aprovada: entra na versão principal depois das ${s.merge_queue.position - 1} aprovadas antes dela, uma de cada vez, na ordem em que você aprovou.`,
    });
  }
  if (s.qa_verdict === "CONCERNS") {
    // the kind of the worst finding fits in four letters and says where to look
    const found = [...(s.qa_findings ?? [])].sort((a, b) => SEVERITY.indexOf(b.severity) - SEVERITY.indexOf(a.severity));
    const kinds = [...new Set(found.map((f) => f.prefix))];
    alerts.push({
      text: kinds.length ? `ressalvas · ${kinds[0]}` : "ressalvas",
      cls: open ? "bg-orange-900/50 text-orange-200" : "bg-slate-800 text-slate-400",
      title: `O Revisor aprovou com ressalvas${kinds.length ? ` (${kinds.map((k) => FINDING[k] ?? k).join(", ")})` : ""}: achados de severidade média ou baixa, que não impedem a entrega. Os médios viram oportunidades do Kaizen.`,
    });
  }
  // past the per-story cap the card stops and waits for the founder: the number says so first
  // the forecast for this kind of story (finance/story_cap.py); the fixed cap when none
  const limit = s.cost_limit ?? cap;
  const overCap = limit > 0 && counted_(s) >= limit;
  const stalled = !!activity?.stalled;
  // what the card hangs on, in two tones. Closed padlock, solid: something really holds it (a
  // dependency missing, or its own delivery waiting behind another). Open padlock, outlined: it
  // is free to work — it only carries the branch of a story whose delivery you have not accepted
  // yet, or its dependencies are already delivered (11.5).
  const gate = open ? s.waiting : null;
  // the dependencies that still hold it: anything not delivered and not test-approved yet, plus
  // what the backend says is missing (the gate runs only once the card reaches planning)
  const dependsOn = open ? s.depends_on ?? [] : [];
  const unreleased = dependsOn.filter((d) => !released(deps?.get(d)));
  // waiting for the specs of the rest of its chain is not a dependency: it says so in words,
  // with no padlock (SP-032: SF-038B showed "SF-040" locked, and depended on nothing)
  const held = gate ? [...new Set([...gate.gone, ...gate.pending, ...unreleased])] : [...new Set(unreleased)];
  const specsOf = gate ? gate.chain.filter((c) => !held.includes(c)) : [];
  const linked = !open || held.length ? [] : dependsOn;
  // a card that waits is not being worked on: the stage tag goes quiet and no Loompa holds it,
  // the same condition `working()` uses for the amber ring (11.5). `waiting.ready` is the card
  // that is finished and green and only waits for your acceptance of the delivery before it;
  // the others wait for a dependency that is not in the base yet.
  const parked = open && (s.waiting?.gate === "wait" || behindInQueue(s));
  const size = COMPLEXITY[s.complexity] ?? COMPLEXITY.STANDARD;
  const busyTime = busyNow(s.busy_ms, activity, now ?? Date.now(), running);
  // the epic by id, at the foot of the card; "avulso" when it was decided outside any, or when it
  // went into a sprint with no decision; an undecided card waiting in the backlog has no tag. The
  // color is the category: an epic tag (avulso too) is the header's epic chip toned down, as the
  // archived card's sprint tag is the header's sprint chip toned down
  const epicTag = s.epic_id ? (
    <span className="cursor-default rounded bg-fuchsia-950/70 px-1 text-fuchsia-300/90" title={`Épico ${s.epic_id}${epicName ? ` · ${epicName}` : ""}`}>{s.epic_id}</span>
  ) : epicsOn && (s.epic_fit === "outside" || !!s.sprint_id) ? (
    <span className="cursor-default rounded bg-fuchsia-950/70 px-1 text-fuchsia-300/90" title="Fora de épico">avulso</span>
  ) : null;
  // what a flat plan served costs a share of its month, not dollars: beside the dollars, per plan
  // (ADR-0088). The hover of both says the whole split
  const plans = (s.cost_split?.plans ?? []).filter((p) => p.quota_fraction > 0 || p.calls > 0);
  const costTime = (s.cost_usd > 0 || plans.length > 0 || busyTime > 0) ? (
    <>
      {s.cost_usd > 0 && (
        <span className={`tabular-nums ${costTone(s, overCap)}`} title={costTip(s, overCap, limit) + (plans.length ? `\n${splitTip(s.cost_split)}` : "")}>
          ${s.cost_usd.toFixed(2)}
        </span>
      )}
      {plans.map((p) => (
        <span key={p.key} className={`cursor-default tabular-nums ${costTone(s, overCap)}`} title={`${costTip(s, overCap, limit)}\n${splitTip(s.cost_split)}`}>
          {shortPlan(p)} {pct(p.quota_fraction)}
        </span>
      ))}
      {busyTime > 0 && (
        <span className={`tabular-nums ${timeTone(busyTime, s, running)}`} title={timeTip(busyTime, s, running)}>
          {hm(busyTime)}
        </span>
      )}
    </>
  ) : null;
  // every card: its epic (and, once its sprint closed, the sprint that delivered it) in the
  // top-right corner, what it cost and took above its stage tag (Founder, 08/11)
  const archived = !!s.archived;
  const sprintTags = (epicTag || (archived && s.sprint_id)) ? (
    <span className="flex items-center gap-1">
      {archived && s.sprint_id && <span className="cursor-default rounded bg-sky-950/70 px-1 text-sky-300/90" title={`Entregue no ${s.sprint_id}`}>{s.sprint_id}</span>}
      {epicTag}
    </span>
  ) : null;
  const footer = AT_WORK.has(s.stage) || !!agent || stalled || ((s.busy_ms ?? 0) > 0 && (s.stage === "DONE" || s.stage === "AWAITING_FOUNDER")) || s.stage === "CANCELLED" || s.stage === "DONE";
  // the pointer answers by lifting the card a little, never by changing a title's weight: this
  // card under the mouse, or a story someone's sprint tag / blocker chip is pointing at
  const pointed = !!hl.sprint && hl.sprint === s.sprint_id ? "sprint" : hl.ids?.includes(s.id) ? "block" : "";
  return (
    <div className={`group relative rounded-md border p-2 text-xs transition-transform duration-200 ease-out hover:scale-[1.03] ${pointed ? "scale-[1.03]" : ""} ${running ? "border-brand bg-brand/[0.07] ring-1 ring-brand running-glow" : "border-transparent bg-raised hover:border-slate-500 hover:bg-raised-hover"}`}>
      {/* the header in three columns: type, id and markers on the left, the complexity centred,
          the epic (and a closed sprint's id) on the right; cost and time sit above the stage tag
          (Founder, 29/10 and 08/11) */}
      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-1 text-[10px] text-slate-500">
        <div className="flex min-w-0 items-center gap-1">
          <span className={`inline-flex items-center justify-center ${kind.color}`} title={kind.label}><Icon name={kind.icon} className="h-3.5 w-3.5" /></span>
          <button className="hover:text-slate-300 font-mono font-bold" onClick={() => onOpen(s.id)}>{s.id}</button>
          {s.markers && s.markers.length > 0 && (
            <span className="inline-flex items-center gap-0.5">{s.markers.map((m) => <MarkerBadge key={m} marker={m} />)}</span>
          )}
        </div>
        <span className={`chip px-1.5 py-0 text-[9px] ${size.cls}`} title={size.title}>{size.text}</span>
        <div className="flex min-w-0 items-center justify-end gap-1">
          {pinned && onUnpin && (
            <button className="text-[11px] opacity-80 hover:opacity-100" title="Posição fixada por você: o Product Owner não move este card. Clique para devolver a ordem a ele." onClick={() => onUnpin(s.id)}><Icon name="pin" className="h-3 w-3" /></button>
          )}
          {sprintTags}
        </div>
      </div>
      <button className="w-full text-left" onClick={() => onOpen(s.id)}>
        <div className={`mt-0.5 font-normal leading-snug transition-colors ${pointed === "block" ? "text-red-300" : pointed === "sprint" ? "text-sky-300" : "text-slate-100"}`}>{s.title}</div>
        {alerts.length > 0 && (
          <div className="mt-1 flex flex-wrap gap-1">
            {alerts.map((a) => <span key={a.text} className={`chip ${a.cls}`} title={a.title}>{a.text}</span>)}
          </div>
        )}
        {specsOf.length > 0 && held.length === 0 && (
          <div className="mt-1">
            <span className="chip border border-slate-500/70 bg-transparent font-normal text-slate-300"
              title={`Antes de planejar, espera a especificação das histórias ligadas a ela ficar aprovada, para o plano já saber o que elas vão precisar. Não é dependência: nada dela falta ser entregue.`}
              onMouseEnter={() => onHl?.({ ids: specsOf })} onMouseLeave={() => onHl?.({})}>
              aguardando as specs: {specsOf.join(", ")}
            </span>
          </div>
        )}
        {(held.length > 0 || linked.length > 0) && (
          <div className="mt-1">
            <span
              className={`chip ${held.length ? "bg-red-900/70 text-red-200" : "border border-red-400/70 bg-transparent font-normal text-red-300"}`}
              title={held.length
                ? s.waiting?.label || `Esta história só segue depois que ${held.join(", ")} estiver concluída ou com teste aprovado`
                : s.waiting?.ready
                  ? `Pronta e verde: escrita sobre ${linked.join(", ")}. Só falta integrar, e isso espera o seu aceite daquela entrega.`
                  : `Livre para trabalhar: escrita sobre ${linked.join(", ")}. Só a integração espera o seu aceite daquela entrega.`}
              onMouseEnter={() => onHl?.({ ids: held.length ? held : linked })} onMouseLeave={() => onHl?.({})}>
              <Icon name={held.length ? "lock" : "unlock"} className="mr-1 inline h-3 w-3 align-[-1px]" />{(held.length ? held : linked).join(", ")}
            </span>
          </div>
        )}
        <LifeBar s={s} running={running} />
        {/* what the Loompa says it is doing, right above its figure and aligned with it; it
            may take two lines and nothing below moves because of that */}
        {activity && running && !parked && (() => {
          const d = doing(activity, s.tasks_total);
          const st = nowState(activity, now ?? Date.now());
          return (
            <div className="mt-1 break-words text-right text-[10px] text-slate-400" title={d.title}>
              {/* above: where it is (the task and its model calls); below: what is happening
                  this second (thinking, answering, writing a file, a tool running) */}
              {d.text}
              {st && <div className={st.kind === "writing" ? "text-emerald-300/90" : st.kind === "tool" ? "text-amber-200/80" : "text-slate-500"}>{st.text}</div>}
            </div>
          );
        })()}
        {/* the stage/phase tag in the bottom-left corner, the Loompa in the bottom-right one */}
        {(costTime || footer) && (
          <div className="mt-1.5 flex items-end gap-1 text-[10px]">
            <div className="flex min-w-0 flex-col items-start gap-1">
              {costTime && <span className="flex items-center gap-1">{costTime}</span>}
              {footer && s.stage === "CANCELLED" && <EndTag s={s} onHl={onHl} />}
              {footer && <Stage stage={s.stage} phase={s.phase} parked={parked} ready={!!s.waiting?.ready} wonka={wonka} />}
            </div>
            <span className="flex-1" />
            {stalled ? (
              <span className="shrink-0 rounded bg-red-900/60 px-1 text-red-200" title="Nenhum sinal da fábrica há muito tempo: o Ops foi avisado"><Icon name="pause" className="h-3 w-3" /></span>
            ) : agent && !parked ? (
              running
                ? <Avatar agent={agent} tier={ownCall(agent, activity) ? activity?.tier ?? s.current_tier : s.current_tier} model={ownCall(agent, activity) ? activity?.model : null} effort={ownCall(agent, activity) ? activity?.effort : null} />
                : <Avatar agent={agent} />
            ) : null}
          </div>
        )}
      </button>
    </div>
  );
}

/** The Loompa holding the card, with the tier and the model it is on. No life dot here: the
 * card's amber border already says which ones are being worked on right now (11.2). */
function Avatar({ agent, tier, model, effort }: { agent: Agent; tier?: string; model?: string | null; effort?: string | null }) {
  const short = shortModel(model ?? "");
  const said = effort ? EFFORT_SHORT[effort] ?? effort : "";
  const badge = tier ? TIER_BADGE[tier] : null;
  return (
    // two lines of text with the figure standing beside them, as tall as both: the Loompa and
    // the tier tag of the models screen, then the model in grey and its effort (Founder, 27/10)
    <span className="flex min-w-0 shrink-0 items-end gap-1.5 text-[10px] text-slate-300"
      title={`${loompaName(agent.name)} está com este card${tier ? ` · ${TIER_NAME[tier] ?? tier}` : ""}${model ? ` · ${model}` : ""}${said ? ` · esforço ${said}` : ""}${agent.detail ? ` · ${agent.detail}` : ""}`}>
      <span className="flex min-w-0 flex-col items-end gap-0.5">
        <span className="flex items-center gap-1 whitespace-nowrap">
          {loompaName(agent.name)}
          {badge && <span className={`rounded border px-1 text-[9px] font-semibold leading-tight ${badge.cls}`}>{badge.label}</span>}
        </span>
        {short && <span className="break-all text-right text-slate-500">{short}{said ? ` · ${said}` : ""}</span>}
      </span>
      <LoompaSprite role={agent.role} size={48} />
    </span>
  );
}

// the tier tags of the models screen, the same words and colours (SettingsModal's TIERS_CONFIG)
const TIER_BADGE: Record<string, { label: string; cls: string }> = {
  // amber, blue and green, as on the models screen (Founder, 08/11: the tags keep their colours)
  tier1: { label: "Tier 1", cls: "text-amber-300 border-amber-800/60 bg-amber-950/40" },
  tier2: { label: "Tier 2", cls: "text-cyan-300 border-cyan-800/60 bg-cyan-950/40" },
  tier3: { label: "Tier 3", cls: "text-emerald-300 border-emerald-800/60 bg-emerald-950/40" },
  vision: { label: "Leitura", cls: "text-slate-300 border-slate-600/60 bg-slate-900/60" },
};
const EFFORT_SHORT: Record<string, string> = { none: "sem raciocínio", minimal: "mínimo", low: "baixo", medium: "médio", high: "alto", xhigh: "muito alto", max: "máximo" };
const TIER_NAME: Record<string, string> = {
  tier1: "Tier 1 (os mais fortes)", tier2: "Tier 2 (custo-benefício)", tier3: "Tier 3 (gratuitos)",
};

/** The model as a name someone can read on a card: no provider, no date, no suffix. */
function shortModel(model: string): string {
  const name = (model.split(":").pop() ?? model).split("/").pop() ?? "";
  return name
    .replace(/^(claude|gpt|gemini|grok|llama|qwen|deepseek)-/i, (m) => m.toLowerCase())
    .replace(/-(\d{8}|latest|preview|exp)$/i, "")
    .slice(0, 18);
}

// stages in which a story is being worked on: only those show a live line
const AT_WORK = new Set(["SPEC", "PLAN", "DEV", "TEST", "REVIEW"]);

const HAPPENING: Record<string, string> = {
  "llm.call": "pensando", "tool.call": "trabalhando", "agent.state": "trabalhando", "story.stage": "mudou de etapa",
  "inspector.tests": "testou", "inspector.verdict": "revisou", "worktree.commit": "salvou uma versão",
  "worker.task_started": "começou uma tarefa", "worker.task_finished": "terminou uma tarefa", "llm.cut": "resposta cortada, tentando de novo",
  "llm.fallthrough": "trocando de modelo", "scheduler.dispatch": "começando",
};

// Who holds a card in each stage when nothing more specific is known.
const STAGE_OWNER: Record<string, { name: string; role: string }> = {
  SPEC: { name: "Analyst Loompa", role: "product" }, PLAN: { name: "Architect Loompa", role: "architect" },
  DEV: { name: "Worker Loompa", role: "worker" }, TEST: { name: "Inspector Loompa", role: "inspector" },
  REVIEW: { name: "Deployer Loompa", role: "deployer" },
};
// back-office Loompas speak about a story without holding it
const BACK_OFFICE = new Set(["ops", "finance", "kaizen"]);

/** Who is working on this card: whoever spoke last on this story, else the stage's owner. The
 * `agents` table keeps one row per name, so two stories in DEV shared one "Worker Loompa" row
 * and only the last card to write it showed an avatar (2026-10-03). */
function holder(agents: Agent[], s: StoryCard, activity: StoryActivity | null): Agent | null {
  const owner = STAGE_OWNER[s.stage];
  if (!owner) return null;
  const spoke = activity?.last_agent ? agents.find((a) => a.name === activity.last_agent) : undefined;
  const who = spoke && !BACK_OFFICE.has(spoke.role) ? spoke : agents.find((a) => a.name === owner.name);
  const base = who ?? ({ name: owner.name, role: owner.role, model: "", room: "dev", cost_usd: 0, updated_at: "" } as unknown as Agent);
  // the row's detail is about this card only when the row is
  const mine = base.story_id === s.id; // the row's model and detail are about this card only when the row is
  return { ...base, state: "WORKING", story_id: s.id, detail: mine ? base.detail : "", model: mine ? base.model : "" } as Agent;
}

/** The last model call on the card is this Loompa's: another one's model on its avatar read as
 * the wrong Loompa at work (SP-016, the Architect amending a plan under "(T2) Programador"). */
function ownCall(agent: Agent, activity?: StoryActivity | null): boolean {
  return !activity?.model_agent || activity.model_agent === agent.name;
}

/** The newer of the server's snapshot and what live events said since. */
function latest(a?: StoryActivity | null, b?: StoryActivity): StoryActivity | null {
  if (!a) return b ?? null;
  if (!b) return a;
  return Date.parse(b.last_at) >= Date.parse(a.last_at) ? b : a;
}

/** The phase or stage tag on the card: shows a compact phase abbreviation of the route
 * (e.g. "spec", "dev", "QA", "plano", "design", "triagem"), with a hover tooltip showing the
 * full name and description, and next to it how long the card has been in it. */
const PHASE_TAG: Record<string, { text: string; cls: string; title: string }> = {
  intake: { text: "triagem", cls: "bg-slate-500/20 text-slate-300 ring-1 ring-slate-500/40", title: "Triagem: classificando e definindo a rota" },
  spec: { text: "spec", cls: "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40", title: "Especificação: levantando requisitos e critérios" },
  spec_review: { text: "rev. req", cls: "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40", title: "Revisão de Requisitos: validando critérios" },
  design: { text: "design", cls: "bg-pink-500/20 text-pink-300 ring-1 ring-pink-500/40", title: "Design: desenhando telas e arte visual" },
  design_review: { text: "rev. des", cls: "bg-rose-500/20 text-rose-300 ring-1 ring-rose-500/40", title: "Revisão de Design: aprovação das telas" },
  plan: { text: "plano", cls: "bg-blue-500/20 text-blue-300 ring-1 ring-blue-500/40", title: "Planejamento: decompondo tarefas técnicas" },
  plan_review: { text: "rev. plan", cls: "bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-500/40", title: "Revisão do Plano: checando cobertura" },
  preflight: { text: "pré-voo", cls: "bg-indigo-700/30 text-indigo-200 ring-1 ring-indigo-600/50", title: "Pré-voo: auditando riscos técnicos prévios" },
  dev: { text: "dev", cls: "bg-violet-500/20 text-violet-300 ring-1 ring-violet-500/40", title: "Desenvolvimento: escrevendo código e testes" },
  test: { text: "QA", cls: "bg-purple-500/20 text-purple-300 ring-1 ring-purple-500/40", title: "Testes QA: executando testes e rubricas do Inspector" },
  review: { text: "revisão", cls: "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40", title: "Revisão Final: preparando merge e entrega" },
  write: { text: "redação", cls: "bg-violet-500/20 text-violet-300 ring-1 ring-violet-500/40", title: "Redação: escrevendo documento" },
  docs_review: { text: "rev. doc", cls: "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40", title: "Revisão de Documento: auditando texto" },
  research: { text: "pesq.", cls: "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40", title: "Pesquisa: investigando fontes e código" },
  report: { text: "relat.", cls: "bg-violet-500/20 text-violet-300 ring-1 ring-violet-500/40", title: "Relatório: redação do relatório executivo" },
  research_review: { text: "rev. pesq", cls: "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40", title: "Revisão de Pesquisa: auditando fontes" },
  resolve: { text: "resol.", cls: "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40", title: "Resolução: fechando história já atendida" },
};

const STAGE_TAG: Record<string, { text: string; cls: string; title: string }> = {
  SPEC: { text: "spec", cls: "bg-violet-500/20 text-violet-300 ring-1 ring-violet-500/40", title: "Planejamento e especificação" },
  PLAN: { text: "plano", cls: "bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-500/40", title: "Quebrando a história em tarefas" },
  DEV: { text: "dev", cls: "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40", title: "Execução do entregável" },
  TEST: { text: "QA", cls: "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40", title: "Testes e revisões de qualidade" },
  REVIEW: { text: "revisão", cls: "bg-teal-500/20 text-teal-300 ring-1 ring-teal-500/40", title: "Revisão final e entrega" },
  DONE: { text: "entregue", cls: "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40", title: "Entregue" },
};

// how a card that ended without a delivery reads at the foot of its card: red when it simply
// stopped, amber when its work went on in other cards (they light up under the pointer)
const ENDED_WORD: Record<string, string> = {
  restarted: "substituída por", merged: "juntada a", split: "dividida em", resolved: "resolvida por",
};
const ENDED_WHY: Record<string, string> = {
  restarted: "Recomeçou do zero em outro card; este guarda o histórico e o custo do que já rodou.",
  merged: "O conteúdo foi juntado a outro card.",
  split: "Foi dividida em cards menores.",
  resolved: "O que ela pedia já estava atendido.",
};

function EndTag({ s, onHl }: { s: StoryCard; onHl?: (h: { ids?: string[] }) => void }) {
  const o = s.outcome;
  const ids = o?.ids ?? [];
  const word = o ? ENDED_WORD[o.kind] : undefined;
  if (!word) {
    return <span className="chip bg-red-900/60 px-1.5 py-0 text-[9px] text-red-200 cursor-help" title={o?.reason || "Cancelada: não foi entregue"}>{o?.kind === "retired" ? "retirada" : "cancelada"}</span>;
  }
  return (
    <span className="chip bg-amber-900/60 px-1.5 py-0 text-[9px] text-amber-200 cursor-help"
      title={`${ENDED_WHY[o!.kind]}${o!.reason ? ` ${o!.reason}` : ""}`}
      onMouseEnter={() => ids.length && onHl?.({ ids })} onMouseLeave={() => onHl?.({})}>
      {word}{ids.length ? ` ${ids.join(", ")}` : ""}
    </span>
  );
}

function Stage({ stage, phase, parked = false, ready = false, wonka = false }: { stage: string; phase?: string | null; parked?: boolean; ready?: boolean; wonka?: boolean }) {
  // while Wonka reads the story the tag says so, in the colour of the bar under the header
  if (wonka) return <span className="chip cursor-help bg-violet-700 px-1.5 py-0 text-[9px] text-white" title="O Wonka está revisando esta história: a esteira segue com as outras">Revisão Wonka</span>;
  const tag = (phase && PHASE_TAG[phase]) || STAGE_TAG[stage];
  if (!tag) return null;
  // while the card waits, the tag says that and nothing else: the colour of the etapa would
  // read as "a Loompa is on it", and none is (11.5)
  const shown = !parked
    ? tag
    : ready
      ? { text: "pronta", cls: "bg-emerald-500/15 text-emerald-300/80 ring-1 ring-emerald-500/30", title: "Pronta e verde: nenhum Loompa trabalha nela, só falta o seu aceite da entrega anterior" }
      : { text: tag.text, cls: "bg-slate-800 text-slate-400", title: "Parada nesta etapa: nenhum Loompa trabalha nela enquanto espera o que a segura" };
  return <span className={`chip cursor-help px-1.5 py-0 text-[9px] ${shown.cls}`} title={shown.title}>{shown.text}</span>;
}

/** What the Loompa is doing right now, in its own words whenever it said them ("alinhando
 * critérios ao pedido de ajustes", "abrindo o produto no navegador"). The generic word for the
 * event type is only the last resort. No clocks here — the stage tag carries the time. */
function doing(a: StoryActivity, total = 0): { text: string; title: string } {
  // the round now, not the last one answered (Founder, 27/10)
  const round = currentRound(a);
  const roundTip = round > 0 ? `Rodada ${round}: ${a.live ? "o modelo está escrevendo esta rodada" : "as ferramentas desta rodada estão rodando ou a próxima vai começar"}` : "";
  if (a.task) {
    return {
      text: `Tarefa ${a.task}${total ? `/${total}` : ""}${(a.pass_no ?? 1) > 1 ? ` · passada ${a.pass_no}` : ""}${round > 0 ? ` · Rodada ${round}` : ""}${a.pass_label && PASS_NAME[a.pass_label] ? ` (${PASS_NAME[a.pass_label]})` : ""}`,
      title: [a.task_text ? `Tarefa ${a.task}${total ? ` de ${total}` : ""}: ${a.task_text}` : "", roundTip].filter(Boolean).join("\n"),
    };
  }
  // the Worker's own detail is "T3: texto da tarefa", already said by the branch above
  const said = a.detail && !/^T\d+:/.test(a.detail) ? a.detail : "";
  const base = said || HAPPENING[a.last_event] || "trabalhando";
  const text = round > 0 ? `${base} · Rodada ${round}` : base;
  return { text, title: [text, roundTip].filter(Boolean).join("\n") };
}

/** The story's whole life as steps (Founder, 27/10): one per phase of its route, and the
 * development phase counts one per task of the plan (4 phases with 5 tasks: 3 + 5). A step fills
 * when it ends; the counter says the step in progress (it starts at 1). The step being done
 * shimmers while someone works on it and goes still when the card pauses, stops or waits. */
export function lifeSteps(s: Pick<StoryCard, "route" | "phase" | "stage" | "tasks_done" | "tasks_total">): { steps: { phase: string; task?: number }[]; done: number } | null {
  // triage and the final review are not steps (Founder, 29/10): the bar appears with the first
  // phase after triage and is full once the last review before the final one ends
  const full = s.route ?? [];
  if (s.phase === "intake") return null;
  const route = full.filter((p) => !UNCOUNTED_PHASES.has(p));
  if (route.length === 0) return null;
  const steps: { phase: string; task?: number }[] = [];
  for (const phase of route) {
    if (phase === "dev" && s.tasks_total > 0) {
      for (let t = 1; t <= s.tasks_total; t++) steps.push({ phase, task: t });
    } else steps.push({ phase });
  }
  // full only once delivered or at the final review: a stop for the founder in the middle (the
  // screens to approve, a question, his word before the plan) keeps the bar where it stopped,
  // at the last phase done (Founder, 23/11: SF-013 showed a full bar while waiting at its plan)
  const atEnd = s.stage === "DONE" || s.phase === "review" || (!s.phase && (s.stage === "REVIEW" || s.stage === "AWAITING_FOUNDER"));
  if (atEnd) return { steps, done: steps.length };
  let at = route.indexOf(s.phase);
  if (at < 0) at = route.indexOf(STAGE_PHASE[s.stage] ?? "");
  if (at < 0) return { steps, done: 0 };
  let done = steps.findIndex((x) => x.phase === route[at]);
  // a correction pass (the Inspector or the founder sent it back) runs in dev with every task
  // already done: the bar goes back to the last task, never sits on the review it came from
  if (route[at] === "dev" && s.tasks_total > 0) done += Math.min(s.tasks_done, s.tasks_total - 1);
  return { steps, done: Math.min(done, steps.length) };
}

// each phase in the colour of its tag (PHASE_TAG): solid when delivered, lighter while being done
const PHASE_BAR: Record<string, [string, string]> = {
  intake: ["bg-slate-500", "bg-slate-300"],
  // planning: blue
  spec: ["bg-sky-500", "bg-sky-300"], spec_review: ["bg-cyan-500", "bg-cyan-300"], research: ["bg-sky-500", "bg-sky-300"],
  compliance_review: ["bg-blue-700", "bg-blue-400"], plan: ["bg-blue-500", "bg-blue-300"],
  plan_review: ["bg-indigo-500", "bg-indigo-300"], preflight: ["bg-indigo-700", "bg-indigo-400"],
  // creative: pink
  design: ["bg-pink-500", "bg-pink-300"], design_review: ["bg-rose-500", "bg-rose-300"],
  // building: purple
  dev: ["bg-violet-500", "bg-violet-300"], test: ["bg-purple-500", "bg-purple-300"], write: ["bg-violet-500", "bg-violet-300"],
  report: ["bg-violet-500", "bg-violet-300"],
  // the last step of every route: green, so only a story that got there ends its bar in green;
  // a document's review is its approval too (Founder, 08/11)
  docs_review: ["bg-emerald-500", "bg-emerald-300"], review: ["bg-emerald-500", "bg-emerald-300"], research_review: ["bg-emerald-500", "bg-emerald-300"], resolve: ["bg-emerald-500", "bg-emerald-300"],
};

const UNCOUNTED_PHASES = new Set(["intake", "review"]);

/** A step's colour in the life bar. The last step is the story's last check before delivery (QA,
 *  a document's or a design's review, a research's review: the final review is not a step), and
 *  it is always the green of success, so only a story that got there ends its bar in green
 *  (Founder, 08/11). Every other step keeps its phase's colour, to show the path it took. */
function stepColour(phase: string, i: number, total: number): string {
  if (i === total - 1) return PHASE_BAR.review[0];
  return (PHASE_BAR[phase] ?? PHASE_BAR.intake)[0];
}

const STAGE_PHASE: Record<string, string> = { SPEC: "spec", PLAN: "plan", DEV: "dev", TEST: "test", REVIEW: "review" };

function stepName(x: { phase: string; task?: number }, total: number): string {
  const name = PHASE_TAG[x.phase]?.title.split(":")[0] ?? x.phase;
  return x.task ? `${name}, tarefa ${x.task} de ${total}` : name;
}

function LifeBar({ s, running }: { s: StoryCard; running: boolean }) {
  if (s.stage === "BACKLOG" || s.stage === "CANCELLED") return null;
  const life = lifeSteps(s);
  if (!life) return null;
  const { steps, done } = life;
  const total = steps.length;
  const current = Math.min(done + 1, total);
  const now = steps[done];
  const tip = done >= total
    ? `Entregue: os ${total} passos concluídos`
    : `Passo ${current} de ${total}${now ? `: ${stepName(now, s.tasks_total)}` : ""}${running ? " (em andamento)" : " (parado)"}\n${done} ${done === 1 ? "passo concluído" : "passos concluídos"}`;
  const state = (i: number) => (i < done ? "entregue" : i === done ? (done >= total ? "entregue" : running ? "em andamento" : "parado aqui") : "a fazer");
  return (
    <div className="mt-1.5 flex items-center gap-1.5">
      {/* one bar (Founder, 27/10): what was delivered is one rounded block, each
          step in its phase's colour; the step in progress is a rounded block of its own, the same
          colour with a band flowing over it while someone works (paused, it is not shown); the
          rest is black. Every step keeps its own hover. */}
      <div className="flex h-[18px] flex-1 items-stretch gap-px rounded-full border border-slate-600/70 bg-black">
        {done > 0 && (
          <div className="flex overflow-hidden rounded-full" style={{ width: `${(100 * done) / total}%` }}>
            {steps.slice(0, done).map((x, i) => (
              <div key={`${x.phase}-${x.task ?? 0}`} title={`Passo ${i + 1} de ${total}: ${stepName(x, s.tasks_total)} · ${state(i)}`}
                className={`h-full flex-1 ${stepColour(x.phase, i, total)}`} />
            ))}
          </div>
        )}
        {steps.slice(done).map((x, j) => {
          const i = done + j;
          const live = j === 0 && running && done < total;
          return (
            <div key={`${x.phase}-${x.task ?? 0}`} title={`Passo ${i + 1} de ${total}: ${stepName(x, s.tasks_total)} · ${state(i)}`}
              style={{ width: `${100 / total}%` }}
              className={live ? `rounded-full ${stepColour(x.phase, i, total)} life-live` : ""} />
          );
        })}
      </div>
      <span className="text-[10px] tabular-nums text-slate-400" title={tip}>{current}/{total}</span>
    </div>
  );
}

// The founder's quick story, in the Backlog's first slot. Enter sends it to the Product Owner, who
// reads, classifies and files it (or opens a review chat); Esc clears. What was filed shows here
// for a few seconds, a click opens the card.
function QuickStory({ title, setTitle, reading, filed, lit, onSubmit, onOpenFiled, onDismiss }: {
  title: string; setTitle: (t: string) => void; reading: boolean; lit: boolean;
  filed: { id: string; title: string; kind: string; rewritten: boolean } | null;
  onSubmit: () => void; onOpenFiled: () => void; onDismiss: () => void;
}) {
  const typed = title.trim().length > 0;
  return (
    <form
      className={`rounded-md border px-2 py-1.5 transition-colors ${reading ? "border-sky-700/60 bg-sky-950/20"
        : lit ? "border-amber-500/60 bg-panel" : "border-dashed border-slate-700 bg-panel/40 hover:border-slate-500 focus-within:border-solid focus-within:border-slate-400 focus-within:bg-panel"}`}
      onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <div className="flex items-center gap-1.5">
        <span aria-hidden className={`shrink-0 text-sm leading-none ${lit ? "text-amber-300" : "text-slate-500"}`}>+</span>
        <input value={title} disabled={reading} aria-label="Nova história rápida"
          onChange={(e) => setTitle(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Escape") { setTitle(""); (e.target as HTMLInputElement).blur(); } }}
          placeholder={reading ? "O Product Owner está lendo…" : "Nova história rápida…"}
          className="min-w-0 flex-1 bg-transparent text-xs text-slate-100 outline-none placeholder:text-slate-500 disabled:opacity-60" />
        {typed && !reading && (
          <button type="submit" className="shrink-0 rounded bg-amber-500/90 px-1.5 py-0.5 text-[10px] font-semibold text-ink hover:bg-amber-400"
            title="O Product Owner lê o pedido, classifica e grava, ou explica por que não">Enviar ↵</button>
        )}
      </div>
      {reading && (
        <div className="mt-1 flex items-center gap-1.5 text-[10px] text-sky-300/90">
          <span className="h-2.5 w-2.5 animate-spin rounded-full border border-sky-300/80 border-t-transparent" />
          O Product Owner está lendo, classificando e gravando
        </div>
      )}
      {typed && !reading && <div className="mt-1 text-[10px] text-slate-500">Enter envia ao Product Owner · Esc limpa</div>}
      {filed && !reading && (
        <div className="mt-1 flex items-center gap-1 text-[11px] text-emerald-300">
          <button type="button" className="min-w-0 flex-1 truncate text-left hover:underline" title="O Product Owner gravou o card; clique para ver" onClick={onOpenFiled}>
            <Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{filed.id} · {filed.title} · {KIND_LABEL[filed.kind] ?? filed.kind}{filed.rewritten ? " (reescrita pelo PO)" : ""}
          </button>
          <button type="button" aria-label="Fechar" className="shrink-0 text-slate-500 hover:text-slate-300" onClick={onDismiss}><Icon name="x" className="h-3 w-3" /></button>
        </div>
      )}
    </form>
  );
}
