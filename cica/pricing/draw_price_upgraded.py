from pathlib import Path
import csv, json
from fractions import Fraction
import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch, Rectangle

DATA_DIR = Path(r"E:/Users/24qxh/Desktop/CICA_Elsevier/1-数据/pricing")
OUT_DIR = Path(r"C:/Users/24qxh/.gemini/antigravity/scratch/CICA_Elsevier_Upgraded")
OUT_DIR.mkdir(parents=True, exist_ok=True)

mpl.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
    "axes.unicode_minus": False,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.size": 8.5,
    "axes.linewidth": 0.8,
    "xtick.major.width": 0.75,
    "ytick.major.width": 0.75,
})

cn_reg = FontProperties(fname="C:/Windows/Fonts/msyh.ttc", size=8.5)
cn_bold = FontProperties(fname="C:/Windows/Fonts/msyhbd.ttc", size=8.8)
cn_small = FontProperties(fname="C:/Windows/Fonts/msyh.ttc", size=7.6)
cn_tiny = FontProperties(fname="C:/Windows/Fonts/msyh.ttc", size=7.2)

data = list(csv.DictReader(open(DATA_DIR / "local_sync.csv", encoding="utf-8-sig")))
archive = list(csv.DictReader(open(DATA_DIR / "投资决策前沿.csv", encoding="utf-8-sig")))

# Harmonious Nature/Energy academic palette (aligned with Fig 3 & Fig 4)
INK = "#1B365D"      # Deep academic navy
TEAL = "#2A8C82"     # Slate teal
AMBER = "#D97724"    # Warm terracotta
CRIMSON = "#B83A3A"  # Muted crimson
MUTED = "#6E7E8A"    # Cool gray
GRID = "#E4E9EE"

R_COLORS = {
    1: "#D7ECE9",
    2: "#9FD1CB",
    3: "#5FA9A6",
    4: "#357B8C",
    5: "#25587B",
    8: "#1B365D",
}

fig, (ax, ax_b) = plt.subplots(
    1, 2, figsize=(8.2, 4.45),
    gridspec_kw={"width_ratios": [1.34, 1.0]}
)
fig.patch.set_facecolor("white")
fig.subplots_adjust(left=0.165, right=0.965, top=0.84, bottom=0.145, wspace=0.28)

# ==================== Panel (a): Four-city optimal quota addition ====================
ax.set_xlim(0, 7)
ax.set_ylim(-0.65, 12.25)
ax.set_xticks(range(8))
ax.set_yticks([])
ax.spines[["left", "top", "right"]].set_visible(False)
ax.spines["bottom"].set_color(MUTED)
ax.tick_params(axis="x", colors="#2C3E50", labelsize=8.2)
ax.set_xlabel("单位接入增容价格 $p$（标准化单位）", fontproperties=cn_reg, color="#1F2D3D", labelpad=5)

# Subtle vertical price guides
for xv in range(1, 7):
    ax.axvline(xv, color=GRID, lw=0.65, ls="--", zorder=0)

city_cn = ["深圳 (49%)", "北京 (74%)", "上海 (66%)", "重庆 (74%)"]
level_cn = ["原始", "4×", "16×"]

# Subtle group separators between cities
for g_idx in range(1, 4):
    y_sep = 11.35 - (3 * g_idx - 0.5) - 0.27 * (g_idx - 0.5)
    ax.axhline(y_sep, color="#D5DDE5", lw=0.7, ls="-", xmin=-0.20, xmax=1.0, clip_on=False, zorder=1)

for i, row in enumerate(data):
    c, l = row["city"], row["level"]
    t = {"observed": "tight"}.get(l, l)
    res = json.loads((DATA_DIR / f"{c}_pricecheck_{t}.json").read_text("utf-8"))
    pts = sorted(set((x["extra"], x["capital"]) for x in res if x["mode"] in ["cost", "min"]))
    old = sorted((int(x["added_access"]), int(x["capital"])) for x in archive if x["city"] == c and x["level"] == l)
    assert (pts[0], pts[-1]) == (old[0], old[-1])
    if len(old) == 3:
        pts = old
    pp = [float(Fraction(a[1] - b1[1], b1[0] - a[0])) for a, b1 in zip(pts, pts[1:])][::-1]
    assert pp == sorted(pp)

    y = 11.35 - i - 0.28 * (i // 3)
    if i % 3 == 1:
        ax.text(-1.28, y, city_cn[i // 3], fontproperties=cn_bold, fontsize=8.4,
                ha="center", va="center", color=INK)
    ax.text(-0.18, y, level_cn[i % 3], fontproperties=cn_small,
            ha="right", va="center", color="#3A4B5C")

    for (r, k), left, right in zip(pts[::-1], [0] + pp, pp + [7]):
        col = R_COLORS[r]
        rect = Rectangle((left, y - 0.37), right - left, 0.74,
                         fc=col, ec="white", lw=0.9, zorder=2)
        ax.add_patch(rect)
        txt_col = "white" if r >= 4 else "#102A43"
        ax.text((left + right) / 2, y, f"{r}", ha="center", va="center",
                color=txt_col, fontsize=8.2, weight="bold", zorder=3)

    for p in pp:
        ax.plot(p, y, "o", ms=4.6, mfc="white", mec=CRIMSON, mew=1.25, zorder=4)

# Compact top color legend for R inside figure header of panel (a)
leg_items = [(1, "1"), (2, "2"), (3, "3"), (4, "4"), (5, "5"), (8, "8")]
x0 = 0.0
ax.text(0.0, 12.68, "最优补额 $R$：", fontproperties=cn_small, color="#3A4B5C", va="center", clip_on=False)
for idx, (rv, lbl) in enumerate(leg_items):
    xb = 1.65 + idx * 0.76
    ax.add_patch(Rectangle((xb, 12.46), 0.30, 0.44, fc=R_COLORS[rv], ec="white", lw=0.6, clip_on=False))
    ax.text(xb + 0.37, 12.68, lbl, fontsize=7.6, color="#2C3E50", va="center", clip_on=False)
ax.plot(6.28, 12.68, "o", ms=4.2, mfc="white", mec=CRIMSON, mew=1.2, clip_on=False)
ax.text(6.46, 12.68, "临界价", fontproperties=cn_tiny, color=CRIMSON, va="center", clip_on=False)

ax.text(0.0, 1.095, "(a) 四城紧接入情景下的最优接入采购量与临界价格", transform=ax.transAxes,
        fontproperties=cn_bold, color=INK)

# ==================== Panel (b): Chongqing 4x Lower Envelope ====================
x = np.linspace(0, 7, 701)
y5 = 5 * x
y4 = 2 + 4 * x
y3 = 7 + 3 * x
env = np.minimum.reduce([y5, y4, y3])

# Shaded regime bands
ax_b.axvspan(0, 2, color="#EDF4F8", alpha=0.75, zorder=0)
ax_b.axvspan(2, 5, color="#FDF3E7", alpha=0.80, zorder=0)
ax_b.axvspan(5, 7, color="#EDF6F5", alpha=0.75, zorder=0)

# Regime top labels
ax_b.text(1.0, 34.4, "低价区\n优先补 5", fontproperties=cn_tiny, ha="center", va="top", color=INK)
ax_b.text(3.5, 34.4, "中间过渡区\n最优补 4", fontproperties=cn_tiny, ha="center", va="top", color="#A35212")
ax_b.text(5.72, 34.4, "高价换址\n优先补 3", fontproperties=cn_tiny, ha="center", va="top", color="#1E6B63")

ax_b.grid(axis="y", color=GRID, lw=0.65, ls="-", zorder=0)
ax_b.plot(x, y5, color="#25587B", ls="--", lw=1.35, label="方案 A：补 5 / 资本 6,033", zorder=2)
ax_b.plot(x, y4, color=AMBER, ls="-.", lw=1.55, label="方案 B：补 4 / 资本 6,035", zorder=2)
ax_b.plot(x, y3, color=TEAL, ls=":", lw=1.55, label="方案 C：补 3 / 资本 6,040", zorder=2)
ax_b.plot(x, env, color=INK, lw=2.3, label="全局最低总支出下包络", zorder=3)

# Breakpoints p*=2 and p*=5
for u, v, lbl, dx, dy in [(2, 10, "$p^*=2$", 0.22, -1.8), (5, 22, "$p^*=5$", 0.22, -2.0)]:
    ax_b.vlines(u, 0, v, color=MUTED, lw=0.85, ls="--", zorder=2)
    ax_b.plot(u, v, "o", mfc="white", mec=CRIMSON, mew=1.35, ms=5.2, zorder=4)
    ax_b.text(u + dx, v + dy, lbl, fontsize=7.8, color=CRIMSON, ha="left", weight="bold", zorder=5)

# Highlight gap 1.5 at p=3.5
ax_b.plot([3.5, 3.5], [16.0, 17.5], color=CRIMSON, lw=1.8, zorder=4)
ax_b.plot([3.38, 3.62], [16.0, 16.0], color=CRIMSON, lw=1.1, zorder=4)
ax_b.plot([3.38, 3.62], [17.5, 17.5], color=CRIMSON, lw=1.1, zorder=4)
ax_b.annotate(
    "两端交点 $p=3.5$\n中间方案省 1.5",
    xy=(3.53, 16.75), xytext=(4.15, 7.6),
    fontproperties=cn_tiny, color=CRIMSON,
    arrowprops=dict(arrowstyle="->", color=CRIMSON, lw=0.95, connectionstyle="arc3,rad=-0.15"),
    bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=CRIMSON, lw=0.65, alpha=0.95),
    zorder=5
)

ax_b.spines[["top", "right"]].set_visible(False)
ax_b.spines[["left", "bottom"]].set_color(MUTED)
ax_b.set_xlim(0, 7)
ax_b.set_ylim(0, 35.5)
ax_b.set_xticks(range(8))
ax_b.set_yticks(range(0, 36, 5))
ax_b.tick_params(colors="#2C3E50", labelsize=8.2)
ax_b.set_xlabel("单位接入增容价格 $p$（标准化单位）", fontproperties=cn_reg, color="#1F2D3D", labelpad=5)
ax_b.set_ylabel("总支出相对基准 6,033 的增量", fontproperties=cn_reg, color="#1F2D3D", labelpad=4)

leg = ax_b.legend(
    loc="upper left", bbox_to_anchor=(0.01, 0.84),
    frameon=True, facecolor="white", edgecolor="#D5DDE5", framealpha=0.92,
    prop=cn_tiny, handlelength=2.1, borderpad=0.45, labelspacing=0.32
)
leg.get_frame().set_linewidth(0.6)

ax_b.text(-0.04, 1.095, "(b) 重庆 4× 合同支出下包络与价格分区", transform=ax_b.transAxes,
          fontproperties=cn_bold, color=INK)

fig.savefig(OUT_DIR / "Fig5.pdf", dpi=360)
fig.savefig(OUT_DIR / "Fig5_preview.png", dpi=240)
plt.close(fig)
print("Saved upgraded Fig5.pdf and Fig5_preview.png successfully.")
