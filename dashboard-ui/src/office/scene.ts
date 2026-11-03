import Phaser from "phaser";
import { Actor, PRIO, type Action, type Facing } from "./actor";
import { alerts, diff, ROLES, toSnap, type OfficeEvent, type Snap, type SnapInput } from "./choreo";
import { Lights } from "./lights";
import { besideSeat, type AnimDef, type OfficeMap } from "./map";
import { leave, visit } from "./wonka";

/**
 * The night office (docs/PLANO-ESCRITORIO.md): the art built by scripts/office_art.py into
 * public/office/, one Loompa per role at its desk, gears for the stories it works on, a box on the
 * desk for every card it holds, and the choreography from the difference between two snapshots of the
 * panel (choreo.ts): a card picked up at the PM's desk, carried to the next desk, taken to the
 * Diretor, shipped down the belt and out of the gate; notes to the mailbox, the lights, the Wonka's
 * visit. Idle Loompas have a life of their own; with reduced motion nobody strolls.
 */

const POSTIT = [0x94a3b8, 0x60a5fa, 0xfbbf24, 0xa78bfa, 0x34d399]; // TODO, SPEC, DEV, AWAITING, DONE
const CONFETTI = [0xf2c14e, 0xe0454c, 0x4fd1e8, 0x5fb04a, 0xa78bfa, 0xfb7185];
const BOX_STEP = 10; // a box on top of another (officeart/icons.py)
const PILE_MAX = 5; // boxes shown in one pile on a desk
const ERRAND_MS = 45_000; // a box not where it belongs after this goes there by itself

/** A card's box: where it stands (a role's desk, "queue" on the PM's desk, null while carried), who
 * carries it, and since when an errand is moving it (0: none). */
interface Box { story: string; kind: string; place: string | null; img: Phaser.GameObjects.Image; moving: number; carrier: Actor | null }

export interface Hover { role: string; x: number; y: number } // x, y in the canvas's pixels

/** The office fills the block it is in: the camera zooms the whole map in as far as it fits (any
 * size, fullscreen included) and centres it; what is left around it is the night's dark. */
export function fitCamera(scene: Phaser.Scene, w: number, h: number) {
  const cam = scene.cameras.main;
  const { width, height } = scene.scale.gameSize;
  cam.setSize(width, height);
  cam.setZoom(Math.max(0.25, Math.min(width / w, height / h)));
  cam.centerOn(w / 2, h / 2);
}

export interface OfficeInit {
  onSelect: (role: string) => void;
  onHover: (h: Hover | null) => void;
  reduced: boolean;
}

export class OfficeScene extends Phaser.Scene {
  private map!: OfficeMap;
  private animDefs!: Record<string, AnimDef>;
  private actors = new Map<string, Actor>();
  private wonka!: Actor;
  private visiting: number | null = null;
  private glow!: Lights;
  private props = new Map<string, Phaser.GameObjects.Sprite>();
  private board!: Phaser.GameObjects.Graphics;
  private clock!: Phaser.GameObjects.Graphics;
  private snap: Snap | null = null;
  private boxes = new Map<string, Box>();
  private tidyIn = 0;
  private pending: SnapInput | null = null;
  private ready = false;
  private reduced = false;
  private idleIn = 4;
  private sofa: (string | null)[] = []; // who sits in each of the sofa's places
  private onSelect: (role: string) => void = () => {};
  private onHover: (h: Hover | null) => void = () => {};

  constructor() {
    super("office");
  }

  init(data: OfficeInit) {
    this.onSelect = data.onSelect;
    this.onHover = data.onHover;
    this.reduced = data.reduced;
  }

  preload() {
    this.load.atlas("oompa", "/office/oompa.png", "/office/oompa.json");
    this.load.atlas("office", "/office/office.png", "/office/office.json");
    this.load.json("officeMap", "/office/map.json");
    this.load.json("officeAnims", "/office/anims.json");
    this.load.image("officeBg", "/office/bg.png");
  }

  create() {
    this.map = this.cache.json.get("officeMap");
    this.animDefs = this.cache.json.get("officeAnims");
    for (const [key, a] of Object.entries(this.animDefs)) {
      if (!this.anims.exists(key)) this.anims.create({ key, frames: a.frames.map((frame) => ({ key: a.atlas, frame })), frameRate: a.fps, repeat: a.repeat });
    }
    this.add.image(0, 0, "officeBg").setOrigin(0, 0).setDepth(-10);
    for (const p of this.map.props) {
      const s = this.add.sprite(p.x, p.y, "office", p.frame).setOrigin(0, 0).setDepth(p.depth);
      const stateDriven = p.door || p.gate || p.mailbox || p.anim === "props.wonka_door";
      if (p.anim && !stateDriven) s.play({ key: p.anim, startFrame: Math.floor(Math.random() * (this.animDefs[p.anim]?.frames.length ?? 1)) });
      this.props.set(p.id, s);
    }
    this.board = this.add.graphics().setDepth(this.map.board.depth);
    this.clock = this.add.graphics().setDepth(1);
    this.glow = new Lights(this, this.map.lights, this.map.width, this.map.height);
    for (const role of ROLES) {
      const a = new Actor(this, role, "oompa", this.animDefs, this.map.walk, this.map.seats[role] ?? null, this.reduced);
      a.sprite.setInteractive({ hitArea: new Phaser.Geom.Rectangle(6, 2, 20, 30), hitAreaCallback: Phaser.Geom.Rectangle.Contains, useHandCursor: true });
      a.sprite.on("pointerdown", () => this.onSelect(role));
      a.sprite.on("pointerover", () => this.onHover({ role, ...this.toScreen(a.x, a.y - 32) }));
      a.sprite.on("pointerout", () => this.onHover(null));
      this.actors.set(role, a);
    }
    this.wonka = new Actor(this, "wonka", "office", this.animDefs, this.map.walk, null, this.reduced);
    this.sofa = this.map.pois.sofa_seats.map(() => null);
    this.wonka.visible = false;
    this.drawClock();
    this.time.addEvent({ delay: 30_000, loop: true, callback: () => this.drawClock() });
    fitCamera(this, this.map.width, this.map.height);
    this.scale.on(Phaser.Scale.Events.RESIZE, () => fitCamera(this, this.map.width, this.map.height));
    this.ready = true;
    if (this.pending) this.sync(this.pending);
  }

  /** The stories a desk is at work on now, as the office shows them (one gear each). */
  storiesOf(role: string): string[] {
    return this.snap?.tasks[role] ?? [];
  }

  /** A point of the office in the canvas's own pixels (the camera zooms and centres the map). */
  private toScreen(x: number, y: number): { x: number; y: number } {
    const cam = this.cameras.main;
    return { x: (x - cam.worldView.x) * cam.zoom, y: (y - cam.worldView.y) * cam.zoom };
  }

  // ------------------------------------------------------------------ the panel's state

  sync(input: SnapInput) {
    if (!this.ready) {
      this.pending = input;
      return;
    }
    const next = toSnap(input);
    const events = diff(this.snap, next);
    const first = this.snap === null || this.snap.factory !== next.factory;
    if (first) {
      this.boxes.forEach((b) => b.img.destroy());
      this.boxes.clear();
    }
    this.snap = next;
    this.steady(next, first);
    for (const e of events) this.play(e);
    this.tidy();
  }

  /** What follows straight from the state: gears, typing, the Diretor's "!", the boxes, the
   * mailbox's flag, the board's post-its, the lights. */
  private steady(s: Snap, first: boolean) {
    // a new card's box appears on the PM's desk (a pickup event carries it from there), or, on the
    // first look, where it is
    for (const [story, place] of Object.entries(s.boxes)) {
      if (this.boxes.has(story)) continue;
      const img = this.add.image(0, 0, "office", `boxes/${s.kinds[story] ?? "feature"}`).setOrigin(0.5, 1);
      this.boxes.set(story, { story, kind: s.kinds[story] ?? "feature", place: first ? place : "queue", img, moving: 0, carrier: null });
    }
    for (const [role, a] of this.actors) {
      const had = a.tasks, hadAlert = a.alert;
      a.tasks = s.tasks[role]?.length ?? 0;
      a.typing = a.tasks > 0 && s.lightsOn;
      a.alert = role === "master" ? alerts(s) : 0;
      // a task (a block, for the Diretor) arrives while it strolls: back to the desk
      if ((a.tasks > had || a.alert > hadAlert) && a.strolling) {
        if (this.sofa.includes(role)) this.sofa[this.sofa.indexOf(role)] = null;
        a.enqueue(this.back(a), PRIO.handoff);
      }
    }
    const mailbox = this.props.get("mailbox");
    if (mailbox) {
      if (s.notes.length && mailbox.anims.currentAnim?.key !== "props.mailbox_up") mailbox.play("props.mailbox_up");
      if (!s.notes.length) mailbox.stop().setFrame("props/mailbox_down");
    }
    this.drawBoard(s.board);
    if (first) {
      this.glow.set(s.lightsOn, true);
      if (!s.lightsOn) for (const a of this.actors.values()) a.napping = true;
    }
  }

  private play(e: OfficeEvent) {
    // with the lights down the Loompas sleep through what little still happens
    const act = (r: string) => {
      const a = this.actors.get(r);
      return a && !a.napping ? a : undefined;
    };
    if (e.kind === "lights") return this.setLights(e.on);
    if (e.kind === "pickup") {
      const who = act(e.role);
      if (!who || e.role === "product_owner" || this.reduced) return this.put(e.story, e.role);
      this.errand(e.story, who);
      who.enqueue([
        { kind: "walk", to: this.map.pois.queue }, { kind: "face", dir: "N" }, this.take(who, e.story),
        ...this.toSeat(who), this.putAction(who, e.story, e.role),
      ], PRIO.handoff, true);
      return;
    }
    if (e.kind === "handoff") {
      const from = act(e.from), to = act(e.to);
      if (e.from === "master") {  // the founder answered: the box is fetched from the Diretor's desk
        if (!to || this.reduced) return this.put(e.story, e.to);
        this.errand(e.story, to);
        to.enqueue([
          { kind: "walk", to: this.map.pois.director_visit }, { kind: "face", dir: "N" },
          { kind: "call", fn: () => from?.bubble("talk", 1800) }, this.take(to, e.story),
          ...this.toSeat(to), this.putAction(to, e.story, e.to),
        ], PRIO.handoff, true);
        return;
      }
      if (!from || !to || this.reduced) {
        to?.bubble("talk", 2500);
        return this.put(e.story, e.to);
      }
      this.errand(e.story, from);
      from.enqueue([
        this.take(from, e.story), ...this.visitBeside(to, () => to.bubble("talk", 2600)),
        this.putAction(from, e.story, e.to), { kind: "bubble", icon: "talk", ms: 2600 }, ...this.back(from),
      ], PRIO.handoff, true);
      return;
    }
    if (e.kind === "blocked") {
      const who = act(e.role), boss = act("master");
      if (!who || this.reduced) return this.put(e.story, "master");
      this.errand(e.story, who);
      who.enqueue([
        this.take(who, e.story),
        { kind: "walk", to: this.map.pois.director_visit },
        { kind: "face", dir: "N" },
        this.putAction(who, e.story, "master"),
        { kind: "call", fn: () => boss?.bubble("talk", 2600) },
        { kind: "play", anim: "talk_N", ms: 2600 },
        ...this.back(who),
      ], PRIO.blocked, true);
      return;
    }
    if (e.kind === "note") {
      const who = act(e.role);
      if (!who || this.reduced) return;
      who.enqueue([
        { kind: "carry", item: "icons/envelope" },
        { kind: "walk", to: this.map.pois.mailbox },
        { kind: "face", dir: "E" },
        { kind: "wait", ms: 700 },
        { kind: "carry", item: null },
        ...this.back(who),
      ], PRIO.handoff);
      return;
    }
    if (e.kind === "done") return this.deliver(e.story, e.role, e.merged);
    if (e.kind === "gone") return this.drop(e.story);
    if (e.kind === "sprint_closed") {
      for (const a of this.actors.values()) a.enqueue([{ kind: "play", anim: "celebrate_S", ms: 2400 }], PRIO.celebrate);
      this.confetti();
      return;
    }
    if (e.kind === "wonka_in" && this.visiting === null) {
      this.visiting = e.id;
      const working = Object.entries(this.snap?.tasks ?? {}).filter(([, ids]) => ids.length).map(([r]) => r);
      this.wonka.enqueue([...visit(this.map, working, this.wonkaHooks()), { kind: "call", fn: () => (this.visiting = null) }], PRIO.wonka);
      return;
    }
    if (e.kind === "wonka_out" && this.visiting === e.id && this.wonka.visible) {
      this.wonka.clear();
      this.wonka.enqueue([...leave(this.map, this.wonkaHooks()), { kind: "call", fn: () => (this.visiting = null) }], PRIO.wonka);
    }
  }

  private wonkaHooks() {
    return {
      onDoor: (open: boolean) => this.wonkaDoor(open),
      onTalkDiretor: () => this.actors.get("master")?.bubble("talk", 2500),
      onStop: (role: string | null) => role && this.actors.get(role)?.bubble("talk", 2200),
    };
  }

  /** Walk to the tile beside another Loompa's place, turn to it and run `onArrive`. */
  private visitBeside(to: Actor, onArrive: () => void): Action[] {
    const spot = to.seat ? besideSeat(this.map.walk, to.seat) : { tile: to.tile(), face: "S" as Facing };
    return [{ kind: "walk", to: spot.tile }, { kind: "face", dir: spot.face }, { kind: "call", fn: onArrive }];
  }

  /** Back to the desk and sit down: dropped when a new errand comes first (it ends with its own). */
  private back(a: Actor): Action[] {
    return this.toSeat(a).map((x) => ({ ...x, back: true }) as Action);
  }

  /** To the desk and sit down, as part of an errand (the box is put on the desk after). */
  private toSeat(a: Actor): Action[] {
    if (!a.seat) return [];
    return [{ kind: "walk", to: a.seat.stand }, { kind: "face", dir: a.seat.face }, { kind: "sit" }];
  }

  // ------------------------------------------------------------------ the boxes

  /** A box is on its way: `a` will carry it, so it stays where it is until `a` takes it (and goes
   * where it belongs by itself if `a` drops the errand). */
  private errand(story: string, a: Actor) {
    const b = this.boxes.get(story);
    if (!b) return;
    b.moving = this.time.now;
    b.carrier = a;
  }

  /** Take a box into the hands, from wherever it stands. */
  private take(a: Actor, story: string): Action {
    return {
      kind: "call", fn: () => {
        const b = this.boxes.get(story);
        if (!b) return;
        this.errand(story, a);
        b.place = null;
        a.carry(`boxes/${b.kind}`);
        this.tidy();
      },
    };
  }

  private putAction(a: Actor, story: string, place: string): Action {
    return { kind: "call", fn: () => { a.carry(null); this.put(story, place); } };
  }

  /** Stand a box on a desk ("queue": the PM's); the errand that moved it is over, unless it goes on
   * (a delivery waiting for the Deployer to ship it). */
  private put(story: string, place: string, goesOn = false) {
    const b = this.boxes.get(story);
    if (!b) return;
    b.place = place;
    b.carrier = null;
    b.moving = goesOn ? this.time.now : 0;
    this.tidy();
  }

  /** A box out of the sprint without a delivery: it fades where it is. */
  private drop(story: string) {
    const b = this.boxes.get(story);
    if (!b) return;
    this.boxes.delete(story);
    if (this.reduced) return void b.img.destroy();
    this.tweens.add({ targets: b.img, alpha: 0, y: b.img.y - 6, duration: 700, onComplete: () => b.img.destroy() });
  }

  /** A delivered card. Merged, its box goes to the Deployer (fetched from the Diretor's desk if it
   * waited there), down the belt and out of the gate, and the Deployer celebrates; else whoever had it
   * celebrates and the box fades. */
  private deliver(story: string, from: string, merged: boolean) {
    const who = this.actors.get(from), dep = this.actors.get("deployer");
    const b = this.boxes.get(story);
    if (!merged || !b || this.reduced || !dep || dep.napping) {
      if (who && !who.napping) who.enqueue([{ kind: "play", anim: "celebrate_S", ms: 1500 }], PRIO.celebrate);
      return this.drop(story);
    }
    const carrier = from === "deployer" || from === "master" || !who || who.napping ? dep : who;
    this.errand(story, carrier);
    const ship: Action[] = [
      this.take(dep, story), { kind: "wait", ms: 300 }, { kind: "call", fn: () => { dep.carry(null); this.ship(story); } },
      { kind: "play", anim: "celebrate_S", ms: 1500 },
    ];
    if (from === "deployer") return dep.enqueue(ship, PRIO.handoff, true);
    if (from === "master" || !who || who.napping) {
      dep.enqueue([
        { kind: "walk", to: this.map.pois.director_visit }, { kind: "face", dir: "N" }, this.take(dep, story),
        ...this.toSeat(dep), { kind: "call", fn: () => { dep.carry(null); this.put(story, "deployer", true); } }, ...ship,
      ], PRIO.handoff, true);
      return;
    }
    who.enqueue([
      this.take(who, story), ...this.visitBeside(dep, () => dep.bubble("talk", 1800)),
      { kind: "call", fn: () => { who.carry(null); this.put(story, "deployer", true); dep.enqueue(ship, PRIO.handoff, true); } },
      ...this.back(who),
    ], PRIO.handoff, true);
  }

  /** The box runs down the belt to the left wall, the gate's shutter goes up and takes it. */
  private ship(story: string) {
    const b = this.boxes.get(story);
    if (!b) return;
    this.boxes.delete(story);
    const [[x0, y], [x1]] = this.map.pois.belt;
    b.img.setPosition(x0, y).setDepth(y + 6).setVisible(true);
    const gate = this.props.get("gate");
    this.time.delayedCall(2600, () => gate?.play("props.gate_open"));
    this.tweens.add({
      targets: b.img, x: x1 + 4, duration: 3600, ease: "Linear",
      onComplete: () => {
        this.tweens.add({ targets: b.img, alpha: 0, duration: 250, onComplete: () => b.img.destroy() });
        this.time.delayedCall(900, () => gate?.playReverse("props.gate_open"));
      },
    });
  }

  /** Every box where it belongs: on its desk's pile, in order; one whose errand never ended (the
   * carrier fell asleep, the lights went down) goes there by itself, and one out of the sprint goes. */
  private tidy() {
    const target = this.snap?.boxes ?? {};
    const now = this.time.now;
    for (const b of [...this.boxes.values()]) {
      if (b.moving) {
        const dropped = b.carrier !== null && !b.carrier.busy; // its errand was cut short
        if (!dropped && now - b.moving < ERRAND_MS) continue;
        b.carrier?.carry(null);
        b.carrier = null;
        b.moving = 0;
      }
      if (!(b.story in target)) {
        this.boxes.delete(b.story);
        b.img.destroy();
      } else {
        b.place = target[b.story];
      }
    }
    const piles = new Map<string, Box[]>();
    for (const b of this.boxes.values()) {
      b.img.setVisible(b.place !== null);
      if (b.place !== null) (piles.get(b.place) ?? piles.set(b.place, []).get(b.place)!).push(b);
    }
    for (const [place, list] of piles) {
      if (place === "queue") {
        const [qx, qy, depth, n] = this.map.queue;
        list.forEach((b, i) => {
          const level = Math.floor(i / n);
          b.img.setVisible(level < PILE_MAX - 1);
          b.img.setPosition(qx + (i % n) * 14, qy - level * BOX_STEP).setDepth(depth + level * 0.01);
        });
        continue;
      }
      const spot = this.map.seats[place]?.box;
      if (!spot) continue;
      list.forEach((b, i) => {
        b.img.setVisible(i < PILE_MAX);
        b.img.setPosition(spot[0], spot[1] - i * BOX_STEP).setDepth(spot[2] + i * 0.01);
      });
    }
  }

  private setLights(on: boolean) {
    this.glow.set(on);
    const actors = [...this.actors.values()];
    if (!on) {
      // as many as the sofa seats nap on it (the idle ones first), the rest at their desk; the
      // Zzz starts when each one is in place
      const order = actors.filter((a) => a.key !== "master").sort((a, b) => a.tasks - b.tasks);
      this.sofa = this.map.pois.sofa_seats.map(() => null);
      for (const a of [this.actors.get("master")!, ...order]) {
        a.clear();
        a.carry(null);
        const i = this.sofa.indexOf(null);
        const nap: Action = { kind: "call", fn: () => (a.napping = true) };
        if (a.key !== "master" && i >= 0 && !this.reduced) {
          this.sofa[i] = a.key;
          a.enqueue([{ kind: "walkPx", to: this.map.pois.sofa_seats[i] }, { kind: "face", dir: "S" }, nap, { kind: "pose", anim: "sofa_S" }], PRIO.blocked);
        } else if (a.seated || this.reduced) {
          if (this.reduced) a.placeSeated();
          a.napping = true;
        } else {
          a.enqueue([...this.back(a), nap], PRIO.blocked);
        }
      }
    } else {
      for (const a of actors) {
        a.napping = false;
        if (this.sofa.includes(a.key)) a.enqueue(this.back(a), PRIO.blocked);
      }
      this.sofa = this.map.pois.sofa_seats.map(() => null);
    }
    for (const b of this.boxes.values()) {  // what was in the hands goes where it belongs
      if (!b.carrier) continue;
      b.carrier = null;
      b.moving = 0;
    }
    this.tidy();
  }

  // ------------------------------------------------------------------ props driven by events

  private wonkaDoor(open: boolean) {
    const door = this.props.get("door_wonka");
    if (!door) return;
    if (open) door.play("props.wonka_door");
    else door.playReverse("props.wonka_door");
    this.glow.door(open);
  }

  private confetti() {
    if (this.reduced) return;
    for (let i = 0; i < 48; i++) {
      const x = 20 + Math.random() * (this.map.width - 40);
      const bit = this.add.rectangle(x, -4, 2, 2, CONFETTI[i % CONFETTI.length]).setDepth(9600);
      this.tweens.add({
        targets: bit, y: 60 + Math.random() * (this.map.height - 80), x: x + (Math.random() - 0.5) * 40,
        duration: 1400 + Math.random() * 900, ease: "Quad.easeIn", onComplete: () => bit.destroy(),
      });
    }
  }

  private drawBoard(counts: number[]) {
    const b = this.map.board;
    const colW = Math.floor(b.w / b.columns);
    const perRow = Math.floor((colW - 2) / 6);
    const rows = Math.floor((b.h - 2) / 6);
    this.board.clear();
    counts.slice(0, b.columns).forEach((n, c) => {
      for (let k = 0; k < Math.min(n, perRow * rows); k++) {
        this.board.fillStyle(POSTIT[c % POSTIT.length], 1);
        this.board.fillRect(b.x + c * colW + 3 + (k % perRow) * 6, b.y + 3 + Math.floor(k / perRow) * 6, 4, 4);
      }
    });
  }

  private drawClock() {
    const { x, y } = this.map.clock;
    const now = new Date();
    const m = (now.getMinutes() / 60) * Math.PI * 2, h = ((now.getHours() % 12) / 12) * Math.PI * 2 + m / 12;
    this.clock.clear();
    this.clock.lineStyle(1, 0x212121, 1);
    this.clock.lineBetween(x, y, Math.round(x + Math.sin(m) * 4), Math.round(y - Math.cos(m) * 4));
    this.clock.lineBetween(x, y, Math.round(x + Math.sin(h) * 3), Math.round(y - Math.cos(h) * 3));
  }

  // ------------------------------------------------------------------ per frame

  update(_time: number, delta: number) {
    if (!this.ready) return;
    const dt = Math.min(delta, 100) / 1000;
    for (const a of this.actors.values()) a.update(dt);
    this.wonka.update(dt);
    this.roomDoor();
    this.idleLife(dt);
    this.tidyIn -= dt;
    if (this.tidyIn <= 0) {
      this.tidyIn = 1;
      this.tidy();
    }
  }

  /** The door of the Diretor's room, in its front wall, opens while someone is at it. */
  private roomDoor() {
    const wall = this.props.get("room_wall");
    if (!wall) return;
    const [tx, ty] = this.map.pois.room_door, t = this.map.tile;
    const cx = tx * t + 8;
    const near = [...this.actors.values(), this.wonka].some((a) => a.visible && Math.abs(a.x - cx) < 14 && a.y > (ty - 2) * t && a.y < (ty + 2) * t);
    wall.setFrame(near ? "props/room_wall_1" : "props/room_wall_0");
  }

  /** Now and then an idle Loompa gets up: the chocolate machine, the sofa, the window, the sweets,
   * or a chat with another idle one; then back to the desk. */
  private idleLife(dt: number) {
    if (this.reduced || !this.snap?.lightsOn) return;
    this.idleIn -= dt;
    if (this.idleIn > 0) return;
    this.idleIn = 5 + Math.random() * 7;
    // a sofa place is free again once whoever took it is busy with something else
    this.sofa = this.sofa.map((k) => (k && this.actors.get(k)?.strolling ? k : null));
    const free = [...this.actors.values()].filter((a) => a.idleFree && a.seated && a.alert === 0);
    if (!free.length) return;
    const a = free[Math.floor(Math.random() * free.length)];
    const p = this.map.pois;
    const pick = Math.random();
    let outing: Action[];
    if (pick < 0.25) {
      outing = [{ kind: "walk", to: p.machine }, { kind: "face", dir: "N" }, { kind: "wait", ms: 2800 }];
    } else if (pick < 0.45) {
      const i = this.sofa.findIndex((s) => s === null);
      if (i < 0) return;
      this.sofa[i] = a.key;
      outing = [
        { kind: "walkPx", to: p.sofa_seats[i] }, { kind: "face", dir: "S" }, { kind: "play", anim: "sit_S", ms: 6000 + Math.random() * 4000 },
        { kind: "call", fn: () => (this.sofa[i] = null) },
      ];
    } else if (pick < 0.6) {
      outing = [{ kind: "walk", to: p.window }, { kind: "face", dir: "N" }, { kind: "wait", ms: 3200 }];
    } else if (pick < 0.75) {
      outing = [{ kind: "walk", to: p.candy }, { kind: "face", dir: "N" }, { kind: "wait", ms: 1600 }];
    } else {
      const other = free.filter((b) => b !== a)[0];
      if (!other) return;
      outing = [...this.visitBeside(other, () => other.bubble("talk", 3000)), { kind: "bubble", icon: "talk", ms: 3000 }];
    }
    a.enqueue([...outing, ...this.back(a)], PRIO.idle);
  }
}
