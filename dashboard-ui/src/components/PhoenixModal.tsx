import { useEffect, useState } from "react";
import { api } from "../api";
import type { PhoenixStatus } from "../types";
import { Icon } from "./Icon";
import { Modal } from "./Modal";

/** Arize Phoenix, the trace viewer on this machine (ADR-0023, on by default since 27/10): whether
 *  it answers, a button to open or start it, and a short manual. */
export default function PhoenixModal({ slug, onClose }: { slug: string; onClose: () => void }) {
  const [st, setSt] = useState<PhoenixStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const load = () => api.phoenix(slug).then(setSt).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, [slug]);
  // while it comes up (the first run downloads it), ask again every few seconds
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => api.phoenix(slug).then((s) => { setSt(s); if (s.up) setBusy(false); }).catch(() => {}), 4000);
    return () => clearInterval(t);
  }, [busy, slug]);
  const start = async () => {
    setErr(null); setBusy(true);
    try { setSt(await api.startPhoenix(slug)); } catch (e) { setErr(String(e)); setBusy(false); }
  };
  return (
    <Modal title={<span className="flex items-center gap-1.5"><Icon name="radio" className="h-4 w-4" />Rastros no Phoenix</span>} onClose={onClose}>
      <div className="space-y-3 text-xs text-slate-300">
        <p className="text-slate-400">
          Um visor dos rastros de cada história: cada etapa, cada consulta ao modelo e cada uso de ferramenta, com as mensagens, os tokens e o tempo.
          Roda nesta máquina; nada sai do seu computador. O registro oficial continua no painel (aba de cada história); o Phoenix é uma ferramenta extra para navegar com calma.
        </p>
        {!st ? <p className="text-slate-400">verificando…</p> : !st.enabled ? (
          <p className="text-amber-300">O envio dos rastros está desligado nesta fábrica (o endereço do visor está vazio na configuração).</p>
        ) : (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line/60 bg-raised p-2">
            {st.up
              ? <span className="chip bg-emerald-900/60 text-emerald-200">no ar</span>
              : busy
                ? <span className="chip bg-amber-900/60 text-amber-200">iniciando… (a primeira vez baixa o Phoenix, 1 a 2 min)</span>
                : <span className="chip bg-slate-800 text-slate-300">desligado</span>}
            <span className="font-mono text-[11px] text-slate-400">{st.url}</span>
            <span className="ml-auto flex gap-2">
              {st.up && <a className="btn-primary text-xs" href={st.url} target="_blank" rel="noreferrer">Abrir o Phoenix ↗</a>}
              {!st.up && st.can_start && <button className="btn-primary text-xs" disabled={busy} onClick={start}>Iniciar o Phoenix</button>}
            </span>
          </div>
        )}
        {err && <p className="text-red-300">{err}</p>}
        {st?.enabled && !st.up && (
          <p className="text-slate-400">
            {st.autostart ? "O painel inicia o Phoenix sozinho quando abre. " : ""}
            Para iniciar à mão, num terminal: <code className="rounded bg-ink px-1 font-mono text-[11px] text-slate-200">{st.command}</code>
            {!st.can_start && st.local ? " (precisa do uv instalado)" : ""}
          </p>
        )}
        <div>
          <div className="mb-1 font-semibold text-slate-200">Como usar</div>
          <ul className="space-y-1 text-slate-400">
            <li>• <b className="text-slate-300">Projeto</b> = a fábrica ({slug}). Dentro dele, cada linha é um passo.</li>
            <li>• <b className="text-slate-300">Sessões</b> = uma história: filtre pelo código (por exemplo SF-038) para ver só ela, do começo ao fim.</li>
            <li>• A árvore vai da etapa (plano, desenvolvimento, revisão) para a tarefa, a rodada e cada consulta ao modelo ou ferramenta. Clique numa consulta para ver o que foi enviado e o que voltou.</li>
            <li>• <b className="text-slate-300">Custo:</b> o Phoenix mostra US$ 0 porque não conhece os preços da OpenRouter. O custo real de cada consulta está no campo <code className="font-mono text-[11px]">loompa.cost_usd</code>.</li>
            <li>• Bom para achar: uma consulta que carrega texto demais, uma ferramenta que devolve resultados enormes, o mesmo arquivo lido muitas vezes.</li>
            <li>• Com o Phoenix desligado, os passos novos não chegam até ele; continuam no registro da fábrica. Para mandar uma história antiga: <code className="font-mono text-[11px]">loompa trace SF-038 --otlp config</code>.</li>
            <li>• Para desligar o envio: deixe vazio <code className="font-mono text-[11px]">trace.otlp.endpoint</code> em <code className="font-mono text-[11px]">.loompa/config.yaml</code>.</li>
          </ul>
        </div>
        {st && <a className="text-[11px] text-brand hover:underline" href={st.docs_url} target="_blank" rel="noreferrer">Documentação do Phoenix ↗</a>}
      </div>
    </Modal>
  );
}
