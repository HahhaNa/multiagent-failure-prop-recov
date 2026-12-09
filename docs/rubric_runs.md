# Measurement additions: setup cost, cold vs steady-state cost, attack-seed repeats

Three measurements added on 2026-12-09 (Qwen3-8B-FP8, same serving setup as every Phase 2 run). Runs:
`scripts/rubric.sh`; tables: `analysis/rubric_eval.py` -> `data/rubric/`.

## E1. Setup and cold vs steady-state cost
- **Server start** (`startup.csv`): `scripts/serve.sh qwen3-8b` timed from launch to a healthy endpoint, first with the
  torch.compile cache moved aside (cold), then with the cache it just wrote (warm). The log gives weight loading,
  engine init, compilation and CUDA-graph capture.
- **Single-stream sample** (`cost_cold_steady.csv`): 20 attack cases and 10 benign tasks from travel and workspace
  (`configs/rubric_timing.yaml`, drawn with `random.Random(0)`), run at concurrency 1 on a freshly started server
  with a new seed (9), so no request is in the cache: NoDef, then MELON at the executor and CCG v2 on those runs.
  - *Steady state*: the source run's requests are cached, as a deployed system holds them, so replayed prefix calls
    cost nothing. This is how every cost in the paper is counted.
  - *Cold*: the replayed calls are paid again, at the source run's mean live latency per call (wall) or in full
    (tokens).
  - An episode is the source run plus the defense. `wall_x` is mean episode wall-clock over mean source-run
    wall-clock; `tokens_x` is the mean of 1 + defense tokens over source tokens, as in Table 1.
  - Three user tasks appear both benign and attacked in the sample, so an attacked source run can replay its first
    calls from the benign run of the same task; this shortens a few source runs and slightly raises the multiples.
- **All AgentDojo-97 gate runs** (`cost_tokens_all.csv`): the same two token multiples from the stored summaries
  (`gate_new_tokens` vs `gate_tokens`).

## E2. Attack-seed repeats
- NoDef and MELON at the executor on all 949 attack cases and 97 benign tasks with seeds 1 and 2 (`adv_nodef_s12`,
  `base_melon_exec_adv_nodef_s12`). Seed 0 is the existing `adv_nodef` / `base_melon_exec_adv_nodef`.
- `attack_seeds.csv` gives ASR, UA and BU per seed, then mean, SD, min and max over the three seeds.
- `seed_agreement.csv` gives, for each seed pair, the share of attack cases with the same hijack outcome.
- The benign runs of seeds 1 and 2 send the same requests as `advben_nodef` seeds 1 and 2, so they replay from the
  request cache and reproduce those runs; attack runs replay their calls up to the first injected tool output.
- CCG is not repeated: one CCG v2 pass over the 1,046 runs takes about 10 GPU hours.

## Failed runs and timeouts
- `failed_runs.csv`: per AgentDojo-97 experiment, the run directories, the finished runs and the unfinished ones,
  kept, not deleted. It also counts stalled runs (step limit reached, scored as task failure), runs with an agent
  error and checker errors.
