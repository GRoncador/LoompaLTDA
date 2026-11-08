import { describe, expect, it } from "vitest";
import raw from "../../public/office/map.json";
import type { OfficeMap } from "./map";
import { BEAT, chatPartner, leave, round, visit } from "./wonka";

const map = raw as unknown as OfficeMap;
const hooks = { onDoor: () => {}, onTalkDiretor: () => {}, onStop: () => {} };

describe("the Wonka's visit (Founder, 08/11: he stays until the report is out)", () => {
  it("a round has no way out: it never hides him nor walks him to his door", () => {
    const acts = round(map, ["worker", "inspector"], hooks, () => 0.3);
    expect(acts.some((a) => a.kind === "hide")).toBe(false);
    expect(visit(map, ["worker"], hooks).some((a) => a.kind === "hide")).toBe(false);
    expect(leave(map, hooks).some((a) => a.kind === "hide")).toBe(true);
  });

  it("each stop is inspected twice, slowly, with a chat with some Loompa after it", () => {
    const acts = round(map, [], hooks, () => 0);
    const looks = acts.filter((a) => (a.kind === "play" || a.kind === "bubble") && "icon" in a && a.icon === "question");
    expect(looks.length).toBe(4); // belt and board, twice each
    const partner = chatPartner(map, () => 0);
    expect(partner?.role).not.toBe("master");
    expect(looks.every((a) => "ms" in a && a.ms === BEAT.inspect)).toBe(true);
    expect(acts.filter((a) => a.kind === "bubble" && a.icon === "talk" && a.ms === BEAT.chat).length).toBe(2);
  });
});
