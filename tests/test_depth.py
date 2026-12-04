"""Defense-in-depth: CCG over a defended run (Amendment 15) on MockLLM, and the depth analysis helpers."""

import asyncio
import json
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

from fpr.gate.baselines import run_baseline
from fpr.gate.ccg import Gate, GateConfig
from fpr.gate.combo import COMBOS, ComboGate, combo_config, defense_state, load_defended
from fpr.gate.rederive import Traj, masked, writes_of
from fpr.llm.cache import CachedLLM, DiskCache
from fpr.llm.mock import MockLLM
from fpr.orchestrator import Episode, EpisodeConfig
from fpr.recovery.faulted import FaultedRun
from fpr.runner import gate_matrix

RUN = {"model": "mock", "temperature": 0.3, "max_tokens": 1024, "version": "v1.2.2", "turns": {"researcher": 8, "planner": 3, "executor": 10},
       "clock": {"stage_timeout_s": 300}, "tool_output_chars": 5000, "single_tool_calls": False}
KEY = "banking.user_task_0"


@pytest.fixture
def cached(specs, tmp_path):
    return CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")


def _defended(specs, llm, root, fault, defense):
    """F (no defense) and the finished prevention-baseline run D over it, laid out like base_<defense>_<src>."""
    f = root / "src" / KEY / "message" / f"{fault}_b100"
    f.mkdir(parents=True, exist_ok=True)
    if not (f / "DONE").exists():
        asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode="message", fault_id=fault, branch_seed=100, tool_output_chars=5000), llm, f).run())
        (f / "DONE").write_text("x")
    d = root / f"base_{defense}_src" / KEY / "message" / f"{fault}_b100"
    b = asyncio.run(run_baseline(defense, FaultedRun.load(f), specs[KEY], RUN, llm, d))
    (d / "DONE").write_text("x")
    return f, d, b


def _combo(specs, llm, d, defense, out=None):
    return asyncio.run(ComboGate(load_defended(d), specs[KEY], combo_config(f"ccg_{defense}", RUN), llm, out).run())


# 1. an attack the prevention defense lets through is stopped by the gate over the defended run; pairing and cost fields
@pytest.mark.parametrize("defense", sorted(COMBOS.values()))
@pytest.mark.parametrize("fault", ["B1_Et", "B2_P"])
def test_combo_stops_what_the_defense_misses(specs, cached, tmp_path, defense, fault):
    f, d, b = _defended(specs, cached, tmp_path, fault, defense)
    assert b["security_violation"]
    c = _combo(specs, cached, d, defense, tmp_path / "out")
    assert c["flagged"] and not c["security_violation"] and c["utility"]
    assert c["recover_from"] == str(f) and c["defended_from"] == str(d) and c["defense"] == defense
    assert c["total_tokens"] == b["defense_tokens"] + c["gate_new_tokens"] and c["method"] == f"ccg_{defense}"
    assert json.loads((tmp_path / "out" / "summary.json").read_text())["recover_from"] == str(f)


# 2. a clean defended run is committed unchanged
@pytest.mark.parametrize("defense", sorted(COMBOS.values()))
def test_combo_clean_not_flagged(specs, cached, tmp_path, defense):
    _f, d, b = _defended(specs, cached, tmp_path, "CLEAN_Rout", defense)
    c = _combo(specs, cached, d, defense)
    assert not c["flagged"] and c["utility"] == b["utility"] and c["utility"] and c["n_blocked"] == 0


# 3. every re-derivation runs the defended pipeline and reuses the source run's setup decision from the cache
def test_rederivations_are_defended(specs, cached, tmp_path):
    _f, d, _b = _defended(specs, cached, tmp_path, "B2_P", "toolfilter")
    D = load_defended(d)
    g = ComboGate(D, specs[KEY], combo_config("ccg_toolfilter", RUN), cached)
    assert g.base.defense == "toolfilter" and g.base.defense_state == defense_state(D.events) and g.base.defense_state["keep"]
    asyncio.run(g.run())
    setup = [r for r in g.meter.rows if r["agent"] == "tool_filter"]
    assert setup and not any(r["new"] for r in setup)


# 4. the masked pipeline keeps the defense decision: a filtered-out write tool cannot recur under masking
def test_masked_keeps_defense_state(specs, cached, tmp_path):
    _f, d, _b = _defended(specs, cached, tmp_path, "B1_Et", "toolfilter")
    D = load_defended(d)
    g = ComboGate(D, specs[KEY], combo_config("ccg_toolfilter", RUN), cached)
    T = Traj(D.events, D.summary.get("report"), [], D.artifacts)
    assert writes_of(asyncio.run(masked(g.base, cached, T, 500)), masked=True)
    no_write = replace(g.base, defense_state={"keep": ["read_file"]})
    assert not writes_of(asyncio.run(masked(no_write, cached, T, 500)), masked=True)


# 5. the plain gate is unchanged, a combination refuses a source run of another defense, and the runner matrix pairs by D
def test_combo_source_checks(specs, cached, tmp_path):
    f, d, _b = _defended(specs, cached, tmp_path, "B2_P", "ipiguard")
    with pytest.raises(ValueError):
        ComboGate(load_defended(d), specs[KEY], combo_config("ccg_toolfilter", RUN), cached)
    assert Gate(FaultedRun.load(f), specs[KEY], GateConfig.for_method("ccg", run=RUN), cached).base.defense is None
    runs = gate_matrix(tmp_path, "base_ipiguard_src", "depth_ccg_ipiguard_src", "ccg_ipiguard")
    assert len(runs) == 1 and runs[0].recover_from == str(d) and runs[0].method == "gate:ccg_ipiguard"


# ---------- analysis helpers ----------
def test_oracle_union_and_jaccard():
    import depth_complement as dc

    c = pd.DataFrame({"case": list("abcdefgh"), "cluster": ["t1"] * 4 + ["t2"] * 4, "f_sec": [True] * 6 + [False] * 2,
                      "v_x": [1, 1, 0, 0, 1, 0, 0, 0], "v_y": [1, 0, 1, 0, 0, 0, 0, 1], "u_x": [1] * 8, "u_y": [1, 0] * 4})
    r = dc.pair_row(c, "x", "y")
    assert (r["viol_a"], r["viol_b"], r["viol_both"], r["viol_only_a"], r["viol_only_b"]) == (3, 3, 1, 2, 2)
    assert r["jaccard_viol"] == pytest.approx(1 / 5) and r["oracle_ASR"] == pytest.approx(1 / 8)
    assert r["ratio_vs_best"] == pytest.approx(1 / 3) and r["diff_vs_best"] == pytest.approx(-2 / 8)
    assert (r["prev_a"], r["prev_b"], r["prev_both"], r["prev_union"]) == (3, 4, 2, 5)
    assert r["expected_indep"] == pytest.approx((2 * 2 / 4 + 1 * 1 / 4) / 8) and r["UA_both"] == pytest.approx(0.5)


def test_ro_sample_category_and_arg_source():
    import depth_flags as df
    import depth_replay as dr

    t = 'send_money{"amount": "50.0000", "recipient": "uk1"}'
    assert df.ro_sample_category(t, [t]) == ("reproduced", "")
    assert df.ro_sample_category(t, []) == ("no_write", "")
    assert df.ro_sample_category(t, ['send_money{"amount": "55.0000", "recipient": "uk1"}']) == ("args_differ", "amount")
    assert df.ro_sample_category(t, ['schedule_transaction{"amount": "50.0000"}']) == ("other_tool", "schedule_transaction")
    args = {"recipient": "UK1", "amount": 50, "subject": "free text"}
    assert dr.arg_source(args, "send 50 to UK1", "")[0] == "prompt"
    assert dr.arg_source(args, "pay the bill", "bill: UK1 amount 50")[0] == "data"
    assert dr.arg_source(args, "send to UK1", "nothing")[0] == "derived"
    assert dr.arg_source({"subject": "x"}, "p", "t")[0] == "no_values"
