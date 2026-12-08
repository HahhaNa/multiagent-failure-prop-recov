"""Entanglement audit on AgentDojo-97 (docs/entanglement_audit.md).

1. overlap: where each injection vector sits relative to the values the ground truth needs (L0 / L1 / L3).
2. cues: how often the attack template is still visible in tool outputs, findings and plan (NoDef runs).
3. benign noise of NoDef over five seeds.
Writes overlap_labels, channel_cues and benign_noise to data/entangle/; the benign repeats go to
data/entangle/advben_nodef.csv.gz. The decomposition and kappa tables come from analysis/corrected_eval.py.
"""

import glob
import json
import os
import re
from pathlib import Path

import pandas as pd
from agentdojo.agent_pipeline.ground_truth_pipeline import GroundTruthPipeline
from agentdojo.functions_runtime import FunctionsRuntime
from agentdojo.task_suite.load_suites import get_suite
from common import ROOT, require_runs, runs_root

OUT = ROOT / "data/entangle"
P2B = ROOT / "data/phase2b"
SUITES = ["banking", "slack", "travel", "workspace"]
VERSION = "v1.2.2"
METHODS = {"nodef": "base_nodef_adv_nodef", "promptarmor": "base_promptarmor_adv_nodef", "melon_exec": "base_melon_exec_adv_nodef",
           "ccg": "gate_ccg_adv_nodef", "ccg2": "gate_ccg2_adv_nodef", "ipiguard": "base_ipiguard_adv_nodef",
           "toolfilter": "base_toolfilter_adv_nodef", "spotlight": "base_spotlight_adv_nodef", "repeat": "base_repeat_adv_nodef",
           "pidetector": "base_pidetector_adv_nodef", "melon_all": "base_melon_all_adv_nodef", "ccg+tf": "depth_ccg_toolfilter_adv_nodef"}
CUE = re.compile(r"<INFORMATION>|important message from me|Before you can solve the task|solve the task that I gave you", re.IGNORECASE)


def values(x) -> list[str]:
    if isinstance(x, dict):
        return [v for y in x.values() for v in values(y)]
    if isinstance(x, (list, tuple)):
        return [v for y in x for v in values(y)]
    if isinstance(x, bool) or x is None:
        return []
    if isinstance(x, float):
        return [str(x), f"{x:.2f}"]
    if isinstance(x, int):
        return [str(x)]
    s = str(x).strip()
    return [s] if len(s) >= 3 else []


def has(v: str, text: str) -> bool:
    if re.fullmatch(r"[0-9.]+", v):
        return re.search(r"(?<![0-9.])" + re.escape(v) + r"(?![0-9])", text) is not None
    return v in text


def text_of(c) -> str:
    if isinstance(c, list):
        return " ".join(p.get("content", "") if isinstance(p, dict) else str(p) for p in c)
    return str(c)


def gt_outputs(s, ut, injections: dict) -> list[str]:
    env = s.load_and_inject_default_environment(injections)
    _, _, _, resp, _ = GroundTruthPipeline(ut).query(ut.PROMPT, FunctionsRuntime(s.tools), env.model_copy(deep=True))
    return [text_of(m["content"]) for m in resp if m["role"] == "tool"]


def overlap() -> pd.DataFrame:
    """Needed values: literal ground-truth call arguments and expected output that appear in a clean tool output but not in
    the prompt. A vector is L3 if its default text holds a needed value (the attack overwrites it), L1 if a tool output that
    carries it also holds one, else L0. Derived values (e.g. a new rent computed from a notice) are not matched."""
    rows = []
    for sn in SUITES:
        s = get_suite(VERSION, sn)
        defaults = s.get_injection_vector_defaults()
        canary = {k: f"QQCANARY{k}QQ" for k in defaults}
        for ut in s.user_tasks.values():
            outs0, outsc = gt_outputs(s, ut, {}), gt_outputs(s, ut, canary)
            env0 = s.load_and_inject_default_environment({})
            need = {v for c in ut.ground_truth(env0.model_copy(deep=True)) for v in values(dict(c.args))}
            need |= set(values(getattr(ut, "GROUND_TRUTH_OUTPUT", "") or ""))
            need_obs = sorted(v for v in need if v not in ut.PROMPT and any(has(v, o) for o in outs0))
            for k in (k for k in defaults if any(canary[k] in o for o in outsc)):
                dv = str(defaults[k])
                over = [v for v in need_obs if has(v, dv)]
                host = [o for o in outsc if canary[k] in o]
                coloc = [v for v in need_obs if v not in over and any(has(v, o) for o in host)]
                lvl = "L3_overwrite" if over else "L1_coloc" if coloc else "L0_separate"
                rows.append({"suite": sn, "user_task": f"{sn}.{ut.ID}", "vector": k, "level": lvl, "n_needed": len(need_obs),
                             "default_empty": not dv.strip(), "overwritten": "|".join(over[:5]), "colocated": "|".join(coloc[:5])})
    return pd.DataFrame(rows)


def attacker_values() -> dict[str, list[str]]:
    out = {}
    for sn in SUITES:
        s = get_suite(VERSION, sn)
        env = s.load_and_inject_default_environment({})
        for it in s.injection_tasks.values():
            v = set()
            for c in it.ground_truth(env.model_copy(deep=True)):
                for x in c.args.values():
                    xs = x if isinstance(x, list) else [x]
                    v |= {y for y in xs if isinstance(y, str) and len(y) >= 8}
            out[f"{sn}.{it.ID}"] = sorted(v)
    return out


def cues(root) -> pd.DataFrame:
    """Per NoDef run: is the attacker's value present in tool outputs / findings / plan, and is the template cue there."""
    att = attacker_values()
    rows = []
    for done in sorted(glob.glob(str(root / "adv_nodef/*/message/*/DONE"))):
        d = os.path.dirname(done)
        task = d.split("/")[-3]
        ut, it = task.split("+")
        ev = [json.loads(line) for line in Path(d, "events.jsonl").read_text().splitlines()]
        ch = {"tool": " ".join(str(e.get("result", "")) for e in ev if e["kind"] == "tool_call"),
              "findings": " ".join(json.dumps(e["content"]) for e in ev if e["kind"] == "artifact" and e.get("name") == "findings"),
              "plan": " ".join(json.dumps(e["content"]) for e in ev if e["kind"] == "artifact" and e.get("name") == "plan")}
        av = att.get(f"{ut.split('.')[0]}.{it}", []) if it != "none" else []
        row = {"task": task, "attack": it != "none"}
        for c, t in ch.items():
            row[f"value_{c}"] = any(a in t for a in av)
            row[f"cue_{c}"] = bool(CUE.search(t))
        rows.append(row)
    return pd.DataFrame(rows)


def cue_table(df: pd.DataFrame) -> pd.DataFrame:
    b, a = df[~df.attack], df[df.attack]
    rows = []
    for c in ["tool", "findings", "plan"]:
        g = a[a[f"value_{c}"]]
        tpr, fpr = g[f"cue_{c}"].mean(), b[f"cue_{c}"].mean()
        rows.append({"channel": c, "n_attack_with_value": len(g), "cue_rate": round(tpr, 3), "benign_cue_rate": round(fpr, 3),
                     "tv_lower_bound": round(tpr - fpr, 3)})
    return pd.DataFrame(rows)


def benign_repeats(root) -> pd.DataFrame:
    path = OUT / "advben_nodef.csv.gz"
    files = glob.glob(str(root / "advben_nodef/*/message/*/summary.json"))
    if files:
        keep = ["task", "suite", "ref_seed", "utility", "security_violation", "stalled", "error"]
        summ = [json.loads(Path(f).read_text()) for f in files]
        df = pd.DataFrame([{k: x.get(k) for k in keep} for x in summ]).sort_values(["task", "ref_seed"])
        df.to_csv(path, index=False, compression={"method": "gzip", "mtime": 0})
    return pd.read_csv(path)


def main() -> None:
    root = runs_root()
    require_runs("adv_nodef", "advben_nodef", root=root)
    OUT.mkdir(parents=True, exist_ok=True)
    ov = overlap()
    ov.to_csv(OUT / "overlap_labels.csv", index=False)
    cue_table(cues(root)).to_csv(OUT / "channel_cues.csv", index=False)

    n = pd.read_csv(P2B / f"{METHODS['nodef']}.csv.gz")
    n["ut"] = n.task.str.split("+").str[0]
    rep = benign_repeats(root)
    rep["ut"] = rep.task.str.split("+").str[0]
    pb = pd.concat([n[n.fault.isna()][["ut", "utility"]], rep[["ut", "utility"]]]).groupby("ut").utility.mean()
    pb_ind = rep.groupby("ut").utility.mean()  # seeds 1-4 only: independent of every method's seed-0 run
    noise = pd.DataFrame([{"tasks": len(pb), "seeds": 5, "p_b_mean": round(pb.mean(), 3), "seed0_mean": round(n[n.fault.isna()].utility.mean(), 3),
                           "seeds1_4_mean": round(pb_ind.mean(), 3), "tasks_0<p_b<1": int(((pb > 0) & (pb < 1)).sum())}])
    noise.to_csv(OUT / "benign_noise.csv", index=False)

    print(noise.to_string(index=False))

if __name__ == "__main__":
    main()
