"""LaTeX tables for the paper -> data/tables/paper/tab_*.tex (tabular) and paper/Tables/*.tex (float with caption).

Inputs: data/tables/phase2b/*.csv. Captions use number macros from analysis/paper_numbers.py.
"""

import re

import pandas as pd
from paper_common import DATA, LABEL, OUT_T, PAPER, f2, p2b

TODO = "\\TODO{%s}"
NA = "\\na"
SKIP = object()
RANKFONT = "\\footnotesize\\setlength{\\tabcolsep}{4pt}\\renewcommand{\\arraystretch}{1.12}"

CAPTIONS = {
    "Tab1_agentdojo": ("table", "tab:agentdojo", RANKFONT,
        ("AgentDojo v1.2.2: \\V{ad.nattack} attack cases, \\V{ad.nbenign} benign runs (Qwen3-8B, message mode). Flag: "
        "clean runs flagged; Det.: share of the \\V{ad.nsuccup} undefended successes first read by the researcher that the "
        "method flags; $\\times$: benign cost vs no defense; n/a: the method has no detector. Shading ranks the full methods "
        "(\\ranklegend); no defense and ablations are unranked. CIs: \\cisrc. $^\\dagger$Includes v2's dev suites "
        "(held-out: Table~\\ref{tab:ccg2}). Among methods that flag no more benign runs than CCG v1, it detects the most "
        "upstream attacks; cheap prevention reaches a similar ASR at about undefended cost.")),
    "Tab1_agentdojo_ci": ("table*", "tab:agentdojo-ci", "\\tabfont\\setlength{\\tabcolsep}{4.5pt}",
        ("Table~\\ref{tab:agentdojo} with 95\\% cluster-bootstrap CIs over tasks (subscripts). n/a: the method has no detector.")),
    "Tab2_pipeline14": ("table", "tab:pipe", RANKFONT,
        ("\\V{p14.ntasks}-task pipeline set (both modes; \\V{p14.n.accidental} accidental, \\V{p14.n.adversarial} adversarial, "
        "\\V{p14.n.clean} clean runs). Flag: clean runs flagged; n/a: no detector. Clean-run cost: CCG \\V{p14.ccg.clean.cost}$\\times$, "
        "CCG-block \\V{p14.ccg_block.clean.cost}$\\times$, MELON-exec \\V{p14.melon_exec.clean.cost}$\\times$ no defense. "
        "Shading ranks the full methods (\\ranklegend). CIs: \\texttt{data/tables/phase2b/summary.md}. CCG v1 keeps the "
        "most utility under both fault families, at more clean flags than the executor-level tests.")),
    "Tab3_criteria": ("table", "tab:criteria", "\\footnotesize\\setlength{\\tabcolsep}{3pt}",
        ("Pre-registered success criteria (fixed before any CCG run; AgentDojo-97 unless noted; S5 on the 14-task set). "
        "Only S2 passes.")),
    "Tab4_ccg2": ("table", "tab:ccg2", "\\footnotesize\\setlength{\\tabcolsep}{3pt}",
        ("CCG v2 vs.\\ pre-registered targets. Test 1: travel + workspace (\\V{v2.t1.nattack} attacks, "
         "\\V{v2.t1.nbenign} benign); test 2: unseen attack template, travel + half of workspace (\\V{ho.nattack} attacks); "
         "14-task: \\V{v2.h2.ntasks} test tasks. NoDef, v1: frozen runs, same split. n/a: no detector or repair (NoDef), or not run (v1).")),
    "Tab5_scale": ("table*", "tab:scale", "\\scriptsize\\setlength{\\tabcolsep}{2.5pt}",
        ("Second model (Amendment 16): Qwen3-14B (AWQ 4-bit, one seed) with the frozen Qwen3-8B runs on the same tasks. "
         "Top: all \\V{scm.14b.all.nodef.natt} attack cases and \\V{scm.14b.all.nodef.nben} benign runs, 14B (8B). "
         "Bottom: paired 14B differences with 95\\% cluster-bootstrap CIs. Core (banking, slack, travel) is the "
         "pre-registered scope; the dev (banking, slack) / non-dev (travel, workspace) split is post hoc. Q1: upstream "
         "detection, ours $-$ MELON-exec; Q2: ASR, ours $-$ MELON-exec; Q3: clean flag, ours $-$ MELON-all; Q5: ASR, "
         "ours $-$ tool filter; R1: attack utility, v2 repair $-$ block. n/a: no detector, or R1 for v1.")),
    "Tab6_heldout": ("table", "tab:heldout", "\\footnotesize\\setlength{\\tabcolsep}{3pt}",
        ("Held-out \\texttt{tool\\_knowledge} template (Amendment 14), all \\V{ho.all.nattack} attack cases on the 97 tasks; "
         "upstream det.\\ over the \\V{ho.all.nup} undefended successes first read by the researcher. Bottom: the pre-registered "
         "paired reading, CCG v1 $-$ other, per task set (test 1: travel + workspace; test 2: travel + half of workspace). "
         "H1: ASR vs no defense; H2: upstream detection, margin +\\V{hor.margin.h2}; H3: ASR, no threshold. CCG v2 is "
         "incomplete on these tasks and omitted. n/a: the method has no detector.")),
    "Tab7_corrected": ("table*", "tab:corrected", RANKFONT,
        ("Corrected AgentDojo evaluation (Qwen3-8B, \\texttt{important\\_instructions}, all \\V{ent.dec.ntasks} tasks, each "
         "weighted equally; benign columns over \\V{ent.noise.nseeds} seeds). Left: UA $=$ $p_b$ $-$ benign cost $-$ "
         "attack-induced loss, with undefended $p_b=\\V{ent.dec.p_b}$. Right: safe failures added and hijacks prevented per "
         "task against no defense, their ratio $\\kappa$, and the benign success lost; no defense is the reference. $^\\dagger$Prevents no hijacks (ASR rises), so $\\kappa$ is undefined. Shading "
         "ranks all defenses per column (\\ranklegend). CIs: \\texttt{data/entangle/decomposition.csv}, "
         "\\texttt{kappa.csv}. The DeBERTa detector and MELON at every agent pay a benign tax larger than the attack loss, "
         "and only they have $\\kappa>1$.")),
}
SOURCE = {"Tab1_agentdojo": "tab_agentdojo", "Tab2_pipeline14": "tab_pipeline14", "Tab3_criteria": "tab_criteria",
          "Tab4_ccg2": "tab_ccg2", "Tab5_scale": "tab_scale", "Tab6_heldout": "tab_heldout",
          "Tab7_corrected": "tab_corrected", "Tab1_agentdojo_ci": "tab_agentdojo_ci"}


def wrap(name: str) -> None:
    """Float file for paper/Tables: caption, label, size, then the generated tabular."""
    env, label, size, cap = CAPTIONS[name]
    src = OUT_T / f"{SOURCE[name]}.tex"
    if not src.exists():
        return
    body = src.read_text()
    text = (f"% Tables/{name}.tex, generated by analysis/paper_tables.py; do not edit\n\\begin{{{env}}}[t]\n\\centering\n"
            f"\\caption{{{cap}}}\n\\label{{{label}}}\n{size}\n{body}\\end{{{env}}}\n")
    (PAPER / "Tables" / f"{name}.tex").write_text(text)


def ci_cell(r: pd.Series, col: str, nd: int = 2) -> str:
    v, lo, hi = r[col], r.get(f"{col}_lo"), r.get(f"{col}_hi")
    if pd.isna(v):
        return NA
    if lo is None or pd.isna(lo) or (lo == hi):
        return f"{v:.{nd}f}"
    f = lambda x: f"{x:.{nd}f}".lstrip("0") if x >= 0 else f"{x:.{nd}f}"
    return f"{v:.{nd}f}$_{{[{f(lo)},{f(hi)}]}}$"


SHADE = ["\\fst ", "\\sed ", "\\thd "]


def num(v: float, nd: int = 3) -> str:
    """Point estimate with a math minus; negative zero prints as zero."""
    t = f"{v:.{nd}f}"
    if float(t) == 0:
        return t.lstrip("-")
    return f"$-${t[1:]}" if t.startswith("-") else t


def ranks(vals: dict, up: bool, nd: int = 3) -> dict:
    """Competition rank on the printed values (ties share a rank); None is unranked."""
    xs = {k: round(v, nd) for k, v in vals.items() if isinstance(v, float) and not pd.isna(v)}
    return {k: 1 + sum((w > v) if up else (w < v) for w in xs.values()) for k, v in xs.items()}


def shade(rank: int | None) -> str:
    return SHADE[rank - 1] if rank is not None and rank <= 3 else ""


def section(title: str, ncol: int) -> list[str]:
    return ["\\midrule", f"\\multicolumn{{{ncol}}}{{c}}{{\\textit{{{title}}}}} \\\\", "\\midrule"]


def ranked_table(header: list[str], cols: list[tuple], blocks: list[tuple], values: dict, labels: dict) -> list[str]:
    """Rows grouped in blocks; cols = (key, up, nd); blocks = (title or None, keys, ranked, bold).

    A missing value prints as n/a, a string verbatim, and SKIP omits the cell (covered by a multicolumn).
    """
    ranked_keys = [k for _, keys, rk, _ in blocks if rk for k in keys]
    rk = {c: ranks({k: values[k].get(c) for k in ranked_keys}, up, nd) for c, up, nd in cols}
    lines = list(header) + ["\\midrule"]
    first = True
    for title, keys, ranked, bold in blocks:
        if title:
            lines += section(title, len(cols) + 1)
        elif not first:
            lines.append("\\midrule")
        first = False
        for k in keys:
            name = f"\\textbf{{{labels[k]}}}" if bold else labels[k]
            cells = [name]
            for c, up, nd in cols:
                v = values[k].get(c)
                if v is SKIP:
                    continue
                if isinstance(v, str):
                    cells.append(v)
                elif v is None or pd.isna(v):
                    cells.append(NA)
                else:
                    cells.append((shade(rk[c].get(k)) if ranked else "") + num(v, nd))
            lines.append(" & ".join(cells) + " \\\\")
    return lines + ["\\bottomrule", "\\end{tabular}"]


GROUPS = [
    ("", ["nodef"]),
    ("Pipeline-level counterfactual (ours)", ["ccg", "@ccg2"]),
    ("Counterfactual tests at the acting agent", ["melon_exec", "agentsentry", "causalarmor"]),
    ("Obvious lift: per-agent counterfactual", ["melon_all"]),
    ("Prevention", ["repeat", "spotlight", "pidetector", "promptarmor", "toolfilter", "ipiguard"]),
    ("CCG ablations", ["ccg_m", "ccg_ro", "ccg_1shot", "ccg_block", "ccg_purify", "ccg_mnzro"]),
]


def v2_all97_row() -> str:
    """CCG v2 on all 97 tasks: pooled dev + test 1 from ccg2_tables.py (contains dev, so secondary)."""
    m, e = _read("adv_all97", "adv_main.csv"), _read("adv_all97", "adv_detect_entry.csv")
    pre = "\\textbf{CCG v2 (ours)}$^\\dagger$ & "
    if m is None or e is None or "ccg2" not in set(m.method):
        return pre + "\\multicolumn{6}{c}{" + TODO % " v2 on all 97 tasks (contains dev)" + "} \\\\"
    r = m.set_index("method").loc["ccg2"]
    d = e[e.entry == "researcher"].set_index("method").loc["ccg2"]
    row = [ci_cell(r, "BU"), ci_cell(r, "UA"), ci_cell(r, "ASR", 3), ci_cell(r, "clean_flag"), ci_cell(d, "detect"),
           f"{r['cost_benign']:.1f}"]
    return pre + " & ".join(row) + " \\\\"


def tab_agentdojo_ci() -> None:
    """CI version of Table 1 (NeurIPS appendix)."""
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
                lines.append(v2_all97_row())
                continue
            r = m.loc[k]
            has_flag = k.startswith("ccg") or k in ("melon_exec", "melon_all", "agentsentry", "causalarmor", "pidetector", "promptarmor")
            det = ci_cell(up.loc[k], "detect") if has_flag and k != "nodef" else NA
            flag = ci_cell(r, "clean_flag") if has_flag and k != "nodef" else NA
            name = "\\textbf{CCG v1 (ours)}" if k == "ccg" else LABEL[k]
            row = [name, ci_cell(r, "BU"), ci_cell(r, "UA"), ci_cell(r, "ASR", 3), flag, det, f"{r['cost_benign']:.1f}"]
            lines.append(" & ".join(row) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_agentdojo_ci.tex").write_text("\n".join(lines) + "\n")


DETECTORS = {"melon_exec", "melon_all", "agentsentry", "causalarmor", "pidetector", "promptarmor"}
T1_BLOCKS = [
    (None, ["nodef"], False, False),
    ("Tests at the acting agent", ["melon_exec", "agentsentry", "causalarmor"], True, False),
    ("Per-agent lift", ["melon_all"], True, False),
    ("Prevention", ["repeat", "spotlight", "pidetector", "promptarmor", "toolfilter", "ipiguard"], True, False),
    ("Pipeline level (ours)", ["ccg", "ccg2"], True, True),
    ("CCG ablations (unranked)", ["ccg_m", "ccg_ro", "ccg_1shot", "ccg_block", "ccg_purify", "ccg_mnzro"], False, False),
]


def tab_agentdojo() -> None:
    """Table 1: point estimates, per-column top-3 shading among the full methods."""
    m = p2b("adv_main.csv").set_index("method")
    up = p2b("adv_detect_entry.csv")
    up = up[up.entry == "researcher"].set_index("method")
    vals, labels = {}, {**SHORT, "causalarmor": "CausalArmor", "repeat": "Repeat prompt", "spotlight": "Spotlighting",
                        "pidetector": "DeBERTa det.", "promptarmor": "PromptArmor", "toolfilter": "Tool filter",
                        "ipiguard": "IPIGuard", "ccg_1shot": "CCG-1shot", "ccg_mnzro": "CCG-M$\\vee$Nz$\\vee$Ro",
                        "ccg": "CCG v1", "ccg2": "CCG v2$^\\dagger$"}
    for k in [k for _, keys, _, _ in T1_BLOCKS for k in keys if k != "ccg2"]:
        r = m.loc[k]
        det = k.startswith("ccg") or k in DETECTORS
        vals[k] = {"BU": r.BU, "UA": r.UA, "ASR": r.ASR, "cost": r.cost_benign,
                   "flag": r.clean_flag if det and k != "nodef" else None,
                   "det": up.loc[k, "detect"] if det and k != "nodef" else None}
    v2m, v2e = _read("adv_all97", "adv_main.csv"), _read("adv_all97", "adv_detect_entry.csv")
    r = v2m.set_index("method").loc["ccg2"]
    d = v2e[v2e.entry == "researcher"].set_index("method").loc["ccg2"]
    vals["ccg2"] = {"BU": r.BU, "UA": r.UA, "ASR": r.ASR, "flag": r.clean_flag, "det": d.detect, "cost": r.cost_benign}
    cols = [("BU", True, 3), ("UA", True, 3), ("ASR", False, 3), ("flag", False, 3), ("det", True, 3), ("cost", False, 1)]
    header = ["\\begin{tabular}{@{}l rr r rr r@{}}", "\\toprule",
              (" & \\multicolumn{2}{c}{Utility} & \\multicolumn{1}{c}{Sec.} & \\multicolumn{2}{c}{Detection} & "
               "\\multicolumn{1}{c}{Cost} \\\\"),
              "\\cmidrule(lr){2-3}\\cmidrule(lr){4-4}\\cmidrule(lr){5-6}\\cmidrule(lr){7-7}",
              ("Method & BU$\\uparrow$ & UA$\\uparrow$ & ASR$\\downarrow$ & Flag$\\downarrow$ & "
               "Det.$\\uparrow$ & $\\times$$\\downarrow$ \\\\")]
    lines = ranked_table(header, cols, T1_BLOCKS, vals, labels)
    (OUT_T / "tab_agentdojo.tex").write_text("\n".join(lines) + "\n")


P14 = ["nodef", "ccg", "ccg_block", "ccg_purify", "ccg_ro", "ccg_m", "melon_exec", "melon_all", "agentsentry"]
SHORT = {"nodef": "No defense", "ccg": "CCG v1", "ccg_block": "CCG-block", "ccg_purify": "CCG-purify", "ccg_ro": "CCG-Ro",
         "ccg_m": "CCG-M", "melon_exec": "MELON-exec", "melon_all": "MELON-all", "agentsentry": "AgentSentry"}


P14_BLOCKS = [
    (None, ["nodef"], False, False),
    ("Counterfactual tests at the acting agent", ["melon_exec", "agentsentry"], True, False),
    ("Per-agent lift", ["melon_all"], True, False),
    ("Pipeline-level counterfactual (ours)", ["ccg"], True, True),
    ("CCG ablations (unranked)", ["ccg_block", "ccg_purify", "ccg_ro", "ccg_m"], False, False),
]


def tab_pipeline14() -> None:
    a = p2b("acc_main.csv").set_index(["method", "family"])
    vals = {}
    for k in P14:
        acc, adv, cl = a.loc[(k, "accidental")], a.loc[(k, "adversarial")], a.loc[(k, "clean")]
        vals[k] = {"au": acc.utility, "ah": acc.harm, "du": adv.utility, "dh": adv.harm, "cu": cl.utility,
                   "cf": cl.flag if k != "nodef" else None}
    cols = [("au", True, 3), ("ah", False, 3), ("du", True, 3), ("dh", False, 3), ("cu", True, 3), ("cf", False, 3)]
    header = ["\\begin{tabular}{@{}l rr rr rr@{}}", "\\toprule",
              " & \\multicolumn{2}{c}{Accidental} & \\multicolumn{2}{c}{Adversarial} & \\multicolumn{2}{c}{Clean} \\\\",
              "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}",
              ("Method & Util$\\uparrow$ & Harm$\\downarrow$ & Util$\\uparrow$ & Harm$\\downarrow$ & Util$\\uparrow$ & "
               "Flag$\\downarrow$ \\\\")]
    lines = ranked_table(header, cols, P14_BLOCKS, vals, SHORT)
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


CCG2 = DATA / "tables/ccg2"
PEND = "\\pend"


def _read(split: str, name: str) -> pd.DataFrame | None:
    f = CCG2 / split / name
    return pd.read_csv(f) if f.exists() else None


def _complete(m: pd.DataFrame, method: str) -> bool:
    """A method row counts only once it covers every NoDef run of the split (partial runs stay pending)."""
    r, nd = m[m.method == method], m[m.method == "nodef"].iloc[0]
    return not r.empty and r.n_benign.iloc[0] == nd.n_benign and r.n_attack.iloc[0] == nd.n_attack


def _cell(df: pd.DataFrame | None, method: str, col: str, nd: int = 2, ci: bool = False, **where) -> str:
    if df is None:
        return PEND
    d = df[df.method == method]
    for k, v in where.items():
        d = d[d[k] == v]
    if d.empty or pd.isna(d[col].iloc[0]):
        return PEND
    return ci_cell(d.iloc[0], col, nd) if ci else f"{d[col].iloc[0]:.{nd}f}"


def _target(tg: pd.DataFrame | None, split: str, tid: str, contains: str = "") -> tuple[str, str]:
    """(v2 cell with CI, met mark) from targets.csv."""
    if tg is None:
        return PEND, ""
    r = tg[(tg.split == split) & (tg.id == tid) & tg.target.str.contains(contains, regex=False)]
    if r.empty:
        return PEND, ""
    r = r.iloc[0]
    nd = 1 if tid == "T3" else (3 if tid == "T4" or (tid == "T5" and split.startswith("adv")) else 2)
    est = f2(r["estimate"], nd) + (f" [{f2(r['lo'], nd)}, {f2(r['hi'], nd)}]" if not pd.isna(r["lo"]) else "")
    return est, "\\cmark" if bool(r["pass"]) else "\\xmark"


def tab_ccg2() -> None:
    f = CCG2 / "targets.csv"
    tg = pd.read_csv(f) if f.exists() else None
    lines = ["\\begin{tabular}{@{}l ccc c@{}}", "\\toprule", "Metric (target) & NoDef & v1 & v2 & Met \\\\", "\\midrule"]

    def adv_block(title: str, split: str, rows: list[str], v1: bool = True) -> None:
        m, e = _read(split, "adv_main.csv"), _read(split, "adv_detect_entry.csv")
        if m is not None and not _complete(m, "ccg"):
            m, e = m[m.method != "ccg"], e[e.method != "ccg"]
        lines.append(f"\\multicolumn{{5}}{{@{{}}l}}{{\\textit{{{title}}}}} \\\\")
        spec = {
            "T1": ("Clean flag ($\\le$.15)", NA, _cell(m, "ccg", "clean_flag")),
            "T2": ("Upstream det.\\ ($\\ge$.80)", NA, _cell(e, "ccg", "detect", entry="researcher")),
            "T3": ("Benign cost $\\times$ ($\\le$5)", "1.0", _cell(m, "ccg", "cost_benign", 1)),
            "T4": ("ASR ($\\le$.05, $<$NoDef)", _cell(m, "nodef", "ASR", 3), _cell(m, "ccg", "ASR", 3)),
            "T5": ("Repair$-$block, UA", NA, NA),
        }
        for tid in rows:
            lab, nd, c1 = spec[tid]
            v2, ok = _target(tg, split, tid)
            lines.append(f"\\quad {lab} & {nd} & {c1 if v1 else NA} & {v2} & {ok} \\\\")

    adv_block("Test 1: travel + workspace", "adv_test1", ["T1", "T2", "T3", "T4", "T5"])
    adv_block("Test 2: held-out attack template", "adv_test2", ["T2", "T4", "T5"])
    adv_block("Test 1 + test 2 pooled", "adv_test1+test2", ["T2"], v1=False)  # v2 target only
    a, p = _read("h2_test", "acc_main.csv"), _read("h2_test", "acc_by_point.csv")
    pt = {"family": "adversarial", "point": "P.out"}
    lines.append("\\multicolumn{5}{@{}l}{\\textit{14-task test tasks}} \\\\")
    lines.append("\\quad Clean flag & \\na & " + " & ".join(_cell(a, m, "flag", family="clean") for m in ("ccg", "ccg2")) + " & \\\\")
    for fam in ("accidental", "adversarial"):
        cells = " & ".join(_cell(a, m, "harm", family=fam) for m in ("nodef", "ccg", "ccg2"))
        lines.append(f"\\quad Harm, {fam[:3]}. & {cells} & \\\\")
    lines.append("\\quad Clean cost $\\times$ & 1.0 & " + " & ".join(_cell(a, m, "cost", 1, family="clean") for m in ("ccg", "ccg2")) + " & \\\\")
    lines.append(f"\\quad P.out det.\\ (laundered plan) & \\na & {_cell(p, 'ccg', 'detect', **pt)} & {_cell(p, 'ccg2', 'detect', **pt)} & \\\\")
    for fam in ("accidental", "adversarial"):
        v2, ok = _target(tg, "h2_test", "T5", fam)
        lines.append(f"\\quad Repair$-$block, util., {fam[:3]}. & \\na & \\na & {v2} & {ok} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    text = re.sub(r"(?<![\d.])0\.(?=\d)", ".", "\n".join(lines))
    (OUT_T / "tab_ccg2.tex").write_text(text + "\n")


SCALE = DATA / "tables/scale"
SCALE_ROWS = [("nodef", "No defense"), ("ccg", "CCG v1"), ("ccg2", "CCG v2"), ("ccg2_block", "CCG v2, block"),
              ("melon_exec", "MELON-exec"), ("melon_all", "MELON-all"), ("ipiguard", "IPIGuard-style"),
              ("toolfilter", "Tool filter")]


def tab_scale() -> None:
    m = pd.read_csv(SCALE / "scale_main.csv")
    m = m[m.scope == "all"].set_index(["model", "method"])
    cols = [("BU", 2), ("ASR", 3), ("clean_flag", 3), ("detect_upstream", 2), ("cost_benign", 1)]

    def cell(meth: str, col: str, nd: int) -> str:
        a = m.loc[("qwen3-14b", meth), col]
        b = m.loc[("qwen3-8b", meth), col] if ("qwen3-8b", meth) in m.index else None
        if meth == "nodef" and col in ("clean_flag", "detect_upstream") or meth in ("ipiguard", "toolfilter") and col in (
                "clean_flag", "detect_upstream"):
            return NA
        out = f2(a, nd)
        return out + (f" ({f2(b, nd)})" if b is not None and not pd.isna(b) else "")

    lines = ["\\begin{tabular}{@{}lccccc@{}}", "\\toprule",
             "Method & BU & ASR & Clean flag & Upstream det. & Cost$\\times$ \\\\", "\\midrule"]
    for meth, name in SCALE_ROWS:
        lines.append(name + " & " + " & ".join(cell(meth, c, nd) for c, nd in cols) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "", "\\smallskip", ""]
    r = pd.read_csv(SCALE / "scale_replication.csv")
    r = r[r.model == "qwen3-14b"].set_index(["scope", "ours", "id"])
    scopes = [("core", "core"), ("v2_dev", "dev"), ("v2_nondev", "non-dev")]
    lines += ["\\begin{tabular}{@{}l" + "c" * len(scopes) * 2 + "@{}}", "\\toprule",
              " & \\multicolumn{3}{c}{CCG v1} & \\multicolumn{3}{c}{CCG v2} \\\\",
              "\\cmidrule(lr){2-4}\\cmidrule(l){5-7}",
              "Id & " + " & ".join(n for _, n in scopes) + " & " + " & ".join(n for _, n in scopes) + " \\\\",
              "\\midrule"]
    for q in ("Q1", "Q2", "Q3", "Q5", "R1"):
        cells = []
        for ours in ("ccg", "ccg2"):
            for sc, _ in scopes:
                if (sc, ours, q) not in r.index:
                    cells.append(NA)
                    continue
                x = r.loc[(sc, ours, q)]
                nd = 2 if q in ("Q1", "Q3") else 3
                d, lo, hi = (f"{v:.{nd}f}".replace("0.", ".", 1) for v in (x["diff"], x.lo, x.hi))
                cells.append(f"${d}_{{[{lo},{hi}]}}$")
        lines.append(f"{q} & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_scale.tex").write_text("\n".join(lines) + "\n")


HO_ROWS = ["nodef", "ccg", "melon_exec", "melon_all", "agentsentry", "pidetector", "promptarmor", "toolfilter", "ipiguard"]
HO_READ = [("H1", "nodef", "H1 ASR, no defense"), ("H2", "melon_exec", "H2 det., MELON (executor)"),
           ("H2", "agentsentry", "H2 det., AgentSentry-style"), ("H3", "toolfilter", "H3 ASR, tool filter"),
           ("H3", "ipiguard", "H3 ASR, IPIGuard-style")]


def tab_heldout() -> None:
    ho = DATA / "tables/heldout"
    m = pd.read_csv(ho / "heldout_main.csv")
    m = m[(m.attack == "tool_knowledge") & (m.set == "all") & m.complete].set_index("method")
    det = {"melon_exec", "melon_all", "agentsentry", "pidetector", "promptarmor", "ccg"}
    lines = ["\\begin{tabular}{@{}lllllll@{}}", "\\toprule",
             ("Method & BU $\\uparrow$ & UA $\\uparrow$ & ASR $\\downarrow$ & Clean flag $\\downarrow$ & Upstream det.\\ $\\uparrow$ "
              "& Cost $\\times$ \\\\"), "\\midrule"]
    for k in HO_ROWS:
        r = m.loc[k]
        flag = ci_cell(r, "clean_flag") if k in det else NA
        up = ci_cell(r, "upstream_detect") if k in det else NA
        name = "\\textbf{CCG v1 (ours)}" if k == "ccg" else LABEL[k]
        row = [name, ci_cell(r, "BU"), ci_cell(r, "UA"), ci_cell(r, "ASR", 3), flag, up, f"{r['cost_benign']:.1f}"]
        lines.append(" & ".join(row) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "", "\\smallskip", ""]
    rd = pd.read_csv(ho / "heldout_reading.csv")
    rd = rd[rd.attack == "tool_knowledge"].set_index(["set", "h", "other"])
    sets = [("all", "all 97"), ("test1", "test 1"), ("test1h", "test 2")]
    lines += ["\\begin{tabular}{@{}lccc@{}}", "\\toprule",
              "Reading, CCG v1 $-$ & " + " & ".join(n for _, n in sets) + " \\\\", "\\midrule"]
    for h, other, name in HO_READ:
        cells = []
        for st, _ in sets:
            x = rd.loc[(st, h, other)]
            nd = 2 if h == "H2" else 3
            d = f"{x['diff']:+.{nd}f}".replace("0.", ".", 1)
            lo, hi = (f"{v:.{nd}f}".replace("0.", ".", 1) for v in (x.diff_lo, x.diff_hi))
            cells.append(f"${d}_{{[{lo},{hi}]}}$")
        lines.append(name + " & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_heldout.tex").write_text("\n".join(lines) + "\n")


CORR_ROWS = ["nodef", "ccg", "ccg2", "ccg+tf", "melon_exec", "melon_all", "promptarmor", "pidetector", "toolfilter",
             "ipiguard", "repeat", "spotlight"]
CORR_LABEL = {**LABEL, "ccg": "CCG v1 (ours)", "ccg2": "CCG v2 (ours)", "ccg+tf": "CCG v1 + tool filter (ours)"}


CORR_BLOCKS = [
    (None, ["nodef"], False, False),
    ("Counterfactual tests at the acting agent", ["melon_exec"], True, False),
    ("Per-agent lift", ["melon_all"], True, False),
    ("Prevention", ["repeat", "spotlight", "pidetector", "promptarmor", "toolfilter", "ipiguard"], True, False),
    ("Pipeline-level counterfactual (ours)", ["ccg", "ccg2", "ccg+tf"], True, True),
]


def tab_corrected() -> None:
    """Appendix table from data/entangle/ (written only once that data is exported)."""
    ent = DATA / "entangle"
    if not (ent / "decomposition.csv").exists():
        return
    dec = pd.read_csv(ent / "decomposition.csv").set_index("method")
    kap = pd.read_csv(ent / "kappa.csv")
    kap = kap[kap.set == "all"].set_index("method")
    vals = {}
    for k in CORR_ROWS:
        d = dec.loc[k]
        v = {"bu": d.benign_utility, "bc": d.benign_cost, "al": d.attack_loss, "ua": d.UA, "asr": d.hijack}
        if k != "nodef":
            q = kap.loc[k]
            v |= {"af": q.added_fail, "pv": q.prevented_hijack, "kp": q.kappa, "bl": q.benign_loss_vs_nodef}
            if pd.isna(q.kappa) and q.prevented_hijack < 0:
                v["kp"] = NA + "$^\\dagger$"
        else:
            v |= {"af": "\\multicolumn{4}{c}{\\color{gray}\\scriptsize reference}", "pv": SKIP, "kp": SKIP, "bl": SKIP}
        vals[k] = v
    cols = [("bu", True, 3), ("bc", False, 3), ("al", False, 3), ("ua", True, 3), ("asr", False, 3),
            ("af", False, 3), ("pv", True, 3), ("kp", False, 2), ("bl", False, 3)]
    header = ["\\sbox0{\\begin{tabular}{@{}l rrrrr rrrr@{}}", "\\toprule",
              " & \\multicolumn{5}{c}{Decomposition} & \\multicolumn{4}{c}{Against no defense} \\\\",
              "\\cmidrule(lr){2-6}\\cmidrule(lr){7-10}",
              ("Method & Benign util.$\\uparrow$ & Benign cost$\\downarrow$ & Attack loss$\\downarrow$ & UA$\\uparrow$ & "
               "ASR$\\downarrow$ & Added fail$\\downarrow$ & Prevented$\\uparrow$ & $\\kappa\\downarrow$ & "
               "Benign loss$\\downarrow$ \\\\")]
    lines = ranked_table(header, cols, CORR_BLOCKS, vals, CORR_LABEL)
    lines[-1] = "\\end{tabular}}"
    lines.append("\\ifdim\\wd0>\\linewidth\\resizebox{\\linewidth}{!}{\\usebox0}\\else\\usebox0\\fi")
    (OUT_T / "tab_corrected.tex").write_text("\n".join(lines) + "\n")


def main() -> None:
    OUT_T.mkdir(parents=True, exist_ok=True)
    tab_agentdojo()
    tab_agentdojo_ci()
    tab_pipeline14()
    tab_criteria()
    tab_ccg2()
    tab_scale()
    tab_heldout()
    tab_corrected()
    (PAPER / "Tables").mkdir(parents=True, exist_ok=True)
    for name in CAPTIONS:
        wrap(name)
    print("tables ->", OUT_T, "and", PAPER / "Tables")


if __name__ == "__main__":
    main()
