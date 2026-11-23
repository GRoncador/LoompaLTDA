import { useLayoutEffect, useRef, useState } from "react";
import type { EngineState, FactoryRef, HarnessState, InFlight, Overview, PlanUsage } from "../types";
import logo from "../assets/loompa-logo.png";
import { Icon } from "./Icon";
import TestMenu from "./TestMenu";

export default function Header(props: {
  factories: FactoryRef[]; slug: string | null; overview: Overview | null; connected: boolean;
  onSwitch: (slug: string) => void; onNewFactory: () => void; onEngine: (action: "start" | "pause" | "stop") => void; onSettings: () => void; onFinance: () => void; onSprints: () => void; onFactory: () => void;
  onDesign: () => void; designPending: number; onGrowth?: () => void; onPublish: () => void;
  onDocuments: () => void; onPhoenix: () => void;
}) {
  const { factories, slug, overview, connected } = props;
  const fin = overview?.finance;
  // One line while the three groups fit; the middle one is centred in the room between the
  // other two, not on the page. Only when they do not fit does the middle drop to a line of its
  // own, centred below, with the factory's and the line's buttons above it (Founder, 29/10).
  const bar = useRef<HTMLElement>(null);
  const left = useRef<HTMLDivElement>(null);
  const mid = useRef<HTMLDivElement>(null);
  const right = useRef<HTMLDivElement>(null);
  const [stacked, setStacked] = useState(false);
  useLayoutEffect(() => {
    const el = bar.current;
    if (!el) return;
    const measure = () => {
      const cs = getComputedStyle(el);
      const room = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
      const gap = parseFloat(cs.columnGap) || 0;
      // each group's own width laid out on one line, whatever room it has now (a stacked middle
      // spans the whole bar and would never fit back otherwise)
      const natural = (g: HTMLElement | null) => {
        if (!g) return 0;
        const kids = [...g.children].filter((c) => (c as HTMLElement).offsetWidth > 0) as HTMLElement[];
        const inner = parseFloat(getComputedStyle(g).columnGap) || 0;
        return kids.reduce((w, c) => w + c.offsetWidth, 0) + inner * Math.max(0, kids.length - 1);
      };
      const need = natural(left.current) + natural(mid.current) + natural(right.current) + 2 * gap;
      setStacked(need > room);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    for (const r of [left, mid, right]) if (r.current) ro.observe(r.current);
    return () => ro.disconnect();
  }, [overview !== null]);
  return (
    <header ref={bar} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-panel px-4 py-2">
      {/* left: factory (logo, company, settings, traces, cost); middle: product work; right: only the line's actions */}
      <div ref={left} className="flex flex-none flex-wrap items-center justify-start gap-3">
      {/* the logo opens what the Loompa found about itself: it is the Loompa's, not a factory's */}
      <button className="flex items-center gap-2 rounded-md px-1 hover:bg-line disabled:hover:bg-transparent" disabled={!slug} title="O que o Loompa achou sobre si mesmo: ajustes e correções do próprio Loompa" onClick={props.onFactory}>
        <img src={logo} alt="" className="h-7 w-7" />
        <span className="font-pixel text-[11px] tracking-wider text-brand">LOOMPA LTDA</span>
      </button>
      <label className="flex items-center gap-2 text-sm">
        <span className="hidden text-slate-400 2xl:inline">Empresa ativa</span>
        {/* the last option opens the new-factory wizard instead of switching to it */}
        <select className="rounded-md border border-line bg-ink px-2 py-1 text-sm" value={slug ?? ""} onChange={(e) => (e.target.value === NEW ? props.onNewFactory() : props.onSwitch(e.target.value))}>
          {factories.length === 0 && <option value="">(nenhuma)</option>}
          {factories.map((f) => <option key={f.slug} value={f.slug} disabled={!f.exists}>{f.name}{f.engine ? " ●" : ""}</option>)}
          <option value={NEW}>+ Nova fábrica…</option>
        </select>
      </label>
      {overview && (
        <>
          {/* only the gear: same size and hover as the budget item beside it */}
          <button className="flex items-center rounded-md px-1.5 py-0.5 text-sm text-slate-300 hover:bg-line" aria-label="Configurações" title="Configurações: provedores, modelos, chaves e orçamento" onClick={props.onSettings}><Icon name="settings" className="h-4 w-4" /></button>
          <button className="flex items-center rounded-md px-1.5 py-0.5 text-sm text-slate-300 hover:bg-line" aria-label="Rastros" title="Rastros no Phoenix: cada etapa, consulta ao modelo e ferramenta de cada história, num visor nesta máquina" onClick={props.onPhoenix}><Icon name="radio" className="h-4 w-4" /></button>
          {fin && (
            <button
              className={`flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-sm hover:bg-line ${ringText(fin.cap_usd > 0 ? Math.round(Math.min(Math.max(fin.period_usd / fin.cap_usd, 0), 1) * 100) : 0)}`}
              title={`Pago por chamada (APIs pré-pagas), hoje: US$ ${fin.today_usd.toFixed(2)}\n${fin.period === "weekly" ? "Na semana" : "No mês"}: US$ ${fin.period_usd.toFixed(2)} de US$ ${fin.cap_usd.toFixed(2)}${(fin.plans ?? []).map((p) => `\nPlano ${p.label} (à parte): ~US$ ${p.month_cost_usd.toFixed(2)} de US$ ${p.price_usd.toFixed(2)} nos últimos 30 dias`).join("")}\nClique para ver custos por dia, papel e modelo`}
              onClick={props.onFinance}
            >
              <Icon name="wallet" className="h-3.5 w-3.5" /> ${fin.today_usd.toFixed(2)}
              <BudgetRing used={fin.cap_usd > 0 ? fin.period_usd / fin.cap_usd : 0} />
            </button>
          )}
          {(fin?.plans?.length ?? 0) > 0 && <PlanLimits plans={fin!.plans!} />}
          {overview.factory.dry_run && <span className="chip bg-amber-900/60 text-amber-200">simulação</span>}
        </>
      )}
      </div>
      <div ref={mid} className={`flex items-center justify-center gap-3 ${stacked ? "order-last w-full flex-wrap" : "min-w-0 flex-1 flex-nowrap"}`}>
        {overview?.factory.kickoff && (
          <span className="chip bg-raised text-slate-300" title="Documentos, design, entregas, publicação e growth abrem quando o plano do brainstorm de abertura for gravado">
            Abertura da fábrica em andamento
          </span>
        )}
        {overview && !overview.factory.kickoff && (
          <>
            <button className="btn-ghost" title="Documentos: empresa, decisões, constituição, especificações, lições, design, crescimento e relatórios" onClick={props.onDocuments}><Icon name="bookOpen" className="mr-1 h-3.5 w-3.5" />Documentos</button>
            <button className="btn-ghost" title="Telas para aprovar, base visual e referências" onClick={props.onDesign}><Icon name="palette" className="mr-1 h-3.5 w-3.5" />Design{props.designPending > 0 ? ` (${props.designPending})` : ""}</button>
            <button className="btn-ghost" title="Entregas: sprints, épicos e fases do produto — andamento, previsão, custo e decisões" onClick={props.onSprints}><Icon name="flag" className="mr-1 h-3.5 w-3.5" />Entregas</button>
            {slug && <TestMenu slug={slug} onPublish={props.onPublish} />}
            <button className="btn-ghost" title="Onde o produto está publicado: versão de teste, versão no ar, manutenção e conta do servidor" onClick={props.onPublish}><Icon name="globe" className="mr-1 h-3.5 w-3.5" />Publicação</button>
            {props.onGrowth && <button className="btn-ghost" title="Plano de marketing, textos, e-mails, posts e anúncios para você revisar" onClick={props.onGrowth}><Icon name="megaphone" className="mr-1 h-3.5 w-3.5" />Growth</button>}
          </>
        )}
      </div>
      <div ref={right} className="ml-auto flex flex-none flex-wrap items-center justify-end gap-3">
        {overview && !overview.factory.kickoff && <>
            {overview.factory.harness && <HarnessChip q={overview.factory.harness} />}
            <EngineButtons state={overview.factory.engine_state ?? (overview.factory.engine ? "running" : "stopped")} inFlight={overview.factory.in_flight ?? []} onEngine={props.onEngine} />
        </>}
        <span className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-400" : "bg-red-500"}`} title={connected ? "tempo real conectado" : "reconectando…"} />
      </div>
    </header>
  );
}

const NEW = "__new__";

/** How much of the period's budget is spent, as a small ring with the percentage beside it:
 *  the exact amounts are in the tooltip and in the costs panel. */
const WINDOW_LABEL: Record<string, string> = { "5h": "5h", "1w": "7d", "1m": "30d" };
const PLAN_KEY = "loompa.header.plan";
const WINDOW_NAME: Record<string, string> = { "5h": "Janela de 5 horas", "1w": "Janela de 7 dias", "1m": "Janela de 30 dias" };

/** "hoje às 14:05", "amanhã às 09:30" or "12/11 às 18:00", in the browser's time zone. */
function when(iso: string | undefined): string {
  const d = new Date(iso ?? "");
  if (Number.isNaN(d.getTime())) return "";
  const hm = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(new Date())) / 86_400_000);
  if (diff === 0) return `hoje às ${hm}`;
  if (diff === 1) return `amanhã às ${hm}`;
  return `${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} às ${hm}`;
}

/** Plan 25.8c: the allowance windows of one flat plan, beside the pay-per-call wallet. With more
 *  than one plan, a menu picks which one shows (kept in this browser). */
function PlanLimits({ plans }: { plans: PlanUsage[] }) {
  const [pick, setPick] = useState<string>(() => { try { return localStorage.getItem(PLAN_KEY) ?? ""; } catch { return ""; } });
  const plan = plans.find((p) => p.provider === pick) ?? plans[0];
  const choose = (provider: string) => { setPick(provider); try { localStorage.setItem(PLAN_KEY, provider); } catch { /* the choice lasts this visit */ } };
  const tip = [
    `Plano ${plan.label} (${plan.plan.replace("_", " ")}), US$ ${plan.price_usd.toFixed(2)}/mês, somando todas as fábricas.`,
    `Custo estimado do plano nos últimos 30 dias: US$ ${plan.month_cost_usd.toFixed(2)} (a parte de cada chamada no limite do plano, vezes o preço; fora do teto).`,
    `Pela tabela, essas ${plan.calls} chamadas custariam US$ ${plan.month_list_usd.toFixed(2)}.`,
    "",
    ...plan.windows.flatMap((w) => [
      `• ${WINDOW_NAME[w.key] ?? w.key}: ${Math.round(w.fraction * 100)}% — US$ ${w.used_usd.toFixed(2)} de ${w.limit_usd.toFixed(2)}${w.model ? ` (mais usado: ${w.model})` : ""}`,
      w.clears_at
        ? `   começa a liberar ${when(w.frees_at)} · zera ${when(w.clears_at)}, se nada mais rodar`
        : "   vazia",
    ]),
    "",
    "As janelas andam com o tempo: cada chamada sai da conta 5 horas, 7 dias ou 30 dias depois de feita, e as barras são recalculadas sozinhas a cada minuto.",
    "Um limite só para todos os modelos: cada um conta pelo seu peso (o MiMo Pro conta 4 vezes o preço de tabela). Contado pelas chamadas desta máquina: uso fora do Loompa não entra.",
  ].join("\n");
  return (
    <span className="flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-xs text-slate-300" title={tip}>
      {plans.length > 1 ? (
        <select className="rounded bg-transparent text-xs text-slate-300 hover:bg-line" value={plan.provider} onChange={(e) => choose(e.target.value)} aria-label="Plano mostrado">
          {plans.map((p) => <option key={p.provider} value={p.provider}>{p.label}</option>)}
        </select>
      ) : <Icon name="calendar" className="h-3.5 w-3.5" />}
      {plan.windows.map((w) => {
        const pct = Math.round(Math.min(Math.max(w.fraction, 0), 1) * 100);
        const color = ringColor(pct);
        const r = 6;
        const c = 2 * Math.PI * r;
        return (
          <span key={w.key} className="flex items-center gap-0.5" aria-label={`${WINDOW_NAME[w.key] ?? w.key}: ${pct}%`}>
            <span className="text-[10px] text-slate-500">{WINDOW_LABEL[w.key] ?? w.key}</span>
            <svg viewBox="0 0 16 16" className="h-4 w-4 -rotate-90" aria-hidden>
              <circle cx="8" cy="8" r={r} fill="none" stroke="#334155" strokeWidth="2.5" />
              <circle cx="8" cy="8" r={r} fill="none" stroke={color} strokeWidth="2.5" strokeDasharray={`${(c * pct) / 100} ${c}`} strokeLinecap="round" />
            </svg>
            <span className="tabular-nums text-slate-400">{pct}%</span>
          </span>
        );
      })}
    </span>
  );
}

/** Every ring of the header: green up to 60%, amber from 60% to 90%, red from 90% (Gustavo, 08/11). */
function ringColor(pct: number): string {
  return pct >= 90 ? "#f87171" : pct >= 60 ? "#fcd34d" : "#34d399";
}

/** The same bands for text beside a ring (the wallet's amount). */
function ringText(pct: number): string {
  return pct >= 90 ? "text-red-400" : pct >= 60 ? "text-amber-300" : "text-emerald-400";
}

function BudgetRing({ used }: { used: number }) {
  const pct = Math.round(Math.min(Math.max(used, 0), 1) * 100);
  const r = 6;
  const c = 2 * Math.PI * r;
  const color = ringColor(pct);
  return (
    <span className="flex items-center gap-1 text-xs text-slate-400" aria-label={`${pct}% do orçamento usado`}>
      <svg viewBox="0 0 16 16" className="h-4 w-4 -rotate-90">
        <circle cx="8" cy="8" r={r} fill="none" stroke="#334155" strokeWidth="2.5" />
        <circle cx="8" cy="8" r={r} fill="none" stroke={color} strokeWidth="2.5" strokeDasharray={`${(c * pct) / 100} ${c}`} strokeLinecap="round" />
      </svg>
      {pct}%
    </span>
  );
}

/** Play and pause take turns; stop sits beside them while the line runs or is pausing, enabled
 *  only while something is in flight and always confirmed first. Paused or off, it is hidden. */
/** The founder's harness session (ADR-0096), always shown while the factory is in harness mode:
 *  whether a session is open, the work it is doing and the work waiting for it. Red when work
 *  waits with no session open, amber when something is not right (two sessions, another folder,
 *  a session while the harness is off); the notes say what to do. */
function HarnessChip({ q }: { q: HarnessState }) {
  const since = q.oldest ? Math.max(1, Math.round((Date.now() - new Date(q.oldest).getTime()) / 60000)) : 0;
  const stuck = q.on && q.queued > 0 && q.sessions === 0;
  const tone = stuck ? "bg-red-900/70 text-red-100" : q.notes.length ? "bg-amber-900/60 text-amber-200" : "bg-violet-900/50 text-violet-200";
  const session = q.sessions === 0 ? "sem sessão" : q.sessions === 1 ? "sessão aberta" : `${q.sessions} sessões`;
  const work = [q.working ? `${q.working} em andamento` : "", q.queued ? `${q.queued} na fila${since ? ` há ${since} min` : ""}` : ""].filter(Boolean).join(" · ");
  const title = [
    q.on ? "Modo harness: as sessões dos papéis escolhidos rodam na sessão do Claude Code que você abre, na cota do seu plano." : "O harness está desligado nesta fábrica.",
    ...q.notes.map((n) => `• ${n}`),
  ].join("\n");
  return (
    <span className={`chip ${tone}`} title={title}>
      <Icon name="radio" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />
      {q.on ? "Modo harness" : "harness desligado"} · {session}{work ? ` · ${work}` : ""}
    </span>
  );
}

function EngineButtons({ state, inFlight, onEngine }: { state: EngineState; inFlight: InFlight[]; onEngine: (a: "start" | "pause" | "stop") => void }) {
  const playing = state === "running";
  const busy = (state === "running" || state === "pausing") && inFlight.length > 0;
  const stop = () => {
    const what = inFlight.map((f) => `• ${f.story} — há ${Math.max(1, Math.round(f.minutes))} min${f.doing ? ` (${f.doing})` : ""}`).join("\n");
    const ok = window.confirm(
      `Parar a esteira agora?\n\nIsto interrompe o que está em andamento, inclusive as chamadas aos modelos no meio, e esse trabalho será refeito quando a esteira voltar:\n${what}\n\nPara esperar as chamadas terminarem sem perder nada, use Pausar.`,
    );
    if (ok) onEngine("stop");
  };
  const label = {
    running: <><Icon name="pause" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Pausar</>,
    pausing: <><Icon name="play" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Retomar</>,
    paused: <><Icon name="play" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Retomar</>,
    stopped: <><Icon name="play" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Ligar esteira</>,
  }[state];
  const title = {
    running: "Não começa nada novo; as chamadas em andamento terminam e cada história para onde estiver, sem perder trabalho",
    pausing: `Pausando: ${inFlight.length} história(s) terminando a chamada em andamento. Retomar cancela a pausa`,
    paused: "Pausada: nada rodando. Retomar segue de onde cada história parou",
    stopped: "Liga a esteira",
  }[state];
  return (
    <span className="flex items-center gap-1">
      {state === "pausing" && <span className="chip bg-amber-900/60 text-amber-200" title={title}>pausando…</span>}
      {state === "paused" && <span className="chip bg-slate-800 text-slate-300">pausada</span>}
      {/* parked, there is nothing to stop: the "pausada" tag takes its place */}
      {(state === "running" || state === "pausing") && <button className="btn-ghost disabled:opacity-40" disabled={!busy} title={busy ? "Interrompe tudo agora (pede confirmação)" : "Nada em andamento"} onClick={stop}><Icon name="stop" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Parar</button>}
      <button className={playing ? "btn-ghost" : "btn-primary"} title={title} onClick={() => onEngine(playing ? "pause" : "start")}>{label}</button>
    </span>
  );
}
