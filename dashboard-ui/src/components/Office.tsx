import { useEffect, useRef, useState } from "react";
import Phaser from "phaser";
import { OfficeScene, type Hover } from "../office/scene";
import { SandboxScene } from "../office/sandbox";
import { demoInputs } from "../office/demo";
import { lookOf, tasksOf, type SnapInput } from "../office/choreo";
import type { StoryActivity } from "../types";
import { loompaName } from "../names";
import { nowState } from "../live";
import { Icon } from "./Icon";

const W = 640, H = 384;

// ?office=sandbox plays every animation (the art's bench); ?office=demo runs a scripted day, so every
// mechanic can be seen without a live sprint
const MODE = typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("office");

/** `input` is null until the panel has loaded the factory: an empty first state would make the
 * real one look like news (every pending note walked to the mailbox again). */
export default function Office({ input, live, onSelect }: { input: SnapInput | null; live: Record<string, StoryActivity>; onSelect: (name: string) => void }) {
  const root = useRef<HTMLDivElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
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
    const busy = scene.current?.storiesOf(role).length ?? 0;
    return (busy ? mine.find((a) => tasksOf(a).length) : null)?.name ?? mine[0]?.name ?? null;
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
      width: host.current.clientWidth || W,
      height: host.current.clientHeight || H,
      backgroundColor: "#16111a",
      pixelArt: true,
      roundPixels: true,
      fps: { limit: 20 }, // the art moves at 2-10 fps: 20 keeps walking smooth and the CPU quiet
      scale: { mode: Phaser.Scale.RESIZE }, // the canvas is the block's size; the camera fits the map in it
      scene: sc,
    });
    game.current.scene.start(MODE === "sandbox" ? "sandbox" : "office", {
      onSelect: (role: string) => { const n = nameOf(role); if (n) select.current(n); },
      onHover: setHover,
      reduced,
    });
    return () => { game.current?.destroy(true); game.current = null; scene.current = null; };
  }, []);

  // the block grows and shrinks (maximized, fullscreen): the canvas follows at once
  useEffect(() => {
    if (!host.current) return;
    const ro = new ResizeObserver(() => game.current?.scale.refresh());
    ro.observe(host.current);
    const onFull = () => setFull(document.fullscreenElement === root.current);
    document.addEventListener("fullscreenchange", onFull);
    return () => { ro.disconnect(); document.removeEventListener("fullscreenchange", onFull); };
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
    const ids = scene.current?.storiesOf(hover.role) ?? (agent ? tasksOf(agent) : []);
    const story = ids[0] ?? null;
    const st = story ? nowState(live[story], Date.now()) : null;
    const n = ids.length;
    tip = {
      title: loompaName(name) || hover.role,
      line: st ? `${story} · ${st.text}` : n ? `${n} ${n === 1 ? "tarefa" : "tarefas"} em andamento` : "sem tarefa agora",
    };
  }
  const toggleFull = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void root.current?.requestFullscreen();
  };

  return (
    <div ref={root} className="relative min-h-0 flex-1 overflow-hidden bg-[#16111a]">
      <div ref={host} className="absolute inset-0" />
      <button
        className="absolute right-2 top-2 z-10 rounded bg-ink/70 p-1 text-slate-300 hover:bg-ink hover:text-white"
        title={full ? "Sair da tela cheia (Esc)" : "Tela cheia"}
        onClick={toggleFull}
      >
        <Icon name={full ? "minimize" : "maximize"} className="h-4 w-4" />
      </button>
      {tip && hover && (
        <div
          className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded border border-line bg-ink/95 px-2 py-1 text-[11px] text-slate-200 shadow"
          style={{ left: hover.x, top: hover.y - 4 }}
        >
          <div className="font-semibold">{tip.title}</div>
          <div className="text-slate-400">{tip.line}</div>
        </div>
      )}
    </div>
  );
}
