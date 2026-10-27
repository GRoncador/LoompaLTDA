/** What a story is doing at this moment, in the founder's words (Founder, 27/10): the model call
 * in flight says whether it is thinking, answering or writing a file, and a tool says it is
 * running. The same line on the kanban card and in the backstage's live block. */
import type { StoryActivity, StoryLoops } from "./types";

// Plain words, no file names and no search terms: the founder reads what kind of work it is,
// not a log (Founder, 27/10). What a file is, from its name: code, tests, the page, the look...
function what(path?: string | null): string {
  const p = (path ?? "").toLowerCase();
  if (!p) return "o código";
  if (/(^|\/)tests?\/|\.test\.|\.spec\.|_test\.|test_/.test(p)) return "os testes";
  if (/\.(css|scss|sass|less)$/.test(p)) return "o visual";
  if (/\.(html?|jsx|tsx|vue|svelte)$/.test(p)) return "a página";
  if (/\.(md|mdx|txt|rst)$/.test(p)) return "o texto";
  if (/\.(svg|png|jpe?g|gif|webp)$/.test(p)) return "a arte";
  if (/\.(json|ya?ml|toml|ini|env)$|package\.json/.test(p)) return "a configuração";
  return "o código";
}

// a tool executing now
const RUNNING: Record<string, (path?: string | null) => string> = {
  read_file: (f) => `lendo ${what(f)}`, list_dir: () => "olhando o projeto", search: () => "procurando no código",
  find_symbol: () => "procurando no código", write_file: (f) => `salvando ${what(f)}`, edit_file: (f) => `salvando ${what(f)}`,
  apply_patch: (f) => `salvando ${what(f)}`, delete_file: (f) => `apagando ${what(f)}`, run_tests: () => "rodando os testes",
  run_lint: () => "conferindo o código", fix_lint: () => "arrumando o código", run_command: () => "rodando um comando",
  screenshot: () => "olhando a tela", web_search: () => "pesquisando na web", fetch_url: () => "lendo uma página da web",
};
// a tool call the model is still writing: what it is about to do
const ABOUT_TO: Record<string, (path?: string | null) => string> = {
  read_file: (f) => `vai ler ${what(f)}`, list_dir: () => "vai olhar o projeto", search: () => "vai procurar no código",
  find_symbol: () => "vai procurar no código", delete_file: (f) => `vai apagar ${what(f)}`, run_tests: () => "vai rodar os testes",
  run_lint: () => "vai conferir o código", fix_lint: () => "vai arrumar o código", run_command: () => "vai rodar um comando",
  done: () => "fechando a tarefa", blocked: () => "pedindo ajuda",
};
// writing a file is writing: code, a doc, a test
export const WRITES = new Set(["write_file", "edit_file", "apply_patch"]);

export function elapsed(iso: string | null | undefined, now: number): string {
  if (!iso) return "";
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}

export type NowState = { text: string; kind: "tool" | "thinking" | "answering" | "writing" | "about" | "waiting" };

export function nowState(a: StoryActivity | null | undefined, now: number): NowState | null {
  if (!a) return null;
  if (a.tool_running) {
    const t = a.tool_running;
    return { kind: "tool", text: `${RUNNING[t.tool]?.(t.path) ?? "trabalhando"} · ${elapsed(t.since, now)}` };
  }
  if (!a.live) return null;
  const n = `${(a.thinking ?? 0).toLocaleString("pt-BR")} tokens`;
  if (a.live_mode === "thinking") return { kind: "thinking", text: `pensando · ${n}` };
  if (a.live_mode === "answering") return { kind: "answering", text: `respondendo · ${n}` };
  if (a.live_mode === "tool" && a.live_tool) {
    if (WRITES.has(a.live_tool)) return { kind: "writing", text: `escrevendo ${what(a.live_path)} · ${n}` };
    return { kind: "about", text: `${ABOUT_TO[a.live_tool]?.(a.live_path) ?? "decidindo o próximo passo"} · ${n}` };
  }
  return { kind: "waiting", text: `esperando o modelo · ${elapsed(a.call_since, now)}` };
}

/** The rework of a story in one line per kind, for a tooltip: what counts, then what does not. */
export function loopsTip(l: StoryLoops | null | undefined, open = true): string {
  if (!l || l.kinds.length === 0) return "Nenhuma volta até agora";
  const rework = l.kinds.filter((k) => k.rework);
  const other = l.kinds.filter((k) => !k.rework);
  return [
    rework.length ? `${l.rework} ${l.rework === 1 ? "retrabalho" : "retrabalhos"}${open ? " até agora" : ""}:` : "Nenhum retrabalho",
    ...rework.map((k) => `• ${k.count}× ${k.label}`),
    other.length ? "Outras voltas (não contam como retrabalho):" : "",
    ...other.map((k) => `• ${k.count}× ${k.label}`),
    "Os detalhes da história mostram cada uma, na ordem em que aconteceram.",
  ].filter(Boolean).join("\n");
}

/** The time a model or a tool really ran, with the call or tool running now added while it runs. */
export function busyNow(busyMs: number | null | undefined, a: StoryActivity | null | undefined, now: number, running: boolean): number {
  let ms = busyMs ?? 0;
  if (running && a) {
    const since = a.tool_running?.since ?? (a.live ? a.call_since : null);
    if (since) ms += Math.max(0, now - Date.parse(since));
  }
  return ms;
}

export function hm(ms: number): string {
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}`;
}

/** The round the story is in now (Founder, 27/10): the model calls already answered in the task
 * (or the step), plus the one being written. While the tools of a round run, it is still that round. */
export function currentRound(a: StoryActivity | null | undefined): number {
  if (!a) return 0;
  return (a.rounds ?? 0) + (a.live ? 1 : 0);
}

// the passes of a task, in plain words (the trace says "self_check", "fix")
export const PASS_NAME: Record<string, string> = {
  self_check: "revisão própria", fix: "correção", consolidate: "consolidação", reproducer_retry: "nova tentativa de reproduzir",
};
