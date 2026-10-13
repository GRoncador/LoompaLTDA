import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Modal } from "./Modal";
import { Icon } from "./Icon";
import { loompaName, ROLE_NAME } from "../names";
import type { HostingCosts, OriginRow } from "../types";

type Row = { key: string; cost_usd: number; calls: number; input_tokens?: number; output_tokens?: number };
type Day = { day: string; cost_usd: number; calls: number };
type Finance = {
  period: { name: string; totals: { cost_usd: number; calls: number }; by_origin?: OriginRow[]; by_model: Row[]; by_agent: Row[]; by_role: Row[] };
  by_day: Day[];
  by_tool: { agent: string; tool: string; calls: number; tokens: number }[];
  suggestions: string[];
  hosting?: HostingCosts; // a published product's server bill (ADR-0044 §7)
};

const BAR = "#f59e0b"; // brand amber: one series, one hue
const GRID = "#272d38"; // `line`, one step off the panel surface

const usd = (v: number) => (v === 0 ? "US$ 0.00" : v >= 1 ? `US$ ${v.toFixed(2)}` : `US$ ${v.toFixed(4)}`);

/** Last 30 UTC days, oldest first, with the days nothing ran filled as zero. */
function lastDays(rows: Day[], n = 30): Day[] {
  const byDay = new Map(rows.map((r) => [r.day, r]));
  const out: Day[] = [];
  const today = new Date();
  for (let i = n - 1; i >= 0; i--) {
    const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - i));
    const key = d.toISOString().slice(0, 10);
    out.push(byDay.get(key) ?? { day: key, cost_usd: 0, calls: 0 });
  }
  return out;
}

/** Clean tick step for a max value: 1, 2 or 5 times a power of ten. */
function niceMax(max: number): { top: number; step: number } {
  if (max <= 0) return { top: 0.01, step: 0.005 };
  const raw = max / 4;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= raw) ?? raw;
  return { top: Math.ceil(max / step) * step, step };
}

/** A column rounded at its data end (top), square at the baseline. */
function columnPath(x: number, y: number, w: number, h: number): string {
  const r = Math.min(4, w / 2, h);
  if (h <= 0) return "";
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

function DailyChart({ days }: { days: Day[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 900, H = 220, left = 48, bottom = 22, top = 8;
  const plotW = W - left - 8, plotH = H - top - bottom;
  const { top: yMax, step } = niceMax(Math.max(...days.map((d) => d.cost_usd)));
  const slot = plotW / days.length;
  const bw = Math.min(24, slot - 2); // 2px surface gap between neighbours, never wider than 24
  const y = (v: number) => top + plotH - (v / yMax) * plotH;
  const ticks = Array.from({ length: Math.round(yMax / step) + 1 }, (_, i) => i * step);
  const h = hover !== null ? days[hover] : null;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Custo por dia nos últimos 30 dias" onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={left} x2={W - 8} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
            <text x={left - 6} y={y(t) + 3} textAnchor="end" className="fill-slate-500 text-[10px]">{t < 0.01 && t > 0 ? t.toFixed(3) : t.toFixed(2)}</text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = left + i * slot + (slot - bw) / 2;
          return (
            <g key={d.day} onMouseEnter={() => setHover(i)}>
              {/* hit target: the whole slot, taller than the mark */}
              <rect x={left + i * slot} y={top} width={slot} height={plotH} fill="transparent" />
              <path d={columnPath(x, y(d.cost_usd), bw, top + plotH - y(d.cost_usd))} fill={BAR} opacity={hover === null || hover === i ? 1 : 0.45} />
            </g>
          );
        })}
        {[0, Math.floor(days.length / 2), days.length - 1].map((i) => (
          <text key={i} x={left + i * slot + slot / 2} y={H - 6} textAnchor="middle" className="fill-slate-500 text-[10px]">{days[i].day.slice(8, 10)}/{days[i].day.slice(5, 7)}</text>
        ))}
      </svg>
      {h && hover !== null && (
        <div className="pointer-events-none absolute top-0 rounded-md border border-line bg-ink px-2 py-1 text-xs shadow" style={{ left: `${Math.min(80, ((left + hover * slot) / W) * 100)}%` }}>
          <div className="text-slate-400">{h.day.slice(8, 10)}/{h.day.slice(5, 7)}</div>
          <div className="font-semibold text-slate-100">{usd(h.cost_usd)}</div>
          <div className="text-slate-400">{h.calls} consultas</div>
        </div>
      )}
    </div>
  );
}

function Bars({ rows, label, fmt = usd }: { rows: Row[]; label: (k: string) => string; fmt?: (v: number) => string }) {
  const shown = rows.filter((r) => r.cost_usd > 0).slice(0, 8);
  const max = Math.max(...shown.map((r) => r.cost_usd), 0);
  if (!shown.length) return <p className="text-xs text-slate-500">Nada gasto neste período.</p>;
  return (
    <ul className="space-y-1.5">
      {shown.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(0,9rem)_1fr] items-center gap-2 text-xs" title={`${label(r.key)}: ${fmt(r.cost_usd)} em ${r.calls} chamadas`}>
          <span className="truncate text-slate-300">{label(r.key)}</span>
          <span className="flex items-center gap-2">
            <span className="h-3 rounded-r" style={{ width: `${Math.max(2, (r.cost_usd / max) * 75)}%`, background: BAR }} />
            <span className="whitespace-nowrap text-slate-400">{fmt(r.cost_usd)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Table({ rows, head, valueHead = "Custo", fmt = usd }: { rows: { k: string; cost: number; calls: number }[]; head: string; valueHead?: string; fmt?: (v: number) => string }) {
  return (
    <table className="w-full text-left text-xs">
      <thead className="text-slate-500"><tr><th className="py-1">{head}</th><th>{valueHead}</th><th>Chamadas</th></tr></thead>
      <tbody className="text-slate-300">
        {rows.map((r) => <tr key={r.k} className="border-t border-line"><td className="py-1">{r.k}</td><td>{fmt(r.cost)}</td><td>{r.calls}</td></tr>)}
      </tbody>
    </table>
  );
}

// spec and research are one Analista de Negócio com two roles; costs keep them apart (ADR-0045)
const ROLE_LABEL: Record<string, string> = { ...ROLE_NAME, product: "Analista de Negócio (spec)", analyst: "Analista de Negócio (pesquisa)" };

function OriginIndicator({ origins, period }: { origins: OriginRow[]; period: string }) {
  const [expandedStories, setExpandedStories] = useState(false);
  const max = Math.max(...origins.map((o) => o.cost_usd), 0);

  return (
    <section>
      <div className="mb-2 flex items-baseline justify-between">
        <h4 className="text-sm font-semibold text-slate-200">Por origem · {period}</h4>
        <span className="text-[11px] text-slate-500">De onde vem o consumo de IA, ferramentas e servidor</span>
      </div>
      <div className="space-y-2">
        {origins.map((orig) => {
          const isUnmetered = (orig.unmetered_calls ?? 0) > 0 && orig.cost_usd === 0;
          const displayCost = isUnmetered
            ? "sem medição"
            : orig.key === "hosting" && orig.cost_usd === 0
            ? "sem leitura"
            : usd(orig.cost_usd);

          const trendColor = orig.trend.startsWith("+")
            ? "text-amber-400 bg-amber-950/40 border-amber-800/50"
            : orig.trend.startsWith("-")
            ? "text-emerald-400 bg-emerald-950/40 border-emerald-800/50"
            : "text-slate-400 bg-slate-800/40 border-slate-700/50";

          return (
            <div key={orig.key} className="rounded border border-line bg-surface/50 p-2.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-slate-200">{orig.label}</span>
                  {orig.key === "stories" && orig.stories && orig.stories.length > 0 && (
                    <button
                      type="button"
                      className="text-[11px] text-amber-400 underline hover:text-amber-300"
                      onClick={() => setExpandedStories(!expandedStories)}
                    >
                      {expandedStories ? "ocultar histórias" : `${orig.stories.length} história(s)`}
                    </button>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  <span className={`rounded border px-1.5 py-0.5 text-[10px] font-mono ${trendColor}`}>
                    {orig.trend}
                  </span>
                  <span className="font-semibold text-slate-200">{displayCost}</span>
                  <span className="w-12 text-right text-slate-400">{(orig.share * 100).toFixed(1)}%</span>
                </div>
              </div>
              <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-amber-500 transition-all"
                  style={{ width: `${Math.max(orig.cost_usd > 0 ? 3 : 0, max > 0 ? (orig.cost_usd / max) * 100 : 0)}%` }}
                />
              </div>
              {orig.key === "stories" && expandedStories && orig.stories && (
                <div className="mt-2 space-y-1 border-t border-line/60 pt-2 pl-2">
                  {orig.stories.map((st) => (
                    <div key={st.story_id} className="flex items-center justify-between text-[11px] text-slate-400">
                      <span className="truncate pr-2 font-mono text-slate-300">
                        {st.story_id} <span className="font-sans text-slate-400">{st.title}</span>
                      </span>
                      <span className="font-mono text-slate-200">{usd(st.cost_usd)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default function FinanceModal({ slug, onClose }: { slug: string; onClose: () => void }) {
  const [data, setData] = useState<Finance | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);
  useEffect(() => { api.finance(slug).then(setData).catch((e) => setError(String(e))); }, [slug]);
  const days = useMemo(() => lastDays(data?.by_day ?? []), [data]);
  const period = data?.period.name === "weekly" ? "nesta semana" : "neste mês";
  return (
    <Modal title={<><Icon name="wallet" className="mr-1.5 inline h-4 w-4 align-[-2px]" />Custos</>} onClose={onClose} wide>
      {error && <p className="text-sm text-red-300">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-400">carregando…</p>}
      {data && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-baseline gap-6">
            <div><div className="text-2xl font-semibold text-slate-100">{usd(data.period.totals.cost_usd)}</div><div className="text-xs text-slate-400">{period} · {data.period.totals.calls} consultas</div></div>
            <div><div className="text-2xl font-semibold text-slate-100">{usd(days.reduce((s, d) => s + d.cost_usd, 0))}</div><div className="text-xs text-slate-400">últimos 30 dias</div></div>
            <button className="btn-ghost ml-auto text-xs" onClick={() => setAsTable((v) => !v)}>{asTable ? "ver gráficos" : "ver como tabela"}</button>
          </div>
          <section>
            <h4 className="mb-1 text-sm font-semibold text-slate-200">Custo por dia · últimos 30 dias</h4>
            {asTable
              ? <Table head="Dia" rows={days.filter((d) => d.calls > 0).map((d) => ({ k: d.day, cost: d.cost_usd, calls: d.calls }))} />
              : <DailyChart days={days} />}
          </section>
          {data.period.by_origin && data.period.by_origin.length > 0 && (
            <OriginIndicator origins={data.period.by_origin} period={period} />
          )}
          <div className="grid gap-5 md:grid-cols-2">
            <section>
              <h4 className="mb-2 text-sm font-semibold text-slate-200">Por papel · {period}</h4>
              {asTable
                ? <Table head="Papel" rows={data.period.by_role.map((r) => ({ k: ROLE_LABEL[r.key] ?? r.key, cost: r.cost_usd, calls: r.calls }))} />
                : <Bars rows={data.period.by_role} label={(k) => ROLE_LABEL[k] ?? k} />}
            </section>
            <section>
              <h4 className="mb-2 text-sm font-semibold text-slate-200">Por modelo · {period}</h4>
              {asTable
                ? <Table head="Modelo" rows={data.period.by_model.map((r) => ({ k: r.key, cost: r.cost_usd, calls: r.calls }))} />
                : <Bars rows={data.period.by_model} label={(k) => k.split("/").pop() ?? k} />}
            </section>
          </div>
          {data.by_tool.length > 0 && (
            <section>
              <h4 className="mb-1 text-sm font-semibold text-slate-200">O que as ferramentas trouxeram para o contexto · {period}</h4>
              <p className="mb-2 text-[11px] text-slate-500">Tokens de leitura por Loompa e ferramenta; é daqui que vem a maior parte do custo de entrada.</p>
              {asTable
                ? <Table head="Loompa · ferramenta" valueHead="Tokens" fmt={(v) => v.toLocaleString("pt-BR")} rows={data.by_tool.map((r) => ({ k: `${loompaName(r.agent)} · ${r.tool}`, cost: r.tokens, calls: r.calls }))} />
                : <Bars rows={data.by_tool.map((r) => ({ key: `${loompaName(r.agent)} · ${r.tool}`, cost_usd: r.tokens, calls: r.calls }))} label={(k) => k} fmt={(v) => (v < 1000 ? `${v} tokens` : `${(v / 1000).toFixed(1)} mil tokens`)} />}
            </section>
          )}
          {data.hosting?.platform && (
            <section>
              <h4 className="mb-1 text-sm font-semibold text-slate-200">Conta do servidor · este mês</h4>
              {data.hosting.at ? (
                data.hosting.known ? (
                  <p className="text-xs text-slate-300">
                    {usd(data.hosting.usd ?? 0)} até agora
                    {data.hosting.projected != null && <> · projeção para o mês {usd(data.hosting.projected)}</>}
                    {data.hosting.budget ? <> · orçamento {usd(data.hosting.budget)}</> : null}
                    <span className="text-slate-500"> · soma-se aos tokens acima</span>
                  </p>
                ) : <p className="text-xs text-slate-400">Sem leitura: {data.hosting.reason}</p>
              ) : <p className="text-xs text-slate-500">Lida na primeira manutenção, depois da primeira publicação.</p>}
            </section>
          )}
          {data.suggestions.length > 0 && (
            <section>
              <h4 className="mb-1 text-sm font-semibold text-slate-200">Sugestões do Finance Loompa</h4>
              <ul className="list-disc space-y-1 pl-5 text-xs text-slate-300">{data.suggestions.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </section>
          )}
        </div>
      )}
    </Modal>
  );
}
