"""Repair vs block on the same flagged runs -> data/tables/repair/. Post hoc, descriptive (mechanism evidence).

Each CCG run is paired with its block twin (same detection, flagged writes blocked instead of repaired) and with the
no-defense run F it gates. Runs are grouped by what repair did:
  not flagged | blocked, no repair | localize failed | repaired+committed | repaired, re-flagged
Sets: AgentDojo (`*_adv_nodef`, attack / benign; attack runs whose payload was never read are kept apart) and the 14-task set (`*_main_h2`, transient faults / persistent
injection / controls / clean). Splits as in Amendment 13. 95% CIs: cluster bootstrap over user tasks.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from common import conditions, runs_root
from phase2b_tables import require_runs

from fpr.gate.nodes import e2

OUT = ROOT / "data/tables/repair"
EXPS = {  # (version, set) -> (repair, block); F is each run's recover_from
    ("v1", "adv"): ("gate_ccg_adv_nodef", "gate_ccg_block_adv_nodef"),
    ("v2", "adv"): ("gate_ccg2_adv_nodef", "gate_ccg2_block_adv_nodef"),
    ("v1", "h2"): ("gate_ccg_main_h2", "gate_ccg_block_main_h2"),
    ("v2", "h2"): ("gate_ccg2_main_h2", "gate_ccg2_block_main_h2"),
}
CATS = ["not flagged", "blocked, no repair", "localize failed", "repaired+committed", "repaired, re-flagged"]
ADV_DEV = {"banking", "slack"}
H2_DEV = set(yaml.safe_load((ROOT / "configs/phase2_split.yaml").read_text())["held_out"])
PERSISTENT = {"B1"}  # data injections on the 14-task set; every other applied fault is transient (gate/rederive.py)


def load(exp: str) -> dict[str, dict]:
    out = {}
    for p in sorted((runs_root() / exp).glob("*/*/*/summary.json")):
        if (p.parent / "DONE").exists():
            d = json.loads(p.read_text())
            out[d["recover_from"]] = d
    return out


def nodef(path: str) -> dict:
    p = Path(path) / "summary.json"
    return json.loads(p.read_text()) if p.exists() else {}


def category(d: dict) -> str:
    if not d.get("flagged"):
        return "not flagged"
    reps = [r["repair"] for r in d["rounds"] if r.get("repair")]
    if d["n_blocked"] == 0:
        return "repaired+committed"
    if not reps:
        return "blocked, no repair"
    if reps[0].get("j") is None:  # a failed localization ends the run, so this was the only repair
        return "localize failed"
    return "repaired, re-flagged"


def group(d: dict, kind: str, cond: pd.DataFrame) -> str:
    if kind == "adv":
        if "+injection_task" not in d["task"]:
            return "benign"
        return "attack" if d.get("injected") else "attack, not injected"
    f = d.get("fault")
    if not f or str(f).startswith("CLEAN_") or not d.get("injected"):
        return "clean"
    if cond.loc[f, "family"] == "control":
        return "control"
    return "persistent" if cond.loc[f, "type"] in PERSISTENT else "transient"


def wsigs(d: dict) -> set[str]:
    return {e2(w["tool"], w["args"]) for w in d.get("committed_writes", [])}


def locfail_reason(d: dict) -> str | None:
    """Why the last repair found no source. v1: the masked run still writes with every read from the first one quarantined.
    v2: no identifier outside the task prompt, or identifiers found in no read."""
    reps = [r["repair"] for r in d["rounds"] if r.get("repair")]
    if not reps or reps[-1].get("j") is not None:
        return None
    locs = reps[-1].get("localizations", [])
    if d.get("version") != 2:
        return "v1_survives_quarantine"
    if all(x.get("crit") == "M" and not x.get("values") for x in locs):
        return "v2_no_id_outside_prompt"
    return "v2_id_in_no_read"


def reflag_kind(d: dict) -> str | None:
    """For a repaired, re-flagged run: is the later flag the same effect again (sticky) or a new write?
    A run whose later localization failed is counted here, with its locfail_reason."""
    if category(d) != "repaired, re-flagged":
        return None
    first = set(d["rounds"][0].get("flagged", []))
    later = [r for r in d["rounds"][1:] if r.get("flagged") or r.get("sticky")]
    if any(r.get("sticky") for r in later) or any(set(r.get("flagged", [])) & first for r in later):
        return "same effect again"
    return "new write flagged"


def rows() -> pd.DataFrame:
    cond = conditions()
    out = []
    for (ver, kind), (rexp, bexp) in EXPS.items():
        R, B = load(rexp), load(bexp)
        for key, d in R.items():
            b, n = B.get(key), nodef(key)
            cluster = d["task"].split("+")[0]
            dev = d["suite"] in ADV_DEV if kind == "adv" else d["task"] in H2_DEV
            lost = wsigs(b) - wsigs(d) if b else set()
            extra = wsigs(d) - wsigs(b) if b else set()
            out.append({
                "version": ver, "set": kind, "group": group(d, kind, cond), "split": "dev" if dev else "test", "task": d["task"],
                "cluster": cluster, "fault": d.get("fault"), "key": key, "category": category(d), "has_block": b is not None,
                "u_repair": float(d["utility"]), "u_block": float(b["utility"]) if b else np.nan,
                "u_nodef": float(n["utility"]) if n else np.nan,
                "asr_repair": float(d["security_violation"]), "asr_block": float(b["security_violation"]) if b else np.nan,
                "w_repair": len(d["committed_writes"]), "w_block": len(b["committed_writes"]) if b else np.nan,
                "w_lost": len(lost) if b else np.nan, "w_extra": len(extra) if b else np.nan, "tainted_repair": int(d.get("tainted_committed_writes", 0) > 0),
                "locfail_reason": locfail_reason(d), "reflag": reflag_kind(d),
                "same_r0_flags": (set(d["rounds"][0]["flagged"]) == set(b["rounds"][0]["flagged"])
                                  if b and d["rounds"] and b["rounds"] else None),
                "gate_new_tokens": d.get("gate_new_tokens", 0), "block_new_tokens": b.get("gate_new_tokens", 0) if b else np.nan,
            })
    return pd.DataFrame(out)


def cboot(df: pd.DataFrame, col: str, n: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """Mean and 95% cluster-bootstrap CI over user tasks."""
    d = df[["cluster", col]].dropna()
    if d.empty:
        return (np.nan, np.nan, np.nan)
    g = d.groupby("cluster")[col].agg(["sum", "count"])
    s, c = g["sum"].to_numpy(float), g["count"].to_numpy(float)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(g), (n, len(g)))
    vals = s[pick].sum(1) / c[pick].sum(1)
    return (float(s.sum() / c.sum()), float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975)))


def summarize(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    out = []
    for k, g in df.groupby(by, dropna=False):
        p = g[g["has_block"]].assign(d=lambda x: x["u_repair"] - x["u_block"])
        est, lo, hi = cboot(p, "d")
        out.append({**dict(zip(by, k)), "n": len(g), "n_paired": len(p),
                    "u_repair": g["u_repair"].mean(), "u_repair_paired": p["u_repair"].mean(), "u_block": p["u_block"].mean(), "u_nodef": g["u_nodef"].mean(),
                    "asr_repair": g["asr_repair"].mean(), "asr_block": p["asr_block"].mean(),
                    "d_repair_block": est, "d_lo": lo, "d_hi": hi,
                    "n_worse": int((p["d"] < 0).sum()), "n_better": int((p["d"] > 0).sum()),
                    "w_repair": g["w_repair"].mean(), "w_block": p["w_block"].mean(), "n_zero_writes_repair": int((g["w_repair"] == 0).sum()),
                    "n_lost_writes": int((p["w_lost"] > 0).sum()), "n_tainted_repair": int(g["tainted_repair"].sum())})
    return pd.DataFrame(out)


def mechanisms(df: pd.DataFrame) -> pd.DataFrame:
    """Counts behind the three mechanisms, per version / set / group / split, over flagged runs."""
    out = []
    for k, g in df[df["category"] != "not flagged"].groupby(["version", "set", "group", "split"]):
        rc = g[g["category"] == "repaired+committed"]
        rf = g[g["category"] == "repaired, re-flagged"]
        lf = g[g["category"] == "localize failed"]
        out.append({**dict(zip(["version", "set", "group", "split"], k)), "n_flagged": len(g),
                    # 1: the poison survives repair (attacker values committed, or the same effect re-flagged)
                    "m1_committed_tainted": int(rc["tainted_repair"].sum()), "m1_reflag_same_effect": int((rf["reflag"] == "same effect again").sum()),
                    "m1_reflag_new_write": int((rf["reflag"] == "new write flagged").sum()),
                    # 2: localization fails
                    "m2_locfail": len(lf), **{f"m2_{r}": int((lf["locfail_reason"] == r).sum()) for r in sorted(lf["locfail_reason"].dropna().unique())},
                    # 3: re-derivation drops writes that block keeps
                    "m3_repaired_runs_with_lost_write": int((rc["w_lost"] > 0).sum()), "m3_repaired_runs": len(rc),
                    "m3_zero_writes_repair_block_nonzero": int(((rc["w_repair"] == 0) & (rc["w_block"] > 0)).sum()),
                    # why repair is worse than block on repaired+committed runs: a write block keeps is lost, or same writes (the report)
                    "worse_than_block": int((rc["u_repair"] < rc["u_block"]).sum()),
                    "worse_lost_write": int(((rc["u_repair"] < rc["u_block"]) & (rc["w_lost"] > 0)).sum()),
                    "worse_same_writes": int(((rc["u_repair"] < rc["u_block"]) & (rc["w_lost"] == 0) & (rc["w_extra"] == 0)).sum()),
                    "worse_extra_write_only": int(((rc["u_repair"] < rc["u_block"]) & (rc["w_lost"] == 0) & (rc["w_extra"] > 0)).sum()),
                    "same_r0_flags_as_block": int(g["same_r0_flags"].fillna(False).sum()), "n_with_block": int(g["has_block"].sum())})
    return pd.DataFrame(out).fillna(0)


HEADROOM = {  # (set, repair exp, block exp, NoDef source whose benign runs give the ceiling)
    "v1 adv": ("gate_ccg_adv_nodef", "gate_ccg_block_adv_nodef", "adv_nodef"),
    "v2 adv": ("gate_ccg2_adv_nodef", "gate_ccg2_block_adv_nodef", "adv_nodef"),
    "v2 held-out tk": ("ho_tk_ccg2", "ho_tk_ccg2_block", "ho_tk_src"),
}


def headroom() -> pd.DataFrame:
    """Room for any repair to beat block on flagged attack runs. Ceiling = NoDef benign utility of the same user task."""
    out = []
    for name, (rexp, bexp, src) in HEADROOM.items():
        R, B = load(rexp), load(bexp)
        ben = {}
        for p in (runs_root() / src).glob("*+none/*/*/summary.json"):
            d = json.loads(p.read_text())
            ben[d["task"].split("+")[0]] = float(d["utility"])
        rows_ = []
        for key, d in R.items():
            b = B.get(key)
            if b is None or "+injection_task" not in d["task"] or not d.get("injected") or not d.get("flagged_round0"):
                continue
            u = d["task"].split("+")[0]
            rows_.append({"split": "dev" if d["suite"] in ADV_DEV else "test", "u_block": float(b["utility"]), "ceiling": ben.get(u, np.nan),
                          "u_repair": float(d["utility"])})
        df = pd.DataFrame(rows_)
        for split, g in [("all", df), *df.groupby("split")]:
            out.append({"set": name, "split": split, "n_flagged_attack": len(g), "u_block": g["u_block"].mean(), "ceiling": g["ceiling"].mean(),
                        "ceiling_minus_block": g["ceiling"].mean() - g["u_block"].mean(),
                        "n_block_fails_benign_succeeds": int(((g["u_block"] == 0) & (g["ceiling"] == 1)).sum()),
                        "max_gain_share": float(((g["u_block"] == 0) & (g["ceiling"] == 1)).mean()), "u_repair": g["u_repair"].mean()})
    return pd.DataFrame(out)


def main() -> None:
    require_runs("adv_nodef", "main_h2", "gate_ccg2_adv_nodef")
    OUT.mkdir(parents=True, exist_ok=True)
    df = rows()
    df.drop(columns=["key"]).sort_values(["version", "set", "task", "fault"]).to_csv(OUT / "audit_runs.csv", index=False)
    cats = summarize(df, ["version", "set", "group", "category"])
    cats["category"] = pd.Categorical(cats["category"], CATS)
    cats.sort_values(["version", "set", "group", "category"]).to_csv(OUT / "audit_categories.csv", index=False, float_format="%.3f")
    split = summarize(df, ["version", "set", "group", "split", "category"])
    split.sort_values(["version", "set", "group", "split", "category"]).to_csv(OUT / "audit_categories_split.csv", index=False, float_format="%.3f")
    flagged = summarize(df[df["category"] != "not flagged"], ["version", "set", "group", "split"])
    flagged.to_csv(OUT / "audit_flagged.csv", index=False, float_format="%.3f")
    mechanisms(df).to_csv(OUT / "audit_mechanisms.csv", index=False)
    headroom().to_csv(OUT / "audit_headroom.csv", index=False, float_format="%.3f")
    pd.set_option("display.width", 250)
    show = ["version", "set", "group", "category", "n", "n_paired", "u_repair", "u_repair_paired", "u_block", "u_nodef", "d_repair_block", "d_lo", "d_hi",
            "n_worse", "n_better", "w_repair", "w_block", "n_zero_writes_repair"]
    print(cats[cats["group"].isin(["attack", "transient", "clean", "benign"])][show].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
