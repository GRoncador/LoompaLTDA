import Phaser from "phaser";
import type { AnimDef } from "./map";
import { fitCamera } from "./scene";

/** ?office=sandbox: the art's bench. Every animation of one group plays in a grid with its name;
 * a click moves to the next group (the nine roles, the Wonka, the icons and gears, the furniture). */
export class SandboxScene extends Phaser.Scene {
  private groups: string[] = [];
  private at = 0;
  private shown: Phaser.GameObjects.GameObject[] = [];

  constructor() {
    super("sandbox");
  }

  preload() {
    this.load.atlas("oompa", "/office/oompa.png", "/office/oompa.json");
    this.load.atlas("office", "/office/office.png", "/office/office.json");
    this.load.json("officeAnims", "/office/anims.json");
  }

  create() {
    const defs: Record<string, AnimDef> = this.cache.json.get("officeAnims");
    for (const [key, a] of Object.entries(defs)) {
      this.anims.create({ key, frames: a.frames.map((frame) => ({ key: a.atlas, frame })), frameRate: a.fps, repeat: -1 });
    }
    this.groups = [...new Set(Object.keys(defs).map((k) => k.split(".")[0]))];
    this.cameras.main.setBackgroundColor("#5d4036");
    fitCamera(this, 640, 384);
    this.scale.on(Phaser.Scale.Events.RESIZE, () => fitCamera(this, 640, 384));
    this.input.on("pointerdown", () => {
      this.at = (this.at + 1) % this.groups.length;
      this.show();
    });
    this.show();
  }

  private show() {
    this.shown.forEach((o) => o.destroy());
    this.shown = [];
    const group = this.groups[this.at];
    const keys = this.anims.toJSON().anims.map((a) => a.key).filter((k) => k.split(".")[0] === group);
    const cellW = group === "props" ? 110 : 64, cellH = group === "wonka" ? 74 : group === "props" ? 76 : 58;
    const cols = Math.floor(620 / cellW);
    this.shown.push(this.add.text(8, 4, `${group}  (${this.at + 1}/${this.groups.length}, clique para o próximo)`, { fontFamily: "monospace", fontSize: "10px", color: "#ffd27a" }));
    keys.forEach((key, i) => {
      const x = 12 + (i % cols) * cellW, y = 22 + Math.floor(i / cols) * cellH;
      this.shown.push(this.add.sprite(x, y, "office").setOrigin(0, 0).play(key)); // the animation sets its atlas
      this.shown.push(this.add.text(x, y + cellH - 12, key.split(".")[1], { fontFamily: "monospace", fontSize: "8px", color: "#ffffff" }));
    });
  }
}
