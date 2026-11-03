// What changed between two snapshots of the panel, as things the office shows: a story handed from
// one Loompa to the next, a block taken to the Diretor, a note to the mailbox, a delivery, the
// lights, the Wonka's visit. Pure: the scene turns these events into walks and animations.

import type { Agent, Column, Message, WonkaActivity } from "../types";
import { roleOfName } from "../names";

/** Every role the office has a desk for; the Analyst writing a spec records itself as `product`. */
export const ROLES = ["master", "product_owner", "analyst", "storyteller", "metrics", "architect", "worker", "inspector", "deployer"];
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
  tasks: Record<string, string[]>; // story ids each role is at work on
  blocked: Record<string, string>; // story id -> the role that had it when it stopped
  notes: { id: string; role: string }[]; // pending inbox notes and who wrote them
  done: string[]; // stories delivered in the current sprint
  merged: string[]; // of those, the ones that went into the product (a package on the belt)
  lightsOn: boolean;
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
  }
  const blocked: Record<string, string> = {};
  for (const s of cards) {
    if (s.stage === "AWAITING_FOUNDER" || s.blocked_reason) blocked[s.id] = holder[s.id] ?? "master";
  }
  for (const a of input.agents) {
    const role = lookOf(a.role);
    if (role && a.state === "BLOCKED" && a.story_id) blocked[a.story_id] ??= role;
  }
  const done = cards.filter((s) => s.column === "DONE" && s.stage === "DONE" && !s.archived);
  const engineOn = input.engineState ? input.engineState === "running" || input.engineState === "pausing" : !!input.engine;
  return {
    factory: input.factory ?? "",
    tasks,
    blocked,
    notes: input.inbox
      .filter((m) => m.status === "pending")
      .map((m) => ({ id: m.id, role: lookOf(roleOfName(m.sender)) ?? "master" })),
    done: done.map((s) => s.id),
    merged: done.filter((s) => !!s.branch || !!s.pr_url).map((s) => s.id),
    lightsOn: engineOn && !input.exhausted,
    wonka: (input.wonka?.running ?? []).map((r) => r.id),
    sprint: input.sprint ?? null,
    board: input.columns.filter((c) => c.key !== "BACKLOG").map((c) => c.stories.filter((s) => !s.archived).length),
  };
}

export type OfficeEvent =
  | { kind: "handoff"; from: string; to: string; story: string }
  | { kind: "blocked"; role: string; story: string }
  | { kind: "note"; role: string; id: string }
  | { kind: "done"; role: string; story: string; merged: boolean }
  | { kind: "sprint_closed" }
  | { kind: "lights"; on: boolean }
  | { kind: "wonka_in"; id: number }
  | { kind: "wonka_out"; id: number };

function holderOf(s: Snap, story: string): string | null {
  for (const [role, ids] of Object.entries(s.tasks)) if (ids.includes(story)) return role;
  return null;
}

/** The events between two snapshots, in the order the office plays them. None on the first one:
 * the office opens on the state as it is, without replaying the past. */
export function diff(prev: Snap | null, next: Snap): OfficeEvent[] {
  if (!prev || prev.factory !== next.factory) return [];
  const out: OfficeEvent[] = [];
  if (prev.lightsOn !== next.lightsOn) out.push({ kind: "lights", on: next.lightsOn });
  for (const [role, ids] of Object.entries(next.tasks)) {
    for (const story of ids) {
      const before = holderOf(prev, story);
      if (before && before !== role) out.push({ kind: "handoff", from: before, to: role, story });
    }
  }
  for (const [story, role] of Object.entries(next.blocked)) {
    if (!(story in prev.blocked)) out.push({ kind: "blocked", role: holderOf(prev, story) ?? role, story });
  }
  const known = new Set(prev.notes.map((n) => n.id));
  for (const n of next.notes) if (!known.has(n.id)) out.push({ kind: "note", role: n.role, id: n.id });
  const wasDone = new Set(prev.done);
  for (const story of next.done) {
    if (!wasDone.has(story)) {
      out.push({ kind: "done", role: holderOf(prev, story) ?? "deployer", story, merged: next.merged.includes(story) });
    }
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
