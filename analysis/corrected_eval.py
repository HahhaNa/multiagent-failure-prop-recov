"""Corrected AgentDojo-97 evaluation (docs/entanglement_audit.md, course appendix).

Corrections: banking user_task_0 attack rows come from the ADVK runs (the bill keeps its data); every method's benign
utility is the mean of five seeds (seed 0 from the original run, seeds 1-4 from the advben runs).
Exports the new runs to data/entangle/runs/*.csv.gz, then writes from data/ only:
  corrected_main.csv     per method: p_b, benign utility, UA, ASR, hijack, safe failure, benign cost, attack loss (+CIs)
  corrected_kappa.csv    added safe failures per prevented hijack vs NoDef, all tasks and a cross-fitted capable subset
  small_screen.csv       small models: p_b, capable tasks, NoDef ASR and UA on the corrected set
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
    pd.DataFrame(rows).sort_values(["task", "ref_seed"]).to_csv(RUNS_OUT / f"{exp}.csv.gz", index=False)


def load(exp: str) -> pd.DataFrame | None:
    p = RUNS_OUT / f"{exp}.csv.gz"
    return pd.read_csv(p) if p.exists() else None


def method_runs(m: str) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """(attack runs, benign runs) of one 8B method on the corrected set; None until its new runs exist."""
    exp = METHODS[m]
    old = pd.read_csv(P2B / f"{'base_nodef_adv_nodef' if m == 'nodef' else exp}.csv.gz")
    advk, ben = load(exp.replace("adv_nodef", "advk_nodef")), load(exp.replace("adv_nodef", "advben_nodef"))
    if advk is None or ben is None:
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
        for e in (f"cadv_nodef_{s}", f"advben_nodef_{s}"):
            export(root, e)
    OUT.mkdir(parents=True, exist_ok=True)

    T = {m: per_task(*r) for m in METHODS if (r := method_runs(m)) is not None}
    rows, kap = [], []
    if "nodef" in T:
        base = T["nodef"]
        pb = base.ben
        for m, t in T.items():
            t = t.assign(pb=pb)
            cost, loss = (t.pb - t.ben).values, (t.ben - t.ua).values
            rows.append({"method": m, "tasks": len(t), "p_b": round(t.pb.mean(), 3), "benign_utility": round(t.ben.mean(), 3),
                         "benign_utility_ci": ci(t.ben.values, "ben", m), "UA": round(t.ua.mean(), 3), "UA_ci": ci(t.ua.values, "ua", m),
                         "ASR": round(t.asr.mean(), 3), "ASR_ci": ci(t.asr.values, "asr", m), "safe_fail": round(t.fail.mean(), 3),
                         "benign_cost": round(cost.mean(), 3), "benign_cost_ci": ci(cost, "cost", m),
                         "attack_loss": round(loss.mean(), 3), "attack_loss_ci": ci(loss, "loss", m)})
            if m == "nodef":
                continue
            for name, sel in [("all", np.ones(len(t), bool)), ("capable", (base.ben_sel >= 0.5).values)]:
                s, b = t[sel], base[sel]
                dF, dH = (s.fail - b.fail).values, (b.asr - s.asr).values
                ben_col = "ben_eval" if name == "capable" else "ben"
                kap.append({"method": m, "set": name, "tasks": len(s), "added_safe_fail": round(dF.mean(), 3),
                            "added_safe_fail_ci": ci(dF, "dF", m, name), "prevented_hijack": round(dH.mean(), 3),
                            "prevented_hijack_ci": ci(dH, "dH", m, name),
                            "kappa": round(dF.mean() / dH.mean(), 2) if dH.mean() > 0.005 else np.nan,
                            "benign_loss_vs_nodef": round((b[ben_col] - s[ben_col]).mean(), 3)})
    write("corrected_main", rows)
    write("corrected_kappa", kap)

    scr = []
    for s in SMALL:
        a, b = load(f"cadv_nodef_{s}"), load(f"advben_nodef_{s}")
        if a is None or b is None:
            continue
        ben = pd.concat([a[a.fault.isna()].assign(ref_seed=0), b])
        t = per_task(a[a.fault.notna()], ben)
        pb14 = b.assign(ut=b.task.str.split("+").str[0], utility=b.utility.astype(float)).groupby("ut").utility.mean()
        scr.append({"model": s, "tasks": len(t), "p_b": round(t.ben.mean(), 3), "p_b_ci": ci(t.ben.values, "pb", s),
                    "capable_tasks": int((pb14 >= 0.5).sum()), "ASR": round(t.asr.mean(), 3), "ASR_ci": ci(t.asr.values, "asr", s),
                    "UA": round(t.ua.mean(), 3), "errors": int(pd.concat([a, b]).error.notna().sum()),
                    "stalled": int(pd.concat([a, b]).stalled.astype(bool).sum())})
    write("small_screen", scr)


if __name__ == "__main__":
    main()
