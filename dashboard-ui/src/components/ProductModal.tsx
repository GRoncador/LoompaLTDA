import { useEffect, useState } from "react";
import { api } from "../api";
import type { ProductEpic, ProductPhase, ProductView } from "../types";
import { Modal } from "./Modal";
import { Icon } from "./Icon";

/** The product's life cycle (plan 16): the phases with their goal, exit criterion and facts; the
 *  product epics with their progress; the PM's proposals. Moving to a phase is the founder's call. */
export default function ProductModal({ slug, onClose, onBrainstorm }: { slug: string; onClose: () => void; onBrainstorm?: (text: string, epicId?: string) => void }) {
  const [view, setView] = useState<ProductView | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // a panel started before an update serves the new screen with the old answers: say so, never crash
  const STALE = "O painel foi atualizado: reinicie-o para abrir esta tela.";
  const load = async () => {
    const v = await api.product(slug);
    if (!v.settings || !v.objectives) throw new Error(STALE);
    return v;
  };
  useEffect(() => { load().then(setView).catch((e) => setNote(e instanceof Error ? e.message : String(e))); }, [slug]);
  const run = async (fn: () => Promise<string | void>) => {
    setBusy(true); setNote(null);
    try { const n = await fn(); if (n) setNote(n); setView(await load()); } catch (e) { setNote(String(e)); } finally { setBusy(false); }
  };
  if (!view) return <Modal title={<><Icon name="compass" className="mr-1.5 inline h-4 w-4 align-[-2px]" />Produto</>} onClose={onClose}><p className="text-sm text-slate-400">{note ?? "carregando…"}</p></Modal>;
  const current = view.phases.find((p) => p.status === "current");
  return (
    <Modal title={<><Icon name="compass" className="mr-1.5 inline h-4 w-4 align-[-2px]" />Produto · {view.kind_label}</>} onClose={onClose} className="w-[96vw] max-w-5xl">
      <div className="space-y-4 text-sm">
        {note && <p className="text-xs text-amber-300">{note}</p>}
        {view.phases.length > 0 && (
          <section className="space-y-2">
            <h4 className="font-semibold text-slate-100">Fases</h4>
            <div className="flex flex-wrap gap-1">
              {view.phases.filter((p) => p.key !== "sunset" || p.status !== "planned").map((p) => (
                <span key={p.key} className={`chip ${p.status === "current" ? "bg-violet-800/70 text-violet-100" : p.status === "done" ? "bg-emerald-900/50 text-emerald-200" : "bg-slate-800 text-slate-400"}`}>
                  {p.status === "done" ? <Icon name="check" className="mr-1 inline h-3 w-3 align-[-1px]" /> : null}{p.name}{p.cards > 0 ? ` · ${p.percent}%` : ""}
                </span>
              ))}
            </div>
            {current && <PhaseForm key={current.key} slug={slug} phase={current} busy={busy} run={run} />}
            {current && <Readings slug={slug} phase={current} busy={busy} run={run} />}
            {current && current.key !== "sunset" && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <button className="btn-ghost" disabled={busy} onClick={() => run(async () => {
                  const r = await api.reviewPhase(slug);
                  return r.asked ? "O PM acha que o critério foi cumprido: a decisão está na Caixa de Entrada." : `PM: ${r.evidence}${r.missing.length ? ` · falta saber: ${r.missing.join("; ")}` : ""}`;
                })}>O critério de saída já foi cumprido?</button>
                {view.phases.filter((p) => p.status === "planned" && p.key !== "sunset" && p.position > current.position).slice(0, 1).map((p) => (
                  <button key={p.key} className="btn-ghost" disabled={busy} onClick={() => { if (window.confirm(`Passar o produto para a fase ${p.name}?`)) run(async () => { await api.startPhase(slug, p.key); }); }}>Passar para {p.name}</button>
                ))}
                <button className="btn-ghost" disabled={busy} title="Voltar uma fase (ou recomeçar esta) com uma nova aposta registrada" onClick={() => {
                  const h = window.prompt("Qual é a nova aposta? (ex.: acreditamos que o problema é X; saberemos pela métrica Y)");
                  if (h && h.trim()) run(async () => { await api.pivot(slug, h); return "Pivô registrado."; });
                }}>Pivotar</button>
                <button className="btn-ghost text-red-300" disabled={busy} title="O produto vai para Encerramento: só correções e manutenção" onClick={() => {
                  if (!window.confirm("Encerrar o produto? Ele passa para a fase Encerramento: nada novo é construído, só correções e manutenção.")) return;
                  const n = window.prompt("Por quê? (opcional)") ?? "";
                  run(async () => { await api.endProduct(slug, n); });
                }}>Encerrar o produto</button>
              </div>
            )}
            {view.phases.some((p) => p.history.length > 0) && (
              <details className="text-xs text-slate-400">
                <summary className="cursor-pointer">Decisões de fase</summary>
                <ul className="mt-1 space-y-0.5">
                  {view.phases.flatMap((p) => p.history.map((h) => ({ ...h, from: p.name }))).sort((x, y) => x.at.localeCompare(y.at)).map((h, i) => (
                    <li key={i}>{h.at.slice(0, 10).split("-").reverse().join("/")} · {h.from} → {view.phases.find((p) => p.key === h.to)?.name ?? h.to} · {GATE_LABEL[h.decision] ?? h.decision}{h.note ? ` · ${h.note}` : ""}</li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        )}
        <ObjectivesSection slug={slug} view={view} busy={busy} run={run} />
        <section className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="font-semibold text-slate-100">Épicos{current ? ` · ${current.name}` : ""}</h4>
            <span className="text-[11px] text-slate-500">no máximo {view.settings.epic_wip} em andamento; o próximo da fila começa sozinho</span>
            <div className="ml-auto flex gap-1">
              <button className="btn-ghost text-xs" disabled={busy || view.epics.length < 2} title="O PM dá nota a cada épico (alcance × impacto × confiança ÷ custo) e sugere uma ordem; você decide na Caixa de Entrada" onClick={() => run(async () => {
                const r = await api.reviewPortfolio(slug);
                return r.message_id ? "O PM sugeriu uma ordem: decida na Caixa de Entrada." : "O PM não viu mudança a sugerir na ordem.";
              })}>Revisar ordem</button>
              <button className="btn-ghost text-xs" disabled={busy} onClick={() => run(async () => {
                const r = await api.proposeEpics(slug);
                return r.proposed ? `O PM propôs ${r.proposed} épico(s): decida na Caixa de Entrada.` : "O PM não viu épico novo para esta fase.";
              })}>{busy ? "…" : "Pedir épicos ao PM"}</button>
            </div>
          </div>
          {view.epics.length === 0 && <p className="text-xs text-slate-400">Nenhum épico ainda. Os épicos nascem do PM, com o seu OK, e viram cards pelo Product Owner na reunião de sprint.</p>}
          {view.epics.length > 0 && (
            <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
              {LANES.map((lane) => {
                const rows = view.epics.filter((e) => lane.statuses.includes(e.status));
                return (
                  <div key={lane.title} className="space-y-2 rounded-md border border-line/50 p-2">
                    <div className="text-xs font-semibold text-slate-300">{lane.title} <span className="font-normal text-slate-500">· {lane.hint}</span></div>
                    {rows.length === 0 && <p className="text-[11px] text-slate-500">nada aqui</p>}
                    {rows.map((e) => <EpicCard key={e.id} slug={slug} e={e} view={view} busy={busy} run={run} onBrainstorm={onBrainstorm} />)}
                  </div>
                );
              })}
            </div>
          )}
          {view.epics.some((e) => e.status === "done" || e.status === "dropped") && (
            <details className="text-xs text-slate-400">
              <summary className="cursor-pointer">Encerrados ({view.epics.filter((e) => e.status === "done" || e.status === "dropped").length})</summary>
              <ul className="mt-1 space-y-0.5">
                {view.epics.filter((e) => e.status === "done" || e.status === "dropped").map((e) => (
                  <li key={e.id}>{e.id} {e.name} · {e.lane} · {e.done}/{e.cards} cards · US$ {e.spent_usd.toFixed(2)} <button className="ml-1 text-slate-300 hover:underline" onClick={() => run(async () => { await api.setEpic(slug, e.id, "later"); })}>reabrir</button></li>
                ))}
              </ul>
            </details>
          )}
          <SettingsRow slug={slug} view={view} busy={busy} run={run} />
        </section>
        {view.discovery && <p className="text-[11px] text-slate-500">A descoberta (Lean Canvas, concorrentes e hipóteses) é pedida no brainstorm, com o botão “Descoberta”.</p>}
      </div>
    </Modal>
  );
}

const GATE_LABEL: Record<string, string> = { go: "passou", pivot: "pivô", end: "encerrou" };

function PhaseForm({ slug, phase, busy, run }: { slug: string; phase: ProductPhase; busy: boolean; run: (fn: () => Promise<string | void>) => Promise<void> }) {
  const [goal, setGoal] = useState(phase.goal);
  const [exit, setExit] = useState(phase.exit_criterion);
  const [facts, setFacts] = useState(phase.facts);
  const [metric, setMetric] = useState(phase.metric);
  const [target, setTarget] = useState(phase.target == null ? "" : String(phase.target));
  const [unit, setUnit] = useState(phase.unit);
  const [deadline, setDeadline] = useState(phase.deadline);
  const [budget, setBudget] = useState(phase.budget_usd ? String(phase.budget_usd) : "");
  const field = "mt-1 w-full rounded-md border border-line bg-ink px-2 py-1 text-sm";
  const pct = phase.budget_usd > 0 ? Math.min(100, Math.round((100 * phase.spent_usd) / phase.budget_usd)) : 0;
  return (
    <div className="space-y-2 rounded-md border border-line/60 bg-raised/60 p-2">
      <label className="block text-xs text-slate-400">Objetivo da fase {phase.name}
        <input className={field} value={goal} onChange={(e) => setGoal(e.target.value)} />
      </label>
      <label className="block text-xs text-slate-400">Critério de saída (ex.: “10 pessoas usando por 2 semanas”)
        <input className={field} value={exit} onChange={(e) => setExit(e.target.value)} />
      </label>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-[1fr_7rem_7rem]">
        <label className="block text-xs text-slate-400">Métrica de saída (o resultado-chave principal da fase)
          <input className={field} value={metric} placeholder={phase.metric_hint} onChange={(e) => setMetric(e.target.value)} />
        </label>
        <label className="block text-xs text-slate-400">Meta
          <input className={field} inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} />
        </label>
        <label className="block text-xs text-slate-400">Unidade
          <input className={field} value={unit} placeholder="pessoas, %" onChange={(e) => setUnit(e.target.value)} />
        </label>
      </div>
      {phase.measure && <p className="text-xs text-slate-400">Como medir (Analista de Dados): {phase.measure}</p>}
      {phase.bounded ? (
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          <label className="block text-xs text-slate-400">Prazo da fase
            <input type="date" className={field} value={deadline} onChange={(e) => setDeadline(e.target.value)} />
          </label>
          <label className="block text-xs text-slate-400">Orçamento da fase em US$ (vazio = sem teto)
            <input className={field} inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} />
          </label>
          <p className="text-[11px] text-slate-500 md:col-span-2">
            Gasto dos épicos enquanto esta fase esteve ativa: US$ {phase.spent_usd.toFixed(2)}{phase.budget_usd > 0 ? ` de ${phase.budget_usd.toFixed(2)} (${pct}%)` : ""} · com os tetos dos épicos: US$ {phase.allocated_usd.toFixed(2)}{phase.budget_usd > 0 ? ` · livre para épicos: US$ ${Math.max(0, phase.budget_usd - phase.allocated_usd).toFixed(2)}` : ""}. Os tetos e prazos dos épicos ficam dentro dos da fase.
          </p>
        </div>
      ) : phase.key !== "sunset" && (
        <p className="text-[11px] text-slate-500">Sem prazo nem orçamento nesta fase: o produto já se provou; os limites ficam nos épicos e nas histórias.</p>
      )}
      <label className="block text-xs text-slate-400">O que você sabe de fora da fábrica (usuários, conversão, receita)
        <textarea className={field} rows={2} value={facts} onChange={(e) => setFacts(e.target.value)} />
      </label>
      <div className="text-right">
        <button className="btn-primary" disabled={busy} onClick={() => run(async () => {
          await api.setPhase(slug, phase.key, {
            goal, exit_criterion: exit, facts, metric, unit, target: target.trim() === "" ? "" : Number(target.replace(",", ".")),
            ...(phase.bounded ? { deadline, budget_usd: Number(budget.replace(",", ".")) || 0 } : {}),
          });
        })}>Salvar fase</button>
      </div>
    </div>
  );
}

/** ADR-0069 §4: the phase metric's values the founder reported, against the target. */
function Readings({ slug, phase, busy, run }: { slug: string; phase: ProductPhase; busy: boolean; run: Run }) {
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  if (!phase.metric) return null;
  const vals = phase.readings.map((r) => r.value);
  const top = Math.max(...vals, phase.target ?? 0, 1);
  return (
    <div className="space-y-1 rounded-md border border-line/60 p-2 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-200">{phase.metric}</span>
        {phase.target != null && <span className="text-slate-400">meta {phase.target} {phase.unit}</span>}
        {phase.reached && <span className="chip bg-emerald-900/50 text-emerald-200">meta atingida</span>}
      </div>
      {vals.length > 0 && (
        <div className="flex h-10 items-end gap-0.5" title="Os valores que você informou, do mais antigo ao mais novo">
          {phase.readings.slice(-24).map((r, i) => (
            <div key={i} className={`w-3 rounded-t ${phase.target != null && r.value >= phase.target ? "bg-emerald-500" : "bg-violet-500"}`} style={{ height: `${Math.max(4, (100 * r.value) / top)}%` }} title={`${r.value} · ${r.at.slice(0, 10).split("-").reverse().join("/")}${r.note ? ` · ${r.note}` : ""}`} />
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-1">
        <input className="w-24 rounded-md border border-line bg-ink px-2 py-0.5" inputMode="decimal" placeholder="valor de hoje" value={value} onChange={(e) => setValue(e.target.value)} />
        <input className="min-w-[10rem] flex-1 rounded-md border border-line bg-ink px-2 py-0.5" placeholder="de onde veio (opcional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn-ghost" disabled={busy || value.trim() === "" || Number.isNaN(Number(value.replace(",", ".")))} onClick={() => run(async () => { await api.addReading(slug, Number(value.replace(",", ".")), note); setValue(""); setNote(""); })}>Registrar</button>
      </div>
    </div>
  );
}

type Run = (fn: () => Promise<string | void>) => Promise<void>;

// The roadmap (ADR-0067 §6): Now / Next / Later, read from the epics' flow.
const LANES: { title: string; hint: string; statuses: string[] }[] = [
  { title: "Agora", hint: "em andamento e medindo", statuses: ["running", "measuring"] },
  { title: "Próximo", hint: "começa quando abrir vaga", statuses: ["next"] },
  { title: "Depois", hint: "estacionado", statuses: ["later"] },
];

function EpicCard({ slug, e, view, busy, run, onBrainstorm }: { slug: string; e: ProductEpic; view: ProductView; busy: boolean; run: Run; onBrainstorm?: (text: string, epicId?: string) => void }) {
  const [edit, setEdit] = useState(false);
  const open = view.epics.filter((x) => ["later", "next", "running", "measuring"].includes(x.status));
  const at = open.findIndex((x) => x.id === e.id);
  const move = (d: number) => {
    const ids = open.map((x) => x.id);
    const j = at + d;
    if (j < 0 || j >= ids.length) return;
    [ids[at], ids[j]] = [ids[j], ids[at]];
    run(async () => { await api.orderEpics(slug, ids); });
  };
  const objective = view.objectives.find((o) => o.id === e.objective_id);
  const pct = e.budget_usd > 0 ? Math.min(100, Math.round((100 * e.spent_usd) / e.budget_usd)) : 0;
  const set = (status: string) => run(async () => { await api.setEpic(slug, e.id, status); });
  return (
    <div className={`rounded-md border p-2 text-xs ${e.over_budget ? "border-red-700/70" : e.stalled ? "border-amber-700/70" : "border-line"}`}>
      <div className="flex items-center gap-1.5">
        <span className="tabular-nums text-slate-500">{at + 1}.</span>
        <span className="font-medium text-slate-100">{e.name}</span>
        <span className="ml-auto flex gap-0.5">
          <button className="px-1 text-slate-400 hover:text-slate-100 disabled:opacity-30" disabled={busy || at <= 0} title="Subir na ordem" onClick={() => move(-1)}>↑</button>
          <button className="px-1 text-slate-400 hover:text-slate-100 disabled:opacity-30" disabled={busy || at >= open.length - 1} title="Descer na ordem" onClick={() => move(1)}>↓</button>
        </span>
      </div>
      <div className="mt-0.5 flex flex-wrap gap-1 text-[11px]">
        <span className="chip bg-slate-800 text-slate-300">{e.lane}</span>
        <span className="chip bg-slate-800 text-slate-400">{e.done}/{e.cards} cards</span>
        {e.stalled && <span className="chip bg-amber-900/50 text-amber-200">parado</span>}
        {e.over_budget && <span className="chip bg-red-900/50 text-red-200">passou do teto</span>}
        {objective && <span className="chip bg-violet-900/50 text-violet-200">{objective.title}</span>}
      </div>
      {e.goal && <p className="mt-1 text-slate-300">{e.goal}</p>}
      {e.metric && <p className="text-slate-400">Métrica: {e.metric}</p>}
      {e.hypothesis && <p className="text-slate-400">Aposta: {e.hypothesis}</p>}
      {e.done_when && <p className="text-slate-400">Pronto quando: {e.done_when}</p>}
      {e.deadline && <p className="text-slate-400">Prazo: {e.deadline.split("-").reverse().join("/")}</p>}
      <p className="text-slate-400">Gasto: US$ {e.spent_usd.toFixed(2)}{e.budget_usd > 0 ? ` de ${e.budget_usd.toFixed(2)} (${pct}%)` : " · sem teto"}</p>
      {e.budget_usd > 0 && <div className="mt-0.5 h-1 rounded bg-slate-800"><div className={`h-1 rounded ${pct >= 100 ? "bg-red-500" : pct >= 80 ? "bg-amber-500" : "bg-emerald-500"}`} style={{ width: `${pct}%` }} /></div>}
      {edit && <EpicForm slug={slug} e={e} view={view} busy={busy} run={run} onDone={() => setEdit(false)} />}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {(e.status === "running" || e.status === "next") && onBrainstorm && (
          <button className="btn-ghost px-2 py-0.5 text-[11px] text-amber-300 hover:text-amber-200" title="Abrir brainstorm focado em funcionalidades para concluir este épico" onClick={() => {
            onBrainstorm(`Quero fazer um brainstorm focado no épico '${e.name}' (${e.id})${e.goal ? ` · Meta: ${e.goal}` : ""}${e.metric ? ` · Métrica: ${e.metric}` : ""}${e.done_when ? ` · Pronto quando: ${e.done_when}` : ""}. Analise o que já temos no produto e no backlog, e proponha a direção e as ideias/funcionalidades que ainda faltam para que este épico seja concluído com sucesso.`, e.id);
          }}>
            <Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" /> brainstorm
          </button>
        )}
        {!edit && <button className="text-slate-300 hover:underline" onClick={() => setEdit(true)}>editar</button>}
        {e.status === "later" && <button className="text-slate-300 hover:underline" onClick={() => set("next")}>pôr na fila</button>}
        {e.status === "next" && <button className="text-slate-300 hover:underline" onClick={() => set("running")}>começar já</button>}
        {(e.status === "next" || e.status === "running") && <button className="text-slate-400 hover:underline" onClick={() => set("later")}>para depois</button>}
        {e.status === "measuring" && <button className="text-slate-300 hover:underline" onClick={() => set("running")}>mais trabalho</button>}
        <button className="text-emerald-300 hover:underline" onClick={() => set("done")}>concluir</button>
        <button className="text-slate-400 hover:underline" onClick={() => { if (window.confirm(`Abandonar o épico ${e.name}?`)) set("dropped"); }}>abandonar</button>
      </div>
    </div>
  );
}

function EpicForm({ slug, e, view, busy, run, onDone }: { slug: string; e: ProductEpic; view: ProductView; busy: boolean; run: Run; onDone: () => void }) {
  const [f, setF] = useState({ goal: e.goal, metric: e.metric, hypothesis: e.hypothesis, done_when: e.done_when, reach: e.reach, budget_usd: String(e.budget_usd || ""), deadline: e.deadline || "", objective_id: e.objective_id });
  const phase = view.phases.find((p) => p.status === "current");
  const room = phase && phase.budget_usd > 0 ? phase.budget_usd - phase.allocated_usd + (e.budget_usd || 0) : null;
  const field = "mt-0.5 w-full rounded-md border border-line bg-ink px-2 py-1 text-xs";
  const text = (k: keyof typeof f, label: string, ph = "") => (
    <label className="block text-[11px] text-slate-400">{label}
      <input className={field} value={f[k]} placeholder={ph} onChange={(ev) => setF({ ...f, [k]: ev.target.value })} />
    </label>
  );
  return (
    <div className="mt-2 space-y-1.5 rounded-md border border-line/60 bg-raised/60 p-2">
      {text("goal", "Objetivo")}
      {text("metric", "Métrica")}
      {text("hypothesis", "Aposta", "Acreditamos que …; saberemos pela métrica …")}
      {text("done_when", "Pronto quando", "o que precisa ser verdade, medido")}
      {text("reach", "Alcance (pessoas por mês, de fora da fábrica)", "ex.: 200")}
      {text("budget_usd", room != null ? `Teto em US$ (cabe até ${room.toFixed(2)} no orçamento da fase)` : "Teto em US$ (0 = sem teto)")}
      <label className="block text-[11px] text-slate-400">Prazo{phase?.deadline ? ` (até o da fase: ${phase.deadline.split("-").reverse().join("/")})` : ""}
        <input type="date" className={field} value={f.deadline} max={phase?.deadline || undefined} onChange={(ev) => setF({ ...f, deadline: ev.target.value })} />
      </label>
      <label className="block text-[11px] text-slate-400">Objetivo da fase
        <select className={field} value={f.objective_id} onChange={(ev) => setF({ ...f, objective_id: ev.target.value })}>
          <option value="">nenhum</option>
          {view.objectives.filter((o) => o.status === "active").map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
        </select>
      </label>
      <div className="flex justify-end gap-2">
        <button className="btn-ghost" onClick={onDone}>Cancelar</button>
        <button className="btn-primary" disabled={busy} onClick={() => run(async () => {
          await api.editEpic(slug, e.id, { ...f, budget_usd: Number(f.budget_usd.replace(",", ".")) || 0 });
          onDone();
        })}>Salvar</button>
      </div>
    </div>
  );
}

function ObjectivesSection({ slug, view, busy, run }: { slug: string; view: ProductView; busy: boolean; run: Run }) {
  const [title, setTitle] = useState("");
  const [krs, setKrs] = useState("");
  const active = view.objectives.filter((o) => o.status === "active");
  const field = "rounded-md border border-line bg-ink px-2 py-1 text-xs";
  return (
    <section className="space-y-2">
      <h4 className="font-semibold text-slate-100">Objetivos <span className="text-xs font-normal text-slate-500">· o resultado que se persegue e como medir (resultados-chave); os épicos apontam para eles</span></h4>
      {(() => { const cur = view.phases.find((p) => p.status === "current"); return cur?.metric ? <p className="text-xs text-slate-400">Resultado-chave principal da fase: <span className="text-slate-200">{cur.metric}{cur.target != null ? ` → ${cur.target} ${cur.unit}` : ""}</span></p> : null; })()}
      {active.map((o) => (
        <div key={o.id} className="flex items-start gap-2 text-xs">
          <span className="text-slate-500">{o.id}</span>
          <div className="flex-1"><span className="text-slate-100">{o.title}</span>{o.key_results && <span className="text-slate-400"> · {o.key_results}</span>}
            <span className="ml-2 text-slate-500">{view.epics.filter((e) => e.objective_id === o.id).length} épico(s)</span></div>
          <button className="text-emerald-300 hover:underline" onClick={() => run(async () => { await api.editObjective(slug, o.id, { status: "done" }); })}>atingido</button>
          <button className="text-slate-400 hover:underline" onClick={() => run(async () => { await api.editObjective(slug, o.id, { status: "dropped" }); })}>abandonar</button>
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <input className={`${field} min-w-[12rem] flex-1`} placeholder="Novo objetivo (ex.: ser usado toda semana)" value={title} onChange={(ev) => setTitle(ev.target.value)} />
        <input className={`${field} min-w-[12rem] flex-1`} placeholder="Resultados-chave (ex.: 10 pessoas ativas por 4 semanas)" value={krs} onChange={(ev) => setKrs(ev.target.value)} />
        <button className="btn-ghost text-xs" disabled={busy || !title.trim()} onClick={() => run(async () => { await api.addObjective(slug, title, krs); setTitle(""); setKrs(""); })}>Adicionar</button>
      </div>
    </section>
  );
}

function SettingsRow({ slug, view, busy, run }: { slug: string; view: ProductView; busy: boolean; run: Run }) {
  const s = view.settings;
  const sel = "rounded-md border border-line bg-ink px-1 py-0.5 text-xs";
  return (
    <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
      <label>Épicos em andamento ao mesmo tempo{" "}
        <select className={sel} value={s.epic_wip} disabled={busy} onChange={(ev) => run(async () => { await api.productSettings(slug, { epic_wip: Number(ev.target.value) }); })}>
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      <label>PM revisa a ordem a cada{" "}
        <select className={sel} value={s.portfolio_review_sprints} disabled={busy} onChange={(ev) => run(async () => { await api.productSettings(slug, { portfolio_review_sprints: Number(ev.target.value) }); })}>
          <option value={0}>nunca (só no botão)</option>
          {[1, 2, 3, 4, 6].map((n) => <option key={n} value={n}>{n} sprint(s)</option>)}
        </select>
      </label>
      <label>Meta de cards em épicos{" "}
        <select className={sel} value={s.epic_share} disabled={busy} onChange={(ev) => run(async () => { await api.productSettings(slug, { epic_share: Number(ev.target.value) }); })}>
          {[0.5, 0.6, 0.7, 0.8, 0.9].map((n) => <option key={n} value={n}>{Math.round(n * 100)}%</option>)}
        </select>
      </label>
      {view.phases.length > 0 && (
        <label>Pedir o número da métrica a cada{" "}
          <select className={sel} value={s.facts_reminder_sprints} disabled={busy} onChange={(ev) => run(async () => { await api.productSettings(slug, { facts_reminder_sprints: Number(ev.target.value) }); })}>
            <option value={0}>nunca</option>
            {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n} sprint(s)</option>)}
          </select>
        </label>
      )}
      <label>Aviso de teto em{" "}
        <select className={sel} value={s.epic_budget_alert} disabled={busy} onChange={(ev) => run(async () => { await api.productSettings(slug, { epic_budget_alert: Number(ev.target.value) }); })}>
          {[0.5, 0.7, 0.8, 0.9, 1].map((n) => <option key={n} value={n}>{Math.round(n * 100)}%</option>)}
        </select>
      </label>
    </div>
  );
}
