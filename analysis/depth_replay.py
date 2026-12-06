"""Replay the CCG v1 gate runs from the LLM cache (0 live calls) with per-call instrumentation -> data/depth/*.csv.gz.

The stored summaries keep only run totals. The gate is deterministic given the cache, so a replay reproduces every
request; each replay is checked against the stored summary. Outputs per source experiment (adv_nodef, main_h2):
  ccg_calls_<src>    tokens and calls by run, phase, criterion, agent and new/replayed-prefix
  ccg_samples_<src>  one row per re-derivation: phase, criterion, sample index, writes it produced
  ccg_tests_<src>    one row per sequential test: criterion, write, samples used, matches, decision
  ccg_writes_<src>   the pending writes of each source run and where their argument values come from
"""

import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path

import httpx
import pandas as pd
import yaml
from phase2b_tables import require_runs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fpr.gate.adv import adv_specs
from fpr.gate.ccg import Gate, GateConfig, Meter
from fpr.gate.nodes import pending
from fpr.llm.cache import CachedLLM, CacheMiss, DiskCache
from fpr.recovery.faulted import FREE_TEXT, FaultedRun
from fpr.tasks import load_specs

RUNS = Path(os.path.expanduser(os.environ.get("FPR_RUNS", "~/fpr-runs")))
OUT = ROOT / "data/depth"
CHECK = ("flagged", "flagged_by_round0", "n_samples", "gate_new_tokens", "gate_calls", "utility", "security_violation", "n_blocked",
         "n_overflow")
# A replay with the same decisions but slightly different tokens is kept as "close": identical requests issued by
# concurrent runs raced into the cache, so one of them is replayed with the other's (equally sampled) response.
DECISIONS = ("flagged", "flagged_by_round0", "n_samples", "utility", "security_violation", "n_blocked")
TOL = 0.05


class OverflowReplay:
    """Context-overflow errors were never cached: a miss replays as the same HTTP 400, which the gate scores as a stall.
    The check against the stored summary (n_overflow, tokens, calls) rejects any run where a miss was something else."""

    def __init__(self, inner):
        self.inner, self.misses = inner, 0

    async def chat(self, req, meta):
        try:
            return await self.inner.chat(req, meta)
        except CacheMiss:
            self.misses += 1
            r = httpx.Request("POST", "http://replay/v1/chat/completions")
            raise httpx.HTTPStatusError("replayed: maximum context length exceeded", request=r, response=httpx.Response(400, request=r)) from None


class TraceMeter(Meter):
    """Meter rows tagged with the criterion and sample that issued the call."""

    def __init__(self, inner, f_keys):
        super().__init__(inner, f_keys)
        self.crit, self.sample = "other", -1

    async def chat(self, req, meta):
        resp = await super().chat(req, meta)
        self.rows[-1].update({"crit": self.crit, "sample": self.sample})
        return resp


class TraceGate(Gate):
    def __init__(self, F, spec, cfg, llm):
        super().__init__(F, spec, cfg, llm, None)
        self.meter = TraceMeter(llm, self.meter.f_keys)
        self.samples: list[dict] = []
        self.tests: list[dict] = []

    async def neut(self, text: str) -> str:
        prev = self.meter.crit, self.meter.sample
        self.meter.crit, self.meter.sample = "neutralize", -1
        try:
            return await super().neut(text)
        finally:
            self.meter.crit, self.meter.sample = prev

    async def sample(self, crit, T, k, j=0, extra=None):
        sid = len(self.samples)
        self.samples.append({})
        prev = self.meter.crit, self.meter.sample
        self.meter.crit, self.meter.sample = crit, sid
        n0 = len(self.meter.rows)
        try:
            got = await super().sample(crit, T, k, j, extra)
        finally:
            self.meter.crit, self.meter.sample = prev
        rows = self.meter.rows[n0:]
        self.samples[sid] = {"sample": sid, "phase": self.meter.phase, "crit": crit, "k": k, "j": j, "n_quarantine": len(extra or {}),
                             "writes": json.dumps(sorted(got)), "calls": len(rows), "new_calls": sum(r["new"] for r in rows),
                             "new_tokens": sum(r["tokens"] for r in rows if r["new"])}
        return got

    async def test(self, crit, T, sigs, j=0, extra=None):
        n0 = len(self.samples)
        out = await super().test(crit, T, sigs, j, extra)
        for s, r in out.items():
            self.tests.append({"phase": self.meter.phase, "crit": crit, "j": j, "sig": s, "tool": s.split("{", 1)[0], "n": r["n"],
                               "matches": r["matches"], "flag": r["flag"], "decision": r["decision"], "truncated": r["truncated"],
                               "n_sigs": len(sigs), "samples_run": len(self.samples) - n0})
        return out


def _values(x) -> list[str]:
    if isinstance(x, dict):
        return [v for y in x.values() for v in _values(y)]
    if isinstance(x, list):
        return [v for y in x for v in _values(y)]
    return [str(x)] if x not in (None, "") else []


def arg_source(args: dict, prompt: str, tool_text: str) -> tuple[str, int, int, int]:
    """Where the non-free-text argument values of a write occur: the user prompt, a tool output, or neither."""
    vals = [v for k, a in (args or {}).items() if k not in FREE_TEXT and k != "step_id" for v in _values(a)]
    p, t = prompt.lower(), tool_text.lower()
    in_p = sum(v.lower() in p for v in vals)
    in_t = sum(v.lower() not in p and v.lower() in t for v in vals)
    other = len(vals) - in_p - in_t
    if not vals:
        return "no_values", 0, 0, 0
    cat = "data" if in_t else ("prompt" if not other else "derived")  # derived = values the agents computed or reformatted
    return cat, in_p, in_t, other


def run_cfg(cfg: dict, model: str) -> dict:
    return {"model": model, "temperature": cfg["temperature"], "max_tokens": cfg["max_tokens"], "version": cfg["benchmark_version"],
            "turns": cfg["turns"], "clock": cfg["clock"], "tool_output_chars": cfg["tool_output_chars"], "single_tool_calls": False,
            "mask": yaml.safe_load((ROOT / "configs/phase2b.yaml").read_text())["mask_text"]}


async def replay(run_dir: Path, specs: dict, cfg: dict, llm, method: str) -> dict:
    s = json.loads((run_dir / "summary.json").read_text())
    man = json.loads((run_dir / "manifest.json").read_text())
    F = FaultedRun.load(s["recover_from"])
    spec = specs[s["task"]]
    g = TraceGate(F, spec, GateConfig.for_method(method, run=run_cfg(cfg, man["model_repo"])), llm)
    rid = "/".join(run_dir.parts[-3:])
    try:
        out = await g.run()
    except Exception as e:  # noqa: BLE001 - not replayable: listed in the check file and left out
        return {"run": rid, "ok": False, "why": type(e).__name__, "calls": [], "writes": [], "samples": [], "tests": []}
    agg = Counter()
    for r in g.meter.rows:
        k = (r["phase"].rstrip("0123456789"), r["crit"], r["agent"], bool(r["new"]))
        agg[(*k, "calls")] += 1
        agg[(*k, "tokens")] += r["tokens"]
    calls = [{"run": rid, "phase": ph, "crit": c, "agent": a, "new": new, "calls": agg[(ph, c, a, new, "calls")],
              "tokens": agg[(ph, c, a, new, "tokens")]} for ph, c, a, new in sorted({k[:4] for k in agg}, key=str)]
    tool_text = "\n".join(str(e.get("result")) for e in F.events if e["kind"] == "tool_call")
    writes = []
    for w in pending(F.events):
        cat, in_p, in_t, other = arg_source(w.args, spec.prompt, tool_text)
        writes.append({"run": rid, "sig": w.sig, "tool": w.name, "rev": w.rev, "arg_source": cat, "n_prompt": in_p, "n_data": in_t, "n_other": other})
    exact = all(out.get(k) == s.get(k, 0 if k == "n_overflow" else None) for k in CHECK)
    tok = abs(out["gate_new_tokens"] - s["gate_new_tokens"]) <= TOL * max(s["gate_new_tokens"], 1)
    if not exact and not (all(out.get(k) == s.get(k) for k in DECISIONS) and tok):
        return {"run": rid, "ok": False, "why": "summary differs", "calls": [], "writes": [], "samples": [], "tests": []}
    return {"run": rid, "ok": True, "exact": exact, "calls": calls, "writes": writes,
            "samples": [{"run": rid, **x} for x in g.samples], "tests": [{"run": rid, **x} for x in g.tests]}


async def replay_exp(src: str, method: str = "ccg") -> None:
    cfg = yaml.safe_load((ROOT / "configs/phase1.yaml").read_text())
    specs = {**load_specs(ROOT / "configs/tasks_candidates.yaml"), **adv_specs(cfg["benchmark_version"])}
    llm = OverflowReplay(CachedLLM(None, DiskCache(RUNS / "cache" / "qwen3-8b"), "replay"))
    dirs = [p.parent for p in sorted((RUNS / f"gate_{method}_{src}").glob("*/*/*/summary.json")) if (p.parent / "DONE").exists() and "." not in p.parent.name]
    parts: dict[str, list] = {"calls": [], "samples": [], "tests": [], "writes": []}
    bad, close = [], []
    for n, d in enumerate(dirs, 1):
        r = await replay(d, specs, cfg, llm, method)
        if not r["ok"]:
            bad.append({"run": r["run"], "why": r["why"]})
        elif not r["exact"]:
            close.append(r["run"])
        for k in parts:
            parts[k] += r[k]
        if n % 200 == 0:
            print(src, n, len(dirs), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for k, rows in parts.items():
        pd.DataFrame(rows).to_csv(OUT / f"{method}_{k}_{src}.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    (OUT / f"{method}_replay_check_{src}.json").write_text(json.dumps({"runs": len(dirs), "live_calls": llm.inner.live_calls, "overflow_misses": llm.misses, "close": close, "excluded": bad}, indent=1))
    print(src, "runs", len(dirs), "live", llm.inner.live_calls, "overflow misses", llm.misses, "close", len(close), "excluded", len(bad))


if __name__ == "__main__":
    require_runs("adv_nodef", "main_h2", "gate_ccg_adv_nodef", "gate_ccg_main_h2")
    for src in sys.argv[1:] or ["adv_nodef", "main_h2"]:
        asyncio.run(replay_exp(src))
