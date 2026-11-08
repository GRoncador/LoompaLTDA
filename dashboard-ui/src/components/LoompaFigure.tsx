import { Icon } from "./Icon";
// The same colours the office gives each role, so a figure on a card or in a history is the
// Loompa you see in the office.
// Planning blue, building purple, delivering green, creative pink, the Diretor amber (Founder,
// 08/11); the office's overalls (art/office/officeart/looks.py) are these same colours.
export const ROLE_COLOR: Record<string, string> = {
  master: "#f59e0b", product: "#38bdf8", analyst: "#38bdf8", architect: "#60a5fa", product_owner: "#818cf8",
  compliance: "#22d3ee", worker: "#a78bfa", inspector: "#c084fc", deployer: "#34d399",
  ux: "#f472b6", designer: "#fb7185", storyteller: "#fb923c", metrics: "#94a3b8", product_manager: "#e879f9",
};

export { ROLE_NAME } from "../names";

/** A tiny Loompa (hair, face, body in the role's colour); `busy` adds the pulsing dot. `lg` is
 * the double size, for the card's corner, where the figure stands beside two lines of text. */
export default function LoompaFigure({ role, busy = false, lg = false }: { role: string; busy?: boolean; lg?: boolean }) {
  const box = lg ? "h-8 w-6" : "h-4 w-3";
  if (role === "founder") return <span className={`inline-flex ${box} items-center justify-center leading-none ${lg ? "text-[20px]" : "text-[11px]"}`}><Icon name="smile" className={lg ? "h-5 w-5" : "h-3.5 w-3.5"} /></span>;
  if (role === "factory") return <span className={`inline-flex ${box} items-center justify-center leading-none ${lg ? "text-[20px]" : "text-[11px]"}`}><Icon name="settings" className={lg ? "h-5 w-5" : "h-3.5 w-3.5"} /></span>;
  return (
    <span className={`relative inline-flex ${box} shrink-0 flex-col items-center`}>
      <span className={`${lg ? "h-1 w-5" : "h-0.5 w-2.5"} rounded-sm bg-green-500`} />
      <span className={`${lg ? "h-3 w-4" : "h-1.5 w-2"} rounded-sm bg-amber-200`} />
      <span className={`${lg ? "h-4 w-5" : "h-2 w-2.5"} rounded-sm`} style={{ background: ROLE_COLOR[role] ?? "#e2e8f0" }} />
      {busy && <span className="absolute -right-0.5 -top-0.5 h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />}
    </span>
  );
}
