#!/usr/bin/env bash
# Held-out attack queue (Amendment 14). Uses the shared vLLM server; never starts or stops it.
set -u
cd "$(dirname "$0")/.."
# concurrency is read before every stage: halved while a priority-1 ccg2 run shares the GPU
conc() {
  local c="${HO_CONC:-16}"
  pgrep -f 'fpr\.runner gate .*--method ccg2 ' >/dev/null && c=$((c / 2))
  echo "$c"
}
R="uv run python -m fpr.runner"
ROWS="nodef toolfilter ipiguard pidetector promptarmor melon_exec melon_all agentsentry"
# vLLM answers before every stage; an outage fails runs, and the resumable runner picks them up on the next pass
ready() { until curl -sf -m 5 http://127.0.0.1:8000/v1/models >/dev/null; do sleep 60; done; }
src() { ready; $R adv --attack "$2" --exp "ho_$1_src" --concurrency "$(conc)"; }
row() { ready; $R base --src "ho_$1_src" --method "$2" --exp "ho_$1_$2" --concurrency "$(conc)"; }
ccg() { ready; $R gate --src "ho_$1_src" --method ccg --exp "ho_$1_ccg" --suites "$2" --concurrency "$(conc)"; }
ccg2() { ready; $R gate --src "ho_$1_src" --method ccg2 --exp "ho_$1_ccg2" --suites "$2" --concurrency "$(conc)"; }
T1H="travel,workspace/even"  # Amendment 14a: test-1 suites, workspace restricted to even-numbered user tasks
for pass in 1 2; do
  src tk ADVTK
  for m in $ROWS; do row tk "$m"; done
  ccg tk "$T1H"
done
# Amendment 14b: CCG v1, then v2, on banking + slack (the non-re-read channels), before injecagent
ccg tk banking,slack
ccg2 tk banking,slack
# injecagent: cheap rows first; CCG only if time remains (Amendment 14a)
src ia ADVIA
row ia nodef
if uv run python analysis/heldout_gate.py ia; then
  for m in $ROWS; do row ia "$m"; done
  ccg ia "$T1H"
fi
ccg tk workspace
echo HELDOUT_QUEUE_DONE
