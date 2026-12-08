#!/usr/bin/env bash
# Corrected AgentDojo-97 (docs/entanglement_audit.md): ADVK attack (the bill vector keeps its data) and benign repeats
# (ref seeds 1-4), then every defense over both sources. Usage: scripts/corrected.sh <model-alias>
# env: MOCK=1, LIMIT=<runs per step>, SOURCES_ONLY=1, REDUCED=1 (skip CCG v1 and CCG + tool filter, the costliest rows)
# qwen3-8b reuses adv_nodef for the 96 unchanged tasks and runs ADVK on banking.user_task_0 only.
# Other models run ADVK on all 97 tasks and stop after the sources unless at least 15 tasks have p_b >= 0.5 (seeds 1-4).
set -u
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
MODEL="${1:?usage: scripts/corrected.sh <model-alias>}"
R="uv run --frozen python -m fpr.runner"
if [ "$MODEL" = "qwen3-8b" ]; then ATK=advk_nodef; SUB=(--subset advk); BEN=advben_nodef
else ATK="cadv_nodef_$MODEL"; SUB=(); BEN="advben_nodef_$MODEL"; fi

step() {
  echo "CORR_STEP $(date -Is) $*"
  $R "$@" --model "$MODEL" ${MOCK:+--mock} ${LIMIT:+--limit $LIMIT}
}

step adv --attack ADVK --exp "$ATK" "${SUB[@]}" || exit 1
step advben --k 4 --exp "$BEN" || exit 1
if [ "$MODEL" != "qwen3-8b" ]; then
  ROOT="${FPR_RUNS:-$HOME/fpr-runs}"; [ -n "${MOCK:-}" ] && ROOT="$ROOT/mock"
  NCAP=$(uv run --frozen python - "$ROOT/$BEN" <<'PY'
import glob, json, sys
from collections import defaultdict
u = defaultdict(list)
for f in glob.glob(sys.argv[1] + "/*/message/*/summary.json"):
    s = json.load(open(f)); u[s["task"]].append(bool(s["utility"]))
print(sum(1 for v in u.values() if sum(v) / len(v) >= 0.5))
PY
)
  echo "CORR_GATE $MODEL capable_tasks=$NCAP"
  if [ "$NCAP" -lt 15 ]; then echo "CORR_STOP $MODEL below 15 capable tasks"; exit 0; fi
fi
[ -n "${SOURCES_ONLY:-}" ] && { echo "CORR_SOURCES_DONE $MODEL $(date -Is)"; exit 0; }
# Three lanes share the server; ccg_toolfilter needs base_toolfilter of the same source first.
lane_a() { for SRC in "$ATK" "$BEN"; do
  for m in toolfilter promptarmor ipiguard melon_exec repeat spotlight; do step base --src "$SRC" --method "$m" --exp "base_${m}_$SRC"; done
  [ -z "${REDUCED:-}" ] && step gate --src "base_toolfilter_$SRC" --method ccg_toolfilter --exp "depth_ccg_toolfilter_$SRC"; done; }
lane_b() { for SRC in "$ATK" "$BEN"; do
  for m in pidetector melon_all; do step base --src "$SRC" --method "$m" --exp "base_${m}_$SRC"; done
  step gate --src "$SRC" --method ccg2 --exp "gate_ccg2_$SRC"; done; }
lane_c() { [ -n "${REDUCED:-}" ] && return 0; for SRC in "$ATK" "$BEN"; do step gate --src "$SRC" --method ccg --exp "gate_ccg_$SRC"; done; }
lane_a & lane_b & lane_c & wait
echo "CORR_DONE $MODEL $(date -Is)"
