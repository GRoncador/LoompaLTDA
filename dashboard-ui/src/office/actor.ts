// One character on the office floor: a sprite placed by its feet, a queue of actions (walk, face,
// sit, play, bubble, wait), what floats over it (gears, the "!" with its count, a bubble, the typing
// hands on the desk) and what it carries (a card's box, a note). Depth is the feet's row, so it passes
// in front of and behind furniture.

import Phaser from "phaser";
import type { AnimDef, Seat, Tile } from "./map";
import { tileFeet, tileOf } from "./map";
import { findPath, nearestWalkable } from "./pathfind";

export type Facing = "S" | "N" | "W" | "E";

export type Action =
  | { kind: "walk"; to: Tile; back?: boolean; pace?: number }
  | { kind: "walkPx"; to: [number, number]; pace?: number }
  | { kind: "face"; dir: Facing; back?: boolean }
  | { kind: "play"; anim: string; ms: number; icon?: string }
  | { kind: "pose"; anim: string }
  | { kind: "bubble"; icon: string; ms: number }
  | { kind: "sit"; back?: boolean }
  | { kind: "carry"; item: string | null } // a frame of the office atlas held in the hands
  | { kind: "wait"; ms: number }
  | { kind: "call"; fn: () => void }
  | { kind: "hide" }
  | { kind: "show"; at: Tile };

/** Priorities: a new action of a higher one interrupts idle life, never a conversation. */
export const PRIO = { idle: 0, celebrate: 1, handoff: 2, blocked: 3, wonka: 4 } as const;

interface Queued { a: Action; prio: number; talk: boolean }

const SPEED = 42; // px per second
/** Walking paces: the idle stroll calmly, whoever goes back to work hurries. */
export const PACE = { stroll: 0.55, hurry: 1.6 } as const;
const GROUP_W = 23; // a gear group's canvas (officeart/gears.py)
const OVERLAP = 2; // groups side by side share this many columns
const GEARS_ABOVE = 8; // the gears' canvas top, above the frame's top: the big gear just over the head
const BODY_H = 31; // the feet's row in a 32 px frame; 47 in the Wonka's 48

export function gearGroups(n: number): number[] {
  const out: number[] = Array(Math.floor(n / 3)).fill(3);
  if (n % 3) out.push(n % 3);
  return out;
}

export class Actor {
  x = 0;
  y = 0;
  facing: Facing = "S";
  seated = false;
  visible = true;
  tasks = 0;
  typing = false;
  napping = false;
  alert = 0;
  speedUp = 1;
  readonly sprite: Phaser.GameObjects.Sprite;
  private queue: Queued[] = [];
  private current: Queued | null = null;
  private elapsed = 0;
  private path: [number, number][] = [];
  private pose: string | null = null;
  private gears: Phaser.GameObjects.Sprite[] = [];
  private gearCount = -1;
  private hands: Phaser.GameObjects.Sprite | null = null;
  private icon: Phaser.GameObjects.Sprite;
  private timed: string | null = null; // a bubble shown for a while (talk, question)
  private timedUntil = 0;
  private digit: Phaser.GameObjects.Image;
  private item: Phaser.GameObjects.Image;
  private hop: number[] | null = null;
  private feetRow: number;

  constructor(
    private scene: Phaser.Scene,
    readonly key: string, // the role, or "wonka"
    private atlas: string,
    private anims: Record<string, AnimDef>,
    private walk: string[],
    readonly seat: Seat | null,
    private reduced: boolean,
  ) {
    this.feetRow = key === "wonka" ? 47 : BODY_H;
    this.sprite = scene.add.sprite(0, 0, atlas).setOrigin(0.5, 1);
    this.sprite.on(Phaser.Animations.Events.ANIMATION_UPDATE, (_a: unknown, frame: Phaser.Animations.AnimationFrame) => {
      this.hop = this.anims[this.sprite.anims.currentAnim?.key ?? ""]?.hop ?? null;
      this.sprite.setData("hopIndex", frame.index - 1);
    });
    this.icon = scene.add.sprite(0, 0, "office").setOrigin(0.5, 1).setVisible(false);
    this.digit = scene.add.image(0, 0, "office", "icons/digit_2").setOrigin(0, 1).setVisible(false);
    this.item = scene.add.image(0, 0, "office", "icons/envelope").setOrigin(0.5, 1).setVisible(false);
    if (seat?.hands) {
      this.hands = scene.add.sprite(seat.hands[0], seat.hands[1], "office", "icons/hands_type_0").setOrigin(0, 0).setVisible(false);
      this.hands.setDepth(seat.depth + 30);
    }
    if (seat) this.placeSeated();
  }

  // ------------------------------------------------------------------ queue

  /** Add actions; a higher priority than what runs now clears idle life (not a conversation). The
   * way back to the desk at the end of the queue goes: the new errand ends with its own. */
  enqueue(actions: Action[], prio: number = PRIO.idle, talk = false): void {
    const running = this.current;
    const isBack = (a: Action) => "back" in a && !!a.back;
    if (prio > PRIO.idle) {
      if (running && ((running.prio < prio && !running.talk) || (isBack(running.a) && !this.queue.length))) {
        this.current = null;
        this.path = [];
        this.pose = null;
      }
      this.queue = this.queue.filter((q) => q.prio >= prio || q.talk);
      while (this.queue.length && isBack(this.queue[this.queue.length - 1].a)) this.queue.pop();
    }
    for (const a of actions) this.queue.push({ a, prio, talk });
  }

  /** On an outing of its own (idle life), not an errand: a task calls it back. */
  get strolling(): boolean {
    const all = [this.current, ...this.queue].filter((q): q is Queued => q !== null);
    return all.length > 0 && all.every((q) => q.prio === PRIO.idle);
  }

  get busy(): boolean {
    return this.current !== null || this.queue.length > 0;
  }

  get idleFree(): boolean {
    return !this.busy && this.tasks === 0 && !this.napping && this.visible;
  }

  clear(): void {
    this.queue = [];
    this.current = null;
    this.path = [];
  }

  // ------------------------------------------------------------------ placement

  tile(): Tile {
    return tileOf(this.x, this.y);
  }

  placeSeated(): void {
    if (!this.seat) return;
    this.x = this.seat.x;
    this.y = this.seat.y;
    this.seated = true;
    this.facing = this.seat.face;
    this.pose = null;
  }

  placeAt(t: Tile): void {
    [this.x, this.y] = tileFeet(t);
    this.seated = false;
  }

  /** Hold a frame of the office atlas in the hands (a card's box, a note), or nothing. */
  carry(item: string | null): void {
    this.item.setVisible(!!item);
    if (item) this.item.setFrame(item);
  }

  /** A bubble over it for `ms`; between bubbles it shows its state's: the "!" or the Zzz. */
  bubble(icon: string | null, ms = 3000): void {
    this.timed = icon;
    this.timedUntil = this.scene.time.now + ms;
  }

  // ------------------------------------------------------------------ per frame

  update(dt: number): void {
    if (!this.current && this.queue.length) this.start(this.queue.shift()!);
    if (this.current) this.step(dt);
    this.speedUp = this.queue.length > 2 ? 2 : 1;
    this.render();
  }

  private start(q: Queued): void {
    this.current = q;
    this.elapsed = 0;
    const a = q.a;
    if (a.kind === "walk" || a.kind === "walkPx") {
      this.pose = null;
      if (this.seated) this.seated = false;
      const goal: [number, number] = a.kind === "walk" ? tileFeet(a.to) : a.to;
      const target = a.kind === "walk" ? a.to : tileOf(a.to[0], a.to[1]);
      const tiles = findPath(this.walk, nearestWalkable(this.walk, this.tile()), target) ?? [];
      this.path = tiles.map((t) => tileFeet(t));
      if (this.path.length) this.path[this.path.length - 1] = goal;
      else this.path = [goal];
      if (this.reduced) {
        [this.x, this.y] = goal;
        this.path = [];
      }
    } else if (a.kind === "face") {
      this.facing = a.dir;
    } else if (a.kind === "sit") {
      if (this.reduced) this.placeSeated();
    } else if (a.kind === "pose") {
      this.pose = a.anim;
    } else if (a.kind === "bubble") {
      this.bubble(a.icon, a.ms);
    } else if (a.kind === "carry") {
      this.carry(a.item);
    } else if (a.kind === "call") {
      a.fn();
    } else if (a.kind === "hide") {
      this.visible = false;
    } else if (a.kind === "show") {
      this.visible = true;
      this.placeAt(a.at);
    } else if (a.kind === "play") {
      this.pose = a.anim;
      if (a.icon) this.bubble(a.icon, a.ms);
    }
  }

  private step(dt: number): void {
    const a = this.current!.a;
    this.elapsed += dt * 1000;
    const done = () => {
      this.current = null;
    };
    switch (a.kind) {
      case "walk":
      case "walkPx": {
        let left = SPEED * this.speedUp * (a.pace ?? 1) * dt;
        while (left > 0 && this.path.length) {
          const [tx, ty] = this.path[0];
          const dx = tx - this.x, dy = ty - this.y;
          const d = Math.hypot(dx, dy);
          if (d > 0.01) this.facing = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "E" : "W") : dy > 0 ? "S" : "N";
          if (d <= left) {
            this.x = tx;
            this.y = ty;
            left -= d;
            this.path.shift();
          } else {
            this.x += (dx / d) * left;
            this.y += (dy / d) * left;
            left = 0;
          }
        }
        if (!this.path.length) done();
        break;
      }
      case "sit": {
        if (!this.seat) return done();
        // from the chair's tile into the seat: a short slide down behind the desk
        const dy = this.seat.y - this.y, dx = this.seat.x - this.x;
        const d = Math.hypot(dx, dy);
        const step = SPEED * dt;
        if (d <= step) {
          this.placeSeated();
          done();
        } else {
          this.x += (dx / d) * step;
          this.y += (dy / d) * step;
        }
        break;
      }
      case "play":
        if (this.elapsed >= a.ms) {
          this.pose = null;
          done();
        }
        break;
      case "bubble":
      case "wait":
        if (this.elapsed >= a.ms) done();
        break;
      default:
        done();
    }
  }

  private animKey(): string {
    const walking = this.current && (this.current.a.kind === "walk" || this.current.a.kind === "walkPx") && this.path.length;
    if (walking) return `${this.key}.walk_${this.facing}`;
    if (this.pose) return `${this.key}.${this.pose}`;
    const side = this.seated && this.seat && this.seat.face !== "S" ? this.seat.face : null;
    if (side) return `${this.key}.${this.napping ? "nap" : this.typing ? "work" : "idle"}_${side}`; // standing at a long table
    if (this.napping && this.seated) return `${this.key}.nap_S`;
    return `${this.key}.idle_${this.seated ? "S" : this.facing}`;
  }

  private render(): void {
    const s = this.sprite;
    s.setVisible(this.visible);
    if (!this.visible) {
      this.icon.setVisible(false);
      this.gears.forEach((g) => g.setVisible(false));
      this.hands?.setVisible(false);
      this.digit.setVisible(false);
      this.item.setVisible(false);
      return;
    }
    let key = this.animKey();
    if (!this.anims[key]) key = `${this.key}.idle_${this.facing === "N" ? "N" : "S"}`;
    if (s.anims.currentAnim?.key !== key) {
      s.play(key);
      this.hop = this.anims[key]?.hop ?? null;
    }
    // the legs keep time with the pace: slow when strolling, quick when hurrying
    const a = this.current?.a;
    s.anims.timeScale = a && (a.kind === "walk" || a.kind === "walkPx") ? a.pace ?? 1 : 1;
    const hopIndex = (s.getData("hopIndex") as number | undefined) ?? 0;
    const lift = this.hop ? this.hop[hopIndex] ?? 0 : 0;
    s.setPosition(Math.round(this.x), Math.round(this.y) + 1 + lift);
    // on the sofa the feet are on its seat, under its own base line: drawn over it
    const onSofa = this.pose === "sofa_S" || this.pose === "sit_S";
    const depth = this.seated && this.seat ? this.seat.depth : this.y + (onSofa ? 8 : 0);
    s.setDepth(depth);
    const top = Math.round(this.y) - this.feetRow;
    // gears over the head, groups of three then the rest, side by side
    const n = this.napping ? 0 : this.tasks;
    if (n !== this.gearCount) {
      this.gears.forEach((g) => g.destroy());
      this.gears = gearGroups(n).map((size, k) => {
        const g = this.scene.add.sprite(0, 0, "office").setOrigin(0, 0);
        g.play({ key: `gears.${size}`, startFrame: k % 4 });
        return g;
      });
      this.gearCount = n;
    }
    const total = GROUP_W * this.gears.length - OVERLAP * Math.max(0, this.gears.length - 1);
    this.gears.forEach((g, k) => {
      g.setPosition(Math.round(this.x) - Math.floor(total / 2) + k * (GROUP_W - OVERLAP), top - GEARS_ABOVE);
      g.setDepth(9000);
      g.setVisible(true);
    });
    if (this.hands) {
      const typing = this.typing && this.seated && !this.napping && !this.pose;
      this.hands.setVisible(typing);
      if (typing && this.hands.anims.currentAnim?.key !== "icons.hands_type") this.hands.play("icons.hands_type");
    }
    // the bubble: a timed one (talk, question), else the "!" (only the Diretor's) or the Zzz
    if (this.timed && this.scene.time.now >= this.timedUntil) this.timed = null;
    const want = this.timed ?? (this.alert > 0 ? "alert" : this.napping ? "zzz" : null);
    this.icon.setVisible(!!want);
    if (want && this.icon.anims.currentAnim?.key !== `icons.${want}`) this.icon.play(`icons.${want}`);
    const iconY = top + (this.gears.length ? -GEARS_ABOVE + 4 : 6);
    this.icon.setPosition(Math.round(this.x) + (this.gears.length ? 14 : 0), iconY).setDepth(9001);
    const showDigit = this.alert > 1 && this.icon.visible && this.icon.anims.currentAnim?.key === "icons.alert";
    this.digit.setVisible(showDigit);
    if (showDigit) {
      this.digit.setFrame(`icons/digit_${this.alert > 9 ? "plus" : this.alert}`);
      this.digit.setPosition(Math.round(this.x) + 3, iconY - 4).setDepth(9002);
    }
    if (this.item.visible) {
      // held in front: before the belly facing the camera, behind the back walking away, at the side in profile
      const dx = this.facing === "W" ? -8 : this.facing === "E" ? 8 : 0;
      this.item.setPosition(Math.round(this.x) + dx, Math.round(this.y) - (this.facing === "N" ? 10 : 5));
      this.item.setDepth(depth + (this.facing === "N" ? -0.5 : 0.5));
    }
  }

  destroy(): void {
    this.sprite.destroy();
    this.icon.destroy();
    this.digit.destroy();
    this.item.destroy();
    this.hands?.destroy();
    this.gears.forEach((g) => g.destroy());
  }
}
