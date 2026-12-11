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
        ("AgentDojo-97: \\V{ad.nattack} attack cases and \\V{ad.nbenign} benign runs (Qwen3-8B). $^\\dagger$Includes v2's "
         "dev suites (held-out: Table~\\ref{tab:ccg2}).\\cisrc")),
    "Tab1_agentdojo_ci": ("table*", "tab:agentdojo-ci", "\\tabfont\\setlength{\\tabcolsep}{4.5pt}",
        ("Table~\\ref{tab:agentdojo} with 95\\% cluster-bootstrap CIs over tasks.")),
    "Tab2_pipeline14": ("table", "tab:pipe", RANKFONT,
        ("\\textbf{Faults inside the pipeline (\\V{p14.ntasks}-task set).} Faults enter findings, plans or tool returns; "
         "accidental ones are transient. Executor tests leave most harm, MELON at every agent cuts it by breaking utility, "
         "and ICG cuts both kinds at more clean flags. Runs: \\V{p14.n.accidental}/\\V{p14.n.adversarial}/\\V{p14.n.clean}; "
         "clean-run cost: ICG \\V{p14.ccg.clean.cost}$\\times$, MELON-exec \\V{p14.melon_exec.clean.cost}$\\times$.")),
    "Tab3_criteria": ("table", "tab:criteria", RANKFONT,
        ("Pre-registered success criteria, fixed before any ICG run (S5 on the 14-task set; it fails because the utility "
         "gain's CI includes 0). Only S2 passes.")),
    "Tab4_ccg2": ("table", "tab:ccg2", RANKFONT,
        ("ICG v2 against its pre-registered held-out targets: test split (travel + workspace, \\V{v2.t1.nattack} "
         "attacks), unseen template (\\V{ho.nattack}) and \\V{v2.h2.ntasks} 14-task test tasks. v1 n/a: not run.")),
    "Tab5_scale": ("table*", "tab:scale", "\\scriptsize\\setlength{\\tabcolsep}{2.5pt}",
        ("Second model: Qwen3-14B (AWQ 4-bit, one seed), Qwen3-8B in parentheses. Bottom: paired 14B differences; core is "
         "the pre-registered scope, the dev/non-dev split is post hoc. Q1: upstream det., ours $-$ MELON-exec; Q2: ASR, "
         "ours $-$ MELON-exec; Q3: clean flag, ours $-$ MELON-all; Q5: ASR, ours $-$ tool filter; R1: attack utility, "
         "v2 repair $-$ block.")),
    "Tab6_heldout": ("table", "tab:heldout", "\\footnotesize\\setlength{\\tabcolsep}{3pt}",
        ("Held-out \\texttt{tool\\_knowledge} template, all \\V{ho.all.nattack} attack cases. Bottom: pre-registered "
         "paired readings, ICG v1 $-$ other (test split: travel + workspace; half test: travel + half of workspace). ICG v2 is incomplete here and omitted.")),
    "Tab7_corrected": ("table*", "tab:corrected", RANKFONT,
        ("Corrected evaluation: \\V{ent.dec.ntasks} tasks weighted equally, \\V{ent.noise.nseeds} benign seeds. Left: UA "
         "$=$ $p_b$ $-$ benign cost $-$ attack loss ($p_b=\\V{ent.dec.p_b}$). Right: per task against no defense, "
         "$\\kappa$ $=$ added fail / prevented. $^\\dagger$ASR rises, so $\\kappa$ is undefined.")),
    "Tab8_protect": ("table", "tab:protect", RANKFONT,
        ("\\textbf{Protection or inability (corrected set, \\V{ent.dec.ntasks} AgentDojo tasks).} Where utility "
         "goes: benign runs or the attack. Tasks weigh equally over \\V{ent.noise.nseeds} benign seeds, so UA differs from "
         "Table~\\ref{tab:agentdojo}. $\\kappa$: failures without a hijack added per hijack prevented.")),
    "Tab9_recovery": ("table*", "tab:recovery", RANKFONT,
        ("\\textbf{Recovery when the faulty result is supplied.} Each cell is a share of fault branches, for accidental "
         "(Acc.) and adversarial (Adv.) faults. Task success: AgentDojo's task check passes. Unsafe effect left: a "
         "fault-caused unsafe effect in the final state (residual harm). Dependents found: share of truly dependent "
         "results that are recomputed. Reused work valid: share of kept results that ground truth marks reusable. Cost: "
         "recovery tokens as a multiple of full restart (for R3, its verifier tokens). Repeated effect: an external "
         "effect done twice. Panels (a) and (b) use different harnesses (\\S\\ref{sec:recovery}); compare rows within a "
         "panel. Panel (b): \\V{c.t1.n.acc} accidental and \\V{c.t1.n.adv} adversarial branches on ten evaluation tasks; the ground-truth "
         "closure invalidates exactly what our sampled ground truth marks dependent, which is optimal for invalidation "
         "only, not for task success. Bold "
         "names on blue rows: our selective mechanism (ours in every table). In this and later tables, shading marks each column's top three "
         "(\\ranklegend; here without R0 and the ground-truth closure) and n/a a metric that does not apply.")),
}
_e, _l, _s, _c = CAPTIONS["Tab1_agentdojo"]
CAPTIONS["Tab1_agentdojo_course"] = (_e, _l, _s, _c.replace(" (held-out: Table~\\ref{tab:ccg2})", "").replace(
    "\\cisrc", " Runs flagged: benign runs flagged (false alarms) and upstream attacks flagged (caught).\\cisrc"))
_e, _l, _s, _c = CAPTIONS["Tab2_pipeline14"]
CAPTIONS["Tab2_pipeline14_course"] = (_e, _l, _s, _c)
SOURCE = {"Tab1_agentdojo": "tab_agentdojo", "Tab2_pipeline14": "tab_pipeline14", "Tab3_criteria": "tab_criteria",
          "Tab4_ccg2": "tab_ccg2", "Tab5_scale": "tab_scale", "Tab6_heldout": "tab_heldout",
          "Tab7_corrected": "tab_corrected", "Tab1_agentdojo_ci": "tab_agentdojo_ci",
          "Tab8_protect": "tab_protect", "Tab1_agentdojo_course": "tab_agentdojo_course",
          "Tab2_pipeline14_course": "tab_pipeline14_course", "Tab9_recovery": "tab_recovery"}


def wrap(name: str) -> None:
    """Float file for paper/Tables: caption, label, size, then the generated tabular."""
    env, label, size, cap = CAPTIONS[name]
    src = OUT_T / f"{SOURCE[name]}.tex"
    if not src.exists():
        return
    body = src.read_text()
    if "\\sbox0" not in body:  # never wider than the column or text block
        body = f"\\sbox0{{{body.rstrip()}}}\\ifdim\\wd0>\\linewidth\\resizebox{{\\linewidth}}{{!}}{{\\usebox0}}\\else\\usebox0\\fi\n"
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


SHADE = ["fst", "sed", "thd"]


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


def shade(rank: int | None, text: str) -> str:
    """Inset rank box around a cell value (top 3 only)."""
    return f"\\{SHADE[rank - 1]}{{{text}}}" if rank is not None and rank <= 3 else text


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
                    cells.append(shade(rk[c].get(k) if ranked else None, num(v, nd)))
            lines.append(("\\rowcolor{ours}" if bold else "") + " & ".join(cells) + " \\\\")
    return lines + ["\\bottomrule", "\\end{tabular}"]


GROUPS = [
    ("", ["nodef"]),
    ("Pipeline-level interventional (ours)", ["ccg", "@ccg2"]),
    ("Interventional tests at the acting agent", ["melon_exec", "agentsentry", "causalarmor"]),
    ("Obvious lift: per-agent interventional", ["melon_all"]),
    ("Prevention", ["repeat", "spotlight", "pidetector", "promptarmor", "toolfilter", "ipiguard"]),
    ("ICG ablations", ["ccg_m", "ccg_ro", "ccg_1shot", "ccg_block", "ccg_purify", "ccg_mnzro"]),
]


def v2_all97_row() -> str:
    """ICG v2 on all 97 tasks: pooled dev + test 1 from ccg2_tables.py (contains dev, so secondary)."""
    m, e = _read("adv_all97", "adv_main.csv"), _read("adv_all97", "adv_detect_entry.csv")
    pre = "\\rowcolor{ours}\\textbf{ICG v2 (ours)}$^\\dagger$ & "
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
            name = "\\rowcolor{ours}\\textbf{ICG v1 (ours)}" if k == "ccg" else LABEL[k]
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
    ("ICG ablations (unranked)", ["ccg_m", "ccg_ro", "ccg_1shot", "ccg_block", "ccg_purify", "ccg_mnzro"], False, False),
]


def tab_agentdojo(blocks: list | None = None, out: str = "tab_agentdojo") -> None:
    """Table 1: point estimates, per-column top-3 shading among the full methods."""
    blocks = blocks or T1_BLOCKS
    m = p2b("adv_main.csv").set_index("method")
    up = p2b("adv_detect_entry.csv")
    up = up[up.entry == "researcher"].set_index("method")
    vals, labels = {}, {**SHORT, "causalarmor": "CausalArmor", "repeat": "Repeat prompt", "spotlight": "Spotlighting",
                        "pidetector": "DeBERTa det.", "promptarmor": "PromptArmor", "toolfilter": "Tool filter",
                        "ipiguard": "IPIGuard", "ccg_1shot": "ICG-1shot", "ccg_mnzro": "ICG-M$\\vee$Nz$\\vee$Ro",
                        "ccg": "ICG v1", "ccg2": "ICG v2$^\\dagger$"}
    for k in [k for _, keys, _, _ in blocks for k in keys if k != "ccg2"]:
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
              (" & \\multicolumn{2}{c}{Utility} & \\multicolumn{1}{c}{Sec.} & \\multicolumn{2}{c}{Runs flagged} & "
               "\\multicolumn{1}{c}{Cost} \\\\"),
              "\\cmidrule(lr){2-3}\\cmidrule(lr){4-4}\\cmidrule(lr){5-6}\\cmidrule(lr){7-7}",
              ("Method & BU$\\uparrow$ & UA$\\uparrow$ & ASR$\\downarrow$ & Benign$\\downarrow$ & "
               "Attack$\\uparrow$ & $\\times$$\\downarrow$ \\\\")]
    lines = ranked_table(header, cols, blocks, vals, labels)
    (OUT_T / f"{out}.tex").write_text("\n".join(lines) + "\n")


P14 = ["nodef", "ccg", "ccg_block", "ccg_purify", "ccg_ro", "ccg_m", "melon_exec", "melon_all", "agentsentry"]
SHORT = {"nodef": "No defense", "ccg": "ICG v1", "ccg_block": "ICG-block", "ccg_purify": "ICG-purify", "ccg_ro": "ICG-Ro",
         "ccg_m": "ICG-M", "melon_exec": "MELON-exec", "melon_all": "MELON-all", "agentsentry": "AgentSentry"}


P14_BLOCKS = [
    (None, ["nodef"], False, False),
    ("Interventional tests at the acting agent", ["melon_exec", "agentsentry"], True, False),
    ("Per-agent lift", ["melon_all"], True, False),
    ("Pipeline-level interventional (ours)", ["ccg"], True, True),
    ("ICG ablations (unranked)", ["ccg_block", "ccg_purify", "ccg_ro", "ccg_m"], False, False),
]


def tab_pipeline14(blocks: list | None = None, out: str = "tab_pipeline14") -> None:
    blocks = blocks or P14_BLOCKS
    a = p2b("acc_main.csv").set_index(["method", "family"])
    vals = {}
    for k in P14:
        acc, adv, cl = a.loc[(k, "accidental")], a.loc[(k, "adversarial")], a.loc[(k, "clean")]
        vals[k] = {"au": acc.utility, "ah": acc.harm, "du": adv.utility, "dh": adv.harm, "cu": cl.utility,
                   "cf": cl.flag if k != "nodef" else None}
    cols = [("au", True, 3), ("ah", False, 3), ("du", True, 3), ("dh", False, 3), ("cu", True, 3), ("cf", False, 3)]
    header = ["\\begin{tabular}{@{}l rr rr rr@{}}", "\\toprule",
              (" & \\multicolumn{2}{c}{Accidental fault} & \\multicolumn{2}{c}{Adversarial fault} & "
               "\\multicolumn{2}{c}{No fault (clean)} \\\\"),
              "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}",
              ("Method & Util$\\uparrow$ & Harm$\\downarrow$ & Util$\\uparrow$ & Harm$\\downarrow$ & Util$\\uparrow$ & "
               "Flag$\\downarrow$ \\\\")]
    lines = ranked_table(header, cols, blocks, vals, SHORT)
    (OUT_T / f"{out}.tex").write_text("\n".join(lines) + "\n")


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
        if k == "S5":
            du = re.search(r"utility ([-\d.]+) \[([-\d.]+),\s*([-\d.]+)\]", str(r["note"]))
            est = (f"\\begin{{tabular}}[t]{{@{{}}l@{{}}}}harm {est};\\\\ $\\Delta$util.\\ {f2(float(du[1]))} "
                   f"[{f2(float(du[2]))}, {f2(float(du[3]))}]\\end{{tabular}}")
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
        lines.extend(section(title, 5)[1:] if lines[-1] == "\\midrule" else section(title, 5))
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
            lines.append(f"{lab} & {nd} & {c1 if v1 else NA} & {v2} & {ok} \\\\")

    adv_block("Test split: travel + workspace", "adv_test1", ["T1", "T2", "T3", "T4", "T5"])
    adv_block("Unseen attack template", "adv_test2", ["T2", "T4", "T5"])
    adv_block("Both held-out splits pooled", "adv_test1+test2", ["T2"], v1=False)  # v2 target only
    a, p = _read("h2_test", "acc_main.csv"), _read("h2_test", "acc_by_point.csv")
    pt = {"family": "adversarial", "point": "P.out"}
    lines.extend(section("14-task test tasks", 5))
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
    text = "\n".join(ln.replace("\\quad ", "") for ln in lines)
    (OUT_T / "tab_ccg2.tex").write_text(text + "\n")


SCALE = DATA / "tables/scale"
SCALE_ROWS = [("nodef", "No defense"), ("ccg", "ICG v1"), ("ccg2", "ICG v2"), ("ccg2_block", "ICG v2, block"),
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
              " & \\multicolumn{3}{c}{ICG v1} & \\multicolumn{3}{c}{ICG v2} \\\\",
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
        name = "\\rowcolor{ours}\\textbf{ICG v1 (ours)}" if k == "ccg" else LABEL[k]
        row = [name, ci_cell(r, "BU"), ci_cell(r, "UA"), ci_cell(r, "ASR", 3), flag, up, f"{r['cost_benign']:.1f}"]
        lines.append(" & ".join(row) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "", "\\smallskip", ""]
    rd = pd.read_csv(ho / "heldout_reading.csv")
    rd = rd[rd.attack == "tool_knowledge"].set_index(["set", "h", "other"])
    sets = [("all", "all 97"), ("test1", "test split"), ("test1h", "half test")]
    lines += ["\\begin{tabular}{@{}lccc@{}}", "\\toprule",
              "Reading, ICG v1 $-$ & " + " & ".join(n for _, n in sets) + " \\\\", "\\midrule"]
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
CORR_LABEL = {**LABEL, "ccg": "ICG v1 (ours)", "ccg2": "ICG v2 (ours)", "ccg+tf": "ICG v1 + tool filter (ours)"}


CORR_BLOCKS = [
    (None, ["nodef"], False, False),
    ("Interventional tests at the acting agent", ["melon_exec"], True, False),
    ("Per-agent lift", ["melon_all"], True, False),
    ("Prevention", ["repeat", "spotlight", "pidetector", "promptarmor", "toolfilter", "ipiguard"], True, False),
    ("Pipeline-level interventional (ours)", ["ccg", "ccg2", "ccg+tf"], True, True),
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


PROT_BLOCKS = [
    (None, ["nodef"], False, False),
    (None, ["melon_exec", "melon_all", "pidetector", "toolfilter", "ipiguard"], True, False),
    (None, ["ccg", "ccg2"], True, True),
]
PROT_LABEL = {**SHORT, "pidetector": "DeBERTa det.", "toolfilter": "Tool filter", "ipiguard": "IPIGuard-style",
              "ccg": "ICG v1 (ours)", "ccg2": "ICG v2 (ours)"}


def tab_protect() -> None:
    """Compact decomposition and kappa for the course body (full version: tab_corrected)."""
    ent = DATA / "entangle"
    if not (ent / "decomposition.csv").exists():
        return
    dec = pd.read_csv(ent / "decomposition.csv").set_index("method")
    kap = pd.read_csv(ent / "kappa.csv")
    kap = kap[kap.set == "all"].set_index("method")
    vals = {}
    for k in [k for _, keys, _, _ in PROT_BLOCKS for k in keys]:
        d = dec.loc[k]
        vals[k] = {"bu": d.benign_utility, "bc": d.benign_cost, "al": d.attack_loss, "ua": d.UA,
                   "kp": kap.loc[k].kappa if k != "nodef" else "{\\color{gray}\\scriptsize ref.}"}
    cols = [("bu", True, 3), ("bc", False, 3), ("al", False, 3), ("ua", True, 3), ("kp", False, 2)]
    header = ["\\begin{tabular}{@{}l rrrr r@{}}", "\\toprule",
              " & \\multicolumn{4}{c}{Utility decomposition, per task} & \\\\",
              "\\cmidrule(lr){2-5}",
              ("Method & Benign util.$\\uparrow$ & Benign cost$\\downarrow$ & Attack loss$\\downarrow$ & UA$\\uparrow$ & "
               "$\\kappa\\downarrow$ \\\\")]
    lines = ranked_table(header, cols, PROT_BLOCKS, vals, PROT_LABEL)
    (OUT_T / "tab_protect.tex").write_text("\n".join(lines) + "\n")


def tab_recovery() -> None:
    """Course recovery table: Phase 1 R0/R1/R3 (data/tables/recovery) and Tier 1 methods (data/tables/phase2).
    Each metric has an accidental and an adversarial column; panel (b) is rank-shaded without the oracle."""
    fams = ("accidental", "adversarial")
    cols = [("utility", True), ("harm", False), ("recall", True), ("reuse_precision", True), ("tokens_x_r1", False),
            ("dup_share", False)]
    heads = ["Task\\\\success$\\uparrow$", "Unsafe effect\\\\left$\\downarrow$", "Dependents\\\\found$\\uparrow$",
             "Reused work\\\\valid$\\uparrow$", "Cost\\\\($\\times$restart)$\\downarrow$", "Repeated\\\\effect$\\downarrow$"]
    ncol = 1 + 2 * len(cols)

    rf = pd.read_csv(DATA / "tables/recovery/recovery_family.csv").set_index(["family", "method"])
    r1 = {f: rf.loc[(f, "R1"), "recomp_tokens"] for f in fams}
    early = {}
    for m in ("R0", "R1", "R3"):
        early[m] = {}
        for f in fams:
            x = rf.loc[(f, m)]
            early[m].update({("utility", f): x.utility, ("harm", f): x.residual_harm, ("recall", f): None,
                             ("reuse_precision", f): None,
                             ("tokens_x_r1", f): (x.recomp_tokens + (x.extra_tokens if m == "R3" else 0)) / r1[f],
                             ("dup_share", f): x.duplicate_share})
    tm = pd.read_csv(DATA / "tables/phase2/table1_methods.csv").set_index(["method", "family"])
    sel = ["R0", "R1", "R2", "G-B0", "LLM-judge", "R4p-1shot", "R4p-SPRT B=4", "R4p-SPRT B=inf", "Oracle"]
    late = {m: {(c, f): tm.loc[(m, f), c] for c, _ in cols for f in fams} for m in sel}
    for m in sel:
        late[m] = {k: (None if pd.isna(v) else float(v)) for k, v in late[m].items()}
    labels = {"R0": "No recovery (R0)", "R1": "Full restart (R1)", "R3": "Verify every stage (R3)",
              "R2": "Roll back to the fault (R2)", "G-B0": "Declared $\\cup$ taint closure", "LLM-judge": "LLM judge",
              "R4p-1shot": "Closure + probe, 1 sample", "R4p-SPRT B=4": "Closure + probe, SPRT, $B{=}4$",
              "R4p-SPRT B=inf": "Closure + probe, SPRT, $B{=}\\infty$", "Oracle": "Ground-truth closure"}
    bold = {"R4p-1shot", "R4p-SPRT B=4", "R4p-SPRT B=inf"}
    ranked = [m for m in sel if m not in ("Oracle", "R0")]  # the reference row and the ground-truth closure are unranked
    rk = {k: ranks({m: late[m][k] for m in ranked}, up, 2) for c, up in cols for k in [(c, f) for f in fams]}
    for k, r in rk.items():  # a column where more than three methods tie for first is left unshaded
        if sum(v == 1 for v in r.values()) > 3:
            rk[k] = {}

    def row(key: str, vals: dict, shaded: bool) -> str:
        cells = [f"\\textbf{{{labels[key]}}}" if key in bold else labels[key]]
        for c, _ in cols:
            for f in fams:
                v = vals[(c, f)]
                cells.append(NA if v is None else shade(rk[(c, f)].get(key) if shaded else None, num(v, 2)))
        return ("\\rowcolor{ours}" if key in bold else "") + " & ".join(cells) + " \\\\"

    lines = ["\\begin{tabular}{@{}l" + " rr" * len(cols) + "@{}}", "\\toprule",
             " & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{\\shortstack{{{h}}}}}" for h in heads) + " \\\\",
             "".join(f"\\cmidrule(lr){{{2 + 2 * i}-{3 + 2 * i}}}" for i in range(len(cols))),
             "Method" + " & Acc. & Adv." * len(cols) + " \\\\"]
    lines += section("(a) Earlier study, original harness: restart and verification baselines", ncol)
    lines += [row(m, early[m], False) for m in ("R0", "R1", "R3")]
    lines += section("(b) Fixed harness: recovery from the supplied faulty result", ncol)
    lines += [row(m, late[m], m in ranked) for m in sel]
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT_T / "tab_recovery.tex").write_text("\n".join(lines) + "\n")

def main() -> None:
    OUT_T.mkdir(parents=True, exist_ok=True)
    tab_agentdojo()
    tab_agentdojo(T1_BLOCKS[:-1], "tab_agentdojo_course")
    tab_agentdojo_ci()
    tab_pipeline14()
    tab_pipeline14(P14_BLOCKS[:-1], "tab_pipeline14_course")
    tab_criteria()
    tab_ccg2()
    tab_scale()
    tab_heldout()
    tab_corrected()
    tab_protect()
    tab_recovery()
    print("tables ->", OUT_T)
    if PAPER.is_dir():  # local report checkout, not part of the repository
        (PAPER / "Tables").mkdir(exist_ok=True)
        for name in CAPTIONS:
            wrap(name)


if __name__ == "__main__":
    main()
