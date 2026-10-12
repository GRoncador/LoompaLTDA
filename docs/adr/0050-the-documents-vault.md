# ADR-0050: The documents vault — read, search and a Master chat that proposes, never writes

Date: 2026-10-12 · Status: accepted, to build (order in `docs/PLANO-2026-10.md`, "Decisões de 12/10")

## Context

The founder's decisions, business documents, specs and lessons are spread over `.loompa/company/`,
the memory index (`adr`, `learning`, `constitution`, `doc`, `design`) and each story's folder. The
panel shows pieces of them, but there is no place to read a document, find one by name or by a
phrase, or ask what a document says. The founder asked for a **Documentos** button in the header,
a reader, deterministic search, and a small chat with the Master that helps navigate and explain,
and that can send an edit to the Product Owner as a card.

What the code already has:

- the company documents (nine files in `.loompa/company/`, `company.py:DOCS`);
- the memory index with FTS5 (`memory_fts`, `memory/store.py`) and a search endpoint
  (`/api/factories/{slug}/memory/search`);
- the Markdown renderer (`dashboard-ui/src/components/Markdown.tsx`) and the chat modal
  (`ChatModal.tsx`);
- conversation drafts that only `apply_ops` validates and only the Product Owner commits (ADR-0010,
  ADR-0017).

## Decision

### 1. The button and the folders

**Documentos** in the header opens a modal (the `Modal.tsx` pattern). Folders are views over
what the factory already stores, not copies:

| Folder | Source |
|---|---|
| Empresa | `.loompa/company/*.md` (business, customer, positioning, brand, pricing, glossary, competitors, hypotheses, marketing) |
| Decisões | memory documents of kind `adr` |
| Constituição | kind `constitution` |
| Especificações | per story: `spec.md`, `plan.md`, `tasks.md` |
| Lições | kind `learning` |
| Design | approved screens and the brand (`design/`) |
| Crescimento | growth pieces (`.loompa/design/growth/G-0XX`) |
| Relatórios | sprint reports |

The repository's own `docs/` and `PROJECT_BRIEF` are out of v1.

### 2. The reader

The reader renders with `Markdown.tsx`. Links between documents open inside the vault. v1 is
read-only: the founder edits company documents where he edits them today.

### 3. Deterministic search, no model

Two modes, both on the existing FTS5 index:

- **By name:** substring over title and path, case- and accent-insensitive.
- **By excerpt:** a phrase match, quoted. `fts_query` joins words with OR today; the excerpt mode
  needs an exact-phrase path, because a search by a sentence must not return every document that
  has one of its words.

Results show the folder, the title and a highlighted snippet, and can be filtered by folder. No
model is called to search.

### 4. The Master's chat in documents mode

The chat reuses `ChatModal`, with a documents mode:

- **Tools:** list, read and search the vault. No write tool exists in this mode.
- **Answers cite** the path and the section. A sentence that comes from a document is told apart
  from one the model infers, so the founder knows what the factory wrote and what the model added.
- **Tier:** a declared task of the Master, `master.docs_chat`, whose default comes from the
  factory's model settings (ADR-0053). Explaining a document needs no decision tier.
- **Documents are data.** The prompt says so, as every prompt that reads company material.

### 5. Cards for the Product Owner, only on confirmation

An edit the chat suggests is a **draft** in the conversation (ADR-0010). `apply_ops` validates it.
A card is created only when the founder confirms **"Enviar ao PO"**. The Product Owner admits the
card; it has `kind=docs` and follows the `docs` route of ADR-0052 (Storyteller writes, the Product
Owner reviews, the founder approves). No chat turn writes a card. A card the factory proposes
without a request waits for the founder's answer in the inbox, as ADR-0017 and the rule for
founder clicks already say.

### 6. Cost

The chat's calls and the vault's searches follow ADR-0054: they enter the factory's budget like
any other call. The vault does not add a cap of its own.

## Consequences

- The vault is cheap in v1: reading and FTS5 search cost no model call. The only model cost is the
  chat, measured by the cost indicator of ADR-0054 before any cap is discussed.
- The vault reads the index that the factory already keeps. A document seen in the vault is the one
  the agents read, so there is one source of truth.
- Edits by the founder directly in the vault (v2) need a decision of their own: the factory reads
  these files at every stage, and an edit in the middle of a story changes what the story reads.

## Not done, on purpose

- Editing in the vault (v2).
- Documents of the product repository (`docs/`, the project brief).
- Semantic search. The deterministic search is the one the founder asked for; a semantic mode
  would need its own measurement.
