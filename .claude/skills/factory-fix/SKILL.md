---
name: factory-fix
description: Fix the next defect of the Loompa factory itself from factory health (the hub's list Wonka and the scans fill) - read it, check the hypothesis in the code, fix with a test, commit, resolve with the commit. Use when Gustavo says "corrija o próximo defeito da fábrica", "veja o que o Wonka achou", or runs /factory-fix.
---

# Factory fix (one defect of Loompa itself, ADR-0075 §7)

Argument (optional): a signature to fix instead of the queue's first one, or "all" to keep going
down the queue until the founder stops you.

The list is about **Loompa**, never about a factory's product. Its causes (signal `wonka`) and
symptoms (every other signal) live in the hub (`~/.loompa/factory_health.db`), shared by every
factory. A cause or a fix written there is a **hypothesis**: you check it in the code before
changing anything.

## 1. Pick

1. `uv run loompa factory-health next` (or `--json`). With an argument, `uv run loompa
   factory-health show <signature>`.
2. A cause (Wonka) lists its symptoms. Fix the cause, not each symptom.
3. "uma correção anterior não baixou a taxa" means an earlier commit did not work: read that
   commit (`git log --grep` on the area, `git show`) before trying again.

## 2. Check the hypothesis

1. Open the evidence: each `loompa trace <story> --task N` command, the technical log
   `.loompa/logs/<story>.log` in the factory listed, and the events.
2. Find in `src/loompa` the prompt, guard, limit or step the cause names (`area`). If the code
   does not support it, the hypothesis is wrong: `uv run loompa factory-health dismiss
   <signature> --why "<what the code shows>"`, tell Gustavo in two lines, and stop (or go to
   the next one with "all").
3. If it holds, write down in one sentence the defect and why it produces the symptom.
4. A bare symptom (no cause on file) is Wonka's job done by you: leave the same record he would,
   so he does not read it again and reads your reason instead.
   - not a defect: `uv run loompa factory-health judge <symptom> --verdict normal --why "..."`
     (it leaves Wonka's queue and this one until its rate grows by half);
   - not settled: `--verdict unclear --why "<what would settle it>"`;
   - a defect: fix it (§3) and `resolve` it with the commit.
5. A dismissed cause frees its symptoms: `dismiss` lists them; judge each one (step 4), or
   they go back to Wonka with no reason attached.

## 3. Fix

Follow CLAUDE.md:
- Read the ADRs of the area first.
- Model-facing text is English, and founder text is pt-BR (`audit_executive_text`).
- Prompts stay product-agnostic.
- Do not widen a tool profile to make a prompt work.

Steps:
1. Write a test that fails for the defect (MockProvider scripts, no network), then the fix.
2. Run the touched test files, then `uv run pytest -n auto` and `uv run ruff check .`.
3. Stage files by name. Commit `fix: …` with the cause's signature in the body.

## 4. Close the loop

1. `uv run loompa factory-health resolve <signature> --commit <sha>`. A cause takes its open
   symptoms with it.
2. The next scans confirm it by the rate: a symptom back at 80% or more of its rate before the
   fix reopens itself and its cause. Do not mark anything "confirmed" yourself.
3. If the fix changes how a running factory behaves (engine, prompts), say that the panel needs
   a restart (`loompa-cli-tool-reinstall` memory if deps changed). Never resume a paused line
   yourself: that spends the founder's money.
4. Report to Gustavo in pt-BR:
   - the defect;
   - the fix and its commit;
   - what to watch for in the next sprint;
   - how many items are left in the queue.
