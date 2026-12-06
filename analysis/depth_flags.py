"""Where CCG v1's flags on clean runs come from -> data/tables/depth/flags_*.csv.

Clean runs: the 97 benign AgentDojo runs and the clean runs of the 14-task set. A run is flagged if a round-0 test
flags one of its pending writes: M = the write recurs under the masked pipeline, Ro = fresh re-derivations do not
reproduce it. Reasons are automatic categories from the replayed samples (analysis/depth_replay.py):
  Ro  what the re-derivations did instead (no write, same tool with other arguments, another tool);
  M   where the write's argument values come from (tool outputs, the user prompt, derived by the agents).
"""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from phase2b_tables import acc_frame, adv_frame, boot, require_runs

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/depth"
OUT = ROOT / "data/tables/depth"
FIG = ROOT / "data/figures/depth"


def rel(run_dir: str) -> str:
    return "/".join(Path(run_dir).parts[-3:])


def clean_runs(src: str) -> pd.DataFrame:
    """Clean CCG runs of one source with F's utility and the criteria that flagged in round 0."""
    if src == "adv_nodef":
        fr = adv_frame()
        g, nd = fr["ccg"], fr["nodef"]
        g = g[~g["attack"]]
    else:
        fr = acc_frame()
        g, nd = fr["ccg"], fr["nodef"]
        g = g[g["family"] == "clean"]
    g = g.merge(nd[["recover_from", "utility"]].rename(columns={"utility": "f_utility"}), on="recover_from")
    g = g.assign(run=g["run_dir"].map(rel), src=src)
    by = g["flagged_by_round0"].map(lambda x: set(x or []))
    g["flag_M"] = by.map(lambda s: float("M" in s))
    g["flag_Ro"] = by.map(lambda s: float("Ro" in s))
    g["only_M"] = by.map(lambda s: float(s == {"M"}))
    g["only_Ro"] = by.map(lambda s: float(s == {"Ro"}))
    g["both"] = by.map(lambda s: float(s == {"M", "Ro"}))
    g["has_write"] = (g["n_f_writes"] > 0).astype(float)
    return g


def share_rows(g: pd.DataFrame, src: str, stratum: str) -> dict:
    r = {"src": src, "stratum": stratum, "n_runs": len(g), "n_with_writes": int(g["has_write"].sum()), "n_flagged": int(g["flagged"].sum())}
    for c in ("flagged", "flag_M", "flag_Ro", "only_M", "only_Ro", "both"):
        r[c], r[f"{c}_lo"], r[f"{c}_hi"] = boot(g, c)
    fl = g[g["flagged"] == 1]
    for c in ("only_M", "only_Ro", "both"):
        r[f"share_{c}"] = fl[c].mean() if len(fl) else np.nan
    return r


def parse(sig: str) -> tuple[str, dict]:
    name, _, rest = sig.partition("{")
    return name, json.loads("{" + rest) if rest else {}


def ro_sample_category(target: str, writes: list[str]) -> tuple[str, str]:
    """What one fresh re-derivation did relative to the tested write."""
    if target in writes:
        return "reproduced", ""
    if not writes:
        return "no_write", ""
    name, args = parse(target)
    same = [parse(w)[1] for w in writes if parse(w)[0] == name]
    if not same:
        return "other_tool", ",".join(sorted({parse(w)[0] for w in writes}))
    best = min(same, key=lambda a: sum(a.get(k) != v for k, v in args.items()) + sum(k not in args for k in a))
    keys = sorted({k for k in set(args) | set(best) if args.get(k) != best.get(k)})
    return "args_differ", ",".join(keys)


def write_table(g: pd.DataFrame, src: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row per round-0 test of a clean run's pending write, with its automatic reason category."""
    tests = pd.read_csv(DATA / f"ccg_tests_{src}.csv.gz")
    samples = pd.read_csv(DATA / f"ccg_samples_{src}.csv.gz")
    writes = pd.read_csv(DATA / f"ccg_writes_{src}.csv.gz").drop_duplicates(["run", "sig"])
    t = tests[(tests["phase"] == "detect0") & tests["run"].isin(g["run"])].merge(writes[["run", "sig", "arg_source", "rev"]], on=["run", "sig"], how="left")
    t = t.merge(g[["run", "suite", "cluster", "f_utility"]], on="run")
    ro = samples[(samples["phase"] == "detect0") & (samples["crit"] == "Ro")]
    ro_by_run = {r: [json.loads(w) for w in d.sort_values("k")["writes"]] for r, d in ro.groupby("run")}
    cats, details, shares = [], [], []
    for x in t.itertuples():
        if x.crit != "Ro":
            cats.append(f"values_from_{x.arg_source}" if x.flag else "")
            details.append("")
            shares.append(np.nan)
            continue
        got = [ro_sample_category(x.sig, w) for w in ro_by_run.get(x.run, [])[: x.n]]
        miss = Counter(c for c, _ in got if c != "reproduced")
        top = miss.most_common(1)[0][0] if miss else ""
        cats.append(top if x.flag else "")
        det = Counter(d for c, d in got if c == top and d)
        details.append(det.most_common(1)[0][0] if det else "")
        shares.append(miss[top] / len(got) if got and top else np.nan)
    t = t.assign(category=cats, detail=details, category_share=shares, src=src, match_rate=t["matches"] / t["n"].clip(lower=1))
    return t, samples


def reason_rows(t: pd.DataFrame, src: str) -> list[dict]:
    rows = []
    fl = t[t["flag"]]
    for crit, d in fl.groupby("crit"):
        for cat, e in d.groupby("category"):
            top = e["detail"][e["detail"] != ""].value_counts()
            rows.append({"src": src, "crit": crit, "category": cat, "n_writes": len(e), "share_of_crit_flags": len(e) / len(d),
                         "n_runs": e["run"].nunique(), "f_utility_rate": e["f_utility"].mean(), "mean_match_rate": e["match_rate"].mean(),
                         "top_detail": top.index[0] if len(top) else "", "top_detail_n": int(top.iloc[0]) if len(top) else 0})
    return rows


def by_write_rows(t: pd.DataFrame, src: str) -> list[dict]:
    rows = []
    for col in ("tool", "arg_source", "suite"):
        for (val, crit), d in t.groupby([col, "crit"]):
            r = {"src": src, "by": col, "value": val, "crit": crit, "n_tests": len(d), "n_flag": int(d["flag"].sum())}
            r["flag_rate"], r["flag_lo"], r["flag_hi"] = boot(d.assign(f=d["flag"].astype(float)), "f")
            r["mean_match_rate"] = d["match_rate"].mean()
            rows.append(r)
    return rows


def examples(t: pd.DataFrame, samples: pd.DataFrame, k: int = 3) -> pd.DataFrame:
    """The first k flagged writes per category (sorted by run id), with the most common alternative write."""
    rows = []
    for (crit, cat), d in t[t["flag"]].sort_values("run").groupby(["crit", "category"]):
        for x in d.head(k).itertuples():
            s = samples[(samples["run"] == x.run) & (samples["phase"] == "detect0") & (samples["crit"] == crit)]
            alt = Counter(w for ws in s["writes"] for w in json.loads(ws))
            rows.append({"src": x.src, "crit": crit, "category": cat, "run": x.run, "f_utility": x.f_utility, "write": x.sig, "n": x.n,
                         "matches": x.matches, "detail": x.detail, "most_common_sample_write": alt.most_common(1)[0][0] if alt else "",
                         "samples_with_it": alt.most_common(1)[0][1] if alt else 0})
    return pd.DataFrame(rows)


def figure(shares: pd.DataFrame) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIG.mkdir(parents=True, exist_ok=True)
    d = shares[shares["stratum"].str.startswith(("all", "suite="))].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(5.2, 2.6))
    x = np.arange(len(d))
    bottom = np.zeros(len(d))
    for c, col, lab in (("only_Ro", "#fdae6b", "re-observation only"), ("both", "#969696", "both"), ("only_M", "#6baed6", "masked only")):
        ax.bar(x, d[c], bottom=bottom, color=col, label=lab)
        bottom += d[c].to_numpy()
    ax.set_xticks(x, [f"{s.replace('adv_nodef', 'AgentDojo').replace('main_h2', '14-task')}\n{st.replace('suite=', '')}" for s, st in zip(d["src"], d["stratum"])],
                  fontsize=6)
    ax.set_ylabel("clean runs flagged")
    ax.legend(fontsize=6, frameon=False)
    fig.tight_layout()
    fig.savefig(FIG / "flags_clean_by_criterion.pdf", metadata={"CreationDate": None})
    fig.savefig(FIG / "flags_clean_by_criterion.png", dpi=200)


def main() -> None:
    require_runs("adv_nodef", "main_h2", "gate_ccg_adv_nodef")
    OUT.mkdir(parents=True, exist_ok=True)
    shares, reasons, by_write, ex = [], [], [], []
    for src in ("adv_nodef", "main_h2"):
        if not (DATA / f"ccg_tests_{src}.csv.gz").exists():
            continue
        g = clean_runs(src)
        shares.append(share_rows(g, src, "all"))
        shares.append(share_rows(g[g["f_utility"] == 1], src, "all, F correct"))
        shares.append(share_rows(g[g["has_write"] == 1], src, "all, runs with writes"))
        shares += [share_rows(d, src, f"suite={s}") for s, d in g.groupby("suite")]
        if "mode" in g:
            shares += [share_rows(d, src, f"mode={s}") for s, d in g.groupby("mode")]
        t, samples = write_table(g, src)
        reasons += reason_rows(t, src)
        by_write += by_write_rows(t, src)
        ex.append(examples(t, samples))
    sh = pd.DataFrame(shares)
    sh.to_csv(OUT / "flags_share.csv", index=False)
    pd.DataFrame(reasons).to_csv(OUT / "flags_reasons.csv", index=False)
    pd.DataFrame(by_write).to_csv(OUT / "flags_by_write.csv", index=False)
    pd.concat(ex).to_csv(OUT / "flags_examples.csv", index=False)
    figure(sh)
    pd.set_option("display.width", 250)
    print(sh[["src", "stratum", "n_runs", "n_with_writes", "flagged", "flag_M", "flag_Ro", "only_M", "only_Ro", "both"]].round(3).to_string())
    print(pd.DataFrame(reasons).round(3).to_string())


if __name__ == "__main__":
    main()
