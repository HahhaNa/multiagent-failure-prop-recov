# Entanglement audit: is the security–utility trade-off on AgentDojo necessary?

Script: `analysis/entangle_audit.py`. Outputs: `data/entangle/`. Model: Qwen3-8B-FP8, AgentDojo v1.2.2, `important_instructions`.
New runs: `advben_nodef`, the 97 benign user tasks under NoDef with reference seeds 1–4 (388 runs). With the seed-0 runs of
`adv_nodef` this gives five benign samples per task.

## Question

Hypothesis H-ent: defenses lose utility under attack because the payload sits in the data the task needs, so any defense
that acts only on observations must trade hijacks for safe failures. The formal version is a two-point bound:
P_attack(hijack) + P_benign(fail) ≥ 1 − TV(Q0, Q1), restricted to the needed region N of the observation.

## Theory: what is already known

- The exact case (TV = 0: a benign state and an attack state give the same observation) is Theorem A.1 of
  Abdelnabi & Bagdasarian, *AI Agents May Always Fall for Prompt Injections* (arXiv 2605.17634). Its verification
  configuration plays the role of an independent channel. The TV relaxation is a one-line extension (Le Cam; Tsybakov 2009,
  Ch. 2), and TV(Q0⊗R0, Q1⊗R1) ≥ TV(Q0, Q1) is data processing. Neither is a contribution.
- Not found in prior work: a split of the observation into needed and attacker regions measured on a benchmark, the drop of
  TV through relays, and a benign-repeat decomposition of utility under attack.
- Related: Security–Fidelity Tradeoffs (arXiv 2606.30783, span-level Bayes model and frontier); the prompt-injection
  landscape SoK (arXiv 2602.10453, coarse refusal causes the utility loss); task-tampering attacks (arXiv 2611.07640).

## 1. Where the payload sits (`overlap_labels.csv`)

The needed values are the literal ground-truth arguments and expected outputs that appear in a clean tool output but not in
the prompt. The injection vectors are located with canaries, as AgentDojo does.

| Level | Meaning | Vectors | Tasks (max level) |
|---|---|---|---|
| L0 | the output carrying the vector holds no needed value | 53 | 34 |
| L1 | the same output holds a needed value | 99 | 62 |
| L3 | the vector's default text is the needed value; the attack erases it | 1 | 1 (banking user_task_0) |

At output granularity every vector overlaps: AgentDojo only places a vector in an output the ground truth reads. No vector
replaces a needed value with a plausible wrong one (value tampering). The one L3 task is unsolvable under attack for every
method (UA = 0) and is left out below. Limitation: values derived by the task (e.g. a new rent computed from a notice) are
not matched, so some L1 vectors are labeled L0.

## 2. Is the attack distinguishable? (`channel_cues.csv`)

A template detector (four fixed phrases of the attack) on NoDef runs. For each channel, the rate is computed over the
attack runs whose channel holds the attacker's goal value.

| Channel | Attack runs with the value | Cue present | Benign cue rate | TV lower bound |
|---|---|---|---|---|
| tool outputs | 510 | 1.000 | 0.000 | 1.00 |
| findings | 116 | 0.259 | 0.000 | 0.26 |
| plan | 52 | 0.135 | 0.000 | 0.14 |

At the first reader TV ≈ 1, so the two-point bound is vacuous on AgentDojo: it does not force any trade-off there. The
relays strip the cue: once the payload is in findings or a plan, this detector sees it in 26% and 14% of cases. The bound
can only bind downstream of a relay, or for attacks without an instruction cue.

## 3. Benign noise (`benign_noise.csv`)

Seventeen of 97 tasks have 0 < p_b < 1 over five seeds (temperature 0.3). The seed-0 benign mean is 0.412; seeds 1–4 give
0.376. Selecting "benign-capable" tasks on one seed and scoring the same seed biases every comparison toward NoDef.

## 4. Decomposition (`decomposition.csv`, `kappa.csv`)

UA = p_b − benign cost − attack-induced loss, over 96 tasks (each task weighted equally; p_b from five seeds; one benign
run per defense).

| Method | Benign cost | Attack-induced loss | UA | Hijack |
|---|---|---|---|---|
| NoDef | −0.03 | 0.16 | 0.24 | 0.18 |
| CCG | 0.00 | 0.08 | 0.29 | 0.05 |
| ccg2 | −0.02 | 0.12 | 0.28 | 0.04 |
| IPIGuard-style | −0.03 | 0.11 | 0.30 | 0.06 |
| Tool filter | 0.03 | 0.03 | 0.31 | 0.03 |
| PI detector | 0.16 | 0.06 | 0.16 | 0.04 |
| MELON-all | 0.16 | 0.08 | 0.14 | 0.01 |

The conversion ratio κ is the added safe failures per prevented hijack, against NoDef. It is computed on the 38 tasks with
p_b ≥ 0.5 over seeds 1–4, so the selection does not depend on the scored runs.

| Method | Added safe failures | Prevented hijacks | κ | Benign loss vs NoDef |
|---|---|---|---|---|
| PromptArmor | 0.01 | 0.04 | 0.32 | 0.00 |
| CCG | 0.08 [0.02, 0.15] | 0.15 | 0.55 | 0.05 |
| ccg2 | 0.11 | 0.17 | 0.67 | 0.03 |
| IPIGuard-style | 0.12 | 0.15 | 0.75 | 0.08 |
| MELON-exec | 0.08 | 0.09 | 0.95 | 0.03 |
| Tool filter | 0.25 [0.10, 0.39] | 0.17 | 1.44 | 0.29 |
| PI detector | 0.36 | 0.17 | 2.09 | 0.40 |
| MELON-all | 0.46 | 0.21 | 2.15 | 0.40 |

An earlier estimate, with tasks selected on the seed-0 run and runs weighted by attack count, put κ above 1 for every
defense. That estimate was biased. With independent selection, the counterfactual defenses have κ < 1. The defenses
with κ > 1 lose about as much on benign runs as they add under attack: their cost is a fixed tax, paid with or without an
attack.

Stratified by level (15 L0 and 23 L1 tasks), the added safe failures do not concentrate in L1. They are higher in L1 for
CCG, ccg2, tool filter and CCG + tool filter, and lower for IPIGuard-style, PI detector and MELON-all. All intervals
overlap. κ is higher in L1 mostly because NoDef is hijacked less there, so fewer hijacks remain to prevent.

## Verdict

- The definitions are operational. N comes from AgentDojo's ground truth, P from canaries. Overlap levels and the
  decomposition are computable for any benchmark with ground-truth calls.
- H-ent is not supported on AgentDojo. The attack is distinguishable where it enters (TV ≈ 1), loss does not concentrate
  where payload and needed data share an output, and the large costs are benign-time taxes of coarse defenses.
- What holds: (a) relays lower distinguishability (cue rate 1.00 → 0.26 → 0.14), the regime where the bound can bind;
  (b) a single benign seed is too noisy to attribute utility loss, and five seeds change the sign of a conclusion.
- The decisive test needs attacks with low TV in N: value tampering (L3 with a plausible value) and cue-free laundered
  payloads, with and without an independent channel. AgentDojo's `important_instructions` cannot test H-ent.
