// The office as art/office/officeart/scene.py lays it out (public/office/map.json, built by
// scripts/office_art.py): seats, furniture, points of interest, lights and the walking grid.

export type Tile = [number, number];

export interface Seat {
  x: number; // the frame's centre
  y: number; // the feet's row (frame row 31)
  stand: Tile; // the chair's tile: where a character walks to before sitting
  depth: number;
  hands: [number, number] | null; // the typing hands' overlay, on the desk top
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
  dock?: boolean;
}

export interface Light {
  kind: string;
  x: number;
  y: number;
  r: number;
  a: number;
  lamp?: string;
  screen?: string;
  door?: string;
}

export interface OfficeMap {
  tile: number;
  cols: number;
  rows: number;
  width: number;
  height: number;
  walk: string[];
  board: { x: number; y: number; w: number; h: number; columns: number };
  clock: { x: number; y: number };
  seats: Record<string, Seat>;
  props: Prop[];
  pois: {
    wonka_door: Tile; machine: Tile; sofa: Tile[]; sofa_seats: [number, number][]; board: Tile;
    mailbox: Tile; director_visit: Tile; wonka_visit: Tile; dock: Tile; belt: [number, number][]; candy: Tile; window: Tile;
  };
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
