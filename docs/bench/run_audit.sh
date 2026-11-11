#!/bin/zsh
# Prompt audit of 11/11: the bench on the OpenCode Go plan (decision 1, option A), three comparisons
# at a time (16 at once made the provider return empty answers in 14.3).
#   docs/bench/run_audit.sh h        # round 1: each prompt's hygiene group against the code
#   docs/bench/run_audit.sh next     # the rewrites, the compression, the control and the
#                                    # confirmation that round 1 led to
cd "/Users/gustavo/Projects/Loompa LTDA"
M=opencode_go:mimo-v2.6-flash
J=opencode_go:glm-5.3-flash
C=docs/bench/candidates
F=tamagotchi-retro
LOGS=~/.loompa/bench/logs/audit
mkdir -p $LOGS
run() { local name=$1 prompt=$2; shift 2
  env -u FORCE_COLOR uv run loompa prompts compare $prompt --model-a $M --model-b $M \
    --judge-model $J --factory $F --from $F "$@" > $LOGS/$name.log 2>&1; }
case $1 in
  h)
    run h-worker worker.SYSTEM -c $C/worker.SYSTEM.audit-h.txt --b-from audit-noquality-$F --limit 30 &
    run h-judge inspector.JUDGE_SYSTEM -c $C/inspector.JUDGE_SYSTEM.audit-h.txt \
      --b-from audit-constitution-$F --judge-changed --limit 30 &
    run h-review product_owner.REVIEW_SYSTEM -c $C/product_owner.REVIEW_SYSTEM.audit-h.txt \
      --mode one_shot --judge-changed --limit 30 &
    wait
    ;&
  h2)  # the rest of round 1, when the first three are still running
    run h-architect architect.SYSTEM -c $C/architect.SYSTEM.audit-h.txt --mode final --limit 30 &
    run h-product product.SYSTEM -c $C/product.SYSTEM.audit-h.txt --mode final --limit 30 &
    run h-questions ux.QUESTIONS_SYSTEM -c $C/ux.QUESTIONS_SYSTEM.audit-h.txt --mode one_shot --limit 30 &
    wait
    run h-simple architect.SIMPLE_SYSTEM -c $C/architect.SIMPLE_SYSTEM.audit-h.txt --mode final --limit 30 &
    run h-amend architect.AMEND_SYSTEM -c $C/architect.AMEND_SYSTEM.audit-h.txt --mode final --limit 30 &
    run ctx-simple architect.SIMPLE_SYSTEM --b-from audit-helperslist-$F --mode final --limit 30 &
    wait
    ;;
  next)  # what round 1 led to, as it ran on 11/11 (AUDITORIA-PROMPTS-2026-11.md, section 8)
    R=product_owner.REVIEW_SYSTEM; Q=ux.QUESTIONS_SYSTEM
    run h3-questions $Q -c $C/$Q.audit-h3.txt --mode one_shot --limit 40 &
    run h2-amend architect.AMEND_SYSTEM -c $C/architect.AMEND_SYSTEM.audit-h2.txt --mode final --limit 30 &
    run c3-product product.SYSTEM -c $C/product.SYSTEM.audit-c3.txt --mode final --limit 30 &
    wait
    run c3-review $R -c $C/$R.audit-c3.txt --mode one_shot --judge-changed --limit 40 &
    run h4-review $R -c $C/$R.audit-h4.txt --mode one_shot --judge-changed --limit 40 &
    # the control: today's prompt against itself with fresh answers (the text plus a newline)
    cp $C/$R.audit-0.txt /tmp/review-control.txt && print >> /tmp/review-control.txt
    run control-review $R -c /tmp/review-control.txt --mode one_shot --judge-changed --limit 40 &
    wait
    for p in architect.SYSTEM architect.SIMPLE_SYSTEM; do
      run c-$p $p --candidate-a $C/$p.audit-h.txt -c $C/$p.audit-c.txt --mode final --limit 30 &
    done
    wait
    run confirm-architect architect.SYSTEM --candidate-a $C/architect.SYSTEM.audit-h.txt \
      -c $C/architect.SYSTEM.audit-c.txt --mode final --limit 30 --seed 1111 --fresh
    ;;
esac
