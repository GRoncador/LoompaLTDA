/** What the Loompas actually did on a story, the way an agent CLI shows its own run (plan 11.4):
 * the tree of phases, tasks, rounds of the tool loop, model calls and tool calls. Each line
 * carries its numbers; clicking one opens the prompt, the answer or the tool's result, which the
 * server resolves from the trace file only when asked. */
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { PhoenixStatus, StoryActivity, StoryCard, TraceDetail, TraceRun, TraceSpan } from "../types";
import { loompaName } from "../names";
import { PASS_NAME, currentRound, elapsed, nowState } from "../live";

export default function AgentTrace({ slug, id, live = false, activity = null, story = null }: { slug: string; id: string; live?: boolean; activity?: StoryActivity | null; story?: StoryCard | null }) {
  const [data, setData] = useState<TraceRun | null>(null);
  const [error, setError] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const version = useRef<string | null>(null);
  const stick = useRef(true); // the reader is at the end: keep them there as new steps arrive

  // the panel's scrolling element is the drawer's tab area, not this list
  const scroller = () => box.current?.closest(".scroll-always") as HTMLElement | null;
  const atBottom = () => {
    const el = scroller();
    return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  };

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const d = await api.storyTrace(slug, id, version.current);
        if (!alive || d.unchanged) return; // nothing was written since the last poll
        version.current = d.version;
        setData(d);
      } catch {
        if (alive) setError(true);
      }
    };
    version.current = null;
    load();
    // while a Loompa is on this story the tab follows it; a finished story is read once
    if (!live) return () => { alive = false; };
    const timer = setInterval(load, 5000);
    return () => { alive = false; clearInterval(timer); };
  }, [slug, id, live]);

  // the newest step is at the end: open at the end, and stay there while the reader is there;
  // the live block below the last step grows too, every ~2 s while the model writes
  useEffect(() => {
    const el = scroller();
    if (data && el && stick.current) el.scrollTop = el.scrollHeight;
  }, [data]);
  // whether the reader is at the end is decided when they scroll, not after the text grew under
  // them (the stream did not follow: by then the end had moved away, 27/10)
  useEffect(() => {
    const el = scroller();
    if (!el) return;
    const onScroll = () => { stick.current = atBottom(); };
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, [data !== null]);
  useEffect(() => {
    const el = scroller();
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [activity?.live_tail, activity?.tool_running, activity?.live, activity?.thinking]);
  const t = data?.totals;
  const [phoenix, setPhoenix] = useState<PhoenixStatus | null>(null);
  useEffect(() => { api.phoenix(slug).then(setPhoenix).catch(() => {}); }, [slug]);
  return (
    <div ref={box} className="space-y-2 text-xs">
      {error && <p className="text-slate-400">Não foi possível ler o registro desta história.</p>}
      {!error && !data && <p className="text-slate-400">carregando…</p>}
      {data && data.spans.length === 0 && <p className="text-slate-400">Nenhum passo registrado ainda.</p>}
      {data && t && data.spans.length > 0 && (<>
      <ol className="space-y-0.5">
        {data.spans.map((s) => (
          <li key={s.id} style={{ paddingLeft: `${Math.min(s.depth, 6) * 12}px` }}>
            <Line slug={slug} id={id} s={s} open={open === s.id} onToggle={() => setOpen(open === s.id ? null : s.id)} />
          </li>
        ))}
      </ol>
      </>)}
      {live && <LiveBlock slug={slug} id={id} activity={activity} story={story} scroller={scroller} />}
      {/* the totals stay in sight at the bottom: the top of a long trace is always scrolled away */}
      {data && t && data.spans.length > 0 && (<div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line bg-panel/95 px-1 py-1 text-[11px] text-slate-500 backdrop-blur">
        <span>
          {t.calls} consultas ao modelo{t.cuts > 0 ? ` (${t.cuts} cortadas)` : ""} · {t.tools} usos de ferramenta ·
          US$ {t.cost_usd.toFixed(4)} · modelo {dur(t.model_ms)} · ferramentas {dur(t.tool_ms)}
          {data.truncated ? " · mostrando o trecho mais recente" : ""}
        </span>
        <span className="ml-auto">do começo (topo) ao agora (fim)</span>
        {phoenix?.up && <a className="text-brand hover:underline" href={phoenix.url} target="_blank" rel="noreferrer" title={`No Phoenix, abra Sessões e filtre por ${id}`}>ver no Phoenix ↗</a>}
      </div>)}
    </div>
  );
}

function Line({ slug, id, s, open, onToggle }: { slug: string; id: string; s: TraceSpan; open: boolean; onToggle: () => void }) {
  const failed = s.status && s.status !== "ok" && s.status !== "paused";
  return (
    <>
      <button
        className={`flex w-full items-start gap-1.5 rounded px-1 py-0.5 text-left hover:bg-line/60 ${s.has_detail ? "" : "cursor-default"}`}
        onClick={() => s.has_detail && onToggle()}
        title={s.has_detail ? "abrir o que foi enviado e recebido" : undefined}
      >
        <span className="w-4 shrink-0 text-slate-600">{s.has_detail ? (open ? "▾" : "▸") : ""}</span>
        <span className="shrink-0 tabular-nums text-slate-600" title={new Date(s.start).toLocaleString("pt-BR")}>{clock(s.start)}</span>
        <span className={`shrink-0 rounded px-1 text-[9px] uppercase ${KIND[s.kind] ?? "bg-slate-800 text-slate-400"}`}>{KIND_LABEL[s.kind] ?? s.kind}</span>
        <span className="min-w-0 flex-1 break-words text-slate-300">{summary(s)}</span>
        <span className={`shrink-0 tabular-nums ${failed ? "text-red-300" : "text-slate-500"}`}>{s.status === "paused" ? "pausado" : failed ? s.status : dur(s.ms)}</span>
      </button>
      {open && <Detail slug={slug} id={id} spanId={s.id} />}
    </>
  );
}

const KIND: Record<string, string> = {
  node: "bg-violet-900/50 text-violet-200", task: "bg-emerald-900/50 text-emerald-200",
  round: "bg-slate-800 text-slate-400", llm: "bg-sky-900/50 text-sky-200", tool: "bg-amber-900/50 text-amber-200",
};
const KIND_LABEL: Record<string, string> = { node: "fase", task: "tarefa", round: "rodada", llm: "modelo", tool: "ferramenta" };

/** The line of each kind, with the numbers that explain it. */
function summary(s: TraceSpan): string {
  const a = s.attrs ?? {};
  if (s.kind === "llm") {
    const model = String(a.model ?? "?").split("/").pop();
    const parts = [
      `${loompaName(String(a.agent ?? ""))} · ${model}${a.responded ? ` → ${a.responded}` : ""}`,
      `entrada ${k(a.input_tokens)}${a.cached_tokens ? ` (cache ${k(a.cached_tokens)})` : ""}`,
      `saída ${k(a.output_tokens)}${a.reasoning_tokens ? ` (raciocínio ${k(a.reasoning_tokens)})` : ""}`,
      a.cost_usd ? `US$ ${Number(a.cost_usd).toFixed(4)}` : "",
      a.finish_reason && a.finish_reason !== "stop" ? `fim: ${a.finish_reason}` : "",
      a.cuts ? `${a.cuts} corte(s)` : "",
      (s.attempts ?? []).filter((x) => x.outcome !== "ok").length ? `${(s.attempts ?? []).filter((x) => x.outcome !== "ok").length} tentativa(s) antes` : "",
    ];
    return parts.filter(Boolean).join(" · ");
  }
  if (s.kind === "tool") {
    const args = Object.entries((a.args ?? {}) as Record<string, unknown>)
      .map(([key, v]) => `${key}=${String(v).replace(/\n/g, " ").slice(0, 40)}`).join(" ");
    const flags = [a.ok === false ? `erro: ${a.error ?? ""}` : "", a.repeat ? "repetida" : "", a.note ? "aviso do LoopGuard" : ""].filter(Boolean);
    return [`${s.name} ${args}`.trim(), a.chars ? `${k(a.chars)} caracteres` : "", ...flags].filter(Boolean).join(" · ");
  }
  if (s.kind === "task") return [`${s.name}`, a.text, a.origin ? `(${a.origin})` : "", a.outcome].filter(Boolean).join(" · ");
  if (s.kind === "node") return [s.name, a.tier, a.next ? `→ ${a.next}` : ""].filter(Boolean).join(" · ");
  return [s.name, a.label].filter(Boolean).join(" · ");
}

/** The prompt, the answer and the tool result of one span, fetched on demand. */
function Detail({ slug, id, spanId }: { slug: string; id: string; spanId: string }) {
  const [d, setD] = useState<TraceDetail | null>(null);
  useEffect(() => { api.storyTraceSpan(slug, id, spanId).then(setD).catch(() => setD(null)); }, [slug, id, spanId]);
  if (!d) return <p className="px-6 py-1 text-[11px] text-slate-500">carregando…</p>;
  return (
    <div className="my-1 space-y-2 rounded-md border border-line bg-ink/60 p-2">
      {d.error && <pre className="scroll-thin max-h-72 overflow-auto whitespace-pre-wrap break-words rounded border border-red-900/60 bg-red-950/30 p-1.5 font-mono text-[11px] text-red-200">{d.error}</pre>}
      {d.kind === "task" && d.failed && typeof d.attrs.outcome === "string" && (
        <p className="text-[11px] text-amber-200">A tarefa terminou como “{OUTCOME[d.attrs.outcome] ?? d.attrs.outcome}”. Os passos dela, logo abaixo desta linha, mostram cada consulta e ferramenta.</p>
      )}
      {(d.attempts ?? []).filter((t) => t.outcome && t.outcome !== "ok").map((t, i) => (
        <div key={i} className="space-y-1 rounded border border-red-900/50 bg-red-950/20 p-1.5">
          <div className="text-[11px] text-red-200">
            tentativa com {String(t.model ?? "?").split("/").pop()}: {TRY[t.outcome ?? ""] ?? t.outcome}
            {t.status ? ` · código ${t.status}` : ""}{t.output_tokens ? ` · ${k(t.output_tokens)} tokens escritos` : ""}{t.ms ? ` · ${dur(t.ms)}` : ""}
          </div>
          {t.error && <pre className="scroll-thin max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] text-red-300">{t.error}</pre>}
          {t.reasoning_tail && <Written title="o que estava pensando antes de parar" text={t.reasoning_tail} tone="italic text-slate-400" />}
          {t.tail && <Written title="o que estava escrevendo antes de parar" text={t.tail} tone="text-slate-300" />}
        </div>
      ))}
      {d.messages.length > 0 && <Part title={`enviado (${d.messages.length} mensagens)`} items={d.messages} collapsed />}
      {d.thought?.content && <Written title="o que pensou" text={d.thought.content} tone="italic text-slate-400" whole />}
      {d.response && <Part title="resposta" items={[d.response]} />}
      {d.result && <Part title="resultado da ferramenta" items={[d.result]} />}
      {Object.keys(d.attrs ?? {}).length > 0 && (
        <details>
          <summary className="cursor-pointer text-[10px] uppercase tracking-wide text-slate-500">detalhes técnicos</summary>
          <pre className="scroll-thin mt-1 overflow-x-auto font-mono text-[10px] text-slate-400">{JSON.stringify(d.attrs, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}

function Written({ title, text, tone, whole = false }: { title: string; text: string; tone: string; whole?: boolean }) {
  return (
    <details open>
      <summary className="cursor-pointer text-[10px] uppercase tracking-wide text-slate-500">{title}</summary>
      <pre className={`scroll-thin mt-1 max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] ${tone}`}>{whole ? "" : "…"}{text}</pre>
    </details>
  );
}

const TRY: Record<string, string> = {
  error: "erro", cut: "resposta cortada no limite de tamanho", loop: "entrou em repetição e foi cortada", storm: "pediu ferramentas demais de uma vez",
  timeout: "não respondeu a tempo", quota: "sem crédito ou cota", gone: "modelo indisponível", refused: "recusou",
};
const OUTCOME: Record<string, string> = { unfinished: "não concluída", blocked: "parada com pergunta", paused: "pausada", limit: "no limite de passos" };

function Part({ title, items, collapsed = false }: { title: string; items: TraceDetail["messages"]; collapsed?: boolean }) {
  return (
    <details open={!collapsed}>
      <summary className="cursor-pointer text-[10px] uppercase tracking-wide text-slate-500">{title}</summary>
      <div className="mt-1 space-y-1.5">
        {items.map((m, i) => (
          <div key={i}>
            <div className="text-[10px] text-slate-500">{ROLE[m.role] ?? m.role}{m.name ? ` · ${m.name}` : ""}</div>
            {m.content && <pre className="scroll-thin max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] text-slate-300">{m.content}</pre>}
            {m.tool_calls.map((c, n) => (
              <pre key={n} className="scroll-thin overflow-x-auto font-mono text-[11px] text-emerald-300">→ {c.name} {JSON.stringify(c.arguments)}</pre>
            ))}
          </div>
        ))}
      </div>
    </details>
  );
}

const ROLE: Record<string, string> = { system: "instruções", user: "pedido", assistant: "modelo", tool: "ferramenta" };

/** The wall clock of a span, in the founder's timezone: the trace stores UTC. */
function clock(iso: string): string {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "" : d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function k(n: unknown): string {
  const v = Number(n ?? 0);
  return v >= 1000 ? `${(v / 1000).toFixed(1)}k` : String(v);
}

function dur(ms: unknown): string {
  const s = Number(ms ?? 0) / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m${String(Math.floor(s % 60)).padStart(2, "0")}s` : `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}m`;
}

const PHASE_NAME: Record<string, string> = {
  intake: "Triagem", spec: "Especificação", spec_review: "Revisão de requisitos", compliance_review: "Revisão de dados pessoais",
  design: "Design", design_review: "Revisão de design", plan: "Planejamento", plan_review: "Revisão do plano",
  preflight: "Pré-voo", dev: "Desenvolvimento", test: "Testes", review: "Revisão final", write: "Redação",
  docs_review: "Revisão do documento", research: "Pesquisa", report: "Relatório", research_review: "Revisão da pesquisa",
};

/** The present, below the last finished step, the way an agent CLI shows its run (Founder,
 * 27/10): where the story is (phase › task), who is on it and on which model, what the model is
 * doing right now, and the text it is writing as it arrives (thinking, answer or a tool's
 * arguments). Nothing here is stored: it comes from the panel's live channel. */
function LiveBlock({ slug, id, activity, story, scroller }: { slug: string; id: string; activity: StoryActivity | null; story: StoryCard | null; scroller: () => HTMLElement | null }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const a = activity;
  // opened in the middle of a call: what it wrote before this window was open, once
  const [early, setEarly] = useState<{ since?: string; text: [string, string][]; output?: string } | null>(null);
  const running = a?.tool_running?.tool ?? "";
  useEffect(() => {
    if (!a?.live && !running) { setEarly(null); return; }
    api.storyLive(slug, id).then((r) => setEarly({ since: r.call?.since, text: r.call?.text ?? [], output: r.tool?.output ?? "" })).catch(() => {});
  }, [slug, id, a?.call_since, a?.live, running]);
  // the terminal of the tool running now, as it writes (27/10)
  const output = running ? (a?.tool_running?.output || early?.output || "") : "";
  const pieces: [string, string][] = a?.live
    ? (a.live_text?.length ? a.live_text : early?.text ?? [])
    : output ? [["terminal", output]] : [];
  // the stream scrolls inside its own box, at most half of the backstage's height; it follows
  // the end while the reader is there and stops following once they scroll up to read (27/10)
  const box = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const [maxH, setMaxH] = useState(320);
  useEffect(() => {
    const el = scroller();
    if (el) setMaxH(Math.max(160, Math.floor(el.clientHeight / 2)));
  }, [scroller]);
  const size = pieces.reduce((n, p) => n + p[1].length, 0);
  useEffect(() => {
    const el = box.current;
    if (el && follow.current) el.scrollTop = el.scrollHeight;
  }, [size]);
  const where = [
    story?.phase ? PHASE_NAME[story.phase] ?? story.phase : "",
    a?.task ? `Tarefa ${a.task}${story?.tasks_total ? `/${story.tasks_total}` : ""}${(a.pass_no ?? 1) > 1 ? ` (passada ${a.pass_no})` : ""}${a.task_text ? `: ${a.task_text}` : ""}` : "",
  ].filter(Boolean).join(" › ");
  const st = nowState(a, now);
  const round = currentRound(a);
  const who = a?.model_agent ? loompaName(a.model_agent) : a?.last_agent ? loompaName(a.last_agent) : "";
  const model = a?.live && a.model ? String(a.model).split("/").pop() : "";
  return (
    <div className="mt-2 space-y-1 rounded-md border border-emerald-800/50 bg-emerald-950/20 p-2">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px]">
        <span className="flex items-center gap-1 font-semibold text-emerald-300"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />agora</span>
        {where && <span className="min-w-0 break-words text-slate-300">{where}</span>}
        {round > 0 && <span className="rounded bg-slate-800 px-1 text-slate-300" title="A rodada em que a tarefa (ou a etapa) está: cada rodada é uma resposta do modelo e as ferramentas que ela pediu">Rodada {round}{a?.pass_label && PASS_NAME[a.pass_label] ? ` · ${PASS_NAME[a.pass_label]}` : ""}</span>}
      </div>
      {st ? (
        <div className="flex flex-wrap items-center gap-x-2 text-[11px]">
          <span className="text-slate-500">{clockNow(now)}</span>
          <span className={`rounded px-1 text-[9px] uppercase ${st.kind === "tool" ? KIND.tool : KIND.llm}`}>{st.kind === "tool" ? "ferramenta" : "modelo"}</span>
          {who && <span className="text-slate-400">{who}{model ? ` · ${model}` : ""}</span>}
          <span className="text-slate-100">{st.text}</span>
          {a?.live && a.call_since && <span className="text-slate-500">· {elapsed(a.call_since, now)}</span>}
        </div>
      ) : (
        <div className="text-[11px] text-slate-500">{a?.detail && /conferindo|verificando|rodando/.test(a.detail)
          ? a.detail.replace(/^T\d+:\s*/, "")  // a check of the factory between two passes (SP-032)
          : "entre um passo e outro: o próximo aparece aqui assim que começar"}</div>
      )}
      {pieces.length > 0 && (
        <div ref={box} className="scroll-thin overflow-y-auto pr-1" style={{ maxHeight: maxH }}
          onScroll={(e) => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24; }}>
          {pieces.map(([kind, text], i) => (
            <div key={i} className="mb-1">
              {kind.startsWith("tool:") && <div className="text-[10px] uppercase tracking-wide text-emerald-500/80">→ {kind.slice(5)}</div>}
              {kind === "terminal" && <div className="text-[10px] uppercase tracking-wide text-amber-400/80">terminal</div>}
              <pre className={`whitespace-pre-wrap break-words text-[11px] leading-snug ${kind === "thinking" ? "italic text-slate-400" : kind.startsWith("tool:") ? "font-mono text-emerald-300" : kind === "terminal" ? "rounded bg-black/60 p-1 font-mono text-slate-300" : "text-slate-200"}`}>
                {text}{i === pieces.length - 1 && <span className="animate-pulse text-emerald-400">▍</span>}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function clockNow(ms: number): string {
  return new Date(ms).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
