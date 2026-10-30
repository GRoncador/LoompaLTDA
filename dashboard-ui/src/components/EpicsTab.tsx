import { useEffect, useState } from "react";
import { api } from "../api";
import type { EpicDetail, ProductEpic, ProductView } from "../types";
import { Icon } from "./Icon";
import { BurnLines, Meter, SprintTable, SubTabs, Tile, dmy, forecastText, money, pct } from "./DeliveryParts";
import { STAGE, usd } from "./SprintsTab";
import { Objectives } from "./PhasesTab";

export type Run = (fn: () => Promise<string | void>) => Promise<void>;

// The portfolio Kanban (ADR-0067): Now / Next / Later, then what ended, in the founder's order.
const LANES: { key: string; title: string; hint: string; statuses: string[] }[] = [
  { key: "now", title: "Agora", hint: "em andamento e medindo", statuses: ["running", "measuring"] },
  { key: "next", title: "Próximo", hint: "começa quando abrir vaga", statuses: ["next"] },
  { key: "later", title: "Depois", hint: "estacionado", statuses: ["later"] },
];
const OPEN = ["later", "next", "running", "measuring"];
const LANE_CLS: Record<string, string> = {
  running: "bg-sky-900/60 text-sky-200", measuring: "bg-violet-900/60 text-violet-200", next: "bg-slate-800 text-slate-300",
  later: "bg-slate-800 text-slate-400", done: "bg-emerald-900/50 text-emerald-200", dropped: "bg-red-900/50 text-red-200",
};
const STAGE_CLS: Record<string, string> = { DONE: "text-emerald-300", CANCELLED: "text-red-300", AWAITING_FOUNDER: "text-amber-300", BACKLOG: "text-slate-400" };

type Tab = "overview" | "stories" | "edit";

/** Entregas › Épicos: the portfolio on the left in the founder's order, the chosen epic on the
 *  right with its progress over the sprints, forecast, spend, bet and cards. */
export default function EpicsTab({ slug, view, busy, run, initial, onOpenStory, onOpenSprint, onBrainstorm }: {
  slug: string; view: ProductView; busy: boolean; run: Run; initial?: string | null;
  onOpenStory: (id: string) => void; onOpenSprint: (id: string) => void; onBrainstorm?: (text: string, epicId?: string) => void;
}) {
  const open = view.epics.filter((e) => OPEN.includes(e.status));
  const closed = view.epics.filter((e) => !OPEN.includes(e.status));
  const [selected, setSelected] = useState<string | null>(initial ?? open.find((e) => e.status === "running")?.id ?? view.epics[0]?.id ?? null);
  const [tab, setTab] = useState<Tab>("overview");
  const [creating, setCreating] = useState(false);
  const running = view.epics.filter((e) => e.status === "running").length;
  const move = (id: string, d: number) => {
    const ids = open.map((x) => x.id);
    const at = ids.indexOf(id), j = at + d;
    if (at < 0 || j < 0 || j >= ids.length) return;
    [ids[at], ids[j]] = [ids[j], ids[at]];
    run(async () => { await api.orderEpics(slug, ids); });
  };
  const pick = (id: string) => { setSelected(id); setTab("overview"); setCreating(false); };
  return (
    <div className="grid gap-4 md:grid-cols-[18rem_minmax(0,1fr)]">
      <aside className="space-y-3">
        <div className="flex flex-wrap gap-1">
          <button className="btn-primary text-xs" disabled={busy} title="Criar um épico seu: entra no fim da fila" onClick={() => setCreating(true)}>+ Novo épico</button>
          <button className="btn-ghost text-xs" disabled={busy} title="O PM olha o produto e a fase e propõe épicos; você decide na Caixa de Entrada" onClick={() => run(async () => {
            const r = await api.proposeEpics(slug);
            return r.proposed ? `O PM propôs ${r.proposed} épico(s): decida na Caixa de Entrada.` : "O PM não viu épico novo para esta fase.";
          })}><Icon name="sparkles" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Pedir épicos ao PM</button>
          <button className="btn-ghost text-xs" disabled={busy || open.length < 2} title="O PM dá nota a cada épico (alcance × impacto × confiança ÷ custo) e sugere uma ordem; você decide na Caixa de Entrada" onClick={() => run(async () => {
            const r = await api.reviewPortfolio(slug);
            return r.message_id ? "O PM sugeriu uma ordem: decida na Caixa de Entrada." : "O PM não viu mudança a sugerir na ordem.";
          })}>Revisar ordem</button>
        </div>
        <p className="text-[11px] text-slate-500">
          Em andamento: <span className={running > view.settings.epic_wip ? "text-amber-300" : "text-slate-300"}>{running} de {view.settings.epic_wip}</span> vagas. Quando uma abre, o primeiro de “Próximo” começa sozinho.
        </p>
        {view.epics.length === 0 && <p className="text-xs text-slate-400">Nenhum épico ainda. Os épicos nascem do PM, com o seu OK, e viram cards pelo Product Owner na reunião de sprint.</p>}
        {LANES.map((lane) => {
          const rows = open.filter((e) => lane.statuses.includes(e.status));
          return (
            <div key={lane.key} className="space-y-1.5">
              <div className="text-xs font-semibold text-slate-300">{lane.title} <span className="font-normal text-slate-500">· {lane.hint}</span></div>
              {rows.length === 0 && <p className="text-[11px] text-slate-600">nada aqui</p>}
              {rows.map((e) => <EpicItem key={e.id} e={e} at={open.indexOf(e)} last={open.length - 1} selected={selected === e.id} busy={busy} onPick={pick} onMove={move} />)}
            </div>
          );
        })}
        {closed.length > 0 && (
          <details className="space-y-1.5" open={closed.some((e) => e.id === selected)}>
            <summary className="cursor-pointer text-xs font-semibold text-slate-300">Encerrados <span className="font-normal text-slate-500">· {closed.length}</span></summary>
            <div className="mt-1.5 space-y-1.5">{closed.map((e) => <EpicItem key={e.id} e={e} at={-1} last={0} selected={selected === e.id} busy={busy} onPick={pick} onMove={move} />)}</div>
          </details>
        )}
        {view.phases.length === 0 && (
          <details className="rounded-md border border-line/60 p-2">
            <summary className="cursor-pointer text-xs font-semibold text-slate-300">Objetivos <span className="font-normal text-slate-500">· {view.objectives.filter((o) => o.status === "active").length} ativo(s)</span></summary>
            <div className="mt-2"><Objectives slug={slug} view={view} busy={busy} run={run} phase={null} heading={false} /></div>
          </details>
        )}
        <PortfolioRules slug={slug} view={view} busy={busy} run={run} />
      </aside>
      <section className="min-w-0">
        {creating ? (
          <NewEpicForm busy={busy} onCancel={() => setCreating(false)} onSave={(body) => run(async () => {
            const r = await api.newEpic(slug, body);
            setCreating(false); setSelected(r.created); setTab("overview");
            return `Épico ${r.created} criado no fim da fila.`;
          })} />
        ) : selected ? (
          <EpicDetailView key={selected} slug={slug} id={selected} view={view} busy={busy} run={run} tab={tab} setTab={setTab}
            onOpenStory={onOpenStory} onOpenSprint={onOpenSprint} onBrainstorm={onBrainstorm} />
        ) : <p className="text-sm text-slate-400">Escolha um épico.</p>}
      </section>
    </div>
  );
}

function EpicItem({ e, at, last, selected, busy, onPick, onMove }: { e: ProductEpic; at: number; last: number; selected: boolean; busy: boolean; onPick: (id: string) => void; onMove: (id: string, d: number) => void }) {
  const budget = e.budget_usd > 0 ? pct(e.spent_usd, e.budget_usd) : null;
  return (
    <div role="button" tabIndex={0} onClick={() => onPick(e.id)} onKeyDown={(ev) => { if (ev.key === "Enter") onPick(e.id); }}
      className={`cursor-pointer rounded-md border p-2 text-xs ${selected ? "border-brand bg-brand/10" : e.over_budget ? "border-red-700/70 hover:border-red-500" : e.stalled ? "border-amber-700/70 hover:border-amber-500" : "border-line hover:border-slate-500"}`}>
      <div className="flex items-center gap-1.5">
        {at >= 0 && <span className="tabular-nums text-slate-500">{at + 1}.</span>}
        <span className="font-semibold text-slate-100">{e.id}</span>
        <span className={`chip ${LANE_CLS[e.status] ?? ""}`}>{e.lane}</span>
        {at >= 0 && (
          <span className="ml-auto flex">
            <button className="px-1 text-slate-400 hover:text-slate-100 disabled:opacity-30" disabled={busy || at <= 0} title="Subir na fila" onClick={(ev) => { ev.stopPropagation(); onMove(e.id, -1); }}>↑</button>
            <button className="px-1 text-slate-400 hover:text-slate-100 disabled:opacity-30" disabled={busy || at >= last} title="Descer na fila" onClick={(ev) => { ev.stopPropagation(); onMove(e.id, 1); }}>↓</button>
          </span>
        )}
      </div>
      <div className="mt-0.5 line-clamp-2 text-slate-300">{e.name}</div>
      <div className="mt-1 text-[11px] text-slate-400">
        {e.done}/{e.cards} cards · {money(e.spent_usd)}{e.budget_usd > 0 ? ` de ${e.budget_usd.toFixed(2)}` : ""}
        {e.stalled && <span className="text-amber-300"> · parado</span>}
        {e.over_budget && <span className="text-red-300"> · passou do teto</span>}
      </div>
      <div className="mt-1"><Meter value={pct(e.done, e.cards)} /></div>
      {budget != null && budget >= 80 && <div className="mt-0.5"><Meter value={budget} alert={80} /></div>}
    </div>
  );
}

function EpicDetailView({ slug, id, view, busy, run, tab, setTab, onOpenStory, onOpenSprint, onBrainstorm }: {
  slug: string; id: string; view: ProductView; busy: boolean; run: Run; tab: Tab; setTab: (t: Tab) => void;
  onOpenStory: (id: string) => void; onOpenSprint: (id: string) => void; onBrainstorm?: (text: string, epicId?: string) => void;
}) {
  const [d, setD] = useState<EpicDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);
  // the portfolio reloads after every action: the detail follows it
  useEffect(() => { api.epic(slug, id).then(setD).catch((e) => setErr(String(e))); }, [slug, id, view]);
  if (err) return <p className="text-sm text-red-300">{err}</p>;
  if (!d) return <p className="text-sm text-slate-400">carregando…</p>;
  const e = d.epic;
  const phase = view.phases.find((p) => p.key === e.phase);
  const set = (status: string) => run(async () => { await api.setEpic(slug, e.id, status); });
  const spentPct = e.budget_usd > 0 ? pct(e.spent_usd, e.budget_usd) : null;
  const alert = Math.round(view.settings.epic_budget_alert * 100);
  const fc = forecastText(d.forecast);
  const overDeadline = !!e.deadline && e.deadline < new Date().toISOString().slice(0, 10) && OPEN.includes(e.status);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h4 className="text-lg font-semibold text-slate-100">{e.id} · {e.name}</h4>
        <span className={`chip ${LANE_CLS[e.status] ?? ""}`}>{e.lane}</span>
        {e.stalled && <span className="chip bg-amber-900/50 text-amber-200" title={`Nada entregue nos últimos ${view.settings.stall_sprints} sprints encerrados`}>parado</span>}
        {e.over_budget && <span className="chip bg-red-900/50 text-red-200">passou do teto</span>}
        {d.objective && <span className="chip bg-violet-900/50 text-violet-200" title="Objetivo para o qual este épico trabalha">{d.objective.title}</span>}
        <span className="w-full text-xs text-slate-400">
          {phase ? `Fase ${phase.name} · ` : ""}criado em {dmy(e.created_at)}{e.started_at ? ` · começou em ${dmy(e.started_at)}` : ""}{e.deadline ? ` · prazo ${dmy(e.deadline)}` : ""}
        </span>
        {e.goal && <span className="w-full text-sm text-slate-300">Objetivo: {e.goal}</span>}
      </div>
      <SubTabs<Tab> tabs={[["overview", "Visão geral"], ["stories", `Histórias (${d.stories.length})`], ["edit", "Definição e limites"]]} tab={tab} setTab={setTab}
        right={tab === "overview" && d.sprints.length > 0 ? <button className="btn-ghost text-xs" onClick={() => setAsTable((v) => !v)}>{asTable ? "ver gráfico" : "ver como tabela"}</button> : undefined} />
      {tab === "overview" && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            <Tile label="Progresso" value={`${pct(e.done, e.cards)}%`} note={`${e.done} de ${e.cards} cards entregues`} />
            <Tile label="Gasto" value={money(e.spent_usd)} note={e.budget_usd > 0 ? `de ${money(e.budget_usd)} (${spentPct}%)` : "sem teto"} tone={spentPct == null ? undefined : spentPct >= 100 ? "bad" : spentPct >= alert ? "warn" : undefined} />
            <Tile label="Falta (previsão)" value={fc.value} note={fc.note} />
            <Tile label="Ritmo" value={d.forecast.pace ? `${d.forecast.pace} / sprint` : "—"} note="cards entregues, média dos últimos 3 sprints" />
            <Tile label="Custo por card" value={d.forecast.per_card_usd == null ? "—" : usd(d.forecast.per_card_usd)} note="dos cards já entregues" />
            <Tile label="Prazo" value={e.deadline ? dmy(e.deadline) : "—"} note={e.deadline ? (overDeadline ? "passou" : "dentro") : "sem prazo"} tone={overDeadline ? "bad" : undefined} />
          </div>
          <section>
            <h5 className="mb-1 text-sm font-semibold text-slate-200">Burn-up do épico</h5>
            <p className="mb-2 text-[11px] text-slate-500">Ao fim de cada sprint: quantos cards o épico tinha (escopo) e quantos já estavam entregues. A distância entre as linhas é o que falta; se o escopo sobe, entrou trabalho no caminho.</p>
            <BurnLines points={d.sprints} asTable={asTable} empty="Nenhum sprint passou por este épico ainda." />
          </section>
          {d.sprints.length > 0 && !asTable && (
            <section>
              <h5 className="mb-2 text-sm font-semibold text-slate-200">Sprint a sprint</h5>
              <SprintTable points={d.sprints} onPick={onOpenSprint} />
            </section>
          )}
          <section className="grid gap-3 md:grid-cols-2">
            <Fact label="Aposta" text={e.hypothesis} empty="Sem aposta escrita: “acreditamos que …; saberemos pela métrica …”." />
            <Fact label="Métrica" text={e.metric} empty="Sem métrica: o épico não tem como provar que deu certo." />
            <Fact label="Pronto quando" text={e.done_when} empty="Sem critério de pronto." />
            <Fact label="Nota da revisão (RICE)" text={d.score == null ? "" : `${d.score.toFixed(1)} · alcance ${e.reach || "1"} × impacto ${e.impact} × confiança ${e.confidence}% ÷ ${money(e.effort_usd)} previstos`} empty="Ainda sem nota: use “Revisar ordem”." />
          </section>
          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs">
            {(e.status === "running" || e.status === "next") && onBrainstorm && (
              <button className="btn-ghost text-amber-300 hover:text-amber-200" title="Abrir brainstorm focado em funcionalidades para concluir este épico" onClick={() => {
                onBrainstorm(`Quero fazer um brainstorm focado no épico '${e.name}' (${e.id})${e.goal ? ` · Meta: ${e.goal}` : ""}${e.metric ? ` · Métrica: ${e.metric}` : ""}${e.done_when ? ` · Pronto quando: ${e.done_when}` : ""}. Antes de propor qualquer coisa, me diga em poucas linhas o que já existe e o que falta, e pergunte o que eu quero mudar, completar ou deixar de fora neste épico.`, e.id);
              }}><Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Brainstorm</button>
            )}
            {e.status === "later" && <button className="btn-ghost" disabled={busy} onClick={() => set("next")}>Pôr na fila</button>}
            {e.status === "next" && <button className="btn-ghost" disabled={busy} onClick={() => set("running")}>Começar já</button>}
            {(e.status === "next" || e.status === "running") && <button className="btn-ghost" disabled={busy} onClick={() => set("later")}>Para depois</button>}
            {e.status === "measuring" && <button className="btn-ghost" disabled={busy} onClick={() => set("running")}>Mais trabalho</button>}
            {OPEN.includes(e.status) && <button className="btn-ghost text-emerald-300" disabled={busy} onClick={() => set("done")}>Concluir</button>}
            {OPEN.includes(e.status) && <button className="btn-ghost text-red-300" disabled={busy} onClick={() => { if (window.confirm(`Abandonar o épico ${e.name}?`)) set("dropped"); }}>Abandonar</button>}
            {!OPEN.includes(e.status) && <button className="btn-ghost" disabled={busy} onClick={() => set("later")}>Reabrir</button>}
          </div>
        </div>
      )}
      {tab === "stories" && <EpicStories d={d} onOpenStory={onOpenStory} onOpenSprint={onOpenSprint} />}
      {tab === "edit" && <EpicForm key={e.id + e.updated_at} slug={slug} e={e} view={view} busy={busy} run={run} />}
    </div>
  );
}

function NewEpicForm({ busy, onSave, onCancel }: { busy: boolean; onSave: (body: { name: string; goal: string; metric: string; hypothesis: string; done_when: string }) => void; onCancel: () => void }) {
  const [f, setF] = useState({ name: "", goal: "", metric: "", hypothesis: "", done_when: "" });
  const field = "mt-1 w-full rounded-md border border-line bg-ink px-2 py-1 text-sm";
  const text = (k: keyof typeof f, label: string, ph = "") => (
    <label className="block text-xs text-slate-400">{label}
      <input className={field} value={f[k]} placeholder={ph} onChange={(ev) => setF({ ...f, [k]: ev.target.value })} />
    </label>
  );
  return (
    <div className="space-y-3">
      <h4 className="text-lg font-semibold text-slate-100">Novo épico</h4>
      <p className="text-xs text-slate-400">Um épico é uma aposta com resultado medível: ele entra no fim da fila e começa quando abrir vaga. Os cards entram nele pelo brainstorm (botão 💡 do épico) ou pela história.</p>
      <div className="grid gap-3 md:grid-cols-2">
        {text("name", "Nome", "ex.: Publicar o jogo na internet")}
        {text("goal", "Objetivo", "o que muda para quem usa")}
        {text("metric", "Métrica (obrigatória)", "ex.: pessoas jogando pelo endereço público por semana")}
        {text("done_when", "Pronto quando", "o que precisa ser verdade, medido")}
      </div>
      {text("hypothesis", "Aposta", "Acreditamos que …; saberemos pela métrica …")}
      <div className="flex justify-end gap-2">
        <button className="btn-ghost" onClick={onCancel}>Cancelar</button>
        <button className="btn-primary" disabled={busy || !f.name.trim() || !f.metric.trim()} onClick={() => onSave(f)}>Criar épico</button>
      </div>
    </div>
  );
}

function Fact({ label, text, empty }: { label: string; text: string; empty: string }) {
  return (
    <div className="rounded-md border border-line bg-ink/60 p-2 text-xs">
      <div className="text-[11px] text-slate-400">{label}</div>
      {text ? <div className="text-slate-200">{text}</div> : <div className="text-slate-500">{empty}</div>}
    </div>
  );
}

function EpicStories({ d, onOpenStory, onOpenSprint }: { d: EpicDetail; onOpenStory: (id: string) => void; onOpenSprint: (id: string) => void }) {
  if (!d.stories.length) return <p className="text-sm text-slate-400">Nenhum card neste épico ainda. Os cards nascem do brainstorm ou do Product Owner na reunião de sprint.</p>;
  const order = ["AWAITING_FOUNDER", "DEV", "TEST", "REVIEW", "PLAN", "SPEC", "BACKLOG", "DONE", "CANCELLED"];
  const rows = [...d.stories].sort((a, b) => order.indexOf(a.stage) - order.indexOf(b.stage));
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="text-slate-500"><tr>{["História", "Etapa", "Sprint", "Custo", "Como move a métrica"].map((h) => <th key={h} className="whitespace-nowrap py-1 pr-3">{h}</th>)}</tr></thead>
        <tbody className="text-slate-300">
          {rows.map((s) => (
            <tr key={s.id} className="border-t border-line align-top">
              <td className="py-1.5 pr-3"><button className="text-left hover:text-brand" onClick={() => onOpenStory(s.id)}><span className="text-slate-500">{s.id}</span> {s.title}</button></td>
              <td className={`whitespace-nowrap pr-3 ${STAGE_CLS[s.stage] ?? "text-sky-300"}`}>{STAGE[s.stage] ?? s.stage.toLowerCase()}</td>
              <td className="whitespace-nowrap pr-3">{s.sprint ? <button className="hover:text-brand" onClick={() => onOpenSprint(s.sprint)}>{s.sprint}</button> : <span className="text-slate-500">—</span>}</td>
              <td className="whitespace-nowrap pr-3">{usd(s.cost_usd)}</td>
              <td className="pr-3 text-slate-400">{s.why || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EpicForm({ slug, e, view, busy, run }: { slug: string; e: ProductEpic; view: ProductView; busy: boolean; run: Run }) {
  const [f, setF] = useState({ name: e.name, goal: e.goal, metric: e.metric, hypothesis: e.hypothesis, done_when: e.done_when, reach: e.reach, budget_usd: String(e.budget_usd || ""), deadline: e.deadline || "", objective_id: e.objective_id });
  const phase = view.phases.find((p) => p.status === "current");
  const room = phase && phase.budget_usd > 0 ? phase.budget_usd - phase.allocated_usd + (e.budget_usd || 0) : null;
  const field = "mt-1 w-full rounded-md border border-line bg-ink px-2 py-1 text-sm";
  const text = (k: keyof typeof f, label: string, ph = "") => (
    <label className="block text-xs text-slate-400">{label}
      <input className={field} value={f[k]} placeholder={ph} onChange={(ev) => setF({ ...f, [k]: ev.target.value })} />
    </label>
  );
  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-2">
        {text("name", "Nome")}
        {text("goal", "Objetivo")}
        {text("metric", "Métrica (como saber que deu certo)")}
        {text("done_when", "Pronto quando", "o que precisa ser verdade, medido")}
      </div>
      {text("hypothesis", "Aposta", "Acreditamos que …; saberemos pela métrica …")}
      <div className="grid gap-3 md:grid-cols-4">
        {text("reach", "Alcance (pessoas por mês)", "ex.: 200")}
        {text("budget_usd", room != null ? `Teto em US$ (cabe ${room.toFixed(2)})` : "Teto em US$ (vazio = sem teto)")}
        <label className="block text-xs text-slate-400">Prazo{phase?.deadline ? ` (até ${dmy(phase.deadline)})` : ""}
          <input type="date" className={field} value={f.deadline} max={phase?.deadline || undefined} onChange={(ev) => setF({ ...f, deadline: ev.target.value })} />
        </label>
        <label className="block text-xs text-slate-400">Objetivo da fase
          <select className={field} value={f.objective_id} onChange={(ev) => setF({ ...f, objective_id: ev.target.value })}>
            <option value="">nenhum</option>
            {view.objectives.filter((o) => o.status === "active" || o.id === e.objective_id).map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
          </select>
        </label>
      </div>
      <p className="text-[11px] text-slate-500">O alcance é seu: o PM nunca o estima. Teto e prazo de um épico ficam dentro dos da fase (Descoberta, MVP e Validação).</p>
      <div className="text-right">
        <button className="btn-primary" disabled={busy || !f.name.trim()} onClick={() => run(async () => {
          await api.editEpic(slug, e.id, { ...f, budget_usd: Number(f.budget_usd.replace(",", ".")) || 0 });
          return "Épico salvo.";
        })}>Salvar épico</button>
      </div>
    </div>
  );
}

function PortfolioRules({ slug, view, busy, run }: { slug: string; view: ProductView; busy: boolean; run: Run }) {
  const s = view.settings;
  const sel = "rounded-md border border-line bg-ink px-1 py-0.5 text-xs";
  const save = (body: Record<string, number>) => run(async () => { await api.productSettings(slug, body); });
  return (
    <details className="rounded-md border border-line/60 p-2 text-[11px] text-slate-400">
      <summary className="cursor-pointer text-xs font-semibold text-slate-300">Regras do portfólio</summary>
      <div className="mt-2 space-y-1.5">
        <label className="flex items-center justify-between gap-2">Épicos em andamento ao mesmo tempo
          <select className={sel} value={s.epic_wip} disabled={busy} onChange={(ev) => save({ epic_wip: Number(ev.target.value) })}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label className="flex items-center justify-between gap-2">PM revisa a ordem a cada
          <select className={sel} value={s.portfolio_review_sprints} disabled={busy} onChange={(ev) => save({ portfolio_review_sprints: Number(ev.target.value) })}>
            <option value={0}>nunca (só no botão)</option>
            {[1, 2, 3, 4, 6].map((n) => <option key={n} value={n}>{n} sprint(s)</option>)}
          </select>
        </label>
        <label className="flex items-center justify-between gap-2">Meta de cards em épicos no sprint
          <select className={sel} value={s.epic_share} disabled={busy} onChange={(ev) => save({ epic_share: Number(ev.target.value) })}>
            {[0.5, 0.6, 0.7, 0.8, 0.9].map((n) => <option key={n} value={n}>{Math.round(n * 100)}%</option>)}
          </select>
        </label>
        <label className="flex items-center justify-between gap-2">Aviso de teto do épico em
          <select className={sel} value={s.epic_budget_alert} disabled={busy} onChange={(ev) => save({ epic_budget_alert: Number(ev.target.value) })}>
            {[0.5, 0.7, 0.8, 0.9, 1].map((n) => <option key={n} value={n}>{Math.round(n * 100)}%</option>)}
          </select>
        </label>
      </div>
    </details>
  );
}
