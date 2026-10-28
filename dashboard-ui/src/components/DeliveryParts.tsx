import { useState } from "react";
import type { DeliveryForecast, DeliveryPoint } from "../types";
import { GRID, Legend, usd } from "./SprintsTab";

// The epic and phase burn-up: the scope line above, the delivered line below, one point per
// sprint end. The gap is what is left; a scope line that climbs is work added on the way.
// The same validated dark slots as the sprint's burn-up (blue, orange).
const LINES = [
  { key: "scope", label: "Escopo (cards)", color: "#d95926" },
  { key: "done", label: "Concluídos", color: "#3987e5" },
] as const;

export const pct = (part: number, whole: number) => (whole > 0 ? Math.min(100, Math.round((100 * part) / whole)) : 0);
export const dmy = (iso: string | null | undefined) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "—");
export const money = (v: number) => `US$ ${v.toFixed(2)}`;

export function Tile({ label, value, note, tone }: { label: string; value: string; note?: string; tone?: "good" | "warn" | "bad" }) {
  const cls = tone === "bad" ? "text-red-300" : tone === "warn" ? "text-amber-300" : tone === "good" ? "text-emerald-300" : "text-slate-100";
  return (
    <div className="rounded-md border border-line bg-ink/60 p-2">
      <div className="text-[11px] text-slate-400">{label}</div>
      <div className={`text-lg font-semibold ${cls}`}>{value}</div>
      {note && <div className="text-[11px] text-slate-400">{note}</div>}
    </div>
  );
}

/** A thin bar. A budget (`alert` given) is green under the alert, amber from it, red at the
 *  end; progress (no alert) is always green: 100% delivered is the good end. */
export function Meter({ value, alert }: { value: number; alert?: number }) {
  const cls = alert == null ? "bg-emerald-500" : value >= 100 ? "bg-red-500" : value >= alert ? "bg-amber-500" : "bg-emerald-500";
  return (
    <div className="h-1 rounded bg-slate-800">
      <div className={`h-1 rounded ${cls}`} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

/** The forecast in words: "≈ 2 sprints · US$ 3.40", or why there is none yet. */
export function forecastText(f: DeliveryForecast): { value: string; note: string } {
  if (f.left === 0) return { value: "nada", note: "todos os cards entregues" };
  const sprints = f.sprints_left == null ? "sem ritmo ainda" : `≈ ${f.sprints_left} ${f.sprints_left === 1 ? "sprint" : "sprints"}`;
  const cost = f.left_usd == null ? "custo sem histórico" : `≈ ${money(f.left_usd)}`;
  return { value: sprints, note: `${f.left} ${f.left === 1 ? "card falta" : "cards faltam"} · ${cost}` };
}

export function BurnLines({ points, asTable, empty }: { points: DeliveryPoint[]; asTable: boolean; empty: string }) {
  const [hover, setHover] = useState<number | null>(null);
  if (!points.length) return <p className="text-xs text-slate-500">{empty}</p>;
  if (asTable) return <SprintTable points={points} />;
  const W = 900, H = 200, left = 32, right = 12, top = 10, bottom = 22;
  const plotW = W - left - right, plotH = H - top - bottom;
  const top_ = Math.max(...points.map((p) => p.scope), 1);
  const x = (i: number) => left + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
  const y = (v: number) => top + plotH - (v / top_) * plotH;
  const ticks = Array.from(new Set([0, Math.round(top_ / 2), top_]));
  const h = hover !== null ? points[hover] : null;
  return (
    <div>
      <Legend items={LINES.map((l) => ({ label: l.label, color: l.color }))} />
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Escopo e cards concluídos ao fim de cada sprint"
          onMouseLeave={() => setHover(null)}
          onMouseMove={(e) => {
            const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
            const px = ((e.clientX - r.left) / r.width) * W;
            setHover(points.length === 1 ? 0 : Math.max(0, Math.min(points.length - 1, Math.round(((px - left) / plotW) * (points.length - 1)))));
          }}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={left} x2={W - right} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
              <text x={left - 6} y={y(t) + 3} textAnchor="end" className="fill-slate-500 text-[10px]">{t}</text>
            </g>
          ))}
          {LINES.map((l) => (
            <g key={l.key}>
              <polyline points={points.map((p, i) => `${x(i)},${y(p[l.key])}`).join(" ")} fill="none" stroke={l.color} strokeWidth={2} strokeLinejoin="round" />
              {points.map((p, i) => <circle key={i} cx={x(i)} cy={y(p[l.key])} r={hover === i ? 4 : 2.5} fill={l.color} />)}
            </g>
          ))}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={top} y2={top + plotH} stroke="#94a3b8" strokeWidth={1} strokeDasharray="3 3" />}
          {points.map((p, i) => (points.length <= 8 || i === 0 || i === points.length - 1 || i === hover) && (
            <text key={p.id} x={x(i)} y={H - 6} textAnchor={points.length === 1 ? "middle" : i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"} className="fill-slate-500 text-[10px]">{p.id}</text>
          ))}
        </svg>
        {h && hover !== null && (
          <div className="pointer-events-none absolute top-0 rounded-md border border-line bg-ink px-2 py-1 text-xs shadow" style={{ left: `${Math.min(75, (x(hover) / W) * 100)}%` }}>
            <div className="text-slate-400">{h.id}{h.closed_at ? "" : " · em curso"}</div>
            <div className="text-slate-200">Escopo: <b>{h.scope}</b> · concluídos: <b>{h.done}</b></div>
            <div className="text-slate-400">Entregues neste sprint: {h.delivered} · {usd(h.cost_usd)}</div>
          </div>
        )}
      </div>
    </div>
  );
}

/** Sprint by sprint: what this epic (or phase) got from each one. */
export function SprintTable({ points, onPick }: { points: DeliveryPoint[]; onPick?: (id: string) => void }) {
  if (!points.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="text-slate-500">
          <tr>{["Sprint", "Cards nele", "Entregues", "Custo", "Parte do sprint", "Escopo ao fim", "Concluídos ao fim"].map((h) => <th key={h} className="whitespace-nowrap py-1 pr-3">{h}</th>)}</tr>
        </thead>
        <tbody className="text-slate-300">
          {points.map((p) => (
            <tr key={p.id} className="border-t border-line">
              <td className="py-1 pr-3">{onPick ? <button className="hover:text-brand" onClick={() => onPick(p.id)}>{p.id}</button> : p.id}{p.closed_at ? "" : <span className="text-slate-500"> · em curso</span>}</td>
              <td className="pr-3">{p.cards}</td>
              <td className="pr-3">{p.delivered}</td>
              <td className="whitespace-nowrap pr-3">{usd(p.cost_usd)}</td>
              <td className="pr-3" title={`${p.cards} de ${p.sprint_cards} cards do sprint`}>{Math.round(p.share * 100)}%</td>
              <td className="pr-3">{p.scope}</td>
              <td className="pr-3">{p.done}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The detail's sub-tabs, the same strip as a sprint's. */
export function SubTabs<T extends string>({ tabs, tab, setTab, right }: { tabs: [T, string][]; tab: T; setTab: (t: T) => void; right?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-1 border-b border-line text-xs">
      {tabs.map(([k, label]) => (
        <button key={k} onClick={() => setTab(k)} className={`px-3 py-1.5 ${tab === k ? "border-b-2 border-brand text-brand" : "text-slate-400"}`}>{label}</button>
      ))}
      {right && <span className="ml-auto mb-1">{right}</span>}
    </div>
  );
}
