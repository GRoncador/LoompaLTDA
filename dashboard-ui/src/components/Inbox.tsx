import type { SettingsTab } from "../types";
import { ScreenViewer, type Viewing } from "./ScreenViewer";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Message } from "../types";
import { api } from "../api";
import { DesignScreens } from "./DesignScreens";
import { Icon } from "./Icon";
import { ChatText } from "./Markdown";
import type { Instruction } from "../types";
import { loompaName } from "../names";
import { kindOfCard } from "./Kanban";
import { TestThis } from "./StoryDrawer";

const KIND: Record<Message["kind"], { label: string; cls: string }> = {
  decision: { label: "Decisão", cls: "bg-violet-900/60 text-violet-200" },
  blocked: { label: "Bloqueada", cls: "bg-red-900/60 text-red-200" },
  delivery: { label: "Entrega", cls: "bg-emerald-900/60 text-emerald-200" },
  info: { label: "Informe", cls: "bg-sky-900/60 text-sky-200" },
  finance: { label: "Finanças", cls: "bg-amber-900/60 text-amber-200" },
  kaizen: { label: "Kaizen", cls: "bg-lime-900/60 text-lime-200" },
};

const PAGE_SIZE = 20;

export default function Inbox(props: {
  messages: Message[];
  onReply: (m: Message, option: string | null, text: string | null, decisions?: Record<string, string>, answers?: Record<string, string>) => Promise<void>;
  onArchive: (m: Message) => Promise<void>;
  onOpenStory: (id: string) => void;
  onOpenSprint: (id: string) => void;
  onOpenMeeting?: (id: string) => void;
  onOpenSettings?: (tab: SettingsTab) => void;
  windowButton?: ReactNode;
}) {
  const { messages } = props;
  const [read, setRead] = useState(loadRead);
  // an accordion: opening a note closes the one that was open; the note clicked stays where it
  // was on screen (closing a longer note above it would otherwise pull it up)
  const [openId, setOpenId] = useState<string | null>(null);
  const anchor = useRef<{ id: string; top: number } | null>(null);
  const expand = (id: string, open: boolean) => {
    const el = document.getElementById(`note-${id}`);
    anchor.current = open && el ? { id, top: el.getBoundingClientRect().top } : null;
    setOpenId(open ? id : null);
  };
  useLayoutEffect(() => {
    const a = anchor.current;
    anchor.current = null;
    const el = a && document.getElementById(`note-${a.id}`);
    if (a && el && listRef.current) listRef.current.scrollTop += el.getBoundingClientRect().top - a.top;
  }, [openId]);
  // read is kept on the note in the factory, so every browser agrees; this set only covers the
  // moment before the next refresh brings `read_at` back
  const markRead = (id: string) => setRead((r) => {
    if (r.has(id)) return r;
    const m = messages.find((x) => x.id === id);
    if (m && !m.read_at) api.markRead(m.factory, [id]).catch(() => undefined);
    return new Set(r).add(id);
  });
  // what this browser remembered before read moved to the factory goes there once
  useEffect(() => {
    const legacy = loadRead();
    const ids = messages.filter((m) => !m.read_at && legacy.has(m.id));
    if (!ids.length) return;
    const bySlug = new Map<string, string[]>();
    for (const m of ids) bySlug.set(m.factory, [...(bySlug.get(m.factory) ?? []), m.id]);
    for (const [slug, list] of bySlug) api.markRead(slug, list).catch(() => undefined);
  }, [messages]);
  // newest first, every note closed: the tag and the title, bold until opened
  const sorted = [...messages].sort((a, b) => b.created_at.localeCompare(a.created_at));
  // a note the founder answered is read too
  const isUnread = (m: Message) => m.status !== "answered" && !m.read_at && !read.has(m.id);
  const unread = messages.filter(isUnread).length;
  // the "unread only" filter, always at hand: with nothing new the list is simply empty. The notes
  // unread when it was turned on stay listed while open, so a card does not vanish under the cursor;
  // they leave the list when the founder minimizes them (or answers them), once they are read.
  const [onlyUnread, setOnlyUnread] = useState(false);
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [page, setPage] = useState(1);
  const listRef = useRef<HTMLDivElement>(null);

  const toggleUnread = () => {
    if (!onlyUnread) setKept(new Set(sorted.filter(isUnread).map((m) => m.id)));
    setOnlyUnread(!onlyUnread);
    setPage(1);
  };
  const shown = onlyUnread ? sorted.filter((m) => isUnread(m) || kept.has(m.id)) : sorted;
  const total = shown.length;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const currentPage = Math.min(Math.max(1, page), totalPages);
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1;
  const end = Math.min(currentPage * PAGE_SIZE, total);
  const paged = shown.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);

  useEffect(() => {
    listRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  }, [currentPage]);

  return (
    <>
      <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
        <div className="flex items-center gap-2">
          {props.windowButton}
          <h2 className="flex items-center gap-1.5 whitespace-nowrap text-sm font-semibold">
            <Icon name="inbox" className="h-4 w-4 text-slate-400" />
            Caixa de Entrada{unread > 0 && ` (${unread})`}
          </h2>
          <button
            type="button"
            aria-pressed={onlyUnread}
            onClick={toggleUnread}
            title={onlyUnread ? "Mostrar todas as notas" : "Mostrar só as notas não lidas"}
            aria-label={onlyUnread ? "Mostrar todas as notas" : "Mostrar só as notas não lidas"}
            className={`flex items-center justify-center rounded-md border p-1 text-xs transition-colors ${
              onlyUnread
                ? "border-brand bg-brand/20 text-brand shadow-sm"
                : "border-line text-slate-400 hover:border-slate-500 hover:text-slate-200"
            }`}
          >
            <Icon name="filterEye" className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="flex items-center gap-0.5 text-xs text-slate-400 select-none">
          <button
            type="button"
            disabled={currentPage <= 1}
            onClick={() => setPage(1)}
            title="Primeira página"
            aria-label="Primeira página"
            className="rounded p-1 text-slate-400 hover:bg-line hover:text-slate-200 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-400 transition-colors"
          >
            <Icon name="chevronsLeft" className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={currentPage <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            title="Página anterior"
            aria-label="Página anterior"
            className="rounded p-1 text-slate-400 hover:bg-line hover:text-slate-200 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-400 transition-colors"
          >
            <Icon name="chevronLeft" className="h-3.5 w-3.5" />
          </button>
          <span className="px-1.5 font-mono text-[11px] tabular-nums text-slate-300">
            {total === 0 ? "0 / 0" : `${start} - ${end} / ${total}`}
          </span>
          <button
            type="button"
            disabled={currentPage >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            title="Próxima página"
            aria-label="Próxima página"
            className="rounded p-1 text-slate-400 hover:bg-line hover:text-slate-200 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-400 transition-colors"
          >
            <Icon name="chevronRight" className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={currentPage >= totalPages}
            onClick={() => setPage(totalPages)}
            title="Última página"
            aria-label="Última página"
            className="rounded p-1 text-slate-400 hover:bg-line hover:text-slate-200 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-400 transition-colors"
          >
            <Icon name="chevronsRight" className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
      <div ref={listRef} className="scroll-thin flex-1 space-y-2 overflow-y-auto p-3">
        {paged.length === 0 && <p className="py-8 text-center text-sm text-slate-500">{onlyUnread && messages.length > 0 ? "Nenhuma nota não lida." : "Nada pendente. Aproveite o dia."}</p>}
        {paged.map((m) => <MessageCard key={m.id} m={m} unread={isUnread(m)} expanded={openId === m.id} onExpand={(v) => expand(m.id, v)} onOpen={() => markRead(m.id)} onClose={() => setKept((k) => { const next = new Set(k); next.delete(m.id); return next; })} {...props} />)}
      </div>
    </>
  );
}

/** Which notes this browser opened before read was kept in the factory: carried over, never written. */
const READ_KEY = "loompa.inbox.read";
function loadRead(): Set<string> {
  try { return new Set(JSON.parse(localStorage.getItem(READ_KEY) ?? "[]")); } catch { return new Set(); }
}

const SHOT_LABEL: Record<string, string> = { "desktop.png": "Computador", "mobile.png": "Celular (390 px)" };

/** The page as the smoke saw it, at each width: the founder looks before opening the product
 * (ADR-0030). A click opens the full image. */
function Shots({ m }: { m: Message }) {
  const url = (name: string) => `/api/factories/${m.factory}/stories/${m.story_id}/shots/${name}`;
  const [viewing, setViewing] = useState<Viewing | null>(null);
  return (
    <div className="mt-2 flex items-start gap-2">
      <ScreenViewer viewing={viewing} onClose={() => setViewing(null)} />
      {(m.images ?? []).map((name) => (
        <a key={name} href={url(name)} onClick={(e) => { e.preventDefault(); setViewing({ url: url(name), title: SHOT_LABEL[name] ?? name, kind: "image" }); }} className="group block" title="Abrir a imagem inteira">
          <img src={url(name)} alt={SHOT_LABEL[name] ?? name} loading="lazy"
            className={`max-h-40 rounded border border-line object-cover object-top group-hover:border-slate-400 ${name === "mobile.png" ? "w-20" : "w-48"}`} />
          <span className="mt-0.5 block text-center text-[10px] text-slate-400">{SHOT_LABEL[name] ?? name}</span>
        </a>
      ))}
    </div>
  );
}

/** A step only the founder can do (ADR-0044 §4): the links, a field whose value goes straight
 * to the secrets file and never comes back, and the check in code that says what is missing. */
function GuideBox({ m, closed }: { m: Message; closed: boolean }) {
  const g = m.guide!;
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; missing: string } | null>(g.missing ? { ok: false, missing: g.missing } : null);
  const [error, setError] = useState("");
  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(String(e).replace(/^Error: \d+ /, "")); } finally { setBusy(false); }
  };
  const save = () => run(async () => { await api.publishValue(m.factory, g.step, value); setValue(""); setSaved(true); });
  const verify = () => run(async () => {
    if (value.trim()) { await api.publishValue(m.factory, g.step, value); setValue(""); setSaved(true); }
    setResult(await api.publishVerify(m.factory, g.step));
  });
  return (
    <div className="mt-3 space-y-2 rounded-md border border-line bg-panel/60 p-2 text-xs">
      {g.links.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {g.links.map((l) => (
            <a key={l.url} href={l.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded border border-line px-2 py-0.5 text-sky-300 hover:border-sky-400 hover:text-sky-200">
              <Icon name="globe" className="h-3 w-3" />{l.label}
            </a>
          ))}
        </div>
      )}
      {!closed && g.step && g.field && (
        <label className="block">
          <span className="text-slate-300">{g.field}</span>
          <span className="ml-1 text-slate-500"><Icon name="lock" className="mr-0.5 inline h-3 w-3 align-[-2px]" />vai direto para o arquivo de segredos do seu computador; nenhum modelo vê</span>
          <div className="mt-1 flex gap-2">
            {g.kind === "json" ? (
              <textarea value={value} onChange={(e) => setValue(e.target.value)} rows={3} spellCheck={false} autoComplete="off" placeholder="Cole aqui todo o conteúdo do arquivo" className="flex-1 rounded-md border border-line bg-ink px-2 py-1 font-mono" />
            ) : (
              <input type="password" value={value} onChange={(e) => setValue(e.target.value)} autoComplete="off" placeholder="Cole aqui" className="flex-1 rounded-md border border-line bg-ink px-2 py-1" />
            )}
            <button className="btn-ghost" disabled={busy || !value.trim()} onClick={save}>Guardar</button>
          </div>
          {saved && <span className="mt-1 block text-emerald-300">Guardado.</span>}
        </label>
      )}
      {!closed && g.step && (
        <button className="btn-primary" disabled={busy} onClick={verify}>
          {busy ? "conferindo…" : g.manual ? "Pronto, já fiz" : "Pronto, verificar"}
        </button>
      )}
      {result && !result.ok && <p className="text-amber-300">Ainda falta: {result.missing}</p>}
      {result?.ok && <p className="text-emerald-300"><Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Conferido. O próximo passo, se houver, chega aqui.</p>}
      {error && <p className="text-red-300">{error}</p>}
    </div>
  );
}

/** The title with the story's id as a link to the story's detail (the rest still opens the note). */
/** The story a note is about, the same tag everywhere in the inbox: grey, the coloured icon of
 *  its kind, its id in grey; a click opens it. */
export function StoryTag({ sid, onOpenStory }: { sid: string; onOpenStory: (id: string) => void }) {
  const kind = kindOfCard({ id: sid });
  return (
    <button type="button" className="chip inline-flex shrink-0 items-center gap-1 bg-slate-800 font-mono text-slate-400 hover:text-slate-200" title={`Abrir ${sid} (${kind.label})`}
      onClick={(e) => { e.stopPropagation(); onOpenStory(sid); }}>
      <Icon name={kind.icon} className={`h-3 w-3 ${kind.color}`} />{sid}
    </button>
  );
}

/** The title without the story's id, which the tag beside it already says, and without the
 *  preposition that led to it: "A especificação de SF-045 ainda…" read "A especificação de ainda…". */
function withoutId(title: string, sid?: string | null): string {
  if (!sid || !title.includes(sid)) return title;
  const id = sid.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const out = title.replace(new RegExp(`(?:\\s+(?:de|da|do|em|na|no))?\\s*${id}`), "").replace(/\s{2,}/g, " ").replace(/^[\s:·—-]+|[\s:·—-]+$/g, "").trim();
  return out ? out.charAt(0).toUpperCase() + out.slice(1) : title;
}

/** A note that still needs the founder's answer: pending, with something to decide. Answered or
 *  withdrawn (the factory went on without it) it no longer waits. */
export function awaiting(m: Message): boolean {
  return m.status === "pending" && ((m.options?.length ?? 0) > 0 || (m.decisions?.length ?? 0) > 0 || (m.questions?.length ?? 0) > 0);
}

export function MessageCard({ m, unread = false, expanded, onExpand, onOpen, onClose, onReply, onArchive, onOpenStory, onOpenSprint, onOpenMeeting, onOpenSettings }: { m: Message; unread?: boolean; expanded?: boolean; onExpand?: (open: boolean) => void; onOpen?: () => void; onClose?: () => void } &Pick<Parameters<typeof Inbox>[0], "onReply" | "onArchive" | "onOpenStory" | "onOpenSprint" | "onOpenMeeting" | "onOpenSettings">) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  // an accordion when the list drives it (`expanded`/`onExpand`: one note open at a time), else its own
  const [own, setOwn] = useState(false);
  const open = expanded ?? own;
  const setOpen = (v: boolean) => (onExpand ? onExpand(v) : setOwn(v));
  // minimizing a note is what closes it for the "unread only" list: it is read by then and leaves the list
  const collapse = () => { setOpen(false); onClose?.(); };
  const toggle = () => { if (open) collapse(); else { onOpen?.(); setOpen(true); } };
  // answered or withdrawn: the note stays as history, but no button works any more
  const closed = m.status !== "pending";
  const when = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  // side decisions (suggested cards): the recommended option unless the founder picks another
  const open_decisions = m.decisions.filter((d) => !d.chosen);
  const [picked, setPicked] = useState<Record<string, string>>({});
  const choice = (d: Message["decisions"][number]) => picked[d.id] ?? d.options.find((o) => o.recommended)?.key ?? d.options[0]?.key ?? "backlog";
  // the batch questions (plan 15.4): the recommended option unless the founder picks or writes another
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const answerOf = (q: NonNullable<Message["questions"]>[number]) => answers[q.id] ?? q.options.find((o) => o.recommended)?.key ?? q.options[0]?.key ?? "";
  // what to adjust in each screen of a design approval, joined into the answer's text
  const [notes, setNotes] = useState<Record<string, string>>({});
  const adjustText = () => [text, ...Object.entries(notes).filter(([, v]) => v.trim()).map(([k, v]) => `${k}: ${v.trim()}`)].filter(Boolean).join("\n");
  // the founder's own instruction (ADR-0073): the server's copy, or the one a call just returned
  const [mine, setMine] = useState<{ ins: Instruction | null | undefined; status?: Message["status"] } | null>(null);
  const ins = mine ? mine.ins : m.instruction;
  const [insError, setInsError] = useState("");
  // "Pedir revisão da fábrica" (ADR-0074 §8): asked once, the note comes back with Wonka's reading
  const [review, setReview] = useState<"" | "asked" | "error">("");
  const instruct = async (fn: () => Promise<Message>) => {
    setBusy(true); setInsError("");
    try { const r = await fn(); setMine({ ins: r.instruction, status: r.status }); if (r.status === "pending") setText(""); }
    catch (e) { setInsError(String(e).replace(/^Error: \d+ /, "").replace(/^\{"detail":"(.*)"\}$/, "$1")); }
    finally { setBusy(false); }
  };
  const readings = ins?.readings ?? 0;
  // a reading or a confirm in flight holds the note; older than the server's 5 minutes it died
  const inFlight = (ins?.status === "reading" || ins?.status === "running") && Date.now() / 1000 - (ins.started ?? 0) < 300;
  const k = KIND[m.kind];
  const send = async (opt: string | null) => {
    setBusy(true);
    try {
      const qa = Object.fromEntries((m.questions ?? []).map((q) => [q.id, answerOf(q)]));
      await onReply(m, opt, (m.screens?.length ? adjustText() : text) || null, Object.fromEntries(open_decisions.map((d) => [d.id, choice(d)])), qa);
      // answered: the note is read and folds back to its title, kept in the list as history
      onOpen?.();
      collapse();
    } finally { setBusy(false); }
  };
  return (
    <article id={`note-${m.id}`} className={`rounded-md border p-3 ${unread ? "border-transparent bg-raised" : "border-transparent bg-raised/50"}`}>
      {/* the whole header opens and closes the note (an accordion); only the story's link does
          something else. Status marks sit at the right, after the date. */}
      <div role="button" tabIndex={0} aria-expanded={open} aria-label={open ? "Fechar a nota" : "Abrir a nota"}
        className="flex cursor-pointer select-none items-start gap-2" onClick={toggle}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } }}>
        <Icon name="chevronRight" className={`mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500 transition-transform ${open ? "rotate-90" : ""}`} />
        <span className={`chip ${k.cls} ${unread ? "" : "opacity-70"}`}>{k.label}</span>
        {/* the story always as one tag before the title: grey, the kind's coloured icon, the id
            in grey (Founder, 27/10); the id is taken out of the title's words */}
        {m.story_id && <StoryTag sid={m.story_id} onOpenStory={onOpenStory} />}
        <span className={`flex-1 text-left text-sm leading-snug ${unread ? "font-bold text-slate-50" : "font-normal text-slate-400"}`}>
          {withoutId(m.title, m.story_id)}
        </span>
        <time dateTime={m.created_at} className="shrink-0 whitespace-nowrap pt-0.5 text-[11px] text-slate-500" title="Data e hora em que chegou">{when(m.created_at)}</time>
        <span className="flex w-4 shrink-0 justify-center pt-0.5">
          {m.status === "answered" ? <span title="Respondida"><Icon name="check" className="h-3.5 w-3.5 text-emerald-400" /></span>
            : m.status === "withdrawn" ? <span title="Não vale mais"><Icon name="ban" className="h-3.5 w-3.5 text-slate-500" /></span>
            : (unread || awaiting(m)) ? <span className="mt-1 h-2 w-2 rounded-full bg-brand" title={awaiting(m) ? "Espera a sua decisão" : "Não lida"} />
            : null}
        </span>
      </div>
      {open && (
        <>
          {/* a discreet line between the header and the open note */}
          <div className="mt-2 border-t border-line/50" />
          <ChatText text={m.context} className="mt-2" />
          {m.sprint_id && (
            <p className="mt-1 text-xs text-slate-400">
              Sprint:{" "}
              <button type="button" className="text-brand underline decoration-dotted underline-offset-2 hover:text-white" title="Abrir o relatório do sprint"
                onClick={() => onOpenSprint(m.sprint_id!)}>{m.sprint_id}</button>
            </p>
          )}
          {m.impact && <p className="mt-1 text-xs italic text-slate-400">{m.impact}</p>}
          {m.story_id && (m.images?.length ?? 0) > 0 && <Shots m={m} />}
          {(m.screens?.length ?? 0) > 0 && (
            <DesignScreens slug={m.factory} screens={m.screens!} notes={m.status === "pending" ? notes : undefined} onNote={(key, v) => setNotes((n) => ({ ...n, [key]: v }))} />
          )}
          {m.guide && <GuideBox m={m} closed={closed} />}
          {(m.questions?.length ?? 0) > 0 && (
            <div className="mt-3 space-y-3 rounded-md border border-line bg-panel/60 p-2">
              {m.questions!.map((q) => {
                const typed = !q.options.some((o) => o.key === answerOf(q));
                return (
                  <div key={q.id} className="text-xs">
                    <div className="text-sm text-slate-200">{q.text}</div>
                    {q.why && <div className="text-slate-400">{q.why}</div>}
                    {closed ? (
                      <div className="mt-1 text-lime-300">{answeredWith(q, m)}</div>
                    ) : (<>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {q.options.map((o) => (
                        <button key={o.key} type="button" onClick={() => setAnswers((a) => ({ ...a, [q.id]: o.key }))} className={`rounded border px-2 py-0.5 ${answerOf(q) === o.key ? "border-brand bg-brand/20 text-slate-50" : "border-line text-slate-400 hover:text-slate-200"}`}>
                          {o.label}{o.recommended && <Icon name="star" className="ml-1 inline h-3 w-3 align-[-1px] text-amber-300" />}
                        </button>
                      ))}
                    </div>
                    <input value={typed ? answerOf(q) : ""} onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))} placeholder="…ou escreva outra resposta" className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-0.5" />
                    </>)}
                  </div>
                );
              })}
            </div>
          )}
          {m.conversation_id && onOpenMeeting && (
            <button className="btn-primary mt-2 mr-2 text-xs" onClick={() => onOpenMeeting(m.conversation_id!)}>
              {m.title.toLowerCase().includes("brainstorm") ? <><Icon name="lightbulb" /> Abrir o brainstorm</> : <><Icon name="calendar" /> Abrir a reunião</>}
            </button>
          )}
          {m.settings_tab && onOpenSettings && <button className="btn-primary mt-2 mr-2 text-xs" onClick={() => onOpenSettings(m.settings_tab!)}><Icon name="settings" /> Gerenciar modelos</button>}
          {m.decisions.length > 0 && (
            <div className="mt-3 space-y-2 rounded-md border border-line bg-panel/60 p-2">
              <p className="text-xs font-semibold text-slate-300"><Icon name="lightbulb" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" /> Achados sugeridos — decida cada um</p>
              {m.decisions.map((d) => (
                <div key={d.id} className="text-xs">
                  <div className="text-slate-200">{d.title}</div>
                  {d.context && <div className="text-slate-400">{d.context}</div>}
                  {d.chosen ? (
                    <div className="mt-1 text-lime-300">decidido: {d.options.find((o) => o.key === d.chosen)?.label ?? d.chosen}</div>
                  ) : closed ? (
                    <div className="mt-1 text-slate-400">ficou no backlog, sem decisão</div>
                  ) : (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {d.options.map((o) => (
                        <button key={o.key} type="button" onClick={() => setPicked((p) => ({ ...p, [d.id]: o.key }))} className={`rounded border px-2 py-0.5 ${choice(d) === o.key ? "border-brand bg-brand/20 text-slate-50" : "border-line text-slate-400 hover:text-slate-200"}`}>
                          {o.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          {closed && <Closed m={m} when={when} />}
          {/* a code delivery is tried before it is accepted (ADR-0047); the checklist is in the report above */}
          {!closed && m.kind === "delivery" && m.story_id && m.factory && !/^(Pesquisa|Telas)/.test(m.title) && !m.screens?.length && (
            <div className="mt-2 text-xs"><TestThis slug={m.factory} id={m.story_id} /></div>
          )}
          {!closed && m.options.length > 0 && !m.guide?.step && (
            <div className="mt-2 flex flex-wrap gap-2">
              {m.options.map((o) => (
                <button key={o.key} disabled={busy} title={o.description} onClick={() => send(o.key)} className={o.recommended ? "btn-primary" : "btn-ghost"}>
                  {o.label}{o.recommended && <Icon name="star" className="ml-1 inline h-3 w-3 align-[-1px] text-amber-300" />}
                </button>
              ))}
            </div>
          )}
          {/* what an option makes the factory do, readable without hovering (ADR-0037 §1) */}
          {!closed && m.options.some((o) => o.description) && (
            <ul className="mt-1 space-y-0.5 text-[11px] text-slate-400">
              {m.options.filter((o) => o.description).map((o) => (
                <li key={o.key}><span className="text-slate-300">{o.label}:</span> {o.description}</li>
              ))}
            </ul>
          )}
          {!closed && ins && <InstructionPanel ins={ins} busy={busy} inFlight={inFlight} error={insError}
            onConfirm={() => instruct(async () => (await api.instructConfirm(m.factory, m.id, ins.proposal ?? "")).message)}
            onDiscard={() => instruct(() => api.instructDiscard(m.factory, m.id))} />}
          {!closed && !ins && insError && <p className="mt-2 text-xs text-amber-300">{insError}</p>}
          {!closed && m.allow_free_text && (
            <div className="mt-2 flex gap-2">
              <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Orientação livre (opcional)…" className="flex-1 rounded-md border border-line bg-panel px-2 py-1 text-sm" />
              {m.options.length === 0 && <button className="btn-primary" disabled={busy || !text} onClick={() => send(null)}>Enviar</button>}
              {m.options.length > 0 && !m.guide?.step && (
                <button className="btn-ghost whitespace-nowrap" disabled={busy || !text.trim() || readings >= 3 || inFlight}
                  title={readings >= 3 ? "Já li três instruções nesta nota: escolha uma opção ou abra uma reunião" : "Nenhuma das opções: o Master lê o que você escreveu e mostra o que vai fazer antes de fazer"}
                  onClick={() => instruct(() => api.instruct(m.factory, m.id, text))}>
                  <Icon name="edit" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Enviar como instrução
                </button>
              )}
            </div>
          )}
          {!closed && m.story_id && m.kind !== "info" && (
            <div className="mt-2 text-[11px]">
              {review === "asked" ? (
                <span className="text-amber-300">Revisão da fábrica pedida: a esteira foi pausada e o Wonka está lendo esta história. A nota volta com o parecer; depois, retome a esteira pelo Play.</span>
              ) : (
                <button className="text-slate-400 underline-offset-2 hover:text-amber-300 hover:underline" disabled={busy}
                  title="Desconfia de um laço ou de um problema da própria fábrica? A esteira pausa e o Wonka revisa esta história e o código do Loompa."
                  onClick={() => api.review(m.factory, m.id).then(() => setReview("asked"), () => setReview("error"))}>
                  <Icon name="search" className="mr-1 inline h-3 w-3 align-[-2px]" />Pedir revisão da fábrica
                </button>
              )}
              {review === "error" && <span className="ml-2 text-red-300">não consegui pedir agora; tente de novo</span>}
            </div>
          )}
          <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
            <span className="inline-flex items-center gap-1">{loompaName(m.sender)}{m.story_id && <> · <StoryTag sid={m.story_id} onOpenStory={onOpenStory} /></>}{m.shared && <span className="ml-1 rounded bg-slate-700/60 px-1 text-slate-300" title="Nota sobre a própria fábrica: aparece em todas as caixas, e lida ou respondida em uma, fica assim em todas.">todas as fábricas</span>}</span>
            <button className="hover:text-slate-300" onClick={() => onArchive(m)}>arquivar</button>
          </div>
        </>
      )}
    </article>
  );
}

/** What the founder chose for a batch question, by its label when it was one of the options. */
function answeredWith(q: NonNullable<Message["questions"]>[number], m: Message) {
  const given = m.answer?.answers?.[q.id];
  if (!given) return "sem resposta";
  return q.options.find((o) => o.key === given)?.label ?? given;
}

/** The decision already taken (or no longer needed), in place of the buttons. */
function Closed({ m, when }: { m: Message; when: (iso: string) => string }) {
  if (m.status === "withdrawn") {
    return <p className="mt-2 rounded-md border border-line bg-panel/60 px-2 py-1 text-xs text-slate-400"><Icon name="ban" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Esta pergunta não vale mais: a fábrica seguiu sem ela.</p>;
  }
  const a = m.answer;
  const label = m.instruction?.status === "done" ? null : a?.option_key ? m.options.find((o) => o.key === a.option_key)?.label ?? a.option_key : null;
  return (
    <div className="mt-2 rounded-md border border-emerald-900/60 bg-emerald-950/30 px-2 py-1 text-xs text-slate-300">
      <Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px] text-emerald-400" />
      Respondida{a && <> em {when(a.answered_at)}</>}{label && <>: <span className="font-semibold text-slate-100">{label}</span></>}
      {m.instruction?.status === "done" ? (
        <>
          <span>: <span className="font-semibold text-slate-100">sua instrução</span></span>
          <p className="mt-1 whitespace-pre-line text-slate-400">“{m.instruction.literal ?? m.instruction.text}”</p>
          {(m.instruction.done ?? []).length > 0 && (
            <ul className="mt-1 space-y-0.5 text-slate-300">{m.instruction.done!.map((d) => <li key={d}>• {d}</li>)}</ul>
          )}
        </>
      ) : a?.text && <p className="mt-1 whitespace-pre-line text-slate-400">“{a.text}”</p>}
    </div>
  );
}

/** The founder's own instruction on a note (ADR-0073): the Master's reading, what will happen
 * (written by the factory from the checked actions), what will not and why, then Confirmar. */
function InstructionPanel({ ins, busy, inFlight, error, onConfirm, onDiscard }: { ins: Instruction; busy: boolean; inFlight: boolean; error: string; onConfirm: () => void; onDiscard: () => void }) {
  if (ins.status === "discarded" || ins.status === "done") return error ? <p className="mt-2 text-xs text-amber-300">{error}</p> : null;
  const stale = (ins.status === "reading" || ins.status === "running") && !inFlight;
  return (
    <div className="mt-3 space-y-2 rounded-md border border-amber-700/50 bg-amber-950/20 p-2 text-xs">
      <p className="font-semibold text-amber-200"><Icon name="edit" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Sua instrução</p>
      {ins.text && <p className="whitespace-pre-line text-slate-400">“{ins.text}”</p>}
      {inFlight && <p className="text-slate-300">{ins.status === "running" ? "Aplicando a sua instrução…" : "O Master está lendo a sua instrução…"}</p>}
      {stale && <p className="text-amber-300">A leitura anterior não terminou. Escreva de novo, ou escolha uma das opções.</p>}
      {ins.status === "failed" && ins.error && <p className="text-amber-300">{ins.error}</p>}
      {(ins.status === "failed" || ins.status === "applied") && (ins.done ?? []).length > 0 && (
        <div>
          <p className="text-slate-400">Já feito:</p>
          <ul className="mt-0.5 space-y-0.5 text-slate-300">{ins.done!.map((d) => <li key={d}>• {d}</li>)}</ul>
          {ins.status === "applied" && <p className="mt-1 text-slate-500">A nota continua esperando uma das opções.</p>}
        </div>
      )}
      {ins.status === "asked" && (
        <div>
          <p className="text-slate-300">O Master precisa entender melhor antes de fazer qualquer coisa:</p>
          <p className="mt-1 text-slate-100">{ins.question}</p>
          <p className="mt-1 text-slate-500">Responda no campo abaixo e envie como instrução de novo.</p>
        </div>
      )}
      {ins.status === "proposed" && (
        <>
          {ins.understood && <div><p className="text-slate-400">Entendi assim:</p><ChatText text={ins.understood} className="text-slate-200" /></div>}
          <div>
            <p className="text-slate-400">Ao confirmar, a fábrica vai:</p>
            <ul className="mt-0.5 space-y-0.5 text-slate-100">{(ins.lines ?? []).map((l) => <li key={l}>• {l}</li>)}</ul>
          </div>
          {(ins.dropped ?? []).length > 0 && (
            <div>
              <p className="text-slate-400">Não vai acontecer por aqui:</p>
              <ul className="mt-0.5 space-y-0.5 text-slate-300">{ins.dropped!.map((l) => <li key={l}>• {l}</li>)}</ul>
            </div>
          )}
          {ins.warn && <p className="text-amber-300">{ins.warn}</p>}
          <p className="text-slate-500">Se não for isso, escreva de novo abaixo e envie como instrução: o Master lê as duas.</p>
        </>
      )}
      {error && <p className="text-amber-300">{error}</p>}
      <div className="flex flex-wrap gap-2">
        {ins.status === "proposed" && <button className="btn-primary" disabled={busy} onClick={onConfirm}><Icon name="check" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />Confirmar</button>}
        {!inFlight && ins.status !== "applied" && <button className="btn-ghost" disabled={busy} onClick={onDiscard}>Desistir (voltar às opções)</button>}
      </div>
    </div>
  );
}
