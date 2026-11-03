// A* on the office's walking grid (40 x 24, 4 directions). The start and the goal may be blocked
// tiles: a character leaves a chair and walks to one.

import type { Tile } from "./map";

export function walkable(walk: string[], [x, y]: Tile): boolean {
  return y >= 0 && y < walk.length && x >= 0 && x < walk[0].length && walk[y][x] === "1";
}

/** The tiles from `from` (excluded) to `to` (included), or null when there is no way. */
export function findPath(walk: string[], from: Tile, to: Tile): Tile[] | null {
  const w = walk[0].length;
  const key = (x: number, y: number) => y * w + x;
  const goal = key(to[0], to[1]);
  if (key(from[0], from[1]) === goal) return [];
  const open: { k: number; f: number }[] = [{ k: key(from[0], from[1]), f: 0 }];
  const g = new Map<number, number>([[key(from[0], from[1]), 0]]);
  const came = new Map<number, number>();
  const h = (k: number) => Math.abs((k % w) - to[0]) + Math.abs(Math.floor(k / w) - to[1]);
  while (open.length) {
    let best = 0;
    for (let i = 1; i < open.length; i++) if (open[i].f < open[best].f) best = i;
    const { k } = open.splice(best, 1)[0];
    if (k === goal) {
      const path: Tile[] = [];
      for (let c = goal; c !== key(from[0], from[1]); c = came.get(c)!) path.push([c % w, Math.floor(c / w)]);
      return path.reverse();
    }
    const x = k % w, y = Math.floor(k / w);
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nx = x + dx, ny = y + dy, nk = key(nx, ny);
      if (ny < 0 || ny >= walk.length || nx < 0 || nx >= w) continue;
      if (nk !== goal && !walkable(walk, [nx, ny])) continue;
      const cost = (g.get(k) ?? 0) + 1;
      if (cost < (g.get(nk) ?? Infinity)) {
        g.set(nk, cost);
        came.set(nk, k);
        const f = cost + h(nk);
        const at = open.findIndex((o) => o.k === nk);
        if (at >= 0) open[at].f = f;
        else open.push({ k: nk, f });
      }
    }
  }
  return null;
}

/** The walkable tile nearest to `t` (itself when it is walkable), for a goal that has none. */
export function nearestWalkable(walk: string[], t: Tile): Tile {
  if (walkable(walk, t)) return t;
  for (let r = 1; r < 6; r++) {
    for (const [dx, dy] of [[0, r], [0, -r], [r, 0], [-r, 0], [r, r], [-r, r], [r, -r], [-r, -r]]) {
      const c: Tile = [t[0] + dx, t[1] + dy];
      if (walkable(walk, c)) return c;
    }
  }
  return t;
}
