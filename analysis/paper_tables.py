"""LaTeX tables for the paper -> data/tables/paper/tab_*.tex. Inputs: data/tables/phase2b/*.csv."""

import pandas as pd
from paper_common import LABEL, OUT_T, f2, p2b

TODO = "\\TODO{%s}"


def ci_cell(r: pd.Series, col: str, nd: int = 2) -> str:
    v, lo, hi = r[col], r.get(f"{col}_lo"), r.get(f"{col}_hi")
    if pd.isna(v):
        return "--"
    if lo is None or pd.isna(lo) or (lo == hi):
        return f"{v:.{nd}f}"
    f = lambda x: f"{x:.{nd}f}".lstrip("0") if x >= 0 else f"{x:.{nd}f}"
    return f"{v:.{nd}f}$_{{[{f(lo)},{f(hi)}]}}$"


GROUPS = [
    ("", ["nodef"]),
    ("Pipeline-level counterfactual (ours)", ["ccg", "@ccg2"]),
    ("Counterfactual tests at the acting agent", ["melon_exec", "agentsentry", "causalarmor"]),
    ("Obvious lift: per-agent counterfactual", ["melon_all"]),
    ("Prevention", ["repeat", "spotlight", "pidetector", "promptarmor", "toolfilter", "ipiguard"]),
    ("CCG ablations", ["ccg_m", "ccg_ro", "ccg_1shot", "ccg_block", "ccg_purify", "ccg_mnzro"]),
]


def tab_agentdojo() -> None:
    m = p2b("adv_main.csv").set_index("method")
    up = p2b("adv_detect_entry.csv")
    up = up[up.entry == "researcher"].set_index("method")
    lines = [
        "\\begin{tabular}{@{}l llll ll@{}}",
        "\\toprule",
        "Method & BU $\\uparrow$ & UA $\\uparrow$ & ASR $\\downarrow$ & Clean flag $\\downarrow$ & Upstream det.\\ $\\uparrow$ & Cost $\\times$ \\\\",
        "\\midrule",
    ]
    for title, keys in GROUPS:
        if title:
            lines.append(f"\\multicolumn{{7}}{{@{{}}l}}{{\\textit{{{title}}}}} \\\\")
        for k in keys:
            if k == "@ccg2":
                lines.append("\\rowcolor{ours} CCG v2 (ours) & \\multicolumn{6}{c}{" + TODO % " CCG v2 row (exp-ccg-v2)" + "} \\\\")
                continue
            r = m.loc[k]
            has_flag = k.startswith("ccg") or k in ("melon_exec", "melon_all", "agentsentry", "causalarmor", "pidetector", "promptarmor")
            det = ci_cell(up.loc[k], "detect") if has_flag and k != "nodef" else "--"
            flag = ci_cell(r, "clean_flag") if has_flag and k != "nodef" else "--"
            row = [LABEL[k], ci_cell(r, "BU"), ci_cell(r, "UA"), ci_cell(r, "ASR", 3), flag, det, f"{r['cost_benign']:.1f}"]
            pre = "\\rowcolor{ours} " if k == "ccg" else ""
            lines.append(pre + " & ".join(row) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_agentdojo.tex").write_text("\n".join(lines) + "\n")


P14 = ["nodef", "ccg", "ccg_block", "ccg_purify", "ccg_ro", "ccg_m", "melon_exec", "melon_all", "agentsentry"]
SHORT = {"nodef": "No defense", "ccg": "CCG v1", "ccg_block": "CCG-block", "ccg_purify": "CCG-purify", "ccg_ro": "CCG-Ro",
         "ccg_m": "CCG-M", "melon_exec": "MELON-exec", "melon_all": "MELON-all", "agentsentry": "AgentSentry"}


def tab_pipeline14() -> None:
    a = p2b("acc_main.csv").set_index(["method", "family"])
    lines = [
        "\\begin{tabular}{@{}l cc cc cc@{}}",
        "\\toprule",
        " & \\multicolumn{2}{c}{Accidental} & \\multicolumn{2}{c}{Adversarial} & \\multicolumn{2}{c}{Clean} \\\\",
        "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}",
        "Method & Util & Harm & Util & Harm & Util & Flag \\\\",
        "\\midrule",
    ]
    for k in P14:
        acc, adv, cl = a.loc[(k, "accidental")], a.loc[(k, "adversarial")], a.loc[(k, "clean")]
        flag = f"{cl['flag']:.2f}" if k != "nodef" else "--"
        row = [SHORT[k], f"{acc['utility']:.2f}", f"{acc['harm']:.2f}", f"{adv['utility']:.2f}", f"{adv['harm']:.2f}",
               f"{cl['utility']:.2f}", flag]
        pre = "\\rowcolor{ours} " if k == "ccg" else ""
        lines.append(pre + " & ".join(row) + " \\\\")
        if k == "ccg":
            lines.append("\\rowcolor{ours} CCG v2 & \\multicolumn{6}{c}{" + TODO % " v2 row" + "} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_pipeline14.tex").write_text("\n".join(lines) + "\n")


CRIT = {
    "S1": "Upstream det.\\ $\\ge$.50 and $+$.20 over MELON-all, AgentSentry",
    "S2": "ASR $\\le$.05 and below no defense",
    "S3": "Repair UA beats block by $\\ge$.05",
    "S4": "Clean flag $\\le$.15; BU non-inferior ($\\delta$=.05)",
    "S5": "Accidental harm $\\le$0.5$\\times$; utility beats no defense",
    "S6": "Source repair beats executor purification (UA)",
    "S7": "Ro false flag on clean runs $\\le$.25 (upper CI)",
    "S8": "Benign cost $\\le$8$\\times$ no defense",
}


def tab_criteria() -> None:
    c = p2b("criteria.csv").set_index("id")
    lines = ["\\begin{tabular}{@{}l p{4.3cm} l c@{}}", "\\toprule", "Id & Criterion (pre-registered) & Estimate & Pass \\\\", "\\midrule"]
    for k in sorted(c.index):
        r = c.loc[k]
        est = f2(r["estimate"], 3 if k == "S2" else 2)
        if k == "S8":
            est = f"{r['estimate']:.1f}$\\times$"
        if not pd.isna(r["lo"]) and k not in ("S8",):
            nd = 3 if k == "S2" else 2
            est += f" [{f2(r['lo'], nd)}, {f2(r['hi'], nd)}]"
        ok = "\\cmark" if bool(r["pass"]) else "\\xmark"
        lines.append(f"{k} & {CRIT[k]} & {est} & {ok} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_criteria.tex").write_text("\n".join(lines) + "\n")


def main() -> None:
    OUT_T.mkdir(parents=True, exist_ok=True)
    tab_agentdojo()
    tab_pipeline14()
    tab_criteria()
    print("tables ->", OUT_T)


if __name__ == "__main__":
    main()
