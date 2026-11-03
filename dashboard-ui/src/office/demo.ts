// A scripted day for ?office=demo: snapshots that walk through every mechanic (cards waiting on the
// PM's desk and picked up, a box going from desk to desk, a block taken to the Diretor and fetched
// back, a note, a delivery down the belt and out of the gate, the Wonka's visit, lights down and up,
// a sprint closing), so the office can be reviewed without a live sprint.

import type { Agent, Column, Message, WonkaActivity } from "../types";
import type { SnapInput } from "./choreo";

const NAMES: Record<string, string> = {
  master: "Master Loompa", product_owner: "Product Owner Loompa", analyst: "Analyst Loompa",
  architect: "Architect Loompa", worker: "Worker Loompa", inspector: "Inspector Loompa",
  deployer: "Deployer Loompa", storyteller: "Storyteller Loompa", metrics: "Metrics Loompa",
  product_manager: "Product Manager Loompa", ux: "UX Loompa", designer: "Designer Loompa", compliance: "Compliance Loompa",
};

interface Step {
  tasks?: Record<string, string[]>;
  todo?: string[];
  awaiting?: string[];
  done?: string[];
  notes?: { id: string; sender: string }[];
  engine?: string;
  wonka?: number[];
  sprint?: string | null;
}

// a feature, a correction, a debt, a research and a design card
const IDS = ["SF-101", "SB-102", "ST-103", "SR-104", "SX-105"];
const TODO = ["SF-101", "SB-102", "ST-103", "SR-104", "SX-105"];
const STEPS: Step[] = [
  { todo: TODO },
  { tasks: { analyst: ["SF-101"] }, todo: ["SB-102", "ST-103", "SR-104", "SX-105"] },
  { tasks: { compliance: ["SF-101"] }, todo: ["SB-102", "ST-103", "SR-104", "SX-105"] },
  { tasks: { architect: ["SF-101"], worker: ["SB-102"] }, todo: ["ST-103", "SR-104", "SX-105"] },
  { tasks: { worker: ["SB-102", "SF-101"], inspector: ["ST-103"], storyteller: ["SR-104"] }, todo: ["SX-105"] },
  { tasks: { worker: ["SF-101"], inspector: ["ST-103"], storyteller: ["SR-104"] }, todo: ["SX-105"], awaiting: ["SB-102"], notes: [{ id: "n1", sender: "Worker Loompa" }] },
  { tasks: { worker: ["SF-101"], deployer: ["ST-103"], metrics: ["SR-104"] }, todo: ["SX-105"], awaiting: ["SB-102"], notes: [{ id: "n1", sender: "Worker Loompa" }] },
  { tasks: { worker: ["SF-101"], metrics: ["SR-104"] }, todo: ["SX-105"], awaiting: ["SB-102"], done: ["ST-103"], notes: [{ id: "n1", sender: "Worker Loompa" }] },
  { tasks: { worker: ["SF-101"], metrics: ["SR-104"] }, todo: ["SX-105"], awaiting: ["SB-102"], done: ["ST-103"], wonka: [1] },
  { tasks: { worker: ["SF-101", "SB-102"], ux: ["SX-105"] }, done: ["ST-103"], wonka: [1] },
  { tasks: { worker: ["SF-101", "SB-102"], designer: ["SX-105"] }, done: ["ST-103", "SR-104"], wonka: [1] },
  { tasks: { inspector: ["SF-101"], worker: ["SB-102", "SX-105"] }, done: ["ST-103", "SR-104"] },
  { tasks: { inspector: ["SF-101"] }, done: ["ST-103", "SR-104"], engine: "paused" },
  { tasks: { inspector: ["SF-101"] }, done: ["ST-103", "SR-104"], engine: "paused" },
  { tasks: { deployer: ["SF-101"], inspector: ["SB-102", "SX-105"] }, done: ["ST-103", "SR-104"] },
  { tasks: { deployer: ["SB-102", "SX-105"] }, done: ["ST-103", "SR-104", "SF-101"] },
  { done: IDS, sprint: null },
];

function agents(tasks: Record<string, string[]>): Agent[] {
  return Object.entries(NAMES).map(([role, name]) => ({
    name, role, state: tasks[role]?.length ? "WORKING" : "IDLE", story_id: tasks[role]?.[0] ?? null,
    model: "", detail: "", cost_usd: 0, updated_at: "",
    tasks: (tasks[role] ?? []).map((story_id) => ({ story_id, stage: "DEV" })),
  }));
}

function columns(s: Step): Column[] {
  const stage = (id: string) => (s.done?.includes(id) ? "DONE" : s.awaiting?.includes(id) ? "AWAITING_FOUNDER" : s.todo?.includes(id) ? "TODO" : "DEV");
  const card = (id: string) => ({ id, stage: stage(id), blocked_reason: null, archived: false, branch: `story/${id}`, pr_url: null });
  return ["BACKLOG", "TODO", "SPEC", "DEV", "AWAITING_FOUNDER", "DONE"].map((key) => ({
    key, label: key, stories: IDS.filter((id) => stage(id) === key).map(card) as never,
  }));
}

export function demoInputs(): SnapInput[] {
  return STEPS.map((s) => ({
    agents: agents(s.tasks ?? {}),
    columns: columns(s),
    inbox: (s.notes ?? []).map((n) => ({ id: n.id, sender: n.sender, status: "pending" }) as unknown as Message),
    engineState: s.engine ?? "running",
    wonka: { running: (s.wonka ?? []).map((id) => ({ id, story_id: "SB-102", at: "", why: "", asked: false, cost_usd: 0 })), failed: [], finished: [] } as WonkaActivity,
    sprint: s.sprint === undefined ? "SP-1" : s.sprint,
  }));
}
