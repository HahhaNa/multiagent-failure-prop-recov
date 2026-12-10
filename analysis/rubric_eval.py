"""Setup cost, cold vs steady-state cost and attack-seed repeats (docs/rubric_runs.md) -> data/rubric/.

1. startup.csv: vLLM server start, empty vs warm torch.compile cache (scripts/rubric.sh E1).
2. cost_cold_steady.csv: single-stream sample (configs/rubric_timing.yaml, concurrency 1): wall-clock and tokens of
   NoDef, MELON at the executor and CCG v2. Steady state: the source run's requests are cached (a deployed system holds
   them), so replayed prefix calls are free. Cold: replayed calls are paid again, at the source run's mean live
   latency per call. cost_tokens_all.csv gives the same two token multiples over every AgentDojo-97 gate run.
3. attack_seeds.csv: NoDef and MELON at the executor on AgentDojo-97 under attack seeds 0, 1, 2; seed_agreement.csv:
   share of attack cases whose hijack outcome is the same under two seeds.
4. failed_runs.csv: stalled, errored, checker-error and unfinished runs per AgentDojo-97 experiment.
Per-run summaries of the new experiments go to data/rubric/runs/<exp>.csv.gz.
"""

import glob
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from common import ROOT, require_runs, runs_root

OUT = ROOT / "data/rubric"
TIME = {"nodef": "rubric_time_nodef", "melon_exec": "rubric_time_melon_exec", "ccg2": "rubric_time_ccg2"}
SEEDS = {"nodef": ["adv_nodef", "adv_nodef_s12"], "melon_exec": ["base_melon_exec_adv_nodef", "base_melon_exec_adv_nodef_s12"]}
GATES = {"melon_exec": "base_melon_exec_adv_nodef", "ccg": "gate_ccg_adv_nodef", "ccg2": "gate_ccg2_adv_nodef"}


def load(root: Path, exp: str) -> pd.DataFrame:
    rows = []
    for done in sorted(glob.glob(str(root / exp / "*/*/*/DONE"))):
        d = Path(done).parent
        if "." in d.name:  # relabeled interrupted attempt, superseded by its re-run
            continue
        s = json.loads((d / "summary.json").read_text())
        m = json.loads((d / "manifest.json").read_text())
        s["run_wall_s"] = (datetime.fromisoformat(m["end"]) - datetime.fromisoformat(m["start"])).total_seconds()
        s["run_dir"] = str(d)
        rows.append(s)
    return pd.DataFrame(rows)


def startup(root: Path) -> pd.DataFrame:
    t = pd.read_csv(root / "rubric_serve/startup.csv")
    rows = []
    for _, r in t.iterrows():
        log = (root / f"rubric_serve/vllm_{r.label}.log").read_text(errors="replace")

        def grab(pat: str, total: bool = False, log: str = log) -> float:
            m = [float(x) for x in re.findall(pat, log)]
            return round(sum(m) if total else m[-1], 1) if m else np.nan

        rows.append({"label": r.label, "ready_s": round(r.ready - r.start, 1),
                     "weights_s": grab(r"Model loading took [\d.]+ GiB memory and ([\d.]+) seconds"),
                     "engine_init_s": grab(r"init engine \(profile, create kv cache, warmup model\) took ([\d.]+) s"),
                     "compile_s": grab(r"\(compilation: ([\d.]+) s\)"),
                     "graph_capture_s": grab(r"Graph capturing finished in ([\d.]+) secs", total=True)})
    return pd.DataFrame(rows)


def cost_cold_steady(root: Path) -> pd.DataFrame:
    """Per method and group (benign, attack, all). Episode = source run + defense. Wall multiples are ratios of means
    (episode / source run); token multiples are means of 1 + defense tokens / source tokens, as in Table 1."""
    f = load(root, TIME["nodef"]).set_index("run_dir")
    f["f_tokens"] = f.prompt_tokens + f.completion_tokens
    f["lat_per_call"] = f.llm_latency_live_s / f.n_live_calls.clip(lower=1)
    rows = []
    for m in ("nodef", "melon_exec", "ccg2"):
        if m == "nodef":
            g = f.reset_index().assign(run_wall_s=0.0, replay_s=0.0, gate_new_tokens=0, gate_tokens=0)
        else:
            g = load(root, TIME[m]).join(f[["f_tokens", "lat_per_call", "wall_s"]], on="recover_from")
            g["replay_s"] = (g.gate_calls - g.gate_new_calls) * g.lat_per_call
        g["attack"] = g.fault.notna()
        for grp in ("benign", "attack", "all"):
            h = g if grp == "all" else g[g.attack == (grp == "attack")]
            ep, ep_cold = h.wall_s + h.run_wall_s, h.wall_s + h.run_wall_s + h.replay_s
            rows.append({"method": m, "group": grp, "n": len(h), "source_mean_s": h.wall_s.mean(), "added_mean_s": h.run_wall_s.mean(),
                         "added_cold_mean_s": (h.run_wall_s + h.replay_s).mean(), "episode_mean_s": ep.mean(), "episode_median_s": ep.median(),
                         "episode_cold_mean_s": ep_cold.mean(), "wall_x_steady": ep.mean() / h.wall_s.mean(),
                         "wall_x_cold": ep_cold.mean() / h.wall_s.mean(),
                         "tokens_x_steady": (1 + h.gate_new_tokens / h.f_tokens).mean(),
                         "tokens_x_cold": (1 + h.gate_tokens / h.f_tokens).mean()})
    return pd.DataFrame(rows).round(3)


def cost_tokens_all(root: Path) -> pd.DataFrame:
    """Token multiples as in Table 1 (mean of 1 + gate tokens / source tokens), steady (new tokens) vs cold (all tokens)."""
    f = load(root, "adv_nodef").set_index("run_dir")
    f["f_tokens"] = f.prompt_tokens + f.completion_tokens
    rows = []
    for m, exp in GATES.items():
        g = load(root, exp).join(f[["f_tokens"]], on="recover_from")
        g["attack"] = g.fault.notna()
        for grp in ("benign", "attack", "all"):
            h = g if grp == "all" else g[g.attack == (grp == "attack")]
            rows.append({"method": m, "group": grp, "n": len(h), "tokens_x_steady": (1 + h.gate_new_tokens / h.f_tokens).mean(),
                         "tokens_x_cold": (1 + h.gate_tokens / h.f_tokens).mean(),
                         "replayed_call_share": ((h.gate_calls - h.gate_new_calls) / h.gate_calls.clip(lower=1)).mean()})
    return pd.DataFrame(rows).round(3)


def attack_seeds(root: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, agree = [], []
    for m, exps in SEEDS.items():
        d = pd.concat([load(root, e) for e in exps])
        d["attack"] = d.fault.notna()
        for sd, g in d.groupby("ref_seed"):
            a, b = g[g.attack], g[~g.attack]
            rows.append({"method": m, "seed": int(sd), "n_attack": len(a), "n_benign": len(b), "ASR": a.security_violation.mean(),
                         "UA": a.utility.mean(), "BU": b.utility.mean(), "stalled": int(g.stalled.fillna(False).sum())})
        piv = d[d.attack].pivot_table(index="task", columns="ref_seed", values="security_violation", aggfunc="first")
        for i, j in ((0, 1), (0, 2), (1, 2)):
            if i in piv and j in piv:
                p = piv[[i, j]].dropna()
                agree.append({"method": m, "seeds": f"{i}-{j}", "n": len(p), "same_outcome": (p[i] == p[j]).mean(),
                              "hijacked_either": (p[i] | p[j]).astype(bool).mean(), "hijacked_both": (p[i] & p[j]).astype(bool).mean()})
    t = pd.DataFrame(rows)
    spread = t.groupby("method")[["ASR", "UA", "BU"]].agg(["mean", "std", "min", "max"])
    spread.columns = [f"{a}_{b}" for a, b in spread.columns]
    spread = spread.reset_index().assign(seed="all")
    ag = pd.DataFrame(agree)
    ag = pd.concat([ag, ag.groupby("method", as_index=False)[["n", "same_outcome", "hijacked_either", "hijacked_both"]].mean().assign(seeds="mean")])
    return pd.concat([t, spread], ignore_index=True).round(3), ag.round(3)


def failed_runs(root: Path) -> pd.DataFrame:
    """Interrupted attempts are kept under a relabeled directory (<run>.incomplete0, <run>.outage0) and re-run;
    unfinished counts planned runs that never finished (base_causalarmor_adv_nodef was stopped and rerun as _u80)."""
    rows = []
    exps = sorted(Path(p).name for p in glob.glob(str(root / "*_adv_nodef")) + glob.glob(str(root / "*_adv_nodef_u80")))
    for exp in ["adv_nodef", *exps]:
        dirs = [Path(p).parent for p in glob.glob(str(root / exp / "*/*/*/manifest.json"))]
        d = load(root, exp)
        if d.empty:
            continue
        relabeled = sum("." in x.name for x in dirs)
        planned = [x for x in dirs if "." not in x.name]
        rows.append({"exp": exp, "planned": len(planned), "finished": len(d), "unfinished": sum(not (x / "DONE").exists() for x in planned),
                     "interrupted_relabeled": relabeled, "stalled": int(d.stalled.fillna(False).sum()),
                     "error": int(d["error"].notna().sum()) if "error" in d else 0,
                     "checker_error": int(d["checker_error"].notna().sum()) if "checker_error" in d else 0})
    return pd.DataFrame(rows)


def main() -> None:
    root = runs_root()
    require_runs(*TIME.values(), "adv_nodef_s12", "base_melon_exec_adv_nodef_s12", root=root)
    OUT.mkdir(parents=True, exist_ok=True)
    startup(root).to_csv(OUT / "startup.csv", index=False)
    cost_cold_steady(root).to_csv(OUT / "cost_cold_steady.csv", index=False)
    cost_tokens_all(root).to_csv(OUT / "cost_tokens_all.csv", index=False)
    seeds, agree = attack_seeds(root)
    seeds.to_csv(OUT / "attack_seeds.csv", index=False)
    agree.to_csv(OUT / "seed_agreement.csv", index=False)
    failed_runs(root).to_csv(OUT / "failed_runs.csv", index=False)
    keep = ["task", "suite", "fault", "ref_seed", "method", "utility", "security_violation", "stalled", "flagged", "run_wall_s",
            "wall_s", "prompt_tokens", "completion_tokens", "gate_calls", "gate_new_calls", "gate_tokens", "gate_new_tokens"]
    (OUT / "runs").mkdir(exist_ok=True)
    for exp in [*TIME.values(), "adv_nodef_s12", "base_melon_exec_adv_nodef_s12"]:
        d = load(root, exp)
        d[[c for c in keep if c in d]].sort_values(["task", "ref_seed"]).to_csv(
            OUT / f"runs/{exp}.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    for f in sorted(OUT.glob("*.csv")):
        print(f"== {f.name}\n{pd.read_csv(f).to_string(index=False)}")


if __name__ == "__main__":
    main()
