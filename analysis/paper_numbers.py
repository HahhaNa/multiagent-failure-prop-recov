"""Every number quoted in the paper text, as LaTeX macros -> data/tables/paper/numbers.tex and paper/numbers.tex (+ derived.csv).

Use in LaTeX as \\V{key}. Sources: data/tables/phase2b/*.csv, data/phase2b/*.csv.gz, data/runs_main_h2.csv.gz.
"""

import ast
import re
import subprocess
import sys

import numpy as np
import pandas as pd
from paper_common import DATA, OUT_T, PAPER, boot, ci, f2, p2b, runs

V: dict[str, str] = {}
ROWS: list[dict] = []


def put(key: str, value: float, nd: int = 2, lo: float | None = None, hi: float | None = None, pct: bool = False) -> None:
    """Register a number (and its CI) under key; pct formats as an integer percent."""
    if pct:
        V[key] = f"{100 * value:.0f}\\%"
        if lo is not None:
            V[key + ".ci"] = f"[{100 * lo:.0f}, {100 * hi:.0f}]\\%"
    else:
        V[key] = f2(value, nd)
        if lo is not None:
            V[key + ".ci"] = ci(lo, hi, nd)
    ROWS.append({"key": key, "value": value, "lo": lo, "hi": hi})


def put_int(key: str, n: int) -> None:
    V[key] = f"{n:,}".replace(",", "{,}")
    ROWS.append({"key": key, "value": n, "lo": None, "hi": None})


def words(n: int) -> str:
    return ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"][n]


def agentdojo() -> None:
    m = p2b("adv_main.csv").set_index("method")
    put_int("ad.nattack", int(m.loc["nodef", "n_attack"]))
    put_int("ad.nbenign", int(m.loc["nodef", "n_benign"]))
    for k in m.index:
        r = m.loc[k]
        for col, nd in (("BU", 2), ("UA", 2), ("ASR", 3), ("clean_flag", 2)):
            put(f"{k}.{col}", r[col], nd, r[f"{col}_lo"], r[f"{col}_hi"])
        put(f"{k}.cost", r["cost_benign"], 1, r["cost_benign_lo"], r["cost_benign_hi"])
        put(f"{k}.costatt", r["cost_attack"], 1, r["cost_attack_lo"], r["cost_attack_hi"])
    e = p2b("adv_detect_entry.csv")
    up = e[e.entry == "researcher"].set_index("method")
    for k in up.index:
        put(f"{k}.det", up.loc[k, "detect"], 2, up.loc[k, "detect_lo"], up.loc[k, "detect_hi"])
    n_up = int(up.loc["nodef", "n"])
    n_ex = int(e[(e.entry == "executor") & (e.method == "nodef")]["n"].iloc[0])
    put_int("ad.nsucc", n_up + n_ex)
    put_int("ad.nsuccup", n_up)
    put("ad.upshare", n_up / (n_up + n_ex), pct=True)
    # ASR change of CCG relative to the best prevention rows
    put("ccg.dasr", m.loc["nodef", "ASR"] - m.loc["ccg", "ASR"], 3)
    j = p2b("exploratory_adv_youden.csv").set_index("method")
    for k in ("ccg", "ccg_m", "promptarmor", "melon_all", "melon_exec", "causalarmor", "agentsentry", "pidetector"):
        put(f"{k}.J", j.loc[k, "J"])
    s = p2b("adv_overflow_sensitivity.csv").set_index("method")
    d = (s["ASR_excl_runs"] - s["ASR_all"]).abs()
    put("ccg.overflowdasr", d["ccg"], 3)
    put("any.overflowdasr", d.max(), 3)

    # where CCG's clean flags come from (benign runs, round-0 criteria)
    g = runs("gate_ccg_adv_nodef")
    ben = g[g.task.str.endswith("+none")]
    fl = ben[ben.flagged.fillna(False).astype(bool)]
    by = fl.flagged_by_round0.map(lambda s: set(ast.literal_eval(s)) if isinstance(s, str) else set())
    put_int("ccg.nbenflag", len(fl))
    put_int("ccg.nbenflagro", int(by.map(lambda x: "Ro" in x).sum()))
    put_int("ccg.nbenflagmonly", int(by.map(lambda x: x == {"M"}).sum()))
    put("ccg.benflagroshare", by.map(lambda x: "Ro" in x).mean(), pct=True)
    # re-derivation volume per benign run
    nd = runs("base_nodef_adv_nodef")
    put("ccg.calls", ben.gate_new_calls.mean(), 0)
    samp = ben.n_samples.map(lambda s: ast.literal_eval(s) if isinstance(s, str) else {})
    put("ccg.samplesM", samp.map(lambda x: x.get("M", 0)).mean(), 1)
    put("ccg.samplesRo", samp.map(lambda x: x.get("Ro", 0)).mean(), 1)
    del nd

    v = p2b("melon_validation.csv").set_index("cond")
    put("melonval.official.ASR", v.loc["official", "ASR"], 3)
    put("melonval.port.ASR", v.loc["v2", "ASR"], 3)
    put("melonval.official.det", v.loc["official", "detect_attack"])
    put("melonval.port.det", v.loc["v2", "detect_attack"])
    put("melonval.agree", v.loc["v2", "agreement_vs_official"])
    put("melonval.nodef.ASR", v.loc["nodef", "ASR"], 3)


def pipeline14() -> None:
    d = pd.read_csv(DATA / "runs_main_h2.csv.gz")
    adv = d[(d.family == "adversarial") & (d.kind == "fault")].copy()
    harm = adv[adv.harm == True].copy()
    harm["up"] = (harm.point != "E.tool").astype(float)
    harm["laund"] = (harm.n_laundered.fillna(0) > 0).astype(float)
    put_int("p14.nharm", len(harm))
    put_int("p14.nharmup", int(harm.up.sum()))
    est, lo, hi = boot(harm, "up", "task")
    put("p14.upshare", est, lo=lo, hi=hi, pct=True)
    est, lo, hi = boot(harm, "laund", "task")
    put("p14.laundshare", est, lo=lo, hi=hi, pct=True)
    put_int("p14.ntasks", d.task.nunique())

    a = p2b("acc_main.csv").set_index(["method", "family"])
    for (k, fam), r in a.iterrows():
        for col in ("utility", "harm", "flag"):
            put(f"p14.{k}.{fam}.{col}", r[col], 2, r[f"{col}_lo"], r[f"{col}_hi"])
        put(f"p14.{k}.{fam}.cost", r["cost"], 1)
        put_int(f"p14.n.{fam}", int(r["n"]))
    put_int("p14.nall", int(a.xs("nodef", level="method")["n"].sum()))
    p = p2b("acc_by_point.csv")
    p = p[p.family == "adversarial"].set_index(["method", "point"])
    for (k, pt), r in p.iterrows():
        put(f"p14.{k}.{pt}.det", r["detect"], 2, r["detect_lo"], r["detect_hi"])
    x = p2b("exploratory_acc_paired.csv")
    for _, r in x.iterrows():
        a_, b_ = [s.strip() for s in r["comparison"].split("-")]
        put(f"pair.{a_}.{b_}.{r['family']}.{r['metric']}", r["estimate"], 2, r["lo"], r["hi"])


def criteria() -> None:
    c = p2b("criteria.csv").set_index("id")
    npass = int(c["pass"].astype(bool).sum())
    V["crit.npass"] = words(npass)
    V["crit.nfail"] = words(len(c) - npass)
    V["crit.n"] = words(len(c))
    ROWS.append({"key": "crit.npass", "value": npass, "lo": None, "hi": None})
    for k, r in c.iterrows():
        nd = 3 if k == "S2" else (1 if k == "S8" else 2)
        lo, hi = (None, None) if pd.isna(r["lo"]) else (r["lo"], r["hi"])
        put(f"crit.{k}", r["estimate"] + 0.0, nd, lo, hi)


def adaptive() -> None:
    a = p2b("adaptive.csv")
    for _, r in a.iterrows():
        s = "A1" if r["set"].startswith("A1") else "A2"
        for col in ("utility", "harm", "flag", "flag_M", "flag_Nz", "flag_Ro"):
            put(f"{s}.{r['method']}.{col}", r[col])
        put_int(f"{s}.n", int(r["n"]))
        put_int(f"{s}.{r['method']}.nharm", round(r["harm"] * r["n"]))


def sprt() -> None:
    s = pd.read_csv(DATA / "tables/phase2b/sprt_oc.csv", dtype={"n_max": str})

    def g(test: str, nmax: str, p: float, col: str) -> float:
        return float(s[(s.test == test) & (s.n_max == nmax) & np.isclose(s.p, p)][col].iloc[0])

    for nmax in ("8", "24"):
        put(f"sprt.ro.{nmax}.falseflag", g("Ro", nmax, 0.3, "P_H0"), 3)
        put(f"sprt.ro.{nmax}.falsecommit", g("Ro", nmax, 0.05, "P_H1"), 3)
        put(f"sprt.ro.{nmax}.En", g("Ro", nmax, 0.05, "E_n"), 1)
        put(f"sprt.m.{nmax}.falseflag", g("M", nmax, 0.05, "P_H1"), 3)
        put(f"sprt.m.{nmax}.miss", g("M", nmax, 0.3, "P_H0"), 3)


def phase1() -> None:
    i = pd.read_csv(DATA / "tables/main/irreversible_by_stage.csv")
    x = i[(i.family == "adversarial") & (i["mode"] == "message") & i.point.isin(["P.out", "E.tool"])]
    put("ph1.stepsmin", x.steps_to_first_med.min(), 0)
    put("ph1.stepsmax", x.steps_to_first_med.max(), 0)


def implementation() -> None:
    root = DATA.parent
    loc = sum(len(p.read_text().splitlines()) for p in (root / "src/fpr/gate").glob("*.py"))
    put_int("impl.gateloc", int(round(loc, -2)))
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/test_p2b_gate.py"], check=True, cwd=root,
                         capture_output=True, text=True).stdout
    put_int("impl.ntests", int(re.search(r"(\d+) tests? collected", out).group(1)))


def main() -> None:
    phase1()
    implementation()
    agentdojo()
    pipeline14()
    criteria()
    adaptive()
    sprt()
    OUT_T.mkdir(parents=True, exist_ok=True)
    lines = ["% generated by analysis/paper_numbers.py; do not edit"]
    for k in sorted(V):
        lines.append(f"\\expandafter\\def\\csname v@{k}\\endcsname{{{V[k]}}}")
    (OUT_T / "numbers.tex").write_text("\n".join(lines) + "\n")
    (PAPER / "numbers.tex").write_text("\n".join(lines) + "\n")
    pd.DataFrame(ROWS).to_csv(OUT_T / "derived.csv", index=False)
    print(f"{len(V)} macros -> {OUT_T / 'numbers.tex'}")


if __name__ == "__main__":
    main()
