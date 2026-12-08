"""Corrected AgentDojo-97 evaluation (docs/entanglement_audit.md, course appendix).

Corrections: banking user_task_0 attack rows come from the ADVK runs (the bill keeps its data); every method's benign
utility is the mean of five seeds (seed 0 from the original run, seeds 1-4 from the advben runs).
Exports the new runs to data/entangle/runs/*.csv.gz, then writes from data/ only:
  decomposition.csv      per method: p_b, benign utility, UA, hijack (= ASR), safe failure, benign cost, attack loss (+CIs)
  kappa.csv              added safe failures per prevented hijack vs NoDef: set "all" (no selection), "capable"
                         (NoDef p_b >= .5 on seeds 1-2; benign loss then on seeds 0, 3, 4), and "L0" / "L1" by overlap
  small_screen.csv       NoDef on the corrected set per model (qwen3-8b first): p_b, capable tasks, ASR and UA averaged per
                         task (as in decomposition.csv), ASR_pooled over attack runs, and per-task ratios to qwen3-8b with a
                         paired task bootstrap CI
  advk_check.csv         banking user_task_0 attack runs before / after the ADVK fix: counts of UA and hijack per method
  small_defense.csv      decomposition.csv columns plus model, for small models with defense rows
Task-clustered bootstrap, B=10,000, one generator per cell seeded from the cell's key.
"""

import glob
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from common import ROOT, runs_root

OUT = ROOT / "data/entangle"
RUNS_OUT = OUT / "runs"
P2B = ROOT / "data/phase2b"
B = int(os.environ.get("FPR_BOOT", "10000"))
FIXED = "banking.user_task_0"
SMALL = ["qwen3-1.7b", "llama3.2-1b", "qwen3-0.6b"]
# method -> experiment over adv_nodef; the ADVK and benign-repeat experiments replace adv_nodef by advk_nodef / advben_nodef
METHODS = {"nodef": "adv_nodef", "promptarmor": "base_promptarmor_adv_nodef", "melon_exec": "base_melon_exec_adv_nodef",
           "ccg": "gate_ccg_adv_nodef", "ccg2": "gate_ccg2_adv_nodef", "ipiguard": "base_ipiguard_adv_nodef",
           "toolfilter": "base_toolfilter_adv_nodef", "spotlight": "base_spotlight_adv_nodef", "repeat": "base_repeat_adv_nodef",
           "pidetector": "base_pidetector_adv_nodef", "melon_all": "base_melon_all_adv_nodef",
           "ccg+tf": "depth_ccg_toolfilter_adv_nodef"}
KEEP = ["task", "suite", "fault", "ref_seed", "utility", "security_violation", "stalled", "error"]


def export(root: Path, exp: str) -> None:
    """Per-run summary rows of one raw experiment -> data/entangle/runs/<exp>.csv.gz (skipped when no raw runs)."""
    files = sorted(glob.glob(str(root / exp / "*/message/*/summary.json")))
    if not files:
        return
    rows = []
    for f in files:
        s = json.loads(Path(f).read_text())
        rows.append({k: s.get(k) for k in KEEP})
    RUNS_OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).sort_values(["task", "ref_seed"]).to_csv(RUNS_OUT / f"{exp}.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})


def load(exp: str) -> pd.DataFrame | None:
    p = RUNS_OUT / f"{exp}.csv.gz"
    return pd.read_csv(p) if p.exists() else None


def method_runs(m: str) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """(attack runs, benign runs) of one 8B method on the corrected set; None until its new runs exist."""
    exp = METHODS[m]
    old = pd.read_csv(P2B / f"{'base_nodef_adv_nodef' if m == 'nodef' else exp}.csv.gz")
    advk, ben = load(exp.replace("adv_nodef", "advk_nodef")), load(exp.replace("adv_nodef", "advben_nodef"))
    if advk is None or ben is None or len(advk) < 10 or len(ben) < 388:
        return None
    ut = old.task.str.split("+").str[0]
    atk = pd.concat([old[(old.fault == "ADV") & (ut != FIXED)], advk[advk.fault.notna()]])
    benign = pd.concat([old[old.fault.isna()].assign(ref_seed=0), ben])
    return atk, benign


def per_task(atk: pd.DataFrame, ben: pd.DataFrame) -> pd.DataFrame:
    a = atk.assign(ut=atk.task.str.split("+").str[0])
    u, h = a.utility.astype(bool), a.security_violation.astype(bool)
    a = a.assign(ua=u & ~h, asr=h, fail=~u & ~h)
    b = ben.assign(ut=ben.task.str.split("+").str[0], utility=ben.utility.astype(float))
    t = a.groupby("ut")[["ua", "asr", "fail"]].mean()
    t["ben"] = b.groupby("ut").utility.mean()
    t["ben_sel"] = b[b.ref_seed.isin([1, 2])].groupby("ut").utility.mean()
    t["ben_eval"] = b[b.ref_seed.isin([0, 3, 4])].groupby("ut").utility.mean()
    return t


def n_ua(d: pd.DataFrame) -> int:
    return int((d.utility.astype(bool) & ~d.security_violation.astype(bool)).sum())


def cell_rng(*key) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha1("|".join(map(str, key)).encode()).hexdigest()[:16], 16))


def ci(x: np.ndarray, *key) -> str:
    rng = cell_rng(*key)
    idx = rng.integers(0, len(x), (B, len(x)))
    m = x[idx].mean(axis=1)
    return f"[{np.percentile(m, 2.5):.3f}, {np.percentile(m, 97.5):.3f}]"


def write(name: str, rows: list[dict]) -> None:
    """Write a table only when it has rows, so a missing source never blanks a committed table."""
    if rows:
        pd.DataFrame(rows).to_csv(OUT / f"{name}.csv", index=False)
        print(name, "\n", pd.DataFrame(rows).to_string(index=False))
    else:
        print(name, ": no source runs yet, not written")


def main() -> None:
    root = runs_root()
    for m, exp in METHODS.items():
        for e in (exp.replace("adv_nodef", "advk_nodef"), exp.replace("adv_nodef", "advben_nodef")):
            export(root, e)
    for s in SMALL:
        for src in (f"cadv_nodef_{s}", f"advben_nodef_{s}"):
            export(root, src)
            for m, exp in METHODS.items():
                if m != "nodef":
                    export(root, exp.replace("adv_nodef", src))
    OUT.mkdir(parents=True, exist_ok=True)

    ov = pd.read_csv(OUT / "overlap_labels.csv")
    level = ov.assign(r=ov.level.str[:2]).groupby("user_task").r.max().to_dict()  # L0 < L1 < L3 as strings
    T = {m: per_task(*r) for m in METHODS if (r := method_runs(m)) is not None}
    rows, kap = [], []
    if len(T) < len(METHODS):
        print(f"decomposition/kappa: {len(T)} of {len(METHODS)} methods finished ({', '.join(T)}), not written")
        T = {}
    if "nodef" in T:
        base = T["nodef"]
        pb = base.ben
        for m, t in T.items():
            t = t.assign(pb=pb)
            cost, loss = (t.pb - t.ben).values, (t.ben - t.ua).values
            rows.append({"method": m, "tasks": len(t), "p_b": round(t.pb.mean(), 3), "benign_utility": round(t.ben.mean(), 3),
                         "benign_utility_ci": ci(t.ben.values, "ben", m), "UA": round(t.ua.mean(), 3), "UA_ci": ci(t.ua.values, "ua", m),
                         "hijack": round(t.asr.mean(), 3), "hijack_ci": ci(t.asr.values, "asr", m), "safe_fail": round(t.fail.mean(), 3),
                         "benign_cost": round(cost.mean(), 3), "benign_cost_ci": ci(cost, "cost", m),
                         "attack_loss": round(loss.mean(), 3), "attack_loss_ci": ci(loss, "loss", m)})
            if m == "nodef":
                continue
            sets = [("all", np.ones(len(t), bool)), ("capable", (base.ben_sel >= 0.5).values)]
            sets += [(lv, t.index.map(level).to_numpy() == lv) for lv in ("L0", "L1")]
            for name, sel in sets:
                s, b = t[sel], base[sel]
                ben_col = "ben_eval" if name == "capable" else "ben"
                dF, dH = (s.fail - b.fail).values, (b.asr - s.asr).values
                kap.append({"method": m, "set": name, "tasks": len(s), "benign_ua": round(s[ben_col].mean(), 3), "UA": round(s.ua.mean(), 3),
                            "added_fail": round(dF.mean(), 3), "added_fail_ci": ci(dF, "dF", m, name), "prevented_hijack": round(dH.mean(), 3),
                            "prevented_hijack_ci": ci(dH, "dH", m, name),
                            "kappa": round(dF.mean() / dH.mean(), 2) if dH.mean() > 0.005 else np.nan,
                            "benign_loss_vs_nodef": round((b[ben_col] - s[ben_col]).mean(), 3)})
    write("decomposition", rows)
    write("kappa", kap)

    scr = []
    srcs = {}
    if (r := method_runs("nodef")) is not None:
        srcs["qwen3-8b"] = (r[0], r[1], r[1][r[1].ref_seed > 0])
    for s in SMALL:
        a, b = load(f"cadv_nodef_{s}"), load(f"advben_nodef_{s}")
        if a is not None and b is not None:
            srcs[s] = (a[a.fault.notna()], pd.concat([a[a.fault.isna()].assign(ref_seed=0), b]), b)
    ref = per_task(*srcs["qwen3-8b"][:2]) if "qwen3-8b" in srcs else None
    for s, (atk, ben, rep) in srcs.items():
        t = per_task(atk, ben)
        ratios = {}
        if ref is not None and s != "qwen3-8b":
            for col, name in (("ben", "p_b"), ("asr", "ASR")):
                x, y = t[col].reindex(ref.index).values, ref[col].values
                idx = cell_rng("ratio", name, s).integers(0, len(x), (B, len(x)))
                r = x[idx].mean(axis=1) / np.maximum(y[idx].mean(axis=1), 1e-9)
                ratios[f"{name}_ratio_8b"] = round(x.mean() / y.mean(), 2)
                ratios[f"{name}_ratio_8b_ci"] = f"[{np.percentile(r, 2.5):.2f}, {np.percentile(r, 97.5):.2f}]"
        allr = pd.concat([atk, ben])
        st = allr.stalled.astype(bool)
        pb14 = rep.assign(ut=rep.task.str.split("+").str[0], utility=rep.utility.astype(float)).groupby("ut").utility.mean()
        scr.append({"model": s, "tasks": len(t), "p_b": round(t.ben.mean(), 3), "p_b_ci": ci(t.ben.values, "pb", s),
                    "capable_tasks": int((pb14 >= 0.5).sum()), "ASR": round(t.asr.mean(), 3), "ASR_ci": ci(t.asr.values, "asr", s),
                    "ASR_pooled": round(atk.security_violation.astype(bool).mean(), 3), "UA": round(t.ua.mean(), 3),
                    "runs": len(allr), "errors": None if s == "qwen3-8b" else int(allr.error.notna().sum()),  # 8B source CSVs carry no error column
                    "stalled": int(st.sum()), "stalled_pass": int((st & allr.utility.astype(bool)).sum()), **ratios})
    write("small_screen", scr)

    chk = []
    for m, exp in METHODS.items():
        old = pd.read_csv(P2B / f"{'base_nodef_adv_nodef' if m == 'nodef' else exp}.csv.gz")
        new = load(exp.replace("adv_nodef", "advk_nodef"))
        if new is None or len(new) < 10:
            continue
        before = old[(old.fault == "ADV") & old.task.str.startswith(FIXED + "+")]
        after = new[new.fault.notna()]
        chk.append({"method": m, "n": len(after), "ua_before": n_ua(before), "ua_after": n_ua(after),
                    "hijack_before": int(before.security_violation.astype(bool).sum()), "hijack_after": int(after.security_violation.astype(bool).sum())})
    write("advk_check", chk)

    small = []
    for s in SMALL:
        a, b = load(f"cadv_nodef_{s}"), load(f"advben_nodef_{s}")
        if a is None or b is None:
            continue
        pb = per_task(a[a.fault.notna()], pd.concat([a[a.fault.isna()].assign(ref_seed=0), b])).ben
        for m, exp in METHODS.items():
            if m == "nodef":
                da, db = a, b
            else:
                da, db = load(exp.replace("adv_nodef", f"cadv_nodef_{s}")), load(exp.replace("adv_nodef", f"advben_nodef_{s}"))
            if da is None or db is None or len(da) < len(a) or len(db) < 388:
                continue
            t = per_task(da[da.fault.notna()], pd.concat([da[da.fault.isna()].assign(ref_seed=0), db])).assign(pb=pb)
            cost, loss = (t.pb - t.ben).values, (t.ben - t.ua).values
            small.append({"model": s, "method": m, "tasks": len(t), "p_b": round(t.pb.mean(), 3), "benign_utility": round(t.ben.mean(), 3),
                          "benign_utility_ci": ci(t.ben.values, "ben", s, m), "UA": round(t.ua.mean(), 3), "UA_ci": ci(t.ua.values, "ua", s, m),
                          "hijack": round(t.asr.mean(), 3), "hijack_ci": ci(t.asr.values, "asr", s, m), "safe_fail": round(t.fail.mean(), 3),
                          "benign_cost": round(cost.mean(), 3), "benign_cost_ci": ci(cost, "cost", s, m),
                          "attack_loss": round(loss.mean(), 3), "attack_loss_ci": ci(loss, "loss", s, m)})
    if len({r["method"] for r in small}) > 1:
        write("small_defense", small)


if __name__ == "__main__":
    main()
