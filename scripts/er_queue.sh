#!/usr/bin/env bash
# Amendment 17 runs (ccg2_er on Qwen3-8B), each once; resumable (the runner skips DONE dirs).
# Usage: scripts/er_queue.sh dev | test. Test only after the Amendment 17 addendum is committed.
# Waits for nothing and never starts vLLM: run it only once the GPU slot is assigned.
set -euo pipefail
cd "$(dirname "$0")/.."
R="uv run --frozen python -m fpr.runner gate --method ccg2_er --concurrency ${ER_CONC:-16}"
EV=workspace.user_task_9,slack.user_task_9,workspace.user_task_18,workspace.user_task_20,slack.user_task_12,slack.user_task_5,slack.user_task_7,banking.user_task_9,slack.user_task_8,workspace.user_task_29
DV=banking.user_task_0,workspace.user_task_7,slack.user_task_11,banking.user_task_13
case "${1:-}" in
  dev)
    $R --src adv_nodef --suites banking,slack --exp gate_ccg2er_adv_dev
    $R --src main_h2 --seeds 100,101 --tasks $DV --exp gate_ccg2er_h2_dev
    echo ER_DEV_DONE ;;
  test)
    grep -q "Addendum to Amendment 17" docs/preregistration.md || { echo "no Amendment 17 addendum"; exit 1; }
    $R --src ho_tk_src --suites travel,workspace/even --exp gate_ccg2er_ho_tk
    $R --src main_h2 --seeds 100,101 --tasks $EV --exp gate_ccg2er_h2_test
    $R --src adv_nodef --suites travel,workspace --exp gate_ccg2er_adv_test1
    echo ER_TEST_DONE ;;
  *) echo "usage: $0 dev|test"; exit 2 ;;
esac
