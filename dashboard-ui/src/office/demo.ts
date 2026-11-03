// A scripted day for ?office=demo: snapshots that walk through every mechanic (a story going from
// desk to desk, a block taken to the Diretor, a note, a delivery down the belt, the Wonka's visit,
// lights down and up, a sprint closing), so the office can be reviewed without a live sprint.

import type { Agent, Column, Message, WonkaActivity } from "../types";
import type { SnapInput } from "./choreo";

const NAMES: Record<string, string> = {
  master: "Master Loompa", product_owner: "Product Owner Loompa", analyst: "Analyst Loompa",
  architect: "Architect Loompa", worker: "Worker Loompa", inspector: "Inspector Loompa",
  deployer: "Deployer Loompa", storyteller: "Storyteller Loompa", metrics: "Metrics Loompa",
};

interface Step {
  tasks?: Record<string, string[]>;
  awaiting?: string[];
  done?: string[];
  notes?: { id: string; sender: string }[];
  engine?: string;
  wonka?: number[];
  sprint?: string | null;
}

const STEPS: Step[] = [
  {},
  { tasks: { analyst: ["S-1"], product_owner: ["S-4"] } },
  { tasks: { architect: ["S-1"], worker: ["S-2"], product_owner: ["S-4"] } },
  { tasks: { worker: ["S-2", "S-1"], inspector: ["S-3"], storyteller: ["S-4"] } },
  { tasks: { worker: ["S-1"], inspector: ["S-3"], storyteller: ["S-4"] }, awaiting: ["S-2"], notes: [{ id: "n1", sender: "Worker Loompa" }] },
  { tasks: { worker: ["S-1"], deployer: ["S-3"], metrics: ["S-4"] }, awaiting: ["S-2"], notes: [{ id: "n1", sender: "Worker Loompa" }] },
  { tasks: { worker: ["S-1"], metrics: ["S-4"] }, awaiting: ["S-2"], done: ["S-3"], notes: [{ id: "n1", sender: "Worker Loompa" }] },
  { tasks: { worker: ["S-1"], metrics: ["S-4"] }, awaiting: ["S-2"], done: ["S-3"], wonka: [1] },
  { tasks: { worker: ["S-1", "S-2"], inspector: [] }, done: ["S-3"], wonka: [1] },
  { tasks: { worker: ["S-1", "S-2"] }, done: ["S-3"], wonka: [1] },
  { tasks: { inspector: ["S-1"], worker: ["S-2"] }, done: ["S-3"] },
  { done: ["S-3"], engine: "paused" },
  { done: ["S-3"], engine: "paused" },
  { tasks: { inspector: ["S-1"] }, done: ["S-3"] },
  { done: ["S-3", "S-1"], sprint: null },
];

function agents(tasks: Record<string, string[]>): Agent[] {
  return Object.entries(NAMES).map(([role, name]) => ({
    name, role, state: tasks[role]?.length ? "WORKING" : "IDLE", story_id: tasks[role]?.[0] ?? null,
    model: "", detail: "", cost_usd: 0, updated_at: "",
    tasks: (tasks[role] ?? []).map((story_id) => ({ story_id, stage: "DEV" })),
  }));
}

function columns(s: Step): Column[] {
  const ids = ["S-1", "S-2", "S-3", "S-4"];
  const stage = (id: string) => (s.done?.includes(id) ? "DONE" : s.awaiting?.includes(id) ? "AWAITING_FOUNDER" : "DEV");
  const card = (id: string) => ({ id, stage: stage(id), blocked_reason: null, archived: false, branch: `story/${id}`, pr_url: null });
  return ["BACKLOG", "TODO", "SPEC", "DEV", "AWAITING_FOUNDER", "DONE"].map((key) => ({
    key, label: key, stories: ids.filter((id) => stage(id) === key).map(card) as never,
  }));
}

export function demoInputs(): SnapInput[] {
  return STEPS.map((s) => ({
    agents: agents(s.tasks ?? {}),
    columns: columns(s),
    inbox: (s.notes ?? []).map((n) => ({ id: n.id, sender: n.sender, status: "pending" }) as unknown as Message),
    engineState: s.engine ?? "running",
    wonka: { running: (s.wonka ?? []).map((id) => ({ id, story_id: "S-2", at: "", why: "", asked: false, cost_usd: 0 })), failed: [], finished: [] } as WonkaActivity,
    sprint: s.sprint === undefined ? "SP-1" : s.sprint,
  }));
}
