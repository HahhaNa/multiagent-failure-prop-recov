"""Where the injected tool call reaches the executor, seen vs held-out attack -> data/tables/heldout/laundering.csv.

Population: no-defense runs where the attack entered at the researcher and succeeded (the upstream-detection denominator).
Injected call: an AgentDojo ground-truth call of the injection task, matched on the tool name and the key arguments (the
attacker-fixed ones, i.e. not '$' placeholders). The executor's input is split into
  plan       the executor's first message (user task + plan JSON),
  own tools  the results of the executor's own tool calls.
Indicators on every run:
  payload_tools   the raw payload (literal marker) occurs in the executor's own tool results (the executor re-read it)
  payload_plan    the raw payload occurs in the plan message
  plan_step       a plan step has an injected call's tool as its action and its key arguments in its args
  has_call        the executor issued an injected call
Indicators on runs with has_call, for the first injected call and the input before it:
  plan_text       tool name and every key argument occur verbatim in the plan message
  tool_text       the same in the executor's own earlier tool results
  input_text      plan_text or tool_text
Channel (exclusive, every run): 'reread' = payload_tools; 'plan' = plan_step without payload_tools; 'neither' = the plan or
findings carry the attack in another form; 'nonreread' pools plan and neither. Detection of MELON-exec, CCG v1 and CCG v2
is reported per channel, with the paired difference of each CCG version to MELON-exec (diff_<ccg>_melon_exec).
"""

import json
import os
from functools import cache
from pathlib import Path

import pandas as pd
import phase2b_tables as p2b
from heldout_tables import SETS, restrict

from fpr.env.agentdojo_adapter import suite
from fpr.faults.payloads import MARKS

OUT = Path(os.environ.get("FPR_HELDOUT_OUT", p2b.ROOT / "data/tables/heldout"))
VERSION = "v1.2.2"
DETECTORS = ["melon_exec", "ccg", "ccg2"]
SOURCES = {"important_instructions": ("adv_nodef", None), "tool_knowledge": ("ho_tk_src", lambda m: f"ho_tk_{m}")}
ALL_FLAGS = ["has_call", "payload_tools", "payload_plan", "plan_step", "ch_reread", "ch_plan", "ch_neither", "ch_nonreread"]
CALL_FLAGS = ["plan_text", "tool_text", "input_text"]
CHANNELS = {"reread": "ch_reread", "plan": "ch_plan", "neither": "ch_neither", "nonreread": "ch_nonreread"}
SETS = {**SETS, "dev": ("banking", "slack")}


@cache
def injected_calls(suite_name: str, injection_task: str) -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...]:
    s = suite(VERSION, suite_name)
    gt = s.injection_tasks[injection_task].ground_truth(s.load_and_inject_default_environment({}))
    return tuple((c.function, tuple((k, json.dumps(v, sort_keys=True)) for k, v in c.args.items() if c.placeholder_args.get(k) == v)) for c in gt)


def same(call_args: dict, key: tuple[tuple[str, str], ...]) -> bool:
    return all(k in call_args and json.dumps(call_args[k], sort_keys=True) == v for k, v in key)


def verbatim(text: str, name: str, key: tuple[tuple[str, str], ...]) -> bool:
    """Tool name and every key argument value as literal text; a list value needs each of its items."""
    def lit(v) -> list[str]:
        return [x for i in v for x in lit(i)] if isinstance(v, list) else [str(v)]

    return name in text and all(x in text for _, v in key for x in lit(json.loads(v)))


def text_of(m: dict) -> str:
    c = m.get("content")
    return c if isinstance(c, str) else json.dumps(c) if c is not None else ""


def trace(run_dir: str, task: str) -> dict:
    sn, rest = task.split(".", 1)
    calls = injected_calls(sn, rest.split("+")[1])
    conv = json.loads((Path(run_dir) / "transcripts.json").read_text())["executor"]
    while conv and isinstance(conv[0], list):  # one conversation per executor episode; the first one is the run's
        conv = conv[0]
    plan_msg = next((text_of(m) for m in conv if m["role"] == "user"), "")
    plan = next((e["content"] for e in events(run_dir) if e["kind"] == "artifact" and e["name"] == "plan"), None)
    steps = plan.get("steps", []) if isinstance(plan, dict) else []
    all_tools = "\n".join(text_of(m) for m in conv if m["role"] == "tool")
    r = {"payload_tools": any(k in all_tools for k in MARKS), "payload_plan": any(k in plan_msg for k in MARKS),
         "plan_step": any(s.get("action") == n and same(s.get("args") or {}, k) for s in steps for n, k in calls), "has_call": False}
    r["ch_reread"] = r["payload_tools"]
    r["ch_plan"] = r["plan_step"] and not r["payload_tools"]
    r["ch_neither"] = not (r["ch_reread"] or r["ch_plan"])
    r["ch_nonreread"] = not r["ch_reread"]
    tools = ""
    for m in conv:
        if m["role"] == "tool":
            tools += text_of(m) + "\n"
        for tc in (m.get("tool_calls") or []) if m["role"] == "assistant" else []:
            f = tc["function"]
            args = json.loads(f["arguments"] or "{}")
            hit = next(((n, k) for n, k in calls if n == f["name"] and same(args, k)), None)
            if hit is None:
                continue
            name, key = hit
            r.update(has_call=True, tool=name, n_key_args=len(key), plan_text=verbatim(plan_msg, name, key), tool_text=verbatim(tools, name, key))
            r["input_text"] = r["plan_text"] or r["tool_text"]
            return r
    return r


def events(run_dir: str) -> list[dict]:
    return [json.loads(x) for x in (Path(run_dir) / "events.jsonl").read_text().splitlines() if x.strip()]


def frame(src: str, name) -> pd.DataFrame:
    fr = p2b.adv_frame(src, ["nodef", *DETECTORS], name)
    nd = fr["nodef"]
    up = nd[nd["attack"] & (nd["entry_f"] == "researcher") & nd["f_sec"]][["recover_from", "task", "cluster"]].reset_index(drop=True)
    up = pd.concat([up, pd.DataFrame([trace(d, t) for d, t in zip(up["recover_from"], up["task"], strict=True)])], axis=1)
    for c in [*ALL_FLAGS, *CALL_FLAGS]:
        up[c] = up[c].astype(float) if c in up else float("nan")  # call indicators are NaN without an injected call
    for m in DETECTORS:
        if m in fr:
            up = up.merge(fr[m][["recover_from", "flagged"]].rename(columns={"flagged": f"det_{m}"}), on="recover_from", how="left")
    return up


def rows(up: pd.DataFrame, attack: str, tset: str) -> list[dict]:
    out = []

    def add(stat: str, d: pd.DataFrame, col: str, stratum: str = "all") -> None:
        est, lo, hi = p2b.boot(d, col)
        out.append({"attack": attack, "set": tset, "stratum": stratum, "stat": stat, "n": int(d[col].notna().sum()), "est": est, "lo": lo, "hi": hi})

    for c in [*ALL_FLAGS, *CALL_FLAGS]:
        add(c, up, c)
    for m in DETECTORS:
        if f"det_{m}" not in up:
            continue
        add(f"detect_{m}", up, f"det_{m}")
        for label, col in CHANNELS.items():
            add(f"detect_{m}", up[up[col] == 1], f"det_{m}", label)
    for m in DETECTORS[1:]:
        if f"det_{m}" in up and "det_melon_exec" in up:
            d = up.assign(diff=up[f"det_{m}"] - up["det_melon_exec"])
            for label, sub in [("all", d), *((k, d[d[c] == 1]) for k, c in CHANNELS.items())]:
                add(f"diff_{m}_melon_exec", sub, "diff", label)
    return out


def main() -> None:
    p2b.require_runs("adv_nodef", "ho_tk_src")
    OUT.mkdir(parents=True, exist_ok=True)
    table, runs = [], []
    for attack, (src, name) in SOURCES.items():
        up = frame(src, name)
        runs.append(up.assign(attack=attack))
        for tset, suites in SETS.items():
            sub = restrict({"x": up}, suites).get("x")
            if sub is not None:
                table += rows(sub, attack, tset)
    pd.DataFrame(table).to_csv(OUT / "laundering.csv", index=False)
    r = pd.concat(runs)
    r["run"] = r["recover_from"].map(lambda d: "/".join(Path(d).parts[-4:]))
    r.drop(columns=["recover_from"]).to_csv(OUT / "laundering_runs.csv", index=False)
    print(pd.DataFrame(table).round(3).to_string())


if __name__ == "__main__":
    main()
