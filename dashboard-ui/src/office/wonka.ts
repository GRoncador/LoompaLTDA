// The Wonka's visit while it investigates: in through its door and a word with the Diretor, then
// rounds of the places that tell how the factory goes (the belt, the sprint board, the desks at
// work), each inspection long and repeated, with a chat with some Loompa between two of them.
// He stays for as long as any investigation runs (Founder, 08/11): the scene plays round after
// round and only when the last report is out does he go back to the Diretor with it and leave.

import type { Action } from "./actor";
import { besideSeat, type OfficeMap, type Tile } from "./map";

export interface VisitStop { tile: Tile; face: "S" | "N" | "W" | "E"; role: string | null }

export interface WonkaHooks {
  onDoor: (open: boolean) => void;
  onTalkDiretor: () => void;
  onStop: (role: string | null) => void;
}

// how long each beat lasts: slow enough to be watched, repeated while the investigation runs
export const BEAT = { talk: 4000, inspect: 3500, chat: 3500, pause: 900 } as const;
const INSPECTIONS = 2; // each stop is looked at this many times

/** The stops of one round: above the middle of the belt, before the Kanban, then beside up to two
 * Loompas at work. */
export function stops(map: OfficeMap, working: string[]): VisitStop[] {
  const [[x0, y], [x1]] = map.pois.belt;
  const out: VisitStop[] = [
    { tile: [Math.floor((x0 + x1) / 2 / map.tile), Math.floor(y / map.tile) - 1], face: "S", role: null },
    { tile: map.pois.board, face: "N", role: null },
  ];
  for (const role of working.filter((r) => r !== "master" && map.seats[r]).slice(0, 2)) {
    const spot = besideSeat(map.walk, map.seats[role]);
    out.push({ tile: spot.tile, face: spot.face, role });
  }
  return out;
}

/** In through the door and a word with the Diretor. */
export function arrive(map: OfficeMap, hooks: WonkaHooks): Action[] {
  const door = map.pois.wonka_door;
  return [
    { kind: "call", fn: () => hooks.onDoor(true) },
    { kind: "wait", ms: 500 },
    { kind: "show", at: door },
    { kind: "wait", ms: 300 },
    { kind: "call", fn: () => hooks.onDoor(false) },
    { kind: "walk", to: map.pois.wonka_visit },
    { kind: "face", dir: "E" },
    { kind: "call", fn: hooks.onTalkDiretor },
    { kind: "bubble", icon: "talk", ms: BEAT.talk },
  ];
}

/** A Loompa to chat with between two inspections: any seated one but the Diretor, at random. */
export function chatPartner(map: OfficeMap, rnd: () => number = Math.random): VisitStop | null {
  const roles = Object.keys(map.seats).filter((r) => r !== "master");
  if (!roles.length) return null;
  const role = roles[Math.floor(rnd() * roles.length) % roles.length];
  const spot = besideSeat(map.walk, map.seats[role]);
  return { tile: spot.tile, face: spot.face, role };
}

function inspect(s: VisitStop, hooks: WonkaHooks): Action[] {
  const out: Action[] = [];
  for (let i = 0; i < INSPECTIONS; i++) {
    if (i) out.push({ kind: "wait", ms: BEAT.pause });
    if (s.role) {
      const role = s.role;
      out.push({ kind: "call", fn: () => hooks.onStop(role) }, { kind: "bubble", icon: "talk", ms: BEAT.talk });
    } else if (s.face === "N") { // his back to the camera: the magnifier wouldn't show, the "?" does
      out.push({ kind: "bubble", icon: "question", ms: BEAT.inspect });
    } else {
      out.push({ kind: "play", anim: `examine_${s.face}`, ms: BEAT.inspect, icon: "question" });
    }
  }
  return out;
}

/** One round of inspections, a chat with a random Loompa after each. The scene plays it again
 * while any investigation runs. */
export function round(map: OfficeMap, working: string[], hooks: WonkaHooks, rnd: () => number = Math.random): Action[] {
  const out: Action[] = [];
  for (const s of stops(map, working)) {
    out.push({ kind: "walk", to: s.tile }, { kind: "face", dir: s.face }, ...inspect(s, hooks));
    const partner = chatPartner(map, rnd);
    if (partner && partner.role !== s.role) {
      const role = partner.role as string;
      out.push(
        { kind: "walk", to: partner.tile },
        { kind: "face", dir: partner.face },
        { kind: "call", fn: () => hooks.onStop(role) },
        { kind: "bubble", icon: "talk", ms: BEAT.chat },
      );
    }
  }
  return out;
}

/** The first visit's actions: arrival and one round (the scene adds the next rounds). */
export function visit(map: OfficeMap, working: string[], hooks: WonkaHooks, rnd: () => number = Math.random): Action[] {
  return [...arrive(map, hooks), ...round(map, working, hooks, rnd)];
}

/** The report is out: back to the Diretor with it, and out. */
export function leave(map: OfficeMap, hooks: Pick<WonkaHooks, "onDoor" | "onTalkDiretor">): Action[] {
  const door = map.pois.wonka_door;
  return [
    { kind: "walk", to: map.pois.wonka_visit },
    { kind: "face", dir: "E" },
    { kind: "play", anim: "report_E", ms: 2400 },
    { kind: "call", fn: hooks.onTalkDiretor },
    { kind: "bubble", icon: "talk", ms: BEAT.talk },
    { kind: "walk", to: door },
    { kind: "face", dir: "N" },
    { kind: "call", fn: () => hooks.onDoor(true) },
    { kind: "wait", ms: 400 },
    { kind: "hide" },
    { kind: "wait", ms: 300 },
    { kind: "call", fn: () => hooks.onDoor(false) },
  ];
}
