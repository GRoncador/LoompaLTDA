import { useEffect, useRef, useState } from "react";
import Phaser from "phaser";
import { OfficeScene, type Hover } from "../office/scene";
import { SandboxScene } from "../office/sandbox";
import { demoInputs } from "../office/demo";
import { lookOf, type SnapInput } from "../office/choreo";
import type { StoryActivity } from "../types";
import { loompaName } from "../names";
import { nowState } from "../live";

const W = 640, H = 384;

// ?office=sandbox plays every animation (the art's bench); ?office=demo runs a scripted day, so every
// mechanic can be seen without a live sprint
const MODE = typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("office");

/** `input` is null until the panel has loaded the factory: an empty first state would make the
 * real one look like news (every pending note walked to the mailbox again). */
export default function Office({ input, live, onSelect }: { input: SnapInput | null; live: Record<string, StoryActivity>; onSelect: (name: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const game = useRef<Phaser.Game | null>(null);
  const scene = useRef<OfficeScene | null>(null);
  const latest = useRef<SnapInput>(input ?? { agents: [], columns: [], inbox: [] });
  if (input) latest.current = input;
  const select = useRef(onSelect);
  select.current = onSelect;
  const [hover, setHover] = useState<Hover | null>(null);

  // the agent each desk stands for: the role's agent with work, else its first one
  const nameOf = (role: string) => {
    const mine = latest.current.agents.filter((a) => lookOf(a.role) === role);
    return (mine.find((a) => a.tasks?.length) ?? mine[0])?.name ?? null;
  };

  useEffect(() => {
    if (!host.current || game.current) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const sc = MODE === "sandbox" ? new SandboxScene() : new OfficeScene();
    if (sc instanceof OfficeScene) scene.current = sc;
    if (MODE) (window as unknown as { officeScene?: Phaser.Scene }).officeScene = sc; // the bench and the demo are inspected from the console
    game.current = new Phaser.Game({
      type: Phaser.AUTO,
      parent: host.current,
      width: W,
      height: H,
      backgroundColor: "#16111a",
      pixelArt: true,
      roundPixels: true,
      fps: { limit: 20 }, // the art moves at 2-10 fps: 20 keeps walking smooth and the CPU quiet
      scale: { mode: Phaser.Scale.NONE, autoCenter: Phaser.Scale.CENTER_BOTH },
      scene: sc,
    });
    game.current.scene.start(MODE === "sandbox" ? "sandbox" : "office", {
      onSelect: (role: string) => { const n = nameOf(role); if (n) select.current(n); },
      onHover: setHover,
      reduced,
    });
    return () => { game.current?.destroy(true); game.current = null; scene.current = null; };
  }, []);

  // whole-pixel zoom when the block fits it (2x, 3x), a fraction only when it is smaller than 1x
  useEffect(() => {
    if (!host.current) return;
    const fit = () => {
      const g = game.current, el = host.current;
      if (!g || !el) return;
      const z = Math.min(el.clientWidth / W, el.clientHeight / H);
      g.scale.setZoom(z >= 1 ? Math.floor(z) : Math.max(0.25, z));
    };
    const ro = new ResizeObserver(fit);
    ro.observe(host.current);
    const t = setTimeout(fit, 50);
    return () => { ro.disconnect(); clearTimeout(t); };
  }, []);

  useEffect(() => {
    if (MODE === "demo" || !input) return;
    scene.current?.sync(input);
  }, [input]);

  useEffect(() => {
    if (MODE !== "demo") return;
    let step = 0;
    const inputs = demoInputs();
    const tick = () => { scene.current?.sync(inputs[step % inputs.length]); step++; };
    tick();
    const id = setInterval(tick, 6000);
    return () => clearInterval(id);
  }, []);

  let tip: { title: string; line: string } | null = null;
  if (hover) {
    const name = nameOf(hover.role);
    const agent = latest.current.agents.find((a) => a.name === name);
    const story = agent?.tasks?.[0]?.story_id ?? null;
    const st = story ? nowState(live[story], Date.now()) : null;
    const n = agent?.tasks?.length ?? 0;
    tip = {
      title: loompaName(name) || hover.role,
      line: st ? `${story} · ${st.text}` : n ? `${n} ${n === 1 ? "tarefa" : "tarefas"} em andamento` : "sem tarefa agora",
    };
  }
  const canvas = host.current?.querySelector("canvas");
  const z = game.current?.scale.zoom ?? 1;
  const box = canvas && host.current ? { left: canvas.offsetLeft, top: canvas.offsetTop } : { left: 0, top: 0 };

  return (
    <div className="relative flex-1 overflow-hidden bg-[#16111a]">
      <div ref={host} className="h-full w-full" />
      {tip && hover && (
        <div
          className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded border border-line bg-ink/95 px-2 py-1 text-[11px] text-slate-200 shadow"
          style={{ left: box.left + hover.x * z, top: box.top + hover.y * z - 4 }}
        >
          <div className="font-semibold">{tip.title}</div>
          <div className="text-slate-400">{tip.line}</div>
        </div>
      )}
    </div>
  );
}
