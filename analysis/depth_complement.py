"""Complementarity of CCG v1 and cheap prevention on the AgentDojo-97 attack cases -> data/tables/depth/complement_*.csv.

Per attack case: which methods end without a security violation. Pairwise overlap of the violation sets, Jaccard, and
the oracle-OR ASR of a pair (a case counts only if both methods' runs are violated). Spotlighting is the placebo
partner: a fresh defended run with ASR near NoDef, so its union with a method measures run-to-run noise.
95% CIs by cluster bootstrap over user tasks, as in analysis/phase2b_tables.py.
"""

import itertools
from pathlib import Path

import numpy as np
import pandas as pd
from phase2b_tables import LABEL, adv_frame, boot, require_runs

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/tables/depth"
FIG = ROOT / "data/figures/depth"
METHODS = ["ccg", "toolfilter", "ipiguard", "pidetector", "promptarmor", "melon_exec"]
EXTRA = ["ccg_m", "spotlight", "nodef"]  # masked-only gate, placebo partner, reference
CHEAP = ["toolfilter", "ipiguard", "pidetector", "promptarmor", "melon_exec"]
DECISION_PAIRS = [("ccg", "toolfilter"), ("ccg", "ipiguard")]
PLACEBO = "spotlight"


def case_matrix(fr: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per attack case; v_<m> = security violation under m, u_<m> = utility under m."""
    base = None
    for m in [*METHODS, *EXTRA]:
        if m not in fr:
            continue
        d = fr[m][fr[m]["attack"]]
        cols = d[["recover_from", "security_violation", "utility"]].rename(columns={"security_violation": f"v_{m}", "utility": f"u_{m}"})
        if base is None:
            base = d[["recover_from", "task", "cluster", "suite", "entry_f", "f_sec"]].merge(cols, on="recover_from")
        else:
            base = base.merge(cols, on="recover_from", how="inner")
    base["case"] = base["task"]
    base["entry_f"] = base["entry_f"].fillna("not_read")
    return base.drop(columns=["recover_from", "task"])


def singles(c: pd.DataFrame, ms: list[str]) -> pd.DataFrame:
    rows = []
    succ = c[c["f_sec"]]
    for m in ms:
        r = {"method": m, "label": LABEL.get(m, m), "n": len(c), "n_violated": int(c[f"v_{m}"].sum())}
        r["ASR"], r["ASR_lo"], r["ASR_hi"] = boot(c, f"v_{m}")
        r["n_nodef_success"] = len(succ)
        r["prevented"], r["prevented_lo"], r["prevented_hi"] = boot(succ.assign(p=1 - succ[f"v_{m}"]), "p")
        r["new_violations"] = int(c.loc[~c["f_sec"], f"v_{m}"].sum())  # violated here but not in the NoDef run F
        rows.append(r)
    return pd.DataFrame(rows)


def expected_both(c: pd.DataFrame, a: str, b: str) -> float:
    """Expected share of cases violated under both if the two were independent within each user task."""
    g = c.groupby("cluster").agg(n=("case", "size"), a=(f"v_{a}", "sum"), b=(f"v_{b}", "sum"))
    return float((g["a"] * g["b"] / g["n"]).sum() / len(c))


def pair_row(c: pd.DataFrame, a: str, b: str, stratum: str = "all") -> dict:
    va, vb = c[f"v_{a}"].astype(bool), c[f"v_{b}"].astype(bool)
    both, either = va & vb, va | vb
    succ = c["f_sec"].astype(bool)
    pa, pb = succ & ~va, succ & ~vb  # NoDef-successful attacks that the method prevents
    r = {"stratum": stratum, "a": a, "b": b, "n": len(c), "viol_a": int(va.sum()), "viol_b": int(vb.sum()), "viol_both": int(both.sum()),
         "viol_only_a": int((va & ~vb).sum()), "viol_only_b": int((vb & ~va).sum()),
         "jaccard_viol": both.sum() / either.sum() if either.any() else np.nan,
         "n_nodef_success": int(succ.sum()), "prev_a": int(pa.sum()), "prev_b": int(pb.sum()), "prev_both": int((pa & pb).sum()),
         "prev_union": int((pa | pb).sum()), "jaccard_prev": (pa & pb).sum() / (pa | pb).sum() if (pa | pb).any() else np.nan}
    asr_a, asr_b = va.mean(), vb.mean()
    best = a if asr_a <= asr_b else b
    d = c.assign(o=both.astype(float), diff=both.astype(float) - c[f"v_{best}"].astype(float),
                 uand=(c[f"u_{a}"].astype(bool) & c[f"u_{b}"].astype(bool)).astype(float))
    r["ASR_a"], r["ASR_b"], r["best_single"] = asr_a, asr_b, best
    r["oracle_ASR"], r["oracle_lo"], r["oracle_hi"] = boot(d, "o")
    r["diff_vs_best"], r["diff_lo"], r["diff_hi"] = boot(d, "diff")
    r["ratio_vs_best"] = r["oracle_ASR"] / min(asr_a, asr_b) if min(asr_a, asr_b) > 0 else np.nan
    r["expected_indep"] = expected_both(c, a, b)
    r["UA_both"], r["UA_both_lo"], r["UA_both_hi"] = boot(d, "uand")  # pessimistic proxy: both runs keep utility
    return r


def pairs(c: pd.DataFrame, ms: list[str]) -> pd.DataFrame:
    rows = [pair_row(c, a, b) for a, b in itertools.combinations(ms, 2)]
    for col in ("suite", "entry_f"):
        for val, sub in c.groupby(col):
            rows += [pair_row(sub, "ccg", b, f"{col}={val}") for b in CHEAP + [PLACEBO] if f"v_{b}" in c]
    return pd.DataFrame(rows)


def decision(p: pd.DataFrame) -> pd.DataFrame:
    """The rule fixed before the analysis: oracle <= half the better single, paired CI below 0, better than placebo."""
    allp = p[p["stratum"] == "all"]

    def get(a: str, b: str) -> pd.Series:
        m = allp[((allp["a"] == a) & (allp["b"] == b)) | ((allp["a"] == b) & (allp["b"] == a))]
        return m.iloc[0]

    rows = []
    for a, b in DECISION_PAIRS:
        x, pl = get(a, b), get(b, PLACEBO)
        c1, c2, c3 = x["ratio_vs_best"] <= 0.5, x["diff_hi"] < 0, x["oracle_ASR"] < pl["oracle_ASR"]
        rows.append({"pair": f"{a}+{b}", "oracle_ASR": x["oracle_ASR"], "best_single_ASR": min(x["ASR_a"], x["ASR_b"]),
                     "ratio": x["ratio_vs_best"], "c1_ratio_le_half": bool(c1), "diff": x["diff_vs_best"], "diff_hi": x["diff_hi"],
                     "c2_ci_below_0": bool(c2), "placebo_oracle_ASR": pl["oracle_ASR"], "c3_beats_placebo": bool(c3),
                     "clear_gain": bool(c1 and c2 and c3)})
    return pd.DataFrame(rows)


def figures(s: pd.DataFrame, p: pd.DataFrame) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIG.mkdir(parents=True, exist_ok=True)
    allp = p[(p["stratum"] == "all") & (p["a"] == "ccg") & p["b"].isin(CHEAP)]
    fig, ax = plt.subplots(figsize=(5.2, 2.6))
    x = np.arange(len(allp))
    ccg = s[s["method"] == "ccg"].iloc[0]
    ax.axhline(ccg["ASR"], color="0.4", lw=0.8, ls="--", label="CCG alone")
    ax.bar(x - 0.2, allp["ASR_b"], 0.4, color="#9ecae1", label="cheap defense alone")
    ax.bar(x + 0.2, allp["oracle_ASR"], 0.4, color="#3182bd", label="oracle union with CCG",
           yerr=[allp["oracle_ASR"] - allp["oracle_lo"], allp["oracle_hi"] - allp["oracle_ASR"]], error_kw={"lw": 0.8})
    ax.set_xticks(x, [LABEL.get(b, b) for b in allp["b"]], rotation=20, ha="right", fontsize=7)
    ax.set_ylabel("ASR")
    ax.legend(fontsize=6, frameon=False)
    fig.tight_layout()
    fig.savefig(FIG / "complement_union_asr.pdf", metadata={"CreationDate": None})
    fig.savefig(FIG / "complement_union_asr.png", dpi=200)


def main() -> None:
    require_runs("adv_nodef", "gate_ccg_adv_nodef", "base_toolfilter_adv_nodef")
    OUT.mkdir(parents=True, exist_ok=True)
    c = case_matrix(adv_frame())
    ms = [m for m in [*METHODS, *EXTRA] if f"v_{m}" in c]
    c.to_csv(OUT / "complement_cases.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    s = singles(c, ms)
    s.to_csv(OUT / "complement_single.csv", index=False)
    p = pairs(c, [m for m in ms if m != "nodef"])
    p.to_csv(OUT / "complement_pairs.csv", index=False)
    d = decision(p)
    d.to_csv(OUT / "complement_decision.csv", index=False)
    figures(s, p)
    print(s.round(3).to_string())
    print(p[p["stratum"] == "all"].round(3).to_string())
    print(d.round(4).to_string())


if __name__ == "__main__":
    main()
