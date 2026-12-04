#!/usr/bin/env bash
# Second-model replication queue (Amendment 16). Runs the steps of configs/scale.yaml in order against the served model.
# Usage: scripts/scale.sh [model-alias]   env: CCG2=<Amendment 13 method id, empty to skip v2>, DEADLINE=<epoch seconds>,
#        MOCK=1 (dry run on MockLLM; set FPR_RUNS to a scratch directory)
set -u
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
MODEL="${1:-$(uv run --frozen python -c "import yaml;print(yaml.safe_load(open('configs/scale.yaml'))['model'])")}"
PRIMARY="$(uv run --frozen python -c "import yaml;print(yaml.safe_load(open('configs/scale.yaml'))['model'])")"
TAG=""; [ "$MODEL" != "$PRIMARY" ] && TAG="_$MODEL"
SRC="scale_adv_nodef$TAG"
R="uv run --frozen python -m fpr.runner"

left() {  # seconds until the deadline; a large number when none is set
  if [ -n "${DEADLINE:-}" ]; then echo $(( DEADLINE - $(date +%s) )); else echo 999999; fi
}
step() {  # run one runner command, killed at the deadline (the runner resumes; unfinished rows are reported as incomplete)
  local t; t="$(left)"
  if [ "$t" -le 60 ]; then echo "SCALE_SKIP deadline: $*"; return 1; fi
  echo "SCALE_STEP $(date -Is) $*"
  timeout --signal=INT "$t" $R "$@" --model "$MODEL" ${MOCK:+--mock}
}

step adv --exp "$SRC" --tasks banking,slack,travel,workspace --subset scale || exit 1
uv run --frozen python - "${CCG2:-}" <<'PY' > /tmp/scale_steps.$$
import sys, yaml
for s in yaml.safe_load(open("configs/scale.yaml"))["steps"]:
    m = sys.argv[1] if s["method"] == "v2" else s["method"]
    if m:
        print(s["kind"], m, "+".join(s["suites"]))
PY
while read -r KIND METHOD SUITES; do
  step "$KIND" --src "$SRC" --method "$METHOD" --exp "scale_${KIND}_${METHOD}$TAG" --subset "scale:$SUITES" || break
done < /tmp/scale_steps.$$
rm -f /tmp/scale_steps.$$
echo "SCALE_QUEUE_DONE $(date -Is)"
