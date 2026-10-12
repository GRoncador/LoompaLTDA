import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Icon, type IconName } from "./Icon";

// The three blocks of the panel: one can take the screen while the others fold to their title
// bar (the Kanban down to the footer, Escritório and Caixa de Entrada up to the top or, beside a
// maximized neighbour, into a vertical strip). The grid's tracks change, the CSS animates them.
export type PanelKey = "office" | "inbox" | "kanban";
export type Fold = "row" | "strip" | null;

const KEY = "loompa.panels.max";
const STRIP = 44; // width of a block folded into a vertical strip, in px

function load(): PanelKey | null {
  try {
    const v = localStorage.getItem(KEY);
    return v === "office" || v === "inbox" || v === "kanban" ? v : null;
  } catch { return null; }
}

export function usePanels() {
  const [max, setMax] = useState<PanelKey | null>(load);
  const toggle = (p: PanelKey) => {
    const next = max === p ? null : p;
    setMax(next);
    try { if (next) localStorage.setItem(KEY, next); else localStorage.removeItem(KEY); } catch { /* private window */ }
  };
  const office = useRef<HTMLElement>(null), inbox = useRef<HTMLElement>(null), kanban = useRef<HTMLElement>(null);
  // a folded block keeps exactly its title bar: each bar's height (it wraps on a narrow screen),
  // plus the block's border
  const [heads, setHeads] = useState<Record<PanelKey, number>>({ office: 0, inbox: 0, kanban: 0 });
  useEffect(() => {
    const refs = { office, inbox, kanban };
    const measure = () => setHeads((prev) => {
      const next = { ...prev };
      for (const k of Object.keys(refs) as PanelKey[]) {
        const s = refs[k].current, head = s?.firstElementChild as HTMLElement | null;
        if (s && head) next[k] = head.offsetHeight + (s.offsetHeight - s.clientHeight);
      }
      return (Object.keys(next) as PanelKey[]).some((k) => next[k] !== prev[k]) ? next : prev;
    });
    const ro = new ResizeObserver(measure);
    for (const r of Object.values(refs)) if (r.current?.firstElementChild) ro.observe(r.current.firstElementChild);
    measure();
    return () => ro.disconnect();
  }, []);

  const fold = (p: PanelKey): Fold =>
    !max || max === p ? null : p === "kanban" || max === "kanban" ? "row" : "strip";
  // the same track shapes in every mode (only the fr changes), so the browser can interpolate them
  const col = (p: PanelKey) => `minmax(${STRIP}px, ${fold(p) === "strip" ? 0 : 1}fr)`;
  const top = Math.max(heads.office, heads.inbox);
  const style = {
    "--panel-cols": `${col("office")} ${col("inbox")}`,
    "--panel-rows": `minmax(${top}px, ${max === "kanban" ? 0 : 1}fr) minmax(${heads.kanban}px, ${max && max !== "kanban" ? 0 : 1}fr)`,
  } as CSSProperties;
  return { max, toggle, fold, style, refs: { office, inbox, kanban } };
}

/** The button left of a block's title: maximize it, or bring the split back when it already is. */
export function WindowButton({ on, label, onClick }: { on: boolean; label: string; onClick: () => void }) {
  const t = on ? "Restaurar a divisão da tela" : `Maximizar ${label}`;
  return (
    <button type="button" onClick={onClick} title={t} aria-label={t} aria-pressed={on}
      className="hidden rounded p-1 text-slate-400 transition-colors hover:bg-line hover:text-slate-200 lg:inline-flex">
      <Icon name={on ? "minimize" : "maximize"} className="h-3.5 w-3.5" />
    </button>
  );
}

/** A block folded into a vertical strip beside the maximized one: its title on its side; a click
 * maximizes it in turn. Shown by the CSS only while the block is folded that way. */
export function PanelStrip({ active, icon, title, label, onClick }: { active: boolean; icon: IconName; title: string; label: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} title={`Maximizar ${label}`} aria-label={`Maximizar ${label}`}
      aria-hidden={!active} tabIndex={active ? 0 : -1}
      className="panel-strip absolute inset-0 flex-col items-center gap-3 bg-panel py-2.5 text-slate-400 transition-colors hover:bg-raised hover:text-slate-200">
      <Icon name="maximize" className="h-3.5 w-3.5" />
      <Icon name={icon} className="h-4 w-4" />
      <span className="whitespace-nowrap text-sm font-semibold text-slate-200 [writing-mode:vertical-rl]">{title}</span>
    </button>
  );
}
