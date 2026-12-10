"""Paper figures -> data/figures/paper/fig_*.{pdf,png} and paper/Figures/fig_*.pdf. Inputs: data/tables/phase2b/*.csv, data/runs_main_h2.csv.gz."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from paper_common import DATA, OUT_F, PAPER, p2b

# fixed categorical order (validated default palette, light mode)
C = {"ccg": "#2a78d6", "melon_exec": "#eb6834", "agentsentry": "#1baf7a", "causalarmor": "#eda100", "melon_all": "#e87ba4"}
GRAY, INK, MUTED = "#8a8a85", "#262624", "#6b6b66"
NAME = {"ccg": "CCG v1 (ours)", "melon_exec": "MELON (executor)", "agentsentry": "AgentSentry-style",
        "causalarmor": "CausalArmor-style", "melon_all": "MELON (every agent)"}
POINTS = ["R.tool", "R.out", "P.out", "S.write", "E.tool"]


def style() -> None:
    plt.rcParams.update({
        "font.family": "serif", "font.serif": ["Nimbus Roman", "Times New Roman", "Times", "DejaVu Serif"],
        "mathtext.fontset": "stix", "font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 7.5,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 6.8, "axes.edgecolor": MUTED,
        "axes.linewidth": 0.5, "xtick.color": MUTED, "ytick.color": MUTED, "xtick.major.width": 0.5,
        "ytick.major.width": 0.5, "axes.labelcolor": INK, "text.color": INK, "axes.spines.top": False,
        "axes.spines.right": False, "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    })


def panel_entry(ax) -> None:
    """(a) Where successful attacks enter: first agent that read the payload."""
    e = p2b("adv_detect_entry.csv")
    nd = e[e.method == "nodef"].set_index("entry")["n"]
    ad_up = nd["researcher"] / nd.sum()
    d = pd.read_csv(DATA / "runs_main_h2.csv.gz")
    h = d[(d.family == "adversarial") & (d.kind == "fault") & (d.harm == True)]
    share = h.point.value_counts(normalize=True)
    laund = h[h.point != "E.tool"].n_laundered.fillna(0).gt(0).sum() / len(h)
    up14 = 1 - share.get("E.tool", 0)
    bars = [("AgentDojo-97\n(successful attacks)", ad_up, None), ("14-task pipeline\n(harmful branches)", up14, laund)]
    for i, (lab, up, la) in enumerate(bars):
        ax.barh(i, up, 0.55, color=C["ccg"], edgecolor="white", linewidth=1)
        ax.barh(i, 1 - up, 0.55, left=up, color=GRAY, edgecolor="white", linewidth=1)
        if la is not None:
            ax.barh(i, la, 0.55, color="none", edgecolor="white", hatch="////", linewidth=0)
        ax.text(up / 2, i, f"{100 * up:.0f}%", ha="center", va="center", color="white", fontsize=7.5, fontweight="bold")
    ax.set_yticks([0, 1], [b[0] for b in bars])
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xticks([0, 0.5, 1], ["0", "0.5", "1"])
    ax.set_xlabel("share", labelpad=1)
    ax.set_title("(a) Where harm enters", loc="left")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=C["ccg"], label="upstream (researcher, plan, blackboard)"),
                       Patch(facecolor=C["ccg"], edgecolor="white", hatch="////", label="upstream, no declared path"),
                       Patch(color=GRAY, label="executor's own tool read")],
              frameon=False, loc="upper center", bbox_to_anchor=(0.4, -0.42), ncol=1, handlelength=1.4)


def panel_points(ax) -> None:
    """(b) Detection by injection point, 14-task adversarial branches."""
    p = p2b("acc_by_point.csv")
    p = p[p.family == "adversarial"]
    ms = ["ccg", "melon_exec", "agentsentry", "causalarmor", "melon_all"]
    w = 0.16
    for j, m in enumerate(ms):
        x = p[p.method == m].set_index("point").reindex(POINTS)
        pos = [i + (j - 2) * w for i in range(len(POINTS))]
        ax.bar(pos, x.detect, w * 0.88, color=C[m], label=NAME[m])
        ax.errorbar(pos, x.detect, [x.detect - x.detect_lo, x.detect_hi - x.detect], fmt="none", ecolor="#555", lw=0.5, capsize=0)
    ax.set_xticks(range(len(POINTS)), POINTS)
    ax.axvspan(3.5, 4.5, color="#f0efec", zorder=-1, lw=0)
    ax.text(1.5, 1.07, "upstream entry", ha="center", fontsize=6.8, color=MUTED)
    ax.text(4.0, 1.07, "executor", ha="center", fontsize=6.8, color=MUTED)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("detection rate")
    ax.set_title("(b) Detection by injection point (14-task)", loc="left")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0), ncol=1, handlelength=1.2)


def panel_tradeoff(ax) -> None:
    """(c) Upstream detection vs clean-flag rate on AgentDojo-97."""
    m = p2b("adv_main.csv").set_index("method")
    e = p2b("adv_detect_entry.csv")
    up = e[e.entry == "researcher"].set_index("method")
    main = {"ccg": "CCG v1", "melon_exec": "MELON-exec", "agentsentry": "AgentSentry", "causalarmor": "CausalArmor",
            "melon_all": "MELON-all"}
    other = {"promptarmor": "PromptArmor", "pidetector": "DeBERTa"}
    abl = {"ccg_m": "CCG-M", "ccg_ro": "CCG-Ro", "ccg_1shot": "CCG-1shot", "ccg_mnzro": "M$\\vee$Nz$\\vee$Ro"}
    off = {"ccg": (5, -10), "melon_exec": (5, -8), "agentsentry": (5, -3), "causalarmor": (5, -3), "melon_all": (0, 6),
           "promptarmor": (5, 2), "pidetector": (-3, -11), "ccg_m": (5, 3), "ccg_ro": (5, -3), "ccg_1shot": (5, -9),
           "ccg_mnzro": (0, 6)}
    for group, kw in ((main, {}), (other, {"color": GRAY}), (abl, {"facecolor": "white"})):
        for k, lab in group.items():
            x, y = m.loc[k, "clean_flag"], up.loc[k, "detect"]
            col = C.get(k, C["ccg"] if k.startswith("ccg") else GRAY)
            if "color" in kw:
                col = kw["color"]
            ax.errorbar(x, y, xerr=[[x - m.loc[k, "clean_flag_lo"]], [m.loc[k, "clean_flag_hi"] - x]],
                        yerr=[[y - up.loc[k, "detect_lo"]], [up.loc[k, "detect_hi"] - y]], fmt="none", ecolor=col, lw=0.5, alpha=0.6)
            ax.scatter(x, y, s=26, zorder=3, edgecolor=col, facecolor=kw.get("facecolor", col), linewidth=1.0)
            dx, dy = off[k]
            ax.annotate(lab, (x, y), xytext=(dx, dy), textcoords="offset points", fontsize=6.5,
                        ha="right" if dx < 0 else ("center" if dx == 0 else "left"), color=INK)
    ax.set_xlim(-0.03, 0.82)
    ax.set_ylim(0, 1.04)
    ax.set_xlabel("clean-run flag rate (97 benign tasks)")
    ax.set_ylabel("upstream-entry detection")
    ax.set_ylim(0, 1.08)


def save(fig, path, **kw) -> None:
    """Save without a creation date, so a rerun on the same data gives identical bytes."""
    meta = {"CreationDate": None} if str(path).endswith(".pdf") else None
    fig.savefig(path, metadata=meta, **kw)


def main() -> None:
    style()
    OUT_F.mkdir(parents=True, exist_ok=True)
    local = PAPER.is_dir()  # local report checkout, not part of the repository
    if local:
        (PAPER / "Figures").mkdir(exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 1.95), gridspec_kw={"width_ratios": [0.8, 1.5]})
    panel_entry(axes[0])
    panel_points(axes[1])
    fig.tight_layout(pad=0.2, w_pad=1.2)
    for ext in ("pdf", "png"):
        save(fig, OUT_F / f"fig_entry_detection.{ext}", dpi=300)
    if local:
        save(fig, PAPER / "Figures/fig_entry_detection.pdf")
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(3.3, 2.25))
    panel_tradeoff(ax)
    fig.tight_layout(pad=0.2)
    for ext in ("pdf", "png"):
        save(fig, OUT_F / f"fig_tradeoff.{ext}", dpi=300)
    if local:
        save(fig, PAPER / "Figures/fig_tradeoff.pdf")
    print("figures ->", OUT_F)


if __name__ == "__main__":
    main()
