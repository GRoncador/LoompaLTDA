import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { ChatReply, Choice, DocEdit, LiveCall, Consultant, Conversation, ConversationKind, DraftItem, EpicIdea, Kickoff, MeetingMode, Opinion, ProductEpic, SprintContext } from "../types";
import { Modal } from "./Modal";
import { Icon } from "./Icon";
import { ChatText } from "./Markdown";
import { loompaName, ROLE_NAME } from "../names";

const COPY: Record<ConversationKind, { title: React.ReactNode; hint: string; placeholder: string; agent: string }> = {
  meeting: {
    title: <><Icon name="calendar" /> Reunião de Sprint com o Product Owner</>,
    hint: "O sprint sai do que já está no backlog. O Gerente de Produto abre com o status do produto e o Product Owner com o do trabalho; peça a sugestão do Product Owner ou converse sobre os cards. Uma ideia nova vai ao Gerente de Produto, que discute e, se você quiser, manda ao Product Owner.",
    placeholder: "Ex.: Quais cards do backlog estão prontos para este sprint? O S-004 pode vir antes do S-007?",
    agent: "Product Owner Loompa",
  },
  brainstorm: {
    title: <><Icon name="lightbulb" /> Brainstorm com o Gerente de Produto</>,
    hint: "Pense em voz alta. O Gerente de Produto chama o Analista de Negócio ou o Arquiteto quando a ideia pede, e os pareceres voltam preliminares. Aprove o rumo (1º OK), o Product Owner propõe os cards e você grava (2º OK).",
    placeholder: "Ex.: Como podemos tornar o primeiro acesso dos clientes mais simples?",
    agent: "Product Manager Loompa",
  },
  review: {
    title: <><Icon name="clipboard" /> Revisão do pedido com o Product Owner</>,
    hint: "O Product Owner não gravou o card. Esclareça ou corrija o pedido e ele revê; se mesmo assim quiser o card, a palavra final é sua.",
    placeholder: "Explique melhor o pedido…",
    agent: "Product Owner Loompa",
  },
  docs: {
    title: <><Icon name="bookOpen" /> Documentos com o Diretor</>,
    hint: "Tire dúvidas sobre os documentos da empresa. Uma mudança no modelo de negócio, no cliente, na marca ou na constituição vira uma edição para você aplicar na hora; um documento publicado (termos, página, guia) vira card para o Product Owner.",
    placeholder: "Ex.: O que o documento de negócio diz sobre o público-alvo? Proponha atualizar a seção de personas.",
    agent: "Master Loompa",
  },
};

const KIND_LABEL: Record<string, string> = {
  feature: "funcionalidade",
  bugfix: "correção",
  research: "pesquisa",
  debt: "débito técnico",
  infra: "infraestrutura",
  design: "design / UX",
  security: "segurança",
  docs: "documentação",
  upkeep: "manutenção",
};
const STAGE_LABEL: Record<string, string> = {
  BACKLOG: "backlog", SPEC: "especificação", PLAN: "plano", DEV: "desenvolvimento", TEST: "testes", REVIEW: "revisão",
  AWAITING_FOUNDER: "aguardando decisão", DONE: "concluída", CANCELLED: "cancelada",
};

// api.ts throws `${status} ${body}`; the body is FastAPI's {"detail": "..."}.
function detail(e: unknown): string {
  const raw = String(e instanceof Error ? e.message : e);
  const json = raw.slice(raw.indexOf("{"));
  try { return String(JSON.parse(json).detail ?? raw); } catch { return raw; }
}

export default function ChatModal({ slug, kind, resumeId, initialText, epicId, kickoff = false, commercial = false, onBrainstorm, onClose }: {
  slug: string; kind: ConversationKind; resumeId?: string; initialText?: string; epicId?: string; kickoff?: boolean; commercial?: boolean;
  onBrainstorm?: (text: string) => void; onClose: () => void;
}) {
  const [conv, setConv] = useState<Conversation | null>(null);
  const [sprints, setSprints] = useState<SprintContext | null>(null);
  const [text, setText] = useState(initialText ?? "");
  const [pending, setPending] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [waitingFor, setWaitingFor] = useState<string | null>(null); // who is thinking right now
  const [err, setErr] = useState<string | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [goal, setGoal] = useState("");
  const [consultants, setConsultants] = useState<Consultant[]>([]);
  const [activeEpics, setActiveEpics] = useState<ProductEpic[]>([]);
  const [openEpics, setOpenEpics] = useState<ProductEpic[]>([]); // the split's epic picker (ADR-0068)
  const focus = useRef(epicId ?? ""); // a brainstorm about one epic files its cards in it
  const [recording, setRecording] = useState(false);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const opening = useRef(false);

  const current: ConversationKind = conv?.kind ?? kind;
  const copy = COPY[current];
  const isMeeting = current === "meeting";
  const isReview = current === "review";
  const isDocs = current === "docs";
  const open = !conv || conv.status === "open";
  const items = conv?.draft.items ?? [];
  const inSprint = items.filter((i) => i.in_sprint);
  const proposal = conv?.draft.proposal ?? null;
  const running = sprints?.running ?? null;
  const planned = sprints?.planned ?? null;
  // with a sprint running the founder says what the meeting is about first (ADR-0018)
  const choosing = isMeeting && !!conv && conv.mode === null && conv.status === "open";
  const isCurrent = isMeeting && conv?.mode === "current";
  const members = conv?.draft.members ?? [];
  const joining = isCurrent ? inSprint.filter((i) => !i.story_id || !members.includes(i.story_id)) : inSprint;
  // the sprint starts (or joins) only after the Product Owner's proposal, and only with cards it saw
  const unseen = proposal ? joining.filter((i) => !proposal.keys.includes(i.key)).map((i) => i.key) : joining.map((i) => i.key);
  const reviewed = !!proposal && unseen.length === 0;
  // One amber per window (founder, 28/10): the natural next step. While the founder writes it is
  // sending; otherwise the step the meeting is at. Everything else is ghost or not shown.
  const typing = !!text.trim();
  const tone = (next: boolean) => (next && !typing ? "btn-primary" : "btn-ghost");
  const canStart = reviewed && inSprint.length > 0 && !running;
  const canPlan = reviewed && inSprint.length > 0;
  const canApply = joining.length === 0 || reviewed;
  const reviewingPlanned = isMeeting && !isCurrent && !running && !!planned && conv?.draft.sprint_id === planned.id;
  const founderTurns = conv?.turns.filter((t) => t.who === "founder").length ?? 0;
  const review = conv?.draft.review ?? null;
  // ADR-0062: a new idea goes to the Product Manager, who takes the turns until the founder ends it
  const pm = conv?.draft.pm ?? null;
  const pmOpen = isMeeting && pm?.status === "open";
  const pmOffer = isMeeting ? conv?.draft.pm_offer ?? "" : "";
  const speaker = pmOpen ? "Product Manager Loompa" : copy.agent;

  const [epicsAt, setEpicsAt] = useState(0); // bumped when an epic is born here (ADR-0071)
  useEffect(() => {
    if (kind === "brainstorm") {
      api.product(slug).then((v) => {
        setActiveEpics(v.epics.filter((e) => e.status === "running" || e.status === "next"));
        setOpenEpics(v.epics.filter((e) => ["later", "next", "running", "measuring"].includes(e.status)));
      }).catch(() => {});
    }
  }, [slug, kind, epicsAt]);

  useEffect(() => {
    if (resumeId) {
      api.conversation(slug, resumeId).then((r) => { setConv(r.conversation); setRemote(!!r.proposing); if (r.sprints) setSprints(r.sprints); if (r.consultants) setConsultants(r.consultants); }).catch((e) => setErr(detail(e)));
    } else if (kind === "meeting" && !opening.current) {
      // opened in code: the PM's product status, then the PO's summary of the work (ADR-0062)
      opening.current = true;
      setBusy(true); setWaitingFor("Abrindo a reunião");
      api.openConversation(slug, "meeting", "").then((r) => { setConv(r.conversation); setRemote(!!r.proposing); if (r.sprints) setSprints(r.sprints); }).catch((e) => setErr(detail(e))).finally(() => { setBusy(false); setWaitingFor(null); });
    } else if (kind === "brainstorm" && !opening.current) {
      if (initialText && initialText.trim()) {
        opening.current = true;
        setPending(initialText.trim());
        run(() => api.openConversation(slug, "brainstorm", initialText.trim(), focus.current), "O Gerente de Produto está pensando").then(() => {
          setPending(null);
        });
      } else if (kickoff) {
        // a new factory's opening (plan 10.10): the fixed first question is waiting in the session
        opening.current = true;
        api.openConversation(slug, "brainstorm", "").then((r) => { setConv(r.conversation); setRemote(!!r.proposing); if (r.consultants) setConsultants(r.consultants); }).catch((e) => setErr(detail(e)));
      }
    } else if (kind === "docs" && !opening.current) {
      opening.current = true;
      if (initialText && initialText.trim()) {
        setPending(initialText.trim());
        run(() => api.openConversation(slug, "docs", initialText.trim()), "O Diretor está pesquisando no Vault").then(() => {
          setPending(null);
        });
      } else {
        run(() => api.openConversation(slug, "docs", ""), "O Diretor está abrindo os documentos").then(() => {});
      }
    }
  }, [slug, resumeId, kind, kickoff, initialText]);
  useEffect(() => { setGoal(conv?.draft.goal ?? ""); }, [conv?.draft.goal]);
  // Founder, 20/11: while a model thinks the window follows the live text down (unless the
  // founder scrolled up); a new answer opens at its first line, not at its end.
  const scroller = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const seenTurns = useRef<number | null>(null);
  const toBottom = () => { const el = scroller.current; if (el) el.scrollTop = el.scrollHeight; };
  useEffect(() => {
    const n = conv?.turns.length ?? 0;
    const before = seenTurns.current;
    seenTurns.current = n;
    if (pending) { following.current = true; toBottom(); return; }
    if (!conv || n === 0) return;
    const firstNew = before === null ? n - 1 : before;
    const idx = conv.turns.findIndex((t, i) => i >= firstNew && t.who === "agent");
    const el = idx >= 0 ? scroller.current?.querySelector<HTMLElement>(`[data-turn="${idx}"]`) : null;
    if (el && scroller.current) scroller.current.scrollTop = el.offsetTop - 8; // the scroller is the offset parent
    else toBottom();
  }, [conv?.turns.length, pending]);
  useEffect(() => {
    if (!busy) return;
    following.current = true;
    toBottom();
    const t = setInterval(() => { if (following.current) toBottom(); }, 400);
    return () => clearInterval(t);
  }, [busy]);

  const apply = (r: ChatReply) => {
    setConv(r.conversation);
    if (r.sprints) setSprints(r.sprints);
    if (r.consultants) setConsultants(r.consultants);
    setNotes(r.turn?.ignored ?? r.report?.ignored ?? []);
  };
  const run = async (fn: () => Promise<ChatReply>, who: string | null = null): Promise<boolean> => {
    setBusy(true); setErr(null); setWaitingFor(who);
    try { apply(await fn()); return true; } catch (e) { setErr(detail(e)); return false; } finally { setBusy(false); setWaitingFor(null); }
  };

  const sendText = async (customText: string) => {
    const t = customText.trim();
    if (!t || busy) return;
    setText(""); setPending(t);
    const ok = await run(async () => {
      if (!conv) return api.openConversation(slug, kind, t, kind === "brainstorm" ? focus.current : "");
      if (kind === "brainstorm" && focus.current && conv.draft.focus_epic !== focus.current) await api.focusEpic(slug, conv.id, focus.current);
      return api.say(slug, conv.id, t);
    }, `${loompaName(speaker)} está pensando`);
    setPending(null);
    if (!ok) setText(t);
  };

  const send = async () => {
    await sendText(text);
  };
  const edit = (ops: Record<string, unknown>[]) => conv && run(() => api.editDraft(slug, conv.id, ops));
  // ADR-0089: an optional step of the opening left for later; the host then moves on
  const skipStep = async (key: string, title: string) => {
    if (!conv) return;
    const resuming = conv.draft.kickoff?.skipped?.includes(key);
    const ok = await edit([{ op: "skip_step", step: key }]);
    if (ok && !resuming) await sendText(`Vamos deixar “${title}” para depois e seguir.`);
  };
  // Saved quietly (no `busy`): a blur must not disable the button the founder is about to click.
  const saveGoal = () => {
    if (!open || !conv || goal === conv.draft.goal) return;
    api.editDraft(slug, conv.id, [{ op: "goal", text: goal }]).then(apply).catch((e) => setErr(detail(e)));
  };
  // closed while an agent or Product Owner works: it goes on, and the inbox tells when it is done
  const proposing = useRef(false);
  // reopened while a proposal started earlier still runs: wait for it here, no note
  const [remote, setRemote] = useState(false);
  useEffect(() => {
    if (!remote || !conv) return;
    const t = setInterval(() => {
      api.conversation(slug, conv.id).then((r) => { if (!r.proposing) { apply(r); setRemote(false); } }).catch(() => {});
    }, 3000);
    return () => clearInterval(t);
  }, [remote, slug, conv?.id]);
  // what this meeting or brainstorm has spent so far, in the window's corner (founder, 28/10)
  const [cost, setCost] = useState<number | null>(null);
  const costed = kind === "meeting" || kind === "brainstorm";
  useEffect(() => {
    if (!costed || !conv) return;
    const poll = () => api.conversationCost(slug, conv.id).then((r) => setCost(r.cost_usd)).catch(() => {});
    poll();
    const t = setInterval(poll, busy || remote ? 2000 : 6000);
    return () => clearInterval(t);
  }, [costed, slug, conv?.id, busy, remote]);
  // a background step (the market discovery, live 20/11) joins the conversation later: an open
  // window picks up turns it has not seen while nobody is typing or waiting
  useEffect(() => {
    if (!conv || conv.status !== "open" || busy || remote) return;
    const t = setInterval(() => {
      api.conversation(slug, conv.id).then((r) => {
        setConv((cur) => (cur && r.conversation.turns.length > cur.turns.length ? r.conversation : cur));
      }).catch(() => {});
    }, 8000);
    return () => clearInterval(t);
  }, [slug, conv?.id, conv?.status, busy, remote]);
  const propose = async () => {
    if (!conv) return;
    proposing.current = true;
    try { await run(() => api.propose(slug, conv.id), "O Product Owner está montando a proposta"); } finally { proposing.current = false; }
  };
  const commit = (start: boolean, force = false, planNext = false) => conv && run(() => api.commit(slug, conv.id, { start_sprint: start, plan_next: planNext, goal, run: true, force }), start ? "Começando o sprint" : isCurrent ? "Aplicando as mudanças no sprint" : null);
  const choose = (mode: MeetingMode) => conv && run(() => api.chooseMode(slug, conv.id, mode));
  const callPm = () => conv && run(() => api.callPm(slug, conv.id), "O Gerente de Produto está chegando à reunião");
  const pmDecide = (send: boolean) => conv && run(() => api.pmDecide(slug, conv.id, send), send ? "O Product Owner está lendo a ideia para o backlog" : null);
  const discard = async () => {
    if (!conv) return; // confirmed by the trash button itself (no window.confirm: Safari, 28/10)
    // not through `run`: it must work while the Product Owner is still proposing (it cancels it)
    try { await api.discard(slug, conv.id); proposing.current = false; onClose(); } catch (e) { setErr(detail(e)); }
  };
  // a conversation closed while an agent thinks continues in the background; empty unused ones are discarded
  const close = () => {
    if (conv && (busy || pending || proposing.current || remote)) {
      api.detach(slug, conv.id).catch(() => {});
    } else if (
      conv &&
      !busy &&
      !pending &&
      (conv.kind === "meeting" || conv.draft.kickoff) &&
      conv.status === "open" &&
      founderTurns === 0 &&
      !proposal
    ) {
      api.discard(slug, conv.id).catch(() => {});
    }
    onClose();
  };
  // a brainstorm (ADR-0020): the founder asks a role directly, with the text box as the question
  const consult = async (c: Consultant) => {
    const q = text.trim();
    if (!q || busy) return;
    const opened = conv ?? await api.openConversation(slug, "brainstorm", "").then((r) => { apply(r); return r.conversation; }).catch((e) => { setErr(detail(e)); return null; });
    if (!opened) return;
    setText(""); setPending(`Parecer do ${c.role}: ${q}`);
    const ok = await run(() => api.consult(slug, opened.id, c.role, q), `O ${c.role[0].toUpperCase()}${c.role.slice(1)} está preparando o parecer`);
    setPending(null);
    if (!ok) setText(q);
  };
  const approve = (force = false) => conv && run(() => api.approve(slug, conv.id, force), "O Product Owner está dividindo o rumo em cards");
  // ADR-0071: the answer to "this direction looks like an epic", then the first OK
  const chooseEpic = async (body: Parameters<typeof api.epicChoice>[2]) => {
    if (!conv || !(await run(() => api.epicChoice(slug, conv.id, body)))) return;
    if (body.choice === "new") setEpicsAt((n) => n + 1);
    await approve();
  };
  const reopen = () => conv && run(() => api.reopen(slug, conv.id));
  // plan 16.2: the Analyst's cited competitors, then the PM's Lean Canvas and hypotheses
  const discover = () => conv && run(() => api.discover(slug, conv.id) as never, "Pedindo a pesquisa ao Analista");
  const editSplit = (ops: Record<string, unknown>[]) => conv && run(() => api.editDraft(slug, conv.id, ops, true));
  const toBrainstorm = async () => {
    if (!conv) return;
    const said = conv.turns.filter((t) => t.who === "founder").map((t) => t.text).join("\n");
    if (await run(() => api.discard(slug, conv.id))) onBrainstorm?.(said);
  };

  const toggleRecord = async () => {
    if (recording) { rec.current?.stop(); setRecording(false); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      chunks.current = [];
      mr.ondataavailable = (e) => chunks.current.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setBusy(true);
        try {
          const { text: heard } = await api.transcribe(slug, new Blob(chunks.current, { type: "audio/webm" }));
          setText((g) => (g ? `${g}\n${heard}` : heard));
        } catch { setErr("Ditado por voz indisponível: instale loompa-core[voice]."); } finally { setBusy(false); }
      };
      mr.start();
      rec.current = mr;
      setRecording(true);
    } catch { setErr("Microfone não autorizado."); }
  };

  const done = conv && conv.status !== "open";
  const startHint = running && !isCurrent ? `O ${running.id} ainda está rodando: só um sprint por vez`
    : !proposal ? "Peça a proposta do Product Owner antes de começar"
    : inSprint.length === 0 ? "Marque ao menos um card para o sprint"
    : unseen.length ? `${unseen.join(", ")} entrou depois da proposta: peça uma nova`
    : undefined;
  // the running sprint changes: cards in or out, a restart, or the cancel
  const changed = joining.length > 0 || !!conv?.draft.cancel_sprint
    || items.some((i) => (isCurrent && !!i.story_id && members.includes(i.story_id) && !i.in_sprint) || i.restart);
  // something the meeting would write to the backlog besides a sprint
  const unsaved = items.some((i) => !i.story_id) || Object.keys(conv?.draft.retire ?? {}).length > 0
    || (conv?.draft.grooming ?? []).some((g) => g.accepted === true);
  const applyHint = canApply ? undefined
    : !proposal ? "O Product Owner avalia o que entra no sprint: peça a avaliação dele"
    : `${unseen.join(", ")} entrou depois da avaliação: peça uma nova`;
  return (
    <Modal full title={copy.title} onClose={close}
      actions={conv && conv.status === "open" ? <TrashButton what={isReview ? "Desistir deste pedido? Nada será gravado." : isMeeting ? "Descartar a reunião? Nada do rascunho é aplicado." : "Descartar esta conversa? Nada do rascunho será salvo."} onConfirm={discard} /> : undefined}>
      <div className="flex items-start gap-3">
        <p className="flex-1 text-xs text-slate-400">{copy.hint}</p>
        {costed && cost !== null && (
          <span className="flex-shrink-0 rounded-md border border-line bg-ink/60 px-2 py-0.5 text-[11px] tabular-nums text-slate-300"
            title="O que os modelos já custaram nesta conversa, somando todos os papéis chamados">
            {busy || remote ? <span className="mr-1 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400 align-middle" /> : null}
            Custo US$ {cost.toLocaleString("pt-BR", { minimumFractionDigits: cost < 1 ? 3 : 2, maximumFractionDigits: cost < 1 ? 3 : 2 })}
          </span>
        )}
      </div>
      {conv?.limits.map((l, i) => <p key={i} className="mt-2 rounded-md border border-amber-700/60 bg-amber-900/30 px-2 py-1 text-xs text-amber-100">{l}</p>)}
      <div className="mt-3 grid gap-3 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section className="flex h-[calc(100dvh-8.25rem)] min-h-[360px] flex-col rounded-md border border-line bg-ink/40">
          <div ref={scroller} className="scroll-thin relative flex-1 space-y-2 overflow-y-auto p-3 text-sm"
            onScroll={(e) => { const el = e.currentTarget; following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
            {!conv && !pending && !busy && (
              <div className="space-y-3">
                <p className="text-slate-500">{copy.placeholder}</p>
                {current === "brainstorm" && activeEpics.length > 0 && (
                  <div className="rounded-md border border-brand/40 bg-brand/10 p-2.5 text-xs">
                    <div className="flex items-center gap-1.5 font-semibold text-brand"><Icon name="lightbulb" className="h-3.5 w-3.5" />Brainstorm focado em um Épico ativo</div>
                    <p className="mt-0.5 text-slate-300">
                      Selecione um épico para iniciar o brainstorm com o Gerente de Produto propondo o rumo e as ideias que faltam para concluí-lo:
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {activeEpics.map((ep) => (
                        <button
                          key={ep.id}
                          disabled={busy}
                          className="chip border border-brand/50 bg-ink hover:border-brand hover:text-white text-left transition-colors"
                          onClick={() => {
                            const p = `Quero fazer um brainstorm focado no épico ativo '${ep.name}' (${ep.id})${ep.goal ? ` · Meta: ${ep.goal}` : ""}${ep.metric ? ` · Métrica: ${ep.metric}` : ""}. Antes de propor qualquer coisa, me diga em poucas linhas o que já existe e o que falta, e pergunte o que eu quero mudar, completar ou deixar de fora neste épico.`;
                            focus.current = ep.id;
                            sendText(p);
                          }}
                        >
                          <span className="font-medium text-amber-200">{ep.name}</span>
                          <span className="text-[10px] text-slate-400">({ep.done}/{ep.cards} cards)</span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
            {conv?.turns.map((t, i) => <div key={i} data-turn={i}><Bubble who={t.who} name={loompaName(t.name || copy.agent)} text={t.text} changes={t.changes} /></div>)}
            {(conv?.draft.doc_edits ?? []).filter((e) => e.status !== "discarded").map((e) => (
              <DocEditCard key={e.id} edit={e} busy={busy}
                onApply={() => conv && run(() => api.applyDocEdit(slug, conv.id, e.id), "Gravando o documento e conferindo o que mais ele afeta")}
                onDiscard={() => conv && run(() => api.discardDocEdit(slug, conv.id, e.id))}
                onAdjust={open ? () => { setText(`Ajuste na edição de ${DOC_TITLE[e.doc] ?? e.doc}: `); inputRef.current?.focus(); } : undefined}
                onImpact={(pid, accept) => conv && run(async () => { const r = await api.answerDocImpact(slug, conv.id, e.id, pid, accept); if (r.done) setNotes([r.done]); return r; })} />
            ))}
            {open && !busy && !pending && (conv?.draft.choices?.length ?? 0) > 0 && conv?.turns[conv.turns.length - 1]?.who === "agent" && (
              <ChoiceBox key={conv.turns.length} choices={conv.draft.choices!} onSend={sendText}
                onFill={(line) => { setText((t) => (t.trim() ? `${t.trim()}\n${line}` : `${line}\n`)); inputRef.current?.focus(); }} />
            )}
            {pending && <Bubble who="founder" name="" text={pending} changes={[]} />}
            {busy && waitingFor && (conv ? <LiveThinking slug={slug} convId={conv.id} label={waitingFor} /> : <p className="text-xs text-slate-500">{waitingFor}…</p>)}
            {remote && !busy && conv && <LiveThinking slug={slug} convId={conv.id} label={kind === "meeting" || (conv.draft.approved && !conv.draft.split) ? "O Product Owner está montando a proposta" : "A fábrica está respondendo"} />}
          </div>
          {notes.length > 0 && <div className="border-t border-line px-3 py-1 text-[11px] text-amber-300">{notes.map((n, i) => <div key={i}>! {n}</div>)}</div>}
          {open ? (
            <div className="border-t border-line p-2">
              {pmOpen && pm && (
                <div className="mb-2 space-y-1.5 rounded-md border border-violet-700/60 bg-violet-950/30 p-2 text-xs">
                  <div className="text-[10px] uppercase tracking-wide text-violet-300">O Gerente de Produto está na reunião · o sprint espera</div>
                  {pm.ideas.length > 0 ? (
                    <ul className="space-y-0.5 text-slate-300">{pm.ideas.map((i) => <li key={i.key}>• {i.title}</li>)}</ul>
                  ) : <p className="text-slate-400">{pm.idea || "Conte a ideia nova na conversa."}</p>}
                  {pm.recommend && <p className="text-slate-400">Recomendação dele: {pm.recommend === "send" ? "mandar ao Product Owner" : "descartar"}.</p>}
                  <div className="flex gap-2">
                    <button className={`${tone(true)} flex-1`} disabled={busy || (!pm.ideas.length && !pm.idea)} title="O Product Owner lê cada card (repetido, vago, grande demais) e grava o que aprovar no backlog" onClick={() => pmDecide(true)}>Mandar ao Product Owner</button>
                    <button className="btn-ghost flex-1" disabled={busy} title="Nada entra no backlog; o Product Owner retoma a reunião" onClick={() => pmDecide(false)}>Descartar a ideia</button>
                  </div>
                </div>
              )}
              {isMeeting && conv?.mode && !pmOpen && pmOffer && (
                <div className="mb-2 rounded-md border border-violet-700/60 bg-violet-950/30 p-2 text-xs text-slate-300">
                  Ideia nova para o Gerente de Produto: “{pmOffer}”
                  <button className="btn-ghost ml-2 px-1.5 py-0 text-[11px]" disabled={busy} onClick={callPm}>Chamar o Gerente de Produto</button>
                </div>
              )}
              {/* a question for a consultant is the text being written: offered only then */}
              {current === "brainstorm" && open && typing && consultants.length > 0 && !conv?.draft.split && (
                <div className="mb-1 flex flex-wrap items-center gap-1 text-[11px]">
                  <span className="text-slate-500">Perguntar a:</span>
                  {consultants.map((c) => (
                    <button key={c.role} className="btn-ghost px-2 py-0.5 text-[11px]" disabled={busy}
                      title={`${ROLE_LABEL[c.role] ?? c.role}: ${c.label}. A pergunta é o texto da caixa abaixo; o parecer volta preliminar.`}
                      onClick={() => consult(c)}>{ROLE_LABEL[c.role] ?? c.role}</button>
                  ))}
                </div>
              )}
              <textarea
                ref={inputRef} value={text} rows={3} disabled={(busy && !!pending) || choosing}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                placeholder={choosing ? "Escolha ao lado do que trata a reunião" : "Escreva e tecle Enter (Shift+Enter quebra a linha)"}
                className="w-full resize-none rounded-md border border-line bg-ink p-2 text-sm"
              />
              <div className="mt-1 flex items-center gap-2">
                <button className={recording ? "btn bg-red-600 text-white" : "btn-ghost"} onClick={toggleRecord} disabled={busy}>{recording ? <><Icon name="stop" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Parar ditado</> : <><Icon name="mic" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Ditar</>}</button>
                {isMeeting && conv?.mode && !pmOpen && !pmOffer && (
                  <button className="btn-ghost text-xs" disabled={busy} title="Uma ideia nova não entra pela reunião de sprint: o Gerente de Produto discute e, se você quiser, manda ao Product Owner" onClick={callPm}>
                    <Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Ideia nova
                  </button>
                )}
                <div className="mx-auto" />
                <button className={typing ? "btn-primary" : "btn-ghost"} disabled={busy || !typing || choosing} onClick={send}>Enviar</button>
              </div>
            </div>
          ) : (
            <div className="border-t border-line p-3 text-right"><button className="btn-primary" onClick={onClose}>Fechar</button></div>
          )}
        </section>

        {current === "brainstorm" ? (
          <BrainstormPanel conv={conv} consultants={consultants} busy={busy} open={open} question={text.trim()} epics={openEpics}
            onConsult={consult} onEdit={(ops) => edit(ops)} onEditSplit={editSplit} onApprove={approve} onChooseEpic={chooseEpic} onReopen={reopen} onDiscover={commercial ? discover : undefined}
            onCommit={(force) => commit(false, !!force)} onSkip={skipStep} />
        ) : isReview ? (
          <ReviewPanel conv={conv} review={review} busy={busy} open={open} founderTurns={founderTurns}
            onForce={() => commit(false, true)} onBrainstorm={onBrainstorm ? toBrainstorm : undefined} />
        ) : isDocs ? (
          <DocsPanel conv={conv} busy={busy} open={open} onEdit={(ops) => edit(ops)} onCommit={async () => { if (await commit(false)) onClose(); }} />
        ) : choosing && running ? (
          <section className="flex h-[calc(100dvh-8.25rem)] min-h-[360px] flex-col justify-center gap-3 rounded-md border border-line bg-ink/40 p-4">
            <h4 className="text-sm font-semibold">Do que trata esta reunião?</h4>
            <button className="btn-primary text-left" disabled={busy} onClick={() => choose("current")}>
              <Icon name="wrench" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Ajustar o {running.id} em andamento
              <span className="mt-0.5 block text-[11px] font-normal opacity-80">tirar ou incluir cards, recomeçar uma história, cancelar o sprint; discutir alternativas, dependências e bloqueios</span>
            </button>
            <button className="btn-ghost text-left" disabled={busy} onClick={() => choose("next")}>
              <Icon name="calendar" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Pré-montar o próximo sprint <span className="text-amber-300">(não recomendado)</span>
              <span className="mt-0.5 block text-[11px] font-normal text-slate-400">ele espera o {running.id} terminar e começa por uma nova reunião; o que este sprint ensinar ainda não entrou</span>
            </button>
          </section>
        ) : (
          <section className="flex h-[calc(100dvh-8.25rem)] min-h-[360px] flex-col rounded-md border border-line bg-ink/40">
            <div className="flex items-center justify-between border-b border-line px-3 py-2">
              <h4 className="text-sm font-semibold">
                {isCurrent ? `${conv?.draft.sprint_id} em andamento` : isMeeting ? (running ? "Próximo sprint (fica montado)" : "Rascunho do backlog e do sprint") : "Rascunho de ideias"}
              </h4>
              <span className="text-[11px] text-slate-500">{items.length} cards{isMeeting ? ` · ${inSprint.length} no sprint` : ""}</span>
            </div>
            {reviewingPlanned && planned && open && (
              <div className="mx-3 mt-2 rounded-md border border-sky-700/60 bg-sky-900/30 px-2 py-1.5 text-xs text-sky-100">
                O {planned.id} está montado com {planned.story_ids.length} {planned.story_ids.length === 1 ? "card" : "cards"} e espera você: revise com o Product Owner e inicie.
              </div>
            )}
            {isCurrent && conv?.draft.cancel_sprint && (
              <div className="mx-3 mt-2 rounded-md border border-red-700/60 bg-red-900/30 px-2 py-1.5 text-xs text-red-100">
                O {conv.draft.sprint_id} será cancelado ao aplicar: as histórias não concluídas voltam ao backlog.
              </div>
            )}
            {isMeeting && !isCurrent && (
              <input
                value={goal} disabled={!open || !conv} placeholder="Meta do sprint (uma frase)"
                onChange={(e) => setGoal(e.target.value)}
                onBlur={saveGoal}
                className="mx-3 mt-2 rounded-md border border-line bg-ink px-2 py-1 text-xs"
              />
            )}
            <ul className="scroll-thin flex-1 space-y-1.5 overflow-y-auto p-3">
              {items.length === 0 && <li className="text-xs text-slate-500">{isMeeting ? "Nenhum card ainda. Peça a sugestão do Product Owner ou cite cards do backlog na conversa." : "O rascunho está vazio. Conte suas ideias na conversa."}</li>}
              {items.map((i) => <Item key={i.key} item={i} sprint={isMeeting} member={isCurrent && !!i.story_id && members.includes(i.story_id)} editable={open && !busy && !conv?.draft.cancel_sprint} onEdit={edit} />)}
              {isMeeting && (conv?.draft.grooming ?? []).some((g) => g.accepted === null) && (
                <li className="space-y-1.5 rounded-md border border-amber-800/60 bg-amber-950/20 p-2 text-xs">
                  <div className="text-[10px] uppercase tracking-wide text-amber-300">Limpeza do backlog: o Product Owner pede a sua confirmação</div>
                  {(conv?.draft.grooming ?? []).filter((g) => g.accepted === null).map((g) => (
                    <div key={g.ref} className="flex items-start justify-between gap-2">
                      <span className="text-slate-300">
                        <span className="font-mono text-slate-400">{g.ref}</span>{" "}
                        {g.action === "link" ? (g.epic_id ? `entra no épico ${g.epic_id}` : "fica fora de épico") : g.action === "merge" ? `junta-se a ${g.into}` : g.action === "split" ? `divide-se em ${g.parts.length} cards (${g.parts.map((p) => p.title).join("; ")})` : "sai do backlog"}
                        {g.reason ? ` · ${g.reason}` : ""}
                        {g.held ? <span className="text-slate-500"> · o Diretor preferiu perguntar: {g.held}</span> : null}
                      </span>
                      <span className="flex flex-shrink-0 gap-1">
                        <button className="btn-ghost border-emerald-800 px-1.5 py-0 text-[11px] text-emerald-300" disabled={!open || busy} onClick={() => edit([{ op: "groom", ref: g.ref, accept: true }])}>aceitar</button>
                        <button className="btn-ghost px-1.5 py-0 text-[11px]" disabled={!open || busy} title="O card fica como está" onClick={() => edit([{ op: "groom", ref: g.ref, accept: false }])}>manter</button>
                      </span>
                    </div>
                  ))}
                </li>
              )}
              {isMeeting && Object.keys(conv?.draft.retire ?? {}).length > 0 && (
                <li className="space-y-1 rounded-md border border-red-900/60 bg-red-950/20 p-2 text-xs">
                  <div className="text-[10px] uppercase tracking-wide text-red-300">Saem do backlog ao salvar (canceladas)</div>
                  {Object.entries(conv?.draft.retire ?? {}).map(([sid, reason]) => (
                    <div key={sid} className="flex items-start justify-between gap-2">
                      <span className="text-slate-300"><span className="font-mono text-slate-400">{sid}</span>{reason ? ` · ${reason}` : ""}</span>
                      <button className="btn-ghost flex-shrink-0 px-1.5 py-0 text-[11px]" disabled={!open || busy}
                        title="O card continua no backlog" onClick={() => edit([{ op: "unretire", ref: sid }])}>manter</button>
                    </div>
                  ))}
                </li>
              )}
            </ul>
            {open && conv && isCurrent && !pmOpen && (
              <div className="space-y-1 border-t border-line p-2">
                {joining.length > 0 && !conv.draft.cancel_sprint && (
                  <button className={`${tone(!reviewed)} w-full`} disabled={busy} title="O Product Owner avalia os cards que entrariam no sprint em andamento" onClick={propose}>
                    <Icon name="clipboard" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{proposal ? "Pedir nova avaliação" : "Pedir a avaliação do Product Owner"} ({joining.length} entrando)
                  </button>
                )}
                <div className="flex gap-2">
                  <button className={conv.draft.cancel_sprint ? "btn-ghost flex-1" : "btn flex-1 border border-red-800 text-red-200 hover:bg-red-950"} disabled={busy}
                    onClick={() => { if (conv.draft.cancel_sprint) edit([{ op: "keep_sprint" }]); else if (window.confirm(`Cancelar o ${conv.draft.sprint_id} ao aplicar? As histórias não concluídas voltam ao backlog.`)) edit([{ op: "cancel_sprint", reason: "decisão do Founder na reunião" }]); }}>
                    {conv.draft.cancel_sprint ? "Manter o sprint" : "Cancelar o sprint"}
                  </button>
                  {changed && canApply && <button className={`${tone(true)} flex-1`} disabled={busy} onClick={async () => { if (await commit(false)) onClose(); }}>Aplicar no sprint</button>}
                </div>
                {changed && applyHint && <p className="text-center text-[11px] text-slate-500">{applyHint}</p>}
              </div>
            )}
            {open && conv && !isCurrent && !pmOpen && (
              <div className="space-y-1 border-t border-line p-2">
                {isMeeting ? (
                  <>
                    {/* 1. the proposal; 2. start it (or save the new cards only). One step amber. */}
                    <button className={`${tone(!reviewed)} w-full`} disabled={busy || remote} title="O Product Owner propõe o que entra no sprint, em que ordem e como os cards se relacionam, a partir do backlog e do que foi dito nesta conversa" onClick={propose}>
                      <Icon name="clipboard" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{reviewingPlanned && planned && !proposal ? `Revisar o ${planned.id} com o Product Owner` : proposal ? (unseen.length ? "Pedir nova proposta (há cards novos)" : "Refazer a proposta") : "Pedir a proposta do Product Owner"}
                    </button>
                    {(unsaved || (proposal && inSprint.length > 0)) && (
                      <div className="flex gap-2">
                        {unsaved && <button className="btn-ghost flex-1" disabled={busy} title="Grava os cards novos e as mudanças do backlog, sem começar sprint" onClick={() => commit(false)}>Só salvar no backlog</button>}
                        {proposal && inSprint.length > 0 && (running ? (
                          <button className={`${tone(canPlan)} flex-1`} disabled={busy || !canPlan} title={canPlan ? `Fica montado e espera o ${running.id} terminar` : startHint} onClick={async () => { if (await commit(false, false, true)) onClose(); }}>Salvar como próximo sprint</button>
                        ) : (
                          <button className={`${tone(canStart)} flex-1`} disabled={busy || !canStart} title={startHint} onClick={async () => { if (await commit(true)) onClose(); }}>{reviewingPlanned && planned ? <>Iniciar {planned.id} <Icon name="play" className="inline h-3 w-3 align-[-1px]" /></> : <>Começar sprint <Icon name="play" className="inline h-3 w-3 align-[-1px]" /></>}</button>
                        ))}
                      </div>
                    )}
                    {proposal && !(running ? canPlan : canStart) && startHint && <p className="text-center text-[11px] text-slate-500">{startHint}</p>}
                  </>
                ) : (
                  <button className={`${tone(true)} w-full`} disabled={busy || items.length === 0} onClick={() => commit(false)}>Enviar ao backlog (o Product Owner admite)</button>
                )}
              </div>
            )}
            {done && conv?.result.created && !isCurrent && <p className="border-t border-line p-3 text-xs text-emerald-300"><Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{conv.result.created.length === 1 ? "1 nova história" : `${conv.result.created.length} novas histórias`}{conv.result.sprint_id ? ` · ${conv.result.sprint_id}` : ""}.</p>}
          </section>
        )}
      </div>
      {err && <p className="mt-2 text-xs text-red-300">{err}</p>}
    </Modal>
  );
}

const ROLE_LABEL: Record<string, string> = { analyst: ROLE_NAME.analyst, architect: ROLE_NAME.architect };

/** Plan 10.10: what the opening of a new factory must settle besides the direction and the ideas
 *  (the v1 features): the vision, what stays out of v1 and the stack the founder picks. */
const PHASE_PT: Record<string, string> = { mvp: "MVP", validation: "Validação", growth: "Crescimento", maturity: "Maturidade" };

/** ADR-0089: answers to click for the host's questions; typing in the box stays possible. One
 *  single-choice question sends on the click; several (or a multiple choice) send together. */
function ChoiceBox({ choices, onSend, onFill }: { choices: Choice[]; onSend: (text: string) => void; onFill: (text: string) => void }) {
  const [picked, setPicked] = useState<Record<number, string[]>>({});
  // a question that goes with the founder's own words: the click fills the box, they write and send
  const withText = choices.some((c) => c.send === false);
  const instant = choices.length === 1 && !choices[0].multi && !withText;
  const toggle = (q: number, o: string) => {
    const c = choices[q];
    if (withText) return onFill(`${c.text} ${o}.`);
    if (instant) return onSend(o);
    setPicked((p) => {
      const now = p[q] ?? [];
      const next = c.multi ? (now.includes(o) ? now.filter((x) => x !== o) : [...now, o]) : now[0] === o ? [] : [o];
      return { ...p, [q]: next };
    });
  };
  const answered = choices.map((c, i) => ({ c, a: picked[i] ?? [] })).filter((x) => x.a.length > 0);
  const send = () => onSend(answered.map(({ c, a }) => (choices.length === 1 ? a.join("; ") : `${c.text} ${a.join("; ")}`)).join("\n"));
  return (
    <div className="ml-6 space-y-2 rounded-md border border-sky-800/60 bg-sky-950/20 p-2 text-xs">
      {choices.map((c, q) => (
        <div key={q}>
          <div className="mb-1 text-slate-300">{c.text}{c.multi && <span className="text-slate-500"> (uma ou mais)</span>}</div>
          <div className="flex flex-wrap gap-1.5">
            {c.options.map((o) => {
              const on = (picked[q] ?? []).includes(o);
              return (
                <button key={o} type="button" onClick={() => toggle(q, o)}
                  className={`rounded-full border px-2.5 py-1 text-left transition-colors ${on ? "border-sky-400 bg-sky-800/60 text-white" : "border-sky-800 bg-ink text-sky-100 hover:border-sky-500"}`}>
                  {o}
                </button>
              );
            })}
          </div>
        </div>
      ))}
      <div className="flex items-center justify-between gap-2 text-[11px] text-slate-500">
        <span>{withText ? "A opção vai para a caixa abaixo: complete com as suas palavras e envie." : "Ou escreva a sua resposta abaixo."}</span>
        {!instant && !withText && <button className="btn-primary px-2 py-0.5 text-xs" disabled={answered.length === 0} onClick={send}>Responder</button>}
      </div>
    </div>
  );
}

/** ADR-0089: the plan's fields as the founder reads them. */
const CANVAS_PT: [string, string][] = [
  ["problem", "Problema"], ["customer", "Cliente"], ["alternatives", "Como resolvem hoje"],
  ["early_adopters", "Primeiros clientes"], ["value", "Proposta de valor"], ["advantage", "Difícil de copiar"],
  ["revenue", "Receita e preço"], ["channels", "Canais"], ["costs", "Custos"],
  ["key_metrics", "Métricas-chave"], ["market_size", "Tamanho do mercado"], ["gtm", "Como vender"],
  ["name", "Nome"], ["brand_voice", "Voz da marca"], ["visual", "Identidade visual"],
];

const usd = (n: number) => `US$ ${n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** ADR-0089: the viability as the server computes it (opening_guide.break_even), read again here. */
function Viability({ k }: { k: Kickoff }) {
  const v = k.viability ?? {};
  const chosen = k.chosen ? k.stacks[k.chosen - 1] : undefined;
  const cost = v.monthly_cost_usd ?? chosen?.monthly_cost_usd ?? null;
  const price = v.price_usd;
  if (cost == null && price == null && v.build_cost_usd == null) return null;
  const even = cost != null && price != null && price > 0 ? (cost > 0 ? Math.max(1, Math.ceil(cost / price)) : 0) : null;
  return (
    <div><span className="text-slate-500">Viabilidade:</span>
      {cost != null && <div className="ml-2">• para manter no ar: {usd(cost)} por mês</div>}
      {v.build_cost_usd != null && <div className="ml-2">• para construir: {usd(v.build_cost_usd)}</div>}
      {price != null && <div className="ml-2">• preço a testar: {usd(price)}{v.price_unit ? ` ${v.price_unit}` : ""}</div>}
      {price == null && v.price_open && <div className="ml-2">• preço a testar: em aberto, definido na Validação</div>}
      {even != null && <div className="ml-2 text-emerald-300">• ponto de equilíbrio: {even} {even === 1 ? "pagante" : "pagantes"}</div>}
      {v.note && <div className="ml-2 text-slate-400">• {v.note}</div>}
    </div>
  );
}

function OpeningSteps({ k, editable, onSkip }: { k: Kickoff; editable: boolean; onSkip: (key: string, title: string) => void }) {
  const steps = k.steps ?? [];
  if (steps.length === 0) return null;
  const done = steps.filter((s) => s.done || s.skipped).length;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-slate-500">
        <span>Roteiro da abertura</span><span>{done}/{steps.length}</span>
      </div>
      <ol className="space-y-0.5">
        {steps.map((s, i) => (
          <li key={s.key} className={`flex items-center justify-between gap-2 rounded px-1.5 py-0.5 ${s.current ? "bg-sky-950/50 text-sky-100" : s.done ? "text-emerald-300" : s.skipped ? "text-slate-500 line-through" : "text-slate-400"}`}>
            <span className="flex items-center gap-1.5">
              <span className="w-4 text-center">{s.done ? <Icon name="check" className="inline h-3 w-3" /> : s.current ? "→" : `${i + 1}`}</span>
              {s.title}{s.optional && !s.done ? <span className="text-[10px] text-slate-500">(opcional)</span> : null}
            </span>
            {s.optional && !s.done && editable && (
              <button className="text-[10px] text-slate-500 hover:text-slate-200" onClick={() => onSkip(s.key, s.title)}>{s.skipped ? "retomar" : "deixar para depois"}</button>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function PlanFields({ k }: { k: Kickoff }) {
  const canvas = k.canvas ?? {};
  const fields = CANVAS_PT.filter(([key]) => (canvas[key] ?? "").trim());
  const plan = k.phase ? k.phase_plan?.[k.phase] : undefined;
  if (fields.length === 0 && !(k.hypotheses ?? []).length && !k.phase && !k.viability && !k.chosen) return null;
  return (
    <details className="rounded border border-line/60 p-1.5" open>
      <summary className="cursor-pointer text-[10px] uppercase tracking-wide text-slate-500">Plano até aqui</summary>
      <div className="mt-1 space-y-0.5">
        {fields.map(([key, label]) => <div key={key}><span className="text-slate-500">{label}: </span>{canvas[key]}</div>)}
        {(k.hypotheses ?? []).length > 0 && (
          <div><span className="text-slate-500">Hipóteses:</span>{k.hypotheses!.map((h, i) => <div key={i} className="ml-2">• {h}</div>)}</div>
        )}
        {k.phase && (
          <div><span className="text-slate-500">Começa na fase: </span>{PHASE_PT[k.phase] ?? k.phase}
            {plan?.exit_criterion ? <span className="text-slate-400"> · termina quando {plan.exit_criterion}</span> : null}
            {plan?.metric ? <span className="text-slate-400"> · métrica: {plan.metric}{plan.target != null ? ` (meta ${plan.target}${plan.unit ? ` ${plan.unit}` : ""})` : ""}</span> : null}
            {plan?.deadline ? <span className="text-slate-400"> · prazo {plan.deadline.split("-").reverse().join("/")}</span> : null}
          </div>
        )}
        <Viability k={k} />
      </div>
    </details>
  );
}

function KickoffBox({ k, editable, onEdit, onSkip }: { k: Kickoff; editable: boolean; onEdit: (ops: Record<string, unknown>[]) => void; onSkip: (key: string, title: string) => void }) {
  return (
    <div className="space-y-1.5 rounded-md border border-brand/50 bg-raised p-2">
      <div className="text-[10px] uppercase tracking-wide text-brand">Abertura da fábrica{k.existing ? " · produto que já existe" : ""}</div>
      <OpeningSteps k={k} editable={editable} onSkip={onSkip} />
      {k.existing && <div><span className="text-slate-500">O produto hoje: </span>{k.portrait || <span className="text-slate-500">o Gerente de Produto lê o repositório e escreve aqui</span>}</div>}
      <div><span className="text-slate-500">Visão: </span>{k.vision || <span className="text-slate-500">ainda não definida</span>}</div>
      {k.out_of_v1.length > 0 && <div><span className="text-slate-500">{k.existing ? "Para depois: " : "Fora da v1: "}</span>{k.out_of_v1.join("; ")}</div>}
      {k.existing && k.phase && !k.commercial && <div><span className="text-slate-500">Fase: </span>{PHASE_PT[k.phase] ?? k.phase}</div>}
      <PlanFields k={k} />
      {k.existing ? (
        <div className="text-slate-500">Stack: a do código que já existe.</div>
      ) : k.stacks.length === 0 ? (
        <div className="text-slate-500">Stack: o Arquiteto propõe quando a visão e a primeira versão estiverem claras.</div>
      ) : (
        <div className="space-y-1">
          <div className="text-[10px] uppercase tracking-wide text-slate-500">Stack{k.applied ? " · gravada na fábrica" : ""}</div>
          {k.stacks.map((opt, n) => (
            <div key={n} className={`rounded border p-1.5 ${k.chosen === n + 1 ? "border-emerald-700/70 bg-emerald-950/30" : "border-line"}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-100">{n === 0 ? "Recomendada" : "Alternativa"}: {opt.summary || [...opt.languages, ...opt.frameworks].join(", ")}</span>
                {k.chosen === n + 1 ? (
                  <span className="flex items-center text-[11px] text-emerald-300"><Icon name="check" className="mr-1 h-3 w-3" />escolhida</span>
                ) : (
                  <button className="btn-ghost px-2 py-0 text-[11px]" disabled={!editable || k.applied} onClick={() => onEdit([{ op: "choose_stack", option: n + 1 }])}>Escolher</button>
                )}
              </div>
              <div className="text-[11px] text-slate-400">testes: <code>{opt.test_command}</code>{opt.reason ? ` · ${opt.reason}` : ""}</div>
              {opt.monthly_cost_usd != null && <div className="text-[11px] text-slate-400">para manter no ar: cerca de {usd(opt.monthly_cost_usd)} por mês{opt.cost_note ? ` (${opt.cost_note})` : ""}</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A brainstorm (ADR-0020): the direction and the ideas while it is a conversation, the opinions
 *  the roles gave, and, after the first OK, the Product Owner's split waiting for the second. */
function BrainstormPanel({ conv, consultants, busy, open, question, onConsult, onEdit, onEditSplit, onApprove, onChooseEpic, onReopen, onCommit, onDiscover, onSkip, epics = [] }: {
  onDiscover?: () => void; epics?: ProductEpic[]; onChooseEpic: (body: Parameters<typeof api.epicChoice>[2]) => void;
  onSkip: (key: string, title: string) => void;
  conv: Conversation | null; consultants: Consultant[]; busy: boolean; open: boolean; question: string;
  onConsult: (c: Consultant) => void; onEdit: (ops: Record<string, unknown>[]) => void; onEditSplit: (ops: Record<string, unknown>[]) => void;
  onApprove: (force?: boolean) => void; onReopen: () => void; onCommit: (force?: boolean) => void;
}) {
  const draft = conv?.draft;
  const ideas = draft?.items ?? [];
  const split = draft?.split ?? null;
  const opinions = draft?.consults ?? [];
  const editable = open && !busy;
  const done = conv && conv.status !== "open";
  const focused = draft?.focus_epic ? epics.find((e) => e.id === draft.focus_epic) ?? null : null;
  // ADR-0071: a direction with several pieces and no epic looks like a bet of its own; the
  // founder decides before the first OK whether it enters the portfolio
  const epicIdeas = draft?.epics ?? [];
  // not when the rumo already names its epics (ADR-0072): then they are what it creates
  const looksLikeEpic = !draft?.focus_epic && !draft?.kickoff && !draft?.epic_choice && epicIdeas.length === 0 && ideas.length >= LOOKS_LIKE_EPIC;
  const [asking, setAsking] = useState(false);
  // ADR-0079: an OK over questions still open asks first, then goes on with `force`
  const [confirming, setConfirming] = useState<"" | "approve" | "commit">("");
  const openQuestions = draft?.questions ?? [];
  // ADR-0089: the opening's first OK waits for its required steps (the server refuses it too);
  // the discovery is offered from the value step on, once
  const kick = draft?.kickoff ?? null;
  const lacking = (kick?.steps ?? []).filter((st) => !st.done && !st.skipped && !st.optional);
  const steps = kick?.steps ?? [];
  const atValue = !kick || steps.some((st) => st.key === "value" && (st.current || st.done)) || steps.findIndex((st) => st.current) > steps.findIndex((st) => st.key === "value");
  const proposals = (draft?.grooming ?? []).filter((g) => g.accepted === null && g.action === "retire");
  const preview = conv?.preview ?? [];
  const ok = (step: "approve" | "commit", go: (force?: boolean) => void) => () => {
    if (openQuestions.length && confirming !== step) return setConfirming(step);
    setConfirming("");
    go(openQuestions.length > 0);
  };
  return (
    <section className="flex h-[calc(100dvh-8.25rem)] min-h-[360px] flex-col rounded-md border border-line bg-ink/40">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <h4 className="text-sm font-semibold">{split ? "Proposta de cards do Product Owner" : "Rumo da ideia"}</h4>
        {draft?.focus_epic && <span className="chip bg-violet-900/50 text-[10px] text-violet-200" title="Os cards deste brainstorm nascem neste épico">épico {draft.focus_epic}{epics.find((e) => e.id === draft.focus_epic) ? ` · ${epics.find((e) => e.id === draft.focus_epic)!.name}` : ""}</span>}
        <span className="text-[11px] text-slate-500">{split ? `${split.length} cards` : `${ideas.length} ${ideas.length === 1 ? "ideia" : "ideias"} · ${opinions.length} ${opinions.length === 1 ? "parecer" : "pareceres"}`}</span>
      </div>
      <div className="scroll-thin flex-1 space-y-2 overflow-y-auto p-3 text-xs">
        {split ? (
          <>
            <p className="rounded-md border border-sky-700/60 bg-sky-900/30 px-2 py-1.5 text-sky-100">
              Você aprovou o rumo. Confira os cards: mude a prioridade ou tire um; nada vai ao backlog até você gravar.
            </p>
            <ul className="space-y-1.5">
              {split.map((c) => <SplitCard key={c.key} item={c} editable={editable} onEdit={onEditSplit} epics={epics} />)}
            </ul>
            {ideas.some((i) => i.note) && (
              <div className="space-y-1">
                <div className="text-[10px] uppercase tracking-wide text-slate-500">Ficam de fora (continuam aqui)</div>
                {ideas.filter((i) => i.note).map((i) => <div key={i.key} className="text-amber-300">{i.key} · {i.title}: {i.note}</div>)}
              </div>
            )}
          </>
        ) : (
          <>
            {focused && (
              <div className="rounded-md border border-violet-800/60 bg-violet-950/30 p-2">
                <div className="text-[10px] uppercase tracking-wide text-violet-300">Épico {focused.id} · {focused.name}</div>
                {focused.goal && <div className="mt-0.5 text-slate-200">Objetivo: {focused.goal}</div>}
                {focused.metric && <div className="text-slate-400">Métrica: {focused.metric}</div>}
              </div>
            )}
            {asking && looksLikeEpic && open && (
              <EpicChoiceBox conv={conv} epics={epics} busy={busy} onCancel={() => setAsking(false)} onChoose={(b) => { setAsking(false); onChooseEpic(b); }} />
            )}
            <div className={`rounded-md border p-2 ${draft?.ready ? "border-emerald-700/70 bg-emerald-950/30" : "border-line/60 bg-raised"}`}>
              <div className="text-[10px] uppercase tracking-wide text-slate-500">{focused ? "Rumo · o que este brainstorm acrescenta ao épico" : "Rumo"}{draft?.ready ? " · o Diretor acha que está claro" : ""}</div>
              <div className="mt-0.5 whitespace-pre-wrap text-slate-100">{draft?.direction || <span className="text-slate-500">Ainda sem rumo. Conte a ideia na conversa.</span>}</div>
            </div>
            {draft?.kickoff && <KickoffBox k={draft.kickoff} editable={editable} onEdit={onEdit} onSkip={onSkip} />}
            {epicIdeas.length > 0 && <EpicIdeas epics={epicIdeas} editable={editable} onEdit={onEdit} />}
            <ul className="space-y-1.5">
              {ideas.length === 0 && <li className="text-slate-500">Nenhuma ideia no rascunho ainda.</li>}
              {ideas.map((i) => <Item key={i.key} item={i} sprint={false} editable={editable} onEdit={onEdit} />)}
            </ul>
            {opinions.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[10px] uppercase tracking-wide text-slate-500">Pareceres (preliminares)</div>
                {opinions.map((o) => <OpinionCard key={o.key} o={o} editable={editable} onEdit={onEdit} />)}
              </div>
            )}
          </>
        )}
        {open && proposals.length > 0 && (
          <div className="space-y-1.5 rounded-md border border-amber-800/60 bg-amber-950/20 p-2">
            <div className="text-[10px] uppercase tracking-wide text-amber-300">Sair do backlog: só com a sua resposta</div>
            {proposals.map((g) => (
              <div key={g.ref} className="flex items-start justify-between gap-2">
                <span className="text-slate-300"><span className="font-mono text-slate-400">{g.ref}</span>{g.reason ? ` · ${g.reason}` : ""}</span>
                <span className="flex flex-shrink-0 gap-1">
                  <button className="btn-ghost border-emerald-800 px-1.5 py-0 text-[11px] text-emerald-300" disabled={!editable} onClick={() => onEdit([{ op: "groom", ref: g.ref, accept: true }])}>aceitar</button>
                  <button className="btn-ghost px-1.5 py-0 text-[11px]" disabled={!editable} title="O card fica como está" onClick={() => onEdit([{ op: "groom", ref: g.ref, accept: false }])}>manter</button>
                </span>
              </div>
            ))}
          </div>
        )}
        {open && openQuestions.length > 0 && (
          <div className="rounded-md border border-sky-800/60 bg-sky-950/20 p-2">
            <div className="text-[10px] uppercase tracking-wide text-sky-300">Perguntas em aberto</div>
            {openQuestions.map((q, i) => <div key={i} className="mt-0.5 text-slate-200">• {q}</div>)}
          </div>
        )}
        {open && preview.length > 0 && (
          <div className="rounded-md border border-line/60 bg-raised p-2">
            <div className="text-[10px] uppercase tracking-wide text-slate-500">Ao gravar, a fábrica</div>
            {preview.map((l, i) => <div key={i} className="mt-0.5 text-slate-300">• {l}</div>)}
          </div>
        )}
        {done && conv?.result && (conv.result.created?.length || conv.result.amended?.length) ? (
          <p className="flex items-center text-emerald-300"><Icon name="check" className="mr-1 h-3.5 w-3.5" />{[...(conv.result.created ?? []), ...(conv.result.amended ?? [])].join(", ")} no backlog.</p>
        ) : null}
      </div>
      {open && (!!split || ideas.length > 0 || !!draft?.direction) && (
        <div className="space-y-1 border-t border-line p-2">
          {split ? (
            <div className="flex gap-2">
              <button className="btn-ghost flex-1" disabled={busy} onClick={onReopen}>↩ Voltar à conversa</button>
              <button className={`${question ? "btn-ghost" : "btn-primary"} flex-1`} disabled={busy || split.length === 0} title="2º OK: o Product Owner grava os cards no backlog" onClick={ok("commit", onCommit)}><Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{confirming === "commit" ? "Gravar assim mesmo" : "Gravar no backlog"}</button>
            </div>
          ) : (
            (ideas.length > 0 || !!draft?.direction) && <button className={`w-full ${draft?.ready && !question && lacking.length === 0 ? "btn-primary" : "btn-ghost"}`} disabled={busy || !conv || lacking.length > 0}
              title={lacking.length > 0 ? `Falta no plano: ${lacking.map((st) => st.title).join(", ")}` : kick ? "1º OK: grava a stack e a fase de partida; o Product Owner propõe os cards" : ideas.length === 0 && epicIdeas.length > 0 ? "1º OK: os épicos do rumo são criados e os cards listados entram neles" : "1º OK: o rumo fica aprovado e o Product Owner propõe os cards"} onClick={looksLikeEpic ? () => setAsking(true) : ok("approve", onApprove)}><Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{confirming === "approve" ? "Aprovar assim mesmo" : ideas.length === 0 && epicIdeas.length > 0 ? `Criar ${epicIdeas.length === 1 ? "o épico" : `os ${epicIdeas.length} épicos`}` : draft?.kickoff ? "Aprovar o plano" : "Aprovar o rumo"}</button>
          )}
          {onDiscover && !split && (ideas.length > 0 || !!draft?.direction) && atValue && (
            <button className="btn-ghost w-full text-xs" disabled={busy || !conv || !!kick?.discovered}
              title={kick?.discovered ? "A descoberta já foi pedida nesta abertura: o parecer do Analista aparece na conversa" : kick ? "Concorrentes e alternativas com fontes, pesquisados pelo Analista; entram nos documentos com o plano" : "Produto comercial: concorrentes com fontes, Lean Canvas e hipóteses, para você revisar na Caixa de Entrada"} onClick={onDiscover}><Icon name="search" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{kick?.discovered ? "Descoberta pedida · o parecer vem na conversa" : "Descoberta de mercado"}</button>
          )}
        </div>
      )}
    </section>
  );
}

const LOOKS_LIKE_EPIC = 3; // ideas in a direction with no epic before the panel asks (ADR-0071)

/** ADR-0071: "this looks like an epic" — create one (named, with a metric), put the direction in
 *  an open epic, or approve it as loose cards; then the first OK goes on. */
function EpicChoiceBox({ conv, epics, busy, onChoose, onCancel }: {
  conv: Conversation | null; epics: ProductEpic[]; busy: boolean;
  onChoose: (body: Parameters<typeof api.epicChoice>[2]) => void; onCancel: () => void;
}) {
  const direction = conv?.draft.direction ?? "";
  const [mode, setMode] = useState<"new" | "existing">("new");
  // the rumo's first clause opens the name (not the founder's first message); they rewrite it
  const [name, setName] = useState((direction || conv?.title || "").split(/[;.,:]/)[0].trim().slice(0, 60));
  const [goal, setGoal] = useState((direction.split(/(?<=[.!?])\s/)[0] ?? "").slice(0, 300));
  const [metric, setMetric] = useState("");
  const [epicId, setEpicId] = useState(epics[0]?.id ?? "");
  const field = "mt-0.5 w-full rounded-md border border-line bg-ink px-2 py-1 text-xs";
  return (
    <div className="space-y-2 rounded-md border border-amber-700/60 bg-amber-950/20 p-2">
      <div className="font-semibold text-amber-200">Isto parece um épico novo</div>
      <p className="text-slate-300">O rumo tem várias peças e um resultado próprio. Como épico, ele ganha métrica, teto, previsão e entra na fila do portfólio; como cards avulsos, entra sem nada disso.</p>
      <div className="flex gap-3 text-slate-300">
        <label className="flex items-center gap-1"><input type="radio" checked={mode === "new"} onChange={() => setMode("new")} />Criar um épico</label>
        {epics.length > 0 && <label className="flex items-center gap-1"><input type="radio" checked={mode === "existing"} onChange={() => setMode("existing")} />Pôr num épico existente</label>}
      </div>
      {mode === "new" ? (
        <div className="space-y-1.5">
          <label className="block text-[11px] text-slate-400">Nome<input className={field} value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label className="block text-[11px] text-slate-400">Objetivo<input className={field} value={goal} onChange={(e) => setGoal(e.target.value)} /></label>
          <label className="block text-[11px] text-slate-400">Métrica (como saber que deu certo)<input className={field} value={metric} placeholder="ex.: % de contas pagas em dia" onChange={(e) => setMetric(e.target.value)} /></label>
        </div>
      ) : (
        <select className={field} value={epicId} onChange={(e) => setEpicId(e.target.value)}>
          {epics.map((e) => <option key={e.id} value={e.id}>{e.id} · {e.name}</option>)}
        </select>
      )}
      <div className="flex flex-wrap gap-2">
        <button className="btn-primary text-xs" disabled={busy || (mode === "new" ? !name.trim() || !metric.trim() : !epicId)}
          onClick={() => onChoose(mode === "new" ? { choice: "new", name, goal, metric } : { choice: "existing", epic_id: epicId })}>
          {mode === "new" ? "Criar o épico e aprovar" : "Pôr no épico e aprovar"}
        </button>
        <button className="btn-ghost text-xs" disabled={busy} title="Os cards entram sem épico novo; um card que caiba num épico aberto ainda vai para ele" onClick={() => onChoose({ choice: "none" })}>Aprovar como cards avulsos</button>
        <button className="text-[11px] text-slate-500 hover:text-slate-300" onClick={onCancel}>voltar</button>
      </div>
    </div>
  );
}

/** ADR-0072: the epics the rumo creates at the first OK, apart from the ideas to build. */
function EpicIdeas({ epics, editable, onEdit }: { epics: EpicIdea[]; editable: boolean; onEdit: (ops: Record<string, unknown>[]) => void }) {
  return (
    <div className="space-y-1.5">
      <div className="text-[10px] uppercase tracking-wide text-violet-300">Épicos a criar no 1º OK</div>
      {epics.map((e) => (
        <div key={e.key} className="rounded-md border border-violet-800/60 bg-violet-950/30 p-2">
          <div className="flex items-start gap-2">
            <span className="text-slate-500">{e.key}</span>
            <span className="flex-1 font-medium text-slate-100">{e.name}</span>
            {e.epic_id ? <span className="chip bg-emerald-900/50 text-emerald-200">criado {e.epic_id}</span>
              : editable && <button className="text-slate-500 hover:text-red-300" title="Tirar este épico do rumo" onClick={() => onEdit([{ op: "epic", ref: e.key, drop: true }])}><Icon name="x" className="h-3.5 w-3.5" /></button>}
          </div>
          {e.goal && <div className="text-slate-300">Objetivo: {e.goal}</div>}
          <div className={e.metric ? "text-slate-400" : "text-amber-300"}>Métrica: {e.metric || "falta — peça ao Gerente de Produto"}</div>
          {e.cards.length > 0 && <div className="mt-0.5 text-slate-400">Cards que entram: {e.cards.join(", ")}</div>}
        </div>
      ))}
    </div>
  );
}

/** The conversation's trash (28/10): red, at the top, confirmed inline — the link under the
 *  buttons was out of reach in Safari and `window.confirm` is not needed for a yes/no. */
function TrashButton({ what, onConfirm }: { what: string; onConfirm: () => void }) {
  const [asking, setAsking] = useState(false);
  if (asking) {
    return (
      <span className="flex items-center gap-2 rounded-md border border-red-800/70 bg-red-950/40 px-2 py-1 text-xs text-red-100">
        {what}
        <button className="rounded bg-red-600 px-2 py-0.5 font-semibold text-white hover:bg-red-500" onClick={() => { setAsking(false); onConfirm(); }}>Descartar</button>
        <button className="text-slate-300 hover:text-white" onClick={() => setAsking(false)}>Não</button>
      </span>
    );
  }
  return (
    <button className="text-red-400 hover:text-red-300" title="Descartar a conversa" aria-label="Descartar a conversa" onClick={() => setAsking(true)}>
      <Icon name="trash" className="h-4 w-4" />
    </button>
  );
}

function OpinionCard({ o, editable, onEdit }: { o: Opinion; editable: boolean; onEdit: (ops: Record<string, unknown>[]) => void }) {
  const [openDetails, setOpenDetails] = useState(false);
  return (
    <div className={`rounded-md border border-line/60 bg-raised p-2 ${o.dismissed || o.failed ? "opacity-60" : ""}`}>
      <div className="flex items-start gap-2">
        <button className="min-w-0 flex-1 text-left" onClick={() => setOpenDetails(!openDetails)}>
          <div className="text-[10px] text-slate-500">{o.key} · {o.name}{o.asked_by === "founder" ? " · pedido por você" : ""}{o.dismissed ? " · deixado de lado" : ""}{o.failed ? " · não respondeu" : ""}</div>
          <div className="text-slate-200">{o.failed ? "Não foi possível ouvir este papel agora." : o.summary}</div>
        </button>
        {!o.failed && (
          <button className="text-[10px] text-slate-500 hover:text-amber-300 disabled:opacity-40" disabled={!editable}
            title={o.dismissed ? "Trazer de volta à conversa" : "Deixar de lado: o Diretor para de considerar"}
            onClick={() => onEdit([{ op: o.dismissed ? "restore" : "dismiss", ref: o.key }])}>{o.dismissed ? "retomar" : "deixar de lado"}</button>
        )}
      </div>
      {openDetails && !o.failed && (
        <div className="mt-1 space-y-0.5 border-t border-white/10 pt-1 text-slate-400">
          <div><span className="text-slate-500">Pergunta:</span> {o.question}</div>
          {o.attention.length > 0 && <div><span className="text-slate-500">Atenção:</span> {o.attention.join("; ")}</div>}
          {o.cost && <div><span className="text-slate-500">Custo:</span> {o.cost}</div>}
          {o.benefit && <div><span className="text-slate-500">Benefício:</span> {o.benefit}</div>}
          {o.counterpoints.length > 0 && <div className="text-amber-300"><span className="text-slate-500">Contrapontos:</span> {o.counterpoints.join("; ")}</div>}
          {o.sources.filter((u) => u.startsWith("http")).map((u) => <a key={u} href={u} target="_blank" rel="noreferrer" className="block truncate text-sky-300 underline">{u}</a>)}
        </div>
      )}
    </div>
  );
}

function SplitCard({ item, editable, onEdit, epics = [] }: { item: DraftItem; editable: boolean; onEdit: (ops: Record<string, unknown>[]) => void; epics?: ProductEpic[] }) {
  // ADR-0068: where the new card stands toward the epics, shown and changeable before filing
  const pick = item.epic_id ? item.epic_id : item.epic_fit === "outside" ? "outside" : item.epic_fit === "new" ? "new" : "";
  const setPick = (v: string) => onEdit([{ op: "update", ref: item.key, ...(v === "outside" ? { fit: "outside", epic_id: "", epic_why: "" } : v === "" ? { fit: "", epic_id: "", epic_why: "" } : v === "new" ? { fit: "new", epic_id: "", new_epic: item.new_epic ?? "", epic_why: item.epic_why ?? "" } : { fit: "epic", epic_id: v, epic_why: item.epic_why || "escolhido pelo fundador" }) }]);
  return (
    <li className="rounded-md border border-line/60 bg-raised p-2">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1 text-[10px] text-slate-500">
            <span>{item.key}</span>
            {item.amend ? <span className="chip bg-sky-900/50 text-sky-200">acrescenta a {item.story_id}</span>
              : item.story_id ? <span className="chip bg-slate-800 text-slate-300">já é {item.story_id}</span>
              : <span className="chip bg-emerald-900/50 text-emerald-200">card novo</span>}
            {item.kind && item.kind !== "feature" && <span className="chip bg-fuchsia-900/50 text-fuchsia-200">{KIND_LABEL[item.kind] ?? item.kind}</span>}
            {item.epic && <span className="chip bg-slate-800 text-slate-400">{item.epic}</span>}
            {item.ideas && item.ideas.length > 0 && <span>de {item.ideas.join(", ")}</span>}
            {!!item.depends_on?.length && <span className="chip bg-indigo-900/50 text-indigo-200">↳ depende de {item.depends_on.join(", ")}</span>}
          </div>
          <div className="font-medium leading-snug text-slate-100">{item.title}</div>
          {(item.amend || item.description) && <div className="mt-0.5 line-clamp-3 text-slate-400">{item.amend || item.description}</div>}
          {item.note && <div className="mt-1 text-amber-300">{item.note}</div>}
          {!item.story_id && (
            <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px]">
              <span className="text-slate-500">Épico:</span>
              <select value={pick} disabled={!editable} onChange={(e) => setPick(e.target.value)} className={`rounded border bg-ink px-1 py-0.5 ${pick ? "border-line" : "border-amber-600"}`}>
                <option value="">sem decisão</option>
                {epics.map((e) => <option key={e.id} value={e.id}>{e.id} {e.name}</option>)}
                <option value="outside">fora de épico (bug, manutenção, melhoria)</option>
                {item.epic_fit === "new" && <option value="new">épico novo: {item.new_epic}</option>}
              </select>
              {item.epic_why && pick && pick !== "outside" && <span className="text-slate-400">{item.epic_why}</span>}
              {pick === "new" && <span className="text-amber-300">você decide na Caixa de Entrada; o card espera</span>}
            </div>
          )}
        </div>
        <select value={item.priority} disabled={!editable} title="Prioridade (1 = primeiro)" onChange={(e) => onEdit([{ op: "update", ref: item.key, priority: Number(e.target.value) }])} className="rounded border border-line bg-ink px-1 py-0.5 text-[11px]">
          {[1, 2, 3, 4, 5].map((p) => <option key={p} value={p}>P{p}</option>)}
        </select>
        <button className="text-slate-500 hover:text-red-300 disabled:opacity-40" title="Tirar da proposta (as ideias dele continuam no brainstorm)" disabled={!editable} onClick={() => onEdit([{ op: "drop", ref: item.key }])}><Icon name="x" className="h-3 w-3" /></button>
      </div>
    </li>
  );
}

/** A refused quick story: the card as the Product Owner would file it, why it did not, and the
 *  founder's ways out (clarify in the chat, file it anyway, take it to a brainstorm, give up). */
function ReviewPanel({ conv, review, busy, open, founderTurns, onForce, onBrainstorm }: {
  conv: Conversation | null; review: Conversation["draft"]["review"]; busy: boolean; open: boolean; founderTurns: number;
  onForce: () => void; onBrainstorm?: () => void;
}) {
  const item = conv?.draft.items[0];
  const filed = conv?.result.created?.[0] ?? conv?.result.existing?.[0];
  return (
    <section className="flex h-[calc(100dvh-8.25rem)] min-h-[360px] flex-col rounded-md border border-line bg-ink/40">
      <div className="border-b border-line px-3 py-2"><h4 className="text-sm font-semibold">O card como o Product Owner gravaria</h4></div>
      <div className="scroll-thin flex-1 space-y-2 overflow-y-auto p-3 text-xs">
        {item ? (
          <div className="rounded-md border border-line/60 bg-raised p-2">
            <div className="flex flex-wrap gap-1 text-[10px]">
              {review?.kind && <span className="chip bg-fuchsia-900/50 text-fuchsia-200">{KIND_LABEL[review.kind] ?? review.kind}</span>}
              {item.epic && <span className="chip bg-slate-800 text-slate-400">{item.epic}</span>}
            </div>
            <div className="mt-1 font-medium text-slate-100">{item.title}</div>
            {item.description && <div className="mt-0.5 whitespace-pre-wrap text-slate-400">{item.description}</div>}
          </div>
        ) : <p className="text-slate-500">carregando…</p>}
        {review && !review.admit && open && <p className="rounded-md border border-amber-700/60 bg-amber-900/30 px-2 py-1 text-amber-100">{review.reason}</p>}
        {filed && <p className="flex items-center text-emerald-300"><Icon name="check" className="mr-1 h-3.5 w-3.5" />{filed} no backlog.</p>}
      </div>
      {open && conv && (
        <div className="space-y-1 border-t border-line p-2">
          {review?.reason_code === "too_big" && onBrainstorm && (
            <button className="btn-ghost w-full" disabled={busy} onClick={onBrainstorm}><Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Levar ao Brainstorm</button>
          )}
          <button className="btn-primary w-full" disabled={busy || founderTurns < 2 || !review || review.admit}
            title={founderTurns < 2 ? "Antes, diga ao Product Owner por que o card deve entrar" : "A objeção do Product Owner fica registrada no card"} onClick={onForce}>
            Gravar mesmo assim
          </button>
        </div>
      )}
    </section>
  );
}

function DocsPanel({
  conv,
  busy,
  open,
  onEdit,
  onCommit,
}: {
  conv: Conversation | null;
  busy: boolean;
  open: boolean;
  onEdit: (ops: Record<string, unknown>[]) => void;
  onCommit: () => void;
}) {
  const items = conv?.draft.items ?? [];
  const done = conv && conv.status !== "open";
  return (
    <section className="flex h-[calc(100dvh-8.25rem)] min-h-[360px] flex-col rounded-md border border-line bg-ink/40">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <h4 className="text-sm font-semibold">Propostas de documentação</h4>
        <span className="text-[11px] text-slate-500">
          {items.length} {items.length === 1 ? "proposta" : "propostas"}
        </span>
      </div>
      <ul className="scroll-thin flex-1 space-y-1.5 overflow-y-auto p-3">
        {items.length === 0 && (
          <li className="text-xs text-slate-500">
            Nenhuma proposta de documentação no rascunho ainda. Tire dúvidas ou sugira alterações na conversa para o Diretor propor.
          </li>
        )}
        {items.map((i) => (
          <Item key={i.key} item={i} sprint={false} editable={open && !busy} onEdit={onEdit} />
        ))}
      </ul>
      {open && conv && (
        <div className="space-y-1 border-t border-line p-2">
          <button
            className="btn-primary w-full"
            disabled={busy || items.length === 0}
            title="Envia as propostas de documentação ao Product Owner; elas viram cards de documentação no backlog"
            onClick={onCommit}
          >
            <Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />
            Enviar ao PO
          </button>
        </div>
      )}
      {done && conv?.result.created && (
        <p className="border-t border-line p-3 text-xs text-emerald-300">
          <Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />
          {conv.result.created.length === 1
            ? "1 proposta enviada e gravada no backlog"
            : `${conv.result.created.length} propostas enviadas e gravadas no backlog`}
          .
        </p>
      )}
    </section>
  );
}

const DOC_TITLE: Record<string, string> = {
  business: "Modelo de negócio", customer: "Cliente ideal", positioning: "Posicionamento", brand: "Voz da marca",
  pricing: "Preço", glossary: "Glossário", competitors: "Concorrentes", hypotheses: "Hipóteses",
  marketing: "Plano de marketing", constitution: "Constituição",
};
const IMPACT_LABEL: Record<string, string> = {
  retire: "Retirar do backlog", note: "Avisar o card", doc_edit: "Editar outro documento", docs_card: "Card para o documento publicado",
};

/** ADR-0080: a direction document's change, section by section — the old text struck through,
 * the new one highlighted — with Aplicar / Ajustar / Descartar; applied, what else it touches. */
function DocEditCard({ edit, busy, onApply, onDiscard, onAdjust, onImpact }: {
  edit: DocEdit; busy: boolean; onApply: () => void; onDiscard: () => void; onAdjust?: () => void;
  onImpact: (pid: string, accept: boolean) => void;
}) {
  const title = DOC_TITLE[edit.doc] ?? edit.doc;
  const pending = edit.status === "pending";
  return (
    <div className={`rounded-md border p-2 text-xs ${pending ? "border-amber-600/60 bg-amber-950/20" : edit.status === "applied" ? "border-emerald-700/50 bg-emerald-950/20" : "border-slate-700 bg-slate-900/40"}`}>
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <span className="font-semibold text-slate-100">{title}</span>
        {pending && <span className="chip bg-amber-500/20 text-amber-200">edição proposta</span>}
        {edit.status === "applied" && <span className="chip bg-emerald-500/20 text-emerald-200">aplicada · versão {edit.version}{edit.decision_id ? ` · ${edit.decision_id}` : ""}</span>}
        {edit.status === "stale" && <span className="chip bg-red-500/20 text-red-200">o texto mudou: peça de novo</span>}
      </div>
      {edit.why && <p className="mb-1 text-slate-400">Motivo: {edit.why}</p>}
      {edit.decision && pending && <p className="mb-1 text-violet-300">Vira a decisão do produto “{edit.decision}”.</p>}
      <div className="space-y-1.5">
        {edit.sections.map((s, i) => (
          <div key={i} className="rounded bg-ink/50 p-1.5">
            <div className="mb-0.5 text-[10px] uppercase tracking-wide text-slate-500">{s.heading || "abertura"}{!s.before ? " · seção nova" : !s.after ? " · seção removida" : ""}</div>
            {s.before && <pre className="whitespace-pre-wrap font-sans text-red-300/80 line-through decoration-red-400/60">{s.before}</pre>}
            {s.after && <pre className="whitespace-pre-wrap font-sans text-emerald-200">{s.after}</pre>}
          </div>
        ))}
      </div>
      {edit.error && <p className="mt-1 text-red-300">{edit.error}</p>}
      {pending && (
        <div className="mt-2 flex gap-2">
          <button className="rounded bg-emerald-600 px-2 py-1 text-white hover:bg-emerald-500 disabled:opacity-50" disabled={busy} title="O documento muda agora, com um registro próprio no histórico" onClick={onApply}>Aplicar</button>
          {onAdjust && <button className="rounded bg-slate-700 px-2 py-1 text-slate-100 hover:bg-slate-600 disabled:opacity-50" disabled={busy} title="Escreva a correção na conversa e o agente refaz a proposta" onClick={onAdjust}>Ajustar</button>}
          <button className="rounded px-2 py-1 text-slate-400 hover:text-slate-200 disabled:opacity-50" disabled={busy} onClick={onDiscard}>Descartar</button>
        </div>
      )}
      {edit.status === "applied" && edit.impact.length > 0 && (
        <div className="mt-2 space-y-1 border-t border-line pt-2">
          <div className="text-[10px] uppercase tracking-wide text-slate-400">O que mais essa mudança afeta</div>
          {edit.impact.map((p) => (
            <div key={p.id} className="flex flex-wrap items-center gap-2 rounded bg-ink/40 p-1.5">
              <span className="chip bg-slate-800 text-slate-300">{IMPACT_LABEL[p.action] ?? p.action}</span>
              <span className="font-mono text-slate-200">{p.action === "doc_edit" ? DOC_TITLE[p.target] ?? p.target : p.target}</span>
              <span className="min-w-0 flex-1 text-slate-400">{p.why}{p.text && p.action !== "doc_edit" ? ` — ${p.text}` : ""}</span>
              {p.status === "pending" ? (
                <span className="flex gap-1">
                  <button className="rounded bg-emerald-700 px-1.5 py-0.5 text-white hover:bg-emerald-600 disabled:opacity-50" disabled={busy} onClick={() => onImpact(p.id, true)}>Aplicar</button>
                  <button className="rounded px-1.5 py-0.5 text-slate-400 hover:text-slate-200 disabled:opacity-50" disabled={busy} onClick={() => onImpact(p.id, false)}>Descartar</button>
                </span>
              ) : <span className="text-[10px] text-slate-500">{p.status === "applied" ? (p.story_id ? `feito · ${p.story_id}` : "feito") : p.status === "discarded" ? "descartada" : "não deu"}</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Bubble({ who, name, text, changes }: { who: "founder" | "agent"; name: string; text: string; changes: string[] }) {
  const mine = who === "founder";
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[85%] rounded-lg px-3 py-2 ${mine ? "bg-brand/20 text-amber-100/90" : "bg-raised text-slate-300"}`}>
        {!mine && <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">{name}</div>}
        {mine ? <div className="whitespace-pre-wrap">{text}</div> : <ChatText text={text} />}
        {changes.length > 0 && <ul className="mt-1 space-y-0.5 border-t border-white/10 pt-1 text-[11px] text-emerald-300">{changes.map((c, i) => <li key={i}>• {c}</li>)}</ul>}
      </div>
    </div>
  );
}

function Item({ item, sprint, member = false, editable, onEdit }: { item: DraftItem; sprint: boolean; member?: boolean; editable: boolean; onEdit: (ops: Record<string, unknown>[]) => void }) {
  // a card of the running sprint: unchecking takes it out (back to the backlog); ↺ starts it over
  const leaving = member && !item.in_sprint;
  return (
    <li className={`rounded-md border bg-raised p-2 text-xs ${leaving ? "border-red-900/70 opacity-70" : item.restart ? "border-amber-700/70" : "border-line"}`}>
      <div className="flex items-start gap-2">
        {sprint && <input type="checkbox" className="mt-1" title={member ? "No sprint (desmarque para tirar e devolver ao backlog)" : "No sprint"} checked={item.in_sprint} disabled={!editable} onChange={(e) => onEdit([{ op: "update", ref: item.key, in_sprint: e.target.checked }])} />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1 text-[10px] text-slate-500">
            <span>{item.key}</span>
            {member && item.stage && <span className="chip bg-slate-800 text-slate-300">{STAGE_LABEL[item.stage] ?? item.stage}</span>}
            {leaving && <span className="chip bg-red-900/50 text-red-200">sai do sprint</span>}
            {item.restart && <span className="chip bg-amber-900/60 text-amber-200" title={item.restart_reason || undefined}>recomeça do zero</span>}
            {item.story_id && !member && <span className="chip bg-sky-900/50 text-sky-200">já no backlog</span>}
            {item.epic && <span className="chip bg-slate-800 text-slate-400">{item.epic}</span>}
            {!!item.depends_on?.length && (
              <button className="chip bg-indigo-900/50 text-indigo-200 hover:bg-indigo-800/60 disabled:opacity-60" disabled={!editable}
                title="Depende destes cards: o plano espera eles serem entregues. Clique para tirar a dependência."
                onClick={() => onEdit([{ op: "update", ref: item.key, depends_on: [] }])}>↳ depende de {item.depends_on.join(", ")} <Icon name="x" className="inline h-3 w-3 align-[-1px]" /></button>
            )}
            {item.unpin && <span className="chip bg-slate-800 text-slate-400" title="A posição fixada volta ao Product Owner ao salvar">solta a posição fixada</span>}
          </div>
          <div className="font-medium leading-snug text-slate-100">{item.title}</div>
          {item.description && !item.story_id && <div className="mt-0.5 line-clamp-2 text-slate-400">{item.description}</div>}
          {item.note && <div className="mt-1 text-amber-300">{item.note}</div>}
        </div>
        <select value={item.priority} disabled={!editable} title="Prioridade (1 = urgente)" onChange={(e) => onEdit([{ op: "update", ref: item.key, priority: Number(e.target.value) }])} className="rounded border border-line bg-ink px-1 py-0.5 text-[11px]">
          {[1, 2, 3, 4, 5].map((p) => <option key={p} value={p}>P{p}</option>)}
        </select>
        {member ? (
          <button className={`disabled:opacity-40 ${item.restart ? "text-amber-300" : "text-slate-500 hover:text-amber-300"}`} title={item.restart ? "Não recomeçar" : "Recomeçar do zero (descarta spec, plano e código)"} disabled={!editable || leaving}
            onClick={() => onEdit([{ op: "restart", ref: item.key, restart: !item.restart, reason: item.restart ? "" : "pedido do Founder na reunião" }])}>↺</button>
        ) : (
          <button className="text-slate-500 hover:text-red-300 disabled:opacity-40" title="Tirar do rascunho" disabled={!editable} onClick={() => onEdit([{ op: "drop", ref: item.key }])}><Icon name="x" className="h-3 w-3" /></button>
        )}
      </div>
    </li>
  );
}

/** What the agent thinks and writes while the founder waits, as it arrives (founder, 28/10): the
 * call in flight streams like the backstage's "agora" block; the calls this turn already finished
 * fold into one line each. Polls the conversation's live channel, nothing is stored. */
function LiveThinking({ slug, convId, label }: { slug: string; convId: string; label: string }) {
  const started = useRef(new Date().toISOString());
  const [call, setCall] = useState<LiveCall | null>(null);
  const [done, setDone] = useState<LiveCall[]>([]);
  useEffect(() => {
    let alive = true;
    const poll = () => api.conversationLive(slug, convId).then((r) => {
      if (!alive) return;
      setCall(r.call);
      setDone(r.done.filter((c) => (c.ended ?? "") >= started.current));
    }).catch(() => {});
    poll();
    const t = setInterval(poll, 1500);
    return () => { alive = false; clearInterval(t); };
  }, [slug, convId]);
  const box = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const pieces = call?.text ?? [];
  const size = pieces.reduce((n, p) => n + p[1].length, 0);
  useEffect(() => { const el = box.current; if (el && follow.current) el.scrollTop = el.scrollHeight; }, [size]);
  const model = call?.model ? String(call.model).split("/").pop() : "";
  return (
    <div className="space-y-1 rounded-md border border-emerald-800/50 bg-emerald-950/20 p-2">
      <div className="flex flex-wrap items-center gap-x-2 text-[11px]">
        <span className="flex items-center gap-1 font-semibold text-emerald-300"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />agora</span>
        <span className="text-slate-300">{call?.agent ? loompaName(call.agent) : label}</span>
        {model && <span className="text-slate-500">· {model}</span>}
      </div>
      {done.map((c, i) => (
        <details key={i} className="text-[11px] text-slate-400">
          <summary className="cursor-pointer">passo {i + 1}{c.agent ? ` · ${loompaName(c.agent)}` : ""}</summary>
          {(c.text ?? []).map(([kind, text], j) => <LivePiece key={j} kind={kind} text={text} />)}
        </details>
      ))}
      {pieces.length > 0 ? (
        <div ref={box} className="scroll-thin max-h-[45vh] overflow-y-auto pr-1"
          onScroll={(e) => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24; }}>
          {pieces.map(([kind, text], i) => <LivePiece key={i} kind={kind} text={text} last={i === pieces.length - 1} />)}
        </div>
      ) : <div className="text-[11px] text-slate-500">{label}…</div>}
    </div>
  );
}

function LivePiece({ kind, text, last = false }: { kind: string; text: string; last?: boolean }) {
  return (
    <div className="mb-1">
      {kind.startsWith("tool:") && <div className="text-[10px] uppercase tracking-wide text-emerald-500/80">→ {kind.slice(5)}</div>}
      <pre className={`whitespace-pre-wrap break-words text-[11px] leading-snug ${kind === "thinking" ? "italic text-slate-400" : kind.startsWith("tool:") ? "font-mono text-emerald-300" : "text-slate-200"}`}>
        {text}{last && <span className="animate-pulse text-emerald-400">▍</span>}
      </pre>
    </div>
  );
}
