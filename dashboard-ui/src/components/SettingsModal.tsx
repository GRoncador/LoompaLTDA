import { useEffect, useMemo, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";
import type { HarnessPatch, HarnessSettings, SettingsTab, TrialStatus, AAPick, AARoute, KeySeen, AAHouse, AAProfile, AASuggestion, VisionPick, AvailableDTO, BudgetPeriod, Candidate, ClusterName, DesignGate, FactoryKind, ImagePick, ImageSuggestion, ImagesSettings, VisionSuggestion, ModelMatrix, ModelPick, ModelProposalDTO, ProbeResult, ProviderInfo, RoleTaskInfo, Settings, SettingsPatch, UpstreamSort } from "../types";
import { KindPicker } from "./KindPicker";
import { Modal } from "./Modal";
import { PROVIDER_NAMES, ProviderBadge, ProviderIcon, cleanModelName, cleanModelId } from "./ProviderIcon";
import { Icon, type IconName } from "./Icon";

const input = "w-full rounded-md border border-line bg-ink px-2 py-1 text-sm";
const select = "rounded-md border border-line bg-ink px-2 py-1 text-sm";

export type DirtyChangeFn = (
  isDirty: boolean,
  saveFn: () => Promise<void>,
  discardFn: () => void,
  extra?: { saveEverywhere?: () => Promise<void>; saveLabel?: string }
) => void;

export default function SettingsModal({ slug, onClose, initialTab = "providers" }: { slug: string; onClose: () => void; initialTab?: SettingsTab }) {
  const [s, setS] = useState<Settings | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [tab, setTab] = useState<SettingsTab>(initialTab);
  const [panelDirty, setPanelDirty] = useState(false);
  const [panelSave, setPanelSave] = useState<(() => Promise<void>) | null>(null);
  const [panelDiscard, setPanelDiscard] = useState<(() => void) | null>(null);
  const [panelSaveEverywhere, setPanelSaveEverywhere] = useState<(() => Promise<void>) | null>(null);
  const [panelSaveLabel, setPanelSaveLabel] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  const load = () => api.settings(slug).then(setS).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, [slug]);

  const save = async (patch: SettingsPatch) => {
    setErr(null);
    try {
      const r = await api.updateSettings(slug, patch);
      setS(r.settings);
      setNotes(r.changes);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (e) {
      setErr(String(e));
      throw e;
    }
  };

  const onDirtyChange: DirtyChangeFn = (isDirty, saveFn, discardFn, extra) => {
    setPanelDirty(isDirty);
    setPanelSave(() => saveFn);
    setPanelDiscard(() => discardFn);
    setPanelSaveEverywhere(extra?.saveEverywhere ? () => extra.saveEverywhere! : null);
    setPanelSaveLabel(extra?.saveLabel ?? null);
  };

  const switchTab = (t: SettingsTab) => {
    setTab(t);
    setPanelDirty(false);
    setPanelSave(null);
    setPanelDiscard(null);
    setPanelSaveEverywhere(null);
    setPanelSaveLabel(null);
    setErr(null);
  };

  return (
    <Modal
      title={<><Icon name="settings" className="mr-1.5 inline h-4 w-4 align-[-2px]" />Configurações da fábrica</>}
      onClose={onClose}
      className="w-[96vw] max-w-[1600px]"
      footer={
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2">
            {saving ? (
              <span className="flex items-center gap-1.5 text-amber-300 font-medium">
                <Icon name="refresh" className="h-3.5 w-3.5 animate-spin" /> Salvando alterações…
              </span>
            ) : err ? (
              <span className="flex items-center gap-1.5 text-rose-300 font-medium">
                <Icon name="x" className="h-3.5 w-3.5 text-rose-400" /> {err}
              </span>
            ) : saveSuccess ? (
              <span className="flex items-center gap-1.5 text-emerald-300 font-medium">
                <Icon name="check" className="h-3.5 w-3.5 text-emerald-400" /> Alterações salvas com sucesso!
              </span>
            ) : panelDirty ? (
              <span className="flex items-center gap-1.5 text-amber-300 font-medium">
                <span className="h-2 w-2 rounded-full bg-amber-400 animate-pulse" /> Alterações não salvas
              </span>
            ) : (
              <span className="text-slate-500">Configurações salvas</span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {panelDirty && panelDiscard && (
              <button
                type="button"
                className="rounded border border-line bg-raised px-3 py-1.5 text-xs text-slate-300 hover:bg-raised-hover hover:text-white transition-colors"
                onClick={() => {
                  panelDiscard();
                  setErr(null);
                  setSaveSuccess(false);
                }}
              >
                Descartar alterações
              </button>
            )}
            {panelSaveEverywhere && (
              <button
                type="button"
                className="rounded border border-line bg-raised px-3 py-1.5 text-xs text-slate-300 hover:bg-raised-hover hover:text-white transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                disabled={saving}
                onClick={async () => {
                  setSaving(true);
                  setErr(null);
                  try {
                    await panelSaveEverywhere();
                  } catch (e) {
                    setErr(String(e));
                  } finally {
                    setSaving(false);
                  }
                }}
              >
                Salvar em todas as fábricas
              </button>
            )}
            <button
              type="button"
              className={`rounded px-4 py-1.5 text-xs font-semibold transition-all ${
                panelDirty
                  ? "bg-amber-500 hover:bg-amber-400 text-black shadow-lg shadow-amber-500/25 cursor-pointer font-bold"
                  : "bg-slate-800 text-slate-500 cursor-not-allowed opacity-50"
              }`}
              disabled={!panelDirty || saving}
              onClick={async () => {
                if (!panelSave) return;
                setSaving(true);
                setErr(null);
                setSaveSuccess(false);
                try {
                  await panelSave();
                  setSaveSuccess(true);
                  setTimeout(() => setSaveSuccess(false), 3000);
                } catch (e) {
                  setErr(String(e));
                } finally {
                  setSaving(false);
                }
              }}
            >
              {saving ? "Salvando…" : (panelSaveLabel ?? "Salvar alterações")}
            </button>
          </div>
        </div>
      }
    >
      {!s ? <p className="text-sm text-slate-400">{err ?? "carregando…"}</p> : (
        <div className="space-y-4 pr-1 text-sm">
          <div className="flex gap-2 border-b border-line pb-2">
            {(["factory", "providers", "models", "harness", "budget", "benchmark"] as const).map((t) => (
              <button key={t} className={tab === t ? "btn-primary" : "btn-ghost"} onClick={() => switchTab(t)}>
                {t === "factory" ? "Fábrica" : t === "providers" ? "Provedores e chaves" : t === "models" ? "Modelos e papéis" : t === "harness" ? "Modo harness" : t === "budget" ? "Orçamento" : "Benchmark de modelos"}
              </button>
            ))}
          </div>
          {err && <p className="text-xs text-red-300">{err}</p>}
          {notes.length > 0 && <p className="flex items-center gap-1 text-xs text-emerald-300"><Icon name="check" className="h-3.5 w-3.5" />{notes.join(" · ")}</p>}
          {tab === "factory" && <FactoryPanel s={s} onSave={save} onDirtyChange={onDirtyChange} />}
          {tab === "providers" && <ProvidersPanel slug={slug} s={s} onSave={save} onDirtyChange={onDirtyChange} />}
          {tab === "models" && <ModelsPanel slug={slug} s={s} onSave={save} onReload={load} onDirtyChange={onDirtyChange} />}
          {tab === "harness" && s.harness && <HarnessPanel slug={slug} h={s.harness} onSave={save} onDirtyChange={onDirtyChange} />}
          {tab === "budget" && <BudgetPanel s={s} onSave={save} onDirtyChange={onDirtyChange} />}
          {tab === "benchmark" && <BenchmarkPanel slug={slug} s={s} onSave={save} onDirtyChange={onDirtyChange} />}
          <p className="text-[11px] text-slate-500">
            Chaves ficam só em <code>{s.secrets_files.hub}</code> (todas as fábricas) ou <code>{s.secrets_files.factory}</code> (esta fábrica). Nunca entram no config.yaml, no git ou em logs. Mudanças valem na próxima chamada, sem reiniciar.
          </p>
        </div>
      )}
    </Modal>
  );
}

// ------------------------------------------------------------------- the factory itself

const GATE_OPTIONS: { key: DesignGate; title: string; note: string }[] = [
  { key: "auto", title: "Conforme o tipo", note: "Completo num produto comercial, leve num pessoal." },
  { key: "full", title: "Completo", note: "Todas as telas da história, com os estados que a spec pede; a primeira tela de uma área nova vem em duas alternativas." },
  { key: "light", title: "Leve", note: "Uma tela por história, só o estado principal." },
  { key: "off", title: "Desligado", note: "Sem telas antes do código." },
];

function FactoryPanel({ s, onSave, onDirtyChange }: { s: Settings; onSave: (p: SettingsPatch) => Promise<void>; onDirtyChange?: DirtyChangeFn }) {
  const [kind, setKind] = useState<FactoryKind>(s.factory?.kind ?? "personal");
  const [gate, setGate] = useState<DesignGate>(s.design?.gate ?? "auto");
  const [visionBlocks, setVisionBlocks] = useState(Boolean(s.design?.vision_blocks));
  const [figma, setFigma] = useState("");
  const [logo, setLogo] = useState<ImagesSettings["logo"]>(s.design?.images?.logo ?? "auto");

  const dirty = kind !== (s.factory?.kind ?? "personal") ||
    gate !== (s.design?.gate ?? "auto") ||
    visionBlocks !== Boolean(s.design?.vision_blocks) ||
    logo !== (s.design?.images?.logo ?? "auto") ||
    Boolean(figma.trim());

  const save = async () => {
    const patch: SettingsPatch = {
      factory_kind: kind,
      design_gate: gate,
      vision_blocks: visionBlocks,
      images: { ...s.design?.images, logo },
    };
    if (figma.trim()) patch.figma_key = figma.trim();
    await onSave(patch);
    setFigma("");
  };

  const discard = () => {
    setKind(s.factory?.kind ?? "personal");
    setLogo(s.design?.images?.logo ?? "auto");
    setGate(s.design?.gate ?? "auto");
    setVisionBlocks(Boolean(s.design?.vision_blocks));
    setFigma("");
  };

  useEffect(() => {
    onDirtyChange?.(dirty, save, discard);
  }, [dirty, kind, gate, visionBlocks, logo, figma]);

  useEffect(() => {
    discard();
  }, [s]);
  return (
    <div className="max-w-3xl space-y-4">
      <KindPicker value={kind} onChange={setKind} />
      <p className="text-[11px] text-slate-500">Trocar o tipo não mexe no que já foi feito: vale para as próximas reuniões, telas e fases.</p>
      <fieldset className="space-y-1">
        <legend className="mb-1">Telas antes do código</legend>
        {GATE_OPTIONS.map((o) => (
          <label key={o.key} className={`flex cursor-pointer gap-2 rounded-md border p-2 text-xs transition-colors ${gate === o.key ? "border-brand/60 bg-brand/10" : "border-line/60 bg-raised hover:border-line hover:bg-raised-hover"}`}>
            <input type="radio" name="design_gate" className="mt-0.5" checked={gate === o.key} onChange={() => setGate(o.key)} />
            <span><span className="font-medium text-slate-200">{o.title}</span><span className="mt-0.5 block text-slate-400">{o.note}</span></span>
          </label>
        ))}
      </fieldset>
      <label className="block text-xs text-slate-400">Logo na base visual
        <select className={`${select} mt-1 w-full`} value={logo} onChange={(e) => setLogo(e.target.value as ImagesSettings["logo"])}>
          <option value="auto">conforme o tipo (só no produto comercial)</option>
          <option value="on">sempre</option>
          <option value="off">nunca</option>
        </select>
        <span className="mt-0.5 block text-[11px] text-slate-500">Os modelos que desenham ficam no cluster Imagem, em Modelos e papéis.</span>
      </label>
      <label className="flex cursor-pointer items-start gap-2 text-xs text-slate-400">
        <input type="checkbox" className="mt-0.5" checked={visionBlocks} onChange={(e) => setVisionBlocks(e.target.checked)} />
        <span>Desvio de tela visto pelo modelo de visão reprova a história
          <span className="mt-0.5 block text-[11px] text-slate-500">Desligado: o desvio vira observação para você na entrega, sem mandar o trabalho de volta. Ligue quando confiar no modelo. Os modelos que leem imagem ficam no cluster Imagem, em Modelos e papéis ({(s.design?.vision ?? []).length ? `${s.design?.vision?.length} configurado(s)` : "nenhum configurado: a fábrica está sem visão"}).</span>
        </span>
      </label>
      <label className="block text-xs text-slate-400">
        Token pessoal do Figma ({s.design?.figma_key?.configured ? "configurado" : "não configurado"})
        <input type="password" className={`${input} mt-1`} value={figma} onChange={(e) => setFigma(e.target.value)} placeholder="só leitura: baixar a imagem de um quadro a partir do link" />
      </label>
      <div className="text-right">
        <button className="btn-primary" onClick={() => onSave({ factory_kind: kind, design_gate: gate, vision_blocks: visionBlocks, images: { logo }, ...(figma ? { figma_key: figma } : {}) }).then(() => setFigma(""))}>Salvar</button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------- the Image cluster (15.13)

/** The Image cluster's two slots. Image models are rated in their own arena and billed per
 * picture, so they never share a list with the text models: the cluster stands beside the general
 * one and beside the three split ones alike. */
const IMAGE_SLOTS = [
  { key: "final", label: "Final", sublabel: "A peça aprovada", rankedBy: "melhor ELO até o teto por imagem", badgeColor: "text-amber-300 border-amber-800/60 bg-amber-950/40" },
  { key: "draft", label: "Rascunho", sublabel: "Explorar barato", rankedBy: "ELO por dólar", badgeColor: "text-cyan-300 border-cyan-800/60 bg-cyan-950/40" },
] as const;
type ImageSlot = (typeof IMAGE_SLOTS)[number]["key"];
const MAX_MODELS_PER_SLOT = 4;

function ImageClusterCard({ slug, slots, setSlots, ceiling, setCeiling, vision, setVision, defaultRoute, makerOf, tools }: {
  tools: VisionTools;
  defaultRoute: "auto" | "openrouter";
  makerOf: (model: string) => Maker | undefined;
  slug: string;
  slots: Record<ImageSlot, string[]>;
  setSlots: (s: Record<ImageSlot, string[]>) => void;
  ceiling: number;
  setCeiling: (v: number) => void;
  vision: Candidate[];
  setVision: (v: Candidate[]) => void;
}) {
  const [sug, setSug] = useState<ImageSuggestion | null>(null);
  const [open, setOpen] = useState<ImageSlot | null>(null);
  useEffect(() => { api.imageSuggest(slug).then(setSug).catch(() => {}); }, [slug]);
  const known = useMemo(() => {
    const m: Record<string, ImagePick> = {};
    for (const p of [...(sug?.draft ?? []), ...(sug?.final ?? [])]) m[p.id] = p;
    return m;
  }, [sug]);
  const write = (slot: ImageSlot, list: string[]) => setSlots({ ...slots, [slot]: list.slice(0, MAX_MODELS_PER_SLOT) });
  const move = (slot: ImageSlot, i: number, d: number) => {
    const list = [...slots[slot]]; const j = i + d;
    if (j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]]; write(slot, list);
  };
  const add = (slot: ImageSlot, id: string, first = false) => {
    const clean = id.trim(); if (!clean) return;
    const rest = slots[slot].filter((m) => m !== clean);
    write(slot, first ? [clean, ...rest] : [...rest, clean]);
  };
  const slotLabel = IMAGE_SLOTS.find((x) => x.key === open);
  return (
    <div className="space-y-2.5 rounded-lg border border-line/60 bg-raised p-2.5 text-xs">
      <div className="space-y-1 border-b border-line/40 pb-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-100">
          <Icon name="image" className="h-3.5 w-3.5 text-slate-300" />Imagem
        </div>
        <div className="text-[10px] text-slate-400">Loompas: Designer, UX, Inspector</div>
        <div className="flex flex-wrap items-center gap-1 pt-0.5 text-[10px]">
          <Tip text="Modelos de imagem são cobrados por imagem e ranqueados pelo ELO da arena de imagens da Artificial Analysis; os de leitura, pela bancada de visão da fábrica."><span className="font-sans text-slate-500">Nota:</span></Tip>
          <span className="rounded border border-line px-1 font-mono text-[9px] text-slate-300">ELO arena de imagens</span>
          <span className="rounded border border-line px-1 font-mono text-[9px] text-slate-300">bancada de visão</span>
        </div>
      </div>
      {IMAGE_SLOTS.map((slot) => {
        const list = slots[slot.key];
        return (
          <SlotBox key={slot.key} label={slot.label} sublabel={slot.sublabel} badge={slot.badgeColor} count={list.length}
            onSuggest={() => setOpen(slot.key)} onAdd={() => setOpen(slot.key)}
            empty="Nenhum modelo: o Designer fica sem desenhar.">
            {list.map((id, i) => {
              const info = known[id];
              const over = slot.key === "final" && !!info && info.price > ceiling;
              return (
                <SlotRow key={id} index={i} name={info?.name ?? id} title={id} onOpen={() => setOpen(slot.key)}
                  first={i === 0} last={i === list.length - 1}
                  onUp={() => move(slot.key, i, -1)} onDown={() => move(slot.key, i, 1)} onRemove={() => write(slot.key, list.filter((m) => m !== id))}>
                  {info && (
                    <>
                      <MetricBadge strong={slot.key === "final"} tip="Nota na arena de geração de imagens (ELO)">ELO {Math.round(info.elo)}</MetricBadge>
                      <MetricBadge strong={slot.key === "draft"} value tip="ELO por dólar de uma imagem">{info.price > 0 ? `${Math.round(info.elo / info.price)} ELO/$` : "grátis"}</MetricBadge>
                      <span className="font-mono text-slate-300">US$ {info.price.toFixed(3)}/imagem</span>
                      {over && <OverCeiling text={`Acima do teto da vaga final: US$ ${ceiling.toFixed(2)} por imagem`} />}
                    </>
                  )}
                </SlotRow>
              );
            })}
          </SlotBox>
        );
      })}
      <VisionSlot slug={slug} vision={vision} setVision={setVision} defaultRoute={defaultRoute} makerOf={makerOf} tools={tools} />
      <label className="flex items-center gap-2 text-[10px] text-slate-400">
        Teto por imagem na vaga final (US$)
        <input type="number" min={0} step={0.01} className="w-20 rounded border border-line bg-ink px-1 py-0 text-[11px] text-slate-200" value={ceiling} onChange={(e) => setCeiling(Number(e.target.value))} />
      </label>
      {open && slotLabel && (
        <SlotPopup title={`Imagem · ${slotLabel.label}`} note={`Ordenados por ${slotLabel.rankedBy}${open === "final" ? ` (teto US$ ${ceiling.toFixed(2)} por imagem)` : ""}.`}
          warn={sug?.note} isImage onClose={() => setOpen(null)}
          onAddId={(id) => { add(open, id); setOpen(null); }} placeholder="id na OpenRouter ou OpenAI, ex.: black-forest-labs/… ou openai:dall-e-3">
          <ImagePicksTable picks={(sug?.[open] ?? []).slice(0, 10)} sortBy={open === "final" ? "elo" : "value"} onUse={(_p, r) => { add(open, r.model, true); setOpen(null); }} />
        </SlotPopup>
      )}
    </div>
  );
}

/** ADR-0066: the trial slot per cluster — a promising model whose cost here is still an estimate gets the
 *  tier-2 calls of 1 story in 5, ahead of the slot's models, until its budget is spent. */
function TrialCard({ slug, cluster, clusterLabel }: { slug: string; cluster?: string; clusterLabel?: string }) {
  const [t, setT] = useState<TrialStatus | null>(null);
  const [every, setEvery] = useState(10);
  const [budget, setBudget] = useState(1);
  const [err, setErr] = useState<string | null>(null);
  const load = () => api.modelsTrial(slug, cluster).then((x) => {
    setT(x);
    setEvery(x.every ?? 10);
    setBudget(x.budget_usd ?? 1);
  }).catch(() => {});
  useEffect(() => { load(); }, [slug, cluster]);
  const act = async (f: () => Promise<TrialStatus>) => {
    setErr(null);
    try {
      const x = await f();
      setT(x);
      setEvery(x.every ?? 10);
      setBudget(x.budget_usd ?? 1);
    } catch (e) { setErr(String(e)); }
  };
  if (!t) return null;
  const c = t.candidate;
  const changed = t.running && (every !== t.every || budget !== t.budget_usd);
  const titleLabel = clusterLabel ? `Vaga de teste (${clusterLabel})` : "Vaga de teste";
  return (
    <div className="space-y-1.5 rounded-lg border border-line/60 bg-raised p-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-slate-100">
          <Icon name="flask" className="h-3.5 w-3.5 text-slate-300" />{titleLabel}
          <Tip text="Um modelo promissor cujo custo aqui ainda é só estimativa recebe as chamadas do tier 2 de 1 a cada 5 histórias não complexas, à frente dos modelos da vaga (que ficam como reserva), até o limite de gasto ou até o custo dele estar medido."><span className="text-[10px] font-normal text-slate-500">ⓘ</span></Tip>
        </div>
        {t.running && <span className="rounded border border-emerald-800/60 bg-emerald-950/40 px-1.5 text-[10px] text-emerald-300">em andamento</span>}
      </div>
      {t.running ? (
        <>
          <div className="text-slate-300">
            <span className="font-mono text-cyan-300">{t.name || t.model}</span> no tier 2 de {t.cluster_label || clusterLabel}
            {t.reasoning_effort ? `, esforço ${t.reasoning_effort}` : ""} · desde {t.started_at ? new Date(t.started_at).toLocaleDateString("pt-BR") : "—"}
          </div>
          <div className="text-slate-400">Gasto: US$ {(t.spent_usd ?? 0).toFixed(2)} de US$ {(t.budget_usd ?? 0).toFixed(2)}</div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-[10px] text-slate-400">1 a cada (histórias)
              <input type="number" min={2} step={1} className="mt-0.5 block w-20 rounded border border-line bg-ink px-1 py-0 text-[11px] text-slate-200" value={every} onChange={(e) => setEvery(Number(e.target.value))} />
            </label>
            <label className="text-[10px] text-slate-400">Limite de gasto (US$)
              <input type="number" min={0.1} step={0.5} className="mt-0.5 block w-24 rounded border border-line bg-ink px-1 py-0 text-[11px] text-slate-200" value={budget} onChange={(e) => setBudget(Number(e.target.value))} />
            </label>
            <button className="btn-primary text-xs" disabled={!changed} onClick={() => act(() => api.setModelsTrial(slug, { cluster, every, budget_usd: budget }))}>Salvar</button>
            <button className="btn-ghost text-xs text-rose-300" onClick={() => act(() => api.stopModelsTrial(slug, cluster))}>Encerrar teste</button>
          </div>
        </>
      ) : c ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-slate-300">
          <span>
            Nenhum teste em andamento. Candidato: <span className="font-mono text-cyan-300">{c.name}</span> no tier 2 de {c.cluster_label || clusterLabel} — nota {c.score.toFixed(0)},
            custo estimado US$ {c.task_usd.toFixed(4)} por {c.unit} ({c.task_low.toFixed(4)}–{c.task_high.toFixed(4)}), 1 a cada {t.every ?? 10} histórias, até US$ {(t.budget_usd ?? 1).toFixed(2)}.
          </span>
          <button className="btn-primary text-xs" onClick={() => act(() => api.setModelsTrial(slug, { cluster, start: true }))}>Testar</button>
        </div>
      ) : (
        <p className="text-slate-400">Nenhum teste em andamento e nenhum modelo do tier 2 com custo ainda incerto vale um teste agora.</p>
      )}
      {err && <p className="text-[11px] text-red-300">{err}</p>}
    </div>
  );
}

/** One slot of a cluster card (tier, image slot or reading slot): the same frame everywhere. */
/** One model of a slot, the same in every cluster's tier and in Wonka's list (ADR-0075): the
 *  provider, the model (OpenRouter's catalogue, or the provider's own id), test, order, effort,
 *  route, and what the factory knows of it. */
export function CandidateRow({ c, i, last, providers, provider, info, cluster, mode, overCeiling, ceilingTip, probe,
  availList, maker, defaultRoute, onChange, onPick, onTest, onMove, onRemove }: {
  c: Candidate; i: number; last: boolean; providers: ProviderInfo[]; provider?: ProviderInfo; info?: ModelPick;
  cluster: ClusterName; mode: "score" | "value"; overCeiling: boolean; ceilingTip: string; probe?: ProbeResult | "…";
  availList: boolean; maker?: ProviderInfo; defaultRoute: "auto" | "openrouter";
  onChange: (patch: Partial<Candidate>) => void; onPick: () => void; onTest: () => void; onMove: (d: number) => void; onRemove: () => void;
}) {
  return (
    <div className="space-y-1 rounded border border-line/60 bg-panel p-1.5">
      <div className="flex min-w-0 items-center gap-1.5">
        <span className="w-3 flex-shrink-0 font-mono text-[10px] text-slate-500">{i + 1}</span>
        <ProviderSelect
          value={c.provider}
          providers={providers}
          onChange={(name) => onChange({ provider: name, model: "" })}
        />
        <button
          type="button"
          className="flex min-w-0 flex-1 items-center justify-between rounded border border-line bg-ink px-1.5 py-0.5 text-left text-[11px] text-slate-200 transition-colors hover:border-brand/70"
          onClick={() => onPick()}
          title={info ? info.name : c.model || "Escolher um modelo"}
        >
          <span className="truncate font-mono font-medium text-cyan-300">
            {c.model
              ? info?.name ? cleanModelName(info.name) : cleanModelId(c.model)
              : <span className="italic text-slate-500">Escolher modelo…</span>}
          </span>
          <span className="ml-1 flex-shrink-0 text-[9px] text-slate-400">▾</span>
        </button>
        <div className="flex flex-shrink-0 items-center gap-0.5">
          <button type="button" className="btn-ghost px-1 py-0 text-[10px]" title="Testar conexão com este modelo"
            disabled={!c.model || probe === "…"} onClick={() => onTest()}>
            {probe === "…" ? <Icon name="refresh" className="h-3 w-3" /> : <Icon name="play" className="h-3 w-3" />}
          </button>
          <button type="button" className="btn-ghost px-1 py-0 text-[10px] disabled:opacity-30" disabled={i === 0}
            title="Subir (prioridade maior)" onClick={() => onMove(-1)}>↑</button>
          <button type="button" className="btn-ghost px-1 py-0 text-[10px] disabled:opacity-30" disabled={last}
            title="Descer (usado como reserva)" onClick={() => onMove(1)}>↓</button>
          <button type="button" className="btn-ghost px-1 py-0 text-[10px] text-rose-400 hover:text-rose-200"
            title="Remover" onClick={() => onRemove()}><Icon name="x" className="h-3 w-3" /></button>
        </div>
      </div>

      <div className="ml-4 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
        <span>esforço</span>
        <select
          className="rounded border border-line bg-ink px-1 py-0 text-[10px] text-slate-200"
          value={c.effort_mode === "fixed" ? `fixed:${c.reasoning_effort ?? ""}` : "auto"}
          title="Automático: cada tarefa escolhe o esforço (tarefas leves pensam menos). Fixo: toda chamada vai no esforço da vaga, o mesmo em que a nota do modelo foi medida."
          onChange={(e) => {
            const v = e.target.value;
            onChange(v === "auto"
              ? { effort_mode: "auto", reasoning_effort: "" }
              : { effort_mode: "fixed", reasoning_effort: v.slice(6) });
          }}
        >
          <option value="auto">automático (por tarefa)</option>
          {["", "none", "minimal", "low", "medium", "high", "max"].map((e) => (
            <option key={e} value={`fixed:${e}`}>fixo: {e === "" ? "padrão do provedor" : e === "none" ? "sem raciocínio" : e}</option>
          ))}
        </select>
      </div>

      {c.provider !== "openrouter" && provider?.models_url && (
        <a className="ml-4 block text-[10px] text-slate-500 hover:text-brand hover:underline" href={provider.models_url} target="_blank" rel="noreferrer">
          modelos disponíveis em {provider.label} ↗
        </a>
      )}

      {info && (
        <div className="ml-4 flex flex-wrap items-center gap-1.5 text-[10px]">
          <ClusterScore cluster={cluster} m={info} mode={mode} />
          {info.ranked && info.task?.[cluster]?.task_usd != null ? (
            <RankedCost m={info} cluster={cluster} />
          ) : (
            <span className={`font-mono ${info.price === 0 ? "font-semibold text-emerald-400" : "text-slate-300"}`}>
              {priceLabel(info.price)}
            </span>
          )}
          {info.house && info.house.tasks > 0 && (
            <span
              className={`rounded border px-1 ${info.house.flagged ? "border-amber-700/60 bg-amber-950/40 text-amber-300" : "border-line text-slate-300"}`}
              title={info.house.flagged ? "Medido nesta fábrica: termina bem menos etapas que o melhor modelo deste papel. Cada etapa que não termina é refeita num modelo mais caro ou vira pergunta a você." : info.house.enough ? "Medido nesta fábrica; pesa na sugestão" : "Medido nesta fábrica; amostra pequena, ainda não pesa na sugestão"}
            >
              {info.house.flagged ? "⚠ rende pouco aqui: " : "na casa: "}
              {Math.round((info.house.done_rate ?? 0) * 100)}% de {steps(info.house.tasks)} tarefas
            </span>
          )}
          {info.alias && (
            <span className="rounded border border-violet-700/60 bg-violet-950/50 px-1 text-violet-300" title="Apelido: troca de modelo sozinho quando o fabricante lança uma versão nova">
              apelido
            </span>
          )}
          {overCeiling && (
            <span className="rounded border border-amber-800 bg-amber-950/80 px-1 font-semibold text-amber-300"
              title={ceilingTip}>
              acima do teto
            </span>
          )}
        </div>
      )}

      {probe && probe !== "…" && (
        <div className={`ml-4 text-[10px] ${probe.ok ? "text-emerald-300" : "text-red-300"}`}>
          <Icon name={probe.ok ? "check" : "x"} className="mr-1 inline h-3 w-3 align-[-1px]" />{probe.detail}{probe.latency_ms ? ` · ${probe.latency_ms} ms` : ""}
        </div>
      )}
    </div>
  );
}

function SlotBox({ label, sublabel, badge, count, onSuggest, onAdd, empty, children }: {
  label: string; sublabel: string; badge: string; count: number;
  onSuggest?: () => void; onAdd?: () => void; empty: ReactNode; children: ReactNode;
}) {
  return (
    <div className="space-y-1.5 rounded-md border border-line/60 bg-raised-hover p-2">
      <div className="flex items-center justify-between">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className={`rounded border px-1.5 text-[10px] font-semibold ${badge}`}>{label}</span>
          <span className="truncate text-[10px] text-slate-400">{sublabel}</span>
        </div>
        <div className="flex items-center gap-1.5">
          {onSuggest && (
            <button type="button" className="btn-ghost px-1 py-0 text-[11px]" title="Sugestões para esta vaga" onClick={onSuggest}><Icon name="lightbulb" className="h-3.5 w-3.5" /></button>
          )}
          <span className="font-mono text-[9px] text-slate-500">{count}/{MAX_MODELS_PER_SLOT}</span>
          {onAdd && count < MAX_MODELS_PER_SLOT && (
            <button type="button" className="btn-ghost px-1 py-0 text-[10px] text-brand hover:text-white" onClick={onAdd}>+ modelo</button>
          )}
        </div>
      </div>
      {count === 0 ? <div className="py-1 text-center text-[10px] italic text-slate-500">{empty}</div> : <div className="space-y-1.5">{children}</div>}
    </div>
  );
}

/** One model in a slot: number, the OpenRouter mark, the name (opens the suggestions), the moves;
 *  its numbers below, as badges, like the text clusters' rows. */
type Maker = { label: string; key: { configured: boolean } };

/** The effort and route of one slot, the same in every cluster (founder, 28/10: the reading slot
 *  gets what the text clusters have). The route shows only where the maker's key is set. */
export function SlotControls({ c, defaultRoute, maker, onChange }: {
  c: Candidate; defaultRoute: "auto" | "openrouter"; maker?: Maker; onChange: (patch: Partial<Candidate>) => void;
}) {
  const route = c.route || "";
  const effective = route || defaultRoute;
  return (
    <>
      <span>esforço</span>
      <select className="rounded border border-line bg-ink px-1 py-0 text-[10px] text-slate-200"
        value={c.effort_mode === "fixed" ? `fixed:${c.reasoning_effort ?? ""}` : "auto"}
        title="Automático: cada tarefa escolhe o esforço. Fixo: toda chamada vai no esforço da vaga."
        onChange={(e) => { const v = e.target.value; onChange(v === "auto" ? { effort_mode: "auto", reasoning_effort: "" } : { effort_mode: "fixed", reasoning_effort: v.slice(6) }); }}>
        <option value="auto">automático (por tarefa)</option>
        {["", "none", "minimal", "low", "medium", "high", "max"].map((e) => (
          <option key={e} value={`fixed:${e}`}>fixo: {e === "" ? "padrão do provedor" : e === "none" ? "sem raciocínio" : e}</option>
        ))}
      </select>
      {c.provider === "openrouter" && maker && (maker.key.configured || effective === "direct") && (
        <>
          <span>rota</span>
          <select className="rounded border border-line bg-ink px-1 py-0 text-[10px] text-slate-200" value={route} title="Por onde esta vaga chama o modelo"
            onChange={(e) => onChange({ route: e.target.value as Candidate["route"] })}>
            <option value="">Padrão da fábrica ({defaultRoute === "auto" ? "automático" : "só OpenRouter"})</option>
            <option value="auto">Automático ({maker.label} primeiro)</option>
            <option value="openrouter">Só OpenRouter</option>
            <option value="direct">Só {maker.label}</option>
          </select>
          {!maker.key.configured && effective === "direct" && <span className="text-amber-300">sem a chave da {maker.label}: esta vaga será pulada</span>}
        </>
      )}
    </>
  );
}

function SlotRow({ index, name, title, first, last, onOpen, onUp, onDown, onRemove, children }: {
  index: number; name: string; title: string; first: boolean; last: boolean;
  onOpen: () => void; onUp: () => void; onDown: () => void; onRemove: () => void; children?: ReactNode;
}) {
  return (
    <div className="space-y-1 rounded border border-line/60 bg-panel p-1.5">
      <div className="flex min-w-0 items-center gap-1.5">
        <span className="w-3 flex-shrink-0 font-mono text-[10px] text-slate-500">{index + 1}</span>
        <span className="flex-shrink-0 rounded border border-line bg-ink px-1 py-0.5"><ProviderBadge provider="openrouter" nameless className="h-3.5 w-3.5" /></span>
        <button type="button" title={title} onClick={onOpen}
          className="flex min-w-0 flex-1 items-center justify-between rounded border border-line bg-ink px-1.5 py-0.5 text-left text-[11px] text-slate-200 transition-colors hover:border-brand/70">
          <span className="truncate font-mono font-medium text-cyan-300">{name}</span>
          <span className="ml-1 flex-shrink-0 text-[9px] text-slate-400">▾</span>
        </button>
        <div className="flex flex-shrink-0 items-center gap-0.5">
          <button type="button" className="btn-ghost px-1 py-0 text-[10px] disabled:opacity-30" disabled={first} title="Subir (prioridade maior)" onClick={onUp}>↑</button>
          <button type="button" className="btn-ghost px-1 py-0 text-[10px] disabled:opacity-30" disabled={last} title="Descer (usado como reserva)" onClick={onDown}>↓</button>
          <button type="button" className="btn-ghost px-1 py-0 text-[10px] text-rose-400 hover:text-rose-200" title="Remover" onClick={onRemove}><Icon name="x" className="h-3 w-3" /></button>
        </div>
      </div>
      {children && <div className="ml-4 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">{children}</div>}
    </div>
  );
}

/** A slot's number, in the box the text clusters use: amber for the score that orders the slot,
 *  cyan for points per dollar. */
function MetricBadge({ children, tip, value, strong }: { children: ReactNode; tip: string; value?: boolean; strong?: boolean }) {
  return (
    <Tip text={tip + (strong ? " (ordena esta vaga)" : "")}>
      <span className={`rounded border px-1.5 py-0.5 font-mono text-[11px] font-semibold ${value ? "border-cyan-800/60 bg-cyan-950/70 text-cyan-300" : "border-amber-800/60 bg-amber-950/60 text-amber-300"} ${strong ? "" : "opacity-70"}`}>{children}</span>
    </Tip>
  );
}

function OverCeiling({ text }: { text: string }) {
  return <span className="rounded border border-amber-800 bg-amber-950/80 px-1 font-semibold text-amber-300" title={text}>acima do teto</span>;
}

/** The suggestions of a slot, in the same window as the text clusters' lightbulb; a model the list
 *  does not have goes in by its OpenRouter id. */
function SlotPopup({ title, note, warn, onClose, onAddId, placeholder, isImage, children }: {
  title: string; note: string; warn?: string | null; onClose: () => void; onAddId: (id: string) => void; placeholder: string; isImage?: boolean; children: ReactNode;
}) {
  const [id, setId] = useState("");
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="w-full max-w-4xl space-y-2 rounded-lg border border-line bg-panel p-3 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-1.5 font-semibold text-slate-100"><Icon name="lightbulb" className="h-3.5 w-3.5" /> {title}</div>
          <button className="btn-ghost px-2 py-0 text-xs" onClick={onClose}><Icon name="x" className="h-3 w-3" /></button>
        </div>
        <p className="text-[11px] text-slate-400">{note} A escolha é sua; “usar” põe o modelo como 1º desta vaga.</p>
        {warn && <p className="text-[11px] text-amber-300">{warn}</p>}
        {isImage && (
          <div className="rounded border border-line/50 bg-raised/80 p-2 text-[11px] text-slate-300 space-y-1">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-200">Provedores diretos suportados para imagem:</span>
              <span className="text-[10px] text-slate-400">OpenCode Go não possui modelos de geração de imagem</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <span className="text-[10px] text-slate-400">OpenAI direta:</span>
              <button
                type="button"
                className="rounded border border-line bg-panel px-2 py-0.5 font-mono text-[10px] text-amber-300 hover:bg-line"
                onClick={() => onAddId("openai:dall-e-3")}
              >
                + openai:dall-e-3
              </button>
              <button
                type="button"
                className="rounded border border-line bg-panel px-2 py-0.5 font-mono text-[10px] text-amber-300 hover:bg-line"
                onClick={() => onAddId("openai:dall-e-2")}
              >
                + openai:dall-e-2
              </button>
            </div>
          </div>
        )}
        {children}
        <div className="flex gap-1 border-t border-line/60 pt-2">
          <input className="min-w-0 flex-1 rounded border border-line bg-ink px-1.5 py-0.5 font-mono text-[11px] text-slate-200" placeholder={placeholder}
            value={id} onChange={(e) => setId(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && id.trim()) onAddId(id.trim()); }} />
          <button type="button" className="btn-ghost px-1.5 py-0 text-[10px] text-brand" disabled={!id.trim()} onClick={() => onAddId(id.trim())}>+ por id</button>
        </div>
      </div>
    </div>
  );
}

/** The Image cluster's reading slot: the models that look at pictures (the UX checking its own
 * screens and comparing the built page with the approved one, the Designer picking a draft).
 * Text models billed per token, so the suggestion has its own table. */
/** What the reading slot needs from the models tab to work like a text cluster's tier (06/11):
 *  the providers with a key, the catalogue's records, the model picker and the cell test. */
type VisionTools = {
  providers: ProviderInfo[]; allProviders: ProviderInfo[]; modelsMap: Record<string, ModelPick>;
  hasList: (provider: string) => boolean; onPick: (index: number) => void;
  onTest: (index: number, c: Candidate) => void; probes: Record<string, ProbeResult | "…">;
};

function VisionSlot({ slug, vision, setVision, defaultRoute, makerOf, tools }: {
  slug: string; vision: Candidate[]; setVision: (v: Candidate[]) => void;
  defaultRoute: "auto" | "openrouter"; makerOf: (model: string) => Maker | undefined; tools: VisionTools;
}) {
  const [sug, setSug] = useState<VisionSuggestion | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { api.visionSuggest(slug).then(setSug).catch(() => {}); }, [slug]);
  const write = (list: Candidate[]) => setVision(list.slice(0, MAX_MODELS_PER_SLOT));
  const use = (cand: Candidate) => write([cand, ...vision.filter((c) => !(c.provider === cand.provider && c.model === cand.model))]);
  const move = (i: number, d: number) => { const l = [...vision]; const j = i + d; if (j < 0 || j >= l.length) return; [l[i], l[j]] = [l[j], l[i]]; write(l); };
  return (
    <>
      <SlotBox label="Leitura" sublabel="Olhar telas e imagens · UX, Inspector e Designer" badge="text-emerald-300 border-emerald-800/60 bg-emerald-950/40"
        count={vision.length} onSuggest={() => setOpen(true)}
        onAdd={() => write([...vision, { provider: tools.providers[0]?.name ?? "openrouter", model: "" }])}
        empty={<span className="not-italic text-amber-300">A fábrica está sem visão: o UX não olha as próprias telas e ninguém compara a página construída com a aprovada por imagem. A conferência em código continua.</span>}>
        {vision.map((c, i) => (
          <CandidateRow
            key={i} c={c} i={i} last={i === vision.length - 1} providers={tools.providers}
            provider={tools.allProviders.find((p) => p.name === c.provider)} info={tools.modelsMap[c.model]}
            cluster="engineering" mode="score" overCeiling={false} ceilingTip="" probe={tools.probes[`vision::${i}`]}
            availList={tools.hasList(c.provider)} maker={c.model ? makerOf(c.model) as ProviderInfo | undefined : undefined} defaultRoute={defaultRoute}
            onChange={(patch) => write(vision.map((x, j) => (j === i ? { ...x, ...patch } : x)))}
            onPick={() => tools.onPick(i)} onTest={() => tools.onTest(i, c)}
            onMove={(d) => move(i, d)} onRemove={() => write(vision.filter((_, j) => j !== i))}
          />
        ))}
      </SlotBox>
      {open && (
        <SlotPopup title="Imagem · Leitura" note={sug?.note ?? ""} onClose={() => setOpen(false)} onAddId={(id) => { use({ provider: "openrouter", model: id.trim().replace(/^openrouter\//, "") }); setOpen(false); }} placeholder="id na OpenRouter, ex.: google/gemini-…">
          {sug ? <VisionPicksTable sug={sug} limit={10} onUse={(_m, r) => { use({ provider: r.provider, model: r.model }); setOpen(false); }} /> : <p className="text-[10px] text-slate-500">carregando…</p>}
          {sug && <p className="text-[9px] text-slate-500">{sug.attribution}</p>}
        </SlotPopup>
      )}
    </>
  );
}

function ImagePicksTable({ picks, onUse, sortBy }: { picks: ImagePick[]; onUse?: (p: ImagePick, r: AARoute) => void; sortBy: "elo" | "value" }) {
  if (picks.length === 0) return <p className="text-[10px] text-slate-500">Sem modelos com preço e nota: atualize a lista na aba Benchmark de modelos.</p>;
  // the column that orders the slot is yellow: ELO in the final slot, ELO per dollar in the draft
  const tint = (col: "elo" | "value") => (col === sortBy ? "text-amber-300" : "text-slate-100");
  return (
    <table className="w-full text-[11px]">
      <thead className="text-slate-500"><tr>
        <th className="text-left font-normal">modelo</th>
        <th className="text-right font-normal"><Tip text="Nota na arena de geração de imagens da Artificial Analysis (ELO).">ELO</Tip></th>
        <th className="text-right font-normal"><Tip text={IMAGE_PRICE_NOTE}>$/imagem</Tip></th>
        <th className="text-right font-normal"><Tip text="ELO por dólar de uma imagem.">ELO/$</Tip></th>
        <th className="text-right font-normal"><Tip text="Nota na arena de edição de imagens (ELO); — quando o modelo não foi avaliado lá.">ELO edição</Tip></th>
        <th className="pl-2 text-left font-normal"><Tip text="Um botão por provedor com chave que gera esta imagem. Hoje a fábrica gera imagens só pela API de imagens da OpenRouter.">{onUse ? "usar em" : "provedores"}</Tip></th>
      </tr></thead>
      <tbody>
        {picks.map((m) => (
          <tr key={m.id} className="border-t border-line/40">
            <td className="py-0.5 text-slate-300"><Tip text={m.id}>{m.name}</Tip></td>
            <td className={`text-right tabular-nums ${tint("elo")}`}>{Math.round(m.elo)}</td>
            <td className="text-right tabular-nums text-slate-300"><ImagePrice m={m} /></td>
            <td className={`text-right tabular-nums ${tint("value")}`}>{Math.round(m.value)}</td>
            <td className="text-right tabular-nums text-slate-300">{m.edit_elo ? Math.round(m.edit_elo) : "—"}</td>
            <td className="pl-2"><Routes routes={m.routes ?? []} onUse={onUse ? (r) => onUse(m, r) : undefined} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** $/imagem: the real cost here in bold with the list price in parentheses; else the list price,
 *  with † when it is billed per token (an estimate at a 1024 px picture's tokens). */
function ImagePrice({ m }: { m: ImagePick }) {
  if (m.observed) {
    return (
      <span className="whitespace-nowrap">
        <Tip text={`Custo real nesta fábrica: média de ${m.observed_images ?? 0} imagens dos últimos 30 dias. Ordena a lista.`}><span className="font-bold">{m.price.toFixed(3)}</span></Tip>
        {m.price_list != null && <span className="pl-1 text-slate-500"><Tip text="Preço de lista da OpenRouter para uma imagem de 1024 px.">({m.price_list.toFixed(3)})</Tip></span>}
      </span>
    );
  }
  return m.billing === "token" ? (
    <Tip text="Estimativa: este modelo cobra por token, e o preço supõe 1.290 tokens por imagem de 1024 px; o real muda com tamanho, qualidade e o texto e as referências enviados.">{m.price.toFixed(3)}<span className="pl-0.5 opacity-70">†</span></Tip>
  ) : (
    <Tip text="Preço fixo por imagem na OpenRouter, no tamanho de 1024 px que a fábrica recebe.">{m.price.toFixed(3)}</Tip>
  );
}

const IMAGE_PRICE_NOTE =
  "Uma imagem de 1024 px, o tamanho que a fábrica recebe. Em negrito, o custo real aqui (ordena), com o preço de lista entre parênteses; " +
  "com †, estimado por token; sem marca, preço fixo por imagem.";

/** The reading slot's candidates: the factory's vision bench when it ran (the share it got right
 *  orders), else AA's general index per price (it does not measure reading a screen). */
function VisionPicksTable({ sug, onUse, limit = 8 }: { sug: VisionSuggestion; onUse?: (p: VisionPick, r: AARoute) => void; limit?: number }) {
  if (sug.picks.length === 0) return <p className="text-[10px] text-slate-500">Sem modelos com preço e nota: atualize as listas na aba Benchmark de modelos.</p>;
  return (
    <table className="w-full text-[11px]">
      <thead className="text-slate-500"><tr>
        <th className="text-left font-normal">modelo</th>
        <th className="text-right font-normal"><Tip text="Nota do cluster Geral no benchmark de modelos (Artificial Analysis e fontes ligadas a ela). Nenhuma API mede leitura de tela: a nota geral faz as vezes dela.">nota</Tip></th>
        <th className="text-right font-normal"><Tip text="Custo por tarefa no benchmark de modelos: estimativa da API corrigida pelo que as fábricas mediram.">US$/tarefa</Tip></th>
        <th className="text-right font-normal"><Tip text="Pontos de nota por dólar: o que ordena a lista, entre os de nota perto da melhor (regra do Tier 2).">pts/US$</Tip></th>
        <th className="text-right font-normal"><Tip text="Acertos na bancada de visão da fábrica, quando o modelo rodou nela. Quem errou mais de 1 em 4, ou apontou problema que a tela não tinha, desce para o fim.">bancada</Tip></th>
        <th className="pl-2 text-left font-normal"><Tip text="Um botão por provedor com chave que serve este modelo, na ordem de Provedores e chaves.">{onUse ? "usar em" : "provedores"}</Tip></th>
      </tr></thead>
      <tbody>
        {sug.picks.slice(0, limit).map((m) => {
          const failed = m.bench && (m.bench.accuracy < 0.75 || m.bench.invented > 0);
          return (
            <tr key={m.openrouter_id} className="border-t border-line/40">
              <td className="py-0.5 text-slate-300"><Tip text={m.openrouter_id}>{m.name}</Tip></td>
              <td className="text-right tabular-nums text-slate-100">{m.score.toFixed(1)}</td>
              <td className="text-right tabular-nums text-slate-300">{m.task_usd != null ? m.task_usd.toFixed(3) : "—"}</td>
              <td className="text-right tabular-nums text-amber-300">{m.value != null ? Math.round(m.value) : "—"}</td>
              <td className={`text-right tabular-nums ${failed ? "text-rose-300" : "text-slate-300"}`}>
                {m.bench ? <Tip text={`${m.bench.invented} inventado(s) · US$ ${m.bench.cost_per_case_usd.toFixed(4)} por caso`}>{`${m.bench.correct}/${m.bench.cases}`}</Tip> : "—"}
              </td>
              <td className="pl-2"><Routes routes={m.routes ?? []} onUse={onUse ? (r) => onUse(m, r) : undefined} /></td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ------------------------------------------------------------------- OpenRouter's routing

const ROUTES: { value: UpstreamSort; label: string; hint: string }[] = [
  { value: "", label: "Balanceado", hint: "o padrão da OpenRouter: pesa preço, velocidade e disponibilidade, e mantém a conversa no fornecedor que guarda o cache" },
  { value: "price", label: "Mais barato", hint: "sempre o fornecedor de menor preço por token; desliga o balanceamento e pode perder o cache" },
  { value: "throughput", label: "Mais rápido", hint: "o balanceado, com os fornecedores abaixo de 40 tokens por segundo no fim da fila" },
  { value: "latency", label: "Menor espera", hint: "o balanceado, com os fornecedores que demoram mais de 5 s para começar no fim da fila" },
];

/** How OpenRouter picks among a model's upstreams, on every call: SP-036 ran MiMo Pro on the
 * cheapest and slowest upstream for hours (02/11). "Faster" and "less waiting" are preferences on
 * top of OpenRouter's default routing, which keeps a conversation's cache (SP-039). */
/** How OpenRouter picks among a model's upstreams: in the key's row, in place of the key field,
 *  once the key is set (Founder, 06/11: a block of its own at the top took room even with no key). */
function RouteChoice({ p, onSave }: { p: ProviderInfo; onSave: (patch: SettingsPatch) => Promise<void> | void }) {
  const current = p.upstream_sort ?? "";
  const hint = ROUTES.find((r) => r.value === current)?.hint ?? "";
  const left = (p.ignore_upstreams?.length ?? 0) > 0 ? `\nFornecedores deixados de fora: ${p.ignore_upstreams!.join(", ")}.` : "";
  return (
    <Tip text={`Rota: como a ${p.label} escolhe entre os fornecedores de um modelo. ${hint}${left}`}>
      <label className="flex items-center gap-2 text-xs">
        <span className="whitespace-nowrap text-slate-400">Rota</span>
        <select className={select} value={current}
          onChange={(e) => onSave({ providers: { [p.name]: { upstream_sort: e.target.value as UpstreamSort } } })}>
          {ROUTES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </select>
      </label>
    </Tip>
  );
}

// ------------------------------------------------------------------- providers + keys

const whenBR = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : `${d.toLocaleDateString("pt-BR")} às ${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
};

/** Under a key: when it last worked (tested, or used by the factory) and how fast; in red, when
 *  the latest sign was a failure, with what failed and when (Founder, 06/11). */
function SeenLine({ s }: { s: KeySeen }) {
  const what = s.kind === "test" ? (s.ok ? "testada em" : "teste falhou em") : (s.ok ? "usada pela fábrica em" : "falhou na fábrica em");
  const speed = s.ok ? (s.kind === "test" && s.latency_ms ? ` · ${s.latency_ms} ms` : s.tok_s ? ` · ${s.tok_s} tokens/s` : "") : "";
  const tip = [s.model ? `Modelo: ${s.model}` : "", s.kind === "use" && s.ok ? "Velocidade: tokens escritos por segundo na última chamada." : ""].filter(Boolean).join("\n");
  return (
    <Tip text={tip || what}>
      <div className={s.ok ? "text-emerald-300" : "text-red-300"}>
        <Icon name={s.ok ? "check" : "x"} className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />
        {what} {whenBR(s.at)}{speed}
        {!s.ok && s.detail && <div className="text-red-300/90">{s.detail}</div>}
      </div>
    </Tip>
  );
}

export function ProvidersPanel({ slug, s, onSave, onlyNeeded, onDirtyChange }: { slug: string; s: Settings; onSave: (p: SettingsPatch) => Promise<void>; onlyNeeded?: boolean; onDirtyChange?: DirtyChangeFn }) {
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [scope, setScope] = useState<"hub" | "factory">("hub");
  const [probe, setProbe] = useState<Record<string, ProbeResult | "…">>({});
  const [seen, setSeen] = useState<Record<string, KeySeen>>({});
  const loadSeen = () => api.keyStatus(slug).then(setSeen).catch(() => {});
  useEffect(() => { loadSeen(); }, [slug]);  // eslint-disable-line react-hooks/exhaustive-deps
  // keys of the external tools (not model providers): Tavily search, Artificial Analysis ratings
  const [toolKeys, setToolKeys] = useState<Record<string, string>>({});
  const isTool = (name: string) => name === "tavily" || name === "artificial_analysis";
  const used = new Set(Object.values(s.matrix ?? {}).flatMap((t) => Object.values(t).flat()).map((c) => c.provider));
  const providers = onlyNeeded ? s.providers.filter((p) => used.has(p.name)) : s.providers;

  /** A key typed in the row is saved first: "Testar" sat disabled until the "Guardar chaves" button
   * at the end of the list was pressed, and a typed key looked ignored (2026-10-03). */
  const test = async (name: string) => {
    setProbe((p) => ({ ...p, [name]: "…" }));
    try {
      const typed = ((isTool(name) ? toolKeys[name] : keys[name]) ?? "").trim();
      if (typed) {
        await onSave(isTool(name) ? { tools: { [name]: { api_key: typed, scope } } } : { providers: { [name]: { api_key: typed, scope } } });
        if (isTool(name)) setToolKeys((k) => ({ ...k, [name]: "" })); else setKeys((k) => ({ ...k, [name]: "" }));
      }
      const r = await api.testProvider(slug, name);
      setProbe((p) => ({ ...p, [name]: r }));
      if (r.ok) {
        api.modelsAvailable(slug, true).catch(() => {});
        if (name === "openrouter") {
          api.modelsCatalog(slug).catch(() => {});
        }
      }
    }
    catch (e) { setProbe((p) => ({ ...p, [name]: { name, ok: false, detail: String(e), model: "", latency_ms: 0 } })); }
    loadSeen();
  };
  const saveKeys = async () => {
    const patch: SettingsPatch = { providers: {}, tools: {} };
    for (const [name, v] of Object.entries(keys)) if (v.trim()) patch.providers![name] = { api_key: v.trim(), scope };
    for (const [name, v] of Object.entries(toolKeys)) if (v.trim()) patch.tools![name] = { api_key: v.trim(), scope };
    await onSave(patch);
    setKeys({}); setToolKeys({});
  };
  const dirty = [...Object.values(keys), ...Object.values(toolKeys)].some((v) => v.trim());

  const discard = () => {
    setKeys({});
    setToolKeys({});
  };

  useEffect(() => {
    onDirtyChange?.(dirty, saveKeys, discard);
  }, [dirty, keys, toolKeys]);

  /** One row of the list. Tavily is the same shape with a different subtitle: it is a search API,
   * not a model provider, and saying so in place is clearer than a footnote. */
  const row = (opts: {
    name: string; label: string; note: string; recommended?: boolean;
    configured: boolean; keyLabel: string; source: string | null; env: string;
    consoleUrl: string; accountUrl?: string; modelsUrl?: string; needsKey: boolean;
    value: string; onChange: (v: string) => void; onClear?: () => void;
    /** what takes the key field's place once the key is set (OpenRouter's route) */
    whenSet?: React.ReactNode;
  }) => {
    // a key that is set shows no field: test it or delete it; deleted, the field comes back
    const hasKey = opts.needsKey && opts.configured;
    const r = probe[opts.name];
    return (
      <div key={opts.name} className="grid grid-cols-1 gap-2 border-t border-line/60 py-2.5 md:grid-cols-[minmax(190px,1.1fr)_minmax(150px,1fr)_minmax(190px,1.2fr)_auto] md:items-center">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 font-medium text-slate-200">
            <ProviderBadge provider={opts.name} className="h-4 w-4" />
            {opts.recommended && (
              <span className="rounded border border-brand/40 bg-brand/15 px-1.5 py-0 text-[10px] font-semibold text-brand">recomendado</span>
            )}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">{opts.note}</div>
          <div className="mt-0.5 flex flex-wrap gap-x-3 text-[11px]">
            {hasKey
              ? (opts.accountUrl || opts.consoleUrl) && <a className="text-brand hover:underline" href={opts.accountUrl || opts.consoleUrl} target="_blank" rel="noreferrer">abrir console ↗</a>
              : opts.consoleUrl && <a className="text-brand hover:underline" href={opts.consoleUrl} target="_blank" rel="noreferrer">criar chave ↗</a>}
            {opts.modelsUrl && <a className="text-slate-400 hover:text-brand hover:underline" href={opts.modelsUrl} target="_blank" rel="noreferrer">modelos disponíveis ↗</a>}
          </div>
        </div>

        <div className="min-w-0 text-xs">
          <span className={opts.configured ? "text-emerald-300" : "text-amber-300"}>{opts.keyLabel}</span>
          {opts.source && <span className="ml-1 text-slate-500">({opts.source})</span>}
          {r === "…" && <div className="text-slate-400">testando…</div>}
          {r !== "…" && (opts.configured && seen[opts.name]
            ? <SeenLine s={seen[opts.name]} />
            : r && (
              <div className={r.ok ? "text-emerald-300" : "text-red-300"}>
                <Icon name={r.ok ? "check" : "x"} className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{r.detail}{r.latency_ms ? ` · ${r.latency_ms} ms` : ""}
              </div>
            ))}
        </div>

        <div className="min-w-0">
          {!opts.needsKey
            ? <span className="text-xs text-slate-500">não precisa de chave</span>
            : hasKey
              ? opts.whenSet ?? null
              : <input type="password" autoComplete="off" placeholder={opts.env} className={input} value={opts.value} onChange={(e) => opts.onChange(e.target.value)} />}
        </div>

        <div className="flex items-center gap-1 md:justify-end">
          <button className="btn-ghost whitespace-nowrap text-xs" onClick={() => test(opts.name)} disabled={opts.needsKey && !opts.configured && !opts.value.trim()} title={opts.value.trim() ? "Guarda a chave digitada e testa a conexão" : undefined}>{opts.value.trim() ? "Guardar e testar" : "Testar"}</button>
          {hasKey && opts.onClear && (
            <Tip text="Apagar a chave">
              <button className="btn-ghost px-2 text-xs text-rose-300 hover:text-rose-200" aria-label="Apagar a chave"
                onClick={() => {
                  if (!window.confirm(`Apagar a chave de ${opts.label}?\n\nAs chamadas que dependem dela param até você colocar outra. Não dá para desfazer: a chave some deste computador.`)) return;
                  opts.onClear!();
                  setProbe((p) => { const { [opts.name]: _gone, ...rest } = p; return rest; });
                  setSeen((p) => { const { [opts.name]: _gone, ...rest } = p; return rest; });
                }}><Icon name="trash" className="h-3.5 w-3.5" /></button>
            </Tip>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-slate-400">
          O plano OpenCode Go atende os modelos dele sem custo por chamada, até o limite; a OpenRouter alcança todos os modelos e cobre quando o plano esgota. As outras são opcionais — use a de quem você já tem conta.
        </p>
        <label className="flex items-center gap-2 text-xs text-slate-400">Guardar novas chaves em
          <select className={select} value={scope} onChange={(e) => setScope(e.target.value as "hub" | "factory")}>
            <option value="hub">hub (todas as fábricas)</option>
            <option value="factory">só esta fábrica</option>
          </select>
        </label>
      </div>

      {!onlyNeeded && (
        <div className="rounded-lg border border-line/60 bg-raised px-3 pb-2">
          <div className="pt-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Serviços do painel — não são provedores de modelos</div>
          {row({
            name: "tavily",
            label: "Tavily",
            note: "pesquisa na web do Analista",
            recommended: true,
            configured: s.tools.tavily.key.configured,
            keyLabel: s.tools.tavily.key.label,
            source: s.tools.tavily.key.source,
            env: s.tools.tavily.api_key_env,
            consoleUrl: s.tools.tavily.console_url,
            accountUrl: s.tools.tavily.account_url,
            needsKey: true,
            value: toolKeys.tavily ?? "",
            onChange: (v) => setToolKeys((k) => ({ ...k, tavily: v })),
            onClear: () => onSave({ tools: { tavily: { clear_key: true } } }),
          })}
          {s.tools.artificial_analysis && row({
            name: "artificial_analysis",
            label: "Artificial Analysis",
            note: "notas dos modelos que ordenam as sugestões; a chave é gratuita",
            recommended: true,
            configured: s.tools.artificial_analysis.key.configured,
            keyLabel: s.tools.artificial_analysis.key.label,
            source: s.tools.artificial_analysis.key.source,
            env: s.tools.artificial_analysis.api_key_env,
            consoleUrl: s.tools.artificial_analysis.console_url,
            accountUrl: s.tools.artificial_analysis.account_url,
            needsKey: true,
            value: toolKeys.artificial_analysis ?? "",
            onChange: (v) => setToolKeys((k) => ({ ...k, artificial_analysis: v })),
            onClear: () => onSave({ tools: { artificial_analysis: { clear_key: true } } }),
          })}
        </div>
      )}

      <div className="rounded-lg border border-line/60 bg-raised px-3 pb-2">
        {providers.map((p) =>
          row({
            name: p.name,
            label: p.label,
            note: PROVIDER_NOTE[p.name] ?? "modelos de IA",
            recommended: p.recommended,
            configured: p.key.configured,
            keyLabel: p.key.label,
            source: p.key.source,
            env: p.api_key_env,
            consoleUrl: p.console_url,
            accountUrl: p.account_url,
            modelsUrl: p.models_url,
            whenSet: p.routes_upstreams ? <RouteChoice p={p} onSave={onSave} /> : undefined,
            needsKey: p.needs_key,
            value: keys[p.name] ?? "",
            onChange: (v) => setKeys({ ...keys, [p.name]: v }),
            onClear: () => onSave({ providers: { [p.name]: { clear_key: true } } }),
          })
        )}
      </div>

      <div className="text-right"><button className="btn-primary" disabled={!dirty} onClick={saveKeys}>Guardar chaves</button></div>
    </div>
  );
}

const PROVIDER_NOTE: Record<string, string> = {
  opencode_go: "plano mensal: os modelos dele sem custo por chamada, até o limite",
  openrouter: "uma chave para todos os modelos, com teto de gastos no painel deles",
  gemini: "modelos Gemini, do Google",
  anthropic: "modelos Claude, da Anthropic",
  openai: "modelos GPT, da OpenAI",
  xai: "modelos Grok, da xAI",
  deepseek: "modelos DeepSeek",
  ollama: "modelos rodando na sua própria máquina",
};

// ------------------------------------------------------------------- tiers + roles

const ROLE_DISPLAY: Record<string, string> = {
  master: "Diretor (COO)",
  architect: "Arquiteto (Tech Lead)",
  product: "Analista de Negócio (Spec)",
  product_owner: "Product Owner (PO)",
  product_manager: "Gerente de Produto",
  analyst: "Analista de Negócio (Pesquisa)",
  worker: "Programador (Engenharia)",
  inspector: "Revisor (QA)",
  deployer: "Deployer (Entrega)",
  compliance: "Compliance",
  metrics: "Analista de Dados",
  storyteller: "Redator",
  designer: "Designer",
  ux: "UX",
};

// Deterministic backend engine services ($0 AI) excluded from AI LLM role mapping
const BACKEND_SERVICES = new Set(["ops", "finance", "kaizen"]);

const CLUSTERS_CONFIG = [
  {
    key: "strategy",
    label: "Estratégia & Produto",
    icon: "landmark",
    roles: ["Diretor", "Arquiteto", "Analista", "Product Owner", "Product Manager"],
  },
  {
    key: "engineering",
    label: "Engenharia de Código",
    icon: "settings",
    roles: ["Programador", "Revisor", "UX", "Designer"],
  },
  {
    key: "routine",
    label: "Rotina & Suporte",
    icon: "clipboard",
    roles: ["Deployer", "Redator", "Compliance", "Analista de Dados"],
  },
] as const;

// What every role shares when the cluster split is off; its benchmarks (the three clusters' mixed by
// the factory's work) come from the server like the others'.
const GENERAL_CONFIG = {
  key: "general",
  label: "Cluster geral",
  icon: "puzzle",
  roles: ["Todos os Loompas"],
} as const;

type ClusterConfig = {
  key: string;
  label: string;
  icon: IconName;
  roles: readonly string[];
};

const CLUSTER_ICON: Record<string, IconName> = {
  strategy: "landmark",
  engineering: "settings",
  routine: "clipboard",
  general: "puzzle",
};

const TIERS_CONFIG = [
  {
    key: "tier1",
    label: "Tier 1",
    sublabel: "Alta Cognição / Raciocínio",
    rankedBy: "maior nota do cluster (movida pelo que o modelo entregou aqui), com custo por tarefa abaixo do teto",
    badgeColor: "text-amber-300 border-amber-800/60 bg-amber-950/40",
  },
  {
    key: "tier2",
    label: "Tier 2",
    sublabel: "Custo-Benefício / Execução Ágil",
    rankedBy: "melhor custo-benefício (pontos de nota por US$ gasto por tarefa) entre os que atingem o piso de nota",
    badgeColor: "text-cyan-300 border-cyan-800/60 bg-cyan-950/40",
  },
  {
    key: "tier3",
    label: "Tier 3",
    sublabel: "Rotina / Custo US$ 0+",
    rankedBy: "menor custo (a partir de US$ 0, incluindo gratuitos; desempate por nota do cluster)",
    badgeColor: "text-emerald-300 border-emerald-800/60 bg-emerald-950/40",
  },
] as const;

type TierKey = "tier1" | "tier2" | "tier3";

const MAX_MODELS_PER_TIER = 6;
const NO_OPENROUTER_HINT =
  "A lista de modelos para escolher à mão vem da OpenRouter. Configure a chave da OpenRouter na aba " +
  "“Provedores e chaves” para liberar o catálogo completo. A sugestão de modelos (lâmpada e aba Benchmark) não depende dela.";

/** The score a model gets in one cluster, and the points it buys per dollar. */
function clusterScore(m: ModelPick, cluster: ClusterName): number | null {
  return m.scores?.[cluster] ?? m.score ?? m.quality ?? null;
}
function clusterValue(m: ModelPick, cluster: ClusterName): number | null {
  const declared = m.cost_benefits?.[cluster];
  if (declared != null || m.ranked) return declared ?? null;
  const s = clusterScore(m, cluster);
  return s != null && m.price > 0 ? Math.round((s / m.price) * 10) / 10 : null;
}
/** Over the tier-1 ceiling by the benchmark's own number (US$ per unit against the ceiling in the
 *  same unit, ADR-0066); a model the benchmark does not rate falls back to the API price. */
function overCeilingOf(m: ModelPick | undefined, cluster: string, ceiling: number, ceilingUnit?: number | null): boolean {
  if (!m) return false;
  const t = m.task?.[cluster as ClusterName];
  if (m.ranked && t?.task_usd != null && ceilingUnit != null) return t.task_usd > ceilingUnit;
  return m.price > ceiling;
}
function ceilingText(cluster: string, ceiling: number, ceilingUnit?: number | null, m?: ModelPick): string {
  const unit = m?.task?.[cluster as ClusterName]?.unit;
  return ceilingUnit != null && unit
    ? `Acima do teto do Tier 1: US$ ${ceilingUnit.toFixed(4)} por ${unit} (US$ ${ceiling.toFixed(2)}/milhão convertido)`
    : `Acima do teto do Tier 1 (US$ ${ceiling.toFixed(2)}/milhão)`;
}

function isFree(m: ModelPick): boolean {
  return m.free ?? m.price === 0;
}
function priceLabel(price: number): string {
  return price === 0 ? "GRÁTIS" : `$${price.toFixed(2)}/M`;
}

/** A provider picker that shows a mark and a name while open, and only the mark once chosen —
 * a native <select> cannot draw an SVG, and the marks are what make a dense row readable. */
function ProviderSelect({
  value,
  providers,
  onChange,
}: {
  value: string;
  providers: ProviderInfo[];
  onChange: (name: string) => void;
}) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [open]);
  const known = providers.some((p) => p.name === value);
  return (
    <span className="relative flex-shrink-0">
      <button
        type="button"
        className={`flex items-center gap-0.5 rounded border px-1 py-0.5 transition-colors ${known ? "border-line bg-ink hover:border-brand/70" : "border-amber-800/70 bg-amber-950/30"}`}
        aria-label={`Provedor: ${PROVIDER_NAMES[value] ?? value}`}
        onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}
      >
        <ProviderBadge provider={value} nameless className="h-3.5 w-3.5" />
        <span className="text-[8px] text-slate-500">▾</span>
      </button>
      {open && (
        <div className="absolute left-0 top-full z-30 mt-1 min-w-[190px] rounded-md border border-line bg-raised p-1 shadow-xl" onClick={(e) => e.stopPropagation()}>
          {providers.length === 0 ? (
            <p className="p-1.5 text-[10px] text-slate-400">Nenhum provedor com chave configurada.</p>
          ) : (
            providers.map((p) => (
              <button
                key={p.name}
                type="button"
                className={`flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[11px] transition-colors ${p.name === value ? "bg-brand/15 text-brand" : "text-slate-200 hover:bg-raised-hover"}`}
                onClick={() => { onChange(p.name); setOpen(false); }}
              >
                <ProviderBadge provider={p.name} className="h-3.5 w-3.5" />
              </button>
            ))
          )}
        </div>
      )}
    </span>
  );
}

/** The three benchmark indices, always in the same order and colours. */
function Benchmarks({ m }: { m: ModelPick }) {
  const cells: [string, number | null | undefined, string][] = [
    ["Int", m.intelligence, "text-purple-300"],
    ["Cod", m.coding, "text-blue-300"],
    ["Agt", m.agentic, "text-emerald-300"],
  ];
  return (
    <span className="flex flex-wrap gap-x-2 font-mono text-[10px] text-slate-500">
      {cells.map(([label, v, color]) =>
        v == null ? null : (
          <span key={label}>
            {label} <strong className={color}>{v.toFixed(1)}</strong>
          </span>
        )
      )}
    </span>
  );
}

/** ADR-0066: the ranking's cost per unit for this cluster, with its range and how much was measured. */
function RankedCost({ m, cluster }: { m: ModelPick; cluster: ClusterName | null }) {
  const t = cluster ? m.task?.[cluster] : null;
  if (!t || t.task_usd == null) {
    return <span className="font-mono text-[10px] text-slate-500">{cluster ? "sem preço para estimar" : "escolha um cluster para ver nota e custo"}</span>;
  }
  const aa = cluster ? m.scores_aa?.[cluster] : null;
  return (
    <span className="font-mono text-[10px] text-slate-400">
      {TASK_MARK[t.task_basis] ?? ""} US$ {usd(t.task_usd)}/{t.unit}
      {t.task_low != null && t.task_high != null && <span className="text-slate-500"> ({usd(t.task_low)}–{usd(t.task_high)})</span>}
      {aa != null && cluster && Math.abs((m.scores?.[cluster] ?? aa) - aa) >= 0.1 && <span className="text-slate-500"> · nota AA {aa.toFixed(1)}</span>}
    </span>
  );
}

/** The cluster's own number, carrying the cluster's emoji so several stay distinguishable. */
function ClusterScore({ cluster, m, mode }: { cluster: ClusterName; m: ModelPick; mode: "score" | "value" }) {
  const v = mode === "value" ? clusterValue(m, cluster) : clusterScore(m, cluster);
  if (v == null) return null;
  return (
    <span
      className={`flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[11px] font-semibold ${
        mode === "value"
          ? "border-cyan-800/60 bg-cyan-950/70 text-cyan-300"
          : cluster === "general"
            ? "border-purple-800/60 bg-purple-950/60 text-purple-300"
            : "border-amber-800/60 bg-amber-950/60 text-amber-300"
      }`}
      title={
        mode === "value"
          ? (m.ranked ? "Custo-benefício: pontos de nota por US$ gasto por tarefa (o mesmo do ranking)" : "Custo-benefício: pontos de benchmark por US$ 1M de tokens")
          : cluster === "general"
            ? "Nota de inteligência"
            : "Nota deste cluster"
      }
    >
      <Icon name={CLUSTER_ICON[cluster]} className="h-3.5 w-3.5" />
      {mode === "value" ? `${v} pts/$` : v.toFixed(1)}
    </span>
  );
}

// --------------------------------------------------------------- the model picker

type SortKey = "score" | "value" | "price" | "new" | "name";

const SORTS: { key: SortKey; label: string }[] = [
  { key: "score", label: "nota" },
  { key: "value", label: "custo-benefício" },
  { key: "price", label: "preço" },
  { key: "new", label: "lançamento" },
  { key: "name", label: "nome" },
];

const RECOMMENDED_PER_TIER = 12;

/** The list one tier of one cluster offers, ranked the way that tier is meant to be read:
 * Tier 1 by the cluster's score, Tier 2 by what a dollar buys among the models within the ceiling
 * that reach `floor` of Tier 1's best (the same rule as `_value_tier` in the catalogue), Tier 3 by
 * score among the free ones. The catalogue's own picks (one per vendor) are flagged, not the only
 * thing offered. */
function recommendedFor(all: ModelPick[], cluster: ClusterName, tier: TierKey, ceiling: number, floor: number, ceilingUnit?: number | null): ModelPick[] {
  // `eligible === false` already excludes every alias; the explicit check says why out loud.
  const eligible = all.filter((m) => m.eligible !== false && !m.alias);
  if (eligible.some((m) => m.ranked)) {
    // ADR-0066: the benchmark ranking's rules and numbers, the same as the lightbulb's
    const ranked = eligible.filter((m) => m.ranked && clusterScore(m, cluster) != null);
    const cost = (m: ModelPick) => m.task?.[cluster]?.task_usd ?? null;
    if (tier === "tier3") {
      return ranked
        .filter((m) => (cost(m) != null ? cost(m)! >= 0 : m.price >= 0))
        .sort((a, b) => {
          const costA = cost(a) ?? a.price;
          const costB = cost(b) ?? b.price;
          if (costA !== costB) return costA - costB;
          return (clusterScore(b, cluster) ?? 0) - (clusterScore(a, cluster) ?? 0);
        })
        .slice(0, RECOMMENDED_PER_TIER);
    }
    const under = ranked.filter((m) => !isFree(m) && cost(m) != null && (ceilingUnit == null || cost(m)! <= ceilingUnit));
    const byScore = [...under].sort((a, b) => (clusterScore(b, cluster) ?? 0) - (clusterScore(a, cluster) ?? 0));
    if (tier === "tier1") return byScore.slice(0, RECOMMENDED_PER_TIER);
    const best = clusterScore(byScore[0] ?? ({} as ModelPick), cluster) ?? 0;
    return under
      .filter((m) => (clusterScore(m, cluster) ?? 0) >= floor * best)
      .sort((a, b) => (clusterValue(b, cluster) ?? 0) - (clusterValue(a, cluster) ?? 0))
      .slice(0, RECOMMENDED_PER_TIER);
  }
  if (tier === "tier3") {
    return eligible
      .filter((m) => m.price >= 0)
      .sort((a, b) => {
        if (a.price !== b.price) return a.price - b.price;
        return (clusterScore(b, cluster) ?? 0) - (clusterScore(a, cluster) ?? 0);
      })
      .slice(0, RECOMMENDED_PER_TIER);
  }
  const under = eligible.filter((m) => !isFree(m) && m.price > 0 && m.price <= ceiling);
  if (tier === "tier1") {
    return under
      .sort((a, b) => (clusterScore(b, cluster) ?? 0) - (clusterScore(a, cluster) ?? 0))
      .slice(0, RECOMMENDED_PER_TIER);
  }
  const best = Math.max(0, ...under.map((m) => clusterScore(m, cluster) ?? 0));
  return under
    .filter((m) => (clusterScore(m, cluster) ?? 0) >= floor * best)
    .sort((a, b) => (clusterValue(b, cluster) ?? 0) - (clusterValue(a, cluster) ?? 0))
    .slice(0, RECOMMENDED_PER_TIER);
}

function sortModels(list: ModelPick[], by: SortKey, cluster: ClusterName | null): ModelPick[] {
  const ranked = [...list];
  const score = (m: ModelPick) => (cluster ? clusterScore(m, cluster) : m.score ?? m.quality) ?? -1;
  const value = (m: ModelPick) => (cluster ? clusterValue(m, cluster) : m.cost_benefit) ?? -1;
  ranked.sort((a, b) => {
    switch (by) {
      case "value": return value(b) - value(a);
      case "price": {
        const costA = a.price;
        const costB = b.price;
        if (costA !== costB) return costA - costB;
        return score(b) - score(a);
      }
      case "new": return (b.created ?? "").localeCompare(a.created ?? "");
      case "name": return a.name.localeCompare(b.name);
      default: return score(b) - score(a);
    }
  });
  return ranked;
}

function ModelRow({
  m,
  cluster,
  mode,
  suggested,
  overCeiling,
  onSelect,
  onRoute,
}: {
  m: ModelPick;
  /** null in the extended search with no cluster filter: then only the raw benchmarks show. */
  cluster: ClusterName | null;
  mode: "score" | "value";
  suggested?: boolean;
  overCeiling?: boolean;
  onSelect: (id: string) => void;
  /** the catalogue's rows: one button per provider that serves the model, in place of "Escolher" */
  onRoute?: (r: AARoute) => void;
}) {
  const routes = onRoute ? m.routes ?? [] : [];
  return (
    <div
      className={`flex items-center justify-between gap-2 rounded-md border p-2 text-xs transition-colors ${
        overCeiling
          ? "border-amber-900/50 bg-amber-950/20 hover:border-amber-700/60"
          : "border-line/60 bg-raised hover:border-brand/60 hover:bg-raised-hover"
      }`}
    >
      <div className="flex min-w-0 items-center gap-2">
        <ProviderIcon provider={m.vendor || m.id} model={m.id} className="h-4 w-4 flex-shrink-0 text-slate-300" />
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 truncate font-semibold text-slate-200">
            <span className="truncate">{m.name}</span>
            {suggested && (
              <span className="flex-shrink-0 rounded border border-emerald-500/40 bg-emerald-500/20 px-1 text-[9px] font-bold text-emerald-300">
                sugerido
              </span>
            )}
            {m.alias && (
              <span
                className="flex-shrink-0 rounded border border-violet-700/60 bg-violet-950/50 px-1 text-[9px] text-violet-300"
                title={`Apelido: segue sozinho a versão nova do fabricante${m.alias_target ? ` (hoje: ${m.alias_target})` : ""}. Nunca é recomendado — some se você quiser essa atualização automática.`}
              >
                apelido
              </span>
            )}
            {!m.alias && m.eligible === false && m.excluded && (
              <span className="flex-shrink-0 rounded border border-slate-700 bg-slate-900 px-1 text-[9px] text-slate-400" title={`Fora do ranking: ${m.excluded}`}>
                fora do ranking
              </span>
            )}
            {overCeiling && (
              <span className="flex-shrink-0 rounded border border-amber-800/70 bg-amber-950/90 px-1 font-mono text-[9px] text-amber-300">
                acima do teto
              </span>
            )}
          </div>
          <div className="truncate font-mono text-[11px] text-slate-400">{m.id}</div>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-2">
            {m.ranked ? <RankedCost m={m} cluster={cluster} /> : <Benchmarks m={m} />}
            {m.created && <span className="font-mono text-[10px] text-slate-600">{m.created.slice(0, 7)}</span>}
          </div>
        </div>
      </div>

      <div className="flex flex-shrink-0 items-center gap-2">
        <div className="flex flex-col items-end gap-0.5">
          {cluster && <ClusterScore cluster={cluster} m={m} mode={mode} />}
          <span className={`font-mono text-[11px] ${m.price === 0 ? "font-semibold text-emerald-400" : "text-slate-300"}`}>
            {priceLabel(m.price)}
          </span>
        </div>
        {routes.length > 0 ? (
          <span className="flex flex-col items-end gap-0.5">
            <span className="text-[9px] text-slate-500">escolher em</span>
            <Routes routes={routes} onUse={onRoute} useTip={(r) => `Escolher pela ${r.label}: ${r.model}`} />
          </span>
        ) : (
          <button className="btn-primary px-2.5 py-1 text-xs font-semibold" onClick={() => onSelect(m.id)}>
            Escolher
          </button>
        )}
      </div>
    </div>
  );
}

function ModelPickerModal({
  onClose,
  onSelect,
  tierTarget,
  clusterTarget,
  providerTarget = "openrouter",
  tier1Ceiling,
  tier2Floor,
  ceilingUnit,
  catalog,
  clusters,
  availModels = [],
  modelsMap = {},
}: {
  onClose: () => void;
  onSelect: (modelId: string, provider?: string) => void;
  tierTarget: TierKey;
  clusterTarget: ClusterName;
  providerTarget?: string;
  tier1Ceiling: number;
  tier2Floor: number;
  ceilingUnit?: number | null;
  catalog: ModelProposalDTO | null;
  clusters: ClusterConfig[];
  availModels?: string[];
  modelsMap?: Record<string, ModelPick>;
}) {
  const [extended, setExtended] = useState(false);
  const [search, setSearch] = useState("");
  const [customId, setCustomId] = useState("");
  const [kind, setKind] = useState<"all" | "pinned" | "alias" | "free">("all");
  const [sort, setSort] = useState<SortKey>(tierTarget === "tier2" ? "value" : tierTarget === "tier3" ? "price" : "score");
  const [cluster, setCluster] = useState<ClusterName | "all">(clusterTarget);

  const isDirect = Boolean(providerTarget && providerTarget !== "openrouter");

  const providerModels = useMemo(() => {
    if (!isDirect) return catalog?.all_models ?? [];
    const list: ModelPick[] = [];
    const seen = new Set<string>();
    for (const rawId of availModels) {
      if (!rawId || seen.has(rawId)) continue;
      seen.add(rawId);
      if (modelsMap[rawId]) {
        list.push({ ...modelsMap[rawId], vendor: providerTarget });
        continue;
      }
      const cleanRaw = cleanModelId(rawId).toLowerCase();
      const match = (catalog?.all_models ?? []).find(
        (m) => m.id.toLowerCase().endsWith(cleanRaw) || cleanModelId(m.id).toLowerCase() === cleanRaw
      );
      if (match) {
        list.push({ ...match, id: rawId, vendor: providerTarget });
      } else {
        list.push({
          id: rawId,
          name: cleanModelName(rawId),
          vendor: providerTarget,
          alias: false,
          quality: null,
          price: 0,
        });
      }
    }
    return list;
  }, [isDirect, providerTarget, availModels, catalog, modelsMap]);

  const all = providerModels;
  const tier = TIERS_CONFIG.find((t) => t.key === tierTarget)!;
  const mode: "score" | "value" = tierTarget === "tier2" ? "value" : "score";
  const suggested = new Set(
    (catalog?.clusters?.[clusterTarget]?.[tierTarget] ?? []).map((m) => m.id)
  );

  const matches = (m: ModelPick) => {
    if (kind === "pinned" && m.alias) return false;
    if (kind === "alias" && !m.alias) return false;
    if (kind === "free" && !isFree(m)) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return m.name.toLowerCase().includes(q) || m.id.toLowerCase().includes(q) || (m.vendor ?? "").toLowerCase().includes(q);
  };

  const recommended = (isDirect ? all : recommendedFor(all, clusterTarget, tierTarget, tier1Ceiling, tier2Floor, ceilingUnit)).filter(matches);
  const activeCluster: ClusterName | null = cluster === "all" ? null : cluster;
  const extendedList = sortModels(all.filter(matches), sort, activeCluster);

  const pick = (id: string) => { onSelect(id, providerTarget); onClose(); };

  const providerLabel = isDirect ? (PROVIDER_NAMES[providerTarget!] || providerTarget) : "OpenRouter";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-xl border border-brand/50 bg-panel p-4 shadow-2xl">
        <div className="mb-3 flex items-start justify-between gap-2 border-b border-line pb-2">
          <div className="min-w-0">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
              <Icon name={CLUSTER_ICON[clusterTarget]} className="h-3.5 w-3.5" />
              {isDirect
                ? `Modelos disponíveis em ${providerLabel} · ${tier.label}`
                : extended
                  ? "Todos os modelos da OpenRouter"
                  : `Modelos recomendados · ${tier.label}`}
              <span className="chip bg-brand/20 font-mono text-xs text-brand">{tier.sublabel}</span>
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              {isDirect
                ? `Modelos detectados na API ou catálogo do provedor ${providerLabel}. Escolha um da lista ou digite um ID manualmente.`
                : extended
                  ? "O catálogo inteiro, inclusive apelidos -latest e o que a recomendação descartou. Filtre por cluster para ver a nota dele."
                  : `Ordenados por ${tier.rankedBy}${tierTarget === "tier2" ? ` (${Math.round(tier2Floor * 100)}% da maior nota do Tier 1)` : ""}. A recomendação usa só versões fixas — apelidos -latest ficam em “mais modelos”.`}
            </p>
          </div>
          <button className="btn-ghost py-1 text-xs" onClick={onClose}><Icon name="x" className="mr-1 inline h-3 w-3 align-[-1px]" />Fechar</button>
        </div>

        <div className="mb-3 space-y-2">
          <div className="flex items-center gap-2">
            <input
              type="text"
              className="flex-1 rounded-md border border-line bg-ink px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-brand focus:outline-none"
              placeholder={`Buscar modelo em ${providerLabel} por nome ou id…`}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              autoFocus
            />
          </div>
          {extended && !isDirect && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px]">
              <span className="flex items-center gap-1">
                <span className="text-slate-500">Nota do cluster:</span>
                <select className={select} value={cluster} onChange={(e) => setCluster(e.target.value as ClusterName | "all")}>
                  {clusters.map((c) => (
                    <option key={c.key} value={c.key}>{c.label}</option>
                  ))}
                  <option value="all">sem filtro (só os benchmarks)</option>
                </select>
              </span>
              <span className="flex items-center gap-1">
                <span className="text-slate-500">Ordenar por:</span>
                <select className={select} value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
                  {SORTS.map((o) => (
                    <option key={o.key} value={o.key} disabled={!activeCluster && (o.key === "score" || o.key === "value")}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </span>
              <span className="flex items-center gap-1">
                <span className="text-slate-500">Tipo:</span>
                <select className={select} value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
                  <option value="all">todos</option>
                  <option value="pinned">só versões fixas</option>
                  <option value="alias">só apelidos (-latest)</option>
                  <option value="free">só gratuitos</option>
                </select>
              </span>
              <span className="text-slate-500">{extendedList.length} modelo(s)</span>
            </div>
          )}
        </div>

        <div className="scroll-thin flex-1 space-y-1.5 overflow-y-auto pr-1">
          {(extended && !isDirect ? extendedList : recommended).length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-400 space-y-2">
              <p>Nenhum modelo encontrado com os termos pesquisados.</p>
              {isDirect && (
                <p className="text-[11px] text-slate-500">
                  Dica: use o campo de ID manual abaixo se quiser informar um modelo recém-lançado ou específico de {providerLabel}.
                </p>
              )}
            </div>
          ) : (
            (extended && !isDirect ? extendedList : recommended).map((m) => (
              <ModelRow
                key={m.id}
                m={m}
                cluster={extended ? activeCluster : clusterTarget}
                mode={extended ? (sort === "value" ? "value" : "score") : mode}
                suggested={!extended && suggested.has(m.id)}
                overCeiling={tierTarget === "tier1" && overCeilingOf(m, extended ? (activeCluster ?? clusterTarget) : clusterTarget, tier1Ceiling, ceilingUnit)}
                onSelect={pick}
                onRoute={isDirect ? undefined : (r) => { onSelect(r.model, r.provider); onClose(); }}
              />
            ))
          )}
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2 text-xs">
          <div className="flex items-center gap-2 flex-1 max-w-md">
            <span className="text-[11px] text-slate-400 whitespace-nowrap">Ou ID manual:</span>
            <input
              type="text"
              placeholder={`id do modelo em ${providerLabel}`}
              className="flex-1 rounded border border-line bg-ink px-2 py-0.5 text-xs text-slate-200"
              value={customId}
              onChange={(e) => setCustomId(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && customId.trim()) pick(customId.trim()); }}
            />
            <button
              type="button"
              className="btn-ghost px-2 py-0.5 text-xs text-cyan-300"
              disabled={!customId.trim()}
              onClick={() => { if (customId.trim()) pick(customId.trim()); }}
            >
              Usar ID
            </button>
          </div>
          {!isDirect && (
            <button
              className="text-xs text-brand hover:underline"
              onClick={() => { setExtended((e) => !e); setSearch(""); setKind("all"); }}
            >
              {extended
                ? "← voltar aos recomendados deste tier"
                : `mais modelos — buscar nos ${all.length} modelos do catálogo →`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------- the models tab

function emptyMatrix(clusters: string[]): ModelMatrix {
  return Object.fromEntries(clusters.map((c) => [c, { tier1: [], tier2: [], tier3: [] }]));
}

function ModelsPanel({
  slug,
  s,
  onSave,
  onReload,
  onDirtyChange,
}: {
  slug: string;
  s: Settings;
  onSave: (p: SettingsPatch) => Promise<void>;
  onReload: () => void;
  onDirtyChange?: DirtyChangeFn;
}) {
  const [matrix, setMatrix] = useState<ModelMatrix>(s.matrix ?? {});
  const [roles, setRoles] = useState<Record<string, string>>(s.roles);
  const [roleTasks, setRoleTasks] = useState<Record<string, string>>(
    Object.fromEntries((s.role_tasks ?? []).map((t) => [t.key, t.tier]))
  );
  const [clustersEnabled, setClustersEnabled] = useState(s.models?.clusters_enabled ?? true);
  const imageSlotsOf = (x: Settings) => ({ draft: x.design?.images?.draft ?? [], final: x.design?.images?.final ?? [] });
  const [imageSlots, setImageSlots] = useState<Record<ImageSlot, string[]>>(imageSlotsOf(s));
  const [imageCeiling, setImageCeiling] = useState(s.design?.images?.final_ceiling_usd ?? 0.15);
  const [visionSlots, setVisionSlots] = useState<Candidate[]>(s.design?.vision ?? []);
  const [syncing, setSyncing] = useState(false);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [syncNote, setSyncNote] = useState<string | null>(null);
  const [proposal, setProposal] = useState<ModelProposalDTO | null>(null);
  const [catalog, setCatalog] = useState<ModelProposalDTO | null>(null);
  const [pickerTarget, setPickerTarget] = useState<{ cluster: ClusterName; tier: TierKey; index?: number; vision?: boolean; provider?: string } | null>(null);
  const [probes, setProbes] = useState<Record<string, ProbeResult | "…">>({});
  const [avail, setAvail] = useState<AvailableDTO | null>(null);
  // ADR-0025: the Artificial Analysis suggestion, shown per tier of each cluster on demand
  const [aa, setAA] = useState<AASuggestion | null>(null);
  const [aaAt, setAAAt] = useState<{ cluster: string; tier: string } | null>(null);
  const [availBusy, setAvailBusy] = useState(false);

  const ceiling = s.models?.tier1_ceiling ?? 1.25;
  const openrouterReady = Boolean(s.providers.find((p) => p.name === "openrouter")?.key.configured);
  const withKeys = s.providers.filter((p) => p.key.configured);
  const activeClusters: ClusterConfig[] = clustersEnabled ? [...CLUSTERS_CONFIG] : [GENERAL_CONFIG];

  const discard = () => {
    setMatrix(s.matrix ?? {});
    setRoles(s.roles);
    setRoleTasks(Object.fromEntries((s.role_tasks ?? []).map((t) => [t.key, t.tier])));
    setClustersEnabled(s.models?.clusters_enabled ?? true);
    setImageSlots(imageSlotsOf(s));
    setImageCeiling(s.design?.images?.final_ceiling_usd ?? 0.15);
    setVisionSlots(s.design?.vision ?? []);
  };

  useEffect(() => {
    discard();
  }, [s]);

  /** The maker that also serves an OpenRouter id with its own API, keyed or not (plan 9.6). */
  const makerOf = (model: string) => s.providers.find((p) => p.name !== "openrouter" && p.byok_models?.includes(model));

  useEffect(() => { api.modelsAA(slug).then(setAA).catch(() => {}); }, [slug]);
  const useAA = (cluster: string, tier: string, p: AAPick, r: AARoute) => {
    const slot: Candidate = { provider: r.provider, model: r.model, reasoning_effort: p.effort, effort_mode: "fixed" };
    writeCell(cluster, tier, [slot, ...cell(cluster, tier).filter((c) => !(c.provider === r.provider && c.model === r.model))].slice(0, MAX_MODELS_PER_TIER));
    setAAAt(null);
    setSyncNote(`${p.name} entrou como 1º da vaga, pela ${r.label}, com o esforço fixo. Salve para valer.${r.keyed ? "" : " Falta a chave dele."}`);
  };

  // What each key can call (plan 9.1): the last answer from the cache; the button asks again.
  useEffect(() => {
    api.modelsAvailable(slug).then(setAvail).catch(() => {});
  }, [slug]);
  const refreshAvail = async () => {
    setAvailBusy(true);
    try {
      setAvail(await api.modelsAvailable(slug, true));
      const cat = await api.modelsCatalog(slug).catch(() => null); // the picker's list, renewed with it
      if (cat && (cat.clusters || cat.all_models)) setCatalog(cat);
    } catch (e) { setSyncError(String(e)); } finally { setAvailBusy(false); }
  };
  const availOf = (provider: string) => avail?.providers.find((p) => p.name === provider && p.ok)?.models;

  // The catalogue is read from the local cache; only the founder's button goes to the network.
  useEffect(() => {
    if (!openrouterReady) return;
    api.modelsCatalog(slug)
      .then((cat) => { if (cat && (cat.clusters || cat.all_models)) setCatalog(cat); })
      .catch(() => {});
  }, [slug, openrouterReady]);

  /** Everything the screen knows about a model id, from whichever list carried it. */
  const modelsMap = useMemo(() => {
    const map: Record<string, ModelPick> = {};
    for (const src of [catalog, proposal]) {
      if (!src) continue;
      const lists: ModelPick[][] = [src.all_models ?? [], ...Object.values(src.summary ?? {})];
      for (const cluster of Object.values(src.clusters ?? {})) {
        if (cluster) lists.push(...Object.values(cluster));
      }
      for (const list of lists) for (const m of list ?? []) map[m.id] = m;
    }
    return map;
  }, [catalog, proposal]);

  const cell = (cluster: string, tier: string): Candidate[] => matrix[cluster]?.[tier] ?? [];
  const writeCell = (cluster: string, tier: string, list: Candidate[]) =>
    setMatrix({ ...matrix, [cluster]: { ...(matrix[cluster] ?? {}), [tier]: list } });

  const setCandidate = (cluster: string, tier: string, i: number, patch: Partial<Candidate>) =>
    writeCell(cluster, tier, cell(cluster, tier).map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const moveCandidate = (cluster: string, tier: string, i: number, delta: number) => {
    const list = [...cell(cluster, tier)];
    const j = i + delta;
    if (j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    writeCell(cluster, tier, list);
  };
  const removeCandidate = (cluster: string, tier: string, i: number) =>
    writeCell(cluster, tier, cell(cluster, tier).filter((_, j) => j !== i));
  const addCandidate = (cluster: string, tier: string, model: string, provider: string) => {
    const list = cell(cluster, tier);
    if (list.length >= MAX_MODELS_PER_TIER) return setSyncNote(`Limite de ${MAX_MODELS_PER_TIER} modelos por tier atingido.`);
    if (model && list.some((c) => c.model === model)) return setSyncNote(`O modelo ${model} já está neste tier.`);
    writeCell(cluster, tier, [...list, { provider, model }]);
  };

  const dirty =
    JSON.stringify(matrix) !== JSON.stringify(s.matrix ?? {}) ||
    JSON.stringify(roles) !== JSON.stringify(s.roles) ||
    JSON.stringify(roleTasks) !== JSON.stringify(Object.fromEntries((s.role_tasks ?? []).map((t) => [t.key, t.tier]))) ||
    clustersEnabled !== (s.models?.clusters_enabled ?? true) ||
    JSON.stringify(imageSlots) !== JSON.stringify(imageSlotsOf(s)) ||
    imageCeiling !== (s.design?.images?.final_ceiling_usd ?? 0.15) ||
    JSON.stringify(visionSlots) !== JSON.stringify(s.design?.vision ?? []);

  const patch = (): SettingsPatch => ({
    matrix,
    roles,
    role_tasks: roleTasks,
    clusters_enabled: clustersEnabled,
    images: { ...imageSlots, final_ceiling_usd: imageCeiling },
    vision: visionSlots,
  });

  // the other factories of the hub: "save for all" shows only when there is more than one
  const [others, setOthers] = useState<string[]>([]);
  useEffect(() => {
    api.factories()
      .then((r) => setOthers(r.factories.filter((f) => f.slug !== slug && f.exists !== false).map((f) => f.name || f.slug)))
      .catch(() => {});
  }, [slug]);

  const saveEverywhere = async () => {
    const listText = others.length > 0 ? others.map((n) => `• ${n}`).join("\n") : "• (nenhuma outra fábrica configurada)";
    if (!window.confirm(`Salvar estes modelos e papéis nesta fábrica e em mais ${others.length}?\n\n${listText}\n\nO que cada uma tinha nesta aba é substituído. Chaves, orçamento e o resto não mudam.`)) return;
    try {
      const r = await api.updateSettingsEverywhere(slug, patch());
      const failed = Object.entries(r.failed);
      setSyncNote(`Salvo em ${r.applied.length} fábrica${r.applied.length === 1 ? "" : "s"}.${failed.length ? ` Não salvou em: ${failed.map(([f, why]) => `${f} (${why})`).join("; ")}.` : ""}`);
      onReload();
    } catch (e) {
      setSyncError(`Não salvou: ${String(e)}`);
    }
  };

  const save = async () => {
    setSyncError(null);
    try {
      await onSave(patch());
      setSyncNote("Modelos salvos com sucesso.");
      setTimeout(() => setSyncNote(null), 3000);
    } catch (e) {
      setSyncError(String(e));
      throw e;
    }
  };

  useEffect(() => {
    onDirtyChange?.(dirty, save, discard, { saveEverywhere, saveLabel: "Salvar modelos" });
  }, [dirty, matrix, roles, roleTasks, clustersEnabled, imageSlots, imageCeiling, visionSlots, others]);

  const runSync = async (forceRefresh: boolean) => {
    if (!openrouterReady) { setSyncError(NO_OPENROUTER_HINT); setSyncNote(null); return; }
    setSyncing(true); setSyncError(null); setSyncNote(null);
    try {
      const p = await api.previewModelSync(slug, { tier1_ceiling: ceiling, force_refresh: forceRefresh });
      setCatalog(p);
      if (forceRefresh) {
        const warned = p.price_warnings ?? [];
        setSyncNote(
          `Lista de modelos atualizada: ${p.all_models?.length ?? 0} modelos no catálogo.` +
          (warned.length ? ` Aviso na Caixa de Entrada: ${warned.join(", ")} ficou mais caro.` : "")
        );
      } else {
        setProposal(p);
        if (!p.changed) setSyncNote("Os modelos atuais já são a melhor escolha sob o teto definido.");
      }
    } catch (e) {
      setSyncError(String(e));
    } finally {
      setSyncing(false);
    }
  };

  const testCell = async (cluster: string, tier: string, i: number, c: Candidate) => {
    const key = `${cluster}:${tier}:${i}`;
    setProbes((p) => ({ ...p, [key]: "…" }));
    try {
      const r = await api.testModel(slug, c.provider, c.model);
      setProbes((p) => ({ ...p, [key]: r }));
    } catch (e) {
      setProbes((p) => ({ ...p, [key]: { name: c.provider, ok: false, detail: String(e), model: c.model, latency_ms: 0 } }));
    }
  };

  const fillFromProposal = () => {
    if (!proposal?.clusters) return;
    const next = emptyMatrix(activeClusters.map((c) => c.key));
    for (const col of activeClusters) {
      for (const t of TIERS_CONFIG) {
        next[col.key][t.key] = (proposal.clusters[col.key as ClusterName]?.[t.key] ?? []).map((p) => ({
          provider: "openrouter",
          model: p.id,
        }));
      }
    }
    setMatrix({ ...matrix, ...next });
    setSyncNote("Sugestão carregada no editor. Revise e clique em “Salvar modelos”.");
    setProposal(null);
  };

  const applyImmediately = async () => {
    setSyncing(true);
    try {
      await api.applyModelSync(slug, false, ceiling);
      setSyncNote("Matriz oficial de modelos e tabela de preços atualizadas.");
      setProposal(null);
      onReload();
    } catch (e) { setSyncError(String(e)); } finally { setSyncing(false); }
  };

  const sendToInbox = async () => {
    setSyncing(true);
    try {
      const res = await api.applyModelSync(slug, true, ceiling);
      setSyncNote(res.message || "Sugestão enviada à Caixa de Entrada para sua aprovação.");
      setProposal(null);
    } catch (e) { setSyncError(String(e)); } finally { setSyncing(false); }
  };

  return (
    <div className="space-y-4">
      {aa && aaAt && <SuggestPopup data={aa} cluster={aaAt.cluster} tier={aaAt.tier} onUse={useAA} onClose={() => setAAAt(null)} />}
      {/* ------------------------------------------------------------ actions */}
      <div className="space-y-3 rounded-lg border border-line/60 bg-raised p-3">
        <div className="flex flex-col items-start justify-between gap-2 sm:flex-row sm:items-center">
          <div>
            <div className="font-semibold text-slate-100">Matriz de modelos</div>
            <p className="mt-0.5 text-xs text-slate-400">
              Cada Loompa busca no seu cluster o tier da tarefa. Se um modelo falhar ou faltar cota, cai para o próximo da lista.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="flex items-center gap-1.5 whitespace-nowrap btn-ghost text-xs font-semibold"
              disabled={availBusy}
              onClick={refreshAvail}
              title="Pergunta a lista de modelos a cada provedor com chave nesta fábrica e renova a lista da OpenRouter usada para escolher modelos"
            >
              <span aria-hidden="true">{availBusy ? <Icon name="refresh" className="h-3.5 w-3.5" /> : <Icon name="key" className="h-3.5 w-3.5" />}</span>
              {availBusy ? "Consultando…" : "Consultar os provedores"}
            </button>
            <button
              type="button"
              className="flex items-center gap-1.5 whitespace-nowrap rounded border border-line bg-raised-hover px-2.5 py-1 text-xs text-slate-300 hover:text-white transition-colors"
              onClick={saveEverywhere}
              title={others.length > 0 ? `Salva estes modelos e papéis nesta fábrica e em mais ${others.length}: ${others.join(", ")}` : "Salva estes modelos e papéis em todas as fábricas"}
            >
              <Icon name="building" className="h-3.5 w-3.5 text-brand" />
              Salvar em todas as fábricas
            </button>
            <button
              type="button"
              className={`rounded px-3 py-1 text-xs font-semibold transition-all ${
                dirty
                  ? "bg-amber-500 hover:bg-amber-400 text-black shadow-md shadow-amber-500/20 cursor-pointer font-bold"
                  : "bg-slate-800 text-slate-500 cursor-not-allowed opacity-50"
              }`}
              disabled={!dirty || syncing}
              onClick={save}
            >
              Salvar modelos
            </button>
          </div>
        </div>

        {!openrouterReady && (
          <p className="rounded border border-amber-900/50 bg-amber-950/30 p-2 text-[11px] text-amber-200">
            {NO_OPENROUTER_HINT}
          </p>
        )}

        <div className="space-y-1 border-t border-line/60 pt-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-slate-200">O que cada chave consegue chamar</span>
          </div>
          {avail && avail.providers.length > 0 ? (
            <ul className="flex flex-wrap gap-x-4 gap-y-0.5 text-[11px]">
              {avail.providers.map((p) => (
                <li key={p.name} className={p.ok ? "text-slate-300" : "text-rose-300"} title={p.reason || undefined}>
                  <Icon name={p.ok ? "check" : "x"} className="mr-1 inline h-3 w-3 align-[-1px]" />{p.label}: {p.detail}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[11px] text-slate-500">Ainda não consultado.</p>
          )}
          {avail?.byok.filter((b) => b.found === false).map((b) => (
            <p key={b.openrouter_id} className="text-[11px] text-amber-300">
              {cleanModelId(b.openrouter_id)}: o fabricante não lista o id {b.own_id}; essas chamadas vão pela OpenRouter.
            </p>
          ))}
        </div>

        <label className="flex cursor-pointer items-start gap-2 border-t border-line/60 pt-2 text-xs">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={clustersEnabled}
            onChange={(e) => setClustersEnabled(e.target.checked)}
          />
          <span>
            <span className="font-medium text-slate-200">Separar modelos por cluster de agentes</span>
            <span className="mt-0.5 block text-slate-400">
              Ligado, cada grupo de Loompas tem a sua lista, pesada para o que ele faz. Desligado, todos usam um
              <strong className="text-slate-300"> cluster geral</strong> com os mesmos três tiers, ranqueado só pela nota de
              inteligência — a que existe para mais modelos, então nenhum bom modelo fica de fora por falta das outras notas.
              Nos dois casos o <strong className="text-slate-300">cluster Imagem</strong> fica à parte, com os modelos que desenham.
            </span>
          </span>
        </label>
      </div>

      {avail?.providers.filter((p) => p.ok && p.name !== "openrouter").map((p) => (
        <datalist key={p.name} id={`avail-${p.name}`}>
          {p.models.map((m) => <option key={m} value={m} />)}
        </datalist>
      ))}

      {syncError && <p className="rounded border border-red-900/50 bg-red-950/40 p-2 text-xs text-red-300"><Icon name="x" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{syncError}</p>}
      {syncNote && <p className="rounded border border-emerald-900/50 bg-emerald-950/40 p-2 text-xs text-emerald-300">{syncNote}</p>}

      {/* ------------------------------------------------------------ suggestion */}
      {proposal && (
        <div className="space-y-3 rounded-lg border border-brand/60 bg-raised p-3.5 shadow-xl">
          <div className="flex flex-col items-start justify-between gap-2 border-b border-line pb-2.5 sm:flex-row sm:items-center">
            <div>
              <span className="flex items-center gap-1.5 text-sm font-semibold text-brand">
                <Icon name="sparkles" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" /> Sugestão para a matriz de modelos
              </span>
              <span className="mt-0.5 block text-xs text-slate-400">
                {proposal.eligible} de {proposal.considered} modelos qualificados, só versões fixas.
                Teto do Tier 1: US$ {ceiling.toFixed(2)}/M (ajustável na aba Orçamento).
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button className="btn-primary px-3 py-1 text-xs font-semibold" onClick={applyImmediately}><Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Aplicar agora</button>
              <button className="btn-ghost px-2.5 py-1 text-xs" onClick={fillFromProposal}><Icon name="edit" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Carregar no editor</button>
              <button className="btn-ghost px-2.5 py-1 text-xs" onClick={sendToInbox}><Icon name="inbox" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Enviar ao Inbox</button>
              <button className="btn-ghost px-2 py-1 text-xs text-slate-400 hover:text-white" onClick={() => setProposal(null)}><Icon name="x" className="h-3 w-3" /></button>
            </div>
          </div>
          <div className="space-y-1 rounded border border-line/60 bg-panel p-2.5 text-xs">
            {proposal.added.length > 0 && <div><span className="font-semibold text-emerald-400">Entram:</span> {proposal.added.join(", ")}</div>}
            {proposal.removed.length > 0 && <div><span className="font-semibold text-rose-400">Saem:</span> {proposal.removed.join(", ")}</div>}
            {proposal.repriced.length > 0 && <div><span className="font-semibold text-amber-400">Preços atualizados:</span> {proposal.repriced.join(", ")}</div>}
            {proposal.expiring.length > 0 && <div><span className="font-semibold text-orange-400">Descontinuados em breve:</span> {proposal.expiring.join(", ")}</div>}
            {!proposal.changed && <div className="text-slate-400">Os modelos configurados já são a melhor escolha sob o teto atual.</div>}
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------ the matrix */}
      <div className={`grid grid-cols-1 gap-3 ${clustersEnabled ? "lg:grid-cols-2 2xl:grid-cols-4" : "lg:grid-cols-2"}`}>
        {activeClusters.map((col) => (
          <div key={col.key} className="space-y-2.5 rounded-lg border border-line/60 bg-raised p-2.5 text-xs">
            <div className="space-y-1 border-b border-line/40 pb-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-100">
                <Icon name={col.icon} className="h-3.5 w-3.5 text-slate-300" />
                {col.label}
              </div>
              <div className="text-[10px] text-slate-400">Loompas: {col.roles.join(", ")}</div>
              {/* the benchmarks the ranking (the lightbulb) weighs for this cluster, from the server */}
              {(() => {
                const w = aa?.profiles.find((p) => p.profile === col.key)?.weights ?? {};
                return Object.keys(w).length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1 pt-0.5 text-[10px]">
                    <Tip text="Os benchmarks da Artificial Analysis que a sugestão (a lâmpada) pesa para este cluster, e quanto cada um vale na nota."><span className="font-sans text-slate-500">Nota:</span></Tip>
                    {Object.entries(w).map(([k, v]) => (
                      <span key={k} className="rounded border border-line px-1 font-mono text-[9px] text-slate-300">{Math.round(v * 100)}% {(BENCH_LABEL[k] ?? k).split(" (")[0]}</span>
                    ))}
                  </div>
                ) : null;
              })()}
            </div>

            <div className="space-y-2.5">
              {TIERS_CONFIG.map((t) => {
                const candidates = cell(col.key, t.key);
                return (
                  <div key={t.key} className="space-y-1.5 rounded-md border border-line/60 bg-raised-hover p-2">
                    <div className="flex items-center justify-between">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span className={`rounded border px-1.5 text-[10px] font-semibold ${t.badgeColor}`}>{t.label}</span>
                        <span className="truncate text-[10px] text-slate-400">{t.sublabel}</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        {aa && aa.entries > 0 && (
                          <button type="button" className="btn-ghost px-1 py-0 text-[11px]"
                            title="Sugestões da Artificial Analysis para este cluster e tier"
                            onClick={() => setAAAt({ cluster: col.key, tier: t.key })}><Icon name="lightbulb" className="h-3.5 w-3.5" /></button>
                        )}
                        <span className="font-mono text-[9px] text-slate-500">{candidates.length}/{MAX_MODELS_PER_TIER}</span>
                        {candidates.length < MAX_MODELS_PER_TIER && (
                          <button
                            type="button"
                            className="btn-ghost px-1 py-0 text-[10px] text-brand hover:text-white"
                            onClick={() => setPickerTarget({ cluster: col.key as ClusterName, tier: t.key, provider: withKeys[0]?.name ?? "openrouter" })}
                          >
                            + modelo
                          </button>
                        )}
                      </div>
                    </div>

                    {candidates.length === 0 ? (
                      <div className="py-2 text-center text-[10px] italic text-slate-500">
                        Nenhum modelo.{" "}
                        <button type="button" className="text-brand hover:underline" onClick={() => setPickerTarget({ cluster: col.key as ClusterName, tier: t.key, provider: withKeys[0]?.name ?? "openrouter" })}>
                          + adicionar
                        </button>
                      </div>
                    ) : (
                      <div className="space-y-1.5">
                        {candidates.map((c, i) => {
                          const info = modelsMap[c.model];
                          const provider = s.providers.find((p) => p.name === c.provider);
                          const unitCeiling = aa?.profiles.find((p) => p.profile === col.key)?.ceiling_unit;
                          const clusterCeil = s.models?.tier1_ceilings?.[col.key] ?? ceiling;
                          const overCeiling = t.key === "tier1" && overCeilingOf(info, col.key, clusterCeil, unitCeiling);
                          const probeKey = `${col.key}:${t.key}:${i}`;
                          const probe = probes[probeKey];
                          return (
                            <CandidateRow
                              key={i} c={c} i={i} last={i === candidates.length - 1} providers={withKeys} provider={provider} info={info}
                              cluster={col.key as ClusterName} mode={t.key === "tier2" ? "value" : "score"} overCeiling={overCeiling}
                              ceilingTip={ceilingText(col.key, clusterCeil, unitCeiling, info)} probe={probe}
                              availList={Boolean(availOf(c.provider))} maker={c.model ? makerOf(c.model) : undefined} defaultRoute="auto"
                              onChange={(patch) => setCandidate(col.key, t.key, i, patch)}
                              onPick={() => setPickerTarget({ cluster: col.key as ClusterName, tier: t.key, index: i, provider: c.provider })}
                              onTest={() => testCell(col.key, t.key, i, c)}
                              onMove={(d) => moveCandidate(col.key, t.key, i, d)}
                              onRemove={() => removeCandidate(col.key, t.key, i)}
                            />
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="border-t border-line/40 pt-2">
              <TrialCard slug={slug} cluster={col.key} clusterLabel={col.label} />
            </div>
          </div>
        ))}
        <ImageClusterCard slug={slug} slots={imageSlots} setSlots={setImageSlots} ceiling={imageCeiling} setCeiling={setImageCeiling} vision={visionSlots} setVision={setVisionSlots} defaultRoute="auto" makerOf={makerOf}
          tools={{
            providers: withKeys, allProviders: s.providers, modelsMap, hasList: (p) => Boolean(availOf(p)), probes,
            onPick: (i) => setPickerTarget({ cluster: "engineering", tier: "tier2", index: i, vision: true, provider: "openrouter" }),
            onTest: (i, c) => testCell("vision", "", i, c),
          }} />
      </div>

      {/* ------------------------------------------------------------ roles */}
      <RolesPanel roles={roles} setRoles={setRoles} tasks={s.role_tasks ?? []} roleTasks={roleTasks} setRoleTasks={setRoleTasks} harness={s.harness} />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line/60 bg-raised p-3">
        <div className="text-xs text-slate-400">
          {others.length > 0 ? (
            <span>Outras fábricas no hub: <strong className="text-slate-300">{others.join(", ")}</strong></span>
          ) : (
            <span>Apenas esta fábrica configurada no hub.</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Tip text={others.length > 0 ? `Salva estes modelos e papéis também em: ${others.join(", ")}.` : "Salva estes modelos e papéis em todas as fábricas do hub."}>
            <button
              type="button"
              className="rounded border border-line bg-raised-hover px-3 py-1.5 text-xs text-slate-300 hover:text-white transition-colors"
              onClick={saveEverywhere}
            >
              Salvar em todas as fábricas
            </button>
          </Tip>
          <button
            type="button"
            className={`rounded px-4 py-1.5 text-xs font-semibold transition-all ${
              dirty
                ? "bg-amber-500 hover:bg-amber-400 text-black shadow-lg shadow-amber-500/25 cursor-pointer font-bold"
                : "bg-slate-800 text-slate-500 cursor-not-allowed opacity-50"
            }`}
            disabled={!dirty || syncing}
            onClick={save}
          >
            Salvar modelos
          </button>
        </div>
      </div>

      {pickerTarget && (
        <ModelPickerModal
          onClose={() => setPickerTarget(null)}
          onSelect={(modelId, prov) => {
            const providerToUse = prov || pickerTarget.provider || "openrouter";
            if (pickerTarget.vision && pickerTarget.index !== undefined) {
              const at = pickerTarget.index;
              setVisionSlots(visionSlots.map((c, j) => (j === at ? { ...c, provider: providerToUse, model: modelId } : c)));
            } else if (pickerTarget.index !== undefined) {
              setCandidate(pickerTarget.cluster, pickerTarget.tier, pickerTarget.index, { model: modelId, provider: providerToUse });
            } else {
              addCandidate(pickerTarget.cluster, pickerTarget.tier, modelId, providerToUse);
            }
            setPickerTarget(null);
          }}
          clusterTarget={pickerTarget.cluster}
          tierTarget={pickerTarget.tier}
          providerTarget={pickerTarget.provider || "openrouter"}
          tier1Ceiling={s.models?.tier1_ceilings?.[pickerTarget.cluster] ?? ceiling}
          tier2Floor={s.models?.tier2_floor ?? 0.75}
          ceilingUnit={aa?.profiles.find((p) => p.profile === pickerTarget.cluster)?.ceiling_unit}
          catalog={catalog}
          clusters={activeClusters}
          availModels={availOf(pickerTarget.provider || "openrouter") ?? s.providers.find((p) => p.name === pickerTarget.provider)?.byok_models ?? []}
          modelsMap={modelsMap}
        />
      )}
    </div>
  );
}

const TIER_OPTIONS = ["tier1", "tier2", "tier3"] as const;

/** One card per Loompa, alphabetical, carrying its default tier and the named calls that do not
 * use it. Only tasks whose profile really differs are declared, so a card stays short. */
function RolesPanel({
  roles,
  setRoles,
  tasks,
  roleTasks,
  setRoleTasks,
  harness,
}: {
  roles: Record<string, string>;
  setRoles: (r: Record<string, string>) => void;
  tasks: RoleTaskInfo[];
  roleTasks: Record<string, string>;
  setRoleTasks: (r: Record<string, string>) => void;
  harness?: Settings["harness"];
}) {
  // ADR-0096: a role the founder's harness session does keeps its tier (it picks the harness's
  // model and effort); the model routes below do not apply to it
  const inHarness = new Set(harness?.enabled ? harness.roles : []);
  const listed = Object.entries(roles)
    .filter(([role]) => !BACKEND_SERVICES.has(role))
    .map(([role, tier]) => ({ role, tier, label: ROLE_DISPLAY[role] ?? role }))
    .sort((a, b) => a.label.localeCompare(b.label, "pt-BR"));

  return (
    <div className="rounded-md border border-line/60 bg-raised p-2.5">
      <div className="mb-2 text-xs font-semibold text-slate-200">
        Loompa → Tier padrão{" "}
        <span className="font-normal text-slate-400">
          — o tier que cada um usa nas tarefas do dia a dia (uma história complexa escala para o Tier 1 sozinha)
        </span>
      </div>
      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
        {listed.map(({ role, tier, label }) => {
          const mine = tasks.filter((t) => t.role === role);
          return (
            <div key={role} className="space-y-1.5 rounded border border-line/60 bg-raised-hover p-1.5 text-xs">
              <label className="flex items-center justify-between gap-2">
                <span className="truncate font-medium text-slate-200">
                  {label}
                  {inHarness.has(role) && (
                    <span
                      className="ml-1.5 rounded bg-violet-900/60 px-1 text-[10px] text-violet-200"
                      title={`Roda na sessão do harness que você abre (Claude Code): o tier escolhe o modelo (${harness?.models[tier] ?? "?"}) e o esforço (${harness?.efforts[tier] ?? "?"}). As rotas de modelos abaixo não valem para este papel.`}
                    >
                      harness · {harness?.models[tier] ?? tier}
                    </span>
                  )}
                </span>
                <select className={select} value={tier} onChange={(e) => setRoles({ ...roles, [role]: e.target.value })}>
                  {TIER_OPTIONS.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </label>
              {mine.map((t) => (
                <label key={t.key} className="flex items-center justify-between gap-2 border-t border-line/30 pt-1.5 pl-2">
                  <span className="min-w-0">
                    <span className="block truncate text-[11px] text-slate-300">↳ {t.label}</span>
                    <span className="block truncate text-[10px] text-slate-500" title={t.hint}>{t.hint}</span>
                  </span>
                  <select
                    className={select}
                    value={roleTasks[t.key] ?? t.tier}
                    onChange={(e) => setRoleTasks({ ...roleTasks, [t.key]: e.target.value })}
                  >
                    {TIER_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                </label>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------- harness

const TIERS = ["tier1", "tier2", "tier3"] as const;

/** ADR-0096 §9: the factory's sessions done by a coding harness the founder opens (Claude Code
 *  now), on his plan's quota. Which roles go there, the model and effort per tier, and how to open
 *  the session: Loompa never starts it. */
function HarnessPanel({ slug, h, onSave, onDirtyChange }: { slug: string; h: HarnessSettings; onSave: (p: SettingsPatch) => Promise<void>; onDirtyChange?: DirtyChangeFn }) {
  const [d, setD] = useState<HarnessSettings>(h);
  const [setup, setSetup] = useState<{ command: string; installed: boolean; binary: string; slash: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const plan = d.plans.find((p) => p.key === d.plan) ?? d.plans[0];
  const keys = ["enabled", "plan", "roles", "session_roles", "models", "efforts", "off_effort", "claim_minutes", "minutes", "worker_minutes"] as const;
  const dirty = keys.some((k) => JSON.stringify(d[k]) !== JSON.stringify(h[k]));
  const save = async () => {
    const patch: HarnessPatch = {};
    for (const k of keys) if (JSON.stringify(d[k]) !== JSON.stringify(h[k])) (patch as Record<string, unknown>)[k] = d[k];
    await onSave({ harness: patch });
  };
  const discard = () => setD(h);
  useEffect(() => { onDirtyChange?.(dirty, save, discard); }, [dirty, d]);
  useEffect(() => { discard(); }, [h]);
  const toggle = (list: string[], r: string) => (list.includes(r) ? list.filter((x) => x !== r) : [...list, r]);
  const label = (r: string) => ROLE_DISPLAY[r] ?? r;
  return (
    <div className="space-y-3">
      <div className="rounded-md border border-violet-800/60 bg-violet-950/30 p-3 text-xs text-slate-300">
        No modo harness, os papéis escolhidos fazem o seu trabalho numa sessão do Claude Code que <b>você</b> abre no terminal,
        na cota do seu plano. O Loompa segue igual: o mesmo fluxo, os mesmos arquivos, os mesmos portões e o painel ao vivo.
        Ele nunca abre a sessão nem usa o seu login: só oferece o trabalho e confere o resultado.
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={d.enabled} onChange={(e) => setD({ ...d, enabled: e.target.checked })} />
        <span className="font-semibold text-slate-200">Ligar o modo harness nesta fábrica</span>
      </label>
      <div className="rounded-md border border-line/60 bg-raised p-2.5">
        <div className="mb-1.5 text-xs font-semibold text-slate-200">Plano</div>
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {d.plans.map((p) => (
            <label key={p.key} className={`flex items-start gap-2 rounded border border-line/60 p-1.5 text-xs ${p.available ? "" : "opacity-50"}`} title={p.note}>
              <input type="radio" name="harness-plan" disabled={!p.available} checked={d.plan === p.key} onChange={() => setD({ ...d, plan: p.key })} />
              <span><span className="font-medium text-slate-200">{p.label}</span><span className="block text-[11px] text-slate-400">{p.note}</span></span>
            </label>
          ))}
        </div>
      </div>
      <div className="rounded-md border border-line/60 bg-raised p-2.5">
        <div className="mb-1.5 text-xs font-semibold text-slate-200">Papéis feitos pela sessão <span className="font-normal text-slate-400">— os outros seguem nas rotas de modelos</span></div>
        <div className="grid grid-cols-2 gap-1 sm:grid-cols-3">
          {d.all_roles.map((r) => (
            <label key={r} className="flex items-center gap-1.5 text-xs">
              <input type="checkbox" checked={d.roles.includes(r)} onChange={() => setD({ ...d, roles: toggle(d.roles, r) })} />
              <span className="text-slate-200">{label(r)}</span>
              {d.roles.includes(r) && r !== "worker" && (
                <button type="button" className="ml-auto rounded bg-raised-hover px-1 text-[10px] text-slate-400" title="Sessão de trabalho: o mesmo subagente segue nas rodadas da etapa. Chamada curta: um subagente novo para cada chamada, que nunca enche a sessão principal."
                  onClick={() => setD({ ...d, session_roles: toggle(d.session_roles, r) })}>
                  {d.session_roles.includes(r) ? "subagente" : "curta"}
                </button>
              )}
            </label>
          ))}
        </div>
      </div>
      <div className="rounded-md border border-line/60 bg-raised p-2.5">
        <div className="mb-1.5 text-xs font-semibold text-slate-200">Modelo e esforço por tier <span className="font-normal text-slate-400">— o tier de cada papel continua em "Modelos e papéis"</span></div>
        <table className="text-xs">
          <tbody>
            {TIERS.map((t) => (
              <tr key={t}>
                <td className="pr-3 text-slate-300">{t}</td>
                <td className="pr-2"><select className={select} value={d.models[t] ?? ""} onChange={(e) => setD({ ...d, models: { ...d.models, [t]: e.target.value } })}>{plan.models.map((m) => <option key={m}>{m}</option>)}</select></td>
                <td><select className={select} value={d.efforts[t] ?? ""} onChange={(e) => setD({ ...d, efforts: { ...d.efforts, [t]: e.target.value } })}>{plan.efforts.map((m) => <option key={m}>{m}</option>)}</select></td>
              </tr>
            ))}
            <tr>
              <td className="pr-3 pt-1 text-slate-300" title="Um papel com o raciocínio desligado (worker.thinking_off, schedule.thinking_off_roles): o harness não tem 'desligado', então usa este esforço">sem raciocínio</td>
              <td />
              <td className="pt-1"><select className={select} value={d.off_effort} onChange={(e) => setD({ ...d, off_effort: e.target.value })}>{plan.efforts.map((m) => <option key={m}>{m}</option>)}</select></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div className="rounded-md border border-line/60 bg-raised p-2.5 text-xs">
        <div className="mb-1.5 font-semibold text-slate-200">Tempos</div>
        <div className="flex flex-wrap gap-3">
          <label>Sem sessão, desistir em <input type="number" min={1} className={`${select} w-16`} value={d.claim_minutes} onChange={(e) => setD({ ...d, claim_minutes: Number(e.target.value) })} /> min</label>
          <label>Sessão de um papel até <input type="number" min={1} className={`${select} w-16`} value={d.minutes} onChange={(e) => setD({ ...d, minutes: Number(e.target.value) })} /> min</label>
          <label>Tarefa do Worker até <input type="number" min={5} className={`${select} w-16`} value={d.worker_minutes} onChange={(e) => setD({ ...d, worker_minutes: Number(e.target.value) })} /> min</label>
        </div>
      </div>
      <div className="rounded-md border border-line/60 bg-raised p-2.5 text-xs">
        <div className="mb-1.5 font-semibold text-slate-200">Abrir a sessão</div>
        <ol className="ml-4 list-decimal space-y-1 text-slate-300">
          <li>Salve esta página com o modo ligado.</li>
          <li>Gere os arquivos da sessão (ficam em <code>.loompa/harness/</code>, fora do código do produto).</li>
          <li>No seu terminal, rode o comando abaixo e, na sessão, digite <code>/mcp__loompa__run</code>. Deixe a sessão aberta enquanto a fábrica trabalha.</li>
          <li>Para conduzir pela sessão: <code>/mcp__loompa__sprint</code> (reunião de sprint) e <code>/mcp__loompa__founder</code> (status e caixa de entrada).</li>
        </ol>
        <button type="button" className="btn-primary mt-2 px-2 py-1 text-xs" disabled={busy}
          onClick={async () => { setBusy(true); try { setSetup(await api.harnessSetup(slug)); } finally { setBusy(false); } }}>
          Gerar arquivos da sessão
        </button>
        {setup && (
          <div className="mt-2 space-y-1">
            {!setup.installed && <p className="text-amber-300">O comando <code>{setup.binary}</code> não foi encontrado nesta máquina: instale o Claude Code antes.</p>}
            <pre className="whitespace-pre-wrap break-all rounded bg-ink p-2 text-[11px] text-slate-200">{setup.command}</pre>
          </div>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------- budget

function BudgetPanel({ s, onSave, onDirtyChange }: { s: Settings; onSave: (p: SettingsPatch) => Promise<void>; onDirtyChange?: DirtyChangeFn }) {
  const [b, setB] = useState(s.budget);
  const [par, setPar] = useState(s.schedule.max_parallel);

  const dirty = JSON.stringify(b) !== JSON.stringify(s.budget) || par !== s.schedule.max_parallel;

  const save = async () => {
    await onSave({ budget: b, max_parallel: par });
  };

  const discard = () => {
    setB(s.budget);
    setPar(s.schedule.max_parallel);
  };

  useEffect(() => {
    onDirtyChange?.(dirty, save, discard);
  }, [dirty, b, par]);

  useEffect(() => {
    discard();
  }, [s]);

  const periodWord = b.period === "weekly" ? "semana" : "mês";

  return (
    <div className="max-w-3xl space-y-4">
      <div className="space-y-3 rounded-lg border border-line/60 bg-raised p-3">
        <div className="font-semibold text-slate-100">Teto de gastos</div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block text-xs text-slate-400">
            Período
            <select className={`${select} mt-1 w-full`} value={b.period} onChange={(e) => setB({ ...b, period: e.target.value as BudgetPeriod })}>
              <option value="weekly">semanal (segunda a domingo)</option>
              <option value="monthly">mensal</option>
            </select>
          </label>
          <label className="block text-xs text-slate-400">
            Teto por {periodWord} (US$)
            <input type="number" min={0} step={1} className={`${input} mt-1`} value={b.cap_usd} onChange={(e) => setB({ ...b, cap_usd: Number(e.target.value) })} />
          </label>
        </div>
        <label className="block text-xs text-slate-400">
          Quando uma história para por custo
          <select className={`${input} mt-1`} value={b.story_percentile ?? 0.9} onChange={(e) => setB({ ...b, story_percentile: Number(e.target.value) })}>
            <option value={0.8}>acima de 8 em cada 10 parecidas (percentil 80: para mais vezes)</option>
            <option value={0.9}>acima de 9 em cada 10 parecidas (percentil 90, recomendado)</option>
            <option value={0.95}>acima de 19 em cada 20 parecidas (percentil 95: para menos vezes)</option>
          </select>
          <span className="mt-0.5 block text-[11px] text-slate-500">Comparada com as últimas 30 entregas do mesmo tipo e tamanho; um caso extremo isolado quase não mexe no limite.</span>
        </label>
        <label className="block text-xs text-slate-400">
          Teto por história sem histórico (US$)
          <input type="number" min={0} step={0.5} className={`${input} mt-1`} value={b.story_cap_usd} onChange={(e) => setB({ ...b, story_cap_usd: Number(e.target.value) })} />
          <span className="mt-0.5 block text-[11px] text-slate-500">
            Passou do limite acima, a história para e espera a sua decisão, e no Kanban o custo fica amarelo.
            {b.story_cap_usd > 0
              ? ` Enquanto a fábrica não tem 10 entregas parecidas, vale este teto: US$ ${b.story_cap_usd.toFixed(2)}.`
              : " Sem teto fixo: sem histórico, nenhuma história para por causa do próprio custo."}
          </span>
        </label>
        <label className="block text-xs text-slate-400">
          Avisar ao atingir (fração do teto)
          <input type="number" min={0} max={1} step={0.05} className={`${input} mt-1`} value={b.warn_at_fraction} onChange={(e) => setB({ ...b, warn_at_fraction: Number(e.target.value) })} />
          <span className="mt-0.5 block text-[11px] text-slate-500">
            {Math.round(b.warn_at_fraction * 100)}% do teto (US$ {(b.cap_usd * b.warn_at_fraction).toFixed(2)}) manda um aviso para a Caixa de Entrada.
          </span>
        </label>
      </div>

      <div className="space-y-2 rounded-lg border border-line/60 bg-raised p-3">
        <div className="font-semibold text-slate-100">Se o teto estourar</div>
        {([
          { key: "pause", title: `Pausar a esteira até ${b.period === "weekly" ? "a próxima semana" : "o próximo mês"}`, note: "Nada em andamento é perdido: as histórias guardam o estado e voltam de onde pararam." },
          { key: "tier3", title: "Passar todos os Loompas para o Tier 3 (gratuito)", note: "A fábrica continua entregando, com modelos mais simples, sem custo adicional." },
        ] as const).map((o) => (
          <label key={o.key} className={`flex cursor-pointer gap-2 rounded-md border p-2 text-xs transition-colors ${b.on_exceed === o.key ? "border-brand/60 bg-brand/10" : "border-line/60 bg-raised-hover hover:border-line"}`}>
            <input type="radio" name="on_exceed" className="mt-0.5" checked={b.on_exceed === o.key} onChange={() => setB({ ...b, on_exceed: o.key })} />
            <span>
              <span className="font-medium text-slate-200">{o.title}</span>
              <span className="mt-0.5 block text-slate-400">{o.note}</span>
            </span>
          </label>
        ))}
      </div>

      <label className="block text-xs text-slate-400">
        Histórias em paralelo
        <input type="number" min={1} max={32} className={`${input} mt-1`} value={par} onChange={(e) => setPar(Number(e.target.value))} />
      </label>

      <p className="text-[11px] text-slate-500">
        O custo exato é acompanhado no painel de cada provedor; aqui é uma estimativa por tokens.
      </p>
      <div className="text-right">
        <button className="btn-primary" onClick={() => onSave({ budget: b, max_parallel: par })}>
          Salvar orçamento
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------- suggestion (Artificial Analysis)

const TIER_TITLE: Record<string, string> = {
  tier1: "Tier 1 · melhores dentro do teto",
  tier2: "Tier 2 · custo-benefício acima do piso",
  tier3: "Tier 3 · a partir de US$ 0 (grátis e mais baratos)",
};
const EFFORT_LABEL: Record<string, string> = { "": "–", none: "sem raciocínio" };
const BENCH_LABEL: Record<string, string> = {
  terminalbench_v4_0: "Terminal-Bench v4.0 (agente no terminal)", scicode: "SciCode (código)",
  lcr: "LCR (raciocínio em contexto longo)", tau_banking: "τ-banking (ferramentas seguindo regras)",
  hle: "HLE (raciocínio amplo)",
};
const MIX_LABEL: Record<string, string> = { engineering: "Engenharia", strategy: "Estratégia", routine: "Rotina" };
// the same marks as the cluster cards of the models screen
const PROFILE_ICON: Record<string, IconName> = { general: "puzzle", strategy: "landmark", engineering: "settings", routine: "clipboard" };

const realNote = (calls?: number) =>
  `Em negrito, custo real nesta fábrica: o que ${calls ?? 0} chamadas dos últimos 30 dias custaram por milhão de tokens, no esforço da vaga, com cache e raciocínio. Ordena a lista.`;
const estimateNote = (cache?: boolean) =>
  "Estimativa do custo nesta fábrica: os preços deste modelo na proporção de entrada sem cache, entrada em cache e saída das chamadas daqui " +
  "(de todas as fábricas, enquanto esta não tem as suas), no esforço medido mais próximo do dele" +
  (cache ? ", com o preço de cache que ele publica na OpenRouter. " : "; ele não publica preço de cache, então a entrada em cache entra pelo preço cheio. ") +
  "Não dá para saber quanto este modelo escreveria: um que pense mais que os nossos custará mais. Ordena a lista.";
const AA_NOTE = "Preço da Artificial Analysis: preço de lista com 3 tokens de entrada para 1 de saída, sem cache. Só ordena quando não há como estimar.";

/** A hover note that works in every browser (Safari shows `title` late or not at all inside a
 *  table): shown while the pointer is on the number or the mark, without changing the cursor. */
function Tip({ text, children, wide }: { text: ReactNode; children: ReactNode; wide?: boolean }) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  return (
    <span
      onMouseEnter={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        setAt({ x: Math.min(Math.max(r.left + r.width / 2, 170), window.innerWidth - 170), y: r.top });
      }}
      onMouseLeave={() => setAt(null)}
    >
      {children}
      {at && createPortal(
        <span role="tooltip" style={{ position: "fixed", left: at.x, top: at.y - 6, transform: "translate(-50%, -100%)" }}
          className={`pointer-events-none z-[1000] block w-max ${wide ? "max-w-xl" : "max-w-xs"} whitespace-pre-line rounded-md border border-line bg-ink px-2 py-1 text-left text-[11px] font-normal normal-case leading-snug tracking-normal text-slate-200 shadow-lg`}>
          {text}
        </span>,
        document.body,
      )}
    </span>
  );
}

/** The number that ranks first: real here in bold, estimated here (†), else "–"; AA's 3:1 in
 *  parentheses, in a fixed width so every one of the column stands under the one above. */
function Measured({ basis, first, aa, digits, calls, cache }: { basis?: string; first: number | null | undefined; aa: number | null | undefined; digits: number; calls?: number; cache?: boolean }) {
  const observed = basis === "observed" && first != null;
  const estimate = basis === "estimate" && first != null;
  // left-aligned, the † in a slot of its own: a number with the mark lines up with one without
  return (
    <span className="inline-flex items-baseline whitespace-nowrap">
      <span className="inline-flex w-16 items-baseline">
        {observed ? (
          <Tip text={realNote(calls)}><span className="font-bold">{first!.toFixed(digits)}</span></Tip>
        ) : estimate ? (
          <Tip text={estimateNote(cache)}>{first!.toFixed(digits)}<span className="inline-block w-3 pl-0.5 opacity-70">†</span></Tip>
        ) : (
          <Tip text="Sem custo real nem estimativa desta fábrica: a ordem usa o preço da Artificial Analysis entre parênteses.">–</Tip>
        )}
      </span>
      <span className="inline-block w-16 text-left text-slate-500">
        {aa != null ? <Tip text={AA_NOTE}>({aa.toFixed(digits)})</Tip> : null}
      </span>
    </span>
  );
}

const TASK_MARK: Record<string, string> = { free: "○", real: "●", mixed: "◐", api: "○" };
const usd = (n?: number | null) => (n == null || isNaN(n) ? "–" : n === 0 ? "0.00" : n < 0.01 ? n.toFixed(4) : n.toFixed(3));
const BASIS_NOTE: Record<string, string> = {
  free: "gratuito em algum provedor (custo zero na rota free)",
  real: "● quase todo medido nas fábricas do hub",
  mixed: "◐ meio medido, meio estimativa da API",
  api: "○ quase só estimativa da API, corrigida pelo hub",
};
const taskTip = (p: AAPick, unit: string) => {
  if (p.task_basis === "free" || p.price === 0) {
    const freeProviders = p.free_at && p.free_at.length > 0 ? `\nDisponível em: ${p.free_at.join(", ")}.` : "";
    return `US$ 0.00 por ${unit}. Gratuito em algum provedor (custo zero na rota free).${freeProviders}\nEntre parênteses, o preço por milhão de tokens. Ordena a lista.`;
  }
  const c = p.task_chain;
  const range = p.task_low != null && p.task_high != null ? `Faixa provável: US$ ${usd(p.task_low)} a US$ ${usd(p.task_high)}; estreita conforme o modelo é usado.` : "";
  const basis = BASIS_NOTE[p.task_basis ?? ""] ?? "";
  if (!c || c.price_1m == null) return [`US$ por ${unit}. ${basis}`, range, "Entre parênteses, o preço por milhão de tokens: só consulta. Ordena a lista."].filter(Boolean).join("\n");
  const tokens = `${Math.round(c.tokens_call ?? 0).toLocaleString("pt-BR")} tokens por chamada (${c.tokens_source === "hub" ? "média do hub" : "padrão, até o hub ter a sua"})`;
  const prior = `estimativa da API: US$ ${(c.price_1m ?? 0).toFixed(2)}/1M × ${tokens} × correção ${(c.factor ?? 1).toFixed(2)} = US$ ${usd(c.prior_call)}`;
  const real = c.real_call != null ? `medido: US$ ${usd(c.real_call)} em ${c.real_calls ?? 0} chamadas` : "ainda não medido";
  const call = `• Por chamada: ${prior}; ${real}. Juntos (o medido pesa mais quanto mais chamadas): US$ ${usd(c.call)}.`;
  const lines = unit === "tarefa" && c.cpt != null
    ? [
        `US$ ${usd(p.task_usd ?? 0)} por tarefa = US$ ${usd(c.call)} por chamada × ${c.cpt.toLocaleString("pt-BR")} chamadas por tarefa.`,
        call,
        `• Chamadas por tarefa: média do hub ${c.hub_cpt?.toLocaleString("pt-BR") ?? "—"}; ${c.real_cpt != null ? `este modelo, ${c.real_cpt.toLocaleString("pt-BR")} em ${Math.round(c.real_tasks ?? 0)} tarefas entregues` : "este modelo ainda sem tarefas entregues"}. Juntos: ${c.cpt.toLocaleString("pt-BR")}.`,
      ]
    : [`US$ ${usd(p.task_usd ?? 0)} por chamada.`, call];
  return [...lines, basis, range, "Entre parênteses, o preço por milhão de tokens: só consulta. Ordena a lista."].filter(Boolean).join("\n");
};

/** ADR-0066: the number that ranks, US$ per unit with how much of it was measured here; the
 *  per-million price in parentheses, in fixed widths so the column lines up. */
function UnitCost({ p, unit, value }: { p: AAPick; unit: string; value?: boolean }) {
  const basis = p.task_basis || "";
  const n = value ? p.task_value : p.task_usd;
  const shown = n == null ? "–" : value ? Math.round(n).toLocaleString("pt-BR") : usd(n);
  const tip = !basis ? "Sem preço para estimar." : value
    ? `Pontos de nota por dólar gasto por ${unit}. ${taskTip(p, unit)}`
    : taskTip(p, unit);
  const per = value ? p.value : p.price;
  return (
    <span className="inline-flex items-baseline whitespace-nowrap">
      <span className={`inline-flex items-baseline ${value ? "w-20" : "w-36"} ${basis === "real" ? "font-bold" : ""}`}>
        <Tip text={tip}>
          <span className="inline-block w-3 opacity-70">{TASK_MARK[basis] ?? ""}</span>{shown}
          {!value && p.task_low != null && p.task_high != null && (
            <span className="pl-1 text-[10px] text-slate-500">{usd(p.task_low)}–{usd(p.task_high)}</span>
          )}
        </Tip>
      </span>
      <span className="inline-block w-16 text-left text-slate-500">
        {per != null && !isNaN(per) ? <Tip text="Por milhão de tokens (real ou estimado aqui): não mede quanto o modelo gasta numa tarefa; só consulta.">({value ? Math.round(per) : per.toFixed(2)})</Tip> : null}
      </span>
    </span>
  );
}

/** The score that ranks: the AA score moved by what the model delivered here, the AA one beside. */
function ScoreCell({ p }: { p: AAPick }) {
  const moved = p.score_aa != null && Math.abs(p.score - p.score_aa) >= 0.1;
  const w = Math.round((p.quality_weight ?? 0) * 100);
  const tip = moved
    ? `Nota que ordena: a da Artificial Analysis (${p.score_aa != null ? p.score_aa.toFixed(1) : "—"}) movida pelo que o modelo entregou aqui (taxa de etapas concluídas contra a média do hub), com peso ${w}%.`
    : "Nota da Artificial Analysis com os benchmarks deste cluster; a fábrica ainda não tem etapas julgadas suficientes deste modelo para movê-la.";
  const outside = Object.entries(p.sources ?? {});
  const from = outside.length
    ? "\n\nEstimado, já na escala da Artificial Analysis:\n" + outside.map(([b, s]) => {
        const ev = p.evidence?.[b];
        const counts = ev != null && !["tbench", "tau"].includes(s) ? ` (conta ${Math.round(ev * 100)}% na cobertura)` : "";
        return `• ${(BENCH_LABEL[b] ?? b).split(" (")[0]}: ${SOURCE_LABEL[s] ?? s}${counts}`;
      }).join("\n")
    : "";
  return (
    <Tip text={tip + from}>
      {p.score != null ? p.score.toFixed(1) : "—"}
      {moved && p.score_aa != null && <span className="pl-1 text-[10px] text-slate-500">({p.score_aa.toFixed(1)})</span>}
      {outside.length > 0 && <span className="text-slate-500">†</span>}
    </Tip>
  );
}

const HYBRID_SOURCE: Record<string, string> = {
  tbench: "Terminal-Bench",
  tau: "τ-bench",
  "or:coding_index": "índice de programação",
  "or:agentic_index": "índice de agente",
  "aafree:intelligence": "índice de inteligência",
  "aafree:engineering": "índice de engenharia",
  "aafree:strategy": "índice de estratégia",
  "epoch:gpqa": "GPQA",
  "epoch:aime": "AIME",
  "epoch:critpt": "CritPt",
};

const SOURCE_LABEL: Record<string, string> = {
  tbench: "ranking oficial do Terminal-Bench",
  tau: "ranking oficial do τ-bench",
  "or:coding_index": "índice de programação da Artificial Analysis",
  "or:agentic_index": "índice de agente da Artificial Analysis",
  "aafree:intelligence": "índice de inteligência da Artificial Analysis",
  "aafree:engineering": "índice de engenharia da Artificial Analysis",
  "aafree:strategy": "índice de estratégia da Artificial Analysis",
  "epoch:gpqa": "GPQA Diamond (Epoch AI)",
  "epoch:aime": "OTIS Mock AIME (Epoch AI)",
  "epoch:critpt": "CritPt (Epoch AI)",
};

const LEGEND: [string, string][] = [
  ["●", "custo por tarefa quase todo medido nas fábricas do hub (80% ou mais)"],
  ["◐", "custo por tarefa meio medido, meio estimativa da API"],
  ["○", "custo por tarefa quase só da estimativa da API, corrigida pelo hub"],
  ["a–b", "a faixa em que o custo provavelmente está; estreita conforme o modelo é usado"],
  ["( )", "na nota: a da Artificial Analysis antes do que o modelo entregou aqui; no custo: o preço por milhão de tokens, só consulta"],
  ["$/un.", "custo por tarefa (Engenharia, Geral) ou por chamada (Estratégia, Rotina: não têm tarefas); a conta, passo a passo, no hover"],
  ["*", "na nota: um benchmark não medido, substituído pelo Índice de Inteligência do modelo"],
  ["†", "na nota: um benchmark estimado por outra fonte (ranking oficial, índice ou Epoch AI), levado à escala da Artificial Analysis; conta na cobertura o quanto a fonte a acompanha"],
  ["*", "na casa: amostra pequena, menos de 8 etapas"],
  ["cinza", "na casa: sem etapas neste tier, a taxa geral dos papéis do perfil; com °, medido só em outro papel"],
  ["⚠", "na casa: bem abaixo do melhor modelo deste papel (só consulta); em negrito, um bom resultado"],
  ["amarelo", "a coluna que ordena o tier: a nota nos tiers 1 e 3, nota/$ no tier 2"],
  ["—", "a fonte não informa"],
];

function AALegend() {
  return (
    <div className="rounded-lg border border-line/60 bg-raised p-3 text-[11px] text-slate-400">
      <div className="mb-1 font-semibold text-slate-300">Legenda</div>
      <div className="grid gap-x-4 gap-y-0.5 sm:grid-cols-2">
        {LEGEND.map(([mark, text]) => (
          <div key={mark} className="flex gap-2"><span className={`w-14 flex-shrink-0 text-center font-mono ${mark === "amarelo" ? "text-amber-300" : mark === "cinza" ? "text-slate-500" : mark === "negrito" ? "font-bold text-slate-200" : "text-slate-200"}`}>{mark}</span><span>{text}</span></div>
        ))}
      </div>
    </div>
  );
}

const HOUSE_ROLE: Record<string, string> = { worker: "Programador", ux: "UX", architect: "Arquiteto", analyst: "Analista" };
const HOUSE_STEP: Record<string, string> = { worker: "tarefas concluídas", ux: "rodadas de tela aprovadas", architect: "planos aprovados de primeira", analyst: "relatórios aprovados" };

/** Steps a model did: a step two models shared counts for each by its share of the calls, so a
 * model with only a share of one shows "<1", never a fraction like 0.1. */
const steps = (n: number) => (n < 1 ? "<1" : String(Math.round(n)));

const HOUSE_TIER: Record<string, string> = { tier1: "tier 1", tier2: "tier 2", tier3: "tier 3", vision: "visão" };
const rate = (done: number, n: number) => `${Math.round((done / n) * 100)}% de ${steps(n)}`;

/** The house record (information only): the rate of the profile's roles at this table's tier;
 *  with no step at this tier, their overall rate in grey; measured only in other roles, those in
 *  grey with a "°". Every role at every tier, and the overall rate, are in the hover. */
function HouseCell({ house, roles, tier }: { house?: AAPick["house"]; roles?: string[]; tier: string }) {
  const rows = Object.entries(house ?? {}).filter(([, h]) => h.tasks > 0);
  if (rows.length === 0) return <Tip text="Nenhuma etapa julgada deste modelo nas fábricas do hub nos últimos 30 dias."><span className="text-slate-500">—</span></Tip>;
  const sum = (list: typeof rows, pick: (h: AAHouse) => [number, number]) =>
    list.reduce((a, [, h]) => { const [n, d] = pick(h); return { n: a.n + n, d: a.d + d }; }, { n: 0, d: 0 });
  const overall = (h: AAHouse): [number, number] => [h.tasks, (h.done_rate ?? 0) * h.tasks];
  const own = rows.filter(([r]) => (roles ?? []).includes(r));
  const atTier = sum(own, (h) => [h.tiers?.[tier] ?? 0, h.tiers_done?.[tier] ?? 0]);
  const ownAll = sum(own, overall);
  const every = sum(rows, overall);
  const [kind, shown] = atTier.n >= 1 ? ["tier", atTier] as const : ownAll.n > 0 ? ["own", ownAll] as const : ["other", every] as const;
  const flagged = own.some(([, h]) => h.flagged);
  const lines = rows.map(([role, h]) => {
    const tiers = Object.keys(h.tiers ?? {}).sort().filter((t) => (h.tiers![t] ?? 0) > 0)
      .map((t) => `${HOUSE_TIER[t] ?? t} ${rate(h.tiers_done?.[t] ?? 0, h.tiers![t])}`);
    const near = h.approx && h.openrouter_id ? ` (medido como ${h.openrouter_id}, uma versão que o benchmark não lista)` : "";
    return `• ${HOUSE_ROLE[role] ?? role}, ${HOUSE_STEP[role] ?? role}: ${[...tiers, `geral ${rate((h.done_rate ?? 0) * h.tasks, h.tasks)}`].join(" · ")}${h.flagged ? " · bem abaixo do melhor deste papel no mesmo tier" : ""}${near}`;
  });
  const names = (roles ?? []).map((r) => HOUSE_ROLE[r] ?? r).join(" e ");
  const head = kind === "tier"
    ? `Na célula: ${names}, só as etapas no ${HOUSE_TIER[tier] ?? tier}.`
    : kind === "own"
      ? `Na célula, em cinza: ${names} sem etapas no ${HOUSE_TIER[tier] ?? tier}; a taxa geral desses papéis.`
      : `Na célula, em cinza com °: medido só em outros papéis${names ? ` (este perfil julga ${names})` : " (este perfil não tem etapas julgadas)"}.`;
  const tip = [
    "Etapas que deram certo nas fábricas do hub, últimos 30 dias (só consulta, não muda a ordem):",
    ...lines,
    rows.length > 1 ? `• Geral, todos os papéis: ${rate(every.d, every.n)}` : "",
    head,
    shown.n < 8 ? "* amostra pequena, menos de 8 etapas." : "",
    "Uma etapa feita por dois modelos conta para cada um pela parte das chamadas.",
  ].filter(Boolean).join("\n");
  const good = kind === "tier" && shown.n >= 8 && !flagged;
  return (
    <span className={`whitespace-nowrap ${good ? "font-bold" : ""}`}>
      <Tip text={tip}>
        <span className={kind !== "tier" ? "text-slate-500" : flagged ? "text-amber-300" : ""}>
          {flagged && kind === "tier" ? "⚠ " : ""}{rate(shown.d, shown.n)}{shown.n < 8 ? "*" : ""}{kind === "other" ? "°" : ""}
        </span>
      </Tip>
    </span>
  );
}

/** The providers that serve a pick, one button each (plan 25.8): OpenRouter, the flat plan and the
 *  makers whose own id is known. Without `onUse` they are labels only. */
function RouteButtons({ p, onUse }: { p: AAPick; onUse?: (p: AAPick, r: AARoute) => void }) {
  return <Routes routes={p.routes ?? []} onUse={onUse ? (r) => onUse(p, r) : undefined} />;
}

const money = (v: number) => (v === 0 ? "0" : v < 0.01 ? v.toFixed(4) : v.toFixed(3));

/** What each route costs per unit, cheapest first (Founder, 10/11): a flat plan's route against
 *  the model's monthly limit (how much of the month one unit takes), the others against the plan's
 *  price, or the month's budget when the factory has no plan. */
function RouteCosts({ routes }: { routes: AARoute[] }) {
  const priced = routes.filter((r) => r.task_usd != null);
  if (priced.length === 0) return null;
  const unit = priced[0].unit ?? "tarefa";
  const basis = priced.find((r) => r.basis)?.basis;
  const table = (
    <span className="block space-y-1">
      <span className="block font-semibold text-slate-100">Custo por {unit}, do mais barato ao mais caro</span>
      <table className="text-[10px]">
        <thead className="text-slate-500"><tr>
          <th className="pr-2 text-left font-normal">provedor</th>
          <th className="pr-2 text-right font-normal">US$/M entrada · cache · saída</th>
          <th className="pr-2 text-right font-normal">comparado com</th>
          <th className="pr-2 text-right font-normal">US$/{unit}</th>
          <th className="pr-2 text-right font-normal">% por {unit}</th>
          <th className="text-right font-normal">{unit}s/mês</th>
        </tr></thead>
        <tbody>
          {priced.map((r) => (
            <tr key={r.provider} className="border-t border-line/40">
              <td className="pr-2">{r.label}</td>
              <td className="pr-2 text-right tabular-nums">{r.price ? `${r.price.input} · ${r.price.cached} · ${r.price.output}` : "—"}</td>
              <td className="pr-2 text-right">{r.plan ? `limite US$ ${r.plan.limit_usd} do modelo (plano US$ ${r.plan.price_usd})` : r.basis ? `US$ ${r.basis.usd} (${r.basis.kind === "plan" ? "preço do plano" : r.basis.label})` : "—"}</td>
              <td className="pr-2 text-right tabular-nums">{money(r.task_usd!)}</td>
              <td className="pr-2 text-right tabular-nums">{r.share != null ? `${(r.share * 100).toFixed(2)}%` : "—"}</td>
              <td className="text-right tabular-nums">{r.share ? Math.floor(1 / r.share).toLocaleString("pt-BR") : r.share === 0 ? "∞" : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <span className="block text-slate-400">
        {basis?.kind === "plan"
          ? `No plano, a ${unit} custa o preço de lista × US$ do plano ÷ limite do modelo. Fora dele, o custo por ${unit} que a fábrica calcula é comparado com os US$ ${basis.usd} do plano: a mesma régua para os dois.`
          : `Sem plano cadastrado: cada provedor é comparado com o orçamento do mês (US$ ${basis?.usd ?? "—"}).`}
        {priced.some((r) => r.plan) ? " O OpenCode Go cobra o dobro em horário de pico (dias úteis, 01h-04h e 06h-10h UTC); a conta usa o preço normal." : ""}
      </span>
    </span>
  );
  return (
    <Tip text={table} wide>
      <span aria-label="Custo por provedor" className="flex h-6 w-5 items-center justify-center text-slate-500 hover:text-slate-200">
        <Icon name="wallet" className="h-3.5 w-3.5" />
      </span>
    </Tip>
  );
}

/** One small square per provider (with its key) that serves a suggestion, in the settings' order;
 *  the same in every cluster, the image one included (Founder, 06/11). */
function Routes({ routes, onUse, useTip }: { routes: AARoute[]; onUse?: (r: AARoute) => void; useTip?: (r: AARoute) => string }) {
  if (routes.length === 0) return <span className="text-[10px] text-slate-500"><Tip text="Nenhum provedor com chave serve este modelo: configure a chave em Provedores e chaves.">—</Tip></span>;
  return (
    <span className="flex flex-wrap items-center gap-1">
      <RouteCosts routes={routes} />
      {routes.map((r) => {
        // only the provider's mark, in a small square: the name is in the hover (Founder, 06/11)
        const tip = `${r.label}: ${r.model}${r.keyed ? "" : " · sem chave nesta fábrica"}`;
        const square = `flex h-6 w-6 items-center justify-center rounded border border-line ${r.keyed ? "" : "opacity-50"}`;
        return onUse ? (
          <Tip key={r.provider} text={useTip ? useTip(r) : `${r.label}: põe ${r.model} como 1º desta vaga, com o esforço fixo${r.keyed ? "" : ". Falta a chave dele: sem ela, a vaga pula este modelo"}`}>
            <button type="button" aria-label={`Usar pela ${r.label}`} className={`${square} hover:bg-line`} onClick={() => onUse(r)}>
              <ProviderIcon provider={r.provider} className="h-3.5 w-3.5" />
            </button>
          </Tip>
        ) : (
          <Tip key={r.provider} text={tip}>
            <span aria-label={r.label} className={square}><ProviderIcon provider={r.provider} className="h-3.5 w-3.5" /></span>
          </Tip>
        );
      })}
    </span>
  );
}

/** One tier of the Artificial Analysis ranking (ADR-0025): the same table in the popup of a slot and
 *  in the Benchmark tab. `onUse` adds the "usar" column (the popup only). */
function AATable({ picks, onUse, tier, unit = "tarefa", ceilingUnit }: { picks: AAPick[]; onUse?: (p: AAPick, r: AARoute) => void; tier: string; unit?: string; ceilingUnit?: number | null }) {
  const [showAll, setShowAll] = useState(false);
  // the column that orders the tier is yellow: the score in tier 1, points per dollar in 2, cost in 3
  const byValue = tier === "tier2";
  const byCost = tier === "tier3";
  const scoreColor = tier === "tier1" ? "text-amber-300" : "text-slate-100";
  const costColor = byCost ? "text-amber-300" : "text-slate-300";
  const valueColor = byValue ? "text-amber-300" : "text-slate-100";
  if (picks.length === 0) return <p className="text-xs text-slate-400">Nenhuma sugestão para este tier.</p>;
  const displayed = showAll ? picks : picks.slice(0, 10);
  return (
    <div className="space-y-1.5">
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="text-left text-[10px] text-slate-500">
            <tr>
              <th className="py-1 pr-2">#</th><th className="pr-2">modelo</th><th className="pr-2">esforço</th><th className="pr-2"><Tip text="A nota que ordena: os benchmarks deste cluster, movida pelo que o modelo entregou aqui quando há etapas julgadas; entre parênteses, a da Artificial Analysis.">nota (AA)</Tip></th>
              <th className="pr-2"><Tip text={`US$ por ${unit}: ● medido aqui, ◐ meio a meio, ○ estimativa da API corrigida pelo hub, com a faixa provável. Entre parênteses, US$ por milhão de tokens. Passe o mouse num valor para ver a conta, passo a passo.${unit === "chamada" ? " Este perfil não tem tarefas: planos, specs e reuniões são chamadas soltas." : ""}${ceilingUnit != null ? ` O teto do tier 1, na mesma unidade: US$ ${usd(ceilingUnit)}.` : ""}`}>{`US$/${unit} ($/M)`}{ceilingUnit != null && <span className="pl-1 font-normal text-amber-300/80">· teto {usd(ceilingUnit)}</span>}</Tip></th>
              <th className="pr-2"><Tip text={`Pontos de nota por dólar gasto por ${unit}; entre parênteses, por dólar do milhão de tokens.`}>nota/$ ($/M)</Tip></th>
              <th className="pr-2 text-right"><Tip text="Velocidade de saída medida pela Artificial Analysis (mediana, tokens por segundo); — quando ela não informa.">tok/s</Tip></th>
              <th className="pr-2"><Tip text="Só consulta, não muda a ordem: quantas etapas julgadas deram certo com este modelo (tarefa concluída, plano aprovado, tela aprovada, relatório aprovado), nos papéis deste perfil e neste tier. Passe o mouse para ver cada papel em cada tier e a taxa geral.">na casa</Tip></th><th className="pr-2"><Tip text={onUse ? "Um botão por provedor que serve este modelo: clique no que deve atender a vaga. Apagado = a fábrica ainda não tem a chave dele." : "Os provedores que servem este modelo."}>{onUse ? "usar em" : "provedores"}</Tip></th>
            </tr>
          </thead>
          <tbody>
            {displayed.map((p, i) => (
              <tr key={p.aa_id} className="border-t border-line/50">
                <td className="py-1 pr-2 font-mono text-slate-500">{i + 1}</td>
                <td className="pr-2 text-slate-100">{p.name}</td>
                <td className="pr-2 text-slate-300">{EFFORT_LABEL[p.effort] ?? p.effort}</td>
                <td className={`pr-2 font-mono ${scoreColor}`}><ScoreCell p={p} />{(p.filled?.length ?? 0) > 0 ? <span className="text-slate-500"> <Tip text={`Sem medição em ${p.filled!.map((b) => (BENCH_LABEL[b] ?? b).split(" (")[0]).join(", ")}: no lugar entrou o Índice de Inteligência da Artificial Analysis do próprio modelo.`}>*</Tip></span> : null}</td>
                <td className={`pr-2 font-mono ${costColor}`}><UnitCost p={p} unit={unit} /></td>
                <td className={`pr-2 font-mono ${valueColor}`}><UnitCost p={p} unit={unit} value /></td>
                <td className="pr-2 text-right font-mono text-slate-300">{p.speed ? Math.round(p.speed) : "—"}</td>
                <td className="pr-2 text-slate-300"><HouseCell house={p.house} roles={p.house_roles} tier={tier} /></td>
                <td className="pr-2">
                  <RouteButtons p={p} onUse={onUse} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {picks.length > 10 && (
        <div className="pt-1 text-center">
          <button
            type="button"
            className="inline-flex items-center gap-1 text-[11px] font-medium text-brand hover:underline"
            onClick={() => setShowAll(!showAll)}
          >
            {showAll ? (
              <>▲ Mostrar apenas o top 10</>
            ) : (
              <>▼ Exibir ranking completo ({picks.length} modelos avaliados)</>
            )}
          </button>
        </div>
      )}
    </div>
  );
}

function aaDate(data: AASuggestion): string {
  const d = data.fetched_at ? new Date(data.fetched_at * 1000).toLocaleDateString("pt-BR") : null;
  return (d ? `Dados de ${d}` : "Sem dados ainda") + (data.stale && d ? " (desatualizados: atualizam ao ligar o motor)" : "");
}

function Weights({ prof }: { prof: AASuggestion["profiles"][number] }) {
  return (
    <div className="flex flex-wrap gap-1 text-[10px]">
      {Object.entries(prof.weights).map(([k, w]) => (
        <span key={k} className="rounded border border-line px-1.5 py-0.5 text-slate-300">{BENCH_LABEL[k] ?? k} {Math.round(w * 100)}%</span>
      ))}
      {Object.keys(prof.mix ?? {}).length > 0 && (
        <span className="px-1 text-slate-400">· pesado pelo trabalho da fábrica: {Object.entries(prof.mix).map(([k, v]) => `${MIX_LABEL[k] ?? k} ${Math.round(v * 100)}%`).join(", ")}</span>
      )}
    </div>
  );
}

function tierNote(data: AASuggestion, tier: string, floor?: number, prof?: AAProfile): string {
  if (tier === "tier1") return prof?.ceiling_unit != null
    ? `Os melhores com custo até US$ ${prof.ceiling_unit.toFixed(prof.ceiling_unit < 0.1 ? 4 : 3)} por ${prof.unit} (US$ ${data.ceiling.toFixed(2)}/milhão convertido).`
    : `Os melhores com preço até US$ ${data.ceiling.toFixed(2)}/milhão de tokens.`;
  if (tier === "tier2") return `Pelo menos ${Math.round(data.floor_share * 100)}% da nota do melhor do tier 1 (${floor ?? "?"}), pelo custo-benefício por ${prof?.unit ?? "tarefa"}; dois vizinhos só trocam de lugar quando a diferença passa das faixas.`;
  return "Ordenados por menor custo a partir de US$ 0 (grátis no topo); em empate de custo, decide pela nota do cluster.";
}

/** ADR-0025: the first five Artificial Analysis picks for one tier of one cluster, opened from that
 *  tier's header and closed by a click outside; "usar" puts the pick first in the tier with the
 *  effort fixed (saved with the screen). The ten best, and the refresh, are in the Benchmark tab. */
function SuggestPopup({ data, cluster, tier, onUse, onClose }: {
  data: AASuggestion; cluster: string; tier: string;
  onUse: (cluster: string, tier: string, p: AAPick, r: AARoute) => void; onClose: () => void;
}) {
  const prof = data.profiles.find((p) => p.profile === cluster);
  const picks: AAPick[] = prof ? ((prof as unknown as Record<string, AAPick[]>)[tier] ?? []).slice(0, 5) : [];
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="w-full max-w-4xl space-y-2 rounded-lg border border-line bg-panel p-3 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5 font-semibold text-slate-100"><Icon name="lightbulb" className="h-3.5 w-3.5" />{PROFILE_ICON[cluster] && <Icon name={PROFILE_ICON[cluster]} className="h-3.5 w-3.5" />} {prof?.label ?? cluster} · {TIER_TITLE[tier] ?? tier}</div>
            <div className="text-[11px] text-slate-400">{aaDate(data)} · {data.entries} modelos avaliados · {data.attribution}</div>
          </div>
          <button className="btn-ghost px-2 py-0 text-xs" onClick={onClose}><Icon name="x" className="h-3 w-3" /></button>
        </div>
        {prof && <Weights prof={prof} />}
        <p className="text-[11px] text-slate-400">
          {tierNote(data, tier, prof?.floor, prof)} A escolha e a chave são suas; “usar” põe o modelo como 1º desta vaga, com o esforço fixo.
        </p>
        <AATable picks={picks} tier={tier} unit={prof?.unit} ceilingUnit={tier === "tier1" ? prof?.ceiling_unit : null} onUse={(p, r) => onUse(cluster, tier, p, r)} />
        <p className="text-[10px] text-amber-300/80">{data.price_note}</p>
        <AALegend />
      </div>
    </div>
  );
}

/** ADR-0025: the whole Artificial Analysis ranking, every cluster whatever the factory uses, ten per
 *  tier; the price ceiling that bounds tier 1 is set here, and the benchmark is refreshed here. */
function BenchmarkPanel({
  slug,
  s,
  onSave,
  onDirtyChange,
}: {
  slug: string;
  s: Settings;
  onSave: (p: SettingsPatch) => Promise<void>;
  onDirtyChange?: DirtyChangeFn;
}) {
  const [data, setData] = useState<AASuggestion | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const baseCeiling = s.models?.tier1_ceiling ?? 1.25;
  const initialCeilings: Record<string, number> = useMemo(() => ({
    strategy: s.models?.tier1_ceilings?.strategy ?? baseCeiling,
    engineering: s.models?.tier1_ceilings?.engineering ?? baseCeiling,
    routine: s.models?.tier1_ceilings?.routine ?? baseCeiling,
    general: s.models?.tier1_ceilings?.general ?? baseCeiling,
  }), [s.models?.tier1_ceiling, s.models?.tier1_ceilings, baseCeiling]);

  const [clusterCeilings, setClusterCeilings] = useState<Record<string, number>>(initialCeilings);

  const load = () => api.modelsAA(slug).then(setData).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, [slug]);
  useEffect(() => { setClusterCeilings(initialCeilings); }, [initialCeilings]);

  const refresh = async () => {
    setBusy(true); setErr(null);
    try { setData(await api.refreshModelsAA(slug)); } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  const dirty = JSON.stringify(clusterCeilings) !== JSON.stringify(initialCeilings);

  const saveCeilings = async () => {
    await onSave({
      tier1_ceilings: clusterCeilings,
      tier1_ceiling: clusterCeilings.engineering ?? baseCeiling,
    });
    await load();
  };

  const discardCeilings = () => {
    setClusterCeilings(initialCeilings);
  };

  useEffect(() => {
    onDirtyChange?.(dirty, saveCeilings, discardCeilings);
  }, [dirty, clusterCeilings]);

  // the same switch as Modelos e papéis: the general profile alone, or the three split ones
  const split = s.models?.clusters_enabled ?? true;
  const shown = (data?.profiles ?? []).filter((p) => (p.profile === "general") !== split);
  const activeClusterKeys = split ? ["strategy", "engineering", "routine"] : ["general"];

  const getPerUnitFactor = (c: string) => {
    const prof = data?.profiles.find((p) => p.profile === c);
    if (prof?.ceiling_unit && data?.ceiling) return prof.ceiling_unit / data.ceiling;
    return c === "engineering" ? 0.58 : 0.001;
  };

  const [img, setImg] = useState<ImageSuggestion | null>(null);
  const [imgBusy, setImgBusy] = useState(false);
  useEffect(() => { api.imageSuggest(slug).then(setImg).catch(() => {}); }, [slug]);
  const [vis, setVis] = useState<VisionSuggestion | null>(null);
  useEffect(() => { api.visionSuggest(slug).then(setVis).catch(() => {}); }, [slug]);
  const refreshImg = async () => {
    setImgBusy(true);
    try { setImg(await api.imageSuggest(slug, true)); } catch (e) { setErr(String(e)); } finally { setImgBusy(false); }
  };
  const imgCeiling = s.design?.images?.final_ceiling_usd ?? 0.15;

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-lg border border-line/60 bg-raised p-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1 text-xs text-slate-400">
            <div className="text-sm font-semibold text-slate-100">Benchmark de modelos (Artificial Analysis)</div>
            <p className="text-slate-300">
              Modelos ranqueados por cluster e tier com base em qualidade e custo real ou estimado pela fábrica.
              Por padrão são exibidos os 10 melhores de cada tier, com opção de ver o ranking completo.
            </p>
            {data && <p className="text-[11px] text-slate-400">{aaDate(data)} · {data.entries} modelos avaliados · {data.attribution}</p>}
          </div>
          <button className="btn-ghost whitespace-nowrap text-xs" disabled={busy || (data ? !data.key : true)}
            title={data?.key ? "Consulta a Artificial Analysis agora (1 das 100 consultas do dia)" : "Configure a chave em Provedores e chaves"} onClick={refresh}>
            {busy ? "consultando…" : <><Icon name="radio" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Atualizar benchmark</>}
          </button>
        </div>

        {/* Collapsible section for technical calibrations and formulas (Item 8) */}
        <details className="group rounded border border-line/40 bg-panel/40 p-2 text-[11px] text-slate-400">
          <summary className="flex cursor-pointer select-none items-center gap-1.5 font-medium text-slate-300 hover:text-white">
            <Icon name="bookOpen" className="h-3.5 w-3.5 text-brand" />
            <span>Saiba mais sobre fontes, calibração e correção de estimativas</span>
          </summary>
          <div className="mt-2 space-y-1.5 border-t border-line/30 pt-2 text-slate-400">
            {data?.hybrid && (
              <p>
                Sem o plano Pro da Artificial Analysis: {data.hybrid.snapshot ? "as notas partem da lista completa de 04/11" : "esta fábrica não tem a lista completa de 04/11; as escalas vêm da calibração que acompanha o Loompa"}; modelos novos, preços e velocidades vêm da lista gratuita, e o que falta é estimado por fontes gratuitas, cada uma levada à escala da AA. Uma fonte só entra se acompanhar a AA (correlação de 0,8 ou mais em 8 modelos ou mais), e uma estimativa conta na cobertura o quanto ela explica (r²):{" "}
                {data.hybrid.fits.filter((f) => f.used).map((f) => `${HYBRID_SOURCE[f.source] ?? f.source} → ${(BENCH_LABEL[f.bench] ?? f.bench).split(" (")[0]} (r ${f.r?.toFixed(2) ?? "—"}${f.origin === "shipped" ? ", calibração do Loompa" : `, ${f.n} modelos`})`).join(" · ")}
                {data.hybrid.errors.length > 0 && <span className="text-amber-300"> · sem resposta nesta semana: {data.hybrid.errors.map((e) => e.split(":")[0]).join(", ")}</span>}
              </p>
            )}
            {data && <p className="text-amber-300/90">{data.price_note}</p>}
            {data?.units && (
              <p>
                Como a estimativa da API é corrigida: {(["engineering", "strategy", "routine"] as const).map((c) => {
                  const u = data.units![c];
                  return `${MIX_LABEL[c]} ×${u.factor.toFixed(2)} (erro ±${Math.round(u.error * 100)}%${u.models >= 2 ? `, ${u.models} modelos medidos` : ", ainda sem modelos suficientes"})`;
                }).join("; ")}. Uma tarefa do Programador leva {data.calls_per_task} chamadas em média
                {data.units.engineering.source === "hub" ? " (medido nas fábricas do hub)" : " (padrão, enquanto o hub não tem as suas)"}.
                {data.stats_at ? ` Os números da fábrica são de ${new Date(data.stats_at * 1000).toLocaleDateString("pt-BR")} e atualizam uma vez por semana, com as notas (ou no botão Atualizar benchmark): poucas chamadas não mudam a ordem no meio da semana.` : ""}
              </p>
            )}
          </div>
        </details>

        {/* Per-cluster Tier 1 ceiling configuration (Item 5 & Item 6) */}
        <div className="border-t border-line/60 pt-2.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200">Tetos máximos do Tier 1 por cluster</span>
            {dirty && (
              <button type="button" className="btn-primary px-3 py-1 text-xs" onClick={saveCeilings}>
                Salvar tetos
              </button>
            )}
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            {activeClusterKeys.map((cKey) => {
              const cName = MIX_LABEL[cKey] ?? cKey;
              const prof = data?.profiles.find((p) => p.profile === cKey);
              const unit = prof?.unit ?? (cKey === "engineering" ? "tarefa" : "chamada");
              const factor = getPerUnitFactor(cKey);
              const curCeiling = clusterCeilings[cKey] ?? baseCeiling;
              const unitVal = curCeiling * factor;

              return (
                <div key={cKey} className="rounded-md border border-line/50 bg-panel/60 p-2.5 space-y-1.5 text-xs">
                  <div className="flex items-center gap-1.5 font-medium text-slate-200">
                    {PROFILE_ICON[cKey] && <Icon name={PROFILE_ICON[cKey]} className="h-3.5 w-3.5 text-amber-400" />}
                    <span>{cName}</span>
                    <span className="text-[10px] text-slate-500">({unit})</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <label className="block text-[11px] text-slate-400">
                      US$/{unit}
                      <input
                        type="number"
                        min={0}
                        step={unit === "tarefa" ? 0.01 : 0.0005}
                        className={`${input} mt-0.5 w-full text-xs font-mono`}
                        value={Number(unitVal.toFixed(unit === "tarefa" ? 3 : 4))}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setClusterCeilings({
                            ...clusterCeilings,
                            [cKey]: factor > 0 ? v / factor : v,
                          });
                        }}
                      />
                    </label>
                    <label className="block text-[11px] text-slate-400">
                      US$/1M tok
                      <input
                        type="number"
                        min={0}
                        step={0.1}
                        className={`${input} mt-0.5 w-full text-xs font-mono`}
                        value={Number(curCeiling.toFixed(2))}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setClusterCeilings({
                            ...clusterCeilings,
                            [cKey]: v,
                          });
                        }}
                      />
                    </label>
                  </div>
                  <div className="text-[10px] text-slate-500">
                    1M tok = US$ {curCeiling.toFixed(2)} ≈ US$ {usd(unitVal)}/{unit}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
      {err && <p className="text-xs text-red-300">{err}</p>}
      {!data ? <p className="text-xs text-slate-400">carregando…</p> : data.entries === 0 ? (
        <p className="text-xs text-slate-400">Ainda não há dados: use “Atualizar benchmark”.</p>
      ) : shown.map((prof) => (
        <div key={prof.profile} className="space-y-2 rounded-lg border border-line/60 bg-raised p-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold text-slate-100">{PROFILE_ICON[prof.profile] && <Icon name={PROFILE_ICON[prof.profile]} className="h-3.5 w-3.5" />} {prof.label}</div>
            <div className="text-[11px] text-slate-500">piso do tier 2: {prof.floor} · {prof.partial} modelos de fora por falta de benchmark</div>
          </div>
          <Weights prof={prof} />
          {(["tier1", "tier2", "tier3"] as const).map((tier) => (
            <div key={tier}>
              <div className="mb-1 mt-2 text-[10px] uppercase tracking-wide text-slate-500">{TIER_TITLE[tier]} · <span className="normal-case">{tierNote(data, tier, prof.floor, prof)}</span></div>
              <AATable picks={prof[tier]} tier={tier} unit={prof.unit} ceilingUnit={tier === "tier1" ? prof.ceiling_unit : null} />
            </div>
          ))}
        </div>
      ))}
      <div className="space-y-2 rounded-lg border border-line/60 bg-raised p-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex items-center gap-1.5 font-semibold text-slate-100"><Icon name="image" className="h-4 w-4" />Imagem (Designer)</div>
          <button className="btn-ghost whitespace-nowrap text-xs" disabled={imgBusy} onClick={refreshImg}
            title="Busca de novo o catálogo de imagens da OpenRouter e as notas da arena de imagens da Artificial Analysis">
            {imgBusy ? "consultando…" : <><Icon name="radio" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Atualizar lista de imagem</>}
          </button>
        </div>
        <p className="text-[11px] text-slate-400">
          Modelos que desenham, à parte dos de texto: cobrados por imagem e ranqueados pelo ELO da arena de imagens. A lâmpada de cada vaga do cluster Imagem em Modelos e papéis põe um deles na vaga.
        </p>
        {img?.note && <p className="text-[11px] text-amber-300">{img.note}</p>}
        {!img ? <p className="text-xs text-slate-400">carregando…</p> : (["final", "draft"] as const).map((slot) => (
          <div key={slot}>
            <div className="mb-1 mt-2 text-[10px] uppercase tracking-wide text-slate-500">
              {slot === "draft" ? "Rascunho · " : "Final · "}
              <span className="normal-case">{slot === "draft" ? "ELO por dólar" : `melhor ELO até US$ ${imgCeiling.toFixed(2)} por imagem`}</span>
            </div>
            <ImagePicksTable picks={img[slot]} sortBy={slot === "final" ? "elo" : "value"} />
          </div>
        ))}
        {vis && (
          <div>
            <div className="mb-1 mt-2 text-[10px] uppercase tracking-wide text-slate-500">
              Leitura · <span className="normal-case">regra do Tier 2 do benchmark geral, entre os modelos que aceitam imagem</span>
            </div>
            <VisionPicksTable sug={vis} />
          </div>
        )}
        {img && <p className="text-[11px] text-slate-500">{img.attribution}</p>}
      </div>
      <AALegend />
    </div>
  );
}

/** Wonka's models (ADR-0075): one list for every factory, in the layout of a cluster's tier with
 *  its fallbacks, tried in order. The catalogue, the keys, the test and the suggestions (the
 *  engineering cluster's tier 1, where Wonka falls back to) are this factory's. */
export function WonkaModelsEditor({ slug, value, onChange }: { slug: string; value: Candidate[]; onChange: (v: Candidate[]) => void }) {
  const [s, setS] = useState<Settings | null>(null);
  const [catalog, setCatalog] = useState<ModelProposalDTO | null>(null);
  const [avail, setAvail] = useState<AvailableDTO | null>(null);
  const [aa, setAA] = useState<AASuggestion | null>(null);
  const [picker, setPicker] = useState<number | "new" | null>(null);
  const [suggest, setSuggest] = useState(false);
  const [probes, setProbes] = useState<Record<string, ProbeResult | "…">>({});
  useEffect(() => {
    api.settings(slug).then(setS).catch(() => {});
    api.modelsAvailable(slug).then(setAvail).catch(() => {});
    api.modelsAA(slug).then(setAA).catch(() => {});
  }, [slug]);
  const openrouterReady = Boolean(s?.providers.find((p) => p.name === "openrouter")?.key.configured);
  useEffect(() => {
    if (!openrouterReady) return;
    api.modelsCatalog(slug).then((c) => { if (c && (c.clusters || c.all_models)) setCatalog(c); }).catch(() => {});
  }, [slug, openrouterReady]);
  const modelsMap = useMemo(() => {
    const map: Record<string, ModelPick> = {};
    if (!catalog) return map;
    const lists: ModelPick[][] = [catalog.all_models ?? [], ...Object.values(catalog.summary ?? {})];
    for (const cluster of Object.values(catalog.clusters ?? {})) if (cluster) lists.push(...Object.values(cluster));
    for (const list of lists) for (const m of list ?? []) map[m.id] = m;
    return map;
  }, [catalog]);
  if (!s) return <p className="text-[10px] text-slate-500">carregando os provedores…</p>;

  const withKeys = s.providers.filter((p) => p.key.configured);
  const defaultRoute = s.models?.default_route ?? "auto";
  const ceiling = s.models?.tier1_ceiling ?? 1.25;
  const unitCeiling = aa?.profiles.find((p) => p.profile === "engineering")?.ceiling_unit;
  const makerOf = (model: string) => s.providers.find((p) => p.name !== "openrouter" && p.byok_models?.includes(model));
  const availOf = (provider: string) => avail?.providers.find((p) => p.name === provider && p.ok)?.models;
  const set = (i: number, patch: Partial<Candidate>) => onChange(value.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= value.length) return;
    const list = [...value]; [list[i], list[j]] = [list[j], list[i]]; onChange(list);
  };
  const add = (provider: string, model = "") => { if (value.length < MAX_MODELS_PER_TIER) onChange([...value, { provider, model }]); };
  const test = async (i: number, c: Candidate) => {
    const key = `${i}:${c.provider}/${c.model}`;
    setProbes((p) => ({ ...p, [key]: "…" }));
    try { const r = await api.testModel(slug, c.provider, c.model); setProbes((p) => ({ ...p, [key]: r })); }
    catch (e) { setProbes((p) => ({ ...p, [key]: { name: c.provider, ok: false, detail: String(e), model: c.model, latency_ms: 0 } })); }
  };
  const firstProvider = withKeys.find((p) => p.name === "openrouter")?.name ?? withKeys[0]?.name ?? "openrouter";

  return (
    <div className="space-y-1.5 rounded-md border border-line/60 bg-raised-hover p-2 text-xs">
      <div className="flex items-center justify-between">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="rounded border border-amber-800/60 bg-amber-950/40 px-1.5 text-[10px] font-semibold text-amber-300">Wonka</span>
          <span className="truncate text-[10px] text-slate-400">Revisão da própria fábrica · o 1º e, se falhar, os seguintes</span>
        </div>
        <div className="flex items-center gap-1.5">
          {aa && aa.entries > 0 && (
            <button type="button" className="btn-ghost px-1 py-0 text-[11px]" title="Sugestões da Artificial Analysis (engenharia, tier 1)" onClick={() => setSuggest(true)}><Icon name="lightbulb" className="h-3.5 w-3.5" /></button>
          )}
          <span className="font-mono text-[9px] text-slate-500">{value.length}/{MAX_MODELS_PER_TIER}</span>
          {value.length < MAX_MODELS_PER_TIER && (
            <button type="button" className="btn-ghost px-1 py-0 text-[10px] text-brand hover:text-white" onClick={() => add(firstProvider)}>+ modelo</button>
          )}
        </div>
      </div>
      {value.length === 0 ? (
        <div className="py-2 text-center text-[10px] italic text-slate-500">
          Nenhum modelo próprio: o Wonka usa o tier 1 de engenharia de cada fábrica.{" "}
          <button type="button" className="text-brand hover:underline" onClick={() => add(firstProvider)}>+ adicionar</button>
        </div>
      ) : (
        <div className="space-y-1.5">
          {value.map((c, i) => {
            const info = modelsMap[c.model];
            return (
              <CandidateRow
                key={i} c={c} i={i} last={i === value.length - 1} providers={withKeys} provider={s.providers.find((p) => p.name === c.provider)} info={info}
                cluster="engineering" mode="score" overCeiling={overCeilingOf(info, "engineering", ceiling, unitCeiling)}
                ceilingTip={ceilingText("engineering", ceiling, unitCeiling, info)} probe={probes[`${i}:${c.provider}/${c.model}`]}
                availList={Boolean(availOf(c.provider))} maker={c.model ? makerOf(c.model) : undefined} defaultRoute={defaultRoute}
                onChange={(patch) => set(i, patch)} onPick={() => setPicker(i)} onTest={() => test(i, c)}
                onMove={(d) => move(i, d)} onRemove={() => onChange(value.filter((_, j) => j !== i))}
              />
            );
          })}
        </div>
      )}
      {avail?.providers.filter((p) => p.ok && p.name !== "openrouter").map((p) => (
        <datalist key={p.name} id={`avail-${p.name}`}>{p.models.map((m) => <option key={m} value={m} />)}</datalist>
      ))}
      {picker !== null && (
        <ModelPickerModal
          onClose={() => setPicker(null)}
          onSelect={(modelId, prov) => {
            if (picker === "new") add(prov || "openrouter", modelId);
            else set(picker, { provider: prov || "openrouter", model: modelId });
            setPicker(null);
          }}
          clusterTarget="engineering"
          tierTarget="tier1"
          tier1Ceiling={ceiling}
          tier2Floor={s.models?.tier2_floor ?? 0.75}
          ceilingUnit={unitCeiling}
          catalog={catalog}
          clusters={[...CLUSTERS_CONFIG]}
        />
      )}
      {suggest && aa && (
        <SuggestPopup data={aa} cluster="engineering" tier="tier1" onClose={() => setSuggest(false)}
          onUse={(_cluster, _tier, p, r) => {
            const slot: Candidate = { provider: r.provider, model: r.model, reasoning_effort: p.effort, effort_mode: "fixed" };
            onChange([slot, ...value.filter((c) => !(c.provider === r.provider && c.model === r.model))].slice(0, MAX_MODELS_PER_TIER));
            setSuggest(false);
          }} />
      )}
    </div>
  );
}
