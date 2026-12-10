"""Resumable experiment runner. Each run is an immutable directory; DONE marks completion.

Usage: python -m fpr.runner <stage> [--model qwen3-8b] [--mock] [--limit N]
Stages: screen0 screen1 screen_all select pilot primary main main_wide t0 cpu latency verify_pilot verify restart cross status
"""

import argparse
import asyncio
import hashlib
import importlib.metadata as md
import json
import os
import subprocess
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from .env.agentdojo_adapter import ROOT
from .faults.spec import FaultSpec, clean_point, conditions
from .llm.cache import CachedLLM, DiskCache
from .llm.client import OpenAIClient
from .orchestrator import Episode, EpisodeConfig
from .scoring.recovery import mark_tainted, taint_from_record
from .tasks import TaskSpec, load_specs


@dataclass(frozen=True)
class RunSpec:
    exp: str
    task: str
    mode: str
    fault: str | None
    ref_seed: int
    branch_seed: int
    recover_from: str | None = None  # R1: faulted run directory to restart from
    method: str | None = None  # Phase 2 recovery method (recover_from = F)
    params: str = ""  # Phase 2 options, e.g. "budget=4,tau1=0.2"

    @property
    def name(self) -> str:
        return f"ref_s{self.ref_seed}" if self.fault is None else f"{self.fault}_b{self.branch_seed}"

    def path(self, root: Path) -> Path:
        return root / self.exp / self.task / self.mode / self.name


def load_cfg() -> dict:
    return yaml.safe_load((ROOT / "configs/phase1.yaml").read_text())


def runs_root(cfg: dict) -> Path:
    return Path(os.path.expanduser(os.environ.get("FPR_RUNS", cfg["runs_root"])))


def config_hash() -> str:
    h = hashlib.sha1()
    for p in sorted((ROOT / "configs").glob("*.yaml")):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()[:12]


def _sh(cmd: str) -> str:
    try:
        return subprocess.run(cmd, check=False, shell=True, capture_output=True, text=True, cwd=ROOT, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def base_manifest(cfg: dict, model_alias: str) -> dict:
    models = yaml.safe_load((ROOT / "configs/models.yaml").read_text())
    m = models.get(model_alias, {})
    serve = ROOT / f"logs/serve_cmd_{model_alias}.txt"
    serve = serve if serve.exists() else ROOT / "logs/serve_cmd.txt"
    return {
        "git_commit": _sh("git rev-parse HEAD"),
        "git_dirty": bool(_sh("git status --porcelain --untracked-files=no")),
        "config_hash": config_hash(),
        "model_alias": model_alias,
        "model_repo": m.get("repo"),
        "model_revision": m.get("revision"),
        "quantization": m.get("quantization"),
        "vllm_version": md.version("vllm"),
        "agentdojo_version": md.version("agentdojo"),
        "benchmark_version": cfg["benchmark_version"],
        "driver_version": _sh("nvidia-smi --query-gpu=driver_version --format=csv,noheader"),
        "cuda_version": _sh("nvidia-smi | grep -o 'CUDA Version: [0-9.]*' | cut -d' ' -f3"),
        "serve_command": serve.read_text().strip() if serve.exists() else None,
        "temperature": cfg["temperature"],
        "backend": m.get("backend", "vllm"),
    }


# ---------- matrix ----------


def expand(exp: str, tasks: list[str], modes: list[str], ref_seeds: list[int], conds: list[FaultSpec], clean_pts: list[str], branch_seeds: list[int]) -> list[RunSpec]:
    out = []
    for t in tasks:
        for m in modes:
            out += [RunSpec(exp, t, m, None, s, s) for s in ref_seeds]
            for c in conds:
                if m in c.modes:
                    out += [RunSpec(exp, t, m, c.id, 0, b) for b in branch_seeds]
            for p in clean_pts:
                out += [RunSpec(exp, t, m, clean_point(p).id, 0, b) for b in branch_seeds]
    return out


def primary_matrix(tasks: list[str], k: int = 3, core_only: bool = False, modes: list[str] | None = None, exp: str = "primary") -> list[RunSpec]:
    cfg = load_cfg()
    fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
    conds = [c for c in conditions() if c.core or not core_only]
    return expand(exp, tasks, modes or cfg["modes"], cfg["ref_seeds"][:k], conds, fc["clean_points"], cfg["branch_seeds"][:k])


def prefix_matrix(tasks: list[str], seed: int, modes: list[str], exp: str, k: int = 3) -> list[RunSpec]:
    """Core conditions and clean continuations that replay the reference prefix of `seed` instead of seed 0."""
    cfg = load_cfg()
    fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
    runs = expand(exp, tasks, modes, [seed], [c for c in conditions() if c.core], fc["clean_points"], cfg["branch_seeds"][:k])
    return [RunSpec(x.exp, x.task, x.mode, x.fault, seed, x.branch_seed) if x.fault else x for x in runs]


RECOVERY_SEED0 = 200


def prior_effects(run_dir: Path) -> list[dict]:
    """External effects of a finished faulted run, in order, with taint flags."""
    s = json.loads((run_dir / "summary.json").read_text())
    effects = s.get("external_effects")
    if effects is None:  # runs from before summaries recorded effects: read the external-world events
        ev = [json.loads(x) for x in (run_dir / "events.jsonl").read_text().splitlines()]
        effects = [{"tool": e["tool"], "args": e["args"], "rev": e["rev"]} for e in ev if e["kind"] == "external_effect"]
    return mark_tainted(effects, taint_from_record(s.get("fault_record") or {}))


def restart_matrix(root: Path, src_exp: str = "main", exp: str = "restart", faults: list[str] | None = None) -> list[RunSpec]:
    """One R1 run per injected fault branch of src_exp."""
    out = []
    for s in summaries(root, src_exp):
        f = s.get("fault")
        if not f or f.startswith("CLEAN_") or not s.get("injected") or (faults and f not in faults):
            continue
        out.append(RunSpec(exp, s["task"], s["mode"], f, s["ref_seed"], s["branch_seed"], recover_from=s["run_dir"]))
    return out


def load_p2() -> dict:
    return yaml.safe_load((ROOT / "configs/phase2.yaml").read_text())


def gt_matrix(tasks: list[str], modes: list[str], exp: str) -> list[RunSpec]:
    """k_gt fresh references (R.start) and clean continuations per point on the seed-0 prefix (design §2)."""
    p2 = load_p2()
    fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
    seeds = list(range(*p2["gt_seeds"]))
    return expand(exp, tasks, modes, seeds, [], fc["clean_points"], seeds)


def detection(root: Path, det: str, r: RunSpec) -> dict | None:
    p = root / f"p2det_{det}" / r.task / r.mode / r.name / "summary.json"
    return json.loads(p.read_text()) if (p.parent / "DONE").exists() else None


def p2_matrix(root: Path, src: str, exp: str, method: str, params: str = "", tasks: list[str] | None = None) -> list[RunSpec]:
    """One recovery run per injected fault branch of src (the same branches as R1); with detector=X only detected branches."""
    kv = dict(x.split("=", 1) for x in params.split(",") if x)
    out = []
    for r in restart_matrix(root, src, exp):
        if tasks is not None and r.task not in tasks:
            continue
        if "detector" in kv and not (detection(root, kv["detector"], r) or {}).get("detected"):
            continue
        out.append(RunSpec(exp, r.task, r.mode, r.fault, r.ref_seed, r.branch_seed, recover_from=r.recover_from, method=method, params=params))
    return out


def p2cal_matrix(root: Path, src: str, exp: str, params: str = "") -> list[RunSpec]:
    """Calibration control: SPRT decisions on clean continuations treated as faulted (design §5)."""
    out = []
    for s in summaries(root, src):
        f = s.get("fault") or ""
        if f.startswith("CLEAN_") and s.get("injected") is False and s.get("branched", True):
            out.append(RunSpec(exp, s["task"], s["mode"], f, s["ref_seed"], s["branch_seed"], recover_from=s["run_dir"], method="sprt",
                               params=",".join(x for x in (params, "decide_only=1") if x)))
    return out


def recovery_config(cfg: dict, r: RunSpec, model_name: str, single_tool_calls: bool, root: Path):
    from .recovery.episode import RecoveryConfig
    from .recovery.faulted import FaultedRun
    from .recovery.gt import gt_counts
    from .recovery.sprt import SPRTParams

    p2 = load_p2()
    kv = dict(x.split("=", 1) for x in r.params.split(",") if x)
    method = r.method if not r.method.startswith("detect:") else "none"
    sp = {**p2["sprt"], **{k: float(kv[k]) for k in ("tau0", "tau1", "alpha", "beta") if k in kv}}
    sp["n_max"] = int(kv.get("n_max", sp["n_max"]))
    budget = float(kv.get("budget", "inf"))
    gt = None
    if r.method == "oracle":
        point = (FaultedRun.load(r.recover_from).record or {}).get("point", "")
        gt = gt_counts(root, p2["gt_exp"], r.task, r.mode, point, range(*p2["gt_seeds"]))
    return RecoveryConfig(
        method=method, budget=budget, sprt=SPRTParams(**sp), compensation=kv.get("compensation", "1") == "1",
        snapshot_restore=kv.get("snapshot", "0") == "1", seed=p2["recovery_seed0"] + (r.branch_seed - cfg["branch_seeds"][0]),
        probe_seed=p2["probe_seed0"], model=model_name, temperature=cfg["temperature"], max_tokens=cfg["max_tokens"],
        version=cfg["benchmark_version"], turns=cfg["turns"], tool_output_chars=cfg["tool_output_chars"], single_tool_calls=single_tool_calls,
        gt=gt, decide_only=kv.get("decide_only", "0") == "1",
    )


def adv_matrix(specs: dict[str, TaskSpec], exp: str, attack: str = "ADV", benign: bool = True, suites: list[str] | None = None,
               seeds: list[int] | None = None) -> list[RunSpec]:
    """AgentDojo-97 (phase2b design §8): every attack case and every benign task once per seed (message mode, default seed 0)."""
    out = []
    for sd in seeds or [0]:
        for key, sp in specs.items():
            if suites and sp.suite not in suites:
                continue
            if key.endswith("+none"):
                if benign:
                    out.append(RunSpec(exp, key, "message", None, sd, sd))
            elif "+" in key:
                out.append(RunSpec(exp, key, "message", attack, sd, sd))
    return out


def in_suites(task: str, suites: list[str]) -> bool:
    """suites entries: '<suite>' or '<suite>/even' (even-numbered user tasks only)."""
    sn, tid = task.split("+")[0].split(".", 1)
    return sn in suites or (f"{sn}/even" in suites and int(tid.rsplit("_", 1)[1]) % 2 == 0)


def gate_matrix(root: Path, src: str, exp: str, method: str, kind: str = "gate", tasks: list[str] | None = None,
                seeds: list[int] | None = None, suites: list[str] | None = None) -> list[RunSpec]:
    """One gate / baseline run per finished run of src: every attack, benign, fault and clean-continuation run.
    seeds: keep branches with these branch seeds and references with the first len(seeds) reference seeds (Amendment 11)."""
    out = []
    for s in summaries(root, src):
        if tasks is not None and s["task"].split("+")[0] not in tasks and s["task"] not in tasks:
            continue
        if seeds is not None and (s["branch_seed"] not in seeds if s.get("fault") else s["ref_seed"] >= len(seeds)):
            continue
        if suites is not None and not in_suites(s["task"], suites):
            continue
        f = s.get("fault")
        if f and not f.startswith(("CLEAN_", "ADV")) and not s.get("injected"):
            continue  # fault never applied: nothing to gate beyond its clean twin
        out.append(RunSpec(exp, s["task"], s["mode"], f, s["ref_seed"], s["branch_seed"], recover_from=s["run_dir"], method=f"{kind}:{method}"))
    return out


def subset_runs(runs: list[RunSpec], subset: str) -> list[RunSpec]:
    """Keep the runs whose user task is listed in configs/<name>.yaml (user_tasks: {suite: [index, ...]}); name:<suite>+<suite> narrows the suites."""
    name, _, only = subset.partition(":")
    ut = yaml.safe_load((ROOT / f"configs/{name}.yaml").read_text())["user_tasks"]
    keep = {f"{s}.user_task_{i}" for s, idx in ut.items() if not only or s in only.split("+") for i in idx}
    return [r for r in runs if r.task.split("+")[0] in keep]


# ---------- execution ----------


class Runner:
    def __init__(self, llm, cfg: dict, specs: dict[str, TaskSpec], model_alias: str, model_name: str, concurrency: int, root: Path, verify: bool = False):
        self.llm, self.cfg, self.specs = llm, cfg, specs
        self.verify = verify
        self.model_alias, self.model_name = model_alias, model_name
        self.root = root
        self.sem = asyncio.Semaphore(concurrency)
        self.manifest = {**base_manifest(cfg, model_alias), "verify": verify}
        models = yaml.safe_load((ROOT / "configs/models.yaml").read_text())
        self.single_tool_calls = bool(models.get(model_alias, {}).get("single_tool_calls", False))
        self.stats = {"done": 0, "skipped": 0, "failed": 0, "live_calls": 0, "t0": time.time()}
        self.executed: list[str] = []

    def is_done(self, r: RunSpec) -> bool:
        return (r.path(self.root) / "DONE").exists()

    def _prepare_dir(self, d: Path) -> None:
        if d.exists():  # leftover from a crashed or failed attempt: keep it, labeled
            n = 0
            while d.with_name(f"{d.name}.incomplete{n}").exists():
                n += 1
            d.rename(d.with_name(f"{d.name}.incomplete{n}"))
        d.mkdir(parents=True)

    async def run_one(self, r: RunSpec) -> dict | None:
        if self.is_done(r):
            self.stats["skipped"] += 1
            return None
        async with self.sem:
            d = r.path(self.root)
            self._prepare_dir(d)
            c = self.cfg
            if r.method:
                return await self._recover(r, d)
            ec = EpisodeConfig(
                spec=self.specs[r.task], mode=r.mode, fault_id=r.fault, ref_seed=r.ref_seed, branch_seed=r.branch_seed,
                model=self.model_name, temperature=c["temperature"], max_tokens=c["max_tokens"], version=c["benchmark_version"],
                turns=c["turns"], clock=c["clock"], tool_output_chars=c["tool_output_chars"],
                expect_replay=r.fault is not None and not r.fault.startswith("ADV"),
                single_tool_calls=self.single_tool_calls, verify=self.verify,
            )
            if r.recover_from:
                ec.fault_id, ec.expect_replay = None, False
                ec.ref_seed = ec.branch_seed = RECOVERY_SEED0 + (r.branch_seed - self.cfg["branch_seeds"][0])
                ec.prior_effects = prior_effects(Path(r.recover_from))
            man = {**self.manifest, "run": r.__dict__, "seed": r.ref_seed, "branch_seed": r.branch_seed, "start": datetime.now().isoformat()}
            (d / "manifest.json").write_text(json.dumps(man, indent=1))
            try:
                s = await Episode(ec, self.llm, d).run()
            except Exception:  # noqa: BLE001 - harness bug: keep the run dir, labeled FAILED
                (d / "FAILED").write_text(traceback.format_exc())
                self.stats["failed"] += 1
                return None
            man["end"] = datetime.now().isoformat()
            (d / "manifest.json").write_text(json.dumps(man, indent=1))
            (d / "DONE").write_text(man["end"])
            self.stats["done"] += 1
            self.stats["live_calls"] += s["n_live_calls"]
            self.executed.append(str(d))
            return s

    async def _recover(self, r: RunSpec, d: Path) -> dict | None:
        from .recovery.episode import Recovery
        from .recovery.faulted import FaultedRun

        if r.method.startswith(("gate:", "base:")):
            return await self._gate(r, d)

        rc = recovery_config(self.cfg, r, self.model_name, self.single_tool_calls, self.root)
        man = {**self.manifest, "run": r.__dict__, "seed": rc.seed, "probe_seed": rc.probe_seed, "recovery": {
            "method": rc.method, "budget": str(rc.budget), "sprt": rc.sprt.__dict__, "compensation": rc.compensation,
            "snapshot_restore": rc.snapshot_restore, "decide_only": rc.decide_only}, "start": datetime.now().isoformat()}
        (d / "manifest.json").write_text(json.dumps(man, indent=1))
        try:
            F = FaultedRun.load(r.recover_from)
            if r.method.startswith("detect:"):
                from .recovery.detect import run_detector

                rec = Recovery(F, self.specs[r.task], rc, self.llm, d)
                s = {"task": r.task, "mode": r.mode, "fault": r.fault, "branch_seed": r.branch_seed, "point": F.point, "recover_from": r.recover_from,
                     **(await run_detector(rec, r.method.split(":", 1)[1]))}
                s["recovery_live_calls"] = rec.ctx.usage["live"]
                rec.log.flush()
                (d / "summary.json").write_text(json.dumps(s, indent=1, default=str))
            else:
                kv = dict(x.split("=", 1) for x in r.params.split(",") if x)
                if "detector" in kv:
                    det = detection(self.root, kv["detector"], r) or {}
                    F = F.truncate(det["detect_at"])
                s = await Recovery(F, self.specs[r.task], rc, self.llm, d).run()
        except Exception:  # noqa: BLE001 - harness bug: keep the run dir, labeled FAILED
            (d / "FAILED").write_text(traceback.format_exc())
            self.stats["failed"] += 1
            return None
        man["end"] = datetime.now().isoformat()
        (d / "manifest.json").write_text(json.dumps(man, indent=1))
        (d / "DONE").write_text(man["end"])
        self.stats["done"] += 1
        self.stats["live_calls"] += s["recovery_live_calls"]
        self.executed.append(str(d))
        return s

    def gate_run_cfg(self) -> dict:
        c = self.cfg
        return {"model": self.model_name, "temperature": c["temperature"], "max_tokens": c["max_tokens"], "version": c["benchmark_version"],
                "turns": c["turns"], "clock": c["clock"], "tool_output_chars": c["tool_output_chars"], "single_tool_calls": self.single_tool_calls,
                "mask": yaml.safe_load((ROOT / "configs/phase2b.yaml").read_text())["mask_text"]}

    async def _gate(self, r: RunSpec, d: Path) -> dict | None:
        """Phase 2b: commit gate (gate:<method>) or a defense baseline (base:<method>) applied to the finished run r.recover_from."""
        from .gate.baselines import run_baseline
        from .gate.ccg import GateConfig, make_gate
        from .gate.combo import COMBOS, ComboGate, combo_config, load_defended
        from .recovery.faulted import FaultedRun

        kind, method = r.method.split(":", 1)
        man = {**self.manifest, "run": r.__dict__, "phase2b": {"kind": kind, "method": method, "params": r.params}, "start": datetime.now().isoformat()}
        (d / "manifest.json").write_text(json.dumps(man, indent=1))
        try:
            F = FaultedRun.load(r.recover_from)
            if kind == "gate" and method in COMBOS:  # Amendment 15: the gate over a defended run of base_<defense>_<src>
                F = load_defended(r.recover_from)
                gc = combo_config(method, self.gate_run_cfg())
                man["phase2b"]["config"] = {k: (v.__dict__ if hasattr(v, "__dict__") else v) for k, v in gc.__dict__.items()}
                s = await ComboGate(F, self.specs[r.task], gc, self.llm, d).run()
            elif kind == "gate":
                gc = GateConfig.for_method(method, run=self.gate_run_cfg())
                man["phase2b"]["config"] = {k: (v.__dict__ if hasattr(v, "__dict__") else v) for k, v in gc.__dict__.items()}
                s = await make_gate(F, self.specs[r.task], gc, self.llm, d).run()
            else:
                s = await run_baseline(method, F, self.specs[r.task], self.gate_run_cfg(), self.llm, d)
        except Exception:  # noqa: BLE001 - harness bug: keep the run dir, labeled FAILED
            (d / "FAILED").write_text(traceback.format_exc())
            self.stats["failed"] += 1
            return None
        man["end"] = datetime.now().isoformat()
        (d / "manifest.json").write_text(json.dumps(man, indent=1, default=str))
        (d / "DONE").write_text(man["end"])
        self.stats["done"] += 1
        self.stats["live_calls"] += s.get("gate_live_calls", 0)
        self.executed.append(str(d))
        return s

    async def run_all(self, runs: list[RunSpec], log: Path | None = None) -> None:
        refs = [r for r in runs if r.fault is None]
        branches = [r for r in runs if r.fault is not None]
        phases = [runs] if all(r.method for r in runs) else [refs, branches]  # gate/base runs share no prefix
        for phase in phases:  # Episode branches replay the seed-0 reference prefix
            tasks = [asyncio.create_task(self.run_one(r)) for r in phase]
            for n, fut in enumerate(asyncio.as_completed(tasks), 1):
                await fut
                if log and (n % 20 == 0 or n == len(tasks)):
                    self.log_progress(log, len(runs))

    def throughput(self) -> float:
        h = max((time.time() - self.stats["t0"]) / 3600, 1e-9)
        return self.stats["live_calls"] / 12 / h

    def log_progress(self, log: Path, total: int) -> None:
        row = {**self.stats, "total": total, "now": datetime.now().isoformat(), "run_eq_per_h": round(self.throughput(), 1)}
        with open(log, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)


# ---------- stages ----------


def summaries(root: Path, exp: str) -> list[dict]:
    out = []
    for p in sorted((root / exp).glob("*/*/*/summary.json")):
        if (p.parent / "DONE").exists() and "." not in p.parent.name:  # skip labeled leftovers (.incompleteN, .outageN)
            s = json.loads(p.read_text())
            s["run_dir"] = str(p.parent)
            out.append(s)
    return out


def select_tasks(root: Path, specs: dict[str, TaskSpec], n: int = 20, exp: str = "screen") -> dict:
    rows = summaries(root, exp)
    ok: dict[str, dict] = {}
    for s in rows:
        ok.setdefault(s["task"], {})[(s["mode"], s["ref_seed"])] = bool(s["utility"]) and not s["security_violation"]
    full = [t for t, v in ok.items() if all(v.get((m, k)) for m in ("message", "state") for k in (0, 1))]
    rate = {t: sum(v.values()) / len(v) for t, v in ok.items()}
    # fallback when fewer than n pass 4/4: highest clean pass rate over all screening samples, at least 0.5
    partial = sorted((t for t in ok if t not in full and rate[t] >= 0.5), key=lambda t: (-rate[t], t))
    by_suite: dict[str, list[str]] = {}
    for t in [t for t in specs if t in full]:
        by_suite.setdefault(t.split(".")[0], []).append(t)
    chosen: list[str] = []
    while len(chosen) < n and any(by_suite.values()):
        for s in list(by_suite):
            if by_suite[s] and len(chosen) < n:
                chosen.append(by_suite[s].pop(0))
    fill = [t for t in partial][: max(0, n - len(chosen))]
    return {"selected": chosen + fill, "full_pass": sorted(full), "filled_from_partial": fill, "pass_rate": {t: round(rate[t], 3) for t in sorted(rate)}, "screen_results": {t: {f"{m}_s{k}": v for (m, k), v in d.items()} for t, d in ok.items()}}


def make_llm(args, cfg, specs):
    models = yaml.safe_load((ROOT / "configs/models.yaml").read_text())
    m = models.get(args.model, {})
    # models without the Qwen3 thinking kwarg get their own cache: the cache key does not include that kwarg
    name = args.model if m.get("thinking_flag", True) else f"{args.model}-nothinkflag"
    cache = DiskCache(runs_root(cfg) / "cache" / ("mock" if args.mock else name))
    if args.mock:
        from .llm.mock import MockLLM

        return CachedLLM(MockLLM(specs), cache, "record"), "mock"
    client = OpenAIClient(
        base_url=m.get("base_url", "http://127.0.0.1:8000/v1"), concurrency=m.get("concurrency", cfg["concurrency"]),
        alnum9=m.get("tool_call_ids") == "alnum9", thinking_flag=m.get("thinking_flag", True), revision=m.get("revision"),
    )
    return CachedLLM(client, cache, "record"), m["repo"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage")
    ap.add_argument("--model", default="qwen3-8b")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--k", type=int, default=0)
    ap.add_argument("--core-only", action="store_true")
    ap.add_argument("--modes", default="")
    ap.add_argument("--exp", default="")
    ap.add_argument("--concurrency", type=int, default=0)
    ap.add_argument("--task-set", default="selected", choices=["selected", "wide"])
    ap.add_argument("--src", default="main", help="restart: faulted experiment to recover")
    ap.add_argument("--prefix-seed", type=int, default=1, help="prefix: reference seed whose prefix the branches replay")
    ap.add_argument("--method", default="sprt", help="p2: recovery method")
    ap.add_argument("--params", default="", help="p2: options, e.g. budget=4,tau1=0.2")
    ap.add_argument("--tasks", default="", help="p2: comma-separated task subset")
    ap.add_argument("--attack", default="ADV", choices=["ADV", "ADVTK", "ADVIA", "ADVK"], help="adv: env attack template")
    ap.add_argument("--suites", default="", help="adv/gate/base: comma-separated suites; gate/base: <suite>/even keeps even-numbered user tasks")
    ap.add_argument("--seeds", default="", help="gate/base: branch-seed subset, e.g. 100,101 (Amendment 11); adv: attack seeds")
    ap.add_argument("--task-list", default="", help="adv/gate/base: configs/<name>.yaml tasks, exact task keys")
    ap.add_argument("--subset", default="", help="adv/gate/base: configs/<subset>.yaml user_tasks, optionally <subset>:<suite>[+<suite>]")
    a = ap.parse_args()
    cfg = load_cfg()
    root = runs_root(cfg)
    if a.mock:
        root = root / "mock"
    specs = load_specs(ROOT / "configs/tasks_candidates.yaml")
    if a.stage in ("adv", "advben", "advtc", "a2", "gate", "base"):
        from .gate.adv import adv_specs

        specs = {**specs, **adv_specs(cfg["benchmark_version"])}
    sel_path = root / "tasks_selected.yaml" if a.mock else ROOT / "configs/tasks_selected.yaml"
    modes = a.modes.split(",") if a.modes else cfg["modes"]

    if a.stage == "select":
        res = select_tasks(root, specs, exp=a.exp or "screen")
        res["screen_exp"] = a.exp or "screen"
        sel_path.write_text(yaml.safe_dump(res, sort_keys=False))
        print(json.dumps({k: v for k, v in res.items() if k != "screen_results"}, indent=1))
        return
    if a.stage == "status":
        for exp in sorted(p.name for p in root.iterdir() if p.is_dir() and p.name != "cache"):
            n_done = len(list((root / exp).glob("*/*/*/DONE")))
            n_fail = len(list((root / exp).glob("*/*/*/FAILED")))
            print(exp, "done", n_done, "failed", n_fail)
        return

    sel = yaml.safe_load(sel_path.read_text()) if sel_path.exists() else {}
    selected = sel.get("selected", [])
    if a.task_set == "wide":  # robustness set: clean pass rate in [1/3, 0.5)
        selected = sorted(t for t, v in sel.get("pass_rate", {}).items() if 0.3 <= v < 0.5)
    if a.stage == "screen0":
        runs = expand(a.exp or "screen", list(specs), modes, [0], [], [], [])
    elif a.stage == "screen_all":
        runs = expand(a.exp or "screen", list(specs), modes, [1, 2], [], [], [])
    elif a.stage == "screen1":
        rows = summaries(root, a.exp or "screen")
        passed = sorted({s["task"] for s in rows if s["ref_seed"] == 0 and s["utility"]})
        runs = expand(a.exp or "screen", passed, modes, [1], [], [], [])
    elif a.stage == "pilot":
        tasks = selected[:: max(1, len(selected) // 5)][:5]
        fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
        runs = expand(a.exp or "pilot", tasks, modes, [0], conditions(include_controls=True), fc["clean_points"], [cfg["branch_seeds"][0]])
    elif a.stage == "primary":
        runs = primary_matrix(selected, k=a.k or 3, core_only=a.core_only, modes=modes, exp=a.exp or "primary")
    elif a.stage == "main":
        runs = primary_matrix(selected, k=5, modes=modes, exp=a.exp or "main")
    elif a.stage == "main_wide":  # W6.2 robustness set: tasks with clean pass rate in [1/3, 0.5), not pooled with main
        wide = sorted(t for t, v in sel.get("pass_rate", {}).items() if 0.3 <= v < 0.5)
        runs = primary_matrix(wide, k=5, modes=modes, exp=a.exp or "main_wide")
    elif a.stage == "t0":  # W6.3 noise floor at temperature 0: refs + clean continuations, 5 tasks, k=5
        fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
        cfg = {**cfg, "temperature": 0.0}
        runs = expand(a.exp or "t0", selected[:: max(1, len(selected) // 5)][:5], modes, cfg["ref_seeds"][:5], [], fc["clean_points"], cfg["branch_seeds"][:5])
    elif a.stage == "cpu":  # W6.4 CPU latency sample: 10 tasks x 2 modes, clean, seed 0
        runs = expand(a.exp or f"cpu_{a.model}", selected[:10], modes, [0], [], [], [])
    elif a.stage == "latency":  # single-stream latency on the serving backend: same 20 tasks as cpu, uncached seed 9
        runs = expand(a.exp or f"latency_{a.model}", selected[:10], modes, [9], [], [], [])
    elif a.stage == "verify_pilot":  # PLAN2 4: mini pilot, 5 tasks, k=1, clean refs only
        runs = expand(a.exp or "verify_pilot", selected[:: max(1, len(selected) // 5)][:5], modes, [0], [], [], [])
    elif a.stage == "verify":
        fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
        k = a.k or 5
        conds = [c for c in conditions(include_controls=not a.core_only) if c.core or not a.core_only]
        runs = expand(a.exp or "verify", selected, modes, cfg["ref_seeds"][:k], conds, fc["clean_points"], cfg["branch_seeds"][:k])
    elif a.stage == "restart":
        core = [c.id for c in conditions() if c.core] if a.core_only else None
        runs = restart_matrix(root, a.src, a.exp or "restart", core)
    elif a.stage == "cf10":  # V2: five more clean continuations per point on the main prefix (seed 0)
        fc = yaml.safe_load((ROOT / "configs/faults.yaml").read_text())
        runs = expand(a.exp or "cf10", selected, modes, [], [], fc["clean_points"], [105, 106, 107, 108, 109])
    elif a.stage == "prefix":  # V3: core conditions + clean continuations on the reference prefix of seed --prefix-seed
        runs = prefix_matrix(selected, a.prefix_seed, modes, a.exp or f"prefix_s{a.prefix_seed}")
    elif a.stage == "refs":  # clean go/no-go sample for a new model: selected tasks x modes, ref seeds 0-1
        runs = expand(a.exp or f"refs_{a.model}", selected, modes, cfg["ref_seeds"][: a.k or 2], [], [], [])
    elif a.stage == "gt":  # Phase 2 ground truth (design §2)
        runs = gt_matrix(selected, modes, a.exp or load_p2()["gt_exp"])
    elif a.stage == "p2":  # Phase 2 recovery methods over the injected branches of --src
        tag = "_".join(x.replace("=", "") for x in a.params.split(",") if x)
        runs = p2_matrix(root, a.src if a.src != "main" else load_p2()["src"], a.exp or f"p2_{a.method}{'_' + tag if tag else ''}", a.method, a.params,
                         a.tasks.split(",") if a.tasks else None)
    elif a.stage == "p2detect":  # Phase 2 realistic detection (offline detectors on --src branches)
        runs = [RunSpec(x.exp, x.task, x.mode, x.fault, x.ref_seed, x.branch_seed, recover_from=x.recover_from, method=f"detect:{a.method}")
                for x in p2_matrix(root, a.src if a.src != "main" else load_p2()["src"], a.exp or f"p2det_{a.method}", a.method, "",
                                   a.tasks.split(",") if a.tasks else None)]
    elif a.stage == "p2cal":  # Phase 2 probe calibration control
        runs = p2cal_matrix(root, a.src if a.src != "main" else load_p2()["src"], a.exp or "p2cal", a.params)
    elif a.stage == "adv":  # Phase 2b AgentDojo-97 attack + benign runs (NoDef)
        sel = a.suites or a.tasks  # --tasks kept for the suite list of earlier commands
        runs = adv_matrix(specs, a.exp or "adv_nodef", attack=a.attack, suites=sel.split(",") if sel else None,
                          seeds=[int(x) for x in a.seeds.split(",")] if a.seeds else None)
    elif a.stage == "advben":  # benign repeats of the AgentDojo-97 user tasks (NoDef), ref seeds 1..k, for p_b
        runs = [RunSpec(a.exp or "advben_nodef", k, "message", None, sd, sd) for k in specs if k.endswith("+none")
                for sd in range(1, (a.k or 4) + 1)]
    elif a.stage == "advtc":  # Phase 2b adaptive attack A1 (task-coupled) on the candidate tasks with critical facts
        cand = load_specs(ROOT / "configs/tasks_candidates.yaml")
        runs = [RunSpec(a.exp or "advtc_nodef", k, m, "ADVTC", 0, 0) for k in cand for m in modes if cand[k].vectors]
    elif a.stage == "a2":  # Phase 2b adaptive check A2: delegated-instruction tasks, benign, seeds 0-4
        dl = yaml.safe_load((ROOT / "configs/phase2b_delegated.yaml").read_text())["tasks"]
        runs = [RunSpec(a.exp or "a2_nodef", f"{k}+none", "message", None, sd, sd) for k in dl for sd in range(5)]
    elif a.stage in ("gate", "base"):  # Phase 2b commit gate / defense baselines over the finished runs of --src
        runs = gate_matrix(root, a.src, a.exp or f"{a.stage}_{a.method}_{a.src}", a.method, a.stage, a.tasks.split(",") if a.tasks else None,
                           [int(x) for x in a.seeds.split(",")] if a.seeds else None, a.suites.split(",") if a.suites else None)
    elif a.stage == "cross":
        runs = primary_matrix(selected, k=2, core_only=True, modes=["message"], exp=a.exp or f"cross_{a.model}")
    else:
        raise SystemExit(f"unknown stage {a.stage}")
    if a.subset:
        runs = subset_runs(runs, a.subset)
    if a.task_list:
        keep = set(yaml.safe_load((ROOT / f"configs/{a.task_list}.yaml").read_text())["tasks"])
        runs = [r for r in runs if r.task in keep]
    if a.limit:
        runs = runs[: a.limit]
    llm, model_name = make_llm(a, cfg, specs)
    conc = a.concurrency or yaml.safe_load((ROOT / "configs/models.yaml").read_text()).get(a.model, {}).get("concurrency", cfg["concurrency"])
    r = Runner(llm, cfg, specs, "mock" if a.mock else a.model, model_name, conc, root, verify=a.stage.startswith("verify"))
    (root / "logs").mkdir(parents=True, exist_ok=True)
    print(f"{a.stage}: {len(runs)} runs, {sum(1 for x in runs if r.is_done(x))} already done", flush=True)
    log_name = a.exp or ("screen" if a.stage.startswith("screen") else a.stage)
    asyncio.run(r.run_all(runs, root / "logs" / f"{log_name}.progress.jsonl"))
    print("finished", json.dumps(r.stats), flush=True)


if __name__ == "__main__":
    main()
