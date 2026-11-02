import { useEffect, useState } from "react";
import { api } from "../api";
import { Icon } from "./Icon";
import { Modal } from "./Modal";
import Markdown from "./Markdown";

interface FolderInfo {
  key: string;
  label: string;
  description: string;
  count: number;
}

interface DocMeta {
  id: string;
  folder: string;
  title: string;
  updated_at: string;
  size: number;
}

interface DocData {
  id: string;
  folder: string;
  title: string;
  text: string;
  updated_at: string;
  direction?: string; // ADR-0080: a direction document, edited in place with its versions
  version?: number;
}

interface SearchResult {
  id: string;
  folder: string;
  title: string;
  snippet: string;
}

const FOLDER_LABELS: Record<string, string> = {
  empresa: "Empresa",
  decisoes: "Decisões",
  produto: "Decisões do produto",
  constituicao: "Constituição",
  especificacoes: "Especificações",
  licoes: "Lições",
  design: "Design",
  crescimento: "Crescimento",
  relatorios: "Relatórios",
};

export default function VaultModal({
  slug,
  onClose,
  initialDocId,
  onOpenChat,
  onOpenConversation,
}: {
  slug: string;
  onClose: () => void;
  initialDocId?: string;
  onOpenChat?: (initialText?: string) => void;
  onOpenConversation?: (id: string) => void;
}) {
  const [folders, setFolders] = useState<FolderInfo[]>([]);
  const [activeFolder, setActiveFolder] = useState<string>("empresa");
  const [docs, setDocs] = useState<DocMeta[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(initialDocId ?? null);
  const [currentDoc, setCurrentDoc] = useState<DocData | null>(null);
  const [loadingDoc, setLoadingDoc] = useState(false);

  // Search state
  const [query, setQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"name" | "excerpt">("name");
  const [searchResults, setSearchResults] = useState<SearchResult[] | null>(null);
  const [searching, setSearching] = useState(false);
  // ADR-0080: a direction document's own tabs — read, its versions, an edit in place
  const [tab, setTab] = useState<"read" | "history" | "edit">("read");
  const [versions, setVersions] = useState<{ sha: string; at: string; message: string }[] | null>(null);
  const [shown, setShown] = useState<{ sha: string; diff: string } | null>(null);
  const [draftText, setDraftText] = useState("");
  const [why, setWhy] = useState("");
  const [proposeErr, setProposeErr] = useState<string | null>(null);
  useEffect(() => { setTab("read"); setVersions(null); setShown(null); setProposeErr(null); }, [selectedDocId]);
  const propose = (body: { text?: string; sha?: string }) => {
    if (!selectedDocId) return;
    setProposeErr(null);
    api.vaultPropose(slug, { id: selectedDocId, why, ...body })
      .then((r) => onOpenConversation?.(r.conversation.id))
      .catch((e) => setProposeErr(String((e as Error).message ?? e)));
  };

  // Load folders on mount
  useEffect(() => {
    fetch(`/api/factories/${slug}/vault/folders`)
      .then((r) => r.json())
      .then((data: FolderInfo[]) => {
        setFolders(data);
        if (!initialDocId && data.length > 0) {
          const firstNonEmpty = data.find((f) => f.count > 0) || data[0];
          setActiveFolder(firstNonEmpty.key);
        }
      })
      .catch(console.error);
  }, [slug, initialDocId]);

  // Load documents for active folder
  useEffect(() => {
    if (!activeFolder) return;
    fetch(`/api/factories/${slug}/vault/documents?folder=${activeFolder}`)
      .then((r) => r.json())
      .then((data: DocMeta[]) => {
        setDocs(data);
        if (!selectedDocId && data.length > 0 && !query) {
          setSelectedDocId(data[0].id);
        }
      })
      .catch(console.error);
  }, [slug, activeFolder, query, selectedDocId]);

  // Load active document content
  useEffect(() => {
    if (!selectedDocId) {
      setCurrentDoc(null);
      return;
    }
    setLoadingDoc(true);
    fetch(`/api/factories/${slug}/vault/document?id=${encodeURIComponent(selectedDocId)}`)
      .then((r) => {
        if (!r.ok) throw new Error("Documento não encontrado");
        return r.json();
      })
      .then((data: DocData) => {
        setCurrentDoc(data);
        setLoadingDoc(false);
      })
      .catch((err) => {
        console.error(err);
        setLoadingDoc(false);
      });
  }, [slug, selectedDocId]);

  // Deterministic search effect
  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setSearchResults(null);
      setSearching(false);
      return;
    }
    setSearching(true);
    const folderParam = activeFolder && activeFolder !== "all" ? `&folder=${activeFolder}` : "";
    const timer = setTimeout(() => {
      fetch(`/api/factories/${slug}/vault/search?q=${encodeURIComponent(q)}&mode=${searchMode}${folderParam}`)
        .then((r) => r.json())
        .then((res: SearchResult[]) => {
          setSearchResults(res);
          setSearching(false);
          if (res.length > 0 && (!selectedDocId || !res.some((r) => r.id === selectedDocId))) {
            setSelectedDocId(res[0].id);
          }
        })
        .catch((err) => {
          console.error(err);
          setSearching(false);
        });
    }, 200);
    return () => clearTimeout(timer);
  }, [slug, query, searchMode, activeFolder, selectedDocId]);

  // Handle internal markdown links inside the vault
  const handleLinkClick = async (href: string) => {
    if (!currentDoc) return;
    try {
      const res = await fetch(
        `/api/factories/${slug}/vault/resolve-link?current_id=${encodeURIComponent(currentDoc.id)}&href=${encodeURIComponent(href)}`
      );
      const data = await res.json();
      if (data.target) {
        setSelectedDocId(data.target);
      } else {
        // Fallback: try direct id match if it ends with .md
        setSelectedDocId(href.replace(/^\.?\//, ""));
      }
    } catch (e) {
      console.error("Erro ao resolver link interno:", e);
    }
  };

  return (
    <Modal
      title={
        <span className="flex items-center gap-2">
          <Icon name="bookOpen" className="h-5 w-5 text-brand" />
          <span>Documentos</span>
          <span className="text-xs font-normal text-slate-400">· Vault da fábrica</span>
        </span>
      }
      onClose={onClose}
      wide
      className="max-w-6xl !h-[88vh] flex flex-col p-5"
    >
      {/* Top Search & Filter Bar */}
      <div className="flex flex-wrap items-center gap-3 border-b border-line/60 pb-3">
        <div className="relative min-w-[280px] flex-1">
          <Icon name="search" className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            className="w-full rounded-md border border-line bg-ink py-1.5 pl-9 pr-8 text-sm placeholder:text-slate-500 focus:border-brand focus:outline-none"
            placeholder={
              searchMode === "name"
                ? "Buscar por nome ou caminho (ex: business, ADR-0050)..."
                : "Buscar trecho exato no índice FTS5 (ex: 'modelo de negócio')..."
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query && (
            <button
              className="absolute right-2.5 top-2 text-slate-400 hover:text-white"
              onClick={() => setQuery("")}
              title="Limpar busca"
            >
              <Icon name="x" className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Mode selector: By name vs By excerpt */}
        <div className="flex items-center rounded-md border border-line bg-ink p-0.5 text-xs">
          <button
            className={`rounded px-2.5 py-1 transition-colors ${
              searchMode === "name" ? "bg-brand/20 font-medium text-brand" : "text-slate-400 hover:text-white"
            }`}
            onClick={() => setSearchMode("name")}
            title="Substring determinística sobre títulos e caminhos, sem diferenciar maiúsculas ou acentos"
          >
            Por nome
          </button>
          <button
            className={`rounded px-2.5 py-1 transition-colors ${
              searchMode === "excerpt" ? "bg-brand/20 font-medium text-brand" : "text-slate-400 hover:text-white"
            }`}
            onClick={() => setSearchMode("excerpt")}
            title="Correspondência de frase exata usando o índice FTS5, com trechos destacados"
          >
            Por trecho
          </button>
        </div>

        {/* Folder filter dropdown */}
        <div className="flex items-center gap-1.5 text-xs">
          <span className="text-slate-400">Pasta:</span>
          <select
            className="rounded border border-line bg-ink px-2 py-1 text-xs text-slate-200"
            value={activeFolder}
            onChange={(e) => setActiveFolder(e.target.value)}
          >
            <option value="all">Todas as pastas</option>
            {folders.map((f) => (
              <option key={f.key} value={f.key}>
                {f.label} ({f.count})
              </option>
            ))}
          </select>
        </div>

        {onOpenChat && (
          <button
            className="btn-primary ml-auto flex items-center gap-1.5 px-3 py-1 text-xs whitespace-nowrap"
            title="Abrir chat com o Master sobre os documentos da empresa"
            onClick={() => onOpenChat()}
          >
            <Icon name="message" className="h-3.5 w-3.5" />
            Chat de Documentos
          </button>
        )}
      </div>

      {/* Main Body */}
      <div className="flex flex-1 min-h-0 gap-4 pt-3">
        {/* Left Sidebar: Folders / Documents or Search Results */}
        <div className="flex w-80 shrink-0 flex-col border-r border-line/60 pr-3">
          {searchResults !== null ? (
            /* Search Results View */
            <div className="flex flex-1 flex-col min-h-0">
              <div className="mb-2 flex items-center justify-between text-xs text-slate-400">
                <span>
                  {searching ? "Buscando…" : `${searchResults.length} resultado(s) encontrado(s)`}
                </span>
                <span className="chip bg-ink text-slate-400">{searchMode === "name" ? "nome" : "trecho FTS5"}</span>
              </div>
              <div className="scroll-thin flex-1 space-y-1.5 overflow-y-auto pr-1">
                {searchResults.length === 0 && !searching && (
                  <p className="p-3 text-center text-xs text-slate-500">Nenhum documento encontrado.</p>
                )}
                {searchResults.map((r) => {
                  const active = selectedDocId === r.id;
                  return (
                    <button
                      key={r.id}
                      className={`w-full rounded-md p-2 text-left transition-colors ${
                        active ? "bg-brand/15 border border-brand/40" : "bg-ink/50 hover:bg-line/60 border border-transparent"
                      }`}
                      onClick={() => setSelectedDocId(r.id)}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-xs font-medium text-slate-200">{r.title}</span>
                        <span className="chip shrink-0 text-[10px] bg-line/80 text-slate-300">
                          {FOLDER_LABELS[r.folder] || r.folder}
                        </span>
                      </div>
                      <div className="mt-1 line-clamp-2 text-[11px] text-slate-400" dangerouslySetInnerHTML={{ __html: r.snippet }} />
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            /* Normal Folders & Documents Navigation */
            <div className="flex flex-1 flex-col min-h-0">
              {/* Folder Selector Pills */}
              <div className="mb-2 flex flex-wrap gap-1">
                {folders.map((f) => {
                  const active = activeFolder === f.key;
                  return (
                    <button
                      key={f.key}
                      className={`rounded px-2 py-0.5 text-xs transition-colors ${
                        active ? "bg-brand text-ink font-semibold" : "bg-ink text-slate-400 hover:text-slate-200 hover:bg-line"
                      }`}
                      onClick={() => setActiveFolder(f.key)}
                    >
                      {f.label} <span className="opacity-70 text-[10px]">({f.count})</span>
                    </button>
                  );
                })}
              </div>

              {/* Document List */}
              <div className="mb-1 text-[11px] text-slate-500 uppercase tracking-wider font-semibold">
                Documentos ({docs.length})
              </div>
              <div className="scroll-thin flex-1 space-y-1 overflow-y-auto pr-1">
                {docs.length === 0 && (
                  <p className="p-3 text-center text-xs text-slate-500">Nenhum documento nesta pasta.</p>
                )}
                {docs.map((d) => {
                  const active = selectedDocId === d.id;
                  return (
                    <button
                      key={d.id}
                      className={`w-full rounded-md px-2.5 py-1.5 text-left transition-colors ${
                        active ? "bg-brand/15 text-brand font-medium border border-brand/30" : "text-slate-300 hover:bg-line/60 border border-transparent"
                      }`}
                      onClick={() => setSelectedDocId(d.id)}
                    >
                      <div className="truncate text-xs">{d.title}</div>
                      <div className="truncate text-[10px] text-slate-500">{d.id}</div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Right Area: Reader */}
        <div className="flex flex-1 flex-col min-h-0 overflow-hidden pl-1">
          {loadingDoc ? (
            <div className="flex h-full items-center justify-center text-sm text-slate-400">
              Carregando documento…
            </div>
          ) : currentDoc ? (
            <div className="flex flex-1 flex-col min-h-0">
              {/* Reader Header */}
              <div className="mb-3 flex items-center justify-between border-b border-line/60 pb-2">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="chip bg-brand/20 text-brand text-[10px] uppercase tracking-wider font-semibold">
                      {FOLDER_LABELS[currentDoc.folder] || currentDoc.folder}
                    </span>
                    <span className="font-mono text-[11px] text-slate-400 truncate">{currentDoc.id}</span>
                  </div>
                  <h2 className="mt-1 truncate text-base font-semibold text-slate-100">{currentDoc.title}</h2>
                </div>
                <div className="flex items-center gap-2 ml-2 shrink-0">
                  {onOpenChat && (
                    <button
                      className="btn-ghost px-2.5 py-1 text-xs"
                      title="Abrir chat com o Master sobre este documento"
                      onClick={() => onOpenChat(`Gostaria de tirar dúvidas sobre o documento ${currentDoc.title} (${currentDoc.id}): `)}
                    >
                      <Icon name="message" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />
                      Conversar com o Diretor
                    </button>
                  )}
                  {currentDoc.updated_at && (
                    <span className="text-[11px] text-slate-500 whitespace-nowrap">
                      Atualizado em {new Date(currentDoc.updated_at).toLocaleDateString("pt-BR")}
                    </span>
                  )}
                </div>
              </div>

              {currentDoc.direction && (
                <div className="mb-2 flex items-center gap-1 text-xs">
                  {(["read", "history", "edit"] as const).map((t) => (
                    <button key={t} className={`rounded px-2 py-0.5 ${tab === t ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"}`}
                      onClick={() => {
                        setTab(t);
                        if (t === "history" && versions === null) api.vaultHistory(slug, currentDoc.id).then(setVersions).catch(() => setVersions([]));
                        if (t === "edit") setDraftText(currentDoc.text);
                      }}>
                      {t === "read" ? "Ler" : t === "history" ? "Histórico" : "Editar"}
                    </button>
                  ))}
                  <span className="ml-auto text-[11px] text-slate-500">versão {currentDoc.version ?? 0}</span>
                </div>
              )}
              {proposeErr && <p className="mb-2 text-xs text-red-300">{proposeErr}</p>}

              {/* Reader Content */}
              {tab === "read" || !currentDoc.direction ? (
              <div className="scroll-thin flex-1 overflow-y-auto pr-3">
                <Markdown text={currentDoc.text} onLinkClick={handleLinkClick} />
              </div>
              ) : tab === "history" ? (
                <div className="scroll-thin flex-1 space-y-2 overflow-y-auto pr-3 text-xs">
                  {versions === null ? <p className="text-slate-500">Carregando…</p> : versions.length === 0 ? <p className="text-slate-500">Nenhuma versão gravada ainda.</p> : versions.map((v) => (
                    <div key={v.sha} className="rounded border border-line/60 p-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-slate-400">{v.sha}</span>
                        <span className="text-slate-500">{new Date(v.at).toLocaleString("pt-BR")}</span>
                        <span className="min-w-0 flex-1 truncate text-slate-300" title={v.message}>{v.message}</span>
                        <button className="text-slate-400 underline hover:text-slate-200" onClick={() => shown?.sha === v.sha ? setShown(null) : api.vaultVersion(slug, currentDoc.id, v.sha).then((r) => setShown({ sha: v.sha, diff: r.diff }))}>{shown?.sha === v.sha ? "fechar" : "ver a mudança"}</button>
                        {v !== versions[0] && <button className="rounded bg-slate-700 px-2 py-0.5 text-slate-100 hover:bg-slate-600" title="Gera uma edição com Aplicar, no chat de documentos; nada muda antes disso" onClick={() => propose({ sha: v.sha })}>Restaurar esta versão</button>}
                      </div>
                      {shown?.sha === v.sha && (
                        <pre className="scroll-thin mt-2 max-h-80 overflow-auto rounded bg-ink/60 p-2 font-mono text-[11px]">
                          {shown.diff.split("\n").map((l, i) => <div key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "text-emerald-300" : l.startsWith("-") && !l.startsWith("---") ? "text-red-300" : "text-slate-500"}>{l || " "}</div>)}
                        </pre>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="flex flex-1 flex-col gap-2 text-xs">
                  <textarea className="min-h-0 flex-1 resize-none rounded-md border border-line bg-ink p-2 font-mono text-[12px]" value={draftText} onChange={(e) => setDraftText(e.target.value)} />
                  <input className="rounded-md border border-line bg-ink p-1.5" placeholder="Motivo da mudança (vai para o histórico)" value={why} onChange={(e) => setWhy(e.target.value)} />
                  <div className="flex items-center gap-2">
                    <span className="text-slate-500">A mudança vira uma edição por seção para você conferir e aplicar no chat de documentos.</span>
                    <button className="btn-primary ml-auto" disabled={draftText === currentDoc.text} onClick={() => propose({ text: draftText })}>Revisar a edição</button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="flex h-full flex-col items-center justify-center text-center p-6 text-slate-500">
              <Icon name="bookOpen" className="h-10 w-10 mb-2 opacity-40 text-slate-400" />
              <p className="text-sm font-medium text-slate-400">Nenhum documento selecionado</p>
              <p className="text-xs mt-1 max-w-sm">
                Selecione um documento nas pastas à esquerda ou use a busca determinística por nome ou trecho.
              </p>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}
