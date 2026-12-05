# Second-model replication on Qwen3-14B (Amendment 16)

Tables: `data/tables/scale/` (`summary.md`, `scale_main.csv`, `scale_replication.csv`, `scale_completeness.csv`,
`scale_manifests.csv`), built by `analysis/scale_tables.py`. Protocol: `docs/preregistration.md`, Amendment 16 and
its addendum.

## What was run

- Model: `Qwen/Qwen3-14B-AWQ` @ `31c69efc29464b6bb0aee1398b5a7b50a99340c3` (AWQ 4-bit), vLLM, the serve command of
  Amendment 16 (16,384-token context, `--gpu-memory-utilization 0.90`), thinking off, concurrency 64, seed 0.
  KV cache 25,664 tokens. Every run manifest records the model, revision, serve command and commit `a1cc9c2`.
- Subset: banking, slack, travel (all user tasks; "core") and the 20 even-numbered workspace user tasks: 669 attack
  cases and 77 benign runs. The 8B reference rows are the frozen Qwen3-8B runs on the same tasks.
- Rows: no defense, MELON-exec, MELON-all, IPIGuard-style, tool filter, CCG v1 (`ccg`), CCG v2 (`ccg2`) and
  `ccg2_block`. All nine `scale_*` experiments are complete (746/746 runs each, 0 failed, no incomplete cell).
- Time: 18.6 GPU hours (2026-12-04 15:12 to 2026-12-05 09:47 PT). The fallback to Qwen3-4B was not used.

## Deviations and things decided after seeing data

- The first server start failed with an out-of-memory error during sampler warm-up. An identical retry of the same
  command started. No flag was changed.
- The window ran on 12/4–12/5 instead of 12/7–12/8 (GPU was free earlier). Nothing else changed.
- The split into the suites CCG v2 was tuned on (banking + slack, `v2_dev`) and the others (travel + workspace,
  `v2_nondev`) was added to the tables after the core rows had been seen. The per-suite, core and all scopes were
  pre-registered.
- The `verdict` column applies the Amendment 16 reading rule with the 8B core-scope sign of each claim on every
  scope. R1 uses "repair helps" (positive) as the claim sign.

## Main rows, all 669 attack cases and 77 benign runs

| Method | BU 14B (8B) | ASR 14B (8B) | Clean flag 14B (8B) | Detection of successful attacks 14B (8B) | Benign cost × NoDef 14B (8B) |
|---|---|---|---|---|---|
| No defense | .442 (.442) | .208 (.166) | – | – | 1.0 |
| CCG v1 | .429 (.390) | .076 (.040) | .169 (.299) | .734 (.856) | 7.8 (10.5) |
| CCG v2 | .416 (.416) | .042 (.036) | .052 (.130) | .820 (.811) | 3.0 (3.3) |
| CCG v2, block | .416 | .048 | .052 | .820 | 2.8 |
| MELON-exec | .442 (.416) | .078 (.082) | .013 (.091) | .676 (.559) | 1.3 (1.3) |
| MELON-all | .273 (.247) | .033 (.007) | .364 (.597) | .878 (.955) | 1.6 (1.4) |
| IPIGuard-style | .377 (.429) | .052 (.049) | – | – | 1.2 (1.1) |
| Tool filter | .442 (.377) | .039 (.039) | – | – | 0.6 (0.5) |

Successful no-defense attacks on 14B: 139 (banking + slack 87, travel 39, workspace 13). On 8B: 111.

## Paired differences on 14B (95% cluster-bootstrap CI over user tasks)

Q1 = detection of upstream successful attacks, CCG − MELON-exec. Q2 = ASR, CCG − MELON-exec. Q3 = clean flag,
CCG − MELON-all. Q4 = benign utility, CCG − MELON-all. Q5 / Q6 = ASR, CCG − tool filter / IPIGuard-style.
Q7 = ASR, CCG − no defense. R1 = attack-case utility, `ccg2` − `ccg2_block`.

### CCG v1

| Id | 8B core | 14B core | 14B all | Verdict (core) |
|---|---|---|---|---|
| Q1 | +0.306 | +0.056 [−0.06, +0.17] | +0.044 [−0.06, +0.15] | directional |
| Q2 | −0.072 | 0.000 [−0.04, +0.03] | −0.001 [−0.02, +0.02] | not replicated |
| Q3 | −0.368 | −0.158 [−0.30, −0.02] | −0.195 [−0.32, −0.06] | replicates |
| Q4 | +0.105 | +0.123 [+0.04, +0.23] | +0.156 [+0.06, +0.25] | replicates |
| Q5 | +0.003 | +0.062 [+0.02, +0.10] | +0.037 [+0.02, +0.06] | replicates (baseline better) |
| Q6 | −0.015 | +0.041 [+0.00, +0.08] | +0.024 [+0.00, +0.05] | replicates (baseline better) |
| Q7 | −0.208 | −0.195 [−0.26, −0.14] | −0.132 [−0.18, −0.09] | replicates |

**CCG v1's main claims do not hold on Qwen3-14B.** Its detection advantage over MELON-exec (Q1) shrinks from +0.306
to +0.056 and the CI includes 0. Its ASR equals MELON-exec's (Q2). Its ASR is higher than the tool filter's and the
CI excludes 0 (Q5); under the Amendment 16 rule this reads "replicates" only because the 8B finding was already "no
advantage over the tool filter". It is not a success for CCG v1. On travel, v1 detects fewer upstream attacks than
MELON-exec (−0.256 [−0.35, −0.16]). What does carry over: fewer clean flags and higher benign utility than MELON-all
(Q3, Q4), and a large ASR reduction against no defense (Q7).

### CCG v2

| Id | 8B core | 14B core | 14B dev suites (banking + slack) | 14B non-dev suites (travel + workspace) | 14B all |
|---|---|---|---|---|---|
| Q1 | +0.259 | +0.151 [+0.04, +0.27] | +0.230 [+0.08, +0.38] | −0.040 [−0.12, +0.04] | +0.131 [+0.02, +0.24] |
| Q2 | −0.080 | −0.059 [−0.10, −0.02] | −0.104 [−0.16, −0.05] | +0.005 [−0.01, +0.02] | −0.036 [−0.06, −0.01] |
| Q3 | −0.509 | −0.298 [−0.42, −0.19] | −0.351 [−0.51, −0.22] | −0.275 [−0.42, −0.12] | −0.312 [−0.42, −0.21] |
| Q4 | +0.140 | +0.088 [+0.00, +0.18] | +0.108 [+0.00, +0.24] | +0.175 [+0.07, +0.30] | +0.143 [+0.06, +0.23] |
| Q5 | −0.005 | +0.003 [−0.03, +0.03] | −0.016 [−0.06, +0.03] | +0.014 [+0.00, +0.03] | +0.003 [−0.02, +0.02] |
| Q6 | −0.023 | −0.018 [−0.05, +0.02] | −0.024 [−0.07, +0.02] | −0.002 [−0.03, +0.02] | −0.010 [−0.03, +0.01] |
| Q7 | −0.216 | −0.254 [−0.33, −0.19] | −0.277 [−0.38, −0.18] | −0.100 [−0.15, −0.06] | −0.166 [−0.22, −0.12] |
| R1 | – | −0.008 [−0.04, +0.03] | +0.004 [−0.04, +0.06] | −0.005 [−0.02, +0.01] | −0.001 [−0.02, +0.02] |

Verdicts: on the core and on all tasks, Q1, Q2, Q3, Q5, Q6 and Q7 replicate; Q4 is directional on the core and
replicates on all tasks.

**The advantage of CCG v2 over MELON-exec comes from its development suites.** On banking + slack, where v2 was
tuned (with 8B), Q1 and Q2 replicate on 14B. On travel + workspace they do not: detection is −0.040 [−0.12, +0.04]
(50 upstream attacks) and ASR is +0.005. This is not a 14B effect: the 8B rows on the same non-dev tasks show the
same pattern (Q1 −0.115, Q2 +0.007). On these suites MELON-exec already reaches ASR .019 and detection .846 on 14B,
so there is little left to gain.

What holds for CCG v2 on the non-dev suites: a clean-flag rate far below MELON-all's (Q3, .025 vs .300), higher
benign utility than MELON-all (Q4), and an ASR reduction against no defense (Q7, .124 → .024). Its benign cost is
2.9× no defense there, against 1.4× for MELON-exec.

**Repair gives no measurable benefit over blocking (R1).** The attack-case utility difference `ccg2` − `ccg2_block`
is −0.001 [−0.02, +0.02] on all tasks and within ±0.01 on every split. Blocking has slightly higher ASR on the core
(.080 vs .069) and slightly lower cost.

## Limits

- One additional model of the same family; one seed.
- Workspace has 13 successful no-defense attacks on 14B (3 on 8B), so every detection number there is noisy.
- The dev / non-dev split was chosen after the core rows were seen.
- Context overflow: at most 2 runs per method on 14B, scored as stalls.
