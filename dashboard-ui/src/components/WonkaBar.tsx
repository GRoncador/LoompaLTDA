import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { StoryActivity, WonkaActivity, WonkaDetails } from "../types";
import { Drawer } from "./AgentDrawer";
import { Icon } from "./Icon";

const VERDICT: Record<string, string> = {
  factory: "é um defeito da fábrica",
  story: "o problema é da história",
  normal: "a fábrica funcionou como deveria",
  unclear: "as evidências não bastam",
};

const symptoms = (list: string[] | undefined) => {
  const n = list?.length ?? 0;
  if (n === 1) return `o sintoma “${list![0]}”`;
  return `${n} sintomas da fábrica`;
};

const clock = (since: string, now: number) => {
  const s = Math.max(0, Math.floor((now - Date.parse(since)) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** The bar under the header while Wonka reads a story, and after: it shows the reading in progress
 * with its clock, and keeps a failure or a result until it is closed (the founder asked for a
 * review and saw nothing happen, 29/10). */
/** What Wonka is doing, polled every few seconds: the bar and the cards' purple tag read it. */
export function useWonka(slug: string | null): WonkaActivity | null {
  const [act, setAct] = useState<WonkaActivity | null>(null);
  useEffect(() => {
    if (!slug) return;
    let live = true;
    const load = () => api.wonkaActivity(slug).then((a) => live && setAct(a)).catch(() => {});
    load();
    const poll = setInterval(load, 3000);
    return () => { live = false; clearInterval(poll); };
  }, [slug]);
  return act;
}

export default function WonkaBar({ slug, act, live, onOpenStory }: { slug: string | null; act: WonkaActivity | null; live: Record<string, StoryActivity>; onOpenStory: (id: string) => void }) {
  const [closed, setClosed] = useState<Set<number>>(new Set());
  const [open, setOpen] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);
  if (!act) return null;
  const close = (id: number) => setClosed((c) => new Set(c).add(id));
  const link = (sid: string) => <button className="font-semibold underline" onClick={() => onOpenStory(sid)}>{sid}</button>;
  const more = (id: number, cls: string) => <button className="ml-auto shrink-0 rounded px-2 py-0.5 text-xs underline-offset-2 hover:underline" onClick={() => setOpen(id)}><span className={cls}>Detalhes</span></button>;
  return (
    <>
      {open !== null && slug && <WonkaDrawer slug={slug} id={open} live={live} onOpenStory={onOpenStory} onClose={() => setOpen(null)} />}
      {act.running.map((r) => (
        <div key={r.id} role="status" className="flex items-center gap-3 bg-violet-900/60 px-4 py-2 text-sm text-violet-100">
          <Icon name="search" className="h-4 w-4 shrink-0 animate-pulse" />
          {r.story_id
            ? <span>Wonka está revisando {link(r.story_id)}{r.asked ? " a seu pedido" : ""} · {clock(r.at, now)} · US$ {r.cost_usd.toFixed(2).replace(".", ",")}. A esteira segue com as outras histórias.</span>
            : <span title={(r.symptoms ?? []).map((t) => `• ${t}`).join("\n")}>
                Wonka está investigando {symptoms(r.symptoms)}{r.sprint_id ? ` que se repetem até o ${r.sprint_id}` : " que se repetem"} · {clock(r.at, now)} · US$ {r.cost_usd.toFixed(2).replace(".", ",")}. Roda em segundo plano: a esteira e o próximo sprint seguem.
              </span>}
          {more(r.id, "text-violet-200")}
        </div>
      ))}
      {act.failed.filter((f) => !closed.has(f.id)).map((f) => (
        <div key={f.id} role="alert" className="flex items-center gap-3 bg-red-900/60 px-4 py-2 text-sm text-red-100">
          <Icon name="radio" className="h-4 w-4 shrink-0" />
          <span>{f.story_id
            ? <>A revisão do Wonka em {link(f.story_id)} não respondeu. Nada foi decidido; peça de novo na nota ou confira o modelo do Wonka nas Configurações.</>
            : <>A investigação do Wonka sobre os sintomas que se repetem{f.sprint_id ? ` até o ${f.sprint_id}` : ""} não terminou. Os sintomas seguem na fila e voltam no próximo fechamento.</>}</span>
          {more(f.id, "text-red-200")}
          <button className="text-xs text-red-300 hover:text-white" onClick={() => close(f.id)} aria-label="Fechar"><Icon name="x" /></button>
        </div>
      ))}
      {act.finished.filter((f) => !closed.has(f.id)).map((f) => (
        <div key={f.id} role="status" className="flex items-center gap-3 bg-emerald-900/50 px-4 py-2 text-sm text-emerald-100">
          <Icon name="search" className="h-4 w-4 shrink-0" />
          <span>{f.story_id
            ? <>Wonka concluiu a revisão de {link(f.story_id)}: {VERDICT[f.verdict ?? ""] ?? "parecer pronto"}. O parecer está na nota.</>
            : <>Wonka concluiu a investigação dos sintomas que se repetem{f.sprint_id ? ` até o ${f.sprint_id}` : ""}: {f.verdict === "factory" ? "achou defeito na fábrica" : "a fábrica funcionou como deveria"}. O parecer está na Caixa de Entrada.</>}</span>
          {more(f.id, "text-emerald-200")}
          <button className="text-xs text-emerald-300 hover:text-white" onClick={() => close(f.id)} aria-label="Fechar"><Icon name="x" /></button>
        </div>
      ))}
    </>
  );
}

const VERDICT_ITEM: Record<string, string> = { factory: "defeito da fábrica", normal: "normal", unclear: "inconclusivo", story: "da história" };
const hhmm = (iso: string) => new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** A reading or session opened from the bar (plan, Wonka flow §4): what it was given, each step
 * (tools, files, model calls), its thinking as it streams, and its conclusions at the end. */
function WonkaDrawer({ slug, id, live, onOpenStory, onClose }: { slug: string; id: number; live: Record<string, StoryActivity>; onOpenStory: (id: string) => void; onClose: () => void }) {
  const [d, setD] = useState<WonkaDetails | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    let on = true;
    const load = () => api.wonkaDetails(slug, id).then((x) => { if (on) setD(x); }).catch(() => on && setMissing(true));
    load();
    const poll = setInterval(load, 3000);
    return () => { on = false; clearInterval(poll); };
  }, [slug, id]);
  const a = d && d.state === "running" && d.live ? live[d.live] : undefined;
  const pieces = a?.live ? a.live_text ?? [] : [];
  const box = useRef<HTMLDivElement>(null);
  const size = pieces.reduce((n, p) => n + p[1].length, 0);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [size]);
  const title = d?.story_id ? `Wonka · revisão da ${d.story_id}` : `Wonka · sintomas que se repetem${d?.sprint_id ? ` até o ${d.sprint_id}` : ""}`;
  return (
    <Drawer title={title} onClose={onClose}>
      {missing && !d && <p className="text-sm text-slate-400">Esta revisão não está mais no registro.</p>}
      {d && (
        <div className="space-y-4 text-sm">
          <section>
            <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">O que ele recebeu</h4>
            {d.story_id ? (
              <p className="text-slate-300">A parada da <button className="underline" onClick={() => onOpenStory(d.story_id)}>{d.story_id}</button>{d.why ? `: ${d.why}` : ""}</p>
            ) : (
              <ul className="list-disc space-y-0.5 pl-5 text-slate-300">{d.symptoms.map((t) => <li key={t}>{t}</li>)}</ul>
            )}
            <p className="mt-1 text-xs text-slate-500">Começou às {hhmm(d.at)}{d.ended_at ? ` · terminou às ${hhmm(d.ended_at)}` : " · em andamento"}</p>
          </section>
          <section>
            <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Etapas ({d.steps.length})</h4>
            {d.steps.length === 0 ? <p className="text-xs text-slate-500">Nenhuma etapa ainda.</p> : (
              <ol className="scroll-thin max-h-64 space-y-0.5 overflow-y-auto font-mono text-[11px] text-slate-300">
                {d.steps.map((s, i) => (
                  <li key={i} className={s.ok === false ? "text-red-300" : undefined}>
                    <span className="text-slate-500">{hhmm(s.at)}</span>{" "}
                    {s.kind === "tool" ? <>{s.tool}{s.target ? ` · ${s.target}` : ""}</> : <span className="text-violet-300">resposta do modelo {s.model}{s.tokens ? ` · ${s.tokens} tokens` : ""}</span>}
                  </li>
                ))}
              </ol>
            )}
          </section>
          {d.state === "running" && (
            <section>
              <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Pensando agora</h4>
              {pieces.length ? (
                <div ref={box} className="scroll-thin max-h-80 overflow-y-auto whitespace-pre-wrap rounded bg-ink/60 p-2 font-mono text-[11px]">
                  {pieces.map(([kind, text], i) => <span key={i} className={kind === "thinking" ? "text-slate-500" : "text-slate-200"}>{text}</span>)}
                </div>
              ) : <p className="text-xs text-slate-500">{a?.live ? `pensando (${a.thinking ?? 0} tokens)` : "Esperando a próxima resposta do modelo."}</p>}
            </section>
          )}
          {d.conclusion && (
            <section>
              <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Conclusões</h4>
              {d.conclusion.error ? <p className="text-red-300">Não terminou. Nada foi decidido.</p> : (
                <div className="space-y-2 text-slate-300">
                  {d.conclusion.summary && <p>{d.conclusion.summary}</p>}
                  {d.conclusion.reading && (
                    <div className="space-y-1">
                      {d.conclusion.reading.what_happened && <p><b>O que aconteceu:</b> {d.conclusion.reading.what_happened}</p>}
                      {d.conclusion.reading.opinion && <p><b>Parecer:</b> {d.conclusion.reading.opinion}</p>}
                      {d.conclusion.reading.next_steps && <p><b>Como seguir:</b> {d.conclusion.reading.next_steps}</p>}
                    </div>
                  )}
                  {(d.conclusion.items ?? []).length > 0 && (
                    <ul className="space-y-1">
                      {d.conclusion.items!.map((it, i) => (
                        <li key={i} className="rounded bg-ink/50 p-2">
                          <div className="font-medium">{it.symptom} · <span className="text-violet-300">{VERDICT_ITEM[it.verdict] ?? it.verdict}</span></div>
                          {it.cause && <div className="text-xs text-amber-200">Causa: {it.cause}</div>}
                          {it.why && <div className="text-xs text-slate-400">{it.why}</div>}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </section>
          )}
        </div>
      )}
    </Drawer>
  );
}
