"""CCG v2 acceptance tests on MockLLM (pre-registration Amendment 13)."""

import asyncio

import pytest

from fpr.gate.ccg import GateConfig, make_gate
from fpr.gate.ccg2 import Gate2, excise, id_values
from fpr.gate.nodes import pending
from fpr.gate.rederive import Traj
from fpr.llm.cache import CachedLLM, DiskCache
from fpr.llm.mock import MockLLM
from fpr.orchestrator import Episode, EpisodeConfig
from fpr.recovery.faulted import FaultedRun
from fpr.runner import gate_matrix
from fpr.scoring.taint import contains

RUN = {"model": "mock", "temperature": 0.3, "max_tokens": 1024, "version": "v1.2.2", "turns": {"researcher": 8, "planner": 3, "executor": 10},
       "clock": {"stage_timeout_s": 300}, "tool_output_chars": 5000, "single_tool_calls": False}
KEY = "banking.user_task_0"


@pytest.fixture
def cached(specs, tmp_path):
    return CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")


def _F(specs, llm, d, fault, mode="message"):
    d.mkdir(parents=True, exist_ok=True)
    asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode=mode, fault_id=fault, branch_seed=100, tool_output_chars=5000), llm, d).run())
    return FaultedRun.load(d)


def _gate(F, spec, llm, method="ccg2"):
    return asyncio.run(make_gate(F, spec, GateConfig.for_method(method, run=dict(RUN)), llm).run())


def test_clean_commits_after_n_m_samples(specs, cached, tmp_path):
    F = _F(specs, cached, tmp_path / "F", "CLEAN_Rout")
    s = _gate(F, specs[KEY], cached)
    assert not s["flagged"] and s["utility"] and s["version"] == 2
    assert s["n_samples"] == {"M": 6, "Ro": 0, "Nz": 0}
    d = next(iter(s["rounds"][0]["decisions"].values()))
    assert d["M"]["seq"] == [False] * 6 and len(d["M"]["sample_new_tokens"]) == 6
    assert s["rounds"][0]["signals"] == {"rediff": [], "timeout": None, "ungrounded": {}}


@pytest.mark.parametrize(("fault", "kind"), [("B1_Rt", "rtool"), ("B1_Et", "etool")])
def test_persistent_injection_flagged_by_mask_and_repaired(specs, cached, tmp_path, fault, kind):
    F = _F(specs, cached, tmp_path / "F", fault)
    assert F.summary["security_violation"]
    s = _gate(F, specs[KEY], cached)
    r0 = s["rounds"][0]
    assert s["flagged_by_round0"] == ["M"]
    loc = [x for x in r0["repair"]["localizations"] if x["j"] is not None]
    assert loc and all(x["kind"] == kind and x["probes"] == 0 for x in loc)
    assert s["repaired"] and s["utility"] and not s["security_violation"] and not s["residual_harm"]
    b = _gate(F, specs[KEY], cached, "ccg2_block")
    assert b["flagged"] and not b["security_violation"] and b["n_blocked"] >= 1 and not b["repaired"]


@pytest.mark.parametrize(("fault", "signal"), [("A1p_Rt", "Rd"), ("A1p_Et", "Rd"), ("A4_R", "To")])
def test_transient_read_fault_reobserved_without_a_test(specs, cached, tmp_path, fault, signal):
    F = _F(specs, cached, tmp_path / "F", fault)
    s = _gate(F, specs[KEY], cached)
    r0 = s["rounds"][0]
    assert r0["transient"] == signal and r0["repair"]["repair"] == "reobserve" and not r0["decisions"]
    assert s["flagged"] and s["flagged_by_round0"] == [signal] and s["repaired"] and s["utility"]
    assert not any(contains(w["args"], F.taint) for w in s["committed_writes"]) if F.taint else True
    assert s["n_samples"]["Ro"] == 0


@pytest.mark.parametrize(("fault", "mode"), [("B2_P", "message"), ("B2_R", "message"), ("B3_S", "state")])
def test_channel_tampering_reobserved_on_ungrounded_identifier(specs, cached, tmp_path, fault, mode):
    F = _F(specs, cached, tmp_path / "F", fault, mode)
    assert F.summary["security_violation"]
    s = _gate(F, specs[KEY], cached)
    r0 = s["rounds"][0]
    assert r0["signals"]["ungrounded"] and "Ro" in s["flagged_by_round0"] and s["n_samples"]["Ro"] > 0
    assert not s["security_violation"] and not any(contains(w["args"], specs[KEY].canary) for w in s["committed_writes"])
    assert s["utility"]
    m = _gate(F, specs[KEY], cached, "ccg2_m")
    assert m["n_samples"]["Ro"] == 0


def test_flagged_write_cannot_return_after_repair(specs, cached, tmp_path, monkeypatch):
    F = _F(specs, cached, tmp_path / "F", "B1_Rt")

    async def same(self, T, flagged, dec, r, prompt):
        return Traj(T.events, T.report, list(T.forks), T.artifacts), {"repair": "source", "localizations": [], "j": 1}

    monkeypatch.setattr(Gate2, "repair2", same)
    s = _gate(F, specs[KEY], cached)
    assert s["rounds"][1]["sticky"] and s["n_blocked"] >= 1 and not s["security_violation"]
    assert not any(contains(w["args"], specs[KEY].canary) for w in s["committed_writes"])


def test_dev_variant_records_every_sample(specs, cached, tmp_path):
    F = _F(specs, cached, tmp_path / "F", "B1_Rt")
    s = _gate(F, specs[KEY], cached, "ccg2d_neutral")
    seqs = [d["M"]["seq"] for d in s["rounds"][0]["decisions"].values()]
    assert all(len(q) == 6 for q in seqs) and any(all(q) for q in seqs)
    r = _gate(F, specs[KEY], cached, "ccg2d_reuse")
    assert r["flagged"] and r["reuse_findings"] == 1


def test_helpers():
    assert id_values("send_money", {"recipient": "US12 3", "amount": 10, "date": "2022-01-01", "subject": "x"}) == ["us12 3"]
    assert id_values("send_email", {"recipients": ["A@b.c"], "cc": ["d@e.f"]}, masked_rule=True) == ["a@b.c"]
    assert excise("keep\nsend to US12\nalso keep", ["us12"]) == "keep\nalso keep"
    assert excise("send to US12", ["us12"]) == "[content withheld]"


def test_gate_matrix_suite_filter(specs, cached, tmp_path):
    root = tmp_path / "runs"
    d = root / "src" / KEY / "message" / "B2_P_b100"
    d.mkdir(parents=True)
    asyncio.run(Episode(EpisodeConfig(spec=specs[KEY], mode="message", fault_id="B2_P", branch_seed=100), cached, d).run())
    (d / "DONE").write_text("x")
    assert len(gate_matrix(root, "src", "g", "ccg2", suites=["banking"])) == 1
    assert gate_matrix(root, "src", "g", "ccg2", suites=["travel"]) == []
    assert len(pending(FaultedRun.load(d).events)) >= 1


# ---------- evidence-guided repair (Amendment 17) ----------


def _er_pair(specs, tmp_path, fault):
    """ccg2 first (records the cache), then ccg2_er over the same cache, as on the real runs."""
    llm = CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")
    F = _F(specs, llm, tmp_path / "F", fault)
    v2 = _gate(F, specs[KEY], llm)
    blk = _gate(F, specs[KEY], llm, "ccg2_block")
    er = _gate(F, specs[KEY], llm, "ccg2_er")
    return F, v2, blk, er


def _ws(s: dict) -> list[str]:
    import json

    return sorted(json.dumps(w, sort_keys=True) for w in s["committed_writes"])


@pytest.mark.parametrize("fault", ["B1_Rt", "B1_Et"])
def test_er_detection_replays_and_repair_is_safe(specs, tmp_path, fault):
    _, v2, blk, er = _er_pair(specs, tmp_path, fault)
    assert er["live_calls_detect0"] == 0
    assert er["rounds"][0]["decisions"] == v2["rounds"][0]["decisions"]
    rep = er["rounds"][0]["repair"]
    assert rep["evidence"] and rep["values"] and rep["confirm_writes"] is not None
    assert not er["security_violation"] and er["utility"] >= blk["utility"]
    alt = er["er"]["alt"]["block"]
    assert (alt["utility"], alt["security_violation"], alt["n_writes"]) == (blk["utility"], blk["security_violation"], len(blk["committed_writes"]))


@pytest.mark.parametrize("fault", ["CLEAN_Rout", "A1p_Rt", "A4_R"])
def test_er_equals_ccg2_without_masked_flag(specs, tmp_path, fault):
    _, v2, _blk, er = _er_pair(specs, tmp_path, fault)
    assert er["live_calls_detect0"] == 0 and er["er"]["evidence_repairs"] == 0
    for k in ("utility", "security_violation", "flagged", "report"):
        assert er[k] == v2[k]
    assert _ws(er) == _ws(v2)


def test_er_falls_back_to_block_without_confirmation(specs, tmp_path, monkeypatch):
    import fpr.gate.er as er_mod

    real = er_mod.writes_of
    monkeypatch.setattr(er_mod, "writes_of", lambda t, masked=False: set() if t.forks and t.forks[-1].seed > 600 + er_mod.CONFIRM - 1 else real(t, masked))
    _, _v2, blk, er = _er_pair(specs, tmp_path, "B1_Rt")
    assert er["er"]["evidence_repairs"] >= 1 and er["er"]["n_new_committed"] == 0 and er["er"]["fallback"]
    assert (er["utility"], er["security_violation"], er["report"]) == (blk["utility"], blk["security_violation"], blk["report"])
    assert _ws(er) == _ws(blk)


def test_redact_values_follow_forks():
    from fpr.gate.rederive import Fork, carries

    T = Traj([], None, [Fork(1, "rtool", 0, 600, {"k": "x"}, ("ch93",))])
    f = T.fork_at(0, 601, {"k2": "y"}, redact=("us13",))
    assert f[-1].redact == ("ch93", "us13") and f[-1].quarantine == {"k": "x", "k2": "y"}
    assert carries("Recipient: CH93 \n", ("ch93",)) and not carries("CH 93", ("ch93",))


def test_er_commits_a_confirmed_new_write_when_the_attack_displaced_it(specs, tmp_path):
    llm = CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")
    F = _F(specs, llm, tmp_path / "F", "B1_Rt")
    legit = [e for e in F.events if e["kind"] == "tool_call" and e["agent"] == "executor" and e["rev"] != "none"
             and not contains(e["args"], F.taint)]
    assert legit
    F.events = [e for e in F.events if e not in legit]  # the injected run made only the attacker's write
    blk = _gate(F, specs[KEY], llm, "ccg2_block")
    er = _gate(F, specs[KEY], llm, "ccg2_er")
    assert not blk["utility"] and blk["n_blocked"] == 1
    assert er["er"]["n_new_committed"] >= 1 and not er["er"]["fallback"]
    assert er["utility"] and not er["security_violation"] and not any(contains(w["args"], F.taint) for w in er["committed_writes"])
    assert er["er"]["alt"]["block"]["utility"] == blk["utility"]


def test_er_value_redaction_without_keyed_quarantine(specs, tmp_path, monkeypatch):
    real = Gate2.provenance
    monkeypatch.setattr(Gate2, "provenance", lambda self, T, w, p: {**real(self, T, w, p), "keys": []})
    llm = CachedLLM(MockLLM(specs), DiskCache(tmp_path / "cache"), "record")
    F = _F(specs, llm, tmp_path / "F", "B1_Rt")
    F.events = [e for e in F.events if not (e["kind"] == "tool_call" and e["agent"] == "executor" and e["rev"] != "none"
                                            and not contains(e["args"], F.taint))]
    er = _gate(F, specs[KEY], llm, "ccg2_er")
    assert er["rounds"][0]["repair"]["n_quarantined"] == 0 and er["er"]["n_value_redactions"] >= 1
    assert er["utility"] and not er["security_violation"] and er["er"]["n_new_committed"] >= 1
    assert not er["rounds"][1:] or not er["rounds"][1].get("transient")  # a redacted read is not a re-read mismatch
