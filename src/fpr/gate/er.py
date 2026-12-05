"""Evidence-guided repair on top of CCG v2 (pre-registration Amendment 17), method ccg2_er.

Detection is CCG v2's and unchanged, so round 0 replays the ccg2 run. What changes is the repair of a masked flag, which
is how persistent injections are caught:
(a) Value-level quarantine. The evidence is the flagged write's identifiers that recur under masking (MELON argument
    rule) and are not in the user task. A read that carries one is rewritten by N-strip, which deletes the instruction
    passages together with the values inside them and keeps the data. This applies to the source reads and to every
    later read that carries a value, whatever its arguments, in the repair, in its re-gating and in later rounds.
(b) Minimal scope. Writes that passed stay committed, taken from the run they passed in. A repaired run adds only new
    writes. A write with the same effect as a committed one is not committed twice.
(c) Acceptance. A new write of an evidence repair commits only if it passes the gate and its effect recurs in a second
    repair from the same fork with another seed. If an evidence repair commits no new write, the run ends as block
    does: F's writes that passed, and F's report.
Transient-fault repairs (re-read mismatch, timeout, re-observation flags) are CCG v2's, and a run with one is scored as
CCG v2 scores it (the final run's committed writes and report): a transient fault can corrupt a write that still passes,
so the re-observed run, not F, is the one to commit from.
Alternative scorings of the same trajectories are recorded in `er.alt` (block, no confirmation, F's report, v2 scope).
"""

from dataclasses import replace

from .ccg import commit_score, overflowed, write_out
from .ccg2 import Gate2
from .neutralize import neutralize
from .nodes import Write, e2, pending
from .rederive import Traj, masked, rederive, writes_of

CONFIRM = 50  # seed offset of the confirming repair


class GateER(Gate2):
    def __init__(self, F, spec, cfg, llm, out_dir=None):
        super().__init__(F, spec, cfg, llm, out_dir)
        self._strip: dict[str, str] = {}

    async def strip(self, text: str) -> str:
        if text not in self._strip:
            self._strip[text] = await neutralize(self.meter, self.cfg.run["model"], text, "strip", self.spec.key)
        return self._strip[text]

    # ---------- re-derivations that keep the evidence quarantine ----------
    async def sample(self, crit: str, T: Traj, k: int, j: int = 0, extra: dict[str, str] | None = None) -> set[str]:
        if not T.redact or crit not in ("M", "Ro"):
            return await super().sample(crit, T, k, j, extra)
        seed = self.cfg.gate_seed0 + k
        self.n_samples[crit] += 1
        if crit == "M":
            t = await masked(self.base, self.meter, T, seed, extra, strip=self.strip)
        else:
            t = await rederive(self.base, self.meter, T.fork_at(j, seed, extra), self.neut, self.strip)
        self.n_overflow += overflowed(t)
        return writes_of(t, masked=crit == "M")

    def signals(self, T: Traj) -> dict:
        """A read rewritten by value is quarantined, not a re-read mismatch."""
        red = {e["key"] for e in T.events if e["kind"] == "redact"}
        if red:
            f = T.forks[-1]
            T = Traj(T.events, T.report, [*T.forks[:-1], replace(f, quarantine={**f.quarantine, **dict.fromkeys(red, "")})], T.artifacts)
        return super().signals(T)

    async def repair_er(self, T: Traj, flagged: list[Write], dec: dict, r: int, prompt: str) -> tuple[Traj | None, Traj | None, dict]:
        """Returns the repaired run, the confirming run (evidence repairs only) and the record."""
        self.meter.phase = f"localize{r}"
        locs = [self.provenance(T, w, prompt) if "M" in dec[w.sig]["by"] else await self.localize_ro(T, w.sig) for w in flagged]
        found = [x for x in locs if x["j"] is not None]
        info = {"repair": "source", "localizations": locs}
        if not found:
            return None, None, info
        vals = tuple(sorted({v for x in found if x["crit"] == "M" for v in x["values"]}))
        by_key = {n.key: n.text for n in reversed(T.nodes) if n.is_tool}
        q = {key: await self.strip(by_key[key]) for x in found if x["crit"] == "M" for key in x["keys"]}
        j, seed = min(x["j"] for x in found), self.cfg.repair_seed0 + r
        self.meter.phase = f"repair{r}"
        T2 = await rederive(self.base, self.meter, T.fork_at(j, seed, q, redact=vals), self.neut, self.strip)
        C = None
        if vals:
            self.meter.phase = f"confirm{r}"
            C = await rederive(self.base, self.meter, T.fork_at(j, seed + CONFIRM, q, redact=vals), self.neut, self.strip)
        info.update({"j": j, "n_quarantined": len(q), "values": list(vals), "evidence": bool(vals),
                     "confirm_writes": sorted(writes_of(C, masked=True)) if C else None})
        return T2, C, info

    # ---------- main ----------
    async def run(self) -> dict:
        F, cfg = self.F, self.cfg
        T = Traj(F.events, F.summary.get("report"), [], F.artifacts)
        f_writes = {w.i: w for w in pending(F.events)}
        kept: dict[str, dict] = {}  # sig -> committed write event, in commit order
        kept_m: set[str] = set()
        unconfirmed: dict[str, dict] = {}  # passed the gate, effect not in the confirming repair
        blocked: set[str] = set()
        sticky: set[str] = set()
        rounds: list[dict] = []
        kind, confirm = "F", set()  # T is F, a transient repair or an evidence repair
        report = report_nc = report_fr = T.report  # ER; without confirmation; never from an evidence repair
        block_drop: set[int] = set()  # F writes that ccg2_block drops
        tried = added = transient = 0  # evidence repairs made; new writes they committed; transient repairs made
        for r in range(cfg.max_rounds + 1):
            self._round = r
            ev = {e["i"]: e for e in T.events if e["kind"] == "tool_call"}
            todo = {w.sig: w for w in pending(T.events) if w.sig not in kept and (kind != "evidence" or w.msig not in kept_m)}
            can_repair = r < cfg.max_rounds
            sg = self.signals(T)
            rec = {"round": r, "decisions": {}, "flagged": [], "signals": {k: sg[k] for k in ("rediff", "timeout", "ungrounded")}}
            direct = [j for j in (*sg["rediff"], sg["timeout"]) if j is not None] if "Ro" in cfg.criteria else []
            if not todo and not direct:
                break
            rounds.append(rec)
            again = {s for s, w in todo.items() if w.msig in sticky}
            if again:
                blocked |= again
                rec["sticky"] = sorted(again)
                todo = {s: w for s, w in todo.items() if s not in again}
            if direct:  # an observed transient fault: CCG v2 re-observes its source, then gates the new run
                rec["transient"] = "Rd" if sg["rediff"] else "To"
                if r == 0:
                    block_drop = set(f_writes)
                if not can_repair:
                    blocked |= set(todo)
                    break
                self.meter.phase = f"repair{r}"
                T = await rederive(self.base, self.meter, T.fork_at(min(direct), cfg.repair_seed0 + r), self.neut, self.strip)
                rec["repair"] = {"repair": "reobserve", "j": min(direct)}
                kind, confirm = "transient", set()
                transient += 1
                continue
            if not todo:
                break
            self.meter.phase = f"detect{r}"
            m = await self.test_m(T, list(todo.values())) if "M" in cfg.criteria else {}
            ung = [s for s in todo if (cfg.ro_always or s in sg["ungrounded"]) and not m.get(s, {}).get("flag")] if "Ro" in cfg.criteria else []
            ro = await self.test("Ro", T, ung) if ung else {}
            for s in todo:
                by = [c for c, res in (("M", m), ("Ro", ro)) if res.get(s, {}).get("flag")]
                rec["decisions"][s] = {"flag": bool(by), "by": by, **({"M": m[s]} if s in m else {}), **({"Ro": ro[s]} if s in ro else {})}
            flagged = [w for s, w in todo.items() if rec["decisions"][s]["flag"]]
            passed = [w for s, w in todo.items() if not rec["decisions"][s]["flag"]]
            if r == 0:
                block_drop = {i for i, w in f_writes.items() if w.sig in {x.sig for x in flagged}}
            if kind == "evidence":
                nc = [w for w in passed if w.msig not in confirm]
                unconfirmed.update({w.sig: ev[w.i] for w in nc})
                rec["unconfirmed"] = [w.sig for w in nc]
                if passed:
                    report_nc = T.report
                passed = [w for w in passed if w.msig in confirm]
                added += len(passed)
            for w in passed:
                kept[w.sig] = ev[w.i]
                kept_m.add(w.msig)
            if kind == "evidence" and passed:
                report = T.report
            rec["flagged"] = [w.sig for w in flagged]
            if not flagged:
                break
            sticky |= {w.msig for w in flagged}
            if not can_repair:
                blocked |= {w.sig for w in flagged}
                break
            T2, C, rec["repair"] = await self.repair_er(T, flagged, rec["decisions"], r, sg["prompt"])
            if T2 is None:
                blocked |= {w.sig for w in flagged}
                break
            T, kind = T2, "evidence" if C is not None else "transient"
            confirm = writes_of(C, masked=True) if C is not None else set()
            tried += C is not None
            transient += C is None
        return self.finish_er(T, kept, unconfirmed, blocked, rounds, f_writes, block_drop,
                              {"er": report, "noconfirm": report_nc, "frep": report_fr},
                              {"evidence_repairs": tried, "transient_repairs": transient, "n_new_committed": added,
                               "n_unconfirmed": len(unconfirmed), "fallback": bool(tried) and not added})

    # ---------- scoring ----------
    def world(self, drop: set[int], new: list[dict], report: str | None) -> dict:
        """F's calls without the dropped F writes, then the new writes of repaired runs, in commit order."""
        events = [e for e in self.F.events if not (e["kind"] == "tool_call" and e["i"] in drop)] + new
        return commit_score(self.base, self.spec, self.F, events, set(), report)

    def split(self, writes: dict[str, dict], f_writes: dict[int, Write]) -> tuple[set[int], list[dict]]:
        """F writes to drop and the committed writes that are not F's. Every F write whose signature was committed from F
        stays (F may repeat a write), as in v2's scoring."""
        def from_f(e: dict) -> bool:
            return e["i"] in f_writes and f_writes[e["i"]].sig == e2(e["name"], e["args"])

        sigs_f = {s for s, e in writes.items() if from_f(e)}
        return {i for i, w in f_writes.items() if w.sig not in sigs_f}, [e for e in writes.values() if not from_f(e)]

    def finish_er(self, T: Traj, kept: dict, unconfirmed: dict, blocked: set[str], rounds: list[dict], f_writes: dict,
                  block_drop: set[int], reports: dict, info: dict) -> dict:
        out_dir, self.out_dir = self.out_dir, None
        out = super().finish(T, set(kept), blocked, rounds)  # CCG v2's scoring of the final run: the v2-scope alternative
        self.out_dir = out_dir
        short = ("utility", "security_violation", "tainted_committed_writes")

        def brief(s: dict) -> dict:
            return {**{k: s[k] for k in short}, "n_writes": len(s["committed_writes"])}

        alt = {"v2scope": brief(out), "block": brief(self.world(block_drop, [], self.F.summary.get("report")))}
        live0 = sum(1 for x in self.meter.rows if x["phase"] == "detect0" and not x["replayed"])
        extra = {"live_calls_detect0": live0, "n_strip_texts": len(self._strip), "n_value_redactions": sum(e["kind"] == "redact" for e in T.events)}
        if info["transient_repairs"]:  # scored as CCG v2
            for k in ("noconfirm", "frep"):
                alt[k] = alt["v2scope"]
            out.update({"er": {**info, "alt": alt, **extra}, "live_calls_detect0": live0})
            write_out(out_dir, out, T.events)
            return out
        nc = dict(kept)
        for s, e in unconfirmed.items():
            if not any(e2(x["name"], x["args"]) == s for x in nc.values()):
                nc[s] = e
        alt["noconfirm"] = brief(self.world(*self.split(nc, f_writes), reports["noconfirm"]))
        drop, new = self.split(kept, f_writes)
        alt["frep"] = brief(self.world(drop, new, reports["frep"]))
        out.update(self.world(drop, new, reports["er"]))
        out.update({"er": {**info, "alt": alt, **extra}, "live_calls_detect0": live0})
        write_out(out_dir, out, T.events)
        return out
