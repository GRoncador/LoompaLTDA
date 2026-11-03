// The Wonka's visit while it investigates: in through its door, a word with the Diretor, a round of
// the places that tell how the factory goes (the belt, the sprint board, the desks at work, stopping
// by Loompas), the magnifier out with a "?", back to the Diretor with the report, and out.

import type { Action } from "./actor";
import { besideSeat, type OfficeMap, type Tile } from "./map";

export interface VisitStop { tile: Tile; face: "S" | "N" | "W" | "E"; role: string | null }

/** The stops of one visit: above the middle of the belt, before the Kanban, then beside up to two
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

/** The whole visit as actions; the hooks swing the door and turn the Diretor or a Loompa to talk. */
export function visit(
  map: OfficeMap,
  working: string[],
  hooks: { onDoor: (open: boolean) => void; onTalkDiretor: () => void; onStop: (role: string | null) => void },
): Action[] {
  const door = map.pois.wonka_door;
  const desk = map.pois.wonka_visit;
  const out: Action[] = [
    { kind: "call", fn: () => hooks.onDoor(true) },
    { kind: "wait", ms: 500 },
    { kind: "show", at: door },
    { kind: "wait", ms: 300 },
    { kind: "call", fn: () => hooks.onDoor(false) },
    { kind: "walk", to: desk },
    { kind: "face", dir: "E" },
    { kind: "call", fn: hooks.onTalkDiretor },
    { kind: "bubble", icon: "talk", ms: 2500 },
  ];
  for (const s of stops(map, working)) {
    out.push({ kind: "walk", to: s.tile }, { kind: "face", dir: s.face });
    if (s.role) {
      const role = s.role;
      out.push({ kind: "call", fn: () => hooks.onStop(role) }, { kind: "bubble", icon: "talk", ms: 2200 });
    } else if (s.face === "N") {  // his back to the camera: the magnifier wouldn't show, the "?" does
      out.push({ kind: "bubble", icon: "question", ms: 2200 });
    } else {
      out.push({ kind: "play", anim: `examine_${s.face}`, ms: 2200, icon: "question" });
    }
  }
  out.push(
    { kind: "walk", to: desk },
    { kind: "face", dir: "E" },
    { kind: "play", anim: "report_E", ms: 1600 },
    { kind: "call", fn: hooks.onTalkDiretor },
    { kind: "walk", to: door },
    { kind: "face", dir: "N" },
    { kind: "call", fn: () => hooks.onDoor(true) },
    { kind: "wait", ms: 400 },
    { kind: "hide" },
    { kind: "wait", ms: 300 },
    { kind: "call", fn: () => hooks.onDoor(false) },
  );
  return out;
}

/** Cut a visit short when the investigation ends early: straight to the report and out. */
export function leave(map: OfficeMap, hooks: { onDoor: (open: boolean) => void; onTalkDiretor: () => void }): Action[] {
  const door = map.pois.wonka_door;
  return [
    { kind: "walk", to: map.pois.wonka_visit },
    { kind: "face", dir: "E" },
    { kind: "play", anim: "report_E", ms: 1600 },
    { kind: "call", fn: hooks.onTalkDiretor },
    { kind: "walk", to: door },
    { kind: "face", dir: "N" },
    { kind: "call", fn: () => hooks.onDoor(true) },
    { kind: "wait", ms: 400 },
    { kind: "hide" },
    { kind: "call", fn: () => hooks.onDoor(false) },
  ];
}
