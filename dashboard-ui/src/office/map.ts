// The office as art/office/officeart/scene.py lays it out (public/office/map.json, built by
// scripts/office_art.py): seats, furniture, points of interest, lights and the walking grid.

export type Tile = [number, number];

export interface Seat {
  x: number; // the frame's centre
  y: number; // the feet's row (frame row 31)
  stand: Tile; // the chair's tile: where a character walks to before sitting
  depth: number;
  face: "S" | "E" | "W"; // behind a desk facing the camera, or in profile at a long table
  hands: [number, number] | null; // the typing hands' overlay, on the desk top
  box: [number, number, number]; // its cards' pile on the desk: centre x, the lowest box's bottom, depth
}

export interface Prop {
  id: string;
  frame: string;
  x: number;
  y: number;
  depth: number;
  anim?: string;
  block?: number[];
  role?: string;
  light?: string;
  board?: boolean;
  door?: boolean;
  mailbox?: boolean;
  gate?: boolean;
}

export interface Light {
  kind: string;
  x: number;
  y: number;
  r: number;
  a: number;
  lamp?: string;
  door?: string;
}

export interface OfficeMap {
  tile: number;
  cols: number;
  rows: number;
  width: number;
  height: number;
  walk: string[];
  board: { x: number; y: number; w: number; h: number; columns: number; depth: number };
  clock: { x: number; y: number };
  seats: Record<string, Seat>;
  props: Prop[];
  pois: {
    wonka_door: Tile; machine: Tile; sofa: Tile[]; sofa_seats: [number, number][]; board: Tile; mailbox: Tile;
    director_visit: Tile; wonka_visit: Tile; queue: Tile; room_door: Tile; belt: [number, number][]; candy: Tile; window: Tile;
    idle_areas: [number, number, number, number][]; // where the idle ones go: tile rectangles, inclusive
    corners: Tile[]; // corners of those areas to stand in
    armchair_seat: [number, number]; // the lounge's armchair, as a point to sit at
  };
  queue: [number, number, number, number]; // the waiting cards on the PM's desk: x, bottom, depth, piles
  lights: Light[];
}

export interface AnimDef { atlas: string; frames: string[]; fps: number; repeat: number; hop?: number[] }

/** A tile's standing point: its centre column, the feet a little above its bottom edge. */
export function tileFeet(t: Tile, tile = 16): [number, number] {
  return [t[0] * tile + 8, t[1] * tile + 13];
}

export function tileOf(x: number, y: number, tile = 16): Tile {
  return [Math.floor(x / tile), Math.floor((y - 1) / tile)];
}

/** Where to stand to reach someone at its place (to hand over a box, to talk): beside the chair, behind
 * the one at a long table, and the way to face it. */
export function besideSeat(walk: string[], seat: Seat): { tile: Tile; face: "S" | "N" | "W" | "E" } {
  const [x, y] = seat.stand;
  const order: Tile[] = seat.face === "E" ? [[x - 1, y], [x, y - 1], [x, y + 1]]
    : seat.face === "W" ? [[x + 1, y], [x, y - 1], [x, y + 1]]
    : [[x + 1, y], [x - 1, y], [x, y - 1]];
  const tile = order.find(([tx, ty]) => walk[ty]?.[tx] === "1") ?? order[0];
  const face = tile[0] > x ? "W" : tile[0] < x ? "E" : tile[1] < y ? "S" : "N";
  return { tile, face };
}
