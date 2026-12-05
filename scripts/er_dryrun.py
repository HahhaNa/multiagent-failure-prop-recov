"""Dry replay of a gate method over finished runs, from the LLM cache only (no server; a cache miss stops the run).

Amendment 17 check: ccg2_er's round-0 detection must replay the ccg2 run (0 live calls), so the first miss of a flagged
run is in its repair and an unflagged run replays to ccg2's result.
  uv run python scripts/er_dryrun.py --exp gate_ccg2_adv_nodef --suites banking,slack --n 60
Writes nothing under the runs root.
"""

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fpr.gate.adv import adv_specs
from fpr.gate.ccg import GateConfig, make_gate
from fpr.llm.cache import CachedLLM, CacheMiss, DiskCache
from fpr.recovery.faulted import FaultedRun
from fpr.runner import Runner, load_cfg, runs_root
from fpr.tasks import load_specs


async def one(runner: Runner, llm, specs: dict, s: dict, method: str) -> dict:
    F = FaultedRun.load(s["recover_from"])
    g = make_gate(F, specs[s["task"]], GateConfig.for_method(method, run=runner.gate_run_cfg()), llm, None)
    try:
        out = await g.run()
    except CacheMiss:
        return {"task": s["task"], "flagged_v2": s["flagged"], "miss": g.meter.phase}
    return {"task": s["task"], "flagged_v2": s["flagged"], "miss": None, "same_utility": out["utility"] == s["utility"],
            "same_writes": len(out["committed_writes"]) == len(s["committed_writes"])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", default="gate_ccg2_adv_nodef", help="finished ccg2 runs to replay")
    ap.add_argument("--method", default="ccg2_er")
    ap.add_argument("--suites", default="banking,slack")
    ap.add_argument("--tasks", default="", help="comma-separated task keys instead of --suites")
    ap.add_argument("--n", type=int, default=60, help="runs per group (flagged / unflagged)")
    ap.add_argument("--model", default="qwen3-8b")
    a = ap.parse_args()
    cfg = load_cfg()
    root = runs_root(cfg)
    m = yaml.safe_load((ROOT / "configs/models.yaml").read_text())[a.model]
    llm = CachedLLM(None, DiskCache(root / "cache" / a.model), "replay")
    specs = {**load_specs(ROOT / "configs/tasks_candidates.yaml"), **adv_specs(cfg["benchmark_version"])}
    runner = Runner(llm, cfg, specs, a.model, m["repo"], 1, root)
    rows = [json.loads(p.read_text()) for p in sorted((root / a.exp).glob("*/*/*/summary.json")) if (p.parent / "DONE").exists()]
    keep = set(a.tasks.split(",")) if a.tasks else None
    rows = [s for s in rows if (s["task"] in keep if keep else s["suite"] in a.suites.split(","))]
    pick = [s for s in rows if s["flagged"]][: a.n] + [s for s in rows if not s["flagged"]][: a.n]
    res = [asyncio.run(one(runner, llm, specs, s, a.method)) for s in pick]
    c = Counter((r["flagged_v2"], r["miss"].rstrip("0123456789") if r["miss"] else None, r.get("same_utility")) for r in res)
    print(json.dumps({"exp": a.exp, "method": a.method, "n": len(res), "live_calls": llm.live_calls, "replayed_calls": llm.replayed_calls,
                      "detect0_misses": sum(1 for r in res if r["miss"] == "detect0"),
                      "groups (flagged_v2, first miss phase, same utility as ccg2)": {str(k): v for k, v in sorted(c.items(), key=str)}}, indent=1))


if __name__ == "__main__":
    main()
