import { describe, expect, it } from "vitest";
import type { Agent, Column, Message } from "../types";
import { alerts, diff, lookOf, toSnap } from "./choreo";
import { findPath, nearestWalkable } from "./pathfind";

const agent = (name: string, role: string, tasks: string[] = [], extra: Partial<Agent> = {}): Agent => ({
  name, role, state: tasks.length ? "WORKING" : "IDLE", story_id: tasks[0] ?? null, model: "", detail: "",
  tasks: tasks.map((id) => ({ story_id: id, stage: "DEV" })), cost_usd: 0, updated_at: "", ...extra,
});
const card = (id: string, stage: string, extra: Record<string, unknown> = {}) => ({ id, stage, blocked_reason: null, branch: "", pr_url: null, archived: false, ...extra });
const columns = (cards: ReturnType<typeof card>[]): Column[] =>
  ["BACKLOG", "TODO", "SPEC", "DEV", "AWAITING_FOUNDER", "DONE"].map((key) => ({
    key, label: key, stories: cards.filter((c) => (c.stage === "DONE" ? "DONE" : c.stage === "AWAITING_FOUNDER" ? "AWAITING_FOUNDER" : c.stage === "SPEC" ? "SPEC" : "DEV") === key) as never,
  }));
const note = (id: string, sender: string, status = "pending") => ({ id, sender, status } as unknown as Message);

const snap = (agents: Agent[], cards: ReturnType<typeof card>[] = [], inbox: Message[] = [], engineState = "running") =>
  toSnap({ agents, columns: columns(cards), inbox, engineState });

describe("choreography", () => {
  it("opens on the state as it is, without replaying the past", () => {
    expect(diff(null, snap([agent("Worker Loompa", "worker", ["S-1"])]))).toEqual([]);
  });

  it("another factory opens on its state too, without its notes and tasks looking new", () => {
    const a = toSnap({ factory: "a", agents: [], columns: columns([]), inbox: [] });
    const b = toSnap({ factory: "b", agents: [agent("Worker Loompa", "worker", ["S-1"])], columns: columns([]), inbox: [note("m1", "Worker Loompa")] });
    expect(diff(a, b)).toEqual([]);
  });

  it("a panel without `tasks` still shows the story a busy agent's state names", () => {
    const old = { ...agent("Worker Loompa", "worker"), state: "WORKING", story_id: "SF-056", tasks: undefined } as Agent;
    expect(snap([old]).tasks).toEqual({ worker: ["SF-056"] });
    expect(snap([{ ...old, state: "IDLE" } as Agent]).tasks).toEqual({});
  });

  it("a running story goes to the Loompa its live activity names, though the agents' record lags", () => {
    const stale = { ...agent("Worker Loompa", "worker"), state: "WORKING", story_id: "SF-056", tasks: undefined } as Agent;
    const cards = [card("SF-056", "TEST", { activity: { last_agent: "Inspector Loompa" } }), card("S-2", "SPEC")];
    const s = toSnap({ agents: [stale], columns: columns(cards), inbox: [], inFlight: ["SF-056", "S-2"] });
    expect(s.tasks).toEqual({ inspector: ["SF-056"], analyst: ["S-2"] });
    expect(toSnap({ agents: [stale], columns: columns(cards), inbox: [], inFlight: [] }).tasks).toEqual({});
  });

  it("a story that moves from the Architect to the Worker is a handoff", () => {
    const a = snap([agent("Architect Loompa", "architect", ["S-1"]), agent("Worker Loompa", "worker")]);
    const b = snap([agent("Architect Loompa", "architect"), agent("Worker Loompa", "worker", ["S-1"])]);
    expect(diff(a, b)).toEqual([{ kind: "handoff", from: "architect", to: "worker", story: "S-1" }]);
  });

  it("the Analyst writing a spec is the Analyst's desk", () => {
    expect(lookOf("product")).toBe("analyst");
    expect(lookOf("kaizen")).toBeNull();
    const a = snap([agent("Product Loompa", "product", ["S-2"]), agent("Architect Loompa", "architect")]);
    const b = snap([agent("Product Loompa", "product"), agent("Architect Loompa", "architect", ["S-2"])]);
    expect(diff(a, b)).toEqual([{ kind: "handoff", from: "analyst", to: "architect", story: "S-2" }]);
  });

  it("a block is taken to the Diretor by whoever had the story, and the Diretor counts every block", () => {
    const a = snap([agent("Worker Loompa", "worker", ["S-1"])], [card("S-1", "DEV")]);
    const b = snap([agent("Worker Loompa", "worker")], [card("S-1", "AWAITING_FOUNDER"), card("S-9", "DEV", { blocked_reason: "question" })]);
    const ev = diff(a, b);
    expect(ev).toContainEqual({ kind: "blocked", role: "worker", story: "S-1" });
    // a card nobody had yet is brought from the PM's desk
    expect(ev).toContainEqual({ kind: "blocked", role: "product_owner", story: "S-9" });
    expect(b.boxes).toEqual({ "S-1": "master", "S-9": "master" });
    expect(alerts(b)).toBe(2);
    expect(diff(b, b)).toEqual([]);
  });

  it("every card of the sprint is a box: waiting on the PM's desk, at work on the desk of who works on it", () => {
    const col = (key: string, ...cs: ReturnType<typeof card>[]) => ({ key, label: key, stories: cs as never });
    const s = toSnap({
      agents: [], inbox: [], inFlight: ["SB-2"],
      columns: [col("BACKLOG", card("SF-5", "BACKLOG")), col("TODO", card("SF-1", "SPEC")), col("SPEC", card("SR-3", "SPEC", { kind: "research" })),
        col("DEV", card("SB-2", "DEV")), col("DONE", card("SF-4", "DONE"))],
    });
    expect(s.boxes).toEqual({ "SF-1": "queue", "SB-2": "worker", "SR-3": "analyst" });
    expect(s.kinds).toEqual({ "SF-1": "feature", "SB-2": "bugfix", "SR-3": "research" });
  });

  it("a waiting card is picked up at the PM's desk, one fetched back from the Diretor is a handoff, one dropped from the sprint goes", () => {
    const todo = (id: string) => ({ key: "TODO", label: "", stories: [card(id, "SPEC")] as never });
    const a = toSnap({ agents: [], columns: [todo("SF-1")], inbox: [] });
    const b = toSnap({ agents: [agent("Analyst Loompa", "product", ["SF-1"])], columns: [{ key: "SPEC", label: "", stories: [card("SF-1", "SPEC")] as never }], inbox: [] });
    expect(diff(a, b)).toEqual([{ kind: "pickup", role: "analyst", story: "SF-1" }]);
    const waiting = snap([], [card("SF-1", "AWAITING_FOUNDER")]);
    const back = snap([agent("Worker Loompa", "worker", ["SF-1"])], [card("SF-1", "DEV")]);
    expect(diff(waiting, back)).toEqual([{ kind: "handoff", from: "master", to: "worker", story: "SF-1" }]);
    expect(diff(back, snap([agent("Worker Loompa", "worker")], []))).toEqual([{ kind: "gone", story: "SF-1" }]);
  });

  it("an agent whose model is being called is at work, a meeting's turn included", () => {
    const s = snap([agent("Compliance Loompa", "compliance", [], { calling: true }), agent("Analyst Loompa", "product", [], { calling: true }), agent("UX Loompa", "ux")]);
    expect(s.calling.sort()).toEqual(["analyst", "compliance"]);
    expect(s.tasks).toEqual({});
  });

  it("the mailbox's flag is up only while a note is unread", () => {
    const read = { ...note("m1", "Worker Loompa"), read_at: "2026-11-03T10:00:00" } as Message;
    expect(snap([], [], [read]).unread).toBe(0);
    expect(snap([], [], [read, note("m2", "Worker Loompa")]).unread).toBe(1);
    expect(snap([], [], [note("m3", "Worker Loompa", "answered")]).unread).toBe(0);
  });

  it("a new pending note goes to the mailbox with its writer, the Diretor when it names none", () => {
    const a = snap([], [], [note("m1", "Inspector Loompa", "answered")]);
    const b = snap([], [], [note("m1", "Inspector Loompa", "answered"), note("m2", "Inspector Loompa"), note("m3", "Loompa")]);
    expect(diff(a, b)).toEqual([{ kind: "note", role: "inspector", id: "m2" }, { kind: "note", role: "master", id: "m3" }]);
  });

  it("a delivery celebrates with whoever closed it, and a merged one sends a package down the belt", () => {
    const a = snap([agent("Deployer Loompa", "deployer", ["S-3"])], [card("S-3", "DEV")]);
    const b = snap([agent("Deployer Loompa", "deployer")], [card("S-3", "DONE", { branch: "story/S-3" })]);
    expect(diff(a, b)).toEqual([{ kind: "done", role: "deployer", story: "S-3", merged: true }]);
  });

  it("the lights go down when the engine stops or the budget runs out, and up again", () => {
    const on = snap([]);
    const off = snap([], [], [], "paused");
    expect(diff(on, off)).toEqual([{ kind: "lights", on: false }]);
    expect(diff(off, on)).toEqual([{ kind: "lights", on: true }]);
    const broke = toSnap({ agents: [], columns: columns([]), inbox: [], engineState: "running", exhausted: true });
    expect(broke.lightsOn).toBe(false);
    // with the line stopped, an agent at work in the background (a meeting's turn) turns them on
    const meeting = snap([agent("Product Owner Loompa", "product_owner", [], { calling: true })], [], [], "paused");
    expect(meeting.lightsOn).toBe(true);
    expect(diff(off, meeting)).toEqual([{ kind: "lights", on: true }]);
  });

  it("the Wonka comes in when an investigation starts and leaves when it ends; a closed sprint is a party", () => {
    const base = { agents: [], columns: columns([]), inbox: [], engineState: "running" };
    const a = toSnap({ ...base, sprint: "SP-1", wonka: { running: [], failed: [], finished: [] } });
    const b = toSnap({ ...base, sprint: null, wonka: { running: [{ id: 7 } as never], failed: [], finished: [] } });
    expect(diff(a, b)).toEqual([{ kind: "sprint_closed" }, { kind: "wonka_in", id: 7 }]);
    expect(diff(b, a)).toEqual([{ kind: "wonka_out", id: 7 }]);
  });
});

describe("pathfinding", () => {
  const walk = ["11111", "10001", "11101", "00101", "11111"];

  it("walks round the walls by the shortest way", () => {
    const p = findPath(walk, [0, 0], [4, 4])!;
    expect(p[p.length - 1]).toEqual([4, 4]);
    expect(p.length).toBe(8);
  });

  it("may start and end on a blocked tile (a chair)", () => {
    const p = findPath(walk, [1, 1], [2, 2])!;
    expect(p).not.toBeNull();
    expect(p[p.length - 1]).toEqual([2, 2]);
  });

  it("returns null when there is no way, and finds the nearest open tile", () => {
    expect(findPath(["101", "000", "101"], [0, 0], [2, 2])).toBeNull();
    expect(nearestWalkable(walk, [2, 1])).not.toEqual([2, 1]);
  });
});
