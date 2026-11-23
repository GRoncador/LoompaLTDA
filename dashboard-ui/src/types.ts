export type AgentState = "IDLE" | "WORKING" | "TESTING" | "BLOCKED";

export interface Agent {
  name: string;
  role: string;
  state: AgentState;
  story_id: string | null;
  model: string;
  detail: string;
  tasks?: { story_id: string; stage: string }[]; // the stories it is at work on now: a gear each in the office
  calling?: boolean; // its model is being called now (a story's step, a meeting's turn): at work in the office
  cost_usd: number;
  updated_at: string;
}

/** finance/split.py (ADR-0088): one flat plan's part of a cost */
export interface PlanShare {
  key: string; provider: string; label: string; calls: number;
  quota_fraction: number; allowance_usd: number; pool_usd: number; price_usd: number;
  plan_cost_usd: number; list_cost_usd: number; extra_usd: number;
}
/** a cost by how it was paid: per call through an API, and each plan's share of its month */
export interface CostSplit { api_usd: number; api_calls: number; paid_usd: number; plan_cost_usd: number; list_cost_usd: number; plans: PlanShare[] }

export interface StoryCard {
  cost_split?: CostSplit | null;
  cost_counted_usd?: number; // what the cost limit compares: paid plus plan shares (ADR-0088)
  /** every way it went back (rework and the loops that are not), and the time a model or a tool ran */
  loops?: StoryLoops | null;
  busy_ms?: number | null;
  cost_capped?: boolean; // it passed its cost limit once (stays true after more budget)
  /** finance/story_cap.py: what stories like it cost, and where it pauses for the founder */
  cost_typical?: number; cost_limit?: number; cost_review_usd?: number; cost_basis?: { stories: number; basis: string };
  /** the same for the time it ran (ms): what similar stories take, and past which they are dearer */
  time_typical?: number; time_limit?: number; time_basis?: { stories: number; basis: string };
  id: string;
  title: string;
  epic: string;
  epic_id?: string; // the product epic (plan 16.5)
  epic_fit?: "" | "epic" | "outside" | "new"; // ADR-0068: where the card stands toward the epics
  epic_why?: string;
  stage: string;
  column: string;
  archived?: boolean; // finished before the sprint that started last: Concluído hides it unless asked
  priority: number;
  priority_pinned: boolean; // the founder dragged it there: the Product Owner's ranking leaves it
  origin: string;
  cost_usd: number;
  blocked_reason: string | null;
  blocked_message_id: string | null;
  current_tier: string;
  kind: string;
  complexity: string;
  markers?: string[];
  phase: string;
  route: string[];
  qa_verdict: string | null;
  attempts: { tier2: number; tier1: number };
  qa_findings?: { prefix: string; severity: string }[]; // só a forma do achado (11.2)
  tasks_done: number;
  tasks_total: number;
  branch: string;
  pr_url: string | null;
  updated_at: string;
  activity?: StoryActivity | null;
  sprint_id?: string | null; // the sprint it is in, else the last one it went through (10.8)
  depends_on?: string[]; // cards it needs delivered first (ADR-0021)
  // o portão das dependências (ADR-0021 e 11.5): `unmerged` são as que ela já pode usar, porque
  // estão construídas e aprovadas, faltando só o seu aceite; `ready` marca a que está pronta
  /** how it ended without a delivery, and the cards that carry its work on */
  outcome?: { kind: string; ids: string[]; reason: string } | null;
  merge_queue?: { position: number; total: number } | null; // approved, waiting for its merge (ADR-0029)
  waiting?: { gate: string; pending: string[]; founder: string[]; gone: string[]; chain: string[]; unmerged?: string[]; ready?: boolean; label: string } | null;
}

/** What a story at work is doing now (server snapshot, then advanced by live events). */
export interface StoryLoops {
  rework: number;
  kinds: { key: string; label: string; count: number; rework: boolean }[];
  events?: { at: string; kind: string; text: string }[];
}

export interface StoryActivity {
  last_event: string;
  last_agent: string;
  last_at: string;
  stalled: boolean;
  // the harness job waits with nothing thinking: in the queue, or for the plan's quota (ADR-0096)
  harness_wait?: "queue" | "limit" | null;
  harness?: boolean; // the factory runs in the harness mode: only a call in flight is work
  task?: number | null;
  task_text?: string | null;
  origin?: string | null;
  calls?: number | null;
  last_tool?: string | null;
  last_target?: string | null;
  detail?: string | null; // what the Loompa says it is doing, in its own words
  model?: string | null; // the model the last call on this story used
  model_agent?: string | null; // whose call that was: a model is shown only on its own Loompa
  tier?: string | null; // and its tier: a COMPLEX task runs on tier 1 in a tier-2 story
  thinking?: number | null; // tokens the call in flight has written so far (live, every ~2 s)
  live?: boolean; // a model call is in flight right now (`llm.live`, never stored)
  call_since?: string | null; // when that call began
  effort?: string | null; // the reasoning effort of the last or current call ("" = default)
  rounds?: number | null; // model calls in the current pass of the task, or in the step running now
  pass_label?: string | null; // that pass: "main", "self_check", "fix", "consolidate"...
  pass_no?: number; // which try of the task: 1, then each unfinished end or continuation
  live_mode?: string | null; // what the call in flight writes now: "thinking" | "answering" | "tool"
  live_tool?: string | null; // the tool whose arguments it is writing
  live_path?: string | null; // and the file that tool will touch
  live_tail?: string | null; // the last characters of that stream (backstage only)
  live_text?: [string, string][] | null; // everything the call in flight wrote, as (kind, text) pieces
  tool_running?: { tool: string; path?: string; query?: string; since: string; output?: string } | null; // a tool executing now, and its terminal output so far
  stage?: string | null; // the stage the clock below counts in
  stage_since?: string | null; // when the story entered that stage (a retry in it keeps the clock)
  task_since?: string | null; // when the task in progress began
}

export interface Column { key: string; label: string; stories: StoryCard[] }

export interface Option { key: string; label: string; description: string; recommended: boolean }

export interface Decision { id: string; title: string; context: string; options: Option[]; chosen: string | null }

export interface SprintSummary {
  id: string;
  status: "open" | "running" | "closed" | "cancelled";
  goal: string;
  story_ids: string[];
  progress: { total: number; done: number; cancelled: number; waiting: number };
}

export interface Instruction {
  // running: a confirm in flight; applied: done, and the note still waits for one of its options
  status: "reading" | "running" | "proposed" | "asked" | "failed" | "discarded" | "done" | "applied";
  started?: number; // epoch seconds of a reading or a confirm in flight (5 min: it died)
  proposal?: string;
  text?: string;
  readings?: number;
  understood?: string;
  question?: string;
  lines?: string[]; // what will happen, written by the factory from the checked actions
  dropped?: string[]; // what will not happen there, and why
  warn?: string;
  error?: string;
  done?: string[];
  literal?: string;
}

export interface Message {
  id: string;
  read_at?: string | null;
  shared?: boolean; // a note about Loompa itself, in every factory's inbox (ADR-0075)
  factory: string;
  story_id: string | null;
  kind: "decision" | "blocked" | "delivery" | "info" | "finance" | "kaizen";
  status: "pending" | "answered" | "withdrawn" | "archived";
  sender: string;
  title: string;
  context: string;
  impact: string;
  options: Option[];
  decisions: Decision[];
  allow_free_text: boolean;
  created_at: string;
  answer?: { option_key: string | null; text: string | null; answers?: Record<string, string>; answered_at: string } | null;
  sprint_id?: string | null; // a note about a sprint opens its report (8.2)
  conversation_id?: string | null; // a note about a meeting reopens it
  settings_tab?: SettingsTab | null; // a note about settings opens that tab
  images?: string[]; // screenshots of the page with a delivery (ADR-0030)
  questions?: Question[]; // answered together (plan 15.4)
  /** the founder's own instruction (ADR-0073): read by the Master, confirmed before it runs */
  instruction?: Instruction | null;
  screens?: DesignScreen[]; // a design approval (ADR-0039): paths under .loompa/design/
  guide?: Guide | null; // a guided founder step (ADR-0044 §4)
}

/** A step only the founder can do: links, a field whose value goes straight to the secrets file,
 * and a check in code ("pronto, verificar"). */
export interface Guide {
  step: string; links: { label: string; url: string }[]; field: string; kind: "text" | "json";
  manual: boolean; missing: string;
}

export interface PublishRelease {
  env: "staging" | "production"; id: string; url: string; sha: string; at: string;
  status: "staged" | "live" | "superseded" | "rolled_back";
  check?: { ok: boolean; problems: string[]; at: string; shots: string[] };
  accepted?: { at: string; by: string };
}

/** The Testar menu (ADR-0047): localhost from the main checkout, staging, deliveries waiting. */
export interface PreviewView {
  /** what the main version declares in loompa.run.yaml (ADR-0048) */
  interface: "web" | "none" | "missing";
  local: { running: boolean; url: string; until: string; reason: string };
  staging: { url: string; active: boolean };
  stories: { id: string; title: string; running: boolean; url: string; until: string }[];
  /** every delivery waiting, merged on the main version in a throw-away copy */
  together: { available: boolean; running: boolean; url: string; until: string; stories: string[]; left_out: string[]; stale: boolean };
}

export interface PublishView {
  platform: "local" | "undecided" | "firebase" | "cloudflare"; label: string;
  choices: Record<string, { label: string; about: string }>;
  story_id: string;
  steps: { key: string; owner: "factory" | "founder"; title: string; ok: boolean | null; missing: string }[];
  releases: PublishRelease[]; staging: PublishRelease | null; production: PublishRelease | null;
  staging_due: boolean; last_upkeep: string;
  register: { signature: string; source: string; title: string; severity: string; count: number; first_seen: string; last_seen: string; story_id: string; status: string }[];
  costs: HostingCosts; budget_usd_month: number;
  learned: boolean; // the platform is a learned recipe (ADR-0046)
  recipes: { name: string; label: string; valid: boolean; approved: boolean; proven: boolean; in_use: boolean }[];
  adoptions: { id: string; technology: string; area: string; status: "studying" | "deciding" | "adopting" | "rejected" | "dropped"; viability_story: string; chain: string[]; adr?: string }[];
}

export interface HostingCosts {
  known?: boolean; usd?: number; projected?: number | null; budget?: number; reason?: string;
  lines?: [string, number][]; month?: string; at?: string; provider_alert?: boolean | null; platform?: string;
}

export interface OriginStory {
  story_id: string;
  title: string;
  cost_usd: number;
  calls: number;
}

export interface OriginRow {
  key: string;
  label: string;
  cost_usd: number;
  share: number;
  calls: number;
  trend: string;
  unmetered_calls?: number;
  stories?: OriginStory[];
}

export interface Question { id: string; text: string; why: string; options: Option[] }

/** One state of one screen: its static page and its pictures, as paths under `.loompa/design/`. */
export interface DesignScreen {
  title: string; screen?: string; state: string; alt?: string; route?: string;
  html?: string; desktop?: string; mobile?: string;
}

export interface DesignReference {
  id: string; kind: "image" | "link" | "figma" | "text"; title: string; note: string; url: string;
  story_id: string | null; file: string; created_at: string;
}

export interface DesignRound { round: number; assumptions: string[]; problems: string[]; screens: DesignScreen[] }

export interface DesignOverview {
  base: { tokens: Record<string, unknown>; board: string; desktop?: string; mobile?: string } | null;
  references: DesignReference[];
  pending: { message: Message; story_id: string; title: string; reason: string }[];
  stories: string[];
  gate: string;
  sees: boolean;
}

export interface StoryDesign {
  story_id: string;
  rounds: DesignRound[];
  approved: { round: number; alternative: string; screens: DesignScreen[] } | null;
  references: DesignReference[];
}

export type ConversationKind = "meeting" | "brainstorm" | "review" | "docs";

export interface DraftItem {
  key: string; title: string; description: string; epic: string; priority: number;
  in_sprint: boolean; story_id: string | null; origin: string; note: string; unpin?: boolean;
  stage?: string; restart?: boolean; restart_reason?: string; // a card of the running sprint
  kind?: string; ideas?: string[]; amend?: string; // a brainstorm's split (ADR-0020)
  depends_on?: string[]; // keys of the cards it needs delivered first (ADR-0021)
  epic_id?: string; epic_fit?: string; epic_why?: string; new_epic?: string; // ADR-0068
  parent?: string; // a Sprint Meeting's unfolding: the backlog card it is a prerequisite of (ADR-0062)
}

/** The Product Manager called into a Sprint Meeting for a new idea (ADR-0062). */
export interface PmTalk {
  idea: string; ideas: DraftItem[]; status: "open" | "discarded" | "sent";
  recommend: "" | "send" | "discard"; filed: string[]; held: string[]; at_turn: number;
}

/** A role's preliminary opinion in a brainstorm (ADR-0020). */
export interface Opinion {
  key: string; role: string; name: string; question: string; summary: string;
  attention: string[]; cost: string; benefit: string; counterpoints: string[]; sources: string[];
  asked_by: "master" | "founder"; failed: boolean; dismissed: boolean; at: string;
}

export interface Consultant { role: string; label: string }

/** What a Sprint Meeting is about (ADR-0018); null until the founder chooses, with a sprint running. */
export type MeetingMode = "current" | "next";

export interface SprintContext {
  running: (SprintSummary & { story_ids: string[] }) | null;
  planned: { id: string; goal: string; story_ids: string[] } | null;
}

/** The Product Owner's reading of a request before it becomes a card (ADR-0017). */
export interface Triage {
  admit: boolean;
  reason_code: "" | "duplicate" | "contradicts" | "vague" | "too_big" | "direction_doc" | "other";
  reason: string;
  duplicate_of: string;
  title: string;
  description: string;
  kind: string;
  epic: string;
  after: string | null;
  reviewed: boolean;
}

export interface Proposal { keys: string[]; reviewed: boolean; at: string }

export type QuickStoryResult =
  | { status: "created"; id: string; story: StoryCard | null; triage: Triage | null }
  | { status: "refused"; id: null; triage: Triage | null; conversation: Conversation | null };

export interface Turn { who: "founder" | "agent"; name: string; text: string; changes: string[]; at: string }

export interface GroomProposal {
  ref: string; action: "retire" | "merge" | "split" | "link"; reason: string; into: string; epic_id?: string; fit?: string;
  parts: { title: string; description: string }[]; founder: boolean; held: string;
  accepted: boolean | null;
}

export interface CommitResult { created: string[]; existing: string[]; held: { key: string; title: string; reason: string }[]; skipped: string[]; sprint_id: string | null; joined?: string[]; withdrawn?: string[]; restarted?: string[]; amended?: string[] }

export interface Conversation {
  id: string;
  kind: ConversationKind;
  status: "open" | "committed" | "discarded";
  mode: MeetingMode | null;
  title: string;
  turns: Turn[];
  draft: {
    goal: string; items: DraftItem[]; proposal?: Proposal | null; review?: Triage | null;
    sprint_id?: string; members?: string[]; cancel_sprint?: boolean; cancel_reason?: string;
    // a brainstorm (ADR-0020): the first OK approves the direction, the second files the split
    direction?: string; ready?: boolean; consults?: Opinion[];
    approved?: { direction: string; ideas: string[]; reviewed: boolean; at: string } | null;
    split?: DraftItem[] | null;
    focus_epic?: string; // ADR-0068: a brainstorm about one epic
    epic_choice?: "" | "new" | "existing" | "none"; // ADR-0071: the founder's answer before the first OK
    epics?: EpicIdea[]; // ADR-0072: epics the brainstorm creates (on save, ADR-0079)
    /** ADR-0079: open epics the brainstorm changes on save: id -> fields, or {status: "dropped"} */
    epic_edits?: Record<string, Record<string, string>>;
    /** ADR-0079: what the host or the Product Owner asked and is still unanswered */
    questions?: string[];
    /** ADR-0089: the questions that came with answers to click */
    choices?: Choice[];
    /** backlog cards that leave (cancelled) when the meeting is saved: id -> reason */
    retire?: Record<string, string>;
    /** ADR-0038: the Product Owner's grooming of the waiting backlog */
    grooming?: GroomProposal[];
    /** plan 10.10: the opening brainstorm of a greenfield factory with no code */
    kickoff?: Kickoff | null;
    /** ADR-0062: a new idea the Product Owner offers to the PM, and the PM's part once called */
    pm_offer?: string;
    pm?: PmTalk | null;
    /** ADR-0080: direction documents the conversation changes on the founder's Aplicar */
    doc_edits?: DocEdit[];
  };
  limits: string[];
  result: Partial<CommitResult>;
  /** ADR-0079: a brainstorm — what saving it writes, read from the draft by the server */
  preview?: string[];
}

export interface ConversationSummary { id: string; kind: ConversationKind; mode?: MeetingMode | null; status: string; title: string; turns: number; cards: number; in_sprint: number; updated_at: string }

/** ADR-0080: a proposed change to a direction document, section by section (before from the file). */
export interface DocEdit {
  id: string; doc: string; why: string; decision: string;
  sections: { heading: string; before: string; after: string }[];
  status: "pending" | "applied" | "discarded" | "stale"; version: number; commit: string; decision_id: string; error: string;
  impact: { id: string; action: "retire" | "note" | "doc_edit" | "docs_card"; target: string; why: string; text: string; heading: string; status: string; story_id?: string }[];
}

export interface ChatReply {
  conversation: Conversation;
  sprints?: SprintContext;
  proposing?: boolean; // a Product Owner proposal is still running (a reopened meeting waits)
  turn?: { reply: string; changes: string[]; ignored: string[]; questions: string[]; failed: boolean } | null;
  report?: { changes: string[]; ignored: string[] };
  result?: CommitResult;
  consultants?: Consultant[]; // a brainstorm: who the founder can ask for an opinion
}

/** A finished sprint's close still running: the step it is on (02/11). */
export interface SprintClosing { sprint_id: string; step: string; label: string; since: string; step_since: string }

export interface Overview {
  factory: { slug: string; name: string; mode: string; language: string; engine: boolean; dry_run: boolean; kickoff?: boolean; readiness?: ReadinessItem[]; slots?: number; kind?: string;
    engine_state?: EngineState; in_flight?: InFlight[]; closing?: SprintClosing | null;
    harness?: HarnessState | null };
  columns: Column[];
  agents: Agent[];
  inbox: Message[];
  finance: { today_usd: number; period: BudgetPeriod; period_usd: number; cap_usd: number; fraction: number; warn: boolean; exhausted: boolean; downgrade: boolean; story_cap_usd?: number; plans?: PlanUsage[] };
  kaizen_today: number;
  sprint: SprintSummary | null;
  next_sprint: { id: string; goal: string; story_ids: string[] } | null; // assembled, waiting (ADR-0018)
  phase?: { key: string; name: string; percent: number; cards: number } | null; // plan 16.7
  epics?: Record<string, string>;
  epics_running?: { id: string; name: string }[];
  conversations: ConversationSummary[];
  last_event_id: number;
}

/** One item of the opening's checklist, until the first sprint (plan 27.3.10). */
export interface ReadinessItem { key: string; label: string; ok: boolean; required: boolean }

export interface FactoryRef { slug: string; name: string; path: string; engine: boolean; exists: boolean }

export interface LoompaEvent {
  id?: number;
  type: string;
  factory?: string;
  story_id?: string | null;
  agent?: string;
  payload?: Record<string, unknown>;
}

export interface KeyStatus { env: string; configured: boolean; label: string; source: string | null }

export interface ProviderInfo {
  name: string; label: string; kind: string; base_url: string; api_key_env: string; console_url: string; account_url?: string;
  models_url: string; needs_key: boolean; recommended: boolean; key: KeyStatus;
  /** BYOK: the OpenRouter ids this maker also serves with its own key */
  byok_models?: string[];
  /** OpenRouter's routing among a model's upstreams: "" balanced (its default), price, throughput, latency */
  upstream_sort?: UpstreamSort;
  ignore_upstreams?: string[];
  routes_upstreams?: boolean;
}

export type UpstreamSort = "" | "price" | "throughput" | "latency";

/** How an OpenRouter slot reaches a model its maker also serves (plan 9.6); "" = factory default. */
export type SlotRoute = "" | "auto" | "openrouter" | "direct";

export interface Candidate {
  provider: string;
  model: string;
  route?: SlotRoute;
  reasoning_effort?: string;
  /** plan 9.4: "fixed" runs every call at reasoning_effort (a slot filled from the AA suggestion) */
  effort_mode?: "" | "auto" | "fixed";
  temperature?: number | null;
  max_output_tokens?: number | null;
  score?: number | null;
  quality?: number | null;
  price?: number | null;
  vendor?: string;
}

export interface ModelPick {
  id: string;
  name: string;
  vendor?: string;
  quality: number | null;
  price: number;
  free?: boolean;
  /** a `~vendor/x-latest` id: never recommended, offered only in the full catalogue */
  alias?: boolean;
  alias_target?: string;
  context?: number;
  created?: string | null;
  coding?: number | null;
  agentic?: number | null;
  intelligence?: number | null;
  score?: number | null;
  cost_benefit?: number | null;
  /** score of every cluster, so a filter can change which number is shown without a round trip */
  scores?: Partial<Record<ClusterName, number | null>>;
  cost_benefits?: Partial<Record<ClusterName, number | null>>;
  /** ADR-0066: the benchmark ranking's own numbers replace the catalogue's when it rates the model */
  ranked?: boolean;
  scores_aa?: Partial<Record<ClusterName, number | null>>;
  task?: Partial<Record<ClusterName, { task_usd: number | null; task_low: number | null; task_high: number | null; task_basis: string; unit: string }>>;
  effort?: string;
  /** only on the catalogue list: the providers with a key that serve it, one button each (10/11) */
  routes?: AARoute[];
  /** plan 9.5: what this factory's Worker measured with the model */
  house?: { tasks: number; done_rate: number | null; enough: boolean; flagged: boolean; cost_per_done: number | null };
  /** only on the full catalogue list: whether the ranking would consider it, and why not */
  eligible?: boolean;
  excluded?: string;
}

export interface ClusterTiers {
  tier1: ModelPick[];
  tier2: ModelPick[];
  tier3: ModelPick[];
}

export interface RoleTaskInfo { key: string; role: string; label: string; hint: string; tier: string }

export type BudgetPeriod = "weekly" | "monthly";
export type OnExceed = "pause" | "tier3";

export interface ModelProposalDTO {
  tiers: Record<string, Candidate[]>;
  base: Record<string, Candidate[]>;
  pricing: Record<string, { input: number; output: number; cached_input: number }>;
  added: string[];
  removed: string[];
  gone: string[];
  expiring: string[];
  repriced: string[];
  summary: Record<string, ModelPick[]>;
  clusters?: Partial<Record<ClusterName, ClusterTiers>>;
  all_models?: ModelPick[];
  /** false when OpenRouter has no key here: there is no catalogue to read */
  openrouter?: boolean;
  error?: string;
  price_warnings?: string[];
  considered: number;
  eligible: number;
  excluded: Record<string, number>;
  mode: string;
  changed: boolean;
}

export type ClusterName = "strategy" | "engineering" | "routine" | "general";
export type TierName = "tier1" | "tier2" | "tier3";
export type ModelMatrix = Record<string, Record<string, Candidate[]>>;

export type FactoryKind = "personal" | "commercial";
export type DesignGate = "auto" | "full" | "light" | "off";
export interface ImagesSettings { draft: string[]; final: string[]; final_ceiling_usd: number; vector_model: string; per_story: number; logo: "auto" | "on" | "off" }
export interface ImagePick { id: string; name: string; price: number; elo: number; edit_elo: number | null; value: number; references: number; price_list?: number | null; observed?: boolean; observed_images?: number; billing?: "image" | "token" | ""; routes?: AARoute[] }
export interface ImageSuggestion { draft: ImagePick[]; final: ImagePick[]; fetched_at?: number; note: string; attribution: string }

/** The vision slot's suggestion (10/11): the benchmark's tier-2 rule of the general cluster among
 * the models OpenRouter says take images; the factory's vision bench, when it ran, only brakes. */
export interface VisionPick {
  openrouter_id: string; name: string; price_in: number; price_out: number | null;
  score: number; task_usd: number | null; task_basis: string; unit: string; value: number | null;
  configured: boolean;
  /** the providers with a key that serve it, in the settings' order (06/11) */
  routes?: AARoute[];
  bench: { accuracy: number; correct: number; cases: number; invented: number; cost_per_case_usd: number; at?: string } | null;
}
export interface VisionSuggestion { basis: "ranking"; note: string; attribution: string; picks: VisionPick[]; considered: number; sees: boolean }

export interface Settings {
  factory?: { name: string; kind: FactoryKind; kinds: { key: FactoryKind; label: string; hint: string }[] };
  design?: { gate: DesignGate; diff_threshold: number; figma_token_env: string; figma_key: { configured: boolean; label?: string }; vision: Candidate[]; vision_blocks?: boolean; images: ImagesSettings };
  providers: ProviderInfo[];
  models?: { tier1_ceiling: number; tier1_ceilings?: Record<string, number>; tier2_floor: number; clusters_enabled: boolean; default_route?: "auto" | "openrouter" };
  tiers: Record<string, Candidate[]>;
  matrix?: ModelMatrix;
  role_clusters?: Record<string, string>;
  roles: Record<string, string>;
  role_tasks?: RoleTaskInfo[];
  budget: { period: BudgetPeriod; cap_usd: number; warn_at_fraction: number; on_exceed: OnExceed; story_cap_usd: number; story_percentile?: number };
  schedule: { max_parallel: number };
  harness?: HarnessSettings;
  tools: { tavily: ToolInfo; artificial_analysis?: ToolInfo };
  secrets_files: { hub: string; factory: string };
}

export interface SettingsPatch {
  providers?: Record<string, { kind?: string; base_url?: string; api_key_env?: string; label?: string; api_key?: string; clear_key?: boolean; scope?: "hub" | "factory"; upstream_sort?: UpstreamSort; ignore_upstreams?: string[] }>;
  remove_providers?: string[];
  tiers?: Record<string, Candidate[]>;
  matrix?: ModelMatrix;
  roles?: Record<string, string>;
  role_tasks?: Record<string, string>;
  clusters_enabled?: boolean;
  tier1_ceiling?: number;
  tier1_ceilings?: Record<string, number>;
  tier2_floor?: number;
  default_route?: "auto" | "openrouter";
  budget?: { period?: BudgetPeriod; cap_usd?: number; warn_at_fraction?: number; on_exceed?: OnExceed; story_cap_usd?: number; story_percentile?: number };
  max_parallel?: number;
  tools?: Record<string, { enabled?: boolean; api_key?: string; clear_key?: boolean; scope?: "hub" | "factory" }>;
  factory_kind?: FactoryKind;
  design_gate?: DesignGate;
  vision?: Candidate[];
  vision_blocks?: boolean;
  figma_key?: string;
  clear_figma_key?: boolean;
  images?: Partial<ImagesSettings>;
  harness?: HarnessPatch;
}

export interface ProbeResult { name: string; ok: boolean; detail: string; model: string; latency_ms: number }

// ---------------------------------------------------------------- sprint report (8.2, 10.8)

export interface SprintTotals {
  stories: number; planned: number; joined: number; delivered: number; cancelled: number; withdrawn: number; waiting: number; working: number;
  duration_s: number; wall_s: number; model_s: number; founder_wait_s: number;
  calls: number; input_tokens: number; output_tokens: number; cost_usd: number; factory_cost_usd: number; cost_per_delivered_usd: number | null; review_usd?: number; cost_split?: CostSplit;
  retries: number; escalations: number; replans: number; restarts: number; recoveries: number; stalls: number; blocks: number;
  founder_answers: number; deliveries: number; changes_asked: number; review_rounds: number; rework: number;
  tasks_done: number | null; cuts: number | null; // null: the sprint ran before the trace ("não medido")
}

export interface SprintStoryReport {
  id: string; title: string; origin: string; kind: string; complexity: string; planned: boolean; joined_how: string | null;
  stage: string; result: "delivered" | "cancelled" | "withdrawn" | "waiting" | "working";
  started_at: string | null; finished_at: string | null; wall_s: number; model_s: number; stage_s: Record<string, number>; founder_wait_s: number;
  calls: number; input_tokens: number; output_tokens: number; cost_usd: number; review_usd?: number; cost_split?: CostSplit;
  retries: number; escalations: number; replans: number; restarts: number; recoveries: number; stalls: number;
  blocks: Record<string, number>; founder_answers: number; deliveries: number; changes_asked: number; review_rounds: number; verdicts: string[]; spec_rejections: number;
  tasks: { done: number; runs: number; unfinished: number; seconds: number | null; by_origin: Record<string, number> | null } | null;
  cuts: number | null; unfinished_tasks: number | null;
}

export interface SprintReport {
  sprint: { id: string; goal: string; status: SprintSummary["status"]; created_at: string; started_at: string | null; closed_at: string | null };
  generated_at: string;
  measured: { traced: boolean; reported_cost_calls: number; calls: number };
  totals: SprintTotals;
  stories: SprintStoryReport[];
  unplanned: { joined: { id: string; title: string; how: string }[]; tasks_added: Record<string, number> | null; extra_review_rounds: number; spec_rejections: number; replans: number; restarts: number };
  later: { cards: { id: string; title: string; origin: string; stage: string }[]; findings: Record<string, number>; withdrawn: { id: string; title: string }[]; duplicates: number };
  stage_time: Record<string, number>;
  timeline: { at: string; BACKLOG: number; TODO?: number; SPEC: number; DEV: number; AWAITING_FOUNDER: number; DONE: number }[];
  previous: { id: string; goal: string; totals: SprintTotals } | null;
  summary: string; saved: boolean; markdown: string;
}

export interface SprintListItem extends SprintSummary {
  created_at: string; started_at: string | null; closed_at: string | null;
  totals: SprintTotals | null;
}

/** A finding of the factory about itself (Fase 8.3), kept in the hub. */
export interface FactoryFinding {
  signature: string; signal: string; area: string; severity: "high" | "medium" | "low"; title: string; detail: string;
  status: "open" | "resolved" | "vanished" | "dismissed"; provisional: number; hypothesis: string; fix: string; resolved_commit: string; resolved_at: string;
  hypothesis_at?: string; hypothesis_window?: string;
  /** ADR-0075: the Wonka cause that explains this symptom, his verdict on it, what the rate did after a fix */
  cause?: string; judged?: string; judged_at?: string; effect?: string;
  first_seen: string; last_seen: string; seen_in: string; evidence: Record<string, unknown>[]; impact: Record<string, number>; stories: string[];
  factories: string[]; trend: { factory: string; sprint_id: string | null; at: string; seen: boolean }[];
}

/** An automatic check whose alarms were mostly wrong, across enough stories: it only notes now. */
export interface DemotedGate { gate: string; rule: string; fired: number; kept: number; stories: number }

/** ADR-0075: a symptom measured by the scans, with its rate per scan and factory. */
export interface Symptom {
  signature: string; signal: string; area: string; severity: "high" | "medium" | "low"; title: string; detail: string;
  status: string; effect?: string; factories: string[]; impact: Record<string, number>; evidence: Record<string, unknown>[];
  stories: string[]; resolved_commit?: string; resolved_at?: string; judged?: string; judged_why?: string; judged_at?: string;
  hypothesis?: string; hypothesis_at?: string; provisional?: number; seen_in: string; cause?: string;
  trend: { factory: string; sprint_id: string | null; at: string; seen: boolean }[];
  rates: Record<string, [string, number | null][]>;
  stage?: "observing" | "recurrent" | "analyzed" | "explained" | "resolved" | "vanished" | "dismissed";
  streak?: number;
}
/** ADR-0075: a defect Wonka found in Loompa's code, where it came from and what it explains. */
export interface Defect {
  signature: string; area: string; severity: "high" | "medium" | "low"; title: string; detail: string; status: string;
  effect?: string; hypothesis: string; fix: string; resolved_commit: string; resolved_at: string; first_seen: string; last_seen: string;
  factories: string[];
  state: "open" | "failed" | "measuring" | "confirmed" | "fixed" | "dismissed";
  origins: { origin: string; factory: string; story: string | null; sprint: string | null; symptom: string | null; at: string }[];
  symptoms: Symptom[];
}

/** Wonka, one for every factory of the hub (ADR-0075). */
export type WonkaModel = Candidate;
export interface WonkaOverview {
  budget: { usd: number; period: "weekly" | "monthly" };
  spent: number; left: number; renews: string;
  by_factory: { factory: string; name: string; usd: number }[];
  by_kind: Record<string, number>;
  recent: { factory: string; name: string; story_id: string | null; sprint_id: string | null; kind: string; usd: number; at: string }[];
  queue: { factory: string; name: string; signature: string; title: string; severity: string; queued_at: string; repeats: number }[];
  upcoming: { factory: string; name: string; symptoms: { signature: string; title: string; severity: string }[]; more: number }[];
  causes_open: number;
  models: WonkaModel[];
  fallback: WonkaModel[];
  // Wonka in the founder's harness session, one for the hub; `available`: this factory's harness is on
  harness: { enabled: boolean; model: string; effort: string; available: boolean };
  estimates: { stop: number; investigation: number };
  rules: { recur_scans: number; per_session: number };
}

export interface FactoryScan { id: number; factory: string; sprint_id: string | null; window_start: string; window_end: string; found: number; at: string }

/** Today's Kaizen findings about the product, once each (8.4). */
export interface ProductFinding { title: string; kind: string; detail: string; story_id: string | null; card: string | null; at: string }

/** Plan 9.1: what one key of the factory can call. */
export interface ProviderModels { name: string; label: string; ok: boolean; models: string[]; detail: string; reason: string; checked_at: number }
export interface ByokCheck { provider: string; openrouter_id: string; own_id: string; found: boolean | null }
export interface AvailableDTO { providers: ProviderModels[]; byok: ByokCheck[] }

export interface StackOption {
  languages: string[]; frameworks: string[]; package_managers: string[]; test_frameworks: string[];
  test_command: string; lint_command: string; summary: string; reason: string; monthly_cost_usd?: number | null; cost_note?: string }
export interface Kickoff {
  vision: string; out_of_v1: string[]; stacks: StackOption[]; chosen: number | null; applied: boolean; existing?: boolean; portrait?: string; phase?: string;
  /** ADR-0089: the guided opening — the plan built with the founder, step by step */
  commercial?: boolean; canvas?: Record<string, string>; hypotheses?: string[];
  phase_plan?: Record<string, { goal?: string; exit_criterion?: string; metric?: string; unit?: string; target?: number; deadline?: string; budget_usd?: number }>;
  skipped?: string[]; discovered?: boolean; steps?: GuideStep[];
  viability?: { monthly_cost_usd?: number; build_cost_usd?: number; price_usd?: number; price_unit?: string; note?: string; price_open?: boolean };
}
/** ADR-0089: one step of the guided opening, derived by the server from the draft */
export interface GuideStep { key: string; title: string; done: boolean; skipped: boolean; optional: boolean; current: boolean }
/** ADR-0089: a question the host asked with answers to click */
export interface Choice { text: string; options: string[]; multi: boolean; send?: boolean }

/** A key's latest sign of life (Founder, 06/11): its last test, or the factory's last call through it. */
export interface KeySeen { kind: "test" | "use"; ok: boolean; at: string; detail: string; model?: string; latency_ms?: number; tok_s?: number | null }

export interface ToolInfo { enabled: boolean; api_key_env: string; console_url: string; account_url?: string; key: KeyStatus }

/** Plan 25.8c: a flat plan's allowance windows (hub-wide) and its price spread over the calls. */
export interface PlanWindow { key: string; hours: number; used_usd: number; limit_usd: number; fraction: number; model: string; frees_at?: string; clears_at?: string }
export interface PlanUsage { provider: string; label: string; plan: string; price_usd: number; month_cost_usd: number; month_list_usd: number; calls: number; windows: PlanWindow[] }

/** One provider that serves an AA pick: clicking it puts `model` on `provider` in the slot. */
export interface AARoute {
  provider: string; model: string; label: string; keyed: boolean;
  /** 10/11: list prices per million, at the factory's mix, and what a flat plan makes of them */
  price?: { input: number; output: number; cached: number } | null;
  price_1m?: number | null; effective_1m?: number | null;
  plan?: { price_usd: number; limit_usd: number } | null;
  /** cost of one unit by this route, and its share of the plan's model limit or of the basis */
  task_usd?: number; share?: number | null; unit?: string;
  basis?: { kind: "plan" | "budget"; usd: number; label: string };
}

/** Plan 9.4 (revised 04/10): the suggestion from Artificial Analysis alone. */
export interface AAPick {
  aa_id: string; name: string; creator: string; effort_tag: string; effort: string; score: number;
  coverage: number; filled?: string[]; price: number | null; price_aa?: number | null; observed?: boolean; observed_calls?: number; price_est?: number | null; cache_known?: boolean; basis?: "observed" | "estimate" | "aa"; value_aa?: number | null; value?: number | null; speed?: number | null; ttft?: number | null;
  free_at: string[]; openrouter_id?: string | null;
  /** plan 25.9: benchmarks that did not come from AA itself -> "tbench" | "tau" | "proxy" */
  sources?: Record<string, string>;
  /** plan 25.10: what each estimate counts toward coverage (r² of its line) */
  evidence?: Record<string, number>;
  /** every provider that serves the model, OpenRouter first, then the flat plan, then the makers (plan 25.8) */
  routes?: AARoute[];
  /** ADR-0066: US$ per unit (a delivered Worker task, or a call) and how much to trust it */
  task_usd?: number | null; task_low?: number | null; task_high?: number | null; task_basis?: "real" | "mixed" | "api" | "free" | "";
  task_weight?: number; task_calls?: number; task_tasks?: number; task_prior?: number | null; task_value?: number | null;
  /** the conversion behind task_usd, step by step (per million -> per call -> per task) */
  task_chain?: AAChain;
  score_aa?: number | null; quality_weight?: number;
  /** role -> its house record, every judged role it was measured in: information only, never the order (Founder, 20/10) */
  house?: Record<string, AAHouse> | null;
  /** the judged roles of this profile: they head the cell, the others are in the hover */
  house_roles?: string[];
}
/** ADR-0023: Arize Phoenix, the trace viewer on this machine (on by default since 27/10). */
export interface PhoenixStatus {
  endpoint: string; enabled: boolean; url: string; up: boolean; local: boolean; can_start: boolean;
  autostart: boolean; command: string; docs_url: string;
}
export interface AAHouse {
  tasks: number; done_rate: number | null; enough: boolean; flagged: boolean;
  tiers?: Record<string, number>; tiers_done?: Record<string, number>; openrouter_id?: string; approx?: boolean;
}
export interface AAChain {
  price_1m: number; tokens_call: number; tokens_source: "hub" | "default"; factor: number;
  prior_call: number; real_call: number | null; real_calls: number; call: number;
  hub_cpt?: number; real_cpt?: number | null; real_tasks?: number; cpt?: number;
}
export interface AAProfile {
  profile: string; label: string; weights: Record<string, number>; mix: Record<string, number>;
  tier1: AAPick[]; tier2: AAPick[]; tier3: AAPick[]; floor: number; considered: number; partial: number; unpriced: AAPick[];
  unit?: string; ceiling_unit?: number | null;
}
export interface AASuggestion {
  fetched_at: number | null; entries: number; ceiling: number; floor_share: number; attribution: string;
  price_note: string; profiles: AAProfile[]; key: boolean; stale: boolean;
  /** plan 25.9: the free sources the list used and how each maps onto AA's scale */
  hybrid?: { fits: { source: string; bench: string; n: number; r: number | null; used: boolean; origin?: "live" | "shipped" }[]; values: Record<string, number>; added: number; snapshot: boolean; errors: string[] } | null;
  units?: Record<string, { tokens: number; source: "hub" | "default"; factor: number; error: number; models: number }>;
  calls_per_task?: number;
  stats_at?: number | null;
}

/** One span of a story's trace: a phase, a task, a round of the tool loop, a model or tool call. */
export interface TraceSpan {
  id: string; depth: number; kind: string; name: string; start: string; ms: number;
  status: string; has_detail: boolean; error?: string;
  attrs?: Record<string, unknown>;
  attempts?: { model?: string; outcome?: string; error?: string; output_tokens?: number; cost_usd?: number }[];
}

export type TraceOutline =
  // nothing was written since the version the window sent: the answer is just the version
  | { version: string; unchanged: true }
  | {
      version: string; unchanged: false; spans: TraceSpan[]; truncated: boolean;
      totals: { calls: number; tools: number; cost_usd: number; cuts: number; model_ms: number; tool_ms: number };
    };
export type TraceRun = Extract<TraceOutline, { unchanged: false }>;

export interface TraceMessage { role: string; name?: string | null; content: string; tool_calls: { name: string; arguments: unknown }[] }

export interface TraceDetail {
  id: string; kind: string; name: string; start: string; ms: number; status: string; error?: string | null;
  failed?: boolean;
  /** every try of a model call: the error and what it wrote before failing or being cut */
  attempts?: { model?: string; outcome?: string; status?: number; error?: string; finish_reason?: string; output_tokens?: number; cost_usd?: number; ms?: number; served_by?: string; tail?: string; reasoning_tail?: string }[];
  attrs: Record<string, unknown>;
  messages: TraceMessage[]; response: TraceMessage | null; result: TraceMessage | null;
  thought?: TraceMessage | null; // the round's whole reasoning, when the provider sent it
}

/** stopped · running · pausing (the model calls in flight are finishing) · paused */
export type EngineState = "stopped" | "running" | "pausing" | "paused";
export interface InFlight { story: string; minutes: number; doing: string }

// ---------------------------------------------------------------- product (plan 16)
export interface ProductPhase {
  key: string; name: string; position: number; goal: string; exit_criterion: string; measure: string;
  facts: string; status: "planned" | "current" | "done"; percent: number; cards: number;
  // ADR-0069: measured exit, the box of the early phases, the gate's history
  metric: string; target: number | null; unit: string; deadline: string; budget_usd: number;
  bounded: boolean; spent_usd: number; allocated_usd: number; metric_hint: string; reached: boolean;
  readings: { value: number; note: string; at: string }[];
  history: { at: string; decision: string; to: string; note: string }[];
  started_at: string | null; ended_at: string | null;
}
/** ADR-0067: later → next → running → measuring → done | dropped, in the founder's order (`rank`). */
export type EpicStatus = "later" | "next" | "running" | "measuring" | "done" | "dropped";
export interface ProductEpic {
  id: string; name: string; goal: string; metric: string; phase: string; status: EpicStatus; why: string; cards: number; done: number;
  rank: number; hypothesis: string; done_when: string; budget_usd: number; objective_id: string; reach: string;
  impact: number; confidence: number; effort_usd: number; deadline: string; spent_usd: number; over_budget: boolean; stalled: boolean; lane: string;
  created_at: string; started_at: string; updated_at: string;
}
export interface ProductObjective { id: string; phase: string; title: string; key_results: string; status: string }
export interface ProductSettings { epic_wip: number; portfolio_review_sprints: number; stall_sprints: number; epic_budget_alert: number; epic_share: number; facts_reminder_sprints: number; phase_budget_alert: number }
/** ADR-0072: an epic a brainstorm creates at the first OK, with the backlog cards it gathers. */
export interface EpicIdea { key: string; name: string; goal: string; metric: string; cards: string[]; epic_id: string }
/** Entregas (28/10): an epic's or a phase's cards at the end of each sprint since it began. */
export interface DeliveryPoint {
  id: string; status: string; started_at: string; closed_at: string | null;
  scope: number; done: number; delivered: number; cards: number; sprint_cards: number; share: number; cost_usd: number;
}
/** What is left, at the pace of the last three closed sprints: a projection, never a commitment. */
export interface DeliveryForecast { left: number; pace: number; sprints_left: number | null; per_card_usd: number | null; left_usd: number | null }
export interface EpicStoryRow { id: string; title: string; stage: string; cost_usd: number; sprint: string; why: string; updated_at: string }
export interface EpicDetail { epic: ProductEpic; score: number | null; objective: ProductObjective | null; stories: EpicStoryRow[]; sprints: DeliveryPoint[]; forecast: DeliveryForecast }
export interface PhaseDetail {
  phase: ProductPhase; epics: ProductEpic[]; objectives: ProductObjective[]; sprints: DeliveryPoint[]; forecast: DeliveryForecast;
  box: { days_in: number | null; days_total: number | null; days_left: number | null };
}
export interface ProductView { kind: string; kind_label: string; discovery: boolean; phases: ProductPhase[]; epics: ProductEpic[]; objectives: ProductObjective[]; settings: ProductSettings }

// ---------------------------------------------------------------- growth (plan 17)
export interface GrowthPiece { id: string; kind: "plan" | "copy" | "emails" | "posts"; title?: string; brief: string; round: number; status: string; files: string[]; images: string[]; networks: string[] }
export interface GrowthView { pieces: GrowthPiece[]; networks: { key: string; label: string; size: string }[] }

// ---------------------------------------------------------------- finance breakdown
export interface DaySlice {
  key: string;
  label: string;
  cost_usd: number;
  calls: number;
}

export interface DayBreakdown {
  origin?: DaySlice[];
  role?: DaySlice[];
  tier?: DaySlice[];
  model?: DaySlice[];
}

export interface DayUsage {
  day: string;
  cost_usd: number;
  calls: number;
  input_tokens?: number;
  output_tokens?: number;
  breakdown?: DayBreakdown;
}

export type SettingsTab = "factory" | "providers" | "models" | "harness" | "budget" | "benchmark";

/** ADR-0066: the trial slot, running or the model that would be proposed. */
export interface TrialStatus {
  running: boolean;
  cluster?: string; cluster_label?: string; model?: string; name?: string; reasoning_effort?: string;
  every?: number; budget_usd?: number; started_at?: string; spent_usd?: number;
  candidate?: { name: string; openrouter_id: string; effort: string; score: number; task_usd: number; task_low: number; task_high: number; cluster: string; cluster_label: string; unit: string } | null;
  trials?: Record<string, TrialStatus>;
}

/** A model call of a meeting or brainstorm as it streams (never stored), `conv:<id>` on the live channel. */
export interface LiveCall {
  text?: [string, string][];
  agent?: string;
  model?: string;
  since?: string;
  ended?: string;
}

/** GET /api/factories/{slug}/wonka/activity: what Wonka is doing and what became of his last readings */
// story_id is empty for a session over the factory's recurrent symptoms (a sprint's close):
// then sprint_id and symptoms say what it reads
interface WonkaScope { id: number; story_id: string; at: string; sprint_id?: string; symptoms?: string[] }
/** One reading or session of the Wonka bar, opened: input, steps and conclusions (plan, Wonka flow §4). */
export interface WonkaDetails {
  id: number; story_id: string; sprint_id: string; at: string; why: string; symptoms: string[];
  live: string; state: "running" | "finished" | "failed"; ended_at: string | null;
  steps: { at: string; kind: "tool" | "call"; tool?: string; target?: string; ok?: boolean; model?: string; tokens?: number }[];
  conclusion: null | { error?: string; verdict?: string | null; summary?: string;
    items?: { symptom: string; verdict: string; why: string; cause: string }[];
    reading?: { verdict?: string; what_happened?: string; opinion?: string; why?: string; next_steps?: string } };
}

export interface WonkaActivity {
  running: (WonkaScope & { why: string; asked: boolean; cost_usd: number })[];
  failed: (WonkaScope & { error: string })[];
  finished: (WonkaScope & { verdict: string | null; recommend: string | null })[];
}

/** ADR-0096: the founder's harness session, for the header. */
export interface HarnessState { on: boolean; sessions: number; queued: number; working: number; oldest: string; notes: string[] }

/** ADR-0096 §9: the harness page. */
export interface HarnessPlan { key: string; label: string; available: boolean; note: string; models: string[]; efforts: string[] }
export interface HarnessSettings {
  enabled: boolean; plan: string; plans: HarnessPlan[]; roles: string[]; all_roles: string[];
  models: Record<string, string>; efforts: Record<string, string>; off_effort: string;
  claim_minutes: number; minutes: number; worker_minutes: number;
}
export interface HarnessPatch {
  enabled?: boolean; plan?: string; roles?: string[]; models?: Record<string, string>;
  efforts?: Record<string, string>; off_effort?: string; claim_minutes?: number; minutes?: number; worker_minutes?: number;
}
