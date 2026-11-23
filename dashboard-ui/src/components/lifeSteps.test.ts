import { describe, expect, it } from "vitest";
import { lifeSteps } from "./Kanban";

const route = ["intake", "spec", "spec_review", "design", "design_review", "plan", "plan_review", "dev", "test", "review"];
const card = (stage: string, phase: string, tasks_done = 0, tasks_total = 3) => ({ route, stage, phase, tasks_done, tasks_total });

describe("the life bar", () => {
  it("stays at the last phase done when the story stops for the founder in the middle", () => {
    // SF-013 (23/11): waiting at its plan for the founder's word, the bar showed full
    const atPlan = lifeSteps(card("AWAITING_FOUNDER", "plan"))!;
    expect(atPlan.done).toBe(4); // spec, spec review, design, design review: done; the plan is not
    expect(atPlan.done).toBeLessThan(atPlan.steps.length);
    expect(lifeSteps(card("AWAITING_FOUNDER", "design_review"))!.done).toBe(3);
  });

  it("is full only once delivered or at the final review", () => {
    for (const c of [card("AWAITING_FOUNDER", "review"), card("DONE", ""), card("REVIEW", "review")]) {
      const life = lifeSteps(c)!;
      expect(life.done).toBe(life.steps.length);
    }
  });
});
