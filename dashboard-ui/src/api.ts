import type { KeySeen, AASuggestion, PhoenixStatus, TrialStatus, AvailableDTO, DemotedGate, FactoryFinding, FactoryScan, ProductFinding } from "./types";
import type { Defect, LiveCall, Symptom, TraceDetail, TraceOutline, WonkaModel, WonkaOverview } from "./types";
import type { DesignOverview, DesignReference, EpicDetail, GrowthView, ImageSuggestion, PhaseDetail, PreviewView, ProductSettings, ProductView, PublishView, StoryDesign, VisionSuggestion } from "./types";
import type { WonkaActivity, WonkaDetails, ChatReply, SprintListItem, SprintReport, ConversationKind, FactoryRef, Message, ModelProposalDTO, Overview, ProbeResult, QuickStoryResult, Settings, SettingsPatch } from "./types";

/** The backend did not answer at all (terminal closed, server stopped, network down). */
export class BackendOfflineError extends Error {}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new BackendOfflineError("sem resposta do servidor");
  }
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return (await r.json()) as T;
}

export const api = {
  wonkaActivity: (slug: string) => req<WonkaActivity>(`/api/factories/${slug}/wonka/activity`),
  wonkaDetails: (slug: string, id: number) => req<WonkaDetails>(`/api/factories/${slug}/wonka/activity/${id}`),
  factories: () => req<{ active: string | null; factories: FactoryRef[]; dry_run: boolean }>("/api/factories"),
  activate: (slug: string) => req(`/api/factories/${slug}/activate`, { method: "POST" }),
  hub: () => req<{ projects_dir: string | null; suggested_projects_dir: string }>("/api/hub"),
  setProjectsDir: (projects_dir: string) =>
    req<{ projects_dir: string }>("/api/hub", { method: "PUT", body: JSON.stringify({ projects_dir }) }),
  addFactory: (body: { folder?: string; path?: string; name?: string; stack?: string; mission?: string; kind?: "personal" | "commercial"; keys?: Record<string, string>; secrets_scope?: "hub" | "factory"; models_from?: string; mode?: "greenfield" | "brownfield"; publish?: string }) =>
    req<{ slug: string; mode: string; report: string }>("/api/factories", { method: "POST", body: JSON.stringify(body) }),
  opening: (slug: string) => req<{ started: boolean }>(`/api/factories/${slug}/opening`, { method: "POST" }),
  storyTrace: (slug: string, id: string, known?: string | null) => req<TraceOutline>(`/api/factories/${slug}/stories/${id}/trace${known ? `?known=${encodeURIComponent(known)}` : ""}`),
  storyTraceSpan: (slug: string, id: string, span: string) => req<TraceDetail>(`/api/factories/${slug}/stories/${id}/trace/${span}`),
  settings: (slug: string) => req<Settings>(`/api/factories/${slug}/settings`),
  harnessSetup: (slug: string) =>
    req<{ folder: string; command: string; installed: boolean; binary: string; slash: string }>(`/api/factories/${slug}/harness/setup`, { method: "POST" }),
  updateSettings: (slug: string, patch: SettingsPatch) =>
    req<{ changes: string[]; settings: Settings }>(`/api/factories/${slug}/settings`, { method: "PUT", body: JSON.stringify(patch) }),
  /** Each key's last test or last call through it (Founder, 06/11). */
  keyStatus: (slug: string) => req<Record<string, KeySeen>>(`/api/factories/${slug}/settings/keys/status`),
  /** The same models patch on every factory of the hub, this one first (Founder, 06/11). */
  updateSettingsEverywhere: (slug: string, patch: SettingsPatch) =>
    req<{ applied: string[]; failed: Record<string, string>; settings: Settings }>(`/api/factories/${slug}/settings/all-factories`, { method: "PUT", body: JSON.stringify(patch) }),
  testProvider: (slug: string, name: string, model?: string) =>
    req<ProbeResult>(`/api/factories/${slug}/settings/providers/${encodeURIComponent(name)}/test`, { method: "POST", body: JSON.stringify({ model: model ?? null }) }),
  /** One minimal call on one cell of the matrix: does this model really answer on this provider? */
  testModel: (slug: string, provider: string, model: string) =>
    req<ProbeResult>(`/api/factories/${slug}/models/test`, { method: "POST", body: JSON.stringify({ provider, model }) }),
  /** Plan 9.1: each keyed provider's own model list (cached unless `refresh`). */
  modelsAvailable: (slug: string, refresh = false) =>
    req<AvailableDTO>(`/api/factories/${slug}/models/available${refresh ? "?refresh=true" : ""}`),
  modelsAA: (slug: string) => req<AASuggestion>(`/api/factories/${slug}/models/aa`),
  storyLive: (slug: string, id: string) => req<{ call: { text?: [string, string][]; since?: string } | null; tool: { tool?: string; output?: string } | null }>(`/api/factories/${slug}/stories/${id}/live`),
  phoenix: (slug: string) => req<PhoenixStatus>(`/api/factories/${slug}/phoenix`),
  startPhoenix: (slug: string) => req<PhoenixStatus>(`/api/factories/${slug}/phoenix/start`, { method: "POST" }),
  refreshModelsAA: (slug: string) => req<AASuggestion>(`/api/factories/${slug}/models/aa/refresh`, { method: "POST" }),
  modelsCatalog: (slug: string) => req<ModelProposalDTO>(`/api/factories/${slug}/models/catalog`),
  previewModelSync: (slug: string, body?: { tier1_ceiling?: number; tier2_floor?: number; force_refresh?: boolean }) =>
    req<ModelProposalDTO>(`/api/factories/${slug}/models/preview-sync`, { method: "POST", body: JSON.stringify(body || {}) }),
  applyModelSync: (slug: string, toInbox: boolean = false, tier1Ceiling?: number) =>
    req<{ applied: boolean; to_inbox: boolean; message?: string; message_id?: string; added?: string[]; removed?: string[]; settings?: Settings }>(
      `/api/factories/${slug}/models/apply-sync`,
      { method: "POST", body: JSON.stringify({ to_inbox: toInbox, tier1_ceiling: tier1Ceiling }) }
    ),
  overview: (slug: string) => req<Overview>(`/api/factories/${slug}/overview`),
  engine: (slug: string, action: "start" | "pause" | "stop") => req<{ engine: boolean; engine_state: string }>(`/api/factories/${slug}/engine/${action}`, { method: "POST" }),
  inbox: (slug: string, status = "pending") => req<Message[]>(`/api/factories/${slug}/inbox?status=${status}`),
  reply: (slug: string, id: string, body: { option_key?: string | null; text?: string | null; decisions?: Record<string, string>; answers?: Record<string, string> }) =>
    req<{ stage: string | null }>(`/api/factories/${slug}/inbox/${id}/reply`, { method: "POST", body: JSON.stringify(body) }),
  markRead: (slug: string, ids: string[]) =>
    req(`/api/factories/${slug}/inbox/read`, { method: "POST", body: JSON.stringify({ ids }) }),
  instruct: (slug: string, id: string, text: string) =>
    req<Message>(`/api/factories/${slug}/inbox/${id}/instruct`, { method: "POST", body: JSON.stringify({ text }) }),
  instructConfirm: (slug: string, id: string, proposal: string) =>
    req<{ message: Message; stage: string | null }>(`/api/factories/${slug}/inbox/${id}/instruct/confirm`, { method: "POST", body: JSON.stringify({ proposal }) }),
  instructDiscard: (slug: string, id: string) =>
    req<Message>(`/api/factories/${slug}/inbox/${id}/instruct/discard`, { method: "POST" }),
  review: (slug: string, id: string) =>
    req<{ started: boolean; engine: string }>(`/api/factories/${slug}/inbox/${id}/review`, { method: "POST" }),
  archive: (slug: string, id: string) => req(`/api/factories/${slug}/inbox/${id}/archive`, { method: "POST" }),
  meeting: (slug: string, goals: string) =>
    req<{ stories: { id: string; title: string }[]; clarifications: string[] }>(`/api/factories/${slug}/meeting`, { method: "POST", body: JSON.stringify({ goals }) }),
  conversationLive: (slug: string, id: string) => req<{ call: LiveCall | null; done: LiveCall[] }>(`/api/factories/${slug}/conversations/${id}/live`),
  conversationCost: (slug: string, id: string) => req<{ cost_usd: number; calls: number }>(`/api/factories/${slug}/conversations/${id}/cost`),
  conversation: (slug: string, id: string) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}`),
  openConversation: (slug: string, kind: ConversationKind, text: string, epicId = "") =>
    req<ChatReply>(`/api/factories/${slug}/conversations`, { method: "POST", body: JSON.stringify({ kind, text, epic_id: epicId }) }),
  /** ADR-0068: a brainstorm about one epic files its cards in it. */
  focusEpic: (slug: string, id: string, epicId: string) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/focus`, { method: "POST", body: JSON.stringify({ epic_id: epicId }) }),
  /** ADR-0071: before the first OK, the direction becomes a new epic, goes into an open one, or stays out. */
  epicChoice: (slug: string, id: string, body: { choice: "new" | "existing" | "none"; epic_id?: string; name?: string; goal?: string; metric?: string }) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/epic-choice`, { method: "POST", body: JSON.stringify(body) }),
  /** ADR-0068: the founder moves a card to an epic, outside any, or back to undecided. */
  setStoryEpic: (slug: string, id: string, epicId: string, fit = "") =>
    req<{ epic_id: string; epic_fit: string; epic_why: string }>(`/api/factories/${slug}/stories/${id}/epic`, { method: "PUT", body: JSON.stringify({ epic_id: epicId, fit }) }),
  say: (slug: string, id: string, text: string) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/messages`, { method: "POST", body: JSON.stringify({ text }) }),
  editDraft: (slug: string, id: string, ops: Record<string, unknown>[], split = false) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/draft`, { method: "POST", body: JSON.stringify({ ops, split }) }),
  /** A brainstorm (ADR-0020): ask a role for a preliminary opinion; approve the direction (1st OK); go back. */
  consult: (slug: string, id: string, role: string, question: string) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/consult`, { method: "POST", body: JSON.stringify({ role, question }) }),
  approve: (slug: string, id: string, force = false) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}/approve`, { method: "POST", body: JSON.stringify({ force }) }),
  reopen: (slug: string, id: string) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}/reopen`, { method: "POST" }),
  commit: (slug: string, id: string, body: { start_sprint?: boolean; plan_next?: boolean; goal?: string; run?: boolean; force?: boolean }) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/commit`, { method: "POST", body: JSON.stringify(body) }),
  /** With a sprint running: adjust it ("current") or pre-assemble the next ("next"), ADR-0018. */
  chooseMode: (slug: string, id: string, mode: "current" | "next") =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/mode`, { method: "POST", body: JSON.stringify({ mode }) }),
  /** The Product Owner's sprint proposal: "Começar Sprint" waits for one (ADR-0017). */
  propose: (slug: string, id: string) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}/propose`, { method: "POST" }),
  applyDocEdit: (slug: string, id: string, edit: string) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}/doc_edits/${edit}/apply`, { method: "POST" }),
  discardDocEdit: (slug: string, id: string, edit: string) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}/doc_edits/${edit}/discard`, { method: "POST" }),
  answerDocImpact: (slug: string, id: string, edit: string, pid: string, accept: boolean) =>
    req<ChatReply & { done?: string }>(`/api/factories/${slug}/conversations/${id}/doc_edits/${edit}/impact/${pid}`, { method: "POST", body: JSON.stringify({ accept }) }),
  vaultHistory: (slug: string, id: string) => req<{ sha: string; at: string; message: string }[]>(`/api/factories/${slug}/vault/history?id=${encodeURIComponent(id)}`),
  vaultVersion: (slug: string, id: string, sha: string) => req<{ sha: string; text: string; diff: string; previous: string }>(`/api/factories/${slug}/vault/version?id=${encodeURIComponent(id)}&sha=${sha}`),
  vaultPropose: (slug: string, body: { id: string; text?: string; sha?: string; why?: string }) =>
    req<ChatReply>(`/api/factories/${slug}/vault/propose`, { method: "POST", body: JSON.stringify(body) }),
  /** ADR-0062: call the Product Manager in for a new idea; end its part (send to the PO, or discard). */
  callPm: (slug: string, id: string, idea = "") =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/pm`, { method: "POST", body: JSON.stringify({ idea }) }),
  pmDecide: (slug: string, id: string, send: boolean) =>
    req<ChatReply>(`/api/factories/${slug}/conversations/${id}/pm/decide`, { method: "POST", body: JSON.stringify({ send }) }),
  detach: (slug: string, id: string) => req<{ ok: boolean }>(`/api/factories/${slug}/conversations/${id}/detach`, { method: "POST" }),
  discard: (slug: string, id: string) => req<ChatReply>(`/api/factories/${slug}/conversations/${id}/discard`, { method: "POST" }),
  story: (slug: string, id: string) => req<any>(`/api/factories/${slug}/stories/${id}`),
  /** The factory's self-diagnosis (8.3/8.4): findings live in the hub, for every factory. */
  factoryHealth: (status: "open" | "all" = "open") => req<{ findings: FactoryFinding[]; scans: FactoryScan[] }>(`/api/factory-health?status=${status}`),
  resolveFinding: (signature: string, commit: string) =>
    req<{ status: string }>(`/api/factory-health/${encodeURIComponent(signature)}/resolve`, { method: "POST", body: JSON.stringify({ commit }) }),
  defects: (which: "todo" | "done" | "all" = "todo") => req<{ defects: Defect[] }>(`/api/factory-health/defects?which=${which}`),
  symptoms: (which: "open" | "all" = "open") => req<{ symptoms: Symptom[]; scans: FactoryScan[] }>(`/api/factory-health/symptoms?which=${which}`),
  dismissFinding: (signature: string, why: string) =>
    req<{ status: string }>(`/api/factory-health/${encodeURIComponent(signature)}/dismiss`, { method: "POST", body: JSON.stringify({ why }) }),
  /** Wonka, one for every factory (ADR-0075): budget, spend, queue, models. */
  wonka: (factory?: string) => req<WonkaOverview>(`/api/wonka${factory ? `?factory=${encodeURIComponent(factory)}` : ""}`),
  setWonkaBudget: (usd: number, period: "weekly" | "monthly", factory?: string) =>
    req<WonkaOverview>(`/api/wonka/budget${factory ? `?factory=${encodeURIComponent(factory)}` : ""}`, { method: "PUT", body: JSON.stringify({ usd, period }) }),
  setWonkaModels: (models: WonkaModel[], factory?: string) =>
    req<WonkaOverview>(`/api/wonka/models${factory ? `?factory=${encodeURIComponent(factory)}` : ""}`, { method: "PUT", body: JSON.stringify({ models }) }),
  setWonkaHarness: (h: { enabled?: boolean; model?: string; effort?: string }, factory?: string) =>
    req<WonkaOverview>(`/api/wonka/harness${factory ? `?factory=${encodeURIComponent(factory)}` : ""}`, { method: "PUT", body: JSON.stringify(h) }),
  runWonkaQueue: () => req<{ started: boolean; waiting: number }>(`/api/wonka/run-waiting`, { method: "POST" }),
  reopenFinding: (signature: string) => req<{ status: string }>(`/api/factory-health/${encodeURIComponent(signature)}/reopen`, { method: "POST" }),
  scanFactory: (slug: string, sprint_id: string | null = null) =>
    req<{ found: number; new: string[]; back: string[]; confirmed: string[] }>(`/api/factories/${slug}/factory-health/scan`, { method: "POST", body: JSON.stringify({ sprint_id }) }),
  /** Checks demoted to a note (ADR-0061) and the founder's way to put one back (ADR-0064). */
  demotedGates: (slug: string) => req<DemotedGate[]>(`/api/factories/${slug}/gates/demoted`),
  restoreGate: (slug: string, gate: string, rule: string) =>
    req<{ restored: boolean }>(`/api/factories/${slug}/gates/${gate}/${rule}/restore`, { method: "POST" }),
  productFindings: (slug: string) => req<ProductFinding[]>(`/api/factories/${slug}/product-findings`),
  /** A quick story: the Product Owner files it or opens a review conversation (ADR-0017). */
  createStory: (slug: string, title: string, description: string) =>
    req<QuickStoryResult>(`/api/factories/${slug}/stories`, { method: "POST", body: JSON.stringify({ title, description }) }),
  unpin: (slug: string, id: string) => req(`/api/factories/${slug}/stories/${id}/unpin`, { method: "POST" }),
  withdraw: (slug: string, id: string) => req<{ id: string; stage: string }>(`/api/factories/${slug}/stories/${id}/withdraw`, { method: "POST" }),
  leaveWord: (slug: string, id: string, text: string) => req<{ id: string; waiting: boolean }>(`/api/factories/${slug}/stories/${id}/word`, { method: "POST", body: JSON.stringify({ text }) }),
  storyDiff: (slug: string, id: string) =>
    req<{ source: "branch" | "merged" | "none"; ref: string; stat: string; diff: string }>(`/api/factories/${slug}/stories/${id}/diff`),
  /** The founder's drag-and-drop order for the backlog; applied by the Product Owner. The
   *  dragged card stays pinned where it was dropped. */
  reorderBacklog: (slug: string, story_ids: string[], dragged: string | null) =>
    req<{ order: string[] }>(`/api/factories/${slug}/backlog/order`, { method: "POST", body: JSON.stringify({ story_ids, dragged }) }),
  agent: (slug: string, name: string) => req<any>(`/api/factories/${slug}/agents/${encodeURIComponent(name)}`),
  finance: (slug: string) => req<any>(`/api/factories/${slug}/finance`),
  sprints: (slug: string) => req<SprintListItem[]>(`/api/factories/${slug}/sprints`),
  /** The sprint's report (8.2): saved once it ended, measured as of now while it runs. */
  sprintReport: (slug: string, id: string) => req<SprintReport>(`/api/factories/${slug}/sprints/${id}/report`),
  report: (slug: string) => req<Message>(`/api/factories/${slug}/report`, { method: "POST" }),
  visionSuggest: (slug: string) => req<VisionSuggestion>(`/api/factories/${slug}/vision/suggest`),
  modelsTrial: (slug: string, cluster?: string) => req<TrialStatus>(`/api/factories/${slug}/models/trial${cluster ? `?cluster=${encodeURIComponent(cluster)}` : ""}`),
  setModelsTrial: (slug: string, body: { cluster?: string; start?: boolean; every?: number; budget_usd?: number }) =>
    req<TrialStatus>(`/api/factories/${slug}/models/trial`, { method: "PUT", body: JSON.stringify(body) }),
  stopModelsTrial: (slug: string, cluster?: string) => req<TrialStatus>(`/api/factories/${slug}/models/trial${cluster ? `?cluster=${encodeURIComponent(cluster)}` : ""}`, { method: "DELETE" }),
  imageSuggest: (slug: string, refresh = false) => req<ImageSuggestion>(`/api/factories/${slug}/images/suggest${refresh ? "?refresh=true" : "?cached=true"}`),
  growth: (slug: string) => req<GrowthView>(`/api/factories/${slug}/growth`),
  publish: (slug: string) => req<PublishView>(`/api/factories/${slug}/publish`),
  preview: (slug: string) => req<PreviewView>(`/api/factories/${slug}/preview`),
  /** Starts (or renews) the test server of `main` or a story waiting for the founder (ADR-0047). */
  previewStart: (slug: string, target: string) => req<{ url: string; until: string; stories?: string[]; left_out?: string[] }>(`/api/factories/${slug}/preview/${encodeURIComponent(target)}`, { method: "POST" }),
  previewStop: (slug: string, target: string) => req<{ stopped: boolean }>(`/api/factories/${slug}/preview/${encodeURIComponent(target)}`, { method: "DELETE" }),
  /** The value never comes back: it goes to the secrets file (or the config, for a name). */
  publishValue: (slug: string, step: string, value: string) =>
    req<{ saved: boolean }>(`/api/factories/${slug}/publish/steps/${encodeURIComponent(step)}/value`, { method: "POST", body: JSON.stringify({ value }) }),
  publishVerify: (slug: string, step: string) =>
    req<{ ok: boolean; missing: string }>(`/api/factories/${slug}/publish/steps/${encodeURIComponent(step)}/verify`, { method: "POST" }),
  growthPiece: (slug: string, body: { kind: string; brief: string; networks?: string[] }) => req<{ id: string }>(`/api/factories/${slug}/growth/pieces`, { method: "POST", body: JSON.stringify(body) }),
  growthLanding: (slug: string) => req<{ story_id: string | null; refused: boolean }>(`/api/factories/${slug}/growth/landing`, { method: "POST" }),
  product: (slug: string) => req<ProductView>(`/api/factories/${slug}/product`),
  epic: (slug: string, id: string) => req<EpicDetail>(`/api/factories/${slug}/product/epics/${id}`),
  phase: (slug: string, key: string) => req<PhaseDetail>(`/api/factories/${slug}/product/phases/${key}`),
  setPhase: (slug: string, key: string, body: { goal?: string; exit_criterion?: string; facts?: string; measure?: string; metric?: string; target?: number | string; unit?: string; deadline?: string; budget_usd?: number }) =>
    req<ProductView>(`/api/factories/${slug}/product/phases/${key}`, { method: "PUT", body: JSON.stringify(body) }),
  /** ADR-0069: the phase metric's value today; the gate's pivot and end. */
  addReading: (slug: string, value: number, note: string) => req<ProductView>(`/api/factories/${slug}/product/readings`, { method: "POST", body: JSON.stringify({ value, note }) }),
  pivot: (slug: string, note: string) => req<ProductView>(`/api/factories/${slug}/product/pivot`, { method: "POST", body: JSON.stringify({ note }) }),
  endProduct: (slug: string, note: string) => req<ProductView>(`/api/factories/${slug}/product/end`, { method: "POST", body: JSON.stringify({ note }) }),
  startPhase: (slug: string, key: string) => req<ProductView>(`/api/factories/${slug}/product/phases/${key}/start`, { method: "POST" }),
  newEpic: (slug: string, body: { name: string; goal: string; metric: string; hypothesis: string; done_when: string }) =>
    req<ProductView & { created: string }>(`/api/factories/${slug}/product/epics`, { method: "POST", body: JSON.stringify(body) }),
  proposeEpics: (slug: string) => req<{ proposed: number; message_id: string | null }>(`/api/factories/${slug}/product/epics/propose`, { method: "POST" }),
  setEpic: (slug: string, id: string, status: string) => req<ProductView>(`/api/factories/${slug}/product/epics/${id}`, { method: "PUT", body: JSON.stringify({ status }) }),
  /** ADR-0067: the founder's edits of an epic (bet, done-when, reach, budget, objective). */
  editEpic: (slug: string, id: string, body: Record<string, string | number>) => req<ProductView>(`/api/factories/${slug}/product/epics/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  orderEpics: (slug: string, ids: string[]) => req<ProductView>(`/api/factories/${slug}/product/epics`, { method: "PUT", body: JSON.stringify({ ids }) }),
  reviewPortfolio: (slug: string) => req<{ scored: { id: string; score: number }[]; stalled: string[]; message_id: string | null }>(`/api/factories/${slug}/product/portfolio`, { method: "POST" }),
  addObjective: (slug: string, title: string, key_results: string) => req<ProductView>(`/api/factories/${slug}/product/objectives`, { method: "POST", body: JSON.stringify({ title, key_results }) }),
  editObjective: (slug: string, id: string, body: { title?: string; key_results?: string; status?: string }) => req<ProductView>(`/api/factories/${slug}/product/objectives/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  productSettings: (slug: string, body: Partial<ProductSettings>) => req<ProductView>(`/api/factories/${slug}/product/settings`, { method: "PUT", body: JSON.stringify(body) }),
  reviewPhase: (slug: string) => req<{ exit_met: string; evidence: string; missing: string[]; asked: boolean }>(`/api/factories/${slug}/product/review`, { method: "POST" }),
  discover: (slug: string, conv: string) => req<{ conversation: unknown; turn?: unknown }>(`/api/factories/${slug}/conversations/${conv}/discover`, { method: "POST" }),
  design: (slug: string) => req<DesignOverview>(`/api/factories/${slug}/design`),
  storyDesign: (slug: string, id: string) => req<StoryDesign>(`/api/factories/${slug}/stories/${id}/design`),
  addReference: async (slug: string, fields: { kind: string; title?: string; note?: string; url?: string; story_id?: string; file?: File | null }) => {
    const fd = new FormData();
    for (const [k, v] of Object.entries(fields)) if (v && k !== "file") fd.append(k, String(v));
    if (fields.file) fd.append("file", fields.file);
    const r = await fetch(`/api/factories/${slug}/design/references`, { method: "POST", body: fd });
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
    return (await r.json()) as { reference: DesignReference; note: string };
  },
  removeReference: (slug: string, id: string) => req(`/api/factories/${slug}/design/references/${id}`, { method: "DELETE" }),
  transcribe: async (slug: string, blob: Blob) => {
    const fd = new FormData();
    fd.append("audio", blob, "meeting.webm");
    const r = await fetch(`/api/factories/${slug}/transcribe`, { method: "POST", body: fd });
    if (!r.ok) throw new Error(await r.text());
    return (await r.json()) as { text: string };
  },
};
