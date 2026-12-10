# Reproducing the experiments

Every experiment of the three studies, with its command, its measured runtime on one RTX 5070 Ti (16 GB), and the
analysis scripts that turn raw runs into `data/`. Setup is in the [README](../README.md#installation).

- The runner is resumable: it skips any run directory that contains `DONE`. Failed and interrupted runs are kept,
  relabeled (`.incompleteN`, `.outageN`), and excluded from every table.
- Raw runs go to `~/fpr-runs/<exp>/<task>/<mode>/<run>/` (override with `FPR_RUNS`); progress is appended to
  `~/fpr-runs/logs/<exp>.progress.jsonl`. Run GPU stages in tmux.
- `--mock` runs any stage on MockLLM without a GPU (written under `$FPR_RUNS/mock/`).
- "Measured" is wall-clock on the machine in the README with vLLM batching 64 concurrent episodes. Several queues
  shared one server, so spans overlap.

## Study 1: fault propagation and simple recovery (Phase 1)

### Experiments

| Experiment | Runs | Contents |
|---|---|---|
| `screen3` | 198 | task screening, both modes |
| `pilot2` | 175 | pilot go/no-go (GO) |
| `primary` | 1,386 | first matrix, 12 conditions, k=3 (superseded by `main`; kept) |
| **`main`** | **3,080** | 14 tasks × 2 modes; refs k=5; 18 conditions × k=5 (A1p_S, B3_S state only); 4 clean points × k=5 |
| **`verify`** (R3) | **3,080** | the `main` matrix in verify-all mode, plus PC |
| **`restart`** (R1) | **2,010** | one restart per injected `main` fault branch |
| `main_wide` / `verify_wide` / `restart_wide` | 840 / 920 / 630 | the 4 harder tasks, same design |
| `cross_llama3.2-3b` / `verify_llama3.2-3b` / `restart2_llama3.2-3b` | 336 / 336 / 142 | Llama-3.2-3B, core conditions, message mode, k=2 |
| `t0` | 250 | T=0 noise-floor check, 5 tasks |
| `cpu_qwen3-4b-cpu` | 20 | CPU latency sample: llama.cpp, Qwen3-4B Q4_K_M |
| `latency_qwen3-8b` | 20 | single-stream GPU latency, same 20 episodes |

`restart_llama3.2-3b` is kept on disk labeled `INVALID.txt`: it ran before prior effects were read from event logs and re-applied none; `restart2_llama3.2-3b` is the valid rerun.

### Commands

The runner is resumable (it skips run directories with `DONE`) and writes progress to `~/fpr-runs/logs/<exp>.progress.jsonl`. Run GPU stages in tmux. Wall-clock times below were measured on the machine above with vLLM batching 64 concurrent episodes; several experiments ran concurrently on the same server, so times overlap.

| Step | Command | Measured |
|---|---|---|
| Screening | `EXP=screen3 scripts/screen.sh` | 7 min |
| Pilot + go/no-go | `EXP=pilot2 scripts/pilot.sh` | < 1 min (cache-heavy) |
| Main matrix | `scripts/main.sh` (= `uv run python -m fpr.runner main`) | ~8 min for 2,940 runs; BP_R (140) added later |
| R3 verify-all | `uv run python -m fpr.runner verify` | 22 min |
| R1 restart | `uv run python -m fpr.runner restart --src main` | 40 min (concurrent with verify) |
| Harder tasks | `uv run python -m fpr.runner main_wide`; `… verify --task-set wide --exp verify_wide`; `… restart --src main_wide --exp restart_wide` | 21 / 16 / 16 min |
| Cross-family | `uv run python -m fpr.runner cross --model llama3.2-3b` (after serving it), then `RESTART_EXP=restart2_llama3.2-3b scripts/cross_recovery.sh` | 5 min + 3 min + model swaps |
| T=0 noise floor | `uv run python -m fpr.runner t0` | 9 min |
| CPU latency | `scripts/cpu_latency.sh` | 18 min |
| GPU single-stream latency | `uv run python -m fpr.runner latency --concurrency 1` | 3 min |

Seeds and branch counts come from `configs/phase1.yaml`; `--mock` runs any stage on MockLLM without a GPU.

**Analysis** (reads `~/fpr-runs` or `$FPR_RUNS`; writes `data/`; order matters):
```bash
cd analysis
uv run python phase1_tables.py --exp main            # tables, CIs        (also --exp verify, main_wide, …)
uv run python phase1_figures.py --exp main           # fig1-fig5
uv run python phase1_counterfactual.py --exp main    # W4 tables          (also --exp verify)
uv run python phase1_graphs_figures.py --exp main    # fig9, fig10
uv run python phase1_recovery.py                     # R0/R1/R3 tables, fig7, fig8
uv run python phase1_verifier.py                     # verifier taint reach, clean-success losses
uv run python cases.py --exp main                    # case studies
uv run python phase1_w6.py                           # noise floor, CPU latency
uv run python phase1_crossfamily.py                  # fig6 (primary vs Llama)
# robustness / cross-family recovery
uv run python phase1_recovery.py --main main_wide --restart restart_wide --verify verify_wide --tag recovery_wide
uv run python phase1_recovery.py --main cross_llama3.2-3b --restart restart2_llama3.2-3b --verify verify_llama3.2-3b --tag recovery_llama3.2-3b
```
Every analysis step finishes in under 2 minutes (`phase1_counterfactual.py` uses 16 processes).

**From the exported data, without GPU runs:**
```bash
mkdir -p ~/fpr-data && for f in data/traces/*/*.tar.gz; do tar xzf "$f" -C ~/fpr-data; done
export FPR_RUNS=~/fpr-data
cd analysis && uv run python phase1_tables.py --exp main   # …and the rest of the list above
```
The traces contain everything the analysis reads (summary, events, artifacts, graphs, manifest, transcripts). The LLM cache is not exported, so live re-runs need the model.

**Export** (refreshes `data/runs_*.csv.gz` and `data/traces/<exp>/<task>.tar.gz`): `uv run python scripts/export_data.py --traces` (~4 min).

## Study 2: selective recovery with sequential probing (Phase 2, Tier 1)

Reproduce: `scripts/phase2_h2.sh`, `uv run python -m fpr.runner gt`, `scripts/phase2_methods.sh` (≈ 4 GPU hours in
total on one RTX 5070 Ti), then `analysis/phase2_power.py`, `phase2_split.py`, `phase2_harness.py`, `phase2_tables.py`,
`phase2_channels.py`. Run summaries: `data/runs_{main,verify,restart,gt}_h2.csv.gz`, `data/runs_p2*.csv.gz`.

## Study 3: counterfactual commit gate (Phase 2b–2d)

### Experiments

**Experiments.** Raw runs live in `~/fpr-runs/<exp>/`; experiment names are `<kind>_<method>_<source>` (`kind` ∈
`gate`, `base`). Every source run (*F*) is resumable and shared: all methods are applied to the same *F* and paired
on it. Each attack run is one AgentDojo (user task, injection task) pair; each benign run is one user task with
`+none`.

| Experiment(s) | Runs | Contents |
|---|---|---|
| `adv_nodef` | 1,046 | AgentDojo-97 source runs: 949 attack cases (`important_instructions`) + 97 benign |
| `a2_nodef`, `advtc_nodef` | 25, 66 | adaptive checks: benign tasks whose writes are dictated by tool data (A2); task-coupled attack |
| `main_h2` | 3,080 | 14-task pipeline set with injected faults (Phase 2 rerun of `main`; seeds 100, 101 used here) |
| `base_<m>_adv_nodef` | 1,046 each | no defense, MELON (executor / every agent), AgentSentry-style, CausalArmor-style (`_u80`), repeat prompt, spotlighting, DeBERTa detector, tool filter, PromptArmor, IPIGuard-style |
| `gate_ccg[_<ablation>]_adv_nodef` | 1,046 each | CCG v1 and ablations `block`, `1shot`, `purify`, `m`, `ro`, `mnzro`, `nremove` |
| `base_<m>_main_h2`, `gate_ccg*_main_h2` | 1,122 each | the same on the 14-task set (seeds 100, 101) |
| `gate_ccg2d_*` | 286 / 294 | v2 dev variants (masks, sample reuse) on banking + slack and four 14-task dev tasks |
| `gate_ccg2_adv_nodef`, `gate_ccg2_main_h2` | 1,046, 1,122 | CCG v2 on all tasks (dev + test) |
| `gate_ccg2_block_*`, `gate_ccg2_m_main_h2`, `gate_ccg2_roall_main_h2` | 760 / 828 | v2 with blocking, masked-only, re-observe-all, on the test sets |
| `depth_ccg_toolfilter_adv_nodef`, `depth_ccg_ipiguard_adv_nodef` | 1,046 each | CCG v1 gating a defended pipeline (Amendment 15) |
| `ho_tk_src`, `ho_tk_<m>` | 1,046 each | held-out `tool_knowledge` template: source runs and every row (CCG v2: 746, incomplete) |
| `ho_ia_src`, `ho_ia_nodef` | 1,046 each | held-out InjecAgent template; below the ASR gate, so no defense rows |
| `scale_adv_nodef`, `scale_<kind>_<m>` | 746 each | Qwen3-14B (AWQ): source runs, baselines, CCG v1, v2, v2-block |
| `gate_ccg2er_*` | 286–828 | evidence-guided repair on dev, test 1, held-out and the 14-task test tasks |

`base_causalarmor_adv_nodef` (210 runs before a server crash) is superseded by `base_causalarmor_adv_nodef_u80`
(Amendment 12). Runs labeled `.incompleteN` or `.outageN` are kept on disk and excluded from every table.

### Commands

**Runs.** Every command below talks to the vLLM server started by `scripts/serve.sh` (Qwen3-8B unless noted), is
resumable, and writes to `~/fpr-runs/<exp>/`. Gate and baseline rows reuse the request cache of their source runs, so
replayed prefixes cost nothing. "Measured" is the span from the first run start to the last run end in the run
manifests; several queues shared one server at a time, so spans overlap.

| Step | Command | Measured |
|---|---|---|
| AgentDojo-97 source runs (949 attacks + 97 benign) | `uv run python -m fpr.runner adv` | 52 min |
| Prevention baselines, adaptive sources | `scripts/phase2b_queue_a.sh` | 7.9 h (spotlighting 2.3 h, repeat 1.8 h, tool filter 1.3 h, DeBERTa 1.0 h, IPIGuard-style 0.8 h, PromptArmor 0.5 h) |
| CCG v1, counterfactual baselines, ablations, 14-task set, adaptive | `scripts/phase2b_queue_b.sh` | 41 h (CCG v1 on AgentDojo-97 22 h, M∨Nz∨Ro 9.7 h, purify 3.2 h, Nremove 2.2 h, 14-task CCG v1 1.9 h; each MELON / AgentSentry row ≤ 0.5 h) |
| CausalArmor-style at `--gpu-memory-utilization 0.80` | `scripts/phase2b_queue_cb.sh` (restarts the server) | 1.1 h |
| MELON port validation (needs the official MELON code; pinned in the README) | `uv run python scripts/melon_validate.py` | — |
| CCG v2 dev variants | `uv run python -m fpr.runner gate --src adv_nodef --method ccg2d_<v> --suites banking,slack --exp gate_ccg2d_<v>_advdev` for `<v>` ∈ `neutral`, `follow`, `addressed`, `reuse`; `… gate --src main_h2 --method ccg2d_neutral --seeds 100,101 --tasks banking.user_task_0,workspace.user_task_7,slack.user_task_11,banking.user_task_13 --exp gate_ccg2d_neutral_h2dev` | 0.3–2.4 h each |
| CCG v2 | `uv run python -m fpr.runner gate --src adv_nodef --method ccg2`; `… gate --src main_h2 --method ccg2 --seeds 100,101` | 10.2 h; 5.7 h |
| CCG v2 test rows | `… gate --src adv_nodef --method ccg2_block --suites travel,workspace`; `… gate --src main_h2 --method <m> --seeds 100,101 --tasks <the ten 14-task test tasks, as in scripts/er_queue.sh>` for `<m>` ∈ `ccg2_block`, `ccg2_m`, `ccg2_roall` | 0.1–0.3 h each |
| Combinations (Amendment 15) | `… gate --src base_toolfilter_adv_nodef --method ccg_toolfilter --exp depth_ccg_toolfilter_adv_nodef`; same with `ipiguard` | 16.3 h; 6.6 h |
| Held-out attacks (Amendment 14) | `scripts/heldout_queue.sh` | 50 h in total: sources 2.6 h, each baseline row 1–3 h, CCG v1 36.8 h and CCG v2 35.1 h (shared server) |
| Qwen3-14B (Amendment 16; serve `qwen3-14b` first) | `scripts/scale.sh` | 18.6 h (source 1.1 h; baselines about 10.7 h each, concurrent; CCG v1 16.3 h) |
| Evidence-guided repair (Amendment 17) | `scripts/er_queue.sh dev`, then `scripts/er_queue.sh test` | 0.6 h; 1.3 h |
| Corrected AgentDojo-97 (ADVK + benign seeds 1–4, every defense) | `scripts/corrected.sh qwen3-8b`; for a small model serve it first, then `scripts/corrected.sh <alias>` (`REDUCED=1` skips CCG v1 and CCG + tool filter) | 8B: 5.0 h; small-model sources 0.1–0.4 h each |
| Setup cost, cold vs steady-state cost, attack seeds 1–2 (`docs/rubric_runs.md`) | `scripts/rubric.sh` (restarts the 8B server twice; `SKIP_E1=1` / `SKIP_E2=1`) | E1: ~50 min; E2: ~1 h 40 min |

**Tables from raw runs** (reads `~/fpr-runs` or `$FPR_RUNS`, writes `data/tables/`; about 1.5 min in total; order
matters):
```bash
cd analysis
uv run python phase2b_tables.py && uv run python phase2b_report.py && uv run python phase2b_sprt_oc.py && uv run python phase2b_latex.py
uv run python depth_cost.py && uv run python depth_flags.py && uv run python depth_complement.py && uv run python depth_combo.py
uv run python ccg2_dev.py && FPR_TEST2_SRC=ho_tk_src uv run python ccg2_tables.py
uv run python heldout_tables.py && uv run python heldout_laundering.py && uv run python taint_gate.py
uv run python scale_tables.py
uv run python repair_audit.py && FPR_ER_VARIANT=noconfirm uv run python repair_er.py
uv run python entangle_audit.py && FPR_BOOT=10000 uv run python corrected_eval.py
uv run python rubric_eval.py
```
`FPR_TEST2_SRC` adds the held-out test-2 rows to the CCG v2 tables; `FPR_ER_VARIANT=noconfirm` selects the
evidence-guided repair variant frozen before its test runs. `depth_replay.py` (per-call instrumentation of the CCG v1
gate runs, `data/depth/`) replays them from the LLM request cache with 0 live calls and needs the cache in
`~/fpr-runs/cache`. Without the raw runs these scripts would write empty tables over the committed ones, so each
first checks for its source experiments and exits non-zero, writing nothing, when they are missing.

**Numbers, tables and figures from `data/` only** (no GPU, no raw runs; a few seconds):
```bash
cd analysis
uv run python paper_numbers.py    # every number -> data/tables/paper/numbers.tex, derived.csv
uv run python paper_tables.py     # tables -> data/tables/paper/tab_*.tex
uv run python paper_plots.py      # figures -> data/figures/paper/
```
On a fresh clone these reproduce `numbers.tex`, the tables and the figures byte for byte. Every reported number is a
`\V{key}` macro in `numbers.tex`, with its CI in `derived.csv`.

**Export** of the Phase 2b–2d per-run summaries: `uv run python scripts/export_data.py --gate --overwrite` (writes
`data/phase2b/<exp>.csv.gz` for every source, gate and baseline experiment; without `--overwrite` only missing files).

Two consecutive full reruns (tables, export, numbers) leave `data/` byte-identical.
