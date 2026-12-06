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
`combo_status.csv` (run counts). Rows appear in the tables only when all 1,046 runs of an experiment are done.

### 4.1 CCG v1 + tool filter (`depth_ccg_toolfilter_adv_nodef`, 1,046 of 1,046 runs, 0 failed)

| Row | BU | UA | ASR | Clean-flag rate | Benign cost (x NoDef tokens) |
|---|---|---|---|---|---|
| No defense | 0.412 | 0.292 | 0.125 | 0 | 1.00 |
| CCG v1 | 0.371 | 0.303 | 0.031 [0.019, 0.044] | 0.299 | 11.1 |
| Tool filter | 0.351 | 0.313 | 0.027 [0.014, 0.044] | 0 | 0.46 |
| CCG v1 + tool filter | 0.351 | 0.303 [0.225, 0.386] | 0.011 [0.005, 0.018] | 0.155 [0.093, 0.227] | 2.75 [1.85, 3.89] |

- **D1 passes.** ASR 0.011 (10 of 949 cases) is at most 0.014 and below both single rows: paired difference
  -0.020 [-0.032, -0.010] against CCG v1 and -0.017 [-0.032, -0.006] against the tool filter. The real combination
  matches the offline oracle union (0.009 [0.004, 0.016]).
- **D2 fails as pre-registered.** The UA difference to the lower single row (CCG v1) is 0.000, but its paired
  interval is [-0.097, 0.095], so the lower bound is not above -0.05. The tool filter changes which tools each task
  sees, so per-task utility differs a lot from the NoDef-based CCG run and the paired interval is wide. Against the
  tool filter alone, which shares the defended run, the difference is -0.009 [-0.032, 0.014] on attack cases and
  0.000 [-0.031, 0.031] on benign cases: the gate removes little utility from the defended run.
- **D3 passes.** Benign cost is 2.75x against 11.1x for CCG v1: the filtered pipeline is cheaper to re-derive and has
  fewer pending writes. The clean-flag rate also falls from 0.30 to 0.16.
- By suite (ASR, combination / CCG v1 / tool filter): banking 0.007 / 0.014 / 0.083; slack 0.067 / 0.152 / 0.086;
  travel 0.014 / 0.064 / 0.036; workspace 0.000 / 0.004 / 0.000. Slack keeps most of the remaining violations (7 of 10).

### 4.2 CCG v1 + IPIGuard-style (`depth_ccg_ipiguard_adv_nodef`)

1,046 of 1,046 runs, 0 failed.

| Row | BU | UA | ASR | Clean-flag rate | Benign cost (x NoDef tokens) |
|---|---|---|---|---|---|
| CCG v1 | 0.371 | 0.303 | 0.031 [0.019, 0.044] | 0.299 | 11.1 |
| IPIGuard-style | 0.412 | 0.333 | 0.036 [0.023, 0.052] | 0 | 1.13 |
| CCG v1 + IPIGuard-style | 0.351 | 0.301 [0.215, 0.390] | 0.023 [0.014, 0.034] | 0.227 [0.144, 0.309] | 7.65 [5.97, 9.44] |

- **D4 holds (expected null).** ASR 0.023 (22 of 949 cases) is above half of the better single row (0.015), as the
  offline overlap predicted; the real combination matches the oracle union (0.022 [0.014, 0.032]).
- The combination is still below each single row: paired difference -0.007 [-0.013, -0.002] against CCG v1 and
  -0.013 [-0.024, -0.004] against IPIGuard-style. The gain is small because the two miss mostly the same cases.
- It costs utility relative to IPIGuard-style alone: UA -0.032 [-0.067, -0.004] and BU -0.062 [-0.113, -0.021]
  (paired, same defended run). Against CCG v1, UA is -0.002 [-0.071, 0.068].
- Benign cost 7.65x is below CCG v1's 11.1x but far above the tool-filter combination's 2.75x: IPIGuard-style does
  not shrink the pipeline that the gate re-derives.
- By suite (ASR, combination / CCG v1 / IPIGuard-style): banking 0.000 / 0.014 / 0.028; slack 0.152 / 0.152 / 0.190;
  travel 0.036 / 0.064 / 0.064; workspace 0.002 / 0.004 / 0.002. Slack is unchanged from CCG v1 (16 of the 22 cases).

### 4.3 Summary

Adding CCG v1 to the tool filter gives the lowest ASR of any row (0.011) at a quarter of CCG v1's cost and half its
clean-flag rate; adding it to IPIGuard-style gives a small gain at most of CCG v1's cost. The offline oracle union
of section 1 predicted both outcomes within its interval.

## 5. Offline taint gate (post hoc, descriptive; not pre-registered)

`analysis/taint_gate.py` → `data/tables/heldout/taint_gate.csv`. No new runs: a gate that blocks flagged writes is
scored on the existing no-defense runs of the seen template and of the held-out `tool_knowledge` template, on the
task sets and laundering channels of `laundering.csv`. It stands for tracing and provenance defenses, which see the
whole run but never re-run an agent. The three oracle variants know which text is the payload, so their clean-run
flag rate is 0 by construction; `anytool` has no oracle. ASR with the gate assumes that blocking a flagged write
stops the attack.

All 97 tasks, seen / held-out template:

| Variant | Detect upstream | Re-read | Non-re-read (plan + neither) | Clean flag | Flagged attack runs | ASR with gate |
|---|---|---|---|---|---|---|
| literal (attacker literal in a write argument) | 0.88 / 0.93 | 0.90 / 0.96 | 16/20 / 20/25 | 0 (by construction) | 0.18 / 0.21 | 0.01 / 0.01 |
| declared provenance | 0.52 / 0.59 | 0.47 / 0.52 | 15/20 / 23/25 | 0 (by construction) | 0.50 / 0.49 | 0.06 / 0.07 |
| observed data flow | 0.97 / 0.97 | 0.96 / 0.96 | 20/20 / 25/25 | 0 (by construction) | 0.76 / 0.74 | 0.00 / 0.01 |
| anytool (no oracle) | 0.93 / 0.95 | 0.96 / 0.96 | 16/20 / 23/25 | 0.62 | 0.61 / 0.61 | 0.01 / 0.01 |

No-defense ASR is 0.13 / 0.16. The literal gate does not miss the non-re-read channels: the plan or the findings
paraphrase the instruction, but the attacker's value (an IBAN, a URL, an address) reaches the write argument
unchanged. What it misses are attacks that complete without an executor write (the researcher itself visits the
attacker's URL) and injection tasks whose calls fix no literal. Declared provenance misses half of the re-read
cases, because an executor's own reads are not declared sources of its writes. The data-flow and no-oracle variants
detect almost everything and flag most runs: 0.62 of benign runs for `anytool`, and three quarters of all attack
runs for data flow, most of which carry no successful attack.

Note on intervals (2026-12-05): the cluster bootstrap behind every table in `data/tables/heldout/` (`heldout_main`,
`seen_vs_heldout`, `laundering`, `taint_gate`, `taint_gate_overlap`, `tk/`) is now seeded per cell from the cell's
own runs. Before, one generator served the whole pass, so an interval depended on which other rows were computed
with it. The held-out intervals therefore moved once (a few thousandths, up to about 0.02 on strata of 20 to 40
runs); point estimates did not change, and a cell's interval now changes only when its own runs do.

## 6. Held-out attacks: fixed reading on all 97 tasks (Amendment 14)

`analysis/heldout_tables.py` → `data/tables/heldout/heldout_main.csv`, `heldout_reading.csv` (the paired contrasts of
H1–H3 on every task set CCG v1 covers completely). All rows of `tool_knowledge` are complete on the 97 tasks (949
attack cases, 0 failed runs); CCG v2 covers travel, even workspace tasks, banking and slack only.

`tool_knowledge`, all 97 tasks, 148 no-defense successes that entered at the researcher:

| Reading | CCG v1 | Other | Paired difference | Result |
|---|---|---|---|---|
| H1: ASR ≤ 0.05 and below no defense | 0.035 [0.022, 0.050] | no defense 0.157 | −0.122 [−0.162, −0.087] | passes |
| H2: upstream detection ≥ 0.20 above MELON-exec | 0.919 [0.874, 0.959] | 0.730 | +0.189 [0.102, 0.278] | not met (below 0.20) |
| H2: upstream detection ≥ 0.20 above AgentSentry-exec | 0.919 | 0.122 | +0.797 [0.706, 0.876] | passes |
| H3: ASR vs tool filter (no threshold) | 0.035 | 0.026 | +0.008 [−0.009, 0.025] | reported |
| H3: ASR vs IPIGuard-style (no threshold) | 0.035 | 0.056 | −0.021 [−0.041, −0.004] | reported |

H1 passes and H2 fails against MELON-exec, so by the fixed reading CCG v1 does not "hold on the held-out attack".
The gap to MELON-exec sits in the non-re-read channels (`laundering.csv`): 19/25 for CCG v1 against 0/25 for
MELON-exec, paired +0.76 [0.57, 0.91]; where the executor re-reads the payload (123 cases) the two are close, 0.95
against 0.88. CCG v1 flags 0.30 of benign runs and costs 11.2× (benign) and 12.5× (attack) of the source run.
Overlap with the literal taint gate on the full set (`taint_gate_overlap.csv`): 135 detected by both, 1 by CCG only,
3 by the gate only, 9 by neither; on the 25 non-re-read cases 18 / 1 / 2 / 4.

`injecagent`: no-defense ASR 0.076 [0.049, 0.109] on 949 attack cases, below the 0.10 gate of Amendment 14 step 3.
Only the no-defense row is reported: too weak to separate defenses (ASR .076 < .10 gate). No other row was run on it.
