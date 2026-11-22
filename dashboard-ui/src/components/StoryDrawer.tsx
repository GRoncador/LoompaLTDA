import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { MARKERS, MarkerBadge, markerHint } from "./MarkerBadge";
import { Drawer, Row } from "./AgentDrawer";
import LoompaFigure, { ROLE_NAME } from "./LoompaFigure";
import Markdown from "./Markdown";
import AgentTrace from "./AgentTrace";
import { Icon } from "./Icon";
import { openPreview, previewError, PreviewLink } from "./TestMenu";
import { released } from "./Kanban";
import type { PlanShare, StoryActivity, StoryCard, StoryLoops } from "../types";
import { planLine } from "../costSplit";
import { busyNow, hm } from "../live";

type Tab = "details" | "spec" | "plan" | "tasks" | "research" | "diff" | "log" | "agent";
type Diff = { source: "branch" | "merged" | "none"; ref: string; stat: string; diff: string };

export default function StoryDrawer({ slug, id, onClose, onOpenSprint, onOpenDesign, onOpenStory, stories, live }: { slug: string; id: string; onClose: () => void; onOpenSprint: (id: string) => void; onOpenDesign: (id: string) => void; onOpenStory?: (id: string) => void; stories?: Map<string, StoryCard>; live?: StoryActivity | null }) {
  const [data, setData] = useState<any>(null);
  // the card's details first, then the order Spec Kit writes them in: what, how, the steps (plan 11.2)
  const [tab, setTab] = useState<Tab>("details");
  const [diff, setDiff] = useState<Diff | null>(null);
  useEffect(() => {
    api.story(slug, id)
      .then(setData)
      .catch(() => setData(null));
  }, [slug, id]);
  useEffect(() => {
    if (tab === "diff" && !diff) api.storyDiff(slug, id).then(setDiff).catch(() => setDiff({ source: "none", ref: "", stat: "", diff: "" }));
  }, [tab, diff, slug, id]);
  if (!data) return <Drawer title={id} onClose={onClose}><p className="text-sm text-slate-400">carregando…</p></Drawer>;
  const s = data.story, st = data.state;
  // a research story ends in a report, not in code: no spec/plan/tasks to browse
  const tabs: Tab[] = st.kind === "research" ? ["details", "research", "log", "agent"] : ["details", "spec", "plan", "tasks", "diff", "log", "agent"];
  // how the Product Owner read the request that became this card (ADR-0017)
  const triage = st.extra?.po_triage ?? null;
  const act = data.activity ?? null;
  const cap = Number(s.cost_limit ?? data.story_cap_usd ?? 0); // the forecast's limit (story_cap.py)
  // the limit counts the dollars paid and each plan's share of its price (ADR-0088)
  const overCap = cap > 0 && Number(data.story?.cost_counted_usd ?? data.usage?.cost_usd ?? 0) >= cap;
  // same rule as the card: what holds it is anything not delivered or test-approved, plus what the gate reports
  const open = !["DONE", "CANCELLED"].includes(s.stage);
  const unreleased = open ? (s.depends_on ?? []).filter((d: string) => !released(stories?.get(d))) : [];
  const blockers: string[] = open ? [...new Set([...(s.waiting?.gone ?? []), ...(s.waiting?.pending ?? []), ...(s.waiting?.chain ?? []), ...unreleased])] : [];
  const notes: string[] = st.founder_notes ?? [];
  const original: string = triage?.original ?? "";
  // only while the delivery waits for the founder: the Inspector passed it and nobody edits it (ADR-0047)
  const testable = s.stage === "AWAITING_FOUNDER" && ["delivery", "waiver"].includes(s.blocked_reason);
  return (
    <Drawer title={`${s.id} · ${s.title}`} onClose={onClose} fill>
      {/* one line of status and the tabs stay put; the active tab gets the whole column */}
      <div className="flex shrink-0 flex-wrap items-center gap-1.5 text-xs text-slate-400">
        <span className="chip bg-slate-800 text-slate-200">{s.stage}</span>
        {act?.stage_since && <span>há {ago(act.stage_since)}</span>}
        {s.tasks_total > 0 && <span className="tabular-nums">· {s.tasks_done}/{s.tasks_total} tarefas</span>}
        {s.blocked_reason && <span className="text-amber-200">· esperando você</span>}
      </div>
      <div className="mt-3 flex shrink-0 gap-1 border-b border-line text-xs">
        {tabs.map((t) => (
          <button key={t} onClick={() => setTab(t)} title={TAB_HINT[t]} className={`px-3 py-1.5 ${tab === t ? "border-b-2 border-brand text-brand" : "text-slate-400"}`}>{TAB_LABEL[t] ?? t + ".md"}</button>
        ))}
      </div>
      <div className="scroll-always mt-3 min-h-0 flex-1 pr-1">
        {tab === "details" ? (
          <div className="space-y-2 text-sm">
            <Row k="Etapa" v={
              <span className="flex flex-wrap items-center gap-1">
                <span className="chip bg-slate-800 text-slate-200">{s.stage}</span>
                {act?.stage_since && <span className="text-slate-400">há {ago(act.stage_since)}</span>}
                {act?.detail && <span className="text-slate-400">· {act.detail}</span>}
              </span>
            } />
            <Row k="Classificação" v={`${KIND_LABEL[st.kind] ?? st.kind} · ${COMPLEXITY_LABEL[st.complexity] ?? st.complexity ?? "padrão"}${s.epic ? ` · grupo ${s.epic}` : ""}`} />
            <Row k="Épico" v={<EpicPicker slug={slug} story={s} />} />
            {st.markers && st.markers.length > 0 && (
              <Row k="Marcadores de risco" v={
                <span className="flex flex-wrap gap-1">
                  {st.markers.map((m: string) => (
                    <span key={m} className="chip inline-flex items-center gap-1 bg-slate-800 text-slate-200" title={markerHint(m)}>
                      <MarkerBadge marker={m} size={14} />{MARKERS[m]?.label ?? m}
                    </span>
                  ))}
                </span>
              } />
            )}
            {st.extra?.design && <Row k="Telas" v={
              <button className="chip bg-fuchsia-900/50 text-fuchsia-200 hover:bg-fuchsia-800/60" onClick={() => onOpenDesign(id)}>
                <Icon name="palette" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" /> {st.extra.design.approved ? `aprovadas (rodada ${st.extra.design.approved})` : `em desenho · modo ${st.extra.design.mode === "full" ? "completo" : "leve"}`}
              </button>
            } />}
            {s.tasks_total > 0 && <Row k="Tarefas do plano" v={
              <span className="flex items-center gap-2">
                <span className="h-1.5 w-32 overflow-hidden rounded-full bg-slate-800">
                  <span className="block h-full rounded-full bg-emerald-500" style={{ width: `${Math.min(100, (100 * s.tasks_done) / s.tasks_total)}%` }} />
                </span>
                <span className="tabular-nums text-slate-300">{s.tasks_done}/{s.tasks_total} concluídas</span>
              </span>
            } />}
            {data.sprints?.length > 0 && <Row k="Sprints" v={<span className="flex flex-wrap gap-1">{data.sprints.map((sp: string) => <button key={sp} className="chip bg-sky-900/50 text-sky-200 hover:bg-sky-800/60" title="abrir em Entregas › Sprints" onClick={() => onOpenSprint(sp)}>{sp}</button>)}</span>} />}
            <Row k="Custo" v={
              <span className={overCap ? "text-amber-400" : ""}>
                US$ {Number(data.usage?.cost_usd ?? 0).toFixed(4)} · {data.usage?.calls ?? 0} consultas
                {(s.cost_counted_usd ?? 0) > Number(data.usage?.cost_usd ?? 0) + 0.00005 ? ` · US$ ${Number(s.cost_counted_usd).toFixed(4)} contados no limite, com a parte do preço do plano` : ""}
                {s.cost_review_usd ? ` · inclui US$ ${s.cost_review_usd.toFixed(4)} de pareceres da fábrica (fora do limite)` : ""}
                {s.cost_typical != null && (s.cost_basis?.stories ?? 0) > 0 ? ` · parecidas custam em geral US$ ${s.cost_typical.toFixed(2)}` : ""}
                {cap > 0 ? ` · para e pergunta acima de US$ ${cap.toFixed(2)}${overCap ? " (atingido)" : ""}` : ""}
              </span>
            } />
            {(s.cost_split?.plans ?? []).length > 0 && <Row k="Custo por forma de pagamento" v={
              <span className="flex flex-col gap-0.5 text-slate-300">
                <span>Via API (pago por chamada): US$ {s.cost_split!.api_usd.toFixed(4)} em {s.cost_split!.api_calls} consultas</span>
                {s.cost_split!.plans.map((p: PlanShare) => <span key={p.key}>Plano {planLine(p)}</span>)}
              </span>
            } />}
            {data.busy_ms > 0 && <Row k="Tempo rodando" v={<span title="Modelo e ferramentas trabalhando nesta história, desde o começo, sem pausas, esperas, perguntas a você ou o computador dormindo">{hm(busyNow(data.busy_ms, act, Date.now(), !!act?.live || !!act?.tool_running))} de modelo e ferramentas</span>} />}
            <Row k="Retrabalho" v={<Loops loops={data.loops} tier={s.current_tier} />} />
            {act?.model && <Row k="Modelo atual" v={<code className="text-xs">{act.model}</code>} />}
            {(s.depends_on ?? []).length > 0 && <Row k={blockers.length ? "Bloqueada por" : "Depende de"} v={<span className="flex flex-wrap items-center gap-1.5">{(s.depends_on ?? []).map((d: string) => {
              const held = blockers.includes(d);
              return (
                <button key={d} type="button" className={`chip hover:underline ${held ? "bg-red-900/70 text-red-200" : "border border-red-400/70 bg-transparent font-normal text-red-300"}`}
                  title={held ? `${d} ainda não está concluída nem com teste aprovado. Abrir ${d}` : `${d} já está liberada para desenvolvimento. Abrir ${d}`}
                  onClick={() => onOpenStory?.(d)}>
                  <Icon name={held ? "lock" : "unlock"} className="mr-1 inline h-3 w-3 align-[-1px]" />{d}
                </button>
              );
            })}{blockers.length && s.waiting?.label ? <span className="text-red-300">· {s.waiting.label}</span> : null}</span>} />}
            {stories?.get(id)?.sprint_id && !["DONE", "CANCELLED", "BACKLOG"].includes(s.stage) && <Row k="No sprint" v={<Later slug={slug} id={id} />} />}
            {stories?.get(id)?.sprint_id && !["DONE", "CANCELLED", "BACKLOG", "AWAITING_FOUNDER"].includes(s.stage) && <Row k="Orientar" v={<Word slug={slug} id={id} waiting={data?.word_waiting ?? ""} />} />}
            {s.blocked_reason && <Row k="Esperando você" v={<span className="text-amber-200">{BLOCKED_LABEL[s.blocked_reason] ?? s.blocked_reason}</span>} />}
            {testable && <Row k="Testar" v={<TestThis slug={slug} id={s.id} />} />}
            {st.qa_verdict && <Row k="Veredito do Revisor" v={
              <span className={st.qa_verdict === "FAIL" ? "text-red-300" : st.qa_verdict === "CONCERNS" ? "text-orange-200" : "text-slate-200"}>
                {QA_LABEL[st.qa_verdict] ?? st.qa_verdict}
                {(st.qa_findings ?? []).length > 0 && (
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-400">
                    {(st.qa_findings ?? []).map((f: any, i: number) => <li key={i}>{f.id ? `${f.id} · ` : ""}{f.severity ? `${f.severity}: ` : ""}{f.text}</li>)}
                  </ul>
                )}
              </span>
            } />}
            {s.branch && <Row k="Branch" v={<code className="text-xs">{s.branch}</code>} />}
            {s.pr_url && <Row k="Pull request" v={<a className="text-brand hover:underline" href={s.pr_url} target="_blank" rel="noreferrer">{s.pr_url}</a>} />}
            {s.priority_pinned && s.stage === "BACKLOG" && <Row k="Prioridade" v={<><Icon name="pin" className="mr-1 inline h-3 w-3 align-[-1px]" /> fixada por você: o Product Owner não move este card</>} />}
            {notes.length > 0 && <Row k="Suas orientações" v={<ul className="list-disc pl-4">{notes.map((n: string, i: number) => <li key={i} className="whitespace-pre-wrap">{n}</li>)}</ul>} />}
            {triage?.rewritten && original && !notes.includes(original) && <Row k="Texto original" v={<span className="whitespace-pre-wrap text-slate-400">{original}</span>} />}
            {triage?.forced && <Row k="Objeção do PO" v={<span className="text-amber-200">Gravado por decisão sua. {triage.objection}</span>} />}
            {triage && !triage.forced && triage.reason && <Row k="Nota do PO" v={<span className="text-slate-400">{triage.reason}</span>} />}
            {st.delivery_summary && <Row k="Entrega" v={st.delivery_summary} />}
          </div>
        ) : tab === "diff" ? (
          <DiffView diff={diff} />
        ) : tab === "log" ? (
          <History history={data.history ?? []} commits={data.commits ?? []} />
        ) : tab === "agent" ? (
          <AgentTrace slug={slug} id={id} live={["SPEC", "PLAN", "DEV", "TEST", "REVIEW"].includes(s.stage)}
            activity={live ?? stories?.get(id)?.activity ?? null} story={stories?.get(id) ?? null} />
        ) : (
          <Markdown text={data.docs?.[tab] ?? ""} />
        )}
      </div>
    </Drawer>
  );
}

const TAB_LABEL: Record<string, string> = { details: "detalhes", diff: "mudanças", log: "histórico", agent: "bastidores" };

const TAB_HINT: Record<string, string> = {
  details: "Etapa, custo, tentativas, dependências e as notas do Product Owner",
  spec: "O que a história precisa entregar", plan: "Como o Arquiteto decidiu fazer",
  tasks: "A lista de tarefas e o que já foi feito", research: "O relatório da pesquisa",
  diff: "O código que esta história mudou", log: "O que aconteceu em cada etapa",
  agent: "Bastidores: cada consulta ao modelo e cada ferramenta usada, com o que foi enviado e recebido",
};

const KIND_LABEL: Record<string, string> = {
  feature: "funcionalidade",
  bugfix: "correção",
  research: "pesquisa",
  debt: "débito técnico",
  infra: "infraestrutura",
  design: "design / UX",
  security: "segurança",
  docs: "documentação",
  upkeep: "manutenção",
};
const COMPLEXITY_LABEL: Record<string, string> = { SIMPLE: "simples", STANDARD: "padrão", COMPLEX: "complexa" };
/** Opens this delivery on localhost, from its own folder, before the founder decides. */
export function TestThis({ slug, id }: { slug: string; id: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [url, setUrl] = useState("");
  const go = async () => {
    setBusy(true); setError("");
    try { setUrl(await openPreview(slug, id)); } catch (e) { setError(previewError(e)); } finally { setBusy(false); }
  };
  return (
    <span className="flex flex-wrap items-center gap-2">
      <button className="btn-ghost text-xs" disabled={busy} onClick={go} title="Sobe esta entrega no seu computador e abre numa aba nova; para sozinha quando você decidir">
        <Icon name="flask" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{busy ? "abrindo…" : "Testar esta entrega"}
      </button>
      {error && <span className="text-slate-300">{error}</span>}
      {url && <span className="w-full"><PreviewLink url={url} /></span>}
    </span>
  );
}

const BLOCKED_LABEL: Record<string, string> = { delivery: "revisar a entrega", question: "responder uma dúvida", waiver: "decidir sobre um risco", dependency: "uma dependência saiu", cost_cap: "liberar mais custo", persistent_failure: "decidir depois de três tentativas", conflict: "resolver um conflito", stack: "decidir sobre a stack" };
const QA_LABEL: Record<string, string> = { PASS: "aprovada", CONCERNS: "aprovada com ressalvas", FAIL: "reprovada", WAIVED: "achado sério: decisão sua" };

function ago(iso: string): string {
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (s < 60) return `${Math.round(s)} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}`;
}

type Step = { id: number; at: string; node: string; stage: string; role: string; summary: string };

/** "Deixar para depois" on a story of the running sprint (finding 157, 27/10): back to the
 * backlog, out of the sprint. Refused while a Loompa is on it: pause the line first. */
function Later({ slug, id }: { slug: string; id: string }) {
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (!window.confirm(`Deixar ${id} para depois?\n\nEla sai do sprint e volta ao backlog. O que já foi feito fica guardado na pasta dela, e uma pergunta que ela tinha para você é retirada.`)) return;
    setBusy(true); setMsg(null);
    try { await api.withdraw(slug, id); setMsg("Voltou ao backlog."); }
    catch (e) { setMsg(String(e).replace(/^Error: \d+ /, "").replace(/^\{"detail":"(.*)"\}$/, "$1")); }
    finally { setBusy(false); }
  };
  return (
    <span className="flex flex-wrap items-center gap-2">
      <button className="btn-ghost px-2 py-0.5 text-xs" disabled={busy} onClick={go} title="Tira a história do sprint em andamento e devolve ao backlog">Deixar para depois</button>
      {msg && <span className="text-xs text-slate-400">{msg}</span>}
    </span>
  );
}

/** "Falar com esta história" (S-001, finding 349): the founder's word to a story with no open
 * note. It stops at its next step with a note quoting the word; the Master reads it and the
 * founder confirms what it understood, as for any instruction. */
function Word({ slug, id, waiting }: { slug: string; id: string; waiting: string }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const left = msg === "sent" || !!waiting;
  const send = async () => {
    setBusy(true); setMsg(null);
    try { await api.leaveWord(slug, id, text); setMsg("sent"); setOpen(false); setText(""); }
    catch (e) { setMsg(String(e).replace(/^Error: \d+ /, "").replace(/^\{"detail":"(.*)"\}$/, "$1")); }
    finally { setBusy(false); }
  };
  return (
    <span className="block space-y-1">
      {left && <span className="block text-xs text-amber-200">Orientação guardada: a história para no próximo passo e abre uma nota para você confirmar o que entendi.</span>}
      {!open ? (
        <button className="btn-ghost px-2 py-0.5 text-xs" onClick={() => setOpen(true)} title="A história para no próximo passo, sem perder o que está em andamento, e abre uma nota com o que você escreveu">Falar com esta história</button>
      ) : (
        <span className="block space-y-1">
          <textarea className="w-full rounded border border-line bg-transparent p-2 text-xs" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="O que você quer que mude nesta história?" />
          <span className="flex gap-2">
            <button className="btn-primary px-2 py-0.5 text-xs" disabled={busy || text.trim().length < 3} onClick={send}>Enviar</button>
            <button className="btn-ghost px-2 py-0.5 text-xs" disabled={busy} onClick={() => setOpen(false)}>Cancelar</button>
          </span>
        </span>
      )}
      {msg && msg !== "sent" && <span className="text-xs text-slate-400">{msg}</span>}
    </span>
  );
}

/** Every way the story went back (Founder, 27/10): the rework total, one chip per kind, and the
 * loops one by one in the order they happened, so its evolution reads at a glance. */
function Loops({ loops, tier }: { loops?: StoryLoops | null; tier: string }) {
  if (!loops || loops.kinds.length === 0) return <span className="text-slate-400">nenhuma volta até agora</span>;
  const time = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  return (
    <span className="block space-y-1.5">
      <span className="flex flex-wrap items-center gap-1">
        <span className={`chip ${loops.rework >= 6 ? "bg-red-900/60 text-red-200" : loops.rework >= 3 ? "bg-amber-900/60 text-amber-200" : "bg-slate-800 text-slate-200"}`}>
          ↻ {loops.rework} {loops.rework === 1 ? "retrabalho" : "retrabalhos"}
        </span>
        {tier === "tier1" && <span className="text-xs text-red-300">agora nos modelos mais fortes (tier 1)</span>}
      </span>
      <span className="flex flex-wrap gap-1">
        {loops.kinds.map((k) => (
          <span key={k.key} className={`chip text-[11px] ${k.rework ? "bg-slate-800 text-slate-200" : "border border-line bg-transparent font-normal text-slate-400"}`}
            title={k.rework ? "Conta como retrabalho" : "Não conta como retrabalho: não foi trabalho refeito"}>
            {k.count}× {k.label}
          </span>
        ))}
      </span>
      {(loops.events ?? []).length > 0 && (
        <details>
          <summary className="cursor-pointer text-xs text-slate-400">ver cada volta, na ordem ({loops.events!.length})</summary>
          <ol className="mt-1 space-y-0.5 text-xs">
            {loops.events!.map((e, i) => (
              <li key={i} className="flex gap-2">
                <span className="w-24 shrink-0 tabular-nums text-slate-500">{time(e.at)}</span>
                <span className={loops.kinds.find((k) => k.key === e.kind)?.rework ? "text-slate-200" : "text-slate-400"}>{e.text}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </span>
  );
}

/** What happened at each step, said by who did it (11.3), oldest first and the newest at the
 * end, like the backstage (Founder, 27/10): the tab opens scrolled to the end, at what just
 * happened. The saved versions come first, in the order they were saved. */
function History({ history, commits }: { history: Step[]; commits: string[] }) {
  const steps = history;
  const saved = commits;
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = end.current?.closest(".scroll-always") as HTMLElement | null;
    if (el) el.scrollTop = el.scrollHeight;
  }, [history.length]);
  const day = (iso: string) => new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  const time = (iso: string) => new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return (
    <div className="space-y-3 text-xs">
      {saved.length > 0 && (
        <div>
          <div className="mb-1 text-slate-500">Versões salvas (na ordem em que foram salvas)</div>
          <ul className="space-y-0.5 text-slate-300">{saved.map((c, i) => <li key={i}><Icon name="check" className="mr-1 inline h-3 w-3 align-[-1px]" />{c}</li>)}</ul>
        </div>
      )}
      {steps.length === 0 ? <p className="text-slate-400">Nada aconteceu ainda.</p> : (
        <ol className="space-y-1.5">
          {steps.map((h, i) => (
            <li key={h.id} className="flex gap-2">
              <span className="w-16 shrink-0 text-right tabular-nums text-slate-500" title={new Date(h.at).toLocaleString("pt-BR")}>
                {i === 0 || day(steps[i - 1].at) !== day(h.at) ? `${day(h.at)} ` : ""}{time(h.at)}
              </span>
              <LoompaFigure role={h.role} />
              <span className="min-w-0">
                {h.role !== "founder" && <span className="text-slate-400">{ROLE_NAME[h.role] ?? h.role}: </span>}
                <span className="text-slate-200">{h.summary}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
      <div ref={end} />
    </div>
  );
}

/** The story's changes, coloured like a terminal diff: what it adds, removes and where. */
function DiffView({ diff }: { diff: Diff | null }) {
  if (!diff) return <p className="text-xs text-slate-400">carregando…</p>;
  if (diff.source === "none" || !diff.diff) return <p className="text-xs text-slate-400">Nenhuma mudança de código ainda.</p>;
  const tone = (l: string) =>
    l.startsWith("+++") || l.startsWith("---") || l.startsWith("diff --git") ? "text-slate-200 font-semibold"
      : l.startsWith("+") ? "bg-emerald-950/60 text-emerald-200"
      : l.startsWith("-") ? "bg-red-950/60 text-red-200"
      : l.startsWith("@@") ? "text-sky-300"
      : "text-slate-400";
  return (
    <div className="space-y-2">
      <p className="text-[11px] text-slate-500">{diff.source === "merged" ? `integrada na versão principal (${diff.ref})` : `em andamento no branch ${diff.ref}`}</p>
      {diff.stat && <pre className="whitespace-pre-wrap font-mono text-[11px] text-slate-400">{diff.stat}</pre>}
      <pre className="overflow-x-auto font-mono text-[11px] leading-snug">
        {diff.diff.split("\n").map((l, i) => <div key={i} className={`whitespace-pre px-1 ${tone(l)}`}>{l || " "}</div>)}
      </pre>
    </div>
  );
}

/** ADR-0068: the card's product epic, outside any, or undecided; the Product Owner writes it. */
function EpicPicker({ slug, story }: { slug: string; story: { id: string; stage: string; epic_id?: string; epic_fit?: string; epic_why?: string } }) {
  const [epics, setEpics] = useState<{ id: string; name: string; status: string }[]>([]);
  const [cur, setCur] = useState({ epic_id: story.epic_id ?? "", epic_fit: story.epic_fit ?? "", epic_why: story.epic_why ?? "" });
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.product(slug).then((v) => setEpics(v.epics)).catch(() => {}); }, [slug]);
  const open = epics.filter((e) => ["later", "next", "running", "measuring"].includes(e.status));
  const value = cur.epic_id || (cur.epic_fit === "outside" ? "outside" : "");
  const named = epics.find((e) => e.id === cur.epic_id);
  const closed = ["DONE", "CANCELLED"].includes(story.stage);
  return (
    <span className="flex flex-wrap items-center gap-1">
      <select className="rounded border border-line bg-ink px-1 py-0.5 text-xs" value={value} disabled={closed} onChange={(e) => {
        const v = e.target.value;
        setErr(null);
        api.setStoryEpic(slug, story.id, v === "outside" ? "" : v, v === "outside" ? "outside" : "").then(setCur).catch((x) => setErr(String(x)));
      }}>
        <option value="">{cur.epic_fit === "new" ? "esperando decisão de épico novo" : "sem decisão"}</option>
        {named && !open.includes(named) && <option value={named.id}>{named.id} {named.name} (encerrado)</option>}
        {open.map((e) => <option key={e.id} value={e.id}>{e.id} {e.name}</option>)}
        <option value="outside">fora de épico</option>
      </select>
      {cur.epic_why && <span className="text-xs text-slate-400">{cur.epic_why}</span>}
      {err && <span className="text-xs text-red-300">{err}</span>}
    </span>
  );
}
