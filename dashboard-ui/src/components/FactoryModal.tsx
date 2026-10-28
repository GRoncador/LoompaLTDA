import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { DemotedGate, FactoryFinding, FactoryScan, ProbeResult, WonkaModel, WonkaOverview } from "../types";
import { Modal } from "./Modal";
import { Icon } from "./Icon";

const SEVERITY: Record<string, { label: string; cls: string }> = {
  high: { label: "alta", cls: "bg-red-900/60 text-red-200" },
  medium: { label: "média", cls: "bg-amber-900/60 text-amber-200" },
  low: { label: "baixa", cls: "bg-slate-800 text-slate-300" },
};
const IMPACT: Record<string, string> = { calls: "chamadas", minutes: "min", usd: "US$", times: "vezes" };

/** Loompa itself (Fase 8.4, ADR-0075): what the factory found about itself, and Wonka, its own
 *  reviewer. Both are the hub's, the same for every factory; not the product's improvements
 *  (those are Kaizen cards in the backlog). */
export default function FactoryModal({ slug, onClose, onOpenSprint, onOpenStory }: {
  slug: string; onClose: () => void; onOpenSprint: (id: string) => void; onOpenStory: (id: string) => void;
}) {
  const [tab, setTab] = useState<"findings" | "wonka">("findings");
  return (
    <Modal wide title="Loompa LTDA — a própria fábrica" onClose={onClose}>
      <div className="flex flex-wrap items-center gap-2 border-b border-white/10 pb-2 text-xs">
        <button className={tab === "findings" ? "btn-primary" : "btn-ghost"} onClick={() => setTab("findings")}>Achados</button>
        <button className={tab === "wonka" ? "btn-primary" : "btn-ghost"} onClick={() => setTab("wonka")}>Wonka</button>
        <span className="ml-auto text-slate-500" title="Os achados e o Wonka são do hub: as mesmas causas, o mesmo saldo e os mesmos modelos em todas as fábricas.">vale para todas as fábricas</span>
      </div>
      {tab === "findings"
        ? <FindingsTab slug={slug} onOpenSprint={onOpenSprint} onOpenStory={onOpenStory} />
        : <WonkaTab slug={slug} />}
    </Modal>
  );
}

function FindingsTab({ slug, onOpenSprint, onOpenStory }: {
  slug: string; onOpenSprint: (id: string) => void; onOpenStory: (id: string) => void;
}) {
  const [status, setStatus] = useState<"open" | "all" | "wonka">("open");
  const [findings, setFindings] = useState<FactoryFinding[] | null>(null);
  const [scans, setScans] = useState<FactoryScan[]>([]);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await api.factoryHealth(status === "all" ? "all" : "open");
      setFindings(status === "wonka" ? r.findings.filter((f) => f.signal === "wonka") : r.findings);
      setScans(r.scans); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [status]);
  useEffect(() => { load(); }, [load]);

  const scan = async () => {
    setBusy(true); setNote(null);
    try {
      const r = await api.scanFactory(slug);
      setNote(`${r.found} achados nos últimos 7 dias: ${r.new.length} novos, ${r.back.length} voltaram, ${r.confirmed.length} correções confirmadas.`);
      await load();
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  const sprints = [...new Set(scans.filter((s) => s.factory === slug && s.sprint_id).map((s) => s.sprint_id as string))].sort();
  const titles = Object.fromEntries((findings ?? []).map((f) => [f.signature, f.title]));

  return (
    <>
      <p className="mt-2 text-xs text-slate-400">
        Problemas da própria fábrica (não do produto). <b className="text-slate-300">Sintomas</b> são medidos em código a cada sprint: cortes, repetições, esperas, integração, custo.
        {" "}<b className="text-slate-300">Causas</b> são o que o Wonka achou no código do Loompa e explicam um ou mais sintomas.
        Não viram cards no backlog: numa sessão de desenvolvimento do Loompa, peça para corrigir o próximo defeito da fábrica.
        Uma correção vale quando a frequência do sintoma cai; se voltar no mesmo nível, ele reabre.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
        <button className={status === "open" ? "btn-primary" : "btn-ghost"} onClick={() => setStatus("open")}>Abertos</button>
        <button className={status === "wonka" ? "btn-primary" : "btn-ghost"} title="Só as causas que o Wonka achou no código" onClick={() => setStatus("wonka")}>Causas do Wonka</button>
        <button className={status === "all" ? "btn-primary" : "btn-ghost"} onClick={() => setStatus("all")}>Todos</button>
        <div className="mx-auto" />
        {sprints.length > 0 && (
          <span className="text-slate-500">relatórios:{" "}
            {sprints.map((id) => <button key={id} className="ml-1 text-sky-300 hover:underline" onClick={() => onOpenSprint(id)}>{id}</button>)}
          </span>
        )}
        <button className="btn-ghost" disabled={busy} title="Procura os sinais nos últimos 7 dias desta fábrica" onClick={scan}>{busy ? "procurando…" : <><Icon name="search" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Procurar agora</>}</button>
      </div>
      {note && <p className="mt-2 text-xs text-emerald-300">{note}</p>}
      {err && <p className="mt-2 text-xs text-red-300">{err}</p>}
      {status !== "wonka" && <DemotedGates slug={slug} />}
      <ul className="mt-3 space-y-2">
        {findings === null && <li className="text-xs text-slate-500">carregando…</li>}
        {findings?.length === 0 && <li className="text-xs text-slate-500">{status === "wonka" ? "O Wonka ainda não achou nenhum defeito aberto no código." : `Nenhum achado ${status === "open" ? "aberto" : ""}. A próxima varredura roda quando um sprint fechar.`}</li>}
        {findings?.map((f) => <FindingCard key={f.signature} f={f} slug={slug} causeTitle={f.cause ? titles[f.cause] : undefined} onChanged={load} onOpenSprint={onOpenSprint} onOpenStory={onOpenStory} />)}
      </ul>
    </>
  );
}

const PERIOD: Record<string, string> = { weekly: "semana", monthly: "mês" };
const KIND: Record<string, string> = {
  stop: "paradas de histórias", asked: "pedidos seus", recurrence: "sintomas recorrentes", extra: "além do saldo",
};
const usd = (v: number) => `US$ ${v.toFixed(2).replace(".", ",")}`;

/** Wonka, the factory's own reviewer (ADR-0074, ADR-0075): one budget and one list of models for
 *  every factory of the hub, what he spent and on what, what waits for the budget, and what the
 *  next sprint close of each factory would have him read. */
function WonkaTab({ slug }: { slug: string }) {
  const [w, setW] = useState<WonkaOverview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [amount, setAmount] = useState("");
  const [period, setPeriod] = useState<"weekly" | "monthly">("weekly");
  const [models, setModels] = useState<WonkaModel[]>([]);
  const [adding, setAdding] = useState("");
  const [known, setKnown] = useState<string[]>([]);
  const [probes, setProbes] = useState<Record<string, ProbeResult | "…">>({});
  const [busy, setBusy] = useState(false);

  const show = (o: WonkaOverview) => {
    setW(o); setAmount(o.budget.usd.toFixed(2)); setPeriod(o.budget.period); setModels(o.models); setErr(null);
  };
  const load = useCallback(async () => {
    try { show(await api.wonka(slug)); } catch (e) { setErr(String(e)); }
  }, [slug]);
  useEffect(() => { load(); }, [load]);
  // what this factory's keys can call: the suggestions in the field (any provider/model is accepted)
  useEffect(() => {
    api.modelsAvailable(slug).then((a) => setKnown(a.providers.filter((p) => p.ok).flatMap((p) => p.models.map((m) => `${p.name}/${m}`)))).catch(() => {});
  }, [slug]);

  if (!w) return <p className="mt-3 text-xs text-slate-500">{err ?? "carregando…"}</p>;
  const budgetDirty = Number(amount.replace(",", ".")) !== w.budget.usd || period !== w.budget.period;
  const modelsDirty = JSON.stringify(models) !== JSON.stringify(w.models);
  const pct = w.budget.usd > 0 ? Math.min(100, (w.spent / w.budget.usd) * 100) : 100;

  const saveBudget = async () => {
    const v = Number(amount.replace(",", "."));
    if (!Number.isFinite(v) || v < 0) return setErr("Use um valor em US$, zero ou mais.");
    try { show(await api.setWonkaBudget(v, period)); setNote("Saldo salvo para todas as fábricas."); } catch (e) { setErr(String(e)); }
  };
  const saveModels = async () => {
    try { show(await api.setWonkaModels(models)); setNote("Modelos do Wonka salvos para todas as fábricas."); } catch (e) { setErr(String(e)); }
  };
  const add = () => {
    const [provider, ...rest] = adding.trim().split("/");
    const model = rest.join("/");
    if (!provider || !model) return setErr("Escreva provedor/modelo, por exemplo openrouter/anthropic/claude-sonnet-5.5.");
    if (models.some((m) => m.provider === provider && m.model === model)) return setErr("Esse modelo já está na lista.");
    setModels([...models, { provider, model }]); setAdding(""); setErr(null);
  };
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= models.length) return;
    const list = [...models]; [list[i], list[j]] = [list[j], list[i]]; setModels(list);
  };
  const test = async (m: WonkaModel) => {
    const key = `${m.provider}/${m.model}`;
    setProbes((p) => ({ ...p, [key]: "…" }));
    try { const r = await api.testModel(slug, m.provider, m.model); setProbes((p) => ({ ...p, [key]: r })); }
    catch (e) { setProbes((p) => ({ ...p, [key]: { name: m.provider, ok: false, detail: String(e), model: m.model, latency_ms: 0 } })); }
  };
  const runQueue = async () => {
    setBusy(true);
    try {
      const r = await api.runWonkaQueue();
      setNote(`O Wonka começou a investigar ${r.waiting} sintoma(s), além do saldo. As notas chegam na Caixa de Entrada.`);
      setTimeout(load, 4000);
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="mt-3 space-y-3 text-xs">
      <p className="text-slate-400">
        O Wonka revisa a própria fábrica: lê as evidências e o código do Loompa, sem alterar nada, e diz se o problema é da fábrica ou da história.
        Um defeito que ele acha vai para os Achados e para a Caixa de Entrada de todas as fábricas.
      </p>
      {note && <p className="text-emerald-300">{note}</p>}
      {err && <p className="text-red-300">{err}</p>}

      <section className="rounded-md border border-line/60 bg-raised p-3">
        <div className="flex flex-wrap items-baseline gap-2">
          <h3 className="font-medium text-slate-100">Saldo</h3>
          <span className="text-slate-400">{usd(w.spent)} de {usd(w.budget.usd)} nesta {PERIOD[w.budget.period]} · renova em {w.renews}</span>
        </div>
        <div className="mt-2 h-2 overflow-hidden rounded bg-slate-800">
          <div className={`h-full ${pct >= 100 ? "bg-red-400" : pct >= 75 ? "bg-amber-400" : "bg-emerald-400"}`} style={{ width: `${pct}%` }} />
        </div>
        <div className="mt-2 flex flex-wrap gap-1">
          {Object.entries(w.by_kind).map(([k, v]) => <span key={k} className="chip bg-slate-800 text-slate-300">{KIND[k] ?? k}: {usd(v)}</span>)}
          {w.by_factory.map((f) => <span key={f.factory} className="chip bg-slate-800 text-slate-400">{f.name}: {usd(f.usd)}</span>)}
          {!Object.keys(w.by_kind).length && <span className="text-slate-500">Nada gasto nesta {PERIOD[w.budget.period]}.</span>}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <label className="text-slate-400">US$</label>
          <input value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" className="w-20 rounded border border-line bg-ink px-2 py-0.5" />
          <span className="text-slate-400">por</span>
          <select value={period} onChange={(e) => setPeriod(e.target.value as "weekly" | "monthly")} className="rounded border border-line bg-ink px-2 py-0.5">
            <option value="weekly">semana</option>
            <option value="monthly">mês</option>
          </select>
          <button className="btn-primary" disabled={!budgetDirty} onClick={saveBudget}>Salvar saldo</button>
        </div>
        <ul className="mt-2 list-disc space-y-0.5 pl-4 text-slate-500">
          <li>Um saldo só, para todas as fábricas: leituras de paradas (cerca de {usd(w.estimates.stop)} cada), pedidos seus e a investigação de sintomas recorrentes (cerca de {usd(w.estimates.investigation)} por sessão).</li>
          <li>O botão "Pedir revisão da fábrica" numa nota roda mesmo com o saldo acabado, e o gasto entra aqui.</li>
          <li>Acabou o saldo: as paradas seguem sem o Wonka (a nota diz) e os sintomas esperam a renovação.</li>
        </ul>
      </section>

      <section className="rounded-md border border-line/60 bg-raised p-3">
        <h3 className="font-medium text-slate-100">Esperando o saldo</h3>
        {w.queue.length === 0 ? <p className="mt-1 text-slate-500">Nenhum sintoma esperando.</p> : (
          <>
            <ul className="mt-1 space-y-0.5">
              {w.queue.map((q) => (
                <li key={`${q.factory}:${q.signature}`} className="flex flex-wrap gap-2">
                  <span className="text-slate-400">{q.name}</span>
                  <span className="text-slate-200">{q.title}</span>
                  <span className="text-slate-500">desde {q.queued_at.slice(8, 10)}/{q.queued_at.slice(5, 7)}{q.repeats ? ` · repetiu ${q.repeats}x` : ""}</span>
                </li>
              ))}
            </ul>
            <p className="mt-1 text-slate-500">Rodam sozinhos quando o saldo renovar, em {w.renews}.</p>
            <button className="btn-ghost mt-1" disabled={busy} onClick={runQueue}>Rodar agora, além do saldo (cerca de {usd(w.estimates.investigation)} por fábrica)</button>
          </>
        )}
      </section>

      <section className="rounded-md border border-line/60 bg-raised p-3">
        <h3 className="font-medium text-slate-100">No próximo fechamento de sprint</h3>
        <p className="mt-0.5 text-slate-500">Sintomas vistos nas últimas {w.rules.recur_scans} varreduras seguidas, sem causa registrada: o Wonka lê até {w.rules.per_session} por sessão, os mais caros primeiro.</p>
        {w.upcoming.length === 0 ? <p className="mt-1 text-slate-500">Nenhum sintoma recorrente agora.</p> : (
          <ul className="mt-1 space-y-1">
            {w.upcoming.map((u) => (
              <li key={u.factory}>
                <span className="text-slate-300">{u.name}:</span>{" "}
                <span className="text-slate-400">{u.symptoms.map((s) => s.title).join(" · ")}{u.more ? ` (e mais ${u.more} depois)` : ""}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-md border border-line/60 bg-raised p-3">
        <h3 className="font-medium text-slate-100">Modelos</h3>
        <p className="mt-0.5 text-slate-500">Os mesmos para todas as fábricas, tentados em ordem. Cada fábrica usa as próprias chaves: sem a chave de um provedor, ela passa ao próximo. Sem nenhum aqui, o Wonka usa o tier 1 de engenharia de cada fábrica.</p>
        <ul className="mt-2 space-y-1">
          {models.map((m, i) => {
            const key = `${m.provider}/${m.model}`;
            const probe = probes[key];
            return (
              <li key={key} className="flex flex-wrap items-center gap-2">
                <span className="w-4 text-slate-500">{i + 1}.</span>
                <code className="text-slate-200">{key}</code>
                <button className="btn-ghost px-1" disabled={i === 0} title="Subir" onClick={() => move(i, -1)}>↑</button>
                <button className="btn-ghost px-1" disabled={i === models.length - 1} title="Descer" onClick={() => move(i, 1)}>↓</button>
                <button className="btn-ghost px-1" title="Testar com as chaves desta fábrica" onClick={() => test(m)}>testar</button>
                <button className="btn-ghost px-1" title="Tirar da lista" onClick={() => setModels(models.filter((_, j) => j !== i))}><Icon name="x" className="h-3 w-3" /></button>
                {probe === "…" && <span className="text-slate-500">testando…</span>}
                {probe && probe !== "…" && <span className={probe.ok ? "text-emerald-300" : "text-red-300"}>{probe.ok ? `ok, ${probe.latency_ms} ms` : probe.detail}</span>}
              </li>
            );
          })}
          {models.length === 0 && <li className="text-slate-500">Nenhum modelo próprio.</li>}
        </ul>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input list="wonka-models" value={adding} onChange={(e) => setAdding(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") add(); }}
            placeholder="provedor/modelo" className="w-80 rounded border border-line bg-ink px-2 py-0.5" />
          <datalist id="wonka-models">{known.slice(0, 400).map((k) => <option key={k} value={k} />)}</datalist>
          <button className="btn-ghost" onClick={add}>Adicionar</button>
          <button className="btn-primary" disabled={!modelsDirty} onClick={saveModels}>Salvar modelos</button>
        </div>
        {w.fallback.length > 0 && (
          <p className="mt-2 text-slate-500">Depois deles, nesta fábrica: {w.fallback.map((f) => `${f.provider}/${f.model}`).join(", ")}.</p>
        )}
      </section>

      <section className="rounded-md border border-line/60 bg-raised p-3">
        <h3 className="font-medium text-slate-100">Últimas leituras</h3>
        {w.recent.length === 0 ? <p className="mt-1 text-slate-500">O Wonka ainda não leu nada.</p> : (
          <table className="mt-1 w-full">
            <tbody>
              {w.recent.map((r, i) => (
                <tr key={i} className="text-slate-400">
                  <td className="pr-2 text-slate-500">{r.at.slice(8, 10)}/{r.at.slice(5, 7)} {r.at.slice(11, 16)}</td>
                  <td className="pr-2">{r.name}</td>
                  <td className="pr-2">{KIND[r.kind] ?? r.kind}</td>
                  <td className="pr-2">{r.story_id ?? r.sprint_id ?? "—"}</td>
                  <td className="text-right">{usd(r.usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="mt-1 text-slate-500">{w.causes_open} causa(s) aberta(s) nos Achados.</p>
      </section>
    </div>
  );
}

function FindingCard({ f, slug, causeTitle, onChanged, onOpenSprint, onOpenStory }: {
  f: FactoryFinding; slug: string; causeTitle?: string; onChanged: () => void; onOpenSprint: (id: string) => void; onOpenStory: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [commit, setCommit] = useState("");
  const [why, setWhy] = useState("");
  const sev = SEVERITY[f.severity] ?? SEVERITY.low;
  const resolved = f.status === "resolved";
  const vanished = f.status === "vanished" || f.status === "dismissed";
  const wonka = f.signal === "wonka";
  const effect = f.effect?.includes(">") ? f.effect.split(">").map((v) => `${Math.round(Number(v) * 100)}%`) : null;
  const here = f.factories.includes(slug);
  return (
    <li className={`rounded-md border border-line/60 bg-raised p-2 text-xs ${resolved || vanished ? "opacity-70" : ""}`}>
      <button className="w-full text-left" onClick={() => setOpen(!open)}>
        <div className="flex flex-wrap items-center gap-1 text-[10px]">
          <span className={`chip ${sev.cls}`}>{sev.label}</span>
          {wonka && <span className="chip bg-amber-900/50 text-amber-200" title="Causa achada pelo Wonka no código do Loompa: uma hipótese a conferir">causa · Wonka</span>}
          <span className="chip bg-slate-800 text-slate-400">{f.area}</span>
          {f.cause && <span className="chip bg-sky-900/40 text-sky-200" title={`Explicado pela causa ${f.cause}`}>causa: {causeTitle ?? f.cause}</span>}
          {f.judged && !f.cause && <span className="chip bg-slate-800 text-slate-300" title="O veredito do Wonka sobre este sintoma">Wonka: {f.judged === "normal" ? "funciona como previsto" : f.judged === "unclear" ? "sem conclusão" : f.judged}</span>}
          {effect && resolved && <span className="chip bg-emerald-900/40 text-emerald-200" title="A frequência do sintoma antes e depois da correção">caiu de {effect[0]} para {effect[1]}</span>}
          {f.status === "dismissed" && <span className="chip bg-slate-800 text-slate-300" title={f.effect}>não era defeito</span>}
          {!!f.provisional && <span className="chip bg-indigo-900/50 text-indigo-200" title="Limiar ainda não calibrado: lê o rastro, que a Sprint 1 não tinha">provisório</span>}
          {resolved && <span className="chip bg-emerald-900/50 text-emerald-200">resolvido {f.resolved_commit}</span>}
          {f.status === "vanished" && <span className="chip bg-slate-800 text-slate-300" title="Ausente nas duas últimas varreduras desta fábrica, sem correção registrada; volta a abrir se o sinal reaparecer">sumiu sem correção</span>}
          <span className="text-slate-500">visto em {f.seen_in}</span>
          <span className="ml-auto flex items-center gap-0.5" title="Varreduras, a mais recente à direita: ● visto · ○ ausente">
            {f.trend.map((t, i) => <span key={i} className={t.seen ? "text-amber-300" : "text-slate-600"} title={`${t.sprint_id ?? "período"} · ${t.factory}`}>{t.seen ? "●" : "○"}</span>)}
          </span>
        </div>
        <div className="mt-1 font-medium text-slate-100">{f.title}</div>
        <div className="text-slate-400">{f.detail}</div>
        {Object.keys(f.impact).length > 0 && (
          <div className="mt-0.5 text-slate-500">impacto: {Object.entries(f.impact).map(([k, v]) => `${k === "usd" ? `US$ ${v.toFixed(2)}` : `${v} ${IMPACT[k] ?? k}`}`).join(" · ")}</div>
        )}
      </button>
      {open && (
        <div className="mt-2 space-y-1 border-t border-white/10 pt-2">
          {f.hypothesis && <p className="text-sky-200"><span className="text-slate-500">hipótese {wonka ? "do Wonka" : "do Ops"}{f.hypothesis_at ? ` (escrita em ${f.hypothesis_at.slice(0, 10)}${f.hypothesis_window && f.hypothesis_window !== f.hypothesis_at.slice(0, 10) ? `, ${f.hypothesis_window}` : ""})` : ""}:</span> {f.hypothesis}</p>}
          {f.fix && <p className="text-sky-200"><span className="text-slate-500">correção sugerida (hipótese):</span> {f.fix}</p>}
          <div className="text-slate-500">evidência:</div>
          <ul className="space-y-0.5 text-slate-400">
            {f.evidence.slice(0, 8).map((ev, i) => {
              const story = typeof ev.story === "string" ? ev.story : null;
              const rest = Object.entries(ev).filter(([k]) => k !== "story" && k !== "command");
              return (
                <li key={i} className="font-mono text-[10px]">
                  {story && here ? <button className="text-sky-300 hover:underline" onClick={() => onOpenStory(story)}>{story}</button> : story}
                  {rest.length > 0 && ` ${rest.map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" ")}`}
                  {typeof ev.command === "string" && ev.command && <span className="ml-1 text-slate-500">→ {ev.command}</span>}
                </li>
              );
            })}
          </ul>
          {f.trend.some((t) => t.sprint_id && t.factory === slug) && (
            <div className="text-slate-500">sprints:{" "}
              {f.trend.filter((t) => t.sprint_id && t.factory === slug).map((t, i) => (
                <button key={i} className={`ml-1 hover:underline ${t.seen ? "text-amber-300" : "text-slate-500"}`} onClick={() => onOpenSprint(t.sprint_id as string)}>{t.sprint_id}{t.seen ? "" : " (ausente)"}</button>
              ))}
            </div>
          )}
          <div className="flex items-center gap-2 pt-1">
            {resolved || vanished ? (
              <button className="btn-ghost text-[11px]" onClick={async () => { await api.reopenFinding(f.signature); onChanged(); }}>Reabrir</button>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <input value={commit} onChange={(e) => setCommit(e.target.value)} placeholder="commit do Loompa que corrigiu" className="w-48 rounded border border-line bg-ink px-2 py-0.5 text-[11px]" />
                <button className="btn-ghost text-[11px]" disabled={!commit.trim()} onClick={async () => { await api.resolveFinding(f.signature, commit.trim()); onChanged(); }}>Marcar resolvido</button>
                <input value={why} onChange={(e) => setWhy(e.target.value)} placeholder="por que não é defeito" className="w-48 rounded border border-line bg-ink px-2 py-0.5 text-[11px]" />
                <button className="btn-ghost text-[11px]" disabled={!why.trim()} title="A hipótese não se confirmou no código: fica registrado, para medir quanto o Wonka acerta" onClick={async () => { await api.dismissFinding(f.signature, why.trim()); onChanged(); }}>Não era defeito</button>
              </div>
            )}
            <code className="ml-auto text-[10px] text-slate-600">{f.signature}</code>
          </div>
        </div>
      )}
    </li>
  );
}

const GATE: Record<string, string> = { spec: "da spec", plan: "do plano" };
const RULE: Record<string, string> = {
  cut: "texto cortado", edge_uncovered: "caso de borda sem critério", stale_name: "nome que não existe mais",
  library: "biblioteca não declarada", missing_file: "arquivo que não existe", reuse: "reaproveitar o que já existe",
};

/** Checks that stopped refusing because their alarms were mostly wrong (ADR-0061). The founder
 *  can put one back when the evidence was bad (ADR-0064): it refuses again, counting from zero. */
function DemotedGates({ slug }: { slug: string }) {
  const [rows, setRows] = useState<DemotedGate[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { setRows(await api.demotedGates(slug)); setErr(null); } catch (e) { setErr(String(e)); }
  }, [slug]);
  useEffect(() => { load(); }, [load]);
  if (!rows.length && !err) return null;
  return (
    <div className="mt-3 rounded-md border border-line/60 bg-raised p-2 text-xs">
      <div className="font-medium text-slate-100">Checagens que viraram só aviso</div>
      <p className="text-slate-400">Os alarmes delas foram quase sempre contestados, em histórias diferentes. Se a evidência foi ruim, volte a regra a valer: ela recusa de novo e a contagem recomeça.</p>
      {err && <p className="mt-1 text-red-300">{err}</p>}
      <ul className="mt-1 space-y-1">
        {rows.map((r) => (
          <li key={`${r.gate}:${r.rule}`} className="flex flex-wrap items-center gap-2">
            <span className="text-slate-200">Checagem {GATE[r.gate] ?? r.gate}: {RULE[r.rule] ?? r.rule}</span>
            <span className="text-slate-500">{r.kept} de {r.fired} alarmes contestados, em {r.stories} histórias</span>
            <button className="btn-ghost ml-auto text-[11px]" onClick={async () => { try { await api.restoreGate(slug, r.gate, r.rule); await load(); } catch (e) { setErr(String(e)); } }}>Voltar a valer</button>
          </li>
        ))}
      </ul>
    </div>
  );
}
