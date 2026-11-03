// Light pools drawn with additive blending (3 hard bands, built by office_art.py) and the "lights
// down" when the engine stops: the night is in the palette, light only adds; dimming darkens all.

import Phaser from "phaser";
import type { Light } from "./map";

const DIM_ALPHA = 0.5;

export class Lights {
  private pools: { light: Light; img: Phaser.GameObjects.Image }[] = [];
  private dim: Phaser.GameObjects.Rectangle;
  on = true;

  constructor(private scene: Phaser.Scene, lights: Light[], width: number, height: number) {
    for (const light of lights) {
      const img = scene.add.image(light.x, light.y, "office", `light/${light.kind}_${light.r}`)
        .setBlendMode(Phaser.BlendModes.ADD).setAlpha(light.a).setDepth(9500);
      this.pools.push({ light, img });
    }
    this.dim = scene.add.rectangle(0, 0, width, height, 0x05030a, 0).setOrigin(0, 0).setDepth(9400);
  }

  /** Lamps, screens and the console go out and the room darkens; the moon stays. */
  set(on: boolean, instant = false): void {
    if (this.on === on) return;
    this.on = on;
    this.scene.tweens.add({ targets: this.dim, fillAlpha: on ? 0 : DIM_ALPHA, duration: instant ? 0 : 1200 });
    for (const { light, img } of this.pools) {
      if (light.kind === "moon" || light.door) continue;
      this.scene.tweens.add({ targets: img, alpha: on ? light.a : 0, duration: instant ? 0 : 900 });
    }
  }

  /** A screen glows while its Loompa sits at it with the lights on. */
  screen(role: string, lit: boolean): void {
    for (const { light, img } of this.pools) {
      if (light.screen === role) img.setAlpha(lit && this.on ? light.a : 0);
    }
  }

  /** The warm light spilling from the Wonka's door while it is open. */
  door(open: boolean): void {
    for (const { light, img } of this.pools) {
      if (light.door) this.scene.tweens.add({ targets: img, alpha: open ? 0.22 : 0, duration: 400 });
    }
  }
}
