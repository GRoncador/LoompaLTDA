import Phaser from "phaser";
import { Actor, PACE, PRIO, type Action, type Facing } from "./actor";
import { alerts, diff, ROLES, toSnap, type OfficeEvent, type Snap, type SnapInput } from "./choreo";
import { Lights } from "./lights";
import { besideSeat, type AnimDef, type OfficeMap, type Tile } from "./map";
import { BEAT, leave, round, visit } from "./wonka";

/**
 * The night office (docs/PLANO-ESCRITORIO.md): the art built by scripts/office_art.py into
 * public/office/, one Loompa per role at its desk, gears for the stories it works on, a box on the
 * desk for every card it holds, and the choreography from the difference between two snapshots of the
 * panel (choreo.ts): a card picked up at the PM's desk, carried to the next desk, taken to the
 * Diretor, shipped down the belt and out of the gate; notes to the mailbox, the lights, the Wonka's
 * visit. Only who works stays at a desk: the idle ones live in the lounge and along the right and
 * bottom edges of the office, and hurry back when work comes (the Product Owner, the Product Manager,
 * the Diretor and the Deployer keep to their desks and only go out for a short while); with reduced
 * motion nobody strolls.
 */

// the real Kanban's column colours: grey, blue, purple, amber, green (TODO, SPEC, DEV, AWAITING, DONE)
const POSTIT = [0x94a3b8, 0x60a5fa, 0xa78bfa, 0xfbbf24, 0x34d399];
const CONFETTI = [0xf2c14e, 0xe0454c, 0x4fd1e8, 0x5fb04a, 0xa78bfa, 0xfb7185];
const BOX_STEP = 10; // a box on top of another (officeart/icons.py)
const PILE_MAX = 5; // boxes shown in one pile on a desk
const ERRAND_MS = 45_000; // a box not where it belongs after this goes there by itself
const DIM_AFTER_MS = 60_000; // a quiet minute before the lights go down
const AT_DESK = new Set(["product_owner", "product_manager", "master", "deployer"]); // their desk is their place, idle or not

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
  private visiting = false; // the Wonka is in the office: he leaves only when no investigation runs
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
  private armchair: string | null = null; // who sits in the lounge's armchair
  private zone: Tile[] = []; // the tiles the idle ones walk on
  private zoneSet = new Set<string>();
  private boardShown: number[] | null = null; // the post-its as the Product Owner last put them up
  private boardTrip = 0; // since when the Product Owner is on the way to the board (0: not)
  private dimming: Phaser.Time.TimerEvent | null = null; // the lights going down after a quiet minute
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
    const walls = this.map.props.filter((p) => p.id === "room_wall").map((p) => ({
      x: p.x, top: p.y, width: this.textures.getFrame("office", p.frame)?.width ?? 0, depth: p.depth,
    }));
    this.glow = new Lights(this, this.map.lights, this.map.width, this.map.height, walls);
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
    for (const [x0, y0, x1, y1] of this.map.pois.idle_areas) {
      for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
        if (this.map.walk[y]?.[x] !== "1" || this.zoneSet.has(`${x},${y}`)) continue;
        this.zone.push([x, y]);
        this.zoneSet.add(`${x},${y}`);
      }
    }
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
      // a model call in flight is work too, with or without a story (a meeting's turn): a gear and the desk
      const calling = s.calling.includes(role);
      a.tasks = Math.max(s.tasks[role]?.length ?? 0, calling ? 1 : 0);
      a.typing = a.tasks > 0;
      a.alert = role === "master" ? alerts(s) : 0;
      // a task (a block, for the Diretor) arrives while it is idle: it hurries back to the desk
      if ((a.tasks > had || a.alert > hadAlert) && a.strolling) {
        this.leaveSeat(role);
        a.enqueue(this.back(a, PACE.hurry), PRIO.handoff);
      }
      // on the first look, the idle ones are already out in the lounge and round the edges
      if (first && s.lightsOn && !this.reduced && a.tasks === 0 && a.alert === 0 && !AT_DESK.has(role)) {
        const t = this.zoneTile(false);
        if (t) a.placeAt(t);
      }
    }
    const mailbox = this.props.get("mailbox");
    if (mailbox) {
      if (s.unread && mailbox.anims.currentAnim?.key !== "props.mailbox_up") mailbox.play("props.mailbox_up");
      if (!s.unread) mailbox.stop().setFrame("props/mailbox_down");
    }
    // the cards move on the office's Kanban only when the Product Owner goes to the board (boardRound)
    if (first || this.reduced || !this.boardShown) this.showBoard(s.board);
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
    if (e.kind === "lights") return this.lightsTo(e.on);
    if (e.kind === "pickup") {
      const who = act(e.role);
      if (!who || e.role === "product_owner" || this.reduced) return this.put(e.story, e.role);
      this.errand(e.story, who);
      this.leaveSeat(e.role);
      who.enqueue([
        { kind: "walk", to: this.map.pois.queue, pace: PACE.hurry }, { kind: "face", dir: "N" }, this.take(who, e.story),
        ...this.toSeat(who, PACE.hurry), this.putAction(who, e.story, e.role),
      ], PRIO.handoff, true);
      return;
    }
    if (e.kind === "handoff") {
      const from = act(e.from), to = act(e.to);
      if (e.from === "master") {  // the founder answered: the box is fetched from the Diretor's desk
        if (!to || this.reduced) return this.put(e.story, e.to);
        this.errand(e.story, to);
        this.leaveSeat(e.to);
        to.enqueue([
          { kind: "walk", to: this.map.pois.director_visit, pace: PACE.hurry }, { kind: "face", dir: "N" },
          { kind: "call", fn: () => from?.bubble("talk", 1800) }, this.take(to, e.story),
          ...this.toSeat(to, PACE.hurry), this.putAction(to, e.story, e.to),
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
        this.putAction(from, e.story, e.to), { kind: "bubble", icon: "talk", ms: 2600 }, ...this.home(from),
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
        ...this.home(who),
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
        ...this.home(who),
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
    if (e.kind === "wonka_in" && !this.visiting) {
      this.visiting = true;
      this.wonka.enqueue([...visit(this.map, this.working(), this.wonkaHooks()), this.wonkaNext()], PRIO.wonka);
      return;
    }
    // the report is out: he leaves only when no other investigation still runs (the snapshot is
    // already the new one here)
    if (e.kind === "wonka_out" && this.visiting && !(this.snap?.wonka.length)) {
      this.wonka.clear();
      this.wonka.enqueue([...leave(this.map, this.wonkaHooks()), { kind: "call", fn: () => (this.visiting = false) }], PRIO.wonka);
    }
  }

  private working(): string[] {
    return Object.entries(this.snap?.tasks ?? {}).filter(([, ids]) => ids.length).map(([r]) => r);
  }

  /** At the end of a round: another one while an investigation runs, else the report and out
   * (the report may have come while he walked, without its own event reaching him). */
  private wonkaNext(): Action {
    return {
      kind: "call",
      fn: () => {
        if (!this.visiting) return;
        if (this.snap?.wonka.length) {
          this.wonka.enqueue([...round(this.map, this.working(), this.wonkaHooks()), this.wonkaNext()], PRIO.wonka);
        } else {
          this.wonka.enqueue([...leave(this.map, this.wonkaHooks()), { kind: "call", fn: () => (this.visiting = false) }], PRIO.wonka);
        }
      },
    };
  }

  private wonkaHooks() {
    return {
      onDoor: (open: boolean) => this.wonkaDoor(open),
      onTalkDiretor: () => this.actors.get("master")?.bubble("talk", BEAT.talk),
      onStop: (role: string | null) => role && this.actors.get(role)?.bubble("talk", BEAT.chat),
    };
  }

  /** Walk to the tile beside another Loompa's place, turn to it and run `onArrive`. */
  private visitBeside(to: Actor, onArrive: () => void): Action[] {
    const spot = to.seat ? besideSeat(this.map.walk, to.seat) : { tile: to.tile(), face: "S" as Facing };
    return [{ kind: "walk", to: spot.tile }, { kind: "face", dir: spot.face }, { kind: "call", fn: onArrive }];
  }

  /** Back to the desk and sit down: dropped when a new errand comes first (it ends with its own). */
  private back(a: Actor, pace?: number): Action[] {
    return this.toSeat(a, pace).map((x) => ({ ...x, back: true }) as Action);
  }

  /** After an errand: back to the desk if it works there (or always has its place there); the idle
   * ones go on with their life. Decided when the errand ends, not when it starts: work that came in
   * the meantime left the Worker standing in a corner with its gear (Founder, 03/11). */
  private home(a: Actor): Action[] {
    return [{ kind: "call", fn: () => { if (this.belongsAtDesk(a)) a.enqueue(this.back(a), PRIO.handoff); } }];
  }

  private belongsAtDesk(a: Actor): boolean {
    return a.tasks > 0 || a.alert > 0 || AT_DESK.has(a.key);
  }

  /** The rule, checked every second whatever path led here: who works, and isn't on its way
   * somewhere, sits at its desk; an idle walk or seat gives way to the work. */
  private keepAtWork() {
    if (this.reduced || !this.glow.on) return;
    for (const a of this.actors.values()) {
      const working = a.tasks > 0 || a.alert > 0;
      if (a.napping || !a.visible || a.seated || !a.seat) continue;
      if (working ? a.busy && !a.strolling : a.busy || !AT_DESK.has(a.key)) continue;
      this.leaveSeat(a.key);
      a.enqueue(this.back(a, working ? PACE.hurry : undefined), PRIO.handoff);
    }
  }

  /** To the desk and sit down, as part of an errand (the box is put on the desk after). */
  private toSeat(a: Actor, pace?: number): Action[] {
    if (!a.seat) return [];
    return [{ kind: "walk", to: a.seat.stand, pace }, { kind: "face", dir: a.seat.face }, { kind: "sit" }];
  }

  /** To a sofa place always from the front: first the tile before it, then into the seat. The
   * seat's own tile is under the sofa, and a path ending there came from behind (Founder, 08/11). */
  private toSofa(i: number, pace?: number): Action[] {
    const front = this.map.pois.sofa[i];
    return [...(front ? [{ kind: "walk", to: front, pace } as Action] : []), { kind: "walkPx", to: this.map.pois.sofa_seats[i], pace }];
  }

  /** Whoever gets up from the sofa or the armchair frees the place. */
  private leaveSeat(role: string) {
    this.sofa = this.sofa.map((k) => (k === role ? null : k));
    if (this.armchair === role) this.armchair = null;
  }

  /** A random tile of the idle areas; with `pair`, one whose right neighbour is in them too (a chat). */
  private zoneTile(pair: boolean): Tile | null {
    const pool = pair ? this.zone.filter(([x, y]) => this.zoneSet.has(`${x + 1},${y}`)) : this.zone;
    return pool.length ? ([...pool[Math.floor(Math.random() * pool.length)]] as Tile) : null;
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
      ...this.home(who),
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
    // once each way: a looping shutter opened and closed without end after every delivery
    this.time.delayedCall(2600, () => gate?.play({ key: "props.gate_open", repeat: 0 }));
    this.tweens.add({
      targets: b.img, x: x1 + 4, duration: 3600, ease: "Linear",
      onComplete: () => {
        this.tweens.add({ targets: b.img, alpha: 0, duration: 250, onComplete: () => b.img.destroy() });
        this.time.delayedCall(900, () => gate?.playReverse({ key: "props.gate_open", repeat: 0 }));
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

  /** The lights follow the activity, but go down only after a quiet minute: a meeting has short gaps
   * between its calls, and the office shouldn't blink through them. */
  private lightsTo(on: boolean) {
    this.dimming?.remove();
    this.dimming = null;
    if (on) {
      if (!this.glow.on) this.setLights(true);
      return;
    }
    this.dimming = this.time.delayedCall(DIM_AFTER_MS, () => {
      this.dimming = null;
      if (!this.snap?.lightsOn) this.setLights(false);
    });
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
          a.enqueue([...this.toSofa(i), { kind: "face", dir: "S" }, nap, { kind: "pose", anim: "sofa_S" }], PRIO.blocked);
        } else if (a.seated || this.reduced) {
          if (this.reduced) a.placeSeated();
          a.napping = true;
        } else {
          a.enqueue([...this.back(a), nap], PRIO.blocked);
        }
      }
    } else {
      for (const a of actors) {  // who works (or keeps a desk) goes back; the idle ones wake where they are
        a.napping = false;
        if (this.sofa.includes(a.key) && (a.tasks > 0 || a.alert > 0 || AT_DESK.has(a.key))) {
          this.leaveSeat(a.key);
          a.enqueue(this.back(a, PACE.hurry), PRIO.blocked);
        }
      }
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

  private showBoard(counts: number[]) {
    this.drawBoard(counts);
    this.boardShown = [...counts];
  }

  /** The Kanban on the wall is the Product Owner's: when the cards have moved, it walks to the board,
   * moves the post-its, and goes back to its desk. */
  private boardRound() {
    const s = this.snap, po = this.actors.get("product_owner");
    if (!s || !po || !this.boardShown || s.board.join() === this.boardShown.join()) return;
    if (this.boardTrip && this.time.now - this.boardTrip < ERRAND_MS * 2) return;
    if (po.napping || !this.glow.on) return;
    this.boardTrip = this.time.now;
    this.leaveSeat(po.key);
    po.enqueue([
      { kind: "walk", to: this.map.pois.board }, { kind: "face", dir: "N" }, { kind: "wait", ms: 1200 },
      { kind: "call", fn: () => { this.showBoard(this.snap?.board ?? []); this.boardTrip = 0; } },
      { kind: "wait", ms: 500 }, ...this.back(po),
    ], PRIO.handoff);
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
      this.boardRound();
      this.keepAtWork();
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

  /** The idle ones keep out of the way of those at work: they sit on the sofa or in the armchair for
   * a while (up to five minutes), chat with another idle one, stand in a corner, get a chocolate, or
   * stroll calmly round the lounge and the right and bottom edges of the office. The Product Owner,
   * the Product Manager, the Diretor and the Deployer stay at their desks and only now and then go out
   * for a short while. An idle one never involves one at work. */
  private idleLife(dt: number) {
    if (this.reduced || !this.glow.on) return;
    this.idleIn -= dt;
    if (this.idleIn > 0) return;
    this.idleIn = 1;
    // a seat is free again once whoever took it is off doing something else
    const sitting = (k: string | null) => (k && this.actors.get(k)?.strolling ? k : null);
    this.sofa = this.sofa.map(sitting);
    this.armchair = sitting(this.armchair);
    const free = [...this.actors.values()].filter((a) => a.idleFree && a.alert === 0);
    for (const a of free) {
      if (a.busy) continue; // a chat may have taken it already
      if (Math.random() > (AT_DESK.has(a.key) ? 0.01 : 0.5)) continue; // not all at once; the desk ones seldom
      a.enqueue(this.outing(a, free.filter((b) => !AT_DESK.has(b.key))), PRIO.idle);
    }
  }

  private outing(a: Actor, free: Actor[]): Action[] {
    const p = this.map.pois, pace = PACE.stroll;
    const desk = AT_DESK.has(a.key);  // out for a short while, then back to the desk
    const long = desk ? 60_000 : 300_000;
    const rand = (lo: number, hi: number) => lo + Math.random() * (hi - lo);
    const ret = desk ? this.back(a) : [];
    const sit = (to: [number, number], release: () => void, front?: Tile): Action[] => [
      ...(front ? [{ kind: "walk", to: front, pace } as Action] : []),
      { kind: "walkPx", to, pace }, { kind: "face", dir: "S" },
      { kind: "play", anim: "sit_S", ms: rand(20_000, long) }, { kind: "call", fn: release }, ...ret,
    ];
    const pick = Math.random();
    if (pick < 0.25) {
      const i = this.sofa.indexOf(null);
      if (i >= 0) {
        this.sofa[i] = a.key;
        return sit(p.sofa_seats[i], () => this.leaveSeat(a.key), p.sofa[i]);
      }
    } else if (pick < 0.35) {
      if (this.armchair === null) {
        this.armchair = a.key;
        return sit(p.armchair_seat, () => this.leaveSeat(a.key));
      }
    } else if (pick < 0.55 && !desk) {
      // a chat, only ever with another idle one away from a desk
      const b = free.find((o) => o !== a && !o.busy), spot = this.zoneTile(true);
      if (b && spot) {
        const [x, y] = spot;
        const lines = (opens: boolean): Action[] => [0, 1, 2, 3].map((k) =>
          (k % 2 === 0) === opens ? { kind: "bubble", icon: "talk", ms: 3000 } : { kind: "wait", ms: 3000 });
        b.enqueue([{ kind: "walk", to: [x + 1, y], pace }, { kind: "face", dir: "W" }, ...lines(false)], PRIO.idle);
        return [{ kind: "walk", to: [x, y], pace }, { kind: "face", dir: "E" }, ...lines(true)];
      }
    } else if (pick < 0.7) {
      const corner = p.corners[Math.floor(Math.random() * p.corners.length)];
      const faces: Facing[] = ["S", "W", "N", "E"];
      return [
        { kind: "walk", to: corner, pace }, { kind: "face", dir: faces[Math.floor(Math.random() * 4)] },
        { kind: "wait", ms: rand(desk ? 8_000 : 20_000, desk ? 20_000 : 90_000) }, ...ret,
      ];
    } else if (pick < 0.78) {
      return [{ kind: "walk", to: p.machine, pace }, { kind: "face", dir: "N" }, { kind: "wait", ms: 3000 }, ...ret];
    }
    // a calm walk: a few spots of the areas, a pause at each
    const walk: Action[] = [];
    for (let k = 0; k < (desk ? 1 : 2 + Math.floor(Math.random() * 3)); k++) {
      const t = this.zoneTile(false);
      if (t) walk.push({ kind: "walk", to: t, pace }, { kind: "wait", ms: rand(1500, 6000) });
    }
    return [...walk, ...ret];
  }
}
