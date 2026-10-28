import { useEffect, useState } from "react";
import { api } from "../api";
import type { PhaseDetail, ProductPhase, ProductView } from "../types";
import { Icon } from "./Icon";
import { BurnLines, Meter, SubTabs, Tile, dmy, forecastText, money, pct } from "./DeliveryParts";
import type { Run } from "./EpicsTab";

const STATUS: Record<string, { label: string; cls: string }> = {
  current: { label: "atual", cls: "bg-violet-800/70 text-violet-100" },
  done: { label: "concluída", cls: "bg-emerald-900/50 text-emerald-200" },
  planned: { label: "planejada", cls: "bg-slate-800 text-slate-400" },
};
const GATE_LABEL: Record<string, string> = { go: "passou", pivot: "pivô", end: "encerrou" };

type Tab = "overview" | "epics" | "edit" | "history";

/** Entregas › Fases (ADR-0069): the product's life cycle on the left, the chosen phase on the
 *  right with its exit metric against the target, its box, its epics, objectives and gate. */
export default function PhasesTab({ slug, view, busy, run, initial, onOpenEpic }: {
  slug: string; view: ProductView; busy: boolean; run: Run; initial?: string | null; onOpenEpic: (id: string) => void;
}) {
  const phases = view.phases.filter((p) => p.key !== "sunset" || p.status !== "planned");
  const [selected, setSelected] = useState<string | null>(initial ?? view.phases.find((p) => p.status === "current")?.key ?? null);
  const [tab, setTab] = useState<Tab>("overview");
  if (!view.phases.length) {
    return (
      <div className="space-y-4 text-sm">
        <p className="text-slate-400">Este é um produto {view.kind_label.toLowerCase()}: não tem fases. Os épicos e as histórias trazem os próprios limites; os objetivos abaixo dizem o que se persegue.</p>
        <Objectives slug={slug} view={view} busy={busy} run={run} phase={null} />
      </div>
    );
  }
  return (
    <div className="grid gap-4 md:grid-cols-[16rem_minmax(0,1fr)]">
      <aside className="space-y-1.5">
        {phases.map((p, i) => {
          const st = STATUS[p.status] ?? STATUS.planned;
          return (
            <button key={p.key} onClick={() => { setSelected(p.key); setTab("overview"); }}
              className={`w-full rounded-md border p-2 text-left text-xs ${selected === p.key ? "border-brand bg-brand/10" : "border-line hover:border-slate-500"}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-100"><span className="text-slate-500">{i + 1}.</span> {p.name}</span>
                <span className={`chip ${st.cls}`}>{p.status === "done" && <Icon name="check" className="mr-0.5 inline h-3 w-3 align-[-1px]" />}{st.label}</span>
              </div>
              {p.goal && <div className="mt-0.5 line-clamp-2 text-slate-300">{p.goal}</div>}
              <div className="mt-1 text-[11px] text-slate-400">
                {p.started_at ? `${dmy(p.started_at)} → ${p.ended_at ? dmy(p.ended_at) : "agora"}` : "ainda não começou"}
                {p.cards > 0 ? ` · ${p.percent}% dos cards` : ""}
              </div>
              {p.metric && p.target != null && (
                <div className="mt-0.5 text-[11px] text-slate-400">{p.metric}: {p.readings.length ? p.readings[p.readings.length - 1].value : "—"} de {p.target} {p.unit}{p.reached ? " ✓" : ""}</div>
              )}
            </button>
          );
        })}
        {view.discovery && <p className="pt-1 text-[11px] text-slate-500">A descoberta (Lean Canvas, concorrentes e hipóteses) é pedida no brainstorm, com o botão “Descoberta”.</p>}
      </aside>
      <section className="min-w-0">
        {selected ? <PhaseDetailView key={selected} slug={slug} phaseKey={selected} view={view} busy={busy} run={run} tab={tab} setTab={setTab} onOpenEpic={onOpenEpic} />
          : <p className="text-sm text-slate-400">Escolha uma fase.</p>}
      </section>
    </div>
  );
}

function PhaseDetailView({ slug, phaseKey, view, busy, run, tab, setTab, onOpenEpic }: {
  slug: string; phaseKey: string; view: ProductView; busy: boolean; run: Run; tab: Tab; setTab: (t: Tab) => void; onOpenEpic: (id: string) => void;
}) {
  const [d, setD] = useState<PhaseDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);
  useEffect(() => { api.phase(slug, phaseKey).then(setD).catch((e) => setErr(String(e))); }, [slug, phaseKey, view]);
  if (err) return <p className="text-sm text-red-300">{err}</p>;
  if (!d) return <p className="text-sm text-slate-400">carregando…</p>;
  const p = d.phase;
  const current = p.status === "current";
  const st = STATUS[p.status] ?? STATUS.planned;
  const last = p.readings.length ? p.readings[p.readings.length - 1] : null;
  const spentPct = p.budget_usd > 0 ? pct(p.spent_usd, p.budget_usd) : null;
  const timePct = d.box.days_total ? pct(d.box.days_in ?? 0, d.box.days_total) : null;
  const alert = Math.round(view.settings.phase_budget_alert * 100);
  const fc = forecastText(d.forecast);
  const epicsOpen = d.epics.filter((e) => ["running", "measuring", "next", "later"].includes(e.status));
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h4 className="text-lg font-semibold text-slate-100">{p.name}</h4>
        <span className={`chip ${st.cls}`}>{st.label}</span>
        {p.reached && <span className="chip bg-emerald-900/50 text-emerald-200">meta atingida</span>}
        <span className="text-xs text-slate-400">{p.started_at ? `${dmy(p.started_at)} → ${p.ended_at ? dmy(p.ended_at) : "agora"}` : "ainda não começou"}</span>
        {p.goal && <span className="w-full text-sm text-slate-300">Objetivo: {p.goal}</span>}
        {p.exit_criterion && <span className="w-full text-sm text-slate-300">Critério de saída: {p.exit_criterion}</span>}
      </div>
      <SubTabs<Tab> tabs={[["overview", "Visão geral"], ["epics", `Épicos (${d.epics.length})`], ["edit", "Critério e limites"], ["history", `Decisões (${p.history.length})`]]} tab={tab} setTab={setTab}
        right={tab === "overview" && d.sprints.length > 0 ? <button className="btn-ghost text-xs" onClick={() => setAsTable((v) => !v)}>{asTable ? "ver gráfico" : "ver como tabela"}</button> : undefined} />
      {tab === "overview" && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            <Tile label="Métrica de saída" value={last ? `${last.value}${p.unit ? ` ${p.unit}` : ""}` : "—"} note={p.metric ? (p.target != null ? `meta ${p.target} ${p.unit}` : "sem meta") : "sem métrica"} tone={p.reached ? "good" : undefined} />
            <Tile label="Cards dos épicos" value={`${p.percent}%`} note={`${p.cards - d.forecast.left} de ${p.cards} entregues`} />
            <Tile label="Épicos" value={`${d.epics.filter((e) => e.status === "running").length} em andamento`} note={`${d.epics.filter((e) => e.status === "done").length} concluídos · ${epicsOpen.length} abertos`} />
            <Tile label="Falta (previsão)" value={fc.value} note={fc.note} />
            {p.bounded ? (
              <>
                <Tile label="Prazo" value={p.deadline ? dmy(p.deadline) : "—"} note={d.box.days_left == null ? "sem prazo" : d.box.days_left < 0 ? `passou há ${-d.box.days_left} dia(s)` : `faltam ${d.box.days_left} dia(s)`} tone={d.box.days_left != null && d.box.days_left < 0 ? "bad" : undefined} />
                <Tile label="Orçamento" value={money(p.spent_usd)} note={p.budget_usd > 0 ? `de ${money(p.budget_usd)} (${spentPct}%)` : "sem teto"} tone={spentPct == null ? undefined : spentPct >= 100 ? "bad" : spentPct >= alert ? "warn" : undefined} />
              </>
            ) : (
              <Tile label="Gasto dos épicos" value={money(p.spent_usd)} note={p.key === "sunset" ? "só correções e manutenção" : "sem caixa nesta fase"} />
            )}
          </div>
          {p.bounded && (timePct != null || spentPct != null) && (
            <section className="space-y-1.5 text-xs">
              <h5 className="text-sm font-semibold text-slate-200">Tempo × dinheiro</h5>
              {timePct != null && <div className="grid grid-cols-[8rem_1fr_3rem] items-center gap-2 text-slate-400"><span>prazo decorrido</span><Meter value={timePct} /><span className="text-right">{timePct}%</span></div>}
              {spentPct != null && <div className="grid grid-cols-[8rem_1fr_3rem] items-center gap-2 text-slate-400"><span>orçamento usado</span><Meter value={spentPct} alert={alert} /><span className="text-right">{spentPct}%</span></div>}
              {timePct != null && spentPct != null && (
                <p className="text-[11px] text-slate-500">{spentPct > timePct + 10 ? "O dinheiro está indo mais rápido que o tempo: ou o escopo cresceu, ou os cards estão custando mais." : spentPct + 10 < timePct ? "O tempo está indo mais rápido que o dinheiro: a fábrica está entregando devagar." : "Tempo e dinheiro andam juntos."}</p>
              )}
              <p className="text-[11px] text-slate-500">Com os tetos dos épicos: {money(p.allocated_usd)}{p.budget_usd > 0 ? ` · livre para novos épicos: ${money(Math.max(0, p.budget_usd - p.allocated_usd))}` : ""}.</p>
            </section>
          )}
          {p.metric && <Readings slug={slug} phase={p} busy={busy || !current} run={run} />}
          <section>
            <h5 className="mb-1 text-sm font-semibold text-slate-200">Burn-up da fase</h5>
            <p className="mb-2 text-[11px] text-slate-500">Os cards de todos os épicos da fase ao fim de cada sprint em que ela esteve ativa.</p>
            <BurnLines points={d.sprints} asTable={asTable} empty={p.started_at ? "Nenhum sprint rodou nesta fase ainda." : "A fase ainda não começou."} />
          </section>
          <Objectives slug={slug} view={view} busy={busy} run={run} phase={p} rows={d.objectives} />
          {current && p.key !== "sunset" && <Gate slug={slug} view={view} phase={p} busy={busy} run={run} />}
        </div>
      )}
      {tab === "epics" && (
        d.epics.length === 0 ? <p className="text-sm text-slate-400">Nenhum épico nesta fase.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-500"><tr>{["Épico", "Situação", "Cards", "Gasto", "Teto", "Prazo"].map((h) => <th key={h} className="whitespace-nowrap py-1 pr-3">{h}</th>)}</tr></thead>
              <tbody className="text-slate-300">
                {d.epics.map((e) => (
                  <tr key={e.id} className="border-t border-line">
                    <td className="py-1.5 pr-3"><button className="text-left hover:text-brand" onClick={() => onOpenEpic(e.id)}><span className="text-slate-500">{e.id}</span> {e.name}</button></td>
                    <td className="whitespace-nowrap pr-3">{e.lane}{e.stalled ? <span className="text-amber-300"> · parado</span> : ""}</td>
                    <td className="whitespace-nowrap pr-3"><span className="inline-flex w-28 items-center gap-2"><span className="flex-1"><Meter value={pct(e.done, e.cards)} /></span>{e.done}/{e.cards}</span></td>
                    <td className={`whitespace-nowrap pr-3 ${e.over_budget ? "text-red-300" : ""}`}>{money(e.spent_usd)}</td>
                    <td className="whitespace-nowrap pr-3">{e.budget_usd > 0 ? money(e.budget_usd) : "—"}</td>
                    <td className="whitespace-nowrap pr-3">{e.deadline ? dmy(e.deadline) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
      {tab === "edit" && (p.status === "done"
        ? <p className="text-sm text-slate-400">Fase concluída: o critério e os limites ficam como estavam ao sair dela.</p>
        : <PhaseForm key={p.key} slug={slug} phase={p} busy={busy} run={run} />)}
      {tab === "history" && (
        p.history.length === 0 ? <p className="text-sm text-slate-400">Nenhuma decisão de portão nesta fase ainda.</p> : (
          <ul className="space-y-1 text-xs text-slate-300">
            {p.history.map((h, i) => (
              <li key={i} className="rounded-md border border-line bg-ink/60 p-2">{dmy(h.at)} · {GATE_LABEL[h.decision] ?? h.decision} → {view.phases.find((x) => x.key === h.to)?.name ?? h.to}{h.note ? <span className="text-slate-400"> · {h.note}</span> : ""}</li>
            ))}
          </ul>
        )
      )}
    </div>
  );
}

/** The gate (ADR-0069 §2): go, pivot or end; the PM reviews, the founder decides. */
function Gate({ slug, view, phase, busy, run }: { slug: string; view: ProductView; phase: ProductPhase; busy: boolean; run: Run }) {
  const next = view.phases.find((p) => p.status === "planned" && p.key !== "sunset" && p.position > phase.position);
  return (
    <section className="space-y-2 rounded-md border border-line/60 bg-raised/60 p-3 text-xs">
      <h5 className="text-sm font-semibold text-slate-200">Portão da fase</h5>
      <p className="text-[11px] text-slate-500">A fábrica nunca muda de fase sozinha: o PM revisa o critério de saída e você decide entre seguir, pivotar ou encerrar.</p>
      <div className="flex flex-wrap items-center gap-2">
        <button className="btn-ghost" disabled={busy} onClick={() => run(async () => {
          const r = await api.reviewPhase(slug);
          return r.asked ? "O PM acha que o critério foi cumprido: a decisão está na Caixa de Entrada." : `PM: ${r.evidence}${r.missing.length ? ` · falta saber: ${r.missing.join("; ")}` : ""}`;
        })}>O critério de saída já foi cumprido?</button>
        {next && <button className="btn-ghost text-emerald-300" disabled={busy} onClick={() => { if (window.confirm(`Passar o produto para a fase ${next.name}?`)) run(async () => { await api.startPhase(slug, next.key); }); }}>Passar para {next.name}</button>}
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
      <label className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">Pedir o número da métrica a cada
        <select className="rounded-md border border-line bg-ink px-1 py-0.5 text-xs" value={view.settings.facts_reminder_sprints} disabled={busy} onChange={(ev) => run(async () => { await api.productSettings(slug, { facts_reminder_sprints: Number(ev.target.value) }); })}>
          <option value={0}>nunca</option>
          {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n} sprint(s)</option>)}
        </select>
      </label>
    </section>
  );
}

function PhaseForm({ slug, phase, busy, run }: { slug: string; phase: ProductPhase; busy: boolean; run: Run }) {
  const [goal, setGoal] = useState(phase.goal);
  const [exit, setExit] = useState(phase.exit_criterion);
  const [facts, setFacts] = useState(phase.facts);
  const [metric, setMetric] = useState(phase.metric);
  const [target, setTarget] = useState(phase.target == null ? "" : String(phase.target));
  const [unit, setUnit] = useState(phase.unit);
  const [deadline, setDeadline] = useState(phase.deadline);
  const [budget, setBudget] = useState(phase.budget_usd ? String(phase.budget_usd) : "");
  const field = "mt-1 w-full rounded-md border border-line bg-ink px-2 py-1 text-sm";
  return (
    <div className="space-y-3">
      <label className="block text-xs text-slate-400">Objetivo da fase {phase.name}
        <input className={field} value={goal} onChange={(e) => setGoal(e.target.value)} />
      </label>
      <label className="block text-xs text-slate-400">Critério de saída (ex.: “10 pessoas usando por 2 semanas”)
        <input className={field} value={exit} onChange={(e) => setExit(e.target.value)} />
      </label>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_7rem_7rem]">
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
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <label className="block text-xs text-slate-400">Prazo da fase
            <input type="date" className={field} value={deadline} onChange={(e) => setDeadline(e.target.value)} />
          </label>
          <label className="block text-xs text-slate-400">Orçamento da fase em US$ (vazio = sem teto)
            <input className={field} inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} />
          </label>
          <p className="text-[11px] text-slate-500 md:col-span-2">Os tetos e prazos dos épicos ficam dentro dos da fase; o orçamento não pode ficar abaixo do que os épicos já reservaram ({money(phase.allocated_usd)}).</p>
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
          return "Fase salva.";
        })}>Salvar fase</button>
      </div>
    </div>
  );
}

/** ADR-0069 §4: the exit metric's values the founder reported, against the target line. */
function Readings({ slug, phase, busy, run }: { slug: string; phase: ProductPhase; busy: boolean; run: Run }) {
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  const rows = phase.readings.slice(-24);
  const top = Math.max(...rows.map((r) => r.value), phase.target ?? 0, 1);
  return (
    <section className="space-y-1.5 text-xs">
      <h5 className="text-sm font-semibold text-slate-200">{phase.metric}{phase.target != null && <span className="ml-2 text-xs font-normal text-slate-400">meta {phase.target} {phase.unit}</span>}</h5>
      {rows.length > 0 ? (
        <div className="relative flex h-16 items-end gap-1 border-b border-line" title="Os valores que você informou, do mais antigo ao mais novo">
          {phase.target != null && <div className="pointer-events-none absolute inset-x-0 border-t border-dashed border-emerald-500/70" style={{ bottom: `${(100 * phase.target) / top}%` }} />}
          {rows.map((r, i) => (
            <div key={i} className={`w-4 rounded-t ${phase.target != null && r.value >= phase.target ? "bg-emerald-500" : "bg-violet-500"}`} style={{ height: `${Math.max(4, (100 * r.value) / top)}%` }} title={`${r.value} · ${dmy(r.at)}${r.note ? ` · ${r.note}` : ""}`} />
          ))}
        </div>
      ) : <p className="text-[11px] text-slate-500">Nenhum valor informado ainda.</p>}
      {phase.status === "current" && (
        <div className="flex flex-wrap gap-1">
          <input className="w-24 rounded-md border border-line bg-ink px-2 py-0.5" inputMode="decimal" placeholder="valor de hoje" value={value} onChange={(e) => setValue(e.target.value)} />
          <input className="min-w-[10rem] flex-1 rounded-md border border-line bg-ink px-2 py-0.5" placeholder="de onde veio (opcional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn-ghost" disabled={busy || value.trim() === "" || Number.isNaN(Number(value.replace(",", ".")))} onClick={() => run(async () => { await api.addReading(slug, Number(value.replace(",", ".")), note); setValue(""); setNote(""); })}>Registrar</button>
        </div>
      )}
    </section>
  );
}

/** The objectives (OKR) the epics point to; the phase's exit metric is its main key result. */
export function Objectives({ slug, view, busy, run, phase, rows, heading = true }: { slug: string; view: ProductView; busy: boolean; run: Run; phase: ProductPhase | null; rows?: PhaseDetail["objectives"]; heading?: boolean }) {
  const [title, setTitle] = useState("");
  const [krs, setKrs] = useState("");
  const list = rows ?? view.objectives;
  const editable = !phase || phase.status === "current";
  const field = "rounded-md border border-line bg-ink px-2 py-1 text-xs";
  return (
    <section className="space-y-2 text-xs">
      {heading && <h5 className="text-sm font-semibold text-slate-200">Objetivos <span className="text-xs font-normal text-slate-500">· o resultado que se persegue e como medir; os épicos apontam para eles</span></h5>}
      {phase?.metric && <p className="text-slate-400">Resultado-chave principal da fase: <span className="text-slate-200">{phase.metric}{phase.target != null ? ` → ${phase.target} ${phase.unit}` : ""}</span></p>}
      {list.length === 0 && <p className="text-slate-500">Nenhum objetivo{phase ? " nesta fase" : ""}.</p>}
      {list.map((o) => (
        <div key={o.id} className="flex items-start gap-2 rounded-md border border-line bg-ink/60 p-2">
          <span className="text-slate-500">{o.id}</span>
          <div className="flex-1">
            <span className={o.status === "active" ? "text-slate-100" : "text-slate-400 line-through"}>{o.title}</span>
            {o.key_results && <span className="text-slate-400"> · {o.key_results}</span>}
            <span className="ml-2 text-slate-500">{view.epics.filter((e) => e.objective_id === o.id).length} épico(s){o.status === "done" ? " · atingido" : o.status === "dropped" ? " · abandonado" : ""}</span>
          </div>
          {o.status === "active" && editable && <>
            <button className="text-emerald-300 hover:underline" disabled={busy} onClick={() => run(async () => { await api.editObjective(slug, o.id, { status: "done" }); })}>atingido</button>
            <button className="text-slate-400 hover:underline" disabled={busy} onClick={() => run(async () => { await api.editObjective(slug, o.id, { status: "dropped" }); })}>abandonar</button>
          </>}
        </div>
      ))}
      {editable && (
        <div className="flex flex-wrap gap-2">
          <input className={`${field} min-w-[12rem] flex-1`} placeholder="Novo objetivo (ex.: ser usado toda semana)" value={title} onChange={(ev) => setTitle(ev.target.value)} />
          <input className={`${field} min-w-[12rem] flex-1`} placeholder="Resultados-chave (ex.: 10 pessoas ativas por 4 semanas)" value={krs} onChange={(ev) => setKrs(ev.target.value)} />
          <button className="btn-ghost text-xs" disabled={busy || !title.trim()} onClick={() => run(async () => { await api.addObjective(slug, title, krs); setTitle(""); setKrs(""); })}>Adicionar</button>
        </div>
      )}
    </section>
  );
}
