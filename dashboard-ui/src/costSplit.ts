// How a cost was paid (ADR-0088, finance/split.py): per call through an API, apart from each flat
// monthly plan, whose calls cost a share of the month's quota and, at that share, of its price.
import type { CostSplit, PlanShare } from "./types";

/** A share of a month's quota, pt-BR: "1,2%", "<0,1%" for a sliver. */
export function pct(fraction: number): string {
  const v = 100 * fraction;
  if (v > 0 && v < 0.1) return "<0,1%";
  return `${v.toFixed(1).replace(".", ",")}%`;
}

const money = (v: number) => `US$ ${v >= 1 || v === 0 ? v.toFixed(2) : v.toFixed(4)}`;

/** The short name on a card: "Go", "Go Plus" (the plan's label without the provider's brand). */
export function shortPlan(p: PlanShare): string {
  const words = p.label.split(" ");
  return words.length > 1 ? words.slice(1).join(" ") : p.label;
}

/** One line per plan: its share of the quota, of the price, and the same calls at API price. */
export function planLine(p: PlanShare): string {
  const price = p.price_usd ? ` (≈ ${money(p.plan_cost_usd)} dos US$ ${p.price_usd.toFixed(0)}/mês)` : "";
  const extra = p.extra_usd ? `; ${money(p.extra_usd)} cobrados além da cota` : "";
  return `${pct(p.quota_fraction)} da cota mensal do ${p.label}${price}, em ${p.calls} consultas; via API custaria ${money(p.list_cost_usd)}${extra}`;
}

/** The whole split as the hover of a cost. */
export function splitTip(s: CostSplit | null | undefined): string {
  if (!s) return "";
  const lines = [`Via API (pago por chamada): ${money(s.api_usd)} em ${s.api_calls} consultas`];
  for (const p of s.plans) lines.push(`Plano ${planLine(p)}`);
  return lines.join("\n");
}
