// What changed between two snapshots of the panel, as things the office shows. Every card of the
// sprint is a box with its kind on it: waiting on the PM's desk, on the desk of the Loompa at work on
// it, on the Diretor's while it waits for the founder. A box picked up at the PM's desk, carried to
// the next desk, taken to the Diretor, shipped down the belt; a note to the mailbox, the lights, the
// Wonka's visit. Pure: the scene turns these events into walks and animations.

import type { Agent, Column, Message, WonkaActivity } from "../types";
import { kindKey } from "../kinds";
import { roleOfName } from "../names";

/** Every role the office has a desk for; the Analyst writing a spec records itself as `product`. */
export const ROLES = [
  "master", "product_owner", "product_manager", "analyst", "compliance", "storyteller", "metrics", "ux", "designer", "architect", "worker",
  "inspector", "deployer",
];
const LOOK: Record<string, string> = { product: "analyst" };

export function lookOf(role: string | null | undefined): string | null {
  if (!role) return null;
  const r = LOOK[role] ?? role;
  return ROLES.includes(r) ? r : null;
}

/** The stories an agent is at work on: the overview's `tasks`, or, from a panel that predates it,
 * the one story its state names while it isn't idle. */
export function tasksOf(a: Agent): string[] {
  if (a.tasks) return a.tasks.map((t) => t.story_id);
  return a.state !== "IDLE" && a.story_id ? [a.story_id] : [];
}

export interface Snap {
  factory: string;
  tasks: Record<string, string[]>; // story ids each role is at work on (a gear each)
  calling: string[]; // roles whose model is being called now: at work even with no story (a meeting)
  boxes: Record<string, string>; // story id -> where its box is: a role's desk, or "queue" (the PM's desk)
  kinds: Record<string, string>; // story id -> its kind (the glyph on its box)
  blocked: Record<string, string>; // story id -> the role that had it when it stopped
  notes: { id: string; role: string }[]; // pending inbox notes and who wrote them
  unread: number; // notes the founder hasn't read yet: the mailbox's flag
  done: string[]; // stories delivered in the current sprint
  merged: string[]; // of those, the ones that went into the product (a package on the belt)
  lightsOn: boolean; // the line running, or any agent at work in the background (a meeting)
  wonka: number[]; // investigations running now
  sprint: string | null;
  board: number[]; // cards per Kanban column, for the sprint board's post-its
}

export interface SnapInput {
  factory?: string; // another factory is a new first snapshot, not a stream of events
  inFlight?: string[]; // the stories running now (overview.factory.in_flight)
  agents: Agent[];
  columns: Column[];
  inbox: Message[];
  engineState?: string; // running | pausing | paused | stopped
  engine?: boolean;
  exhausted?: boolean;
  wonka?: WonkaActivity | null;
  sprint?: string | null;
}

// the desk a story's stage is worked at, when nothing names the agent (as STAGE_ROLES in app.py)
const STAGE_ROLE: Record<string, string> = {
  SPEC: "analyst", PLAN: "architect", DEV: "worker", TEST: "inspector", REVIEW: "inspector", AWAITING_FOUNDER: "master",
};

export function toSnap(input: SnapInput): Snap {
  const tasks: Record<string, string[]> = {};
  const holder: Record<string, string> = {};
  const at: Record<string, string> = {}; // the running stories and the Loompa at work on each
  const cards = input.columns.flatMap((c) => c.stories.map((s) => ({ ...s, column: c.key })));
  const byId = Object.fromEntries(cards.map((c) => [c.id, c]));
  const fromAgents: Record<string, string> = {};
  for (const a of input.agents) {
    const role = lookOf(a.role);
    if (!role) continue;
    for (const id of tasksOf(a)) fromAgents[id] ??= role;
    if (a.story_id) holder[a.story_id] ??= role;
  }
  // each running story on the Loompa its live activity names (what the Kanban card shows), else the
  // agents' own record, else its stage's desk; without in_flight, the agents' record alone
  for (const id of input.inFlight ?? Object.keys(fromAgents)) {
    const card = byId[id];
    const role = lookOf(roleOfName(card?.activity?.last_agent)) ?? fromAgents[id] ?? lookOf(STAGE_ROLE[card?.stage ?? ""]);
    if (!role) continue;
    (tasks[role] ??= []).includes(id) || tasks[role].push(id);
    holder[id] = role;
    at[id] = role;
  }
  const blocked: Record<string, string> = {};
  for (const s of cards) {
    if (s.stage === "AWAITING_FOUNDER" || s.blocked_reason) blocked[s.id] = holder[s.id] ?? "master";
  }
  for (const a of input.agents) {
    const role = lookOf(a.role);
    if (role && a.state === "BLOCKED" && a.story_id) blocked[a.story_id] ??= role;
  }
  // a box for every card of the sprint not delivered yet: stopped, on the Diretor's desk; running, on
  // the desk of the Loompa at work on it; waiting for a slot, on the PM's desk ("A fazer") or on the
  // desk of the stage it waits in
  const boxes: Record<string, string> = {};
  const kinds: Record<string, string> = {};
  for (const s of cards) {
    if (s.column === "BACKLOG" || s.column === "DONE" || s.archived) continue;
    kinds[s.id] = kindKey(s);
    boxes[s.id] = s.id in blocked ? "master" : at[s.id] ?? (s.column === "TODO" ? "queue" : lookOf(STAGE_ROLE[s.stage]) ?? "queue");
  }
  for (const [id, role] of Object.entries(at)) {
    boxes[id] ??= role;
    kinds[id] ??= kindKey({ id });
  }
  const done = cards.filter((s) => s.column === "DONE" && s.stage === "DONE" && !s.archived);
  const engineOn = input.engineState ? input.engineState === "running" || input.engineState === "pausing" : !!input.engine;
  return {
    factory: input.factory ?? "",
    tasks,
    calling: [...new Set(input.agents.filter((a) => a.calling).map((a) => lookOf(a.role)).filter((r): r is string => !!r))],
    boxes,
    kinds,
    blocked,
    notes: input.inbox
      .filter((m) => m.status === "pending")
      .map((m) => ({ id: m.id, role: lookOf(roleOfName(m.sender)) ?? "master" })),
    unread: input.inbox.filter((m) => m.status !== "answered" && !m.read_at).length, // as the inbox counts them
    done: done.map((s) => s.id),
    merged: done.filter((s) => !!s.branch || !!s.pr_url).map((s) => s.id),
    // the lights are up while there is any activity: the line running (and money left), or an agent
    // whose model is being called with the line stopped (a meeting, a brainstorm); they go down only
    // when the line is stopped and nobody is at work
    lightsOn: (engineOn && !input.exhausted) || input.agents.some((a) => a.calling),
    wonka: (input.wonka?.running ?? []).map((r) => r.id),
    sprint: input.sprint ?? null,
    board: input.columns.filter((c) => c.key !== "BACKLOG").map((c) => c.stories.filter((s) => !s.archived).length),
  };
}

export type OfficeEvent =
  | { kind: "pickup"; role: string; story: string } // a waiting card taken from the PM's desk
  | { kind: "handoff"; from: string; to: string; story: string } // desk to desk; from the Diretor, fetched
  | { kind: "blocked"; role: string; story: string } // taken to the Diretor's desk
  | { kind: "note"; role: string; id: string }
  | { kind: "done"; role: string; story: string; merged: boolean } // role: the desk it left from
  | { kind: "gone"; story: string } // out of the sprint without a delivery
  | { kind: "sprint_closed" }
  | { kind: "lights"; on: boolean }
  | { kind: "wonka_in"; id: number }
  | { kind: "wonka_out"; id: number };

/** The events between two snapshots, in the order the office plays them. None on the first one:
 * the office opens on the state as it is, without replaying the past. */
export function diff(prev: Snap | null, next: Snap): OfficeEvent[] {
  if (!prev || prev.factory !== next.factory) return [];
  const out: OfficeEvent[] = [];
  if (prev.lightsOn !== next.lightsOn) out.push({ kind: "lights", on: next.lightsOn });
  // the boxes that moved; one nobody had yet is brought from the PM's desk
  for (const [story, to] of Object.entries(next.boxes)) {
    const from = prev.boxes[story];
    if (from === to || to === "queue") continue;
    const desk = from === undefined || from === "queue" ? null : from;
    if (to === "master") out.push({ kind: "blocked", role: desk ?? "product_owner", story });
    else if (desk) out.push({ kind: "handoff", from: desk, to, story });
    else out.push({ kind: "pickup", role: to, story });
  }
  const known = new Set(prev.notes.map((n) => n.id));
  for (const n of next.notes) if (!known.has(n.id)) out.push({ kind: "note", role: n.role, id: n.id });
  const wasDone = new Set(prev.done);
  for (const story of next.done) {
    if (!wasDone.has(story)) {
      const from = prev.boxes[story];
      out.push({ kind: "done", role: !from || from === "queue" ? "deployer" : from, story, merged: next.merged.includes(story) });
    }
  }
  for (const story of Object.keys(prev.boxes)) {
    if (!(story in next.boxes) && !next.done.includes(story)) out.push({ kind: "gone", story });
  }
  if (prev.sprint && prev.sprint !== next.sprint) out.push({ kind: "sprint_closed" });
  const wonkaBefore = new Set(prev.wonka);
  for (const id of next.wonka) if (!wonkaBefore.has(id)) out.push({ kind: "wonka_in", id });
  const wonkaNow = new Set(next.wonka);
  for (const id of prev.wonka) if (!wonkaNow.has(id)) out.push({ kind: "wonka_out", id });
  return out;
}

/** How many blocks the Diretor shows on his "!": every story stopped and waiting. */
export function alerts(s: Snap): number {
  return Object.keys(s.blocked).length;
}
