import { useEffect, useState } from "react";
import { api } from "../api";
import type { ProductView } from "../types";
import { Modal } from "./Modal";
import { Icon } from "./Icon";
import SprintsTab from "./SprintsTab";
import EpicsTab from "./EpicsTab";
import PhasesTab from "./PhasesTab";

export type DeliveriesTab = "sprints" | "epics" | "phases";
export interface DeliveriesAt { tab: DeliveriesTab; id?: string | null }

// a panel started before an update serves the new screen with the old answers: say so, never crash
const STALE = "O painel foi atualizado: reinicie-o para abrir esta tela.";

/** Entregas (Founder, 28/10): the three horizons of delivery in one place. Sprints are the
 *  cadence, epics the bets the sprints serve, phases the product's stage and its gate. A
 *  personal product has no phases (ADR-0069), so no Fases tab: its objectives sit in Épicos. */
export default function DeliveriesModal({ slug, at, phases, onClose, onOpenStory, onBrainstorm }: {
  slug: string; at: DeliveriesAt; phases: boolean; onClose: () => void; onOpenStory: (id: string) => void; onBrainstorm?: (text: string, epicId?: string) => void;
}) {
  const [tab, setTab] = useState<DeliveriesTab>(at.tab === "phases" && !phases ? "epics" : at.tab);
  // which item each tab opens on: set by a link from another tab, or from outside
  const [focus, setFocus] = useState<Record<DeliveriesTab, string | null>>({ sprints: null, epics: null, phases: null, [at.tab]: at.id ?? null });
  const [view, setView] = useState<ProductView | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = async () => {
    const v = await api.product(slug);
    if (!v.settings || !v.objectives) throw new Error(STALE);
    return v;
  };
  useEffect(() => {
    if (tab !== "sprints" && !view) load().then(setView).catch((e) => setNote(e instanceof Error ? e.message : String(e)));
  }, [slug, tab]);
  const run = async (fn: () => Promise<string | void>) => {
    setBusy(true); setNote(null);
    try { const n = await fn(); if (n) setNote(n); setView(await load()); } catch (e) { setNote(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };
  const go = (t: DeliveriesTab, id: string | null) => { setFocus((f) => ({ ...f, [t]: id })); setTab(t); };
  const TABS = ([
    ["sprints", "Sprints", "A cadência: o que cada sprint entregou, quanto custou e quanto tempo levou"],
    ["epics", "Épicos", "As apostas que os sprints servem: ordem, andamento, previsão e gasto"],
    ["phases", "Fases", "O estágio do produto: métrica de saída, prazo, orçamento e o portão"],
  ] as [DeliveriesTab, string, string][]).filter(([k]) => phases || k !== "phases");
  return (
    <Modal title={<><Icon name="flag" className="mr-1.5 inline h-4 w-4 align-[-2px]" />Entregas</>} onClose={onClose} className="w-[96vw] max-w-[1400px]">
      <div className="mb-4 flex flex-wrap items-center gap-1 rounded-lg border border-line bg-ink/60 p-1 text-sm w-fit">
        {TABS.map(([k, label, hint]) => (
          <button key={k} title={hint} onClick={() => setTab(k)}
            className={`rounded-md px-4 py-1.5 ${tab === k ? "bg-brand/15 font-semibold text-brand" : "text-slate-400 hover:text-slate-200"}`}>{label}</button>
        ))}
      </div>
      {note && tab !== "sprints" && <p className="mb-3 text-xs text-amber-300">{note}</p>}
      {tab === "sprints" && <SprintsTab key={focus.sprints ?? ""} slug={slug} initial={focus.sprints} onOpenStory={onOpenStory} />}
      {tab !== "sprints" && !view && !note && <p className="text-sm text-slate-400">carregando…</p>}
      {tab === "epics" && view && (
        <EpicsTab key={focus.epics ?? ""} slug={slug} view={view} busy={busy} run={run} initial={focus.epics}
          onOpenStory={onOpenStory} onOpenSprint={(id) => go("sprints", id)} onBrainstorm={onBrainstorm} />
      )}
      {tab === "phases" && phases && view && <PhasesTab key={focus.phases ?? ""} slug={slug} view={view} busy={busy} run={run} initial={focus.phases} onOpenEpic={(id) => go("epics", id)} />}
    </Modal>
  );
}
