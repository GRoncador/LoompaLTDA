"""How much of the spec and plan the Worker's prompt holds (Wonka, 03/11; SP-043)."""

from loompa.speckit.artifacts import (
    NOT_IN_REPO,
    PLAN_FOR_BUILDING,
    PLAN_ROOM,
    SPEC_ROOM,
    fit_for_worker,
)


def test_a_plan_of_the_usual_size_reaches_the_worker_whole():
    """35 recent tamagotchi plans: median 9.6k characters, max 18k; at 8k most were cut and the
    Worker searched the repository for the rest, which is not there."""
    plan = "# Plano\n\n" + "".join(f"## Seção {i}\n" + "linha do plano\n" * 70 for i in range(16))
    assert 15_000 < len(plan) <= PLAN_ROOM and SPEC_ROOM >= 16_000
    assert fit_for_worker(plan, PLAN_ROOM, PLAN_FOR_BUILDING) == plan


def test_a_plan_still_cut_says_the_rest_is_not_in_the_repository():
    plan = "# Plano\n\n## Abordagem\n" + "a\n" * 300 + "## Riscos\n" + "r\n" * 20_000
    out = fit_for_worker(plan, PLAN_ROOM, PLAN_FOR_BUILDING)
    assert len(out) < len(plan) and out.endswith(NOT_IN_REPO)
    assert "do not search" in out and "`blocked`" in out
