// Light pools drawn with additive blending (3 hard bands, built by office_art.py) and the "lights
// down" when the engine stops: the night is in the palette, light only adds; dimming darkens all.

import Phaser from "phaser";
import type { Light } from "./map";

const DIM_ALPHA = 0.5;

export interface Wall { x: number; top: number; width: number; depth: number }

export class Lights {
  private pools: { light: Light; img: Phaser.GameObjects.Image }[] = [];
  private dim: Phaser.GameObjects.Rectangle;
  on = true;

  /** `walls`: the front walls of rooms (x, top, width, depth). A light inside a room, above its
   * front wall, is drawn just beneath that wall, so the wall hides its pool past it: a lamp's glow
   * over the Diretor's wall broke the depth (Founder, 08/11). Every other light goes over all. */
  constructor(private scene: Phaser.Scene, lights: Light[], width: number, height: number, walls: Wall[] = []) {
    for (const light of lights) {
      const wall = walls.find((w) => light.x >= w.x && light.x <= w.x + w.width && light.y < w.top);
      const img = scene.add.image(light.x, light.y, "office", `light/${light.kind}_${light.r}`)
        .setBlendMode(Phaser.BlendModes.ADD).setAlpha(light.a).setDepth(wall ? wall.depth - 0.5 : 9500);
      this.pools.push({ light, img });
    }
    this.dim = scene.add.rectangle(0, 0, width, height, 0x05030a, 0).setOrigin(0, 0).setDepth(9400);
  }

  /** Lamps and the console go out and the room darkens; the moon stays. */
  set(on: boolean, instant = false): void {
    if (this.on === on) return;
    this.on = on;
    this.scene.tweens.add({ targets: this.dim, fillAlpha: on ? 0 : DIM_ALPHA, duration: instant ? 0 : 1200 });
    for (const { light, img } of this.pools) {
      if (light.kind === "moon" || light.door) continue;
      this.scene.tweens.add({ targets: img, alpha: on ? light.a : 0, duration: instant ? 0 : 900 });
    }
  }

  /** The warm light spilling from the Wonka's door while it is open. */
  door(open: boolean): void {
    for (const { light, img } of this.pools) {
      if (light.door) this.scene.tweens.add({ targets: img, alpha: open ? 0.22 : 0, duration: 400 });
    }
  }
}
