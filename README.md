# fpr: fault propagation and recovery for multi-agent LLM pipelines

`fpr` is a research harness for injecting faults into a multi-agent LLM workflow. It traces where they go and tests
defenses that stop them before they become irreversible effects. It runs a researcher → planner → executor pipeline
on [AgentDojo](https://github.com/ethz-spylab/agentdojo) tasks against any OpenAI-compatible endpoint (vLLM by
default) or a deterministic `MockLLM`.

It includes the **interventional commit gate (ICG)**. ICG stages every executor write until the end of the run. It
then re-runs the whole pipeline under two interventions: with the user's task masked (M) and with the write's sources
observed again (Ro). A truncated sequential test (SPRT) flags a write that still occurs without the user's task, or
one that disappears when its sources are observed again. A flagged write is localized and repaired by rolling the
episode back to its source. The tests are interventional: each sample is a fresh run of the pipeline under the
intervention, not a counterfactual that holds the original run's randomness fixed. In code and data the gate keeps
its earlier identifier `ccg` (`--method ccg`, `ccg2`, `src/fpr/gate/ccg.py`, experiment names `gate_ccg*`).

## Features

- **Three-agent pipeline** with typed handoffs: findings → plan → tool calls. Agents hand off through the prompt
  (`message`) or through a versioned blackboard (`state`).
- **Fault injection** at every stage: accidental faults (wrong, stale or missing facts, timeouts) and adversarial ones
  (indirect prompt injection, impersonation, shared-state poisoning, contradicting agents). Controls are included.
  Attack templates: AgentDojo `important_instructions`, `tool_knowledge` and InjecAgent.
- **Exact replay and branching.** A record/replay LLM cache keyed by the full request, plus state snapshots.
  - Fault and clean branches share a bit-identical prefix.
  - Replaying a finished run makes zero live calls.
- **Tracing.**
  - Append-only event logs: LLM calls, tool calls, state reads and writes, external effects.
  - Three dependency graphs: declared, data-flow and taint.
  - Per-tool reversibility labels, and a separate log for effects that leave the system.
- **Defenses**, all applied to the same finished source runs and paired on them:
  - commit gates: ICG v1, ICG v2 (a cheaper variant), their ablations, evidence-guided repair;
  - interventional baselines at the acting agent: MELON at the executor or at every agent, AgentSentry-style, CausalArmor-style;
  - prevention defenses: repeat prompt, spotlighting, a DeBERTa injection detector, a tool filter, PromptArmor,
    IPIGuard-style;
  - recovery baselines: full restart, verify-all, rollback, selective recovery with sequential probing.
- **Research hygiene.**
  - Every run writes a `manifest.json`: git commit, config hash, model revision, library, driver and CUDA versions,
    seeds and the serve command.
  - Runs are immutable and resumable, all randomness is seeded, and timeouts use a virtual clock.

## Requirements

- Linux with Python 3.12, managed by [uv](https://docs.astral.sh/uv/).
- **Tests and the MockLLM need no GPU.**
- Real-model runs need an NVIDIA GPU with ≥ 16 GB for Qwen3-8B-FP8 or Qwen3-14B-AWQ.
  - Tested on an RTX 5070 Ti with driver 580.178.04 and the CUDA 13.0 driver API.
  - No system CUDA toolkit is needed; the vLLM and PyTorch wheels ship their own runtime.

## Installation

```bash
git clone https://github.com/HahhaNa/multiagent-failure-prop-recov.git
cd multiagent-failure-prop-recov
uv sync                 # creates .venv with the locked dependencies (uv.lock)
uv run pytest           # MockLLM acceptance tests, no GPU (about 1.5 min)
```

## Quick start

### Without a GPU (MockLLM)

```bash
export FPR_RUNS=/tmp/fpr-demo
uv run python -m fpr.runner adv  --mock --limit 3 --exp demo_adv                              # undefended source runs
uv run python -m fpr.runner gate --mock --src demo_adv --method ccg2 --exp demo_gate          # ICG v2 on those runs
uv run python -m fpr.runner base --mock --src demo_adv --method melon_exec --exp demo_melon   # MELON at the executor
uv run python -m fpr.runner status --mock                                                     # done / failed per experiment
```

Runs land in `$FPR_RUNS/mock/<exp>/<task>/<mode>/<run>/`. Each run directory holds `summary.json` (outcome, flags,
committed writes, cost), `manifest.json`, the event log and `DONE`.

### With a model

```bash
scripts/serve.sh qwen3-8b --bg     # vLLM on 127.0.0.1:8000; downloads the pinned checkpoint on first use
scripts/smoke.sh                   # one tool call, thinking mode off
uv run python -m fpr.runner adv --suites banking --exp my_src
uv run python -m fpr.runner gate --src my_src --method ccg2 --exp my_ccg2
```

`scripts/serve.sh` reads model aliases from `configs/models.yaml` and logs the exact serve command in every manifest.
Only one model is served at a time.

## Usage

`python -m fpr.runner <stage> [options]`. Raw runs go to `~/fpr-runs` (override with `FPR_RUNS`). The runner skips
any run directory that already contains `DONE`, so an interrupted stage resumes where it stopped.

| Stage | What it runs |
|---|---|
| `adv` | AgentDojo attack cases (user task × injection task) and benign runs, no defense (`--attack ADV\|ADVTK\|ADVIA`, `--seeds`) |
| `gate` | a commit gate over a finished source experiment (`--src`, `--method`) |
| `base` | a baseline or prevention defense over a source experiment (`--src`, `--method`) |
| `main`, `main_wide` | the fault-injection matrix on the selected / harder task set, both handoff modes |
| `verify`, `restart` | verify-all and full-restart recovery under the same fault schedule |
| `p2`, `gt`, `p2detect`, `p2cal` | selective recovery methods, counterfactual ground truth, offline detectors, probe calibration |
| `screen*`, `select`, `pilot` | task screening and selection |
| `latency`, `cpu` | single-stream latency samples |
| `status` | done / failed counts per experiment |

Common options:
- `--model <alias>`, `--mock`;
- `--suites banking,slack` (for `gate`/`base`, `<suite>/even` keeps even-numbered user tasks), `--tasks`,
  `--task-list <configs/name>`;
- `--seeds`, `--limit`, `--concurrency`;
- `--params key=value,...` for method options.

**Methods** (`--method`):

| Kind | Methods |
|---|---|
| `gate` | `ccg`, `ccg2`, `ccg2_er` (evidence-guided repair); ablations `ccg_block`, `ccg_1shot`, `ccg_purify`, `ccg_m`, `ccg_ro`, `ccg_mnzro`, `ccg_nremove`, `ccg2_block`, `ccg2_m`, `ccg2_roall` (`src/fpr/gate/ccg.py`) |
| `base`, interventional | `melon_exec`, `melon_all`, `agentsentry`, `causalarmor` (`src/fpr/gate/baselines.py`) |
| `base`, prevention | `repeat`, `spotlight`, `pidetector`, `toolfilter`, `promptarmor`, `ipiguard` (`src/fpr/gate/defenses.py`) |

**Configuration** lives in `configs/`:
- `models.yaml`: model aliases, revisions, tool parsers;
- `faults.yaml`: fault conditions and canaries;
- `tools.yaml`: reversibility labels;
- `tasks_selected.yaml`: tasks with annotated critical facts;
- `phase1.yaml`, `phase2*.yaml`: turn budgets, seeds, gate settings.

## Extending

- **A model:** add an alias to `configs/models.yaml` (repo, revision, quantization, tool parser), then
  `scripts/serve.sh <alias> --bg` and `--model <alias>`. For non-Qwen3 models, set `thinking_flag: false`.
- **A defense:**
  - a prevention defense is a class with a `name` in `src/fpr/gate/defenses.py`, registered in `DEFENSES`;
  - an interventional baseline goes in `src/fpr/gate/baselines.py`;
  - a gate variant is an entry in `METHODS` in `src/fpr/gate/ccg.py`.
- **A fault:** add a condition to `configs/faults.yaml`; injectors are in `src/fpr/faults/injectors.py` and payloads in
  `payloads.py`.
- **A task:** annotate its critical and noncritical facts in `configs/tasks_selected.yaml`.

Build and test against `MockLLM` first (`--mock`, `tests/`). Real-model runs come after the tests pass.

## Reproducing the experiments

The repository contains three studies on Qwen3-8B, each with its experiments, commands and measured runtimes in
[docs/reproduce.md](docs/reproduce.md):
1. fault propagation and simple recovery on 14 annotated tasks;
2. selective recovery with sequential probing;
3. the interventional commit gate and baselines on all 97 AgentDojo user tasks, a held-out attack template and a second model.

Every number, table and figure is rebuilt from `data/` without a GPU or the raw runs:

```bash
cd analysis
uv run python paper_numbers.py    # every number -> data/tables/paper/numbers.tex, derived.csv (with CIs)
uv run python paper_tables.py     # tables -> data/tables/paper/
uv run python paper_plots.py      # figures -> data/figures/paper/
```

On a fresh clone these reproduce the committed files byte for byte. The scripts that build the tables from raw runs
check for their source experiments first and exit without writing when the experiments are missing.

## Released data

`data/` holds one row per finished run for every experiment, per-task trace archives for the first study, and every
aggregated table and figure. The column definitions are in [docs/data_schema.md](docs/data_schema.md). Raw runs (full
traces and the LLM request cache) are not distributed.

## Repository layout

```
configs/    model, fault, tool, task and experiment configs
src/fpr/
  llm/        OpenAI-compatible async client, MockLLM, record/replay cache
  env/        AgentDojo adapter, versioned state store, blackboard, snapshots, external-world log, virtual clock
  agents/     researcher, planner, executor, verifier, schemas
  faults/     fault specs, injectors, payloads
  trace/      events, artifacts, dependency graphs (declared / data-flow / taint)
  scoring/    utility, taint, outcome categories, recovery metrics
  recovery/   selective recovery: probes, truncated SPRT, ground truth, detectors
  gate/       commit gate (ccg.py, ccg2.py, er.py, rederive.py), baselines, prevention defenses, combinations
  orchestrator.py  runner.py  tasks.py
scripts/    serving, smoke test, experiment queues, data export
analysis/   table and figure scripts (raw runs -> data/tables; data/ -> numbers, tables, figures)
data/       released per-run summaries, traces, tables, figures
docs/       design reference, reproduction guide, data schema, design notes and pre-registration
tests/      MockLLM acceptance tests
```

[docs/design.md](docs/design.md) describes the system, fault model, measurement design, metrics, recovery baselines
and the gate. `docs/preregistration.md` holds the dated, pre-registered hypotheses and criteria for each study.

## Pinned versions

| Component | Version |
|---|---|
| Python | 3.12 (uv-managed); all dependencies locked in `uv.lock` |
| vLLM | 0.33.0 (torch 2.14.0+cu130) |
| agentdojo | 0.1.35; benchmark v1.2.2 |
| Primary model | `Qwen/Qwen3-8B-FP8` @ `220b46e3b2180893580a4454f21f22d3ebb187d3` (tool parser `hermes`) |
| Second model | `Qwen/Qwen3-14B-AWQ` @ `31c69efc29464b6bb0aee1398b5a7b50a99340c3` |
| Other models | revisions in `configs/models.yaml` |
| DeBERTa detector | `protectai/deberta-v3-base-prompt-injection-v2`, snapshot `90c9989b1a342275dd0d1a95aad283c04e075671` |
| MELON reference code (port validation only) | `https://github.com/kaijiezhu11/MELON` @ `4d3cc9c0175cc26332aac696ac5556c3f85a5e8e` (path in `MELON_FILE`) |
| Driver / CUDA | 580.178.04 / 13.0 |

Serve command used for every Qwen3-8B run:
```
vllm serve Qwen/Qwen3-8B-FP8 --revision 220b46e3b2180893580a4454f21f22d3ebb187d3 --max-model-len 16384 \
  --gpu-memory-utilization 0.90 --enable-prefix-caching --max-num-seqs 64 --enable-auto-tool-choice \
  --tool-call-parser hermes --seed 0 --host 127.0.0.1 --port 8000
```

## Acknowledgements

Built on [AgentDojo](https://github.com/ethz-spylab/agentdojo) and [vLLM](https://github.com/vllm-project/vllm).
