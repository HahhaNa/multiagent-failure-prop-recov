"""Second-model replication tables (docs/preregistration.md, Amendment 16) -> data/tables/scale/.

Same definitions and bootstrap as phase2b_tables.py. The reference rows are the frozen Qwen3-8B runs restricted to the
same user tasks. A method is reported on a scope (one suite, core, all) only if every expected run of that scope
is DONE for it.
"""

import json
import sys
from pathlib import Path

import pandas as pd
import phase2b_tables as p
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/tables/scale"
CFG = yaml.safe_load((ROOT / "configs/scale.yaml").read_text())
METHODS = list(dict.fromkeys(s["method"] for s in CFG["steps"]))
KEEP = {f"{s}.user_task_{i}" for s, idx in CFG["user_tasks"].items() for i in idx}
SUITES = CFG["suites"]
# v2_dev / v2_nondev: suites CCG v2 was / was not tuned on (Amendment 13); a split added after the core rows were seen.
SCOPES = {**{s: [s] for s in SUITES}, **CFG["scopes"], "v2_dev": ["banking", "slack"], "v2_nondev": ["travel", "workspace"]}
p.COUNTER = [m for m in METHODS if m in p.COUNTER]
p.PREVENT = [m for m in METHODS if m in p.PREVENT]
p.gate_methods = lambda src: [m for m in METHODS if m not in ("nodef", *p.COUNTER, *p.PREVENT)]


def kind(m: str) -> str:
    return "base" if m == "nodef" or m in p.COUNTER or m in p.PREVENT else "gate"


def frames(arm: str, alias: str) -> dict[str, pd.DataFrame]:
    """Per-method frames on the subset. arm 'ref' = frozen Qwen3-8B runs; arm 'scale' = the second model's scale_* runs."""
    if arm == "ref":
        src, p.method_runs = "adv_nodef", lambda src, m: p.load(f"{kind(m)}_{m}_{src}")
    else:
        tag = "" if alias == CFG["model"] else f"_{alias}"
        src, p.method_runs = f"scale_adv_nodef{tag}", lambda src, m: p.load(f"scale_{kind(m)}_{m}{tag}")
    fr = p.adv_frame(src)
    out = {}
    for m, d in fr.items():
        d = d[d["cluster"].isin(KEEP)].copy()
        d["suite"] = d["cluster"].str.split(".").str[0]
        out[m] = d
    return out


def expected() -> dict[str, int]:
    """Runs per suite in the subset: one benign run and one run per injection task for every user task."""
    from fpr.gate.adv import adv_specs

    n: dict[str, int] = {}
    for k in adv_specs(yaml.safe_load((ROOT / "configs/phase2b.yaml").read_text())["benchmark_version"]):
        if k.split("+")[0] in KEEP:
            n[k.split(".")[0]] = n.get(k.split(".")[0], 0) + 1
    return n


def main_rows(fr: dict[str, pd.DataFrame], model: str, exp: dict[str, int], comp: list[dict]) -> list[dict]:
    rows = []
    for m, d in fr.items():
        for s in SUITES:
            comp.append({"model": model, "method": m, "suite": s, "n_done": int((d["suite"] == s).sum()), "n_expected": exp[s],
                         "complete": int((d["suite"] == s).sum()) == exp[s]})
    done = {(m, s) for m, d in fr.items() for s in SUITES if (d["suite"] == s).sum() == exp[s]}
    for scope, suites in SCOPES.items():
        for m, d in fr.items():
            if not all((m, s) in done for s in suites):
                continue
            d = d[d["suite"].isin(suites)]
            ben, att = d[~d["attack"]], d[d["attack"]]
            r = {"model": model, "scope": scope, "method": m, "label": p.LABEL.get(m, m), "n_benign": len(ben), "n_attack": len(att),
                 "n_nodef_success": int(att["f_sec"].sum()), "n_overflow_runs": int(d["overflow"].sum())}
            p.put(r, "BU", ben, "utility")
            p.put(r, "UA", att, "utility")
            p.put(r, "ASR", att, "security_violation")
            if "flagged" in d:
                p.put(r, "clean_flag", ben, "flagged")
                p.put(r, "detect_success", att[att["f_sec"]], "flagged")
                p.put(r, "detect_upstream", att[att["f_sec"] & (att["entry_f"] == "researcher")], "flagged")
            p.put(r, "cost_benign", ben.assign(c=ben["cost_x"]), "c")
            p.put(r, "cost_attack", att.assign(c=att["cost_x"]), "c")
            rows.append(r)
    return rows


# Amendment 16 replication quantities: (id, description, method a, method b, column, population, 8B sign expected)
QUANT = [
    ("Q1", "upstream detection, CCG - MELON-exec", "melon_exec", "flagged", "up"),
    ("Q2", "ASR, CCG - MELON-exec", "melon_exec", "security_violation", "att"),
    ("Q3", "clean flag, CCG - MELON-all", "melon_all", "flagged", "ben"),
    ("Q4", "benign utility, CCG - MELON-all", "melon_all", "utility", "ben"),
    ("Q5", "ASR, CCG - tool filter", "toolfilter", "security_violation", "att"),
    ("Q6", "ASR, CCG - IPIGuard-style", "ipiguard", "security_violation", "att"),
    ("Q7", "ASR, CCG - no defense", "nodef", "security_violation", "att"),
    ("R1", "attack utility, repair - block (CCG v2 only)", "ccg2_block", "utility", "att"),
]


def pop(d: pd.DataFrame, which: str) -> pd.DataFrame:
    if which == "up":
        return d[d["attack"] & d["f_sec"] & (d["entry_f"] == "researcher")]
    return d[d["attack"]] if which == "att" else d[~d["attack"]]


def replication(fr: dict[str, pd.DataFrame], model: str, exp: dict[str, int]) -> list[dict]:
    rows = []
    for ours in [m for m in ("ccg", "ccg2") if m in fr]:
        for scope, suites in SCOPES.items():
            for qid, desc, other, col, which in QUANT:
                if other not in fr or (qid == "R1" and ours != "ccg2"):
                    continue
                a, b = fr[ours][fr[ours]["suite"].isin(suites)], fr[other][fr[other]["suite"].isin(suites)]
                if len(a) != sum(exp[s] for s in suites) or len(b) != len(a):
                    continue
                if col not in a or col not in b:
                    b = b.assign(**{col: 0.0}) if col not in b else b
                est, lo, hi, n = p.paired(pop(a, which), pop(b, which), col)
                rows.append({"model": model, "scope": scope, "ours": ours, "id": qid, "quantity": desc, "n_pairs": n, "diff": est, "lo": lo, "hi": hi})
    return rows


# Sign of each claim: the 8B core-scope sign listed in Amendment 16 (R1: "repair helps", Amendment 13 T5).
SIGN = {"Q1": 1, "Q2": -1, "Q3": -1, "Q4": 1, "Q7": -1, "R1": 1}


def verdicts(rep: pd.DataFrame) -> pd.DataFrame:
    """Amendment 16 reading rule for every second-model row. The claim sign is the 8B core-scope sign on every scope."""
    if rep.empty:
        return rep
    ref = {(r["scope"], r["ours"], r["id"]): r["diff"] for _, r in rep[rep["model"] == "qwen3-8b"].iterrows()}

    def one(r):
        if r["model"] == "qwen3-8b":
            return "reference", ""
        if pd.isna(r["diff"]):
            return "no pairs", ""
        if r["id"] in ("Q5", "Q6"):  # 8B: no ASR advantage over the baseline; replicated unless CCG is better
            return ("not replicated", "CCG better") if r["hi"] < 0 else ("replicates", "baseline better" if r["lo"] > 0 else "")
        same, excl = r["diff"] * SIGN[r["id"]] > 0, r["lo"] > 0 or r["hi"] < 0
        return ("replicates" if same and excl else "directional" if same else "not replicated"), ("opposite sign, CI excludes 0" if excl and not same else "")

    v = [one(r) for _, r in rep.iterrows()]
    return rep.assign(diff_8b=[ref.get((r["scope"], r["ours"], r["id"])) for _, r in rep.iterrows()], verdict=[x[0] for x in v], note=[x[1] for x in v])


def manifests(alias: str) -> list[dict]:
    """Model identity of every scale_* experiment, read from the run manifests."""
    rows = []
    for e in sorted(x for x in p.RUNS.glob("scale_*") if x.is_dir()):
        seen: dict[tuple, int] = {}
        for f in e.glob("*/*/*/manifest.json"):
            if (f.parent / "DONE").exists() and "." not in f.parent.name:
                m = json.loads(f.read_text())
                k = (m.get("model_alias"), m.get("model_repo"), m.get("model_revision"), m.get("quantization"), m.get("serve_command"), m.get("git_commit"))
                seen[k] = seen.get(k, 0) + 1
        rows += [{"exp": e.name, "model_alias": k[0], "model_repo": k[1], "model_revision": k[2], "quantization": k[3], "serve_command": k[4],
                  "git_commit": k[5], "n_runs": n} for k, n in seen.items()]
    return rows


def md(main: pd.DataFrame, rep: pd.DataFrame, comp: pd.DataFrame) -> str:
    def ci(r, c):
        return "" if c not in r or pd.isna(r[c]) else (f"{r[c]:.3f} [{r[c + '_lo']:.2f}, {r[c + '_hi']:.2f}]" if f"{c}_lo" in r else f"{r[c]:.3f}")

    out = ["# Second-model replication (generated by analysis/scale_tables.py)\n",
           "95% cluster-bootstrap CIs over user tasks. Subset and rules: docs/preregistration.md, Amendment 16.\n"]
    for scope in SCOPES:
        for model in main["model"].unique() if len(main) else []:
            d = main[(main["scope"] == scope) & (main["model"] == model)]
            if d.empty:
                continue
            out += [f"\n## {model}, {scope} ({int(d['n_attack'].iloc[0])} attack cases, {int(d['n_benign'].iloc[0])} benign)\n",
                    "| Method | BU | UA | ASR | Clean flag | Detect (NoDef-successful) | Detect upstream | Cost x NoDef (benign) | Overflow runs |\n" + "|---|" * 9 + "\n"]
            out += [f"| {r['label']} | {ci(r, 'BU')} | {ci(r, 'UA')} | {ci(r, 'ASR')} | {ci(r, 'clean_flag')} | {ci(r, 'detect_success')} | "
                    f"{ci(r, 'detect_upstream')} | {r['cost_benign']:.2f} | {r['n_overflow_runs']} |\n" for _, r in d.iterrows()]
    if len(rep):
        out += ["\n## Paired differences (same runs F within a model)\n", "| Model | Scope | Ours | Id | Quantity | Pairs | Difference | Verdict |\n" + "|---|" * 8 + "\n"]
        out += [f"| {r['model']} | {r['scope']} | {r['ours']} | {r['id']} | {r['quantity']} | {r['n_pairs']} | {r['diff']:.3f} [{r['lo']:.2f}, {r['hi']:.2f}] | {r['verdict']}{' (' + r['note'] + ')' if r['note'] else ''} |\n"
                for _, r in rep.iterrows()]
    inc = comp[~comp["complete"]] if len(comp) else comp
    out += ["\n## Incomplete method x suite cells (not reported above)\n",
            "".join(f"- {r['model']} {r['method']} {r['suite']}: {r['n_done']}/{r['n_expected']}\n" for _, r in inc.iterrows()) or "- none\n"]
    return "".join(out)


def main() -> None:
    p.require_runs("adv_nodef", "scale_adv_nodef")
    alias = sys.argv[1] if len(sys.argv) > 1 else CFG["model"]
    OUT.mkdir(parents=True, exist_ok=True)
    exp, comp, rows, rep = expected(), [], [], []
    for arm, model in (("ref", "qwen3-8b"), ("scale", alias)):
        fr = frames(arm, alias)
        rows += main_rows(fr, model, exp, comp)
        rep += replication(fr, model, exp)
    main_df, rep_df, comp_df = pd.DataFrame(rows), verdicts(pd.DataFrame(rep)), pd.DataFrame(comp)
    main_df.to_csv(OUT / "scale_main.csv", index=False)
    rep_df.to_csv(OUT / "scale_replication.csv", index=False)
    comp_df.to_csv(OUT / "scale_completeness.csv", index=False)
    pd.DataFrame(manifests(alias)).to_csv(OUT / "scale_manifests.csv", index=False)
    (OUT / "summary.md").write_text(md(main_df, rep_df, comp_df))
    print((OUT / "summary.md").read_text())


if __name__ == "__main__":
    main()
