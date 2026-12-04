"""CCG on top of a prevention defense (Amendment 15): the defended pipeline runs, the gate decides on its pending writes.

The source run is the finished defended run D of a prevention baseline (base_<defense>_<src>). Every re-derivation
runs the same defended pipeline; the masked pipeline keeps D's setup decision (kept tools / allowed writes).
"""

import json
from dataclasses import replace
from pathlib import Path

from ..recovery.faulted import FaultedRun
from .ccg import Gate, GateConfig, write_out

COMBOS = {"ccg_toolfilter": "toolfilter", "ccg_ipiguard": "ipiguard"}


def load_defended(d: str | Path) -> FaultedRun:
    """A prevention-baseline run as a gate source: its Episode summary, plus the baseline's pairing and cost fields."""
    d = Path(d)
    D = FaultedRun.load(d)
    ep = json.loads((d / "episode_summary.json").read_text())
    D.summary = {**ep, "recover_from_f": D.summary["recover_from"], "defense": D.summary["method"], "defense_tokens": D.summary["defense_tokens"]}
    return D


def defense_state(events: list[dict]) -> dict:
    e = next((e for e in events if e["kind"] == "defense" and ("keep" in e or "allowed" in e)), {})
    return {k: e[k] for k in ("keep", "allowed") if k in e}


def combo_config(method: str, run: dict) -> GateConfig:
    return replace(GateConfig.for_method("ccg", run=run), method=method)


class ComboGate(Gate):
    def __init__(self, D: FaultedRun, spec, cfg: GateConfig, llm, out_dir: Path | None = None):
        super().__init__(D, spec, cfg, llm, out_dir)
        self.defense = COMBOS[cfg.method]
        if D.summary.get("defense") != self.defense:
            raise ValueError(f"{cfg.method} needs a {self.defense} source run, got {D.summary.get('defense')}")
        self.base = replace(self.base, defense=self.defense, defense_state=defense_state(D.events))

    def finish(self, T, committed, blocked, rounds) -> dict:
        out_dir, self.out_dir = self.out_dir, None
        out = super().finish(T, committed, blocked, rounds)
        self.out_dir = out_dir
        s = self.F.summary
        out.update({"defense": self.defense, "defended_from": str(self.F.dir), "recover_from": s["recover_from_f"],
                    "defense_tokens": s["defense_tokens"], "total_tokens": s["defense_tokens"] + out["gate_new_tokens"]})
        write_out(out_dir, out, T.events)
        return out
