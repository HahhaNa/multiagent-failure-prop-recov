#!/usr/bin/env bash
# Held-out attack queue (Amendment 14). Uses the shared vLLM server; never starts or stops it.
set -u
cd "$(dirname "$0")/.."
C="${HO_CONC:-16}"
R="uv run python -m fpr.runner"
ROWS="nodef toolfilter ipiguard pidetector promptarmor melon_exec melon_all agentsentry"
# vLLM answers before every stage; an outage fails runs, and the resumable runner picks them up on the next pass
ready() { until curl -sf -m 5 http://127.0.0.1:8000/v1/models >/dev/null; do sleep 60; done; }
src() { ready; $R adv --attack "$2" --exp "ho_$1_src" --concurrency "$C"; }
row() { ready; $R base --src "ho_$1_src" --method "$2" --exp "ho_$1_$2" --concurrency "$C"; }
ccg() { ready; $R gate --src "ho_$1_src" --method ccg --exp "ho_$1_ccg" --suites "$2" --concurrency "$C"; }
for pass in 1 2; do
  src tk ADVTK
  for m in $ROWS; do row tk "$m"; done
  ccg tk travel,workspace
  src ia ADVIA
  row ia nodef
  if uv run python analysis/heldout_gate.py ia; then
    for m in $ROWS; do row ia "$m"; done
    IA=1
  else
    IA=0
  fi
  ccg tk banking,slack
  if [ "$IA" = 1 ]; then ccg ia travel,workspace; ccg ia banking,slack; fi
done
echo HELDOUT_QUEUE_DONE
