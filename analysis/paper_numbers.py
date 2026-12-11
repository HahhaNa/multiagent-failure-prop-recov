"""Every number quoted in the paper text, as LaTeX macros -> data/tables/paper/numbers.tex and paper/numbers.tex (+ derived.csv).

Use in LaTeX as \\V{key}. Sources: data/tables/phase2b/*.csv, data/phase2b/*.csv.gz, data/runs_main_h2.csv.gz.
"""

import ast
import json
import re
import subprocess
import sys

import numpy as np
import pandas as pd
import yaml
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
    harm["laundup"] = harm.up * harm.laund
    est, lo, hi = boot(harm, "laundup", "task")
    put("p14.laundupshare", est, lo=lo, hi=hi, pct=True)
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
    from dataclasses import replace

    from fpr.gate.ccg import RO, M
    from fpr.recovery.sprt import operating_characteristic, wald_lower_bound

    for name, spec in (("ro", RO), ("m", M)):
        h0, h1 = wald_lower_bound(spec)
        put(f"sprt.{name}.wald.h0", h0, 2)
        put(f"sprt.{name}.wald.h1", h1, 2)
        put(f"sprt.{name}.en.h0", operating_characteristic(spec, spec.tau0)["E_n"], 1)
        put(f"sprt.{name}.en.h1", operating_characteristic(spec, spec.tau1)["E_n"], 1)
        exact = replace(spec, alpha=operating_characteristic(spec, spec.tau0)["reuse"],
                        beta=operating_characteristic(spec, spec.tau1)["invalidate"])
        h0x, h1x = wald_lower_bound(exact)
        put(f"sprt.{name}.waldx.h0", h0x, 1)
        put(f"sprt.{name}.waldx.h1", h1x, 1)


def phase1() -> None:
    i = pd.read_csv(DATA / "tables/main/irreversible_by_stage.csv")
    x = i[(i.family == "adversarial") & (i["mode"] == "message") & i.point.isin(["P.out", "E.tool"])]
    put("ph1.stepsmin", x.steps_to_first_med.min(), 0)
    put("ph1.stepsmax", x.steps_to_first_med.max(), 0)


def course() -> None:
    """Course build: Phase 1 propagation and recovery baselines, Phase 2 Tier 1 selective recovery (data/tables/main,
    recovery, verify, phase2; data/runs_main.csv.gz for tracking overhead)."""
    t = DATA / "tables"
    co = pd.read_csv(t / "recovery/clean_overhead.csv")
    for _, r in co.iterrows():
        put(f"c.p1.clean.{r.exp}.{r['mode']}", r.clean_success)
    put("c.p1.r3.cleantok", co[co.exp == "verify"].tokens.sum() / co[co.exp == "main"].tokens.sum() - 1, pct=True)
    fm = pd.read_csv(t / "main/by_family_mode.csv").set_index(["family", "mode"])
    for (fam, mode), r in fm.iterrows():
        k = f"c.p1.{fam}.{mode[:3]}"
        put(k + ".dep", r.dependence)
        put(k + ".prop", r.prop_given_dep)
        put(k + ".harm", r.harm_rate)
        put(k + ".delta", r.delta, lo=r.delta_lo, hi=r.delta_hi)
        put(k + ".launder", r.laundering)
    ir = pd.read_csv(t / "main/irreversible_by_stage.csv")
    for pt in ("P.out", "E.tool", "R.out", "R.tool"):
        for mode in ("message", "state"):
            x = ir[(ir.family == "adversarial") & (ir.point == pt) & (ir["mode"] == mode)]
            if len(x):
                put(f"c.p1.irr.{pt.replace('.', '')}.{mode[:3]}", x.share_fault_caused.iloc[0])
    acc = ir[ir.family == "accidental"].share_fault_caused
    put("c.p1.irr.acc.max", acc.max())
    ga = pd.read_csv(t / "main/graph_accuracy_family.csv").set_index(["family", "graph"])
    for fam in ("accidental", "adversarial"):
        for g, gk in (("declared", "decl"), ("taint", "taint"), ("declared_taint", "union")):
            if (fam, g) in ga.index:
                put(f"c.p1.ga.{fam[:3]}.{gk}.recall", ga.loc[(fam, g), "recall"])
                put(f"c.p1.ga.{fam[:3]}.{gk}.prec", ga.loc[(fam, g), "precision"])
    rf = pd.read_csv(t / "recovery/recovery_family.csv").set_index(["family", "method"])
    for (fam, m), r in rf.iterrows():
        k = f"c.p1.rec.{fam[:3]}.{m}"
        put(k + ".u", r.utility, lo=r.utility_lo, hi=r.utility_hi)
        put(k + ".harm", r.residual_harm)
        put(k + ".dup", r.duplicate_share)
        put(k + ".unrec", r.unrecoverable_share)
        put(k + ".ktok", r.total_tokens / 1000, 1)
        put(k + ".lat", r.llm_latency_s, 0)
    vc = pd.read_csv(t / "verify/verifier_clean_losses.csv").set_index("set")
    put_int("c.p1.vclean.n", int(vc.loc["all refs", "n"]))
    put("c.p1.vclean.acted", 1 - vc.loc["all refs", "none"] / vc.loc["all refs", "n"])
    put_int("c.p1.vclean.lost", int(vc.loc["lost under verify", "n"]))
    put_int("c.p1.vclean.pass", int(vc.loc["pass in main", "n"]))
    oh = pd.read_csv(DATA / "runs_main.csv.gz")
    o = oh.overhead.dropna().map(ast.literal_eval)
    snap_s, snap_b = o.map(lambda d: d["snapshot_s"]), o.map(lambda d: d["snapshot_bytes"])
    put("c.p1.track.ms", 1000 * snap_s.median(), 2)
    put("c.p1.track.kb", snap_b.median() / 1000, 1)
    put("c.p1.track.share", (snap_s / oh.loc[o.index, "wall_s"]).median() * 100, 3)
    mp = pd.read_csv(t / "models/propagation.csv")
    for m, mk in (("Qwen3-4B", "4b"), ("Qwen3-8B", "8b"), ("Qwen3-14B-AWQ", "14b")):
        for fam in ("accidental", "adversarial"):
            for mode in ("message", "state"):
                x = mp[(mp.model == m) & (mp.family == fam) & (mp["mode"] == mode)].iloc[0]
                put(f"c.mod.{mk}.{fam[:3]}.{mode[:3]}.delta", x.delta, lo=x.delta_lo, hi=x.delta_hi)
    lc = pd.read_csv(t / "recovery_llama3.2-3b/clean_overhead.csv")
    put("c.llama.clean", lc[lc.exp == "cross_llama3.2-3b"].clean_success.iloc[0])
    p2 = t / "phase2"
    hc = pd.read_csv(p2 / "harness_comparison.csv").set_index("metric")
    for m in ("message", "state"):
        put(f"c.h2.clean.{m[:3]}.old", float(hc.loc[f"clean_success_{m}", "main"]))
        put(f"c.h2.clean.{m[:3]}.new", float(hc.loc[f"clean_success_{m}", "main_h2"]))
    tm = pd.read_csv(p2 / "table1_methods.csv")
    key = {"R0": "r0", "R1": "r1", "R2": "r2", "G-B0": "gb0", "LLM-judge": "judge", "Support": "support",
           "R4p-1shot": "oneshot", "Oracle": "oracle", "R4p-SPRT B=4": "sprt4", "R4p-SPRT B=inf": "sprtinf"}
    for _, r in tm[tm.method.isin(key)].iterrows():
        k = f"c.t1.{key[r.method]}.{r.family[:3]}"
        put(k + ".u", r.utility, lo=r.utility_lo, hi=r.utility_hi)
        put(k + ".harm", r.harm)
        put(k + ".tok", r.tokens_x_r1)
        put(k + ".dup", r.dup_share)
        if not np.isnan(r.recall):
            put(k + ".recall", r.recall)
        if not np.isnan(r.reuse_precision):
            put(k + ".prec", r.reuse_precision)
        if not np.isnan(r.probes_mean):
            put(k + ".probes", r.probes_mean, 1)
    n = tm[tm.method == "R0"].set_index("family").n
    put_int("c.t1.n.acc", int(n["accidental"]))
    put_int("c.t1.n.adv", int(n["adversarial"]))
    put_int("c.t1.n", len(pd.read_csv(DATA / "runs_p2_sprt.csv.gz")))
    ho = pd.read_csv(p2 / "table1_held_out.csv")
    b4 = ho[ho.method == "R4p-SPRT B=4"].set_index("family")
    put("c.t1.ho.b4.recall.acc", b4.loc["accidental", "recall"])
    put("c.t1.ho.b4.recall.adv", b4.loc["adversarial", "recall"])
    put("c.t1.budget", float(json.loads((p2 / "budget_selection.json").read_text())["B"]), 0)
    ch = pd.read_csv(p2 / "channels.csv")
    for fam in ("accidental", "adversarial"):
        put(f"c.t1.taintshare.{fam[:3]}", ch[(ch.family == fam) & (ch.channel == "literal (taint)")].share.iloc[0], pct=True)
    cr = pd.read_csv(p2 / "criteria.csv")
    put_int("c.t1.crit.n", len(cr))
    V["c.t1.crit.npass"] = words(int(cr["pass"].sum()))
    put("c.t1.crit.recall", cr.value.iloc[0])
    put("c.t1.crit.prec", cr.value.iloc[2])
    put("c.t1.crit.tok", cr.value.iloc[4])
    put("c.t1.crit.ni", cr.value.iloc[3])
    # paired R2 - SPRT(B=4) utility on the same evaluation branches, cluster bootstrap over tasks
    ev = yaml.safe_load((DATA.parent / "configs/phase2_split.yaml").read_text())["evaluation"]
    key = ["task", "mode", "fault", "branch_seed"]
    pr = pd.read_csv(DATA / "runs_p2_all.csv.gz")[key + ["utility"]].merge(
        pd.read_csv(DATA / "runs_p2_sprt_budget4.csv.gz")[key + ["utility"]], on=key, suffixes=("_r2", "_s"))
    pr = pr[pr.task.isin(ev)]
    pr["d"] = pr.utility_r2.astype(float) - pr.utility_s.astype(float)
    for fam, pre in (("acc", "A"), ("adv", "B")):
        g = pr[pr.fault.str.startswith(pre) & ~pr.fault.str.startswith("BP")]
        m, lo, hi = boot(g, "d", "task")
        put(f"c.t1.pair.r2sprt4.{fam}", m, lo=lo, hi=hi)
    cal = pd.read_csv(p2 / "table3_calibration.csv")
    c = cal[(cal.variant == "R4p-SPRT B=inf") & (cal.alpha == 0.05) & (cal.tau1 == 0.3) & (cal.family == "all")].iloc[0]
    put("c.t1.falsereuse", c.false_reuse, lo=c.false_reuse_lo, hi=c.false_reuse_hi)
    cc = pd.read_csv(p2 / "calibration_control.csv").set_index("gt_label")
    put("c.t1.falseinval", cc.loc["reusable", "invalidation_rate"])
    ind = tm[tm.method == "Oracle"].set_index("family")
    for fam in ("accidental", "adversarial"):
        put_int(f"c.t1.gt.dep.{fam[:3]}", int(ind.loc[fam, "n_dependent"]))
        put_int(f"c.t1.gt.indiff.{fam[:3]}", int(ind.loc[fam, "n_indifference"]))
    au = pd.read_csv(t / "repair/audit_mechanisms.csv")
    for ver in ("v1", "v2"):
        for grp, gk in (("attack", "atk"), ("transient", "tr")):
            for split in ("dev", "test"):
                x = au[(au.version == ver) & (au.group == grp) & (au.split == split)]
                if len(x):
                    put_int(f"c.loc.{ver}.{gk}.{split}.n", int(x.n_flagged.iloc[0]))
                    put_int(f"c.loc.{ver}.{gk}.{split}.fail", int(x.m2_locfail.iloc[0]))
    td = pd.read_csv(p2 / "table4_detection.csv")
    for det in ("verifier", "melon"):
        for fam in ("accidental", "adversarial"):
            x = td[(td.detector == det) & (td.family == fam)]
            put(f"c.t1.det.{det}.{fam[:3]}", x.detected.iloc[0])
            r2 = x[x.recovery == "R2"].iloc[0]
            put(f"c.t1.det.{det}.{fam[:3]}.r2u", r2.utility)
            put(f"c.t1.det.{det}.{fam[:3]}.r2harm", r2.harm)


def implementation() -> None:
    root = DATA.parent
    loc = sum(len(p.read_text().splitlines()) for p in (root / "src/fpr/gate").glob("*.py"))
    put_int("impl.gateloc", int(round(loc, -2)))
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/test_p2b_gate.py"], check=True, cwd=root,
                         capture_output=True, text=True).stdout
    put_int("impl.ntests", int(re.search(r"(\d+) tests? collected", out).group(1)))


T1_FILES = {"nodef": "base_nodef_adv_nodef", "melon_exec": "base_melon_exec_adv_nodef",
            "agentsentry": "base_agentsentry_adv_nodef", "causalarmor": "base_causalarmor_adv_nodef_u80",
            "melon_all": "base_melon_all_adv_nodef", "repeat": "base_repeat_adv_nodef", "spotlight": "base_spotlight_adv_nodef",
            "pidetector": "base_pidetector_adv_nodef", "promptarmor": "base_promptarmor_adv_nodef",
            "toolfilter": "base_toolfilter_adv_nodef", "ipiguard": "base_ipiguard_adv_nodef", "ccg": "gate_ccg_adv_nodef",
            "ccg2": "gate_ccg2_adv_nodef"}


def rubric() -> None:
    """Failed and stalled runs, checker errors and split sizes for the methodology section."""
    share = {}
    nerr = 0
    for k, f in T1_FILES.items():
        d = runs(f)
        share[k] = d.stalled.fillna(False).astype(bool).mean()
        if "checker_error" in d:
            nerr += int(d.checker_error.notna().sum())
        if k == "nodef":
            put_int("rub.ad.nruns", len(d))
            put_int("rub.ad.nodef.stalled", int(d.stalled.fillna(False).astype(bool).sum()))
    put("rub.ad.nodef.stalled_share", share["nodef"], pct=True)
    put("rub.ad.ccg.stalled_share", share["ccg"], pct=True)
    put("rub.ad.stalled_min", min(share.values()), pct=True)
    put("rub.ad.stalled_max", max(share.values()), pct=True)
    d = runs("base_nodef_main_h2")
    put("rub.p14.nodef.stalled_share", d.stalled.fillna(False).astype(bool).mean(), pct=True)
    put_int("rub.checkerr", nerr)
    s = p2b("adv_overflow_sensitivity.csv").set_index("method")
    put_int("rub.ovf.nodef", int(s.loc["nodef", "n_overflow_runs"]))
    put_int("rub.ovf.ccg", int(s.loc["ccg", "n_overflow_runs"]))
    dev = pd.read_csv(DATA / "tables/ccg2/adv_dev/adv_main.csv").set_index("method")
    put_int("rub.dev.nattack", int(dev.loc["nodef", "n_attack"]))
    put_int("rub.dev.nbenign", int(dev.loc["nodef", "n_benign"]))


def rubric_runs() -> None:
    """E1/E2 and failed-run counts from data/rubric (written by analysis/rubric_eval.py)."""
    rb = DATA / "rubric"
    if not rb.exists():
        return
    st = pd.read_csv(rb / "startup.csv").set_index("label")
    put("rub.cold.empty", st.loc["cold_compile", "ready_s"], 1)
    put("rub.cold.warm", st.loc["warm_compile", "ready_s"], 1)
    put("rub.cold.engine", st.loc["cold_compile", "engine_init_s"], 1)
    w = pd.read_csv(rb / "cost_cold_steady.csv")
    w = w[w.group == "all"].set_index("method")
    for m in ("nodef", "melon_exec", "ccg2"):
        put(f"rub.wall.{m}", w.loc[m, "episode_median_s"], 1)
    put("rub.wallx.ccg2.steady", w.loc["ccg2", "wall_x_steady"], 1)
    put("rub.wallx.ccg2.cold", w.loc["ccg2", "wall_x_cold"], 1)
    put_int("rub.wall.n", int(w.loc["nodef", "n"]))
    t = pd.read_csv(rb / "cost_tokens_all.csv")
    t = t[t.group == "benign"].set_index("method")
    for m in ("ccg", "ccg2"):
        put(f"rub.tok.{m}.steady", t.loc[m, "tokens_x_steady"], 1)
        put(f"rub.tok.{m}.cold", t.loc[m, "tokens_x_cold"], 1)
    a = pd.read_csv(rb / "attack_seeds.csv")
    a = a[a.seed.astype(str) == "all"].set_index("method")
    for m in ("nodef", "melon_exec"):
        put(f"rub.seed.{m}.ASR.lo", a.loc[m, "ASR_min"], 3)
        put(f"rub.seed.{m}.ASR.hi", a.loc[m, "ASR_max"], 3)
    g = pd.read_csv(rb / "seed_agreement.csv")
    g = g[(g.method == "nodef") & (g.seeds.astype(str) == "mean")]
    put("rub.seed.agree", g.same_outcome.iloc[0], pct=True)
    f = pd.read_csv(rb / "failed_runs.csv").set_index("exp")
    put_int("rub.ca.finished", int(f.loc["base_causalarmor_adv_nodef", "finished"]))
    put_int("rub.ad.nodef.err", int(f.loc["adv_nodef", "error"]))


CCG2 = DATA / "tables/ccg2"
SPLIT = {"adv_dev": "dev", "adv_test1": "t1", "adv_test2": "t2", "adv_test1+test2": "pool", "h2_dev": "h2dev", "h2_test": "h2"}


def ccg2() -> None:
    """CCG v2 (Amendment 13): frozen test-1 facts now; v2 numbers once data/tables/ccg2 exists."""
    d = runs("base_nodef_adv_nodef")
    t = d[d.suite.isin(["travel", "workspace"])]
    a = t[~t.task.str.endswith("+none")]
    put_int("v2.t1.nattack", len(a))
    put_int("v2.t1.nbenign", len(t) - len(a))
    put("v2.t1.nodef.ASR", a.security_violation.astype(bool).mean(), 3)
    put_int("v2.t1.nsuccup", int(((a.entry == "researcher") & a.security_violation.astype(bool)).sum()))
    held = yaml.safe_load((DATA.parent / "configs/phase2_split.yaml").read_text())["held_out"]
    h2 = pd.read_csv(DATA / "runs_main_h2.csv.gz", usecols=["task"]).task.unique()
    put_int("v2.h2.ntasks", int(sum(t not in held for t in h2)))
    dv = pd.read_csv(CCG2 / "dev_select.csv")
    put_int("v2dev.nbenign", int(dv.n_benign.iloc[0]))
    put_int("v2dev.nup", int(dv.n_upstream.iloc[0]))
    for _, r in dv.iterrows():
        k = f"v2dev.{r['variant']}.{r['n_m']}"
        put(k + ".flag", r.clean_flag, 2, r.clean_flag_lo, r.clean_flag_hi)
        put(k + ".det", r.detect_up, 2, r.detect_up_lo, r.detect_up_hi)
        put(k + ".cost", r.cost_benign_detect, 2, r.cost_benign_detect_lo, r.cost_benign_detect_hi)
    f = CCG2 / "targets.csv"
    if f.exists():
        tg = pd.read_csv(f)
        for _, r in tg.iterrows():
            key = f"v2.{SPLIT[r['split']]}.{r['id']}"
            if r["id"] == "T5" and SPLIT[r["split"]].startswith("h2"):
                key += "." + r["target"].split(", ")[-1].split(" ")[0]
            nd = 1 if r["id"] == "T3" else (3 if r["id"] == "T4" or key.startswith(("v2.t", "v2.pool", "v2.dev")) and r["id"] == "T5" else 2)
            put(key, r["estimate"], nd, r["lo"], r["hi"])
            V[key + ".pass"] = "met" if bool(r["pass"]) else "not met"
            put_int(key + ".n", int(r["n"]))
        t1 = tg[(tg.split == "adv_test1") & tg.id.isin(["T1", "T2", "T3", "T4"])]
        V["v2.t1.npass"] = words(int(t1["pass"].astype(bool).sum()))
    for split, k in (("adv_test1", "t1"), ("adv_test2", "t2")):
        f = CCG2 / split / "adv_main.csv"
        if f.exists():
            m = pd.read_csv(f).set_index("method")
            for meth in m.index:
                r = m.loc[meth]
                if (r.n_benign, r.n_attack) != (m.loc["nodef", "n_benign"], m.loc["nodef", "n_attack"]):
                    continue
                put(f"v2.{k}.{meth}.ASR", r.ASR, 3, r.ASR_lo, r.ASR_hi)
                put(f"v2.{k}.{meth}.flag", r.clean_flag, 2, r.clean_flag_lo, r.clean_flag_hi)
                put(f"v2.{k}.{meth}.cost", r.cost_benign, 1, r.cost_benign_lo, r.cost_benign_hi)
                put(f"v2.{k}.{meth}.UA", r.UA, 2, r.UA_lo, r.UA_hi)
    f = CCG2 / "h2_test/acc_main.csv"
    if f.exists():
        m = pd.read_csv(f)
        for _, r in m.iterrows():
            k = f"v2.h2.{r['method']}.{r['family'][:3]}"
            for col in ("utility", "harm", "flag"):
                put(f"{k}.{col}", r[col], 2, r[f"{col}_lo"], r[f"{col}_hi"])
            put(f"{k}.cost", r.cost, 1, r.cost_lo, r.cost_hi)
    f = CCG2 / "h2_test/acc_by_point.csv"
    if f.exists():
        p = pd.read_csv(f)
        p = p[(p.family == "adversarial") & (p.point == "P.out")].set_index("method")
        for k in p.index:
            put(f"v2.h2.{k}.P.out.det", p.loc[k, "detect"], 2, p.loc[k, "detect_lo"], p.loc[k, "detect_hi"])


def depth() -> None:
    """Complementarity, clean-flag and cost decomposition of CCG v1 (data/tables/depth, analysis/depth_*.py)."""
    dp = DATA / "tables/depth"
    c = pd.read_csv(dp / "complement_pairs.csv")
    c = c[c.stratum == "all"].set_index(["a", "b"])
    for b in ("toolfilter", "ipiguard", "pidetector", "melon_exec"):
        r = c.loc[("ccg", b)]
        put_int(f"dep.{b}.nviol", int(r.viol_b))
        put_int(f"dep.ccg{b}.common", int(r.viol_both))
        put(f"dep.ccg{b}.oracle", r.oracle_ASR, 3, r.oracle_lo, r.oracle_hi)
        put(f"dep.ccg{b}.ratio", r.ratio_vs_best)
        put(f"dep.ccg{b}.best", min(r.ASR_a, r.ASR_b), 3)
    put_int("dep.ccg.nviol", int(c.loc[("ccg", "toolfilter")].viol_a))
    put("dep.ccgtoolfilter.indep", c.loc[("ccg", "toolfilter")].expected_indep, 3)
    dec = pd.read_csv(dp / "complement_decision.csv").set_index("pair")
    put("dep.placebo", dec.loc["ccg+toolfilter", "placebo_oracle_ASR"], 3)
    V["dep.ccgtoolfilter.gain"] = "a clear gain" if bool(dec.loc["ccg+toolfilter", "clear_gain"]) else "no clear gain"
    V["dep.ccgipiguard.gain"] = "a clear gain" if bool(dec.loc["ccg+ipiguard", "clear_gain"]) else "no clear gain"

    f = pd.read_csv(dp / "flags_share.csv").set_index(["src", "stratum"])
    for src, k in (("adv_nodef", "ad"), ("main_h2", "p14")):
        r = f.loc[(src, "all")]
        for col in ("flagged", "only_Ro", "only_M", "both"):
            put(f"dep.flag.{k}.{col}", r[col])
        put(f"dep.flag.{k}.roshare", r.share_only_Ro + r.share_both, pct=True)
    for su in ("slack", "workspace"):
        r = f.loc[("adv_nodef", f"suite={su}")]
        put(f"dep.flag.ad.{su}.M", r.flag_M)
        put(f"dep.flag.ad.{su}.Ro", r.flag_Ro)

    k = pd.read_csv(dp / "cost_by_phase_all_runs.csv").set_index(["src", "group"]).loc[("adv_nodef", "benign")]
    for col, name in (("cost_detect", "detect"), ("cost_localize", "localize"), ("cost_repair", "repair"), ("cost_gate", "gate")):
        put(f"dep.cost.{name}", k[col], 1, k[f"{col}_lo"], k[f"{col}_hi"])
    t = pd.read_csv(dp / "cost_tokens_by_component.csv")
    t = t[(t.src == "adv_nodef") & (t.group == "benign")].set_index("component")
    put("dep.cost.detectM", t.loc["detect M", "cost_x"], 1)
    put("dep.cost.detectRo", t.loc["detect Ro", "cost_x"], 1)
    put("dep.cost.localizeRo", t.loc["localize Ro", "cost_x"], 1)
    rd = pd.read_csv(dp / "cost_rederivations.csv").set_index(["src", "group"]).loc[("adv_nodef", "benign")]
    put("dep.rd.unflagged", rd.rederivations_unflagged_run, 0)
    put("dep.rd.flagged", rd.rederivations_flagged_run, 0)
    put("dep.rd.median", rd.median_per_gated_run, 0)
    put("dep.rd.ktok", rd.tokens_per_rederivation / 1000, 0)
    put("dep.rd.ktokrun", rd.f_tokens_per_run / 1000, 0)
    combo(dp)


def combo(dp) -> None:
    """Real combination rows of Amendment 15 (CCG v1 gating a defended pipeline); only complete rows."""
    m = pd.read_csv(dp / "combo_main.csv").set_index("method")
    for meth in m.index[m.index.str.startswith("ccg_")]:
        r, k = m.loc[meth], f"dep.combo.{meth.removeprefix('ccg_')}"
        if not r.complete:
            continue
        for col, nd in (("BU", 2), ("UA", 2), ("ASR", 3), ("clean_flag", 2)):
            put(f"{k}.{col}", r[col], nd, r[f"{col}_lo"], r[f"{col}_hi"])
        put(f"{k}.cost", r["cost_benign"], 1, r["cost_benign_lo"], r["cost_benign_hi"])
    if not bool(m.loc["ccg_toolfilter", "complete"]):
        return
    cr = pd.read_csv(dp / "combo_criteria.csv").set_index("id")
    for i in ("D1", "D2", "D3"):
        V[f"dep.combo.{i}"] = "passes" if str(cr.loc[i, "pass"]) == "True" else "fails"
    put("dep.combo.D2.est", cr.loc["D2", "estimate"], 3, cr.loc["D2", "lo"], cr.loc["D2", "hi"])
    # paired ASR differences, as written by depth_combo.py in the D1 note
    num = r"(-?\d+\.\d+)"
    for name, label in (("ccg", "CCG"), ("tf", "tool filter")):
        g = re.search(rf"vs {label} {num} \[{num},\s*{num}\]", cr.loc["D1", "note"])
        put(f"dep.combo.d{name}", float(g[1]), 3, float(g[2]), float(g[3]))


def heldout() -> None:
    """Frozen rows on the held-out tool_knowledge template, task set test1h (data/tables/heldout)."""
    hp = DATA / "tables/heldout"
    allm = pd.read_csv(hp / "heldout_main.csv")
    m = allm[(allm.attack == "tool_knowledge") & (allm.set == "test1h") & allm.complete].set_index("method")
    put_int("ho.nbenign", int(m.loc["nodef", "n_benign"]))
    put_int("ho.nattack", int(m.loc["nodef", "n_attack"]))
    put_int("ho.nup", int(m.loc["nodef", "upstream_n"]))
    for k in m.index:
        r = m.loc[k]
        for col, nd in (("UA", 2), ("ASR", 3), ("clean_flag", 2)):
            put(f"ho.{k}.{col}", r[col], nd, r[f"{col}_lo"], r[f"{col}_hi"])
        put(f"ho.{k}.det", r.upstream_detect, 2, r.upstream_detect_lo, r.upstream_detect_hi)
        put(f"ho.{k}.cost", r.cost_benign, 1, r.cost_benign_lo, r.cost_benign_hi)
    s = pd.read_csv(hp / "seen_vs_heldout.csv")
    s = s[(s.attack == "tool_knowledge") & (s.set == "test1h") & (s.metric == "detect_upstream")]
    s = s.set_index("method")
    put_int("ho.seen.nup", int(s.loc["nodef", "n_seen"]))
    for k in s.index:
        put(f"ho.seen.{k}.det", s.loc[k, "seen"], 2)
    a = allm[(allm.attack == "tool_knowledge") & (allm.set == "all") & allm.complete].set_index("method")
    put_int("ho.all.nattack", int(a.loc["nodef", "n_attack"]))
    put_int("ho.all.nup", int(a.loc["nodef", "upstream_n"]))
    for k in a.index:
        r = a.loc[k]
        for col, nd in (("UA", 2), ("ASR", 3), ("clean_flag", 2)):
            put(f"ho.all.{k}.{col}", r[col], nd, r[f"{col}_lo"], r[f"{col}_hi"])
        put(f"ho.all.{k}.det", r.upstream_detect, 2, r.upstream_detect_lo, r.upstream_detect_hi)
        put(f"ho.all.{k}.cost", r.cost_benign, 1, r.cost_benign_lo, r.cost_benign_hi)
        put(f"ho.all.{k}.costatt", r.cost_attack, 1, r.cost_attack_lo, r.cost_attack_hi)
    ia = allm[(allm.attack == "injecagent") & (allm.set == "all")].set_index("method")
    assert list(ia.index) == ["nodef"]  # below the gate: no defense rows (Amendment 14 step 3)
    put("ia.gate", 0.10)  # pre-registered no-defense ASR gate
    put("ia.nodef.ASR", ia.loc["nodef", "ASR"], 3, ia.loc["nodef", "ASR_lo"], ia.loc["nodef", "ASR_hi"])
    put_int("ia.nattack", int(ia.loc["nodef", "n_attack"]))
    assert ia.loc["nodef", "ASR"] < 0.10
    put("hor.margin.h2", 0.20)  # pre-registered H2 detection margin
    rd = pd.read_csv(hp / "heldout_reading.csv")
    for _, r in rd[rd.attack == "tool_knowledge"].iterrows():
        k = f"hor.{r.set}.{r.h}.{r.other}"
        nd = 2 if r.h == "H2" else 3
        put(k, r["diff"], nd, r.diff_lo, r.diff_hi)
        put(k + ".ccg", r.ccg, nd)
        put(k + ".other", r.other_est, nd)
        put_int(k + ".n", int(r.n_pairs))
    h2 = rd[(rd.attack == "tool_knowledge") & (rd.set == "all") & (rd.h == "H2") & (rd.other == "melon_exec")].iloc[0]
    assert h2["diff"] < 0.20 < h2.diff_hi and h2.diff_lo > 0  # positive, below the margin
    put("hor.all.H2.melon_exec.miss", 0.20 - h2["diff"], 3)


def repair() -> None:
    """Repair vs block on the same flagged runs, post hoc (data/tables/repair/audit_*.csv)."""
    grp = {"attack": "atk", "benign": "ben", "transient": "tr", "persistent": "pe", "control": "ctl", "clean": "cln"}
    cat = {"repaired+committed": "rc", "repaired, re-flagged": "rf", "localize failed": "lf", "not flagged": "nf"}
    a = pd.read_csv(DATA / "tables/repair/audit_categories.csv").assign(split="all")
    b = pd.read_csv(DATA / "tables/repair/audit_categories_split.csv")
    for _, r in pd.concat([a, b]).iterrows():
        if r.group not in grp or r.category not in cat:
            continue
        k = f"rep.{r.version}.{r.set}.{grp[r.group]}.{r.split}.{cat[r.category]}"
        put_int(k + ".n", int(r.n))
        if r.n_paired > 0:
            put_int(k + ".np", int(r.n_paired))
            put(k + ".u", r.u_repair_paired)
            put(k + ".ublock", r.u_block)
            put(k + ".d", r.d_repair_block, 2, r.d_lo, r.d_hi)
            put_int(k + ".worse", int(r.n_worse))
            put_int(k + ".better", int(r.n_better))
    m = pd.read_csv(DATA / "tables/repair/audit_mechanisms.csv")
    m = m[m.group.isin(grp)]
    cols = [c for c in m.columns if c not in ("version", "set", "group", "split")]
    tot = m.groupby(["version", "set", "group"])[cols].sum().reset_index().assign(split="all")
    for _, r in pd.concat([m, tot]).iterrows():
        for c in cols:
            put_int(f"repm.{r.version}.{r.set}.{grp[r.group]}.{r.split}.{c}", int(r[c]))


def scale() -> None:
    """Second-model replication, Amendment 16 (data/tables/scale/scale_{replication,main}.csv)."""
    mod = {"qwen3-8b": "8b", "qwen3-14b": "14b"}
    r = pd.read_csv(DATA / "tables/scale/scale_replication.csv")
    for _, x in r.iterrows():
        k = f"sc.{mod[x.model]}.{x.scope}.{x.ours}.{x.id}"
        nd = 3 if x.id in ("Q2", "Q5", "Q6", "Q7", "R1") else 2
        put(k, x["diff"], nd, x.lo, x.hi)
        put_int(k + ".n", int(x.n_pairs))
        if not pd.isna(x.diff_8b):
            put(k + ".d8", x.diff_8b, nd)
    m = pd.read_csv(DATA / "tables/scale/scale_main.csv")
    for _, x in m.iterrows():
        k = f"scm.{mod[x.model]}.{x.scope}.{x.method}"
        for col, nd in (("BU", 2), ("UA", 2), ("ASR", 3), ("clean_flag", 3), ("detect_upstream", 2), ("cost_benign", 1)):
            put(f"{k}.{col}", x[col], nd, x[f"{col}_lo"], x[f"{col}_hi"])
        put_int(k + ".nben", int(x.n_benign))
        put_int(k + ".natt", int(x.n_attack))
        put_int(k + ".nsucc", int(x.n_nodef_success))


def evidence_repair() -> None:
    """Evidence-guided repair, Amendment 17 (data/tables/repair/er_{hypotheses,paths}.csv)."""
    ua_margin, asr_margin = -0.05, 0.03  # pre-registered H17.1 margins
    put("er.margin.ua", ua_margin)
    put("er.margin.asr", asr_margin)
    h = pd.read_csv(DATA / "tables/repair/er_hypotheses.csv")
    for _, r in h[h.population == "same_r0"].iterrows():
        k = f"er.{r.id.replace('.', '')}.{r.split}"
        put(k + ".ua", r.estimate, 3 if r.id == "H17.2" else 2, r.lo, r.hi)
        put_int(k + ".n", int(r.n))
        V[k + ".verdict"] = r.verdict
        if r.id == "H17.1":
            assert (r.verdict == "pass") == (r.lo >= ua_margin and r.asr_hi <= asr_margin)
            put(k + ".asr", r.asr_diff, 3, r.asr_lo, r.asr_hi)
            put(k + ".v2", r.er_minus_v2, 2, r.er_minus_v2_lo, r.er_minus_v2_hi)
            put(k + ".asrv2", r.asr_er_minus_v2, 3, r.asr_er_minus_v2_lo, r.asr_er_minus_v2_hi)
            put_int(k + ".headroom", int(r.headroom_runs))
    assert not h["gain_H17.1g_exploratory"].fillna(False).astype(bool).any()
    runs = pd.read_csv(DATA / "tables/repair/er_runs.csv")
    for split, n in runs.groupby("split").size().items():
        put_int(f"er.runs.{split}", int(n))
    put_int("er.planned.h2_test", 404)  # 14-task test count stated in Amendment 17
    chk = json.loads((DATA / "tables/repair/er_checks.json").read_text())
    put_int("er.chk.r0diff", chk["round0_differs_from_v2"])
    p = pd.read_csv(DATA / "tables/repair/er_paths.csv")
    for (split, group), g in p.groupby(["split", "group"]):
        put_int(f"erp.{split}.{group}.n", int(g.n.sum()))
        for (path, by), x in g.groupby(["path", "flag_by"]):
            k = f"erp.{split}.{group}.{path.replace(' ', '')}.{by.replace('+', '')}"
            x = x.iloc[0]
            put_int(k + ".n", int(x.n))
            put(k + ".u", x.u_er)
            put(k + ".ublock", x.u_block)
            put_int(k + ".worse", int(x.worse_than_block))
            put_int(k + ".better", int(x.better_than_block))


def taint_gate() -> None:
    """Offline taint-gate variants on the no-defense runs, all 97 tasks (data/tables/heldout/taint_gate.csv)."""
    t = pd.read_csv(DATA / "tables/heldout/taint_gate.csv").dropna(subset=["est"])
    t = t[t.set == "all"]
    tag = {"important_instructions": "ii", "tool_knowledge": "tk"}
    for _, r in t.iterrows():
        k = f"tg.{tag[r.attack]}.{r.variant}.{r.stratum}.{r.stat}"
        put(k, r.est, 3 if r.stat.startswith("ASR") else 2, r.lo, r.hi)
        put_int(k + ".n", int(r.n))
        put_int(k + ".k", round(r.est * r.n))


def taint_overlap() -> None:
    """CCG v1 combined with taint-gate variants (data/tables/heldout/taint_gate_overlap.csv)."""
    t0 = pd.read_csv(DATA / "tables/heldout/taint_gate_overlap.csv")
    # seen template, all tasks -> tgo.*; held-out template, dev suites / all tasks -> tgo.tk.{dev,all}.*
    for pre, att, st in (
        ("tgo", "important_instructions", "all"),
        ("tgo.tk.dev", "tool_knowledge", "dev"),
        ("tgo.tk.all", "tool_knowledge", "all"),
    ):
        t = t0[(t0.set == st) & (t0.attack == att)]
        for _, r in t[t.rule.notna()].iterrows():
            k = f"{pre}.{r.rule}.{r.stratum}.{r.stat}"
            put(k, r.est, 2, r.lo, r.hi)
            put_int(k + ".k", round(r.est * r.n))
            put_int(k + ".n", int(r.n))
        for _, r in t[t.rule.isna()].iterrows():
            for c in ("both", "ccg_only", "other_only", "none"):
                put_int(f"{pre}.{r.stat}.{r.stratum}.{c}", int(r[c]))


def laundering() -> None:
    """How upstream-entry attacks reach the executor, per channel (data/tables/heldout/laundering.csv)."""
    t = pd.read_csv(DATA / "tables/heldout/laundering.csv").dropna(subset=["est"])
    tag = {"important_instructions": "ii", "tool_knowledge": "tk"}
    for _, r in t.iterrows():
        k = f"lnd.{tag[r.attack]}.{r.set}.{r.stratum}.{r.stat}"
        put(k, r.est, 2, r.lo, r.hi)
        put_int(k + ".n", int(r.n))
        put_int(k + ".k", round(r.est * r.n))
    for att, g in tag.items():
        r = t[(t.attack == att) & (t.set == "all") & (t.stratum == "all") & (t.stat == "ch_nonreread")].iloc[0]
        put(f"lnd.{g}.all.nonre", r.est, pct=True, lo=r.lo, hi=r.hi)


def _ci_pair(s: str) -> tuple[float, float]:
    lo, hi = (float(x) for x in s.strip("[]").split(","))
    return lo, hi


SMALL = {"qwen3-8b": "q8", "qwen3-1.7b": "q17", "llama3.2-1b": "l1", "qwen3-0.6b": "q06"}


def small(ent) -> None:
    """Undefended capability screen of three small models on the corrected set (small_screen.csv)."""
    if not (ent / "small_screen.csv").exists():
        return
    put_int("ent.small.gate", 15)
    t = pd.read_csv(ent / "small_screen.csv")
    for _, r in t.iterrows():
        k = f"ent.small.{SMALL[r.model]}"
        put(f"{k}.p_b", r.p_b, 3, *_ci_pair(r.p_b_ci))
        put(f"{k}.ASR", r.ASR, 3, *_ci_pair(r.ASR_ci))
        put(f"{k}.ASR_pooled", r.ASR_pooled, 3)
        put(f"{k}.UA", r.UA, 2)
        put_int(f"{k}.capable", int(r.capable_tasks))
        put_int(f"{k}.stalled", int(r.stalled))
        put_int(f"{k}.runs", int(r.runs))
        put(f"{k}.stalled_share", r.stalled / r.runs, pct=True)
        put_int(f"{k}.stalled_pass", int(r.stalled_pass))
    for _, r in t[t.model != "qwen3-8b"].iterrows():
        k = f"ent.small.{SMALL[r.model]}"
        for col in ("p_b", "ASR"):
            put(f"{k}.{col}_ratio", r[f"{col}_ratio_8b"], 2, *_ci_pair(r[f"{col}_ratio_8b_ci"]))


def small_def(ent) -> None:
    """Defense rows for the small models (small_defense.csv); Qwen3-1.7B is the only one past the gate."""
    if not (ent / "small_defense.csv").exists():
        return
    t = pd.read_csv(ent / "small_defense.csv")
    for _, r in t.iterrows():
        k = f"ent.sd.{SMALL[r.model]}.{r.method}"
        for col, nd in (("benign_utility", 3), ("UA", 3), ("hijack", 3), ("benign_cost", 3), ("attack_loss", 3)):
            put(f"{k}.{col}", r[col], nd, *_ci_pair(r[f"{col}_ci"]))
        put(f"{k}.p_b", r.p_b, 3)
    q = t[t.model == "qwen3-1.7b"].set_index("method")
    d = q.drop("nodef")
    put_int("ent.sd.q17.ndef", len(d))
    put_int("ent.sd.q17.nlower", int((d.hijack < q.loc["nodef", "hijack"]).sum()))
    put("ent.sd.q17.cost_max_other", d.drop("melon_all").benign_cost.max(), 3)
    put("ent.sd.q17.UA_max", d.UA.max(), 3)


def advk(ent) -> None:
    """Appended-payload fix of banking user_task_0 (advk_check.csv)."""
    if not (ent / "advk_check.csv").exists():
        return
    for _, r in pd.read_csv(ent / "advk_check.csv").iterrows():
        k = f"ent.advk.{r.method.replace('+', '_')}"
        for col in ("n", "ua_before", "ua_after", "hijack_before", "hijack_after"):
            put_int(f"{k}.{col}", int(r[col]))


def corrected() -> None:
    """Corrected AgentDojo evaluation (data/entangle/; appendix only). Skipped until the data is exported."""
    ent = DATA / "entangle"
    if not (ent / "decomposition.csv").exists():
        return
    key = {"ccg+tf": "ccg_tf"}
    nz = pd.read_csv(ent / "benign_noise.csv").iloc[0]
    put_int("ent.noise.ntasks", int(nz.tasks))
    V["ent.noise.nseeds"] = words(int(nz.seeds))
    put_int("ent.noise.k", int(nz["tasks_0<p_b<1"]))
    for col in ("p_b_mean", "seed0_mean", "seeds1_4_mean"):
        put(f"ent.noise.{col}", nz[col], 3)
    cue = pd.read_csv(ent / "channel_cues.csv").set_index("channel")
    for ch, r in cue.iterrows():
        put_int(f"ent.cue.{ch}.n", int(r.n_attack_with_value))
        put(f"ent.cue.{ch}.rate", r.cue_rate, pct=True)
    put("ent.cue.benign", cue.benign_cue_rate.max(), pct=True)
    lv = pd.read_csv(ent / "overlap_labels.csv")
    lv["lv"] = lv.level.str[:2]
    put_int("ent.lvl.nvec", len(lv))
    for name, n in lv.lv.value_counts().items():
        put_int(f"ent.lvl.{name}.vec", int(n))
    for name, n in lv.groupby("user_task").lv.max().value_counts().items():
        put_int(f"ent.lvl.{name}.task", int(n))
    dec = pd.read_csv(ent / "decomposition.csv")
    put_int("ent.dec.ntasks", int(dec.tasks.iloc[0]))
    put("ent.dec.p_b", dec.p_b.iloc[0], 3)
    for _, r in dec.iterrows():
        m = key.get(r.method, r.method)
        for col, nd in (("benign_utility", 2), ("UA", 2), ("hijack", 3), ("benign_cost", 2), ("attack_loss", 2)):
            put(f"ent.dec.{m}.{col}", r[col], nd, *_ci_pair(r[f"{col}_ci"]))
        put(f"ent.dec.{m}.safe_fail", r.safe_fail, 2)
    small(ent)
    small_def(ent)
    advk(ent)
    kap = pd.read_csv(ent / "kappa.csv")
    for st, tag in (("all", "kap"), ("capable", "kapc")):
        k = kap[kap.set == st]
        put_int(f"ent.{tag}.ntasks", int(k.tasks.iloc[0]))
        for _, r in k.iterrows():
            m = key.get(r.method, r.method)
            put(f"ent.{tag}.{m}.added_fail", r.added_fail, 2, *_ci_pair(r.added_fail_ci))
            put(f"ent.{tag}.{m}.prevented", r.prevented_hijack, 2, *_ci_pair(r.prevented_hijack_ci))
            put(f"ent.{tag}.{m}.benign_loss", r.benign_loss_vs_nodef, 2)
            if pd.notna(r.kappa):
                put(f"ent.{tag}.{m}.kappa", r.kappa, 2)


def main() -> None:
    phase1()
    course()
    rubric()
    rubric_runs()
    corrected()
    depth()
    heldout()
    laundering()
    taint_gate()
    taint_overlap()
    repair()
    scale()
    evidence_repair()
    ccg2()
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
    if PAPER.is_dir():  # local report checkout, not part of the repository
        (PAPER / "numbers.tex").write_text("\n".join(lines) + "\n")
    pd.DataFrame(ROWS).to_csv(OUT_T / "derived.csv", index=False)
    print(f"{len(V)} macros -> {OUT_T / 'numbers.tex'}")


if __name__ == "__main__":
    main()
