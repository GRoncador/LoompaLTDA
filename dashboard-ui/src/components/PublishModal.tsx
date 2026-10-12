import { useEffect, useState } from "react";
import { api } from "../api";
import type { PublishRelease, PublishView } from "../types";
import { Icon } from "./Icon";
import { Modal } from "./Modal";

const ENV: Record<string, string> = { staging: "Versão de teste", production: "Versão no ar" };
const SEVERITY: Record<string, string> = { high: "bg-red-900/60 text-red-200", medium: "bg-amber-900/60 text-amber-200", low: "bg-slate-700 text-slate-200" };
const SEVERITY_LABEL: Record<string, string> = { high: "grave", medium: "médio", low: "leve" };
const AREA: Record<string, string> = { hosting: "hospedagem", database: "banco de dados", auth: "login e contas", payments: "pagamentos", email: "envio de e-mails", storage: "armazenamento", framework: "framework", language: "linguagem", other: "outra área" };
const ADOPTION: Record<string, string> = { studying: "estudando a viabilidade", deciding: "esperando a sua decisão", adopting: "adotada; plano e instalação no backlog", rejected: "você decidiu não seguir", dropped: "estudo cancelado" };
const when = (iso: string) => (iso ? new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—");

function Release({ r, env }: { r: PublishRelease | null; env: "staging" | "production" }) {
  return (
    <div className="rounded-md border border-line/60 bg-raised/60 p-2">
      <div className="text-xs font-semibold text-slate-300">{ENV[env]}</div>
      {r ? (
        <>
          <a href={r.url} target="_blank" rel="noreferrer" className="mt-1 block truncate text-sm text-sky-300 hover:underline">{r.url}</a>
          <div className="mt-1 text-[11px] text-slate-400">
            publicada em {when(r.at)}
            {r.check && <> · conferência {r.check.ok ? <span className="text-emerald-300">ok</span> : <span className="text-amber-300">com problema</span>}</>}
            {r.accepted && <> · aceita por você em {when(r.accepted.at)}</>}
          </div>
        </>
      ) : (
        <div className="mt-1 text-xs text-slate-500">{env === "staging" ? "ainda não publicada" : "nada no ar: só depois do seu aceite"}</div>
      )}
    </div>
  );
}

/** Publishing (plan Phase 18, ADR-0044): where the product is, the founder's steps, the two
 *  versions, the upkeep register and the hosting bill. The decision itself is taken in a meeting,
 *  the chat or the opening brainstorm; production only with the founder's OK in the inbox. */
export default function PublishModal({ slug, onClose }: { slug: string; onClose: () => void }) {
  const [view, setView] = useState<PublishView | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.publish(slug).then(setView).catch((e) => setError(String(e))); }, [slug]);
  const c = view?.costs ?? {};
  // the founder's steps arrive one at a time: only the first open one is in the inbox now
  const firstOpen = view?.steps.findIndex((s) => s.owner === "founder" && !s.ok) ?? -1;
  return (
    <Modal title={<><Icon name="globe" className="mr-1.5 inline h-4 w-4 align-[-2px]" />Publicação</>} onClose={onClose} className="w-[96vw] max-w-4xl">
      {error && <p className="text-sm text-red-300">{error}</p>}
      {view && (
        <div className="space-y-4 text-sm">
          {view.platform === "local" || view.platform === "undecided" ? (
            <div className="rounded-md border border-line/60 bg-raised/60 p-3 text-slate-300">
              {view.platform === "local"
                ? "O produto fica só no seu computador por enquanto."
                : "Você quer o produto no ar; a escolha da plataforma está na Caixa de Entrada."}
              <p className="mt-1 text-xs text-slate-400">Para publicar, diga numa reunião, no chat ou no brainstorm de abertura (por exemplo, “quero colocar no ar”). A fábrica publica em:</p>
              <ul className="mt-1 space-y-0.5 text-xs text-slate-400">
                {Object.entries(view.choices).map(([k, v]) => <li key={k}><span className="text-slate-200">{v.label}</span>: {v.about}</li>)}
                <li><span className="text-slate-200">Qualquer outra</span>: diga o nome; a fábrica estuda se vale a pena, você decide, e ela aprende a publicar lá.</li>
              </ul>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2 text-slate-300">
                <span className="chip bg-sky-900/60 text-sky-200">{view.label}</span>
                {view.learned && <span className="text-xs text-slate-400">receita aprendida{view.recipes.find((r) => r.in_use)?.proven ? ", já ensaiada" : ", ainda sem ensaio na versão de teste"}</span>}
                {view.story_id && <span className="text-xs text-slate-400">preparação na história {view.story_id}</span>}
                {view.staging_due && <span className="text-xs text-amber-300">versão nova esperando para ir ao teste</span>}
                {view.budget_usd_month > 0 && <span className="text-xs text-slate-400">orçamento da hospedagem: US$ {view.budget_usd_month.toFixed(0)}/mês</span>}
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                <Release r={view.staging} env="staging" />
                <Release r={view.production} env="production" />
              </div>
              <section>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Passos</h3>
                <ul className="mt-1 space-y-1">
                  {view.steps.map((s, i) => (
                    <li key={s.key} className="flex items-start gap-2 text-xs">
                      {s.owner === "factory" ? <Icon name="wrench" className="mt-0.5 h-3.5 w-3.5 text-slate-400" /> : s.ok ? <Icon name="check" className="mt-0.5 h-3.5 w-3.5 text-emerald-400" /> : <Icon name="user" className="mt-0.5 h-3.5 w-3.5 text-amber-300" />}
                      <span className={s.owner === "founder" && !s.ok ? "text-slate-100" : "text-slate-400"}>
                        {s.title}
                        {s.owner === "founder" && !s.ok && (i === firstOpen
                          ? <span className="text-amber-300"> · com você, na Caixa de Entrada{s.missing ? `: ${s.missing}` : ""}</span>
                          : <span className="text-slate-500"> · chega depois do passo anterior</span>)}
                        {s.owner === "factory" && <span className="text-slate-500"> · a fábrica faz</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
              <section>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Conta do servidor</h3>
                {c.at ? (
                  <p className="mt-1 text-xs text-slate-300">
                    {c.known
                      ? <>Este mês: US$ {(c.usd ?? 0).toFixed(2)}{c.projected != null && <> · projeção US$ {c.projected.toFixed(2)}</>}{c.budget ? <> · orçamento US$ {c.budget.toFixed(2)}</> : null}</>
                      : <>Sem leitura: {c.reason}</>}
                    <span className="text-slate-500"> · lida em {when(c.at)}</span>
                  </p>
                ) : <p className="mt-1 text-xs text-slate-500">Lida na primeira manutenção, depois da primeira publicação.</p>}
              </section>
              <section>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Manutenção {view.last_upkeep && <span className="normal-case tracking-normal text-slate-500">· última em {when(view.last_upkeep)}</span>}</h3>
                {view.register.length === 0 ? <p className="mt-1 text-xs text-slate-500">Nenhum problema registrado.</p> : (
                  <ul className="mt-1 space-y-1">
                    {view.register.map((r) => (
                      <li key={r.signature} className="flex items-start gap-2 text-xs">
                        <span className={`chip ${SEVERITY[r.severity] ?? SEVERITY.low}`}>{SEVERITY_LABEL[r.severity] ?? r.severity}</span>
                        <span className="text-slate-200">{r.title}</span>
                        <span className="text-slate-500">visto {r.count}x · último {when(r.last_seen)}{r.story_id && <> · card {r.story_id}</>}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}
          {(view.adoptions.length > 0 || view.recipes.length > 0) && (
            <section>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Tecnologias em adoção</h3>
              <ul className="mt-1 space-y-1">
                {view.adoptions.map((a) => (
                  <li key={a.id} className="text-xs">
                    <span className="text-slate-100">{a.technology}</span>
                    <span className="text-slate-500"> · {AREA[a.area] ?? a.area} · </span>
                    <span className={a.status === "deciding" ? "text-amber-300" : "text-slate-300"}>{ADOPTION[a.status] ?? a.status}</span>
                    <span className="text-slate-500"> · estudo {a.viability_story}{a.chain.length > 0 && <> · histórias {a.chain.join(", ")}</>}</span>
                  </li>
                ))}
                {view.recipes.map((r) => (
                  <li key={r.name} className="text-xs">
                    <span className="text-slate-100">Receita {r.label}</span>
                    <span className="text-slate-500"> · </span>
                    {!r.valid ? <span className="text-red-300">com problema (há um card para corrigir)</span>
                      : !r.approved ? <span className="text-amber-300">esperando a sua aprovação na Caixa de Entrada</span>
                      : r.proven ? <span className="text-emerald-300">aprovada e ensaiada</span>
                      : <span className="text-slate-300">aprovada; ensaio na próxima versão de teste</span>}
                    {r.in_use && <span className="text-slate-500"> · em uso</span>}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </Modal>
  );
}
