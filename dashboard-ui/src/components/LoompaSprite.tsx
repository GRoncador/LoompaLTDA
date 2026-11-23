import { useEffect, useState } from "react";
import LoompaFigure from "./LoompaFigure";
import { lookOf } from "../office/choreo";

// The office's own sprite of a Loompa, facing the viewer, cut from the atlas the office loads
// (public/office/oompa.png): the Loompa on a card is the one you see in the office (Founder,
// 08/11). Until the atlas' index arrives, or for a role it does not have, the plain figure.

interface Frame { x: number; y: number; w: number; h: number }
interface Atlas { size: { w: number; h: number }; frames: Record<string, Frame> }

const ATLAS_PNG = "/office/oompa.png";
// Wonka lives in the office's own atlas, 48 px tall to the Loompas' 32: on a card he is cut from
// the top of his hat to his chest, a portrait as tall as a Loompa (Founder, 23/11)
const WONKA_PNG = "/office/office.png";
let atlas: Promise<Atlas | null> | null = null;
let office: Promise<Atlas | null> | null = null;

function load(json: string): Promise<Atlas | null> {
  return fetch(json)
    .then((r) => (r.ok ? r.json() : null))
    .then((raw) => {
      if (!raw?.frames) return null;
      const frames: Record<string, Frame> = {};
      for (const [k, v] of Object.entries(raw.frames as Record<string, { frame: Frame }>)) frames[k] = v.frame;
      return { size: raw.meta?.size ?? { w: 1024, h: 1024 }, frames };
    })
    .catch(() => null);
}

function loadAtlas(wonka: boolean): Promise<Atlas | null> {
  if (wonka) return (office ??= load("/office/office.json"));
  return (atlas ??= load("/office/oompa.json"));
}

export default function LoompaSprite({ role, size = 32 }: { role: string; size?: number }) {
  const wonka = role === "wonka";
  const [data, setData] = useState<Atlas | null>(null);
  useEffect(() => {
    let alive = true;
    loadAtlas(wonka).then((a) => alive && setData(a));
    return () => { alive = false; };
  }, [wonka]);
  // the agent's role is not always its desk's: the Analyst records itself as `product` and
  // stood as the plain figure on its cards (Founder, 08/11); the office maps it the same way
  const f = data?.frames[wonka ? "wonka/idle_S_0" : `${lookOf(role) ?? role}/idle_S_0`];
  if (!data || !f) return <LoompaFigure role={role} lg={size >= 24} />;
  const shown = wonka ? Math.min(f.h, f.w) : f.h; // Wonka: the top square of his frame
  const k = size / shown;
  return (
    <span
      aria-hidden
      className="inline-block shrink-0"
      style={{
        width: Math.round(f.w * k),
        height: size,
        backgroundImage: `url(${wonka ? WONKA_PNG : ATLAS_PNG})`,
        backgroundPosition: `-${f.x * k}px -${f.y * k}px`,
        backgroundSize: `${data.size.w * k}px ${data.size.h * k}px`,
        imageRendering: "pixelated",
      }}
    />
  );
}
