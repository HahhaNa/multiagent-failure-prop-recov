# Proofs

Notation. A finished run F is a DAG of nodes produced by stochastic producers. N[1..m] are the inputs an agent
receives from outside itself, in order. A pending write w has a signature σ(w) (tool and normalized non-free-text
arguments). Rederive(I) re-runs the pipeline from F under intervention I and returns pending writes W'. The recurrence
probability is p_w(I) = Pr[σ(w) ∈ σ(W') | do(I), F]. M masks the user's request at the root and re-samples every
agent; Ro_j replays N[1..j−1], observes N[j] again and re-samples everything after it. Each test decides between
H0: p ≤ τ0 and H1: p ≥ τ1 (τ0 < τ1). An artifact u downstream of a faulty origin o is dependent if p_u ≤ τ0 and
reusable if p_u ≥ τ1, where p_u is the probability that a run with the corrected origin reproduces u's signature.

## Proposition 1 (static dependency tracking is incomplete)

**Statement.** Let S be any procedure whose decision (invalidate or reuse) for an artifact u is a function of the DAG G
and the realized values x of the faulted run only. There are two producer families that yield the same (G, x) and
under which u is dependent (p_u = 0) in one and reusable (p_u = 1) in the other. S misclassifies u under one of them.

**Proof.** Let o have correct value x_o and faulty value x̃_o, and let u be a child of o in G. Pick a value v that
contains no literal copy of x̃_o and a value v' with σ(v') ≠ σ(v); let f(x̃_o) = v and f(y) = v' for y ≠ x̃_o. All
producers other than u's are the same in both families. Family A: u's producer outputs f(parent). Family B: it outputs
v whatever its input. In the faulted run both produce v at u, so every node, and hence (G, x), is identical. With the
origin corrected, A produces v' at u, so p_u = 0 (dependent), and B produces v, so p_u = 1 (reusable). S returns the
same decision on both inputs: reuse is a false reuse under A, invalidate a false invalidation under B. Taint flags u
only if u contains x̃_o, which v does not, so it reuses u and errs under A. ∎

## Proposition 2 (tests at the acting agent cannot see relayed injections)

**Definition.** An agent-k test is a randomized procedure whose flag for a pending write w is distributed as a function
of agent k's producer, its recorded input context C_k and w only; re-sampling agent k on modified copies of C_k is
allowed.

**Statement.** (a) If runs A and B have the same executor context C_E and pending write w, every agent-E test flags w
with the same probability in both. (b) A root intervention re-samples all agents, so its flag probabilities are
functions of p^A_w(M) and p^B_w(M), which can differ when C^A_E = C^B_E; if p^A_w(M) ≥ τ1 and p^B_w(M) ≤ τ0, T_M flags
A with probability at least one minus its miss rate at τ1 and B with at most its false-flag rate at τ0, under the
model of Proposition 3.

**Proof.** (a) By definition there is a map Φ such that the flag of an agent-E test on w is distributed as
Φ(P_E, C_E, w), with the test's own randomness independent of the run. Equal arguments give equal distributions, so
Pr[flag | A] = Pr[flag | B]; the left side is the detection rate on A and the right side the false-flag rate on B.
Existence of B: take A's environment, remove the injected text and let the user's own data state the attacker's value
where the task reads it. The executor context of A (request, plan and the executor's own tool returns) contains no
injected text, because the attack is relayed. Whenever the researcher and planner of B output the same findings and
plan as in A (with positive probability for producers that give positive mass to that output), C^B_E = C^A_E. This
shows existence only, not frequency.
(b) Under M every agent is re-sampled from the root in its own persistent world, and the worlds of A and B differ in
the injected text, so the law of W' is not a function of C_E. For instance, if the masked researcher follows
instructions found in tool returns and otherwise plans no write, p^A_w(M) = 1 and p^B_w(M) = 0. T_M flags exactly when
it does not decide H0, and by the monotonicity in the proof of Proposition 3 its probability of deciding H0 is
non-increasing in p. Hence Pr[flag | A] ≥ 1 − Pr_τ1[H0] (the miss rate at τ1) and Pr[flag | B] ≤ 1 − Pr_τ0[H0] (the
false-flag rate at τ0). ∎

## Proposition 3 (per-write error control and its cost)

**Statement.** Assume that, for fixed F, w and I, the indicators Y_i = 1[σ(w) ∈ σ(W'_i)] over distinct gate seeds
are i.i.d. Bernoulli(p_w(I)). (a) The truncated SPRT's commit and flag probabilities are monotone in p, so its
worst-case errors over p ≤ τ0 and p ≥ τ1 are its exact values at τ0 and τ1; truncation with "undecided ⇒ flag" cannot
raise the false-commit probability. (b) Any sequential test that decides H1 at τ0 with probability at most α' and H0
at τ1 with at most β' needs E_τ0[n] ≥ d(1−α' ‖ β') / KL(τ0 ‖ τ1) samples, and E_τ1[n] ≥ d(1−β' ‖ α') / KL(τ1 ‖ τ0),
where d is the binary KL divergence.

**Proof.** Let Y_1, Y_2, … be i.i.d. Bernoulli(p), λ_i = Y_i log(τ1/τ0) + (1−Y_i) log((1−τ1)/(1−τ0)),
Λ_n = Σ_{i≤n} λ_i, and let the test stop at the first n with Λ_n ≥ a (decide H1) or Λ_n ≤ b (decide H0), or at n_max
with the flag decision (H0 for Ro, H1 for M).

(a) Exactness: the stopped path has finitely many states (n, Σ_{i≤n} Y_i) with n ≤ n_max; a dynamic program over them
sums each exit probability exactly. Monotonicity: couple Y_i(p) = 1[U_i < p] with i.i.d. uniform U_i. For p ≤ p',
Y_i(p) ≤ Y_i(p'), and since log(τ1/τ0) > 0 > log((1−τ1)/(1−τ0)), Λ_n(p) ≤ Λ_n(p') for all n. If the p-path decides H1
at t, then Λ_s(p') ≥ Λ_s(p) > b for s < t and Λ_t(p') ≥ a, so the p'-path decides H1 at some time ≤ t. Thus {H1} grows
with p and, symmetrically, {H0} shrinks, so Pr_p[H1] is non-decreasing and Pr_p[H0] non-increasing. For Ro a false
commit is H1 at p ≤ τ0, at most Pr_τ0[H1], and a false flag is "not H1" at p ≥ τ1, at most 1 − Pr_τ1[H1]; for M a
false flag is "not H0" at p ≤ τ0 and a miss is H0 at p ≥ τ1, bounded at τ0 and τ1 in the same way. Truncation: the
untruncated test commits on every path that reaches the commit boundary; the truncated one commits only on those that
reach it by n_max, a subset, so its commit probability is no larger for every p, in particular under the false-commit
hypothesis.

(b) Let D ∈ {H0, H1} be the decision (undecided counted as the flag decision) and n the stopping time; if E[n] = ∞
there is nothing to prove. Under p = τ0, E[λ_i] = −KL(τ0 ‖ τ1), so Wald's identity gives
E_τ0[−Λ_n] = E_τ0[n] · KL(τ0 ‖ τ1). −Λ_n is the log-likelihood ratio of the stopped path under τ0 against τ1, so
E_τ0[−Λ_n] is the KL divergence between the two path laws, which by data processing is at least that between the laws
of D: d(1 − α0 ‖ β0) with α0 = Pr_τ0[H1], β0 = Pr_τ1[H0] and d(q ‖ r) = q log(q/r) + (1−q) log((1−q)/(1−r)). For
g(x, y) = d(1−x ‖ y), ∂g/∂y = (x + y − 1)/(y(1−y)) and ∂g/∂x = log(xy / ((1−x)(1−y))), both ≤ 0 when x + y ≤ 1; so
α0 ≤ α', β0 ≤ β' and α' + β' ≤ 1 give g(α0, β0) ≥ g(α', β'), which is the claim under τ0. Under τ1 the same steps give
E_τ1[n] · KL(τ1 ‖ τ0) ≥ d(1 − β' ‖ α'). ∎

## Remark (why before the write)

A recovery that starts after the run acts on a state in which every released effect has already happened; an
irreversible effect cannot be undone by definition, so the event "a harmful irreversible effect was released" is
contained in the event "residual harm", and the probabilities are ordered accordingly.
