# ADR-0080: direction documents change in the conversation; deliverables stay cards

Date: 2026-11-02 · Status: accepted · Amends ADR-0050 §5, ADR-0052

## Context

In tamagotchi's brainstorm C-107 (31/10) the founder decided, in one sentence, that the product
would not go to the Play Store but be a free website. Making the documents agree took three `docs`
cards (SD-004/005/006), two sprints, five deliveries of one of them and six factory fixes on the
way, and the whole time every agent kept reading the old `business.md`. Every document was treated
the same: the documents chat could only propose cards, and the card went down the documentation
route. That fits a contract (a deliverable), not "the business model now says the domain is free".
The full reasoning is in `docs/PLANO-2026-10.md`, section "Documentos do produto".

## Decision

1. **Two kinds of document.** *Direction* documents (A) are what the factory knows about the
   product: the company documents in `.loompa/company/`, the constitution and the product
   decisions in `.loompa/decisions/produto/`. *Deliverable* documents (B) leave the factory
   (terms, contracts, pages, ads, guides). Boundary: what leaves the factory is B; what only the
   factory reads is A (`product_docs.direction_target`, `is_direction_path`).
2. **A changes in the conversation, on confirmation.** Any conversation's host (PO in the meeting,
   PM in the brainstorm, Master in the documents chat) may answer with a `doc_edit` op: a document
   and its sections, each with the whole new text. Code reads the current text of each section from
   the file as `before`; the founder sees the change (old struck through, new highlighted) and
   chooses Aplicar, Ajustar or Descartar. Nothing is written before Aplicar, and an applied edit
   holds at once, without waiting for the meeting's OK.
3. **A section is its heading and its own text**, up to the next heading of any level: an edit
   never carries the whole document, the other sections stay word for word, and a section whose
   text changed since the proposal refuses the edit.
4. **Aplicar, in code** (`doc_edits.apply`): the file, one version line on top
   (`_Versão N · dd/mm/aaaa · C-NNN_`), a product decision record `PD-NNN` when the edit names a
   decision, one commit by the Deployer (`record_doc_edit`, ADR-0008), the memory index and a
   `doc.edited` event.
5. **The impact check** (`doc_edits.impact`): code lists what mentions the words the change took
   out (open cards, open epics, other direction documents, documents under `.loompa/docs/`), never
   finished specs, lessons or reports; then one routine-tier call (`product_owner.doc_impact`)
   proposes what else changes: retire a card, note a card, edit another direction document, or a
   `docs` card for a deliverable. Only targets code listed are kept; each proposal has its own
   Aplicar, carried out by the role that owns it.
6. **History stays out of the text.** The document holds its current state and one version line;
   every version is a commit, the why is a `PD-NNN` (status "substituída por PD-NNN" when reversed).
   The vault shows a direction document's versions from git, the change of each, "Restaurar esta
   versão" and "Editar", both as a proposed `doc_edit` in a documents chat, never a hidden revert.
7. **A story in progress is told.** Before each stage the engine compares the direction documents'
   versions with the ones the story last read; a change gives the story one note (read by every
   later role) that it changed and that the reviewer judges against what the story was asked.
8. **`docs` cards are for B only.** The Product Owner's triage refuses a `docs` card that targets
   a direction document (`direction_doc`), and the documents chat files no card for one.
9. **Measured** in the sprint report: edits proposed and applied, decisions, impact proposals,
   `docs` cards avoided.

## Consequences

- A decision taken in a conversation is true for every agent as soon as the founder applies it.
- The founder confirms every change; a mistaken one is restored from the vault in two clicks.
- Prompts gained one op (`DOC_EDIT_OP`, in English, in every conversation contract) and one routine
  prompt; the host sees each direction document's headings and version, and the whole text of
  the one the founder names.
- Out of scope: writing deliverables in the conversation, rewriting dated records, real-time
  co-editing or line comments in the vault.
