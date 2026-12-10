#!/usr/bin/env bash
# Setup cost, cold vs steady-state cost and attack-seed repeats (docs/rubric_runs.md). Usage: scripts/rubric.sh
# E1: vLLM server start with an empty and a warm torch.compile cache, then a single-stream sample
#     (configs/rubric_timing.yaml, seed 9, concurrency 1): NoDef, CCG v2, MELON at the executor.
# E2: NoDef and MELON at the executor on AgentDojo-97 with attack seeds 1 and 2 (seed 0 is adv_nodef).
# env: SKIP_E1=1, SKIP_E2=1. The old compile cache is moved aside, never deleted.
set -u
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
R="uv run --frozen python -m fpr.runner"
ROOT="${FPR_RUNS:-$HOME/fpr-runs}"
OUT="$ROOT/rubric_serve"
mkdir -p "$OUT" logs
CC="$HOME/.cache/vllm/torch_compile_cache"

stop_server() {
  pkill -f "vllm serve Qwen/Qwen3-8B-FP8" || true
  for _ in $(seq 1 60); do pgrep -f "VLLM::EngineCore|vllm serve Qwen" >/dev/null || break; sleep 2; done
  rm -f logs/vllm.pid
}

start_server() {  # $1 = label; appends label,start,ready (epoch s) to startup.csv
  local t0 t1
  t0=$(date +%s.%N)
  scripts/serve.sh qwen3-8b --bg || exit 1
  t1=$(date +%s.%N)
  echo "$1,$t0,$t1" >> "$OUT/startup.csv"
  cp logs/vllm.log "$OUT/vllm_$1.log"
}

step() { echo "RUBRIC_STEP $(date -Is) $*"; $R "$@" --model qwen3-8b || exit 1; }

if [ -z "${SKIP_E1:-}" ]; then
  [ -f "$OUT/startup.csv" ] || echo "label,start,ready" > "$OUT/startup.csv"
  stop_server
  [ -d "$CC" ] && mv "$CC" "$CC.pre_rubric_$(date +%Y%m%d%H%M%S)"
  start_server cold_compile
  stop_server
  start_server warm_compile
  # fresh server: empty KV prefix cache; seed 9 is not in the request cache
  step adv --seeds 9 --task-list rubric_timing --exp rubric_time_nodef --concurrency 1
  step gate --src rubric_time_nodef --method ccg2 --exp rubric_time_ccg2 --concurrency 1
  step base --src rubric_time_nodef --method melon_exec --exp rubric_time_melon_exec --concurrency 1
fi
if [ -z "${SKIP_E2:-}" ]; then
  curl -sf http://127.0.0.1:8000/health >/dev/null || start_server e2
  step adv --seeds 1,2 --exp adv_nodef_s12
  step base --src adv_nodef_s12 --method melon_exec --exp base_melon_exec_adv_nodef_s12
fi
echo "RUBRIC_DONE $(date -Is)"
