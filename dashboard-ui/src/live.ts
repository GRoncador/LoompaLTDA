/** What a story is doing at this moment, in the founder's words (Founder, 27/10): the model call
 * in flight says whether it is thinking, answering or writing a file, and a tool says it is
 * running. The same line on the kanban card and in the backstage's live block. */
import type { StoryActivity } from "./types";

// a tool executing now
const RUNNING: Record<string, string> = {
  read_file: "lendo", list_dir: "olhando a pasta", search: "buscando", find_symbol: "procurando",
  write_file: "salvando", edit_file: "aplicando a edição em", apply_patch: "aplicando a edição em", delete_file: "apagando",
  run_tests: "rodando os testes", run_lint: "conferindo o estilo", fix_lint: "arrumando o estilo",
  run_command: "rodando um comando", screenshot: "fotografando a tela", web_search: "pesquisando na web",
};
// a tool call the model is still writing: what it is about to do
const ABOUT_TO: Record<string, string> = {
  read_file: "vai ler", list_dir: "vai olhar a pasta", search: "vai buscar", find_symbol: "vai procurar",
  delete_file: "vai apagar", run_tests: "vai rodar os testes", run_lint: "vai conferir o estilo",
  fix_lint: "vai arrumar o estilo", run_command: "vai rodar um comando", done: "fechando a tarefa", blocked: "pedindo ajuda",
};
// writing a file is writing: code, a doc, a test
export const WRITES = new Set(["write_file", "edit_file", "apply_patch"]);

const file = (path?: string | null, query?: string | null) => {
  const name = path ? path.split("/").pop() : query ?? "";
  return name ? ` ${name}` : "";
};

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
    return { kind: "tool", text: `${RUNNING[t.tool] ?? `usando ${t.tool}`}${file(t.path, t.query)} · ${elapsed(t.since, now)}` };
  }
  if (!a.live) return null;
  const n = `${(a.thinking ?? 0).toLocaleString("pt-BR")} tokens`;
  if (a.live_mode === "thinking") return { kind: "thinking", text: `pensando · ${n}` };
  if (a.live_mode === "answering") return { kind: "answering", text: `respondendo · ${n}` };
  if (a.live_mode === "tool" && a.live_tool) {
    if (WRITES.has(a.live_tool)) return { kind: "writing", text: `escrevendo${file(a.live_path)} · ${n}` };
    return { kind: "about", text: `${ABOUT_TO[a.live_tool] ?? `vai usar ${a.live_tool}`}${file(a.live_path)} · ${n}` };
  }
  return { kind: "waiting", text: `esperando o modelo · ${elapsed(a.call_since, now)}` };
}
