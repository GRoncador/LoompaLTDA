import { useEffect, useState } from "react";
import { api } from "../api";
import type { FactoryKind, FactoryRef, Settings, SettingsPatch } from "../types";
import { Modal } from "./Modal";
import { KindPicker } from "./KindPicker";
import { ProvidersPanel } from "./SettingsModal";
import { Icon } from "./Icon";

export default function NewFactoryModal({ onClose }: { onClose: (createdSlug?: string) => void }) {
  const [folder, setFolder] = useState("");
  const [projectsDir, setProjectsDir] = useState<string | null>(null);
  const [dirDraft, setDirDraft] = useState("");
  const [editingDir, setEditingDir] = useState(false);
  const [name, setName] = useState("");
  const [stack, setStack] = useState("custom");
  const [mission, setMission] = useState("");
  const [kind, setKind] = useState<FactoryKind>("personal");
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<string | null>(null);
  const [slug, setSlug] = useState<string | null>(null);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [err, setErr] = useState<string | null>(null);
  // the models and tiers another factory calibrated live (plan 27.3.6); the active one by default
  const [others, setOthers] = useState<FactoryRef[]>([]);
  const [modelsFrom, setModelsFrom] = useState("");
  // plan 27.3.10 (A3): a folder anywhere, the mode and where it publishes
  const [fullPath, setFullPath] = useState(false);
  const [path, setPath] = useState("");
  const [mode, setMode] = useState<"" | "greenfield" | "brownfield">("");
  const [publish, setPublish] = useState("local");
  useEffect(() => {
    api.factories().then((r) => {
      setOthers(r.factories);
      if (r.active && r.factories.some((f) => f.slug === r.active)) setModelsFrom(r.active);
    }).catch(() => undefined);
  }, []);
  useEffect(() => {
    api.hub().then((h) => {
      setProjectsDir(h.projects_dir);
      setDirDraft(h.projects_dir ?? h.suggested_projects_dir);
      setEditingDir(!h.projects_dir);
    }).catch((e) => setErr(String(e)));
  }, []);
  const saveDir = async () => {
    setErr(null);
    try { const r = await api.setProjectsDir(dirDraft); setProjectsDir(r.projects_dir); setEditingDir(false); }
    catch (e) { setErr(String(e)); }
  };
  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api.addFactory({
        ...(fullPath ? { path } : { folder }),
        name: name || undefined, stack, mission, kind,
        models_from: modelsFrom || undefined, mode: mode || undefined, publish,
      });
      setReport(r.report); setSlug(r.slug); setStep(2);
      // the opening's checks run once now; their notes reach the inbox (plan 27.3.8-9)
      api.opening(r.slug).catch(() => undefined);
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  useEffect(() => { if (step === 3 && slug) api.settings(slug).then(setSettings).catch((e) => setErr(String(e))); }, [step, slug]);
  const save = async (patch: SettingsPatch) => {
    if (!slug) return;
    try { const r = await api.updateSettings(slug, patch); setSettings(r.settings); setNotes(r.changes); } catch (e) { setErr(String(e)); }
  };
  return (
    <Modal title={`+ Nova Fábrica · passo ${step}/3`} onClose={() => onClose(slug ?? undefined)}>
      {step === 1 && (
        <div className="space-y-3 text-sm">
          {editingDir ? (
            <div className="space-y-1">
              <label className="block">Pasta onde ficam todas as suas fábricas
                <input value={dirDraft} onChange={(e) => setDirDraft(e.target.value)} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1" />
              </label>
              <p className="text-xs text-slate-400">Escolhida uma vez: cada nova fábrica é só uma pasta aqui dentro.</p>
              <div className="text-right"><button className="btn-ghost" disabled={!dirDraft.trim()} onClick={saveDir}>Usar esta pasta</button></div>
            </div>
          ) : fullPath ? (
            <label className="block">Caminho completo da pasta (nova ou já existente)
              <input value={path} onChange={(e) => setPath(e.target.value)} placeholder="~/Projetos/minha-loja" className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1" />
              <button type="button" className="mt-1 text-xs text-slate-400 underline" onClick={() => setFullPath(false)}>usar a pasta das fábricas</button>
            </label>
          ) : (
            <label className="block">Pasta da fábrica (nova ou já existente)
              <div className="mt-1 flex items-center gap-1">
                <span className="truncate text-xs text-slate-400" title={projectsDir ?? ""}>{projectsDir}/</span>
                <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="meu-saas" className="min-w-0 flex-1 rounded-md border border-line bg-ink px-2 py-1" />
              </div>
              <button type="button" className="mt-1 text-xs text-slate-400 underline" onClick={() => setEditingDir(true)}>trocar a pasta das fábricas</button>
              <button type="button" className="ml-3 mt-1 text-xs text-slate-400 underline" onClick={() => setFullPath(true)}>usar um caminho completo</button>
            </label>
          )}
          <label className="block">Nome do produto<input value={name} onChange={(e) => setName(e.target.value)} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1" /></label>
          <label className="block">Missão (uma frase)<input value={mission} onChange={(e) => setMission(e.target.value)} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1" /></label>
          <KindPicker value={kind} onChange={setKind} />
          <label className="block">Stack (só para projetos novos)
            <select value={stack} onChange={(e) => setStack(e.target.value)} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1">
              <option value="python-fastapi">Python + FastAPI + PostgreSQL</option>
              <option value="python-cli">Python CLI (Typer)</option>
              <option value="node-react">TypeScript + React (Vite)</option>
              <option value="custom">Custom / brownfield</option>
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">Projeto
              <select value={mode} onChange={(e) => setMode(e.target.value as "" | "greenfield" | "brownfield")} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1">
                <option value="">Detectar pela pasta</option>
                <option value="greenfield">Novo, do zero</option>
                <option value="brownfield">Já existe</option>
              </select>
            </label>
            <label className="block">Publicação
              <select value={publish} onChange={(e) => setPublish(e.target.value)} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1">
                <option value="local">Só nesta máquina</option>
                <option value="undecided">Na internet, a decidir onde</option>
                <option value="firebase">Firebase</option>
                <option value="cloudflare">Cloudflare</option>
              </select>
            </label>
          </div>
          {others.length > 0 && (
            <label className="block">Modelos e tiers
              <select value={modelsFrom} onChange={(e) => setModelsFrom(e.target.value)} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1">
                {others.map((f) => <option key={f.slug} value={f.slug}>Copiar de {f.name}</option>)}
                <option value="">Padrão da Loompa</option>
              </select>
              <span className="mt-1 block text-xs text-slate-400">Copiar traz os modelos que já foram ajustados em outra fábrica; as chaves continuam onde estão.</span>
            </label>
          )}
          <p className="rounded-md border border-line/60 bg-slate-900/50 p-2 text-xs text-slate-400">
            A fábrica nasce usando a OpenRouter: uma chave alcança todos os modelos. No próximo passo você cola
            a chave, e em <strong className="text-slate-300">Configurações › Modelos</strong> escolhe quais modelos cada
            Loompa usa (ou pede uma sugestão inteligente).
          </p>
          {err && <p className="text-xs text-red-300">{err}</p>}
          <div className="text-right"><button className="btn-primary" disabled={busy || editingDir || !(fullPath ? path.trim() : folder.trim())} onClick={submit}>{busy ? "Escaneando…" : "Conectar fábrica"}</button></div>
        </div>
      )}
      {step === 2 && (
        <>
          <pre className="scroll-thin max-h-[50vh] overflow-y-auto whitespace-pre-wrap text-xs text-slate-300">{report}</pre>
          <div className="mt-3 flex justify-end gap-2">
            <button className="btn-ghost" onClick={() => onClose(slug ?? undefined)}>Pular chaves</button>
            <button className="btn-primary" onClick={() => setStep(3)}>Provedores e chaves →</button>
          </div>
        </>
      )}
      {step === 3 && slug && (
        <div className="scroll-thin max-h-[70vh] space-y-3 overflow-y-auto text-sm">
          <p className="text-slate-400">Cole a chave dos provedores que quiser usar e teste a conexão. Sem chave, a fábrica roda em simulação.</p>
          {err && <p className="text-xs text-red-300">{err}</p>}
          {notes.length > 0 && <p className="flex items-center text-xs text-emerald-300"><Icon name="check" className="mr-1 h-3 w-3" />{notes.join(" · ")}</p>}
          {settings ? <ProvidersPanel slug={slug} s={settings} onSave={save} /> : <p className="text-slate-400">carregando…</p>}
          <div className="text-right"><button className="btn-primary" onClick={() => onClose(slug)}>Abrir fábrica</button></div>
        </div>
      )}
    </Modal>
  );
}
