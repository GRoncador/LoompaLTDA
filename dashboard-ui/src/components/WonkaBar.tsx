import { useEffect, useState } from "react";
import { api } from "../api";
import type { WonkaActivity } from "../types";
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

export default function WonkaBar({ act, onOpenStory }: { act: WonkaActivity | null; onOpenStory: (id: string) => void }) {
  const [closed, setClosed] = useState<Set<number>>(new Set());
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);
  if (!act) return null;
  const close = (id: number) => setClosed((c) => new Set(c).add(id));
  const link = (sid: string) => <button className="font-semibold underline" onClick={() => onOpenStory(sid)}>{sid}</button>;
  return (
    <>
      {act.running.map((r) => (
        <div key={r.id} role="status" className="flex items-center gap-3 bg-violet-900/60 px-4 py-2 text-sm text-violet-100">
          <Icon name="search" className="h-4 w-4 shrink-0 animate-pulse" />
          {r.story_id
            ? <span>Wonka está revisando {link(r.story_id)}{r.asked ? " a seu pedido" : ""} · {clock(r.at, now)} · US$ {r.cost_usd.toFixed(2).replace(".", ",")}. A esteira segue com as outras histórias.</span>
            : <span title={(r.symptoms ?? []).map((t) => `• ${t}`).join("\n")}>
                Wonka está investigando {symptoms(r.symptoms)}{r.sprint_id ? ` que se repetem até o ${r.sprint_id}` : " que se repetem"} · {clock(r.at, now)} · US$ {r.cost_usd.toFixed(2).replace(".", ",")}. Roda em segundo plano: a esteira e o próximo sprint seguem.
              </span>}
        </div>
      ))}
      {act.failed.filter((f) => !closed.has(f.id)).map((f) => (
        <div key={f.id} role="alert" className="flex items-center gap-3 bg-red-900/60 px-4 py-2 text-sm text-red-100">
          <Icon name="radio" className="h-4 w-4 shrink-0" />
          <span>{f.story_id
            ? <>A revisão do Wonka em {link(f.story_id)} não respondeu. Nada foi decidido; peça de novo na nota ou confira o modelo do Wonka nas Configurações.</>
            : <>A investigação do Wonka sobre os sintomas que se repetem{f.sprint_id ? ` até o ${f.sprint_id}` : ""} não terminou. Os sintomas seguem na fila e voltam no próximo fechamento.</>}</span>
          <button className="ml-auto text-xs text-red-300 hover:text-white" onClick={() => close(f.id)} aria-label="Fechar"><Icon name="x" /></button>
        </div>
      ))}
      {act.finished.filter((f) => !closed.has(f.id)).map((f) => (
        <div key={f.id} role="status" className="flex items-center gap-3 bg-emerald-900/50 px-4 py-2 text-sm text-emerald-100">
          <Icon name="search" className="h-4 w-4 shrink-0" />
          <span>{f.story_id
            ? <>Wonka concluiu a revisão de {link(f.story_id)}: {VERDICT[f.verdict ?? ""] ?? "parecer pronto"}. O parecer está na nota.</>
            : <>Wonka concluiu a investigação dos sintomas que se repetem{f.sprint_id ? ` até o ${f.sprint_id}` : ""}: {f.verdict === "factory" ? "achou defeito na fábrica" : "a fábrica funcionou como deveria"}. O parecer está na Caixa de Entrada.</>}</span>
          <button className="ml-auto text-xs text-emerald-300 hover:text-white" onClick={() => close(f.id)} aria-label="Fechar"><Icon name="x" /></button>
        </div>
      ))}
    </>
  );
}
