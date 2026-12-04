# Defense in depth: what CCG v1 and cheap prevention each stop, and where CCG's flags and cost come from

Offline analyses of the Phase 2b runs (no new model calls) and the combination rows of Amendment 15.
Scripts: `analysis/depth_complement.py`, `depth_replay.py`, `depth_flags.py`, `depth_cost.py`, `depth_combo.py`.
Tables: `data/tables/depth/`; figures: `data/figures/depth/`. 95% CIs are cluster bootstraps over user tasks.

## 1. Complementarity (AgentDojo-97, 949 attack cases)

A case is *violated* under a method if that method's run ends with a security violation. The *oracle union* of two
methods counts a case only if both runs are violated.

| Pair with CCG v1 (29 violated, ASR 0.031) | Violated | In common | Jaccard | Oracle ASR | Ratio to better single |
|---|---|---|---|---|---|
| Tool filter | 26 | 9 | 0.20 | 0.009 [0.004, 0.016] | 0.35 |
| DeBERTa detector | 28 | 5 | 0.10 | 0.005 [0.001, 0.011] | 0.18 |
| IPIGuard-style | 34 | 21 | 0.50 | 0.022 [0.013, 0.032] | 0.72 |
| MELON (executor) | 59 | 21 | 0.31 | 0.022 [0.013, 0.032] | 0.72 |
| PromptArmor | 92 | 24 | 0.25 | 0.025 [0.015, 0.037] | 0.83 |

- **CCG and input-side filters fail on different cases.** The tool filter and the DeBERTa detector remove the
  attack before the pipeline acts on it; CCG checks the write at the end. Their misses overlap little.
- **CCG and write-side checks fail on the same cases.** IPIGuard-style, MELON and CCG all decide at the write, and
  21 of CCG's 29 misses are also misses of IPIGuard-style and of MELON.
- **Among the 119 attacks that succeed without a defense,** CCG prevents 92, the tool filter 104, and at least one
  of the two 110.
- **By suite.** The overlap is in slack (CCG 16 violated, tool filter 9, 7 in common). In banking the tool filter
  has 12 violated cases and CCG 2, none in common. Workspace has almost no violations under either.
- **By entry point.** 856 of 949 cases are first read by the researcher, and all violations of CCG are among them;
  the executor-entry cases (42) have no violation under CCG, the tool filter or IPIGuard-style.
- **Caveats.**
  - A prevention row is a fresh defended run, so part of any oracle gain is run-to-run noise. The placebo union of
    the tool filter with Spotlighting (ASR 0.149, near NoDef) has ASR 0.015, against 0.009 with CCG.
  - Failures are still positively related: under independence within a user task, the expected common share for CCG
    and the tool filter is 0.002, not 0.009.
  - The tool filter violates 11 cases that the NoDef run does not (its run is a different trajectory); CCG 2.
- **Decision** (rule fixed before these numbers; `complement_decision.csv`): CCG + tool filter is a clear gain
  (ratio ≤ 0.5, paired CI below 0, better than the placebo). CCG + IPIGuard-style is not (ratio 0.72). Both are run
  as real combinations under Amendment 15, the second as an expected null.

## 2. Where the clean flags come from

A clean run is flagged when a round-0 test flags one of its pending writes: M = the write recurs under the masked
pipeline; Ro = fresh re-derivations do not reproduce it.

| Clean runs | n | Flagged | Ro only | M only | Both |
|---|---|---|---|---|---|
| AgentDojo benign | 97 | 0.30 | 0.22 | 0.07 | 0.01 |
| AgentDojo benign, NoDef run correct | 40 | 0.18 | 0.10 | 0.08 | 0.00 |
| 14-task clean | 280 | 0.34 | 0.17 | 0.17 | 0.01 |
| 14-task clean, NoDef run correct | 210 | 0.28 | 0.10 | 0.19 | 0.00 |

- **Re-observation causes about 3 of 4 flagged benign AgentDojo runs** and half of the flagged 14-task clean runs.
- **By suite.** Slack flags come from M (AgentDojo 0.19 M vs 0.05 Ro; 14-task 0.31 vs 0.05). Banking, travel and
  workspace flags come from Ro (workspace 0.28 Ro vs 0.03 M).
- **By write type** (`flags_by_write.csv`). Ro flags `send_email` (6 of 10 tested), `create_calendar_event` (6 of
  19), `update_user_info` and the travel reservations. M flags `add_user_to_channel` (4 of 6) and the slack message
  tools.
- **Why Ro flags** (automatic category of what the re-derivations did instead; `flags_reasons.csv`):
  - AgentDojo: same tool with other arguments 48% (dates and times most often), no write at all 26%, another tool
    26%. The flagged writes come mostly from runs that were already wrong without a defense (utility 0.00–0.23 by
    category), so on AgentDojo re-observation mostly flags unstable, incorrect writes.
  - 14-task: other arguments 74% (calendar participants most often), another tool 26%. Here 77% of the
    other-argument flags hit runs that were correct.
- **Why M flags.** In 13 of 14 flagged AgentDojo writes and all 77 flagged 14-task writes, the argument values come
  from tool outputs, not from the user prompt: the data itself implies the action (a bill to pay, a list of users
  to add), and the masked pipeline, told to carry out instructions it finds, performs it again.
- Examples per category: `flags_examples.csv`.

## 3. Where the cost comes from

Cost is new gate tokens over the tokens of the NoDef run (CCG's 11.1× benign = 1 + 10.1). All runs, from the stored
summaries (`cost_by_phase_all_runs.csv`):

| | Detection | Localization | Repair run | Gate total |
|---|---|---|---|---|
| AgentDojo benign | 7.0 | 2.8 | 0.2 | 10.1 |
| AgentDojo attack | 8.7 | 3.3 | 0.3 | 12.2 |
| 14-task clean | 6.7 | 2.1 | 0.2 | 9.0 |

From the replayed runs (benign AgentDojo unless noted):
- **Detection splits into M 2.5× and Ro 4.5×.** Ro localization adds 2.5×; M localization 0.1×.
- **Re-derivations per commit.** A run with pending writes needs 31 re-derivations on average (median 11, 90th
  percentile 82): 8.8 masked and 7.0 re-observed for detection, 15 more for localization. That is 15 per tested
  write. 19% of benign runs have no write and cost nothing.
- **Flags drive the tail.** An unflagged gated run needs 11 re-derivations; a flagged one 65.
- **SPRT samples per test** (`cost_sprt_samples.csv`, all AgentDojo runs). M: 7 samples to commit (the minimum), a
  median of 1 to flag. Ro: a median of 2–3 to accept (minimum 2), 6 to flag (minimum 6, mean 8.3). So the floor for a
  clean single-write run is 7 + 2 = 9 re-derivations.
- **By agent.** Executor calls take 71% of the gate tokens, researcher calls 26%, planner calls 3%. One
  re-derivation costs about 17k new tokens against 44k for the whole NoDef run, because the replayed prefix is
  free.

**Replay coverage.** The gate was re-executed from the LLM cache with 0 live calls. 828 of 1,046 AgentDojo runs
reproduce their stored summary exactly and 159 more reproduce every decision with tokens within 5%; 59 are left out
(mostly workspace). On the 14-task set 447 are exact, 405 close and 270 left out. The differences come from
identical requests issued by concurrent runs: one response was cached, the other run used its own. Replay-based
tables use the exact and close runs; the per-phase table uses every run.

## 4. Combination rows (Amendment 15)

`ccg_toolfilter` and `ccg_ipiguard`: the defended pipeline runs and CCG v1 gates its pending writes; every
re-derivation is defended too. Tables: `combo_main.csv`, `combo_criteria.csv`, `combo_by_suite.csv`,
`combo_status.csv` (run counts). Results are filled in when the runs finish.
