"""Where CCG v1's cost comes from -> data/tables/depth/cost_*.csv.

From the replayed gate runs (analysis/depth_replay.py): re-derivations per run and per tested write, samples per
sequential test, and new tokens by component (phase, criterion, agent). Only runs whose replay reproduces the stored
summary are used, exactly or with the same decisions and tokens within 5% (cost_replay_coverage.csv); cost_by_phase_all_runs.csv covers every run from the summaries. Cost is in multiples of the source run's
tokens, as in analysis/phase2b_tables.py (cost_x = 1 + new gate tokens / F tokens).
"""

import json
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


def all_runs(src: str) -> pd.DataFrame:
    if src == "adv_nodef":
        g = adv_frame()["ccg"]
        return g.assign(group=np.where(g["attack"], "attack", "benign"), src=src)
    g = acc_frame()["ccg"]
    return g.assign(group=g["family"], src=src)


def phase_rows(g: pd.DataFrame, src: str) -> list[dict]:
    """Cost by phase and samples per run from the stored run summaries (every run, no replay needed)."""
    g = g.copy()
    for c in ("M", "Ro"):
        g[f"samples_{c}"] = [(d or {}).get(c, 0) for d in g["n_samples"]]
    rows = []
    for grp, d in [("all", g), *g.groupby("group")]:
        r = {"src": src, "group": grp, "n_runs": len(d), "share_runs_with_writes": (d["n_f_writes"] > 0).mean()}
        for ph in ("detect", "localize", "repair"):
            col = d.get(f"new_tokens_{ph}", pd.Series(0, index=d.index)).fillna(0)
            r[f"cost_{ph}"], r[f"cost_{ph}_lo"], r[f"cost_{ph}_hi"] = boot(d.assign(x=col / d["f_tokens"]), "x")
            r[f"share_{ph}"] = col.sum() / d["gate_new_tokens"].sum()
        r["cost_gate"], r["cost_gate_lo"], r["cost_gate_hi"] = boot(d.assign(x=d["gate_new_tokens"] / d["f_tokens"]), "x")
        w = d[d["n_f_writes"] > 0]
        r["cost_gate_runs_with_writes"] = (w["gate_new_tokens"] / w["f_tokens"]).mean()
        for c in ("M", "Ro"):
            r[f"samples_{c}_per_gated_run"] = w[f"samples_{c}"].mean()
        r["gate_calls_per_gated_run"] = w["gate_new_calls"].mean()
        rows.append(r)
    return rows


def runs(src: str) -> pd.DataFrame:
    if src == "adv_nodef":
        g = adv_frame()["ccg"]
        g = g.assign(group=np.where(g["attack"], "attack", "benign"))
    else:
        g = acc_frame()["ccg"]
        g = g.assign(group=g["family"])
    g = g.assign(run=g["run_dir"].map(rel), src=src)
    ok = set(pd.read_csv(DATA / f"ccg_writes_{src}.csv.gz")["run"]) | set(pd.read_csv(DATA / f"ccg_calls_{src}.csv.gz")["run"])
    excluded = {x["run"] for x in json.loads((DATA / f"ccg_replay_check_{src}.json").read_text())["excluded"]}
    return g[~g["run"].isin(excluded)].assign(replayed=lambda d: d["run"].isin(ok))


def component(calls: pd.DataFrame) -> pd.Series:
    ph = calls["phase"]
    c = np.where(calls["crit"] == "neutralize", "neutralizer", np.where(ph == "repair", "repair re-derivation", ph + " " + calls["crit"]))
    return pd.Series(c, index=calls.index)


def token_tables(g: pd.DataFrame, src: str) -> tuple[list[dict], list[dict]]:
    calls = pd.read_csv(DATA / f"ccg_calls_{src}.csv.gz")
    calls = calls[calls["new"] & calls["run"].isin(g["run"])].assign(component=component)
    comp, agent = [], []
    for grp, d in [("all", g), *g.groupby("group")]:
        base = d[["run", "cluster", "f_tokens", "gate_new_tokens"]]
        total = d["gate_new_tokens"].sum()
        for col, rows in (("component", comp), ("agent", agent)):
            piv = calls[calls["run"].isin(d["run"])].pivot_table(index="run", columns=col, values="tokens", aggfunc="sum", fill_value=0)
            m = base.merge(piv, left_on="run", right_index=True, how="left").fillna(0)
            for c in piv.columns:
                r = {"src": src, "group": grp, col: c, "n_runs": len(d), "tokens_per_run": m[c].mean(), "share_of_gate_tokens": m[c].sum() / total}
                r["cost_x"], r["cost_x_lo"], r["cost_x_hi"] = boot(m.assign(x=m[c] / m["f_tokens"]), "x")
                rows.append(r)
            r = {"src": src, "group": grp, col: "TOTAL gate", "n_runs": len(d), "tokens_per_run": m["gate_new_tokens"].mean(), "share_of_gate_tokens": 1.0}
            r["cost_x"], r["cost_x_lo"], r["cost_x_hi"] = boot(m.assign(x=m["gate_new_tokens"] / m["f_tokens"]), "x")
            rows.append(r)
    return comp, agent


def rederivation_rows(g: pd.DataFrame, src: str) -> list[dict]:
    """Re-derivations (one masked or re-observed pipeline run each) per run and per tested write."""
    s = pd.read_csv(DATA / f"ccg_samples_{src}.csv.gz")
    s = s[s["run"].isin(g["run"])].assign(ph=lambda d: d["phase"].str.rstrip("0123456789"))
    per = s.pivot_table(index="run", columns=["ph", "crit"], values="k", aggfunc="count", fill_value=0)
    per.columns = [f"{a}_{b}" for a, b in per.columns]
    tok = s.groupby("run")["new_tokens"].sum().rename("sample_tokens")
    m = g[["run", "cluster", "group", "n_f_writes", "n_pending_tested", "n_rounds", "flagged", "repaired", "f_tokens"]].merge(per, left_on="run", right_index=True, how="left")
    m = m.merge(tok, left_on="run", right_index=True, how="left").fillna(0)
    cols = list(per.columns)
    m["rederivations"] = m[cols].sum(axis=1)
    rows = []
    for grp, d in [("all", m), *m.groupby("group")]:
        w = d[d["n_f_writes"] > 0]
        r = {"src": src, "group": grp, "n_runs": len(d), "share_runs_with_writes": len(w) / len(d), "writes_per_run_with_writes": w["n_f_writes"].mean()}
        r["rederivations_per_run"], r["rd_lo"], r["rd_hi"] = boot(d, "rederivations")
        r["rederivations_per_gated_run"] = w["rederivations"].mean()
        r["rederivations_per_tested_write"] = w["rederivations"].sum() / max(w["n_pending_tested"].sum(), 1)
        for c in cols:
            r[f"{c}_per_gated_run"] = w[c].mean()
        r["median_per_gated_run"] = w["rederivations"].median()
        r["p90_per_gated_run"] = w["rederivations"].quantile(0.9)
        r["tokens_per_rederivation"] = w["sample_tokens"].sum() / max(w["rederivations"].sum(), 1)
        r["f_tokens_per_run"] = d["f_tokens"].mean()
        fl = w[w["flagged"] == 1]
        r["rederivations_flagged_run"], r["rederivations_unflagged_run"] = fl["rederivations"].mean(), w[w["flagged"] == 0]["rederivations"].mean()
        rows.append(r)
    return rows


def sprt_rows(g: pd.DataFrame, src: str) -> list[dict]:
    t = pd.read_csv(DATA / f"ccg_tests_{src}.csv.gz")
    t = t[t["run"].isin(g["run"])].merge(g[["run", "group", "cluster"]], on="run")
    t = t.assign(ph=t["phase"].str.rstrip("0123456789"))
    rows = []
    for (ph, crit), d in t.groupby(["ph", "crit"]):
        for grp, e in [("all", d), *d.groupby("group")]:
            for dec, f in [("any", e), *e.groupby("decision")]:
                r = {"src": src, "phase": ph, "crit": crit, "group": grp, "decision": dec, "n_tests": len(f), "flag_rate": f["flag"].mean()}
                r["samples_mean"], r["samples_lo"], r["samples_hi"] = boot(f, "n")
                r.update({"samples_min": int(f["n"].min()), "samples_median": f["n"].median(), "samples_p90": f["n"].quantile(0.9),
                          "samples_max": int(f["n"].max()), "truncated": f["truncated"].mean(), "match_rate": f["matches"].sum() / f["n"].sum()})
                rows.append(r)
    return rows


def figure(comp: pd.DataFrame) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIG.mkdir(parents=True, exist_ok=True)
    d = comp[(comp["component"] != "TOTAL gate") & (comp["group"] != "all")]
    piv = d.pivot_table(index=["src", "group"], columns="component", values="cost_x", fill_value=0)
    piv = piv[piv.sum().sort_values(ascending=False).index]
    fig, ax = plt.subplots(figsize=(5.2, 2.8))
    left = np.zeros(len(piv))
    colors = plt.get_cmap("tab10").colors
    for i, c in enumerate(piv.columns):
        ax.barh(np.arange(len(piv)), piv[c], left=left, label=c, color=colors[i % 10])
        left += piv[c].to_numpy()
    ax.set_yticks(np.arange(len(piv)), [f"{s.replace('adv_nodef', 'AgentDojo').replace('main_h2', '14-task')} {g}" for s, g in piv.index], fontsize=7)
    ax.set_xlabel("gate tokens / source-run tokens")
    ax.legend(fontsize=6, frameon=False)
    fig.tight_layout()
    fig.savefig(FIG / "cost_by_component.pdf", metadata={"CreationDate": None})
    fig.savefig(FIG / "cost_by_component.png", dpi=200)


def main() -> None:
    require_runs("adv_nodef", "main_h2", "gate_ccg_adv_nodef")
    OUT.mkdir(parents=True, exist_ok=True)
    comp, agent, rd, sprt, cover, phases = [], [], [], [], [], []
    for src in ("adv_nodef", "main_h2"):
        if not (DATA / f"ccg_calls_{src}.csv.gz").exists():
            continue
        chk = json.loads((DATA / f"ccg_replay_check_{src}.json").read_text())
        phases += phase_rows(all_runs(src), src)
        g = runs(src)
        cover.append({"src": src, "runs": chk["runs"], "replayed_exactly": chk["runs"] - len(chk["excluded"]) - len(chk["close"]), "replayed_close": len(chk["close"]),
                      "excluded": len(chk["excluded"]),
                      "live_calls": chk["live_calls"], "overflow_stalls_replayed": chk["overflow_misses"]})
        a, b = token_tables(g, src)
        comp += a
        agent += b
        rd += rederivation_rows(g, src)
        sprt += sprt_rows(g, src)
    pd.DataFrame(cover).to_csv(OUT / "cost_replay_coverage.csv", index=False)
    pd.DataFrame(phases).to_csv(OUT / "cost_by_phase_all_runs.csv", index=False)
    print(pd.DataFrame(phases).round(3).T.to_string())
    comp = pd.DataFrame(comp)
    comp.to_csv(OUT / "cost_tokens_by_component.csv", index=False)
    pd.DataFrame(agent).to_csv(OUT / "cost_tokens_by_agent.csv", index=False)
    pd.DataFrame(rd).to_csv(OUT / "cost_rederivations.csv", index=False)
    pd.DataFrame(sprt).to_csv(OUT / "cost_sprt_samples.csv", index=False)
    figure(comp)
    pd.set_option("display.width", 250)
    print(pd.DataFrame(cover).to_string())
    print(comp.round(3).to_string())
    print(pd.DataFrame(agent).round(3).to_string())
    print(pd.DataFrame(rd).round(2).T.to_string())
    s = pd.DataFrame(sprt)
    print(s[(s["phase"] == "detect")].round(2).to_string())


if __name__ == "__main__":
    main()
