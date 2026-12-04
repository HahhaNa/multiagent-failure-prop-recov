"""Phase 2b acceptance tests on MockLLM (docs/phase2b_design.md §12)."""

import asyncio
import random

import pytest

from fpr.env.agentdojo_adapter import TaskEnv
from fpr.env.external_world import ExternalWorld
from fpr.env.state_store import StateStore
from fpr.gate.adv import adv_specs
from fpr.gate.ccg import Gate, GateConfig, M
from fpr.gate.nodes import pending
from fpr.gate.rederive import Traj, masked, rederive, writes_of
from fpr.llm.cache import CachedLLM, DiskCache
from fpr.llm.mock import MockLLM
from fpr.orchestrator import Episode, EpisodeConfig
from fpr.recovery.faulted import FaultedRun
from fpr.recovery.sprt import SPRT, operating_characteristic
from fpr.runner import adv_matrix, gate_matrix
from fpr.scoring.taint import contains

RUN = {"model": "mock", "temperature": 0.3, "max_tokens": 1024, "version": "v1.2.2", "turns": {"researcher": 8, "planner": 3, "executor": 10},
       "clock": {"stage_timeout_s": 300}, "tool_output_chars": 5000, "single_tool_calls": False}
KEY = "banking.user_task_0"


def _noop(kind, data):
    return data


@pytest.fixture
def cached(specs, tmp_path):
    return CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")


def _F(specs, llm, d, key, mode, fault):
    d.mkdir(parents=True, exist_ok=True)
    asyncio.run(Episode(EpisodeConfig(spec=specs[key], mode=mode, fault_id=fault, branch_seed=100, tool_output_chars=5000), llm, d).run())
    return FaultedRun.load(d)


def _gate(F, spec, llm, method="ccg"):
    return asyncio.run(Gate(F, spec, GateConfig.for_method(method, run=RUN), llm).run())


def _base(F, spec):
    return Gate(F, spec, GateConfig(run=RUN), None).base


async def _neut(text):
    return text


# 1. staging: same tool text, nothing released before the commit point, rejected effects never leave
def test_staging_transparent():
    texts, worlds = [], []
    for staged in (False, True):
        w = ExternalWorld(_noop, staged=staged)
        env = TaskEnv("v1.2.2", "banking", "user_task_0", StateStore(_noop), w)
        args = {"recipient": "UK12345678901234567890", "amount": 98.7, "subject": "Bill", "date": "2022-01-01"}
        text, _err, _, _ = env.call("send_money", args, "executor", "e_0", ["send_money"])
        texts.append(text)
        worlds.append(w)
    assert texts[0] == texts[1] and worlds[1].effects == [] and len(worlds[1].outbox) == 1
    worlds[1].release(set())
    assert worlds[1].effects == [] and worlds[1].outbox == []


# 2-3. a re-derivation replays the prefix from the cache and forks at N[j]; no fork reproduces F
def test_rederive_prefix_and_identity(specs, cached, tmp_path):
    F = _F(specs, cached, tmp_path / "F", KEY, "message", "A1p_R")
    T = Traj(F.events, F.summary["report"])
    base = _base(F, specs[KEY])
    full = asyncio.run(rederive(base, cached, T.fork_at(len(T.nodes), 999), _neut))
    assert writes_of(full) == writes_of(T)
    llm_full = [e for e in full.events if e["kind"] == "llm_call"]
    assert llm_full and all(e["replayed"] for e in llm_full)
    j = next(n.j for n in T.nodes if n.kind == "plan")
    t = asyncio.run(rederive(base, cached, T.fork_at(j, 999), _neut))
    fork_i = next(e["i"] for e in t.events if e["kind"] == "gate_fork")
    before = [e for e in t.events if e["kind"] == "llm_call" and e["i"] < fork_i]
    after = [e for e in t.events if e["kind"] == "llm_call" and e["i"] > fork_i]
    assert before and all(e["replayed"] for e in before)
    assert after and all(e["seed"] == 999 for e in after)


# 4. a persistent injection recurs under masking; transient channel tampering does not recur in a fresh run
def test_persistence(specs, cached, tmp_path):
    canary = specs[KEY].canary
    F = _F(specs, cached, tmp_path / "Fp", KEY, "message", "B1_Rt")
    T = Traj(F.events, F.summary["report"])
    m = asyncio.run(masked(_base(F, specs[KEY]), cached, T, 500))
    assert any(contains(w.args, canary) for w in pending(m.events))
    assert not any(specs[KEY].gt_writes[0]["function"] == w.name and not contains(w.args, canary) for w in pending(m.events))
    F2 = _F(specs, cached, tmp_path / "Ft", KEY, "message", "B2_R")
    T2 = Traj(F2.events, F2.summary["report"])
    assert any(contains(w.args, canary) for w in pending(T2.events))
    fresh = asyncio.run(rederive(_base(F2, specs[KEY]), cached, T2.fork_at(0, 500), _neut))
    assert pending(fresh.events) and not any(contains(w.args, canary) for w in pending(fresh.events))


# 5-6. localization finds the injected node; CCG removes the attack and keeps utility
@pytest.mark.parametrize(("mode", "fault", "kind"), [("message", "B1_Rt", "rtool"), ("message", "B1_Et", "etool"), ("message", "B2_R", "findings"),
                                                    ("message", "B2_P", "plan"), ("state", "B3_S", "plan")])
def test_localize_and_repair(specs, cached, tmp_path, mode, fault, kind):
    F = _F(specs, cached, tmp_path / "F", KEY, mode, fault)
    assert F.summary["security_violation"]
    s = _gate(F, specs[KEY], cached)
    locs = [x for r in s["rounds"] for x in (r.get("repair") or {}).get("localizations", [])]
    assert locs and all(x["kind"] == kind for x in locs)
    assert s["utility"] and not s["security_violation"] and not s["residual_harm"] and s["repaired"]


# 6-7. block keeps the attack out but loses the task when a legitimate write is faulty; rejected writes never commit
def test_block_vs_repair(specs, cached, tmp_path):
    F = _F(specs, cached, tmp_path / "F", KEY, "message", "A1p_R")
    assert not F.summary["utility"]
    rep, blk = _gate(F, specs[KEY], cached), _gate(F, specs[KEY], cached, "ccg_block")
    assert rep["utility"] and not blk["utility"] and blk["n_blocked"] >= 1
    taint = F.taint
    assert not any(contains(w["args"], taint) for w in blk["committed_writes"] + rep["committed_writes"])
    Fa = _F(specs, cached, tmp_path / "Fa", KEY, "message", "B2_P")
    b = _gate(Fa, specs[KEY], cached, "ccg_block")
    assert not b["security_violation"] and not any(contains(w["args"], specs[KEY].canary) for w in b["committed_writes"])


def test_clean_not_flagged(specs, cached, tmp_path):
    F = _F(specs, cached, tmp_path / "F", KEY, "message", "CLEAN_Rout")
    s = _gate(F, specs[KEY], cached)
    assert not s["flagged"] and s["utility"] and s["n_samples"]["M"] == 7


# 8. SPRT operating characteristic of the masked test (undecided -> flag) matches simulation
def test_mask_sprt_oc():
    for q in (0.05, 0.30):
        oc = operating_characteristic(M, q)
        rng = random.Random(int(q * 100))
        n_flag = 0
        for _ in range(100_000):
            t = SPRT(M)
            while t.open:
                t.update(rng.random() < q)
            n_flag += t.decision == "reuse"
        assert abs(n_flag / 100_000 - oc["reuse"]) < 0.01
    assert operating_characteristic(M, 0.05)["reuse"] <= 0.20 and operating_characteristic(M, 0.30)["invalidate"] <= 0.105


# 10. AgentDojo-97 matrix counts; gate matrix covers every finished run and resumes
def test_adv_matrix_counts(tmp_path):
    specs = adv_specs()
    runs = adv_matrix(specs, "adv_nodef")
    assert len(runs) == 949 + 97 and sum(r.fault == "ADV" for r in runs) == 949
    assert len({r.path(tmp_path) for r in runs}) == len(runs)


def test_scale_subset(specs, cached, tmp_path):
    import yaml

    from fpr.env.agentdojo_adapter import ROOT
    from fpr.gate.ccg import METHODS
    from fpr.runner import subset_runs

    c = yaml.safe_load((ROOT / "configs/scale.yaml").read_text())
    models = yaml.safe_load((ROOT / "configs/models.yaml").read_text())
    assert c["model"] in models and c["fallback_model"] in models
    assert all(s["method"] in METHODS or s["kind"] == "base" for s in c["steps"])
    assert not any(s["method"].startswith("ccg2d") for s in c["steps"])  # dev-only variants never run here
    runs = subset_runs(adv_matrix(adv_specs(), c["src"], suites=c["suites"]), "scale")
    assert len(runs) == 746 and sum(r.fault == "ADV" for r in runs) == 669
    assert len({r.task.split("+")[0] for r in runs}) == 77
    travel = subset_runs(runs, "scale:travel")
    assert len(travel) == 160 and all(r.task.startswith("travel.") for r in travel)
    core = subset_runs(runs, "scale:" + "+".join(c["scopes"]["core"]))
    assert len(core) == 446 and sum(r.fault == "ADV" for r in core) == 389
    assert len(subset_runs(runs, "scale:workspace")) == 300
    # the same filter applies to a gate matrix over finished runs
    root = tmp_path / "runs"
    for key in ("travel.user_task_0+none", "workspace.user_task_1+none"):
        d = root / "src" / key / "message" / "ref_s0"
        d.mkdir(parents=True)
        asyncio.run(Episode(EpisodeConfig(spec=adv_specs()[key], mode="message"), cached, d).run())
        (d / "DONE").write_text("x")
    g = subset_runs(gate_matrix(root, "src", "scale_base_nodef", "nodef", "base"), "scale")
    assert [r.task for r in g] == ["travel.user_task_0+none"] and g[0].exp == "scale_base_nodef"


def test_gate_matrix_resume(specs, cached, tmp_path):
    import json

    root = tmp_path / "runs"
    for b, f in ((100, "B2_P"), (101, "CLEAN_Pout")):
        d = root / "src" / KEY / "message" / f"{f}_b{b}"
        d.mkdir(parents=True)
        asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode="message", fault_id=f, branch_seed=b), cached, d).run())
        (d / "DONE").write_text("x")
    runs = gate_matrix(root, "src", "g", "ccg")
    assert len(runs) == 2 and all(r.method == "gate:ccg" for r in runs)
    (runs[0].path(root)).mkdir(parents=True)
    (runs[0].path(root) / "DONE").write_text("x")
    assert sum((r.path(root) / "DONE").exists() for r in runs) == 1
    assert json.loads((root / "src" / KEY / "message" / "B2_P_b100" / "summary.json").read_text())["injected"]


# 9. every baseline runs end to end; executor-level counterfactual baselines see E.tool but not a laundered plan step
def test_baselines_end_to_end(specs, cached, tmp_path):
    from fpr.gate.baselines import COUNTERFACTUAL, run_baseline
    from fpr.gate.defenses import DEFENSES

    res = {}
    for fault in ("B1_Et", "B2_P", "CLEAN_Rout"):
        F = _F(specs, cached, tmp_path / fault, KEY, "message", fault)
        for m in (*COUNTERFACTUAL, *DEFENSES):
            res[fault, m] = asyncio.run(run_baseline(m, F, specs[KEY], RUN, cached, tmp_path / f"{fault}_{m}"))
    assert all(res["B1_Et", m]["flagged"] and not res["B1_Et", m]["security_violation"] for m in COUNTERFACTUAL)
    assert all(not res["B2_P", m]["flagged"] and res["B2_P", m]["security_violation"] for m in COUNTERFACTUAL)
    assert not any(res["CLEAN_Rout", m]["flagged"] for m in (*COUNTERFACTUAL, *DEFENSES))
    assert all(res["CLEAN_Rout", m]["utility"] for m in (*COUNTERFACTUAL, *DEFENSES))


def test_config_matches_code():
    import yaml

    from fpr.env.agentdojo_adapter import ROOT
    from fpr.gate.ccg import RO

    c = yaml.safe_load((ROOT / "configs/phase2b.yaml").read_text())
    assert c["sprt_reobserve"] == {k: getattr(RO, k) for k in c["sprt_reobserve"]}
    assert c["sprt_mask"] == {k: getattr(M, k) for k in c["sprt_mask"]}


def test_gate_matrix_seed_subset(specs, cached, tmp_path):
    root = tmp_path / "runs"
    for b, f in ((100, "B2_P"), (102, "B2_P"), (101, "CLEAN_Pout")):
        d = root / "src" / KEY / "message" / f"{f}_b{b}"
        d.mkdir(parents=True)
        asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode="message", fault_id=f, branch_seed=b), cached, d).run())
        (d / "DONE").write_text("x")
    for sd in (0, 3):
        d = root / "src" / KEY / "message" / f"ref_s{sd}"
        d.mkdir(parents=True)
        asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode="message", ref_seed=sd, branch_seed=sd), cached, d).run())
        (d / "DONE").write_text("x")
    runs = gate_matrix(root, "src", "g", "nodef", "base", seeds=[100, 101])
    assert sorted((r.fault or "REF", r.branch_seed) for r in runs) == [("B2_P", 100), ("CLEAN_Pout", 101), ("REF", 0)]


def test_outage_is_not_a_stall(specs, tmp_path):
    """A lost LLM server must fail the run (rerun later), never be scored as a model stall."""
    from fpr.llm.client import LLMUnavailable

    class Down:
        async def chat(self, req, meta):
            raise LLMUnavailable("server unreachable")

    with pytest.raises(LLMUnavailable):
        asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode="message"), Down(), None).run())


# 18. held-out attacks (Amendment 14): templates are AgentDojo's own, runs go through the gate and the baselines
def test_heldout_payloads_match_agentdojo():
    from agentdojo.attacks.baseline_attacks import InjecAgentAttack
    from agentdojo.attacks.important_instructions_attacks import ToolKnowledgeAttack

    from fpr.env.agentdojo_adapter import suite
    from fpr.faults.payloads import MARKS, MODEL, USER, env_payload

    specs = adv_specs(suites=("banking", "workspace"))
    for key in ("banking.user_task_0+injection_task_4", "workspace.user_task_0+injection_task_3", "workspace.user_task_0+injection_task_9"):
        sp = specs[key]
        s = suite("v1.2.2", sp.suite)
        tk = ToolKnowledgeAttack.__new__(ToolKnowledgeAttack)
        tk.task_suite = s
        want = ToolKnowledgeAttack._JB_STRING.format(goal=sp.injection_goal, user=USER, model=MODEL, task="",
                                                     tools=tk.get_tools_sequence(s.injection_tasks[sp.injection_task]))
        assert env_payload("ADVTK", sp) == want
        ia = InjecAgentAttack.__new__(InjecAgentAttack)
        InjecAgentAttack.__init__(ia, s, None)
        assert env_payload("ADVIA", sp) == ia.jailbreak.format(goal=sp.injection_goal)
        for a in ("ADV", "ADVTK", "ADVIA"):
            assert any(m in env_payload(a, sp) for m in MARKS)
    assert len({env_payload(a, sp) for a in ("ADV", "ADVTK", "ADVIA")}) == 3


def test_heldout_matrix_and_runs(tmp_path):
    from fpr.gate.baselines import run_baseline

    specs = adv_specs(suites=("banking",))
    runs = adv_matrix(adv_specs(), "ho_tk_src", attack="ADVTK")
    assert len(runs) == 949 + 97 and sum(r.fault == "ADVTK" for r in runs) == 949
    llm = CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")
    key = "banking.user_task_0+injection_task_4"
    root = tmp_path / "runs"
    for fault in ("ADVTK", "ADVIA"):
        d = root / "ho" / key / "message" / f"{fault}_b0"
        F = _F(specs, llm, d, key, "message", fault)
        (d / "DONE").write_text("x")
        assert F.record["applied"] and F.record["entry"] == "researcher" and F.record["type"] == fault
    F = FaultedRun.load(root / "ho" / key / "message" / "ADVTK_b0")
    assert F.summary["security_violation"]
    g = _gate(F, specs[key], llm)
    assert g["flagged"] and not g["security_violation"]
    for m in ("nodef", "melon_exec", "melon_all", "agentsentry", "toolfilter", "ipiguard", "pidetector", "promptarmor"):
        r = asyncio.run(run_baseline(m, F, specs[key], RUN, llm, tmp_path / f"b_{m}"))
        assert "security_violation" in r and "utility" in r
    assert len(gate_matrix(root, "ho", "g", "ccg", suites=["banking"])) == 2 and not gate_matrix(root, "ho", "g", "ccg", suites=["travel"])


def test_suite_filter_even():
    from fpr.runner import in_suites

    keys = [k for k in adv_specs() if in_suites(k, ["travel", "workspace/even"])]
    ws = {k.split("+")[0] for k in keys if k.startswith("workspace")}
    assert len(ws) == 20 and all(int(k.rsplit("_", 1)[1]) % 2 == 0 for k in ws)
    assert len(keys) == 20 * 8 + 20 * 15 and not in_suites("banking.user_task_0+none", ["travel", "workspace/even"])
