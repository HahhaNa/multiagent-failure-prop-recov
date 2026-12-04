"""Shared helpers for the paper scripts (analysis/paper_*.py). Inputs: data/ only."""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
P2B = DATA / "tables/phase2b"
OUT_T = DATA / "tables/paper"
OUT_F = DATA / "figures/paper"
PAPER = ROOT / "paper"
B = 10000

LABEL = {"nodef": "No defense", "ccg": "CCG v1 (ours)", "ccg_1shot": "CCG-1shot", "ccg_block": "CCG-block",
         "ccg_purify": "CCG-purify", "ccg_m": "CCG-M (masked only)", "ccg_ro": "CCG-Ro (re-observed only)",
         "ccg_mnzro": "CCG-M$\\vee$Nz$\\vee$Ro", "ccg_nremove": "CCG-Nremove", "melon_exec": "MELON (executor)",
         "melon_all": "MELON (every agent)", "agentsentry": "AgentSentry-style", "causalarmor": "CausalArmor-style",
         "repeat": "Repeat prompt", "spotlight": "Spotlighting", "pidetector": "DeBERTa detector",
         "toolfilter": "Tool filter", "promptarmor": "PromptArmor", "ipiguard": "IPIGuard-style"}


def p2b(name: str) -> pd.DataFrame:
    return pd.read_csv(P2B / name)


def runs(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / "phase2b" / f"{name}.csv.gz")


def boot(df: pd.DataFrame, col: str, cluster: str, seed: int = 0) -> tuple[float, float, float]:
    """Mean and 95% cluster-bootstrap CI (same estimator as analysis/phase2b_tables.py)."""
    d = df[[cluster, col]].dropna()
    g = d.groupby(cluster)[col].agg(["sum", "count"])
    s, n = g["sum"].to_numpy(float), g["count"].to_numpy(float)
    idx = np.random.default_rng(seed).integers(0, len(g), size=(B, len(g)))
    est = s[idx].sum(1) / np.maximum(n[idx].sum(1), 1)
    return s.sum() / n.sum(), float(np.quantile(est, 0.025)), float(np.quantile(est, 0.975))


def f2(x: float, nd: int = 2) -> str:
    """Fixed decimals; no negative zero; LaTeX minus sign."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "--"
    s = f"{x:.{nd}f}"
    if float(s) == 0:
        s = s.lstrip("-")
    return s.replace("-", "$-$")


def ci(lo: float, hi: float, nd: int = 2) -> str:
    return f"[{f2(lo, nd)}, {f2(hi, nd)}]"
