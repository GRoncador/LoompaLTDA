// The kind of a card (feature, correction, research...): its key, and the glyph and colour the Kanban
// shows left of the id. The office paints the same kind on the card's box.

import type { IconName } from "./components/Icon";
import type { StoryCard } from "./types";

// one fixed glyph and color per kind, left of the id, like an issue-type icon
export const KIND_ICON: Record<string, { icon: IconName; label: string; color: string }> = {
  feature: { icon: "sparkles", label: "funcionalidade", color: "text-emerald-400" },
  bugfix: { icon: "bug", label: "correção", color: "text-rose-400" },
  research: { icon: "search", label: "pesquisa", color: "text-violet-400" },
  debt: { icon: "wrench", label: "débito técnico", color: "text-amber-400" },
  infra: { icon: "settings", label: "infraestrutura", color: "text-cyan-400" },
  design: { icon: "palette", label: "design / UX", color: "text-pink-400" },
  security: { icon: "shield", label: "segurança", color: "text-red-400" },
  docs: { icon: "clipboard", label: "documentação", color: "text-blue-400" },
  upkeep: { icon: "refresh", label: "manutenção", color: "text-teal-400" },
};

// a card without a kind of its own: the one its id's prefix stands for
const PREFIX: Record<string, string> = {
  SF: "feature", SB: "bugfix", SR: "research", ST: "debt", SI: "infra", SX: "design", SS: "security", SD: "docs", SU: "upkeep",
};

export function kindKey(s: Pick<StoryCard, "id"> & { kind?: string | null }): string {
  if (s.kind && KIND_ICON[s.kind]) return s.kind;
  return PREFIX[s.id?.split("-")[0]?.toUpperCase() ?? ""] ?? "feature";
}

export function kindOfCard(s: Pick<StoryCard, "id"> & { kind?: string | null }): { icon: IconName; label: string; color: string } {
  return KIND_ICON[kindKey(s)];
}
