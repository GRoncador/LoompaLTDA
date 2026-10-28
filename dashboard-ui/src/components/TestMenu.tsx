import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "./Icon";
import type { PreviewView } from "../types";

/** The header's Testar menu (ADR-0047): the product on localhost from the main version,
 *  staging when it is published, and each delivery while it waits for the founder's decision. */
export default function TestMenu({ slug, onPublish }: { slug: string; onPublish: () => void }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<PreviewView | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const load = () => api.preview(slug).then(setView).catch(() => setView(null));
  useEffect(() => {
    if (!open) return;
    load();
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open, slug]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = async (target: string) => {
    setBusy(target); setError("");
    try {
      await openPreview(slug, target);
    } catch (e) {
      setError(previewError(e));
    } finally {
      setBusy(null); load();
    }
  };
  const stop = async (target: string) => {
    setBusy(target);
    await api.previewStop(slug, target).catch(() => undefined);
    setBusy(null); load();
  };
  const local = view?.local;
  const staging = view?.staging;
  const together = view?.together;
  return (
    <div className="relative" ref={box}>
      <button className="btn-ghost" title="Abrir a versão de teste do produto: no seu computador, em staging ou a de uma entrega" onClick={() => setOpen((o) => !o)}>
        <Icon name="flask" className="mr-1 h-3.5 w-3.5" />Testar
      </button>
      {open && (
        <div className="card absolute right-0 z-30 mt-1 w-80 space-y-3 p-3 text-xs max-sm:fixed max-sm:inset-x-4 max-sm:w-auto">
          {remote() && <p className="rounded bg-amber-900/40 px-2 py-1 text-amber-200">Os links locais abrem no computador onde a Loompa roda. Daqui, use a versão em staging.</p>}
          <section>
            <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">No seu computador</h4>
            {view?.interface === "none" ? (
              <p className="px-2 text-slate-500">Este produto não tem tela: ele roda sem interface, então não há o que abrir.</p>
            ) : (
              <Line
                label="Versão principal" url={local?.url} hint={local?.reason || (local?.running ? until(local.until) : view?.interface === "missing" ? "o produto ainda não diz como roda; um Loompa prepara ao abrir" : "o que já foi aprovado")}
                running={!!local?.running} disabled={!!local?.reason} busy={busy === "main"}
                onOpen={() => start("main")} onStop={() => stop("main")}
              />
            )}
          </section>
          <section>
            <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">Staging</h4>
            {staging?.url ? (
              <a className="flex items-center justify-between rounded px-2 py-1 text-brand hover:bg-line" href={staging.url} target="_blank" rel="noreferrer">
                <span>Versão de teste publicada</span><Icon name="globe" className="h-3.5 w-3.5" />
              </a>
            ) : (
              <button className="w-full rounded px-2 py-1 text-left text-slate-500 hover:bg-line" title="Abrir Publicação" onClick={() => { setOpen(false); onPublish(); }}>
                {staging?.active ? "Ainda não há versão de teste publicada" : "Staging não está ativo: ative em Publicação"}
              </button>
            )}
          </section>
          <section>
            <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">Entregas esperando sua decisão</h4>
            {(view?.stories ?? []).length === 0 ? (
              <p className="px-2 text-slate-500">Nenhuma agora. Uma entrega aparece aqui quando passa pelo Inspetor e espera o seu aceite.</p>
            ) : (
              view!.stories.map((s) => (
                <Line key={s.id} label={`${s.id} · ${s.title}`} url={s.url} hint={s.running ? until(s.until) : ""}
                  running={s.running} busy={busy === s.id} onOpen={() => start(s.id)} onStop={() => stop(s.id)} />
              ))
            )}
            {together?.available && (
              <Line label="Todas juntas" url={together.url} hint={togetherHint(together)}
                running={together.running} busy={busy === "together"} onOpen={() => start("together")} onStop={() => stop("together")} />
            )}
          </section>
          {error && <p className="rounded bg-slate-800 px-2 py-1 text-slate-200">{error}</p>}
        </div>
      )}
    </div>
  );
}

function Line({ label, hint, url, running, disabled, busy, onOpen, onStop }: { label: string; hint: string; url?: string; running: boolean; disabled?: boolean; busy: boolean; onOpen: () => void; onStop: () => void }) {
  return (
    <div className="rounded px-2 py-1 hover:bg-line">
    <div className="flex items-center gap-2">
      <button className="min-w-0 flex-1 text-left disabled:opacity-50" disabled={disabled || busy} onClick={onOpen} title={running ? "Abrir de novo (o servidor já está rodando)" : "Subir e abrir numa aba nova"}>
        <div className="truncate text-slate-100">{running && <span className="mr-1 text-emerald-400">●</span>}{label}</div>
        {(busy || hint) && <div className="truncate text-[10px] text-slate-500">{busy ? "abrindo…" : hint}</div>}
      </button>
      {running && <button className="text-slate-400 hover:text-slate-100" title="Parar este servidor" aria-label="Parar" onClick={onStop} disabled={busy}><Icon name="stop" className="h-3.5 w-3.5" /></button>}
    </div>
    {running && url && <PreviewLink url={url} />}
    </div>
  );
}

/** Where the test server answers, with a button that opens it: the automatic tab can be blocked. */
export function PreviewLink({ url }: { url: string }) {
  return (
    <div className="mt-1 flex items-center gap-2">
      <a className="min-w-0 flex-1 truncate font-mono text-[10px] text-brand hover:underline" href={url} target="_blank" rel="noreferrer">{url}</a>
      <a className="btn-ghost px-2 py-0.5 text-[10px]" href={url} target="_blank" rel="noreferrer">Abrir</a>
    </div>
  );
}

/** Start (or renew) a test server and open it. The tab opens before the wait, or the browser
 *  would block it as a pop-up; it closes again when the server does not come up. */
export async function openPreview(slug: string, target: string): Promise<string> {
  const tab = window.open("about:blank", "_blank");
  try {
    const { url } = await api.previewStart(slug, target);
    if (tab && !tab.closed) tab.location.href = url;
    else window.open(url, "_blank");
    return url;
  } catch (e) {
    tab?.close();
    throw e;
  }
}

/** The backend's sentence for the founder (409 carries it as `detail`). */
export function previewError(e: unknown): string {
  const text = e instanceof Error ? e.message : "";
  try {
    const detail = JSON.parse(text.replace(/^\d+\s/, "")).detail;
    if (typeof detail === "string") return detail;
  } catch { /* not JSON */ }
  return "A versão não abriu. Tente de novo em instantes.";
}

/** What the combined copy holds: the deliveries in it, the ones that did not fit, and whether a
 *  new delivery arrived since (opening again rebuilds it). */
function togetherHint(t: PreviewView["together"]): string {
  if (!t.running) return "as entregas somadas à versão principal, numa cópia à parte";
  const parts = [until(t.until), t.stories.join(" + ")];
  if (t.left_out.length) parts.push(`fora: ${t.left_out.join(", ")} (mexe nas mesmas partes)`);
  if (t.stale) parts.push("chegou entrega nova: abra de novo para incluir");
  return parts.join(" · ");
}

function remote(): boolean {
  return !["localhost", "127.0.0.1", "::1", "[::1]"].includes(window.location.hostname);
}

function until(iso: string): string {
  if (!iso) return "";
  const t = new Date(iso);
  return `rodando · fecha às ${t.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
}
