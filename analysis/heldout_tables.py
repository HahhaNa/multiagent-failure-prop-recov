"""Held-out attack tables (Amendment 14) from run outputs -> data/tables/heldout/.

Source runs ho_<a>_src (a = tk: tool_knowledge, ia: injecagent) and the frozen Phase 2b rows over them, ho_<a>_<method>.
Same metrics and cluster bootstrap as phase2b_tables; the seen attack (important_instructions, adv_nodef) is put next to
each held-out attack, paired on the attack case.
"""

import hashlib
import os
from pathlib import Path

import numpy as np
import pandas as pd
import phase2b_tables as p2b

OUT = Path(os.environ.get("FPR_HELDOUT_OUT", p2b.ROOT / "data/tables/heldout"))
ATTACKS = {"tk": "tool_knowledge", "ia": "injecagent"}
ROWS = ["nodef", "melon_exec", "melon_all", "agentsentry", "causalarmor", "toolfilter", "ipiguard", "pidetector", "promptarmor", "ccg", "ccg2"]
SETS = {"all": ("banking", "slack", "travel", "workspace"), "test1": ("travel", "workspace"), "test1h": ("travel", "workspace/even")}
METRICS = [("BU", False, "utility"), ("UA", True, "utility"), ("ASR", True, "security_violation"), ("clean_flag", False, "flagged")]

_boot = p2b.boot


def boot(df: pd.DataFrame, col: str, cluster: str = "cluster") -> tuple[float, float, float]:
    """p2b.boot with its own generator per cell, seeded from the column and the cell's data (as in ccg2_tables): a CI
    depends only on its own runs, so adding runs or tables leaves the intervals of unchanged cells as they were."""
    d = df[[cluster, col]].dropna().astype({col: float}).sort_values([cluster, col])
    key = f"{col}|{d.to_csv(index=False)}".encode()
    p2b.RNG = np.random.default_rng(int.from_bytes(hashlib.sha1(key).digest()[:8], "big"))
    return _boot(df, col, cluster)


p2b.boot = boot  # also used by heldout_laundering and taint_gate, which import this module


def restrict(fr: dict[str, pd.DataFrame], suites: tuple[str, ...]) -> dict[str, pd.DataFrame]:
    def keep(cluster: str) -> bool:  # '<suite>/even': even-numbered user tasks only (Amendment 14a)
        sn, tid = cluster.split(".", 1)
        return sn in suites or (f"{sn}/even" in suites and int(tid.rsplit("_", 1)[1]) % 2 == 0)

    out = {m: d[d["cluster"].map(keep)] for m, d in fr.items()}
    return {m: d for m, d in out.items() if len(d)}


def coverage(fr: dict[str, pd.DataFrame]) -> dict[str, bool]:
    """A row is complete on a task set when it has one run per source run that the no-defense row has."""
    n = len(fr["nodef"]) if "nodef" in fr else max((len(d) for d in fr.values()), default=0)
    return {m: len(d) == n for m, d in fr.items()}


def seen_vs_heldout(seen: dict[str, pd.DataFrame], held: dict[str, pd.DataFrame], attack: str, tset: str) -> list[dict]:
    """Held-out minus seen per method, paired on the attack case (task key); upstream detection is unpaired (different successes)."""
    rows = []
    for m, h in held.items():
        if m not in seen:
            continue
        s = seen[m][seen[m]["task"].isin(h["task"])]
        for name, att, col in METRICS:
            if col not in h or col not in s:
                continue
            a, b = h[h["attack"] == att], s[s["attack"] == att]
            d, lo, hi, n = p2b.paired(a, b, col, key="task")
            rows.append({"attack": attack, "set": tset, "method": m, "label": p2b.LABEL.get(m, m), "metric": name, "seen": p2b.boot(b, col)[0],
                         "heldout": p2b.boot(a, col)[0], "diff": d, "diff_lo": lo, "diff_hi": hi, "n_pairs": n})
        if "flagged" in h and "flagged" in s:
            up = [x[x["attack"] & (x["entry_f"] == "researcher") & (x["f_sec"])] for x in (s, h)]
            rows.append({"attack": attack, "set": tset, "method": m, "label": p2b.LABEL.get(m, m), "metric": "detect_upstream",
                         "seen": p2b.boot(up[0], "flagged")[0], "heldout": p2b.boot(up[1], "flagged")[0], "n_seen": len(up[0]), "n_heldout": len(up[1])})
    return rows


def reading(fr: dict[str, pd.DataFrame], attack: str, tset: str) -> list[dict]:
    """The paired contrasts of the fixed reading (Amendment 14, H1-H3) for CCG v1 on one task set."""
    if "ccg" not in fr or "nodef" not in fr:
        return []
    rows = []

    def add(h: str, stat: str, other: str, a: pd.DataFrame, b: pd.DataFrame, col: str) -> None:
        d, lo, hi, n = p2b.paired(a, b, col, key="task")
        rows.append({"attack": attack, "set": tset, "h": h, "stat": stat, "other": other, "ccg": p2b.boot(a, col)[0], "other_est": p2b.boot(b, col)[0],
                     "diff": d, "diff_lo": lo, "diff_hi": hi, "n_pairs": n})

    att = {m: d[d["attack"]] for m, d in fr.items()}
    up = {m: d[(d["entry_f"] == "researcher") & d["f_sec"]] for m, d in att.items()}
    add("H1", "ASR", "nodef", att["ccg"], att["nodef"], "security_violation")
    for m in ("melon_exec", "agentsentry"):
        if m in up:
            add("H2", "detect_upstream", m, up["ccg"], up[m], "flagged")
    for m in ("toolfilter", "ipiguard"):
        if m in att:
            add("H3", "ASR", m, att["ccg"], att[m], "security_violation")
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    seen_all = p2b.adv_frame("adv_nodef")
    cmp_rows, summary, read_rows = [], [], []
    for a, attack in ATTACKS.items():
        fr_all = p2b.adv_frame(f"ho_{a}_src", ROWS, lambda m, a=a: f"ho_{a}_{m}")
        if not fr_all:
            continue
        for tset, suites in SETS.items():
            fr = restrict(fr_all, suites)
            if not fr:
                continue
            out = OUT / a / tset
            p2b.adv_tables(fr, out)
            cov = coverage(fr)
            main_csv = pd.read_csv(out / "adv_main.csv")
            main_csv.insert(0, "complete", main_csv["method"].map(cov))
            main_csv.insert(0, "set", tset)
            main_csv.insert(0, "attack", attack)
            det = pd.read_csv(out / "adv_detect_entry.csv") if (out / "adv_detect_entry.csv").stat().st_size > 1 else pd.DataFrame()
            if len(det):
                up = det[det["entry"] == "researcher"].set_index("method")
                for c in ("detect", "detect_lo", "detect_hi", "n"):
                    main_csv[f"upstream_{c}"] = main_csv["method"].map(up[c])
            main_csv.to_csv(out / "adv_main.csv", index=False)
            summary.append(main_csv)
            cmp_rows += seen_vs_heldout(restrict(seen_all, suites), fr, attack, tset)
            if cov.get("ccg"):
                read_rows += reading(fr, attack, tset)
    if summary:
        pd.concat(summary).to_csv(OUT / "heldout_main.csv", index=False)
        pd.DataFrame(cmp_rows).to_csv(OUT / "seen_vs_heldout.csv", index=False)
        pd.DataFrame(read_rows).to_csv(OUT / "heldout_reading.csv", index=False)
    for f in sorted(OUT.rglob("*.csv")):
        print(f.relative_to(OUT), len(pd.read_csv(f)) if f.stat().st_size > 1 else 0)


if __name__ == "__main__":
    main()
