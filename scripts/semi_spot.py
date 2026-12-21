"""Monthly semiconductor spot-price check: chart + peak/trough signals from data/semi/spot.csv.

Usage: python scripts/semi_spot.py [out.png]
Prints a short Japanese summary (one block per series) and writes the chart.

Signals (weeks counted by date, so missing weeks do not matter):
  天井の可能性: no new high for 4+ weeks and the latest value is 5%+ below the high
  底打ちの可能性: after a 10%+ fall from the high, no new low for 4+ weeks and the latest value is 5%+ above the low
"""
import csv
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as md
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "semi" / "spot.csv"
NAMES = {
    "nand_512gb_tlc_wafer_spot": "NAND 512Gb TLCウエハー（スポット、ドル）",
    "ddr4_8gb_1gx8_3200_spot": "DDR4 1Gx8 3200（スポット、ドル）",
    "gpu_h100_usd_hr": "H100（提示価格の中央値、ドル/時）",
    "gpu_h200_usd_hr": "H200（提示価格の中央値、ドル/時）",
    "gpu_b200_usd_hr": "B200（提示価格の中央値、ドル/時）",
}


def load():
    s = defaultdict(list)
    for r in csv.DictReader(open(CSV, encoding="utf-8")):
        s[r["series"]].append((date.fromisoformat(r["date"]), float(r["value"])))
    for k in s:
        s[k].sort()
    return s


def signal(pts):
    ys = [v for _, v in pts]
    hi_i = max(range(len(ys)), key=lambda i: ys[i])
    hi, last = ys[hi_i], ys[-1]
    since_hi = (pts[-1][0] - pts[hi_i][0]).days // 7
    lo_i = hi_i + min(range(len(ys) - hi_i), key=lambda i: ys[hi_i + i])
    lo, since_lo = ys[lo_i], (pts[-1][0] - pts[lo_i][0]).days // 7
    out = {"hi": hi, "hi_d": pts[hi_i][0], "lo": lo, "lo_d": pts[lo_i][0], "last": last, "last_d": pts[-1][0],
           "from_hi": last / hi - 1, "from_lo": last / lo - 1, "since_hi": since_hi, "since_lo": since_lo}
    sig = []
    if since_hi >= 4 and out["from_hi"] <= -0.05:
        sig.append("天井の可能性")
    if lo / hi - 1 <= -0.10 and since_lo >= 4 and out["from_lo"] >= 0.05:
        sig.append("底打ちの可能性")
    out["signals"] = sig
    return out


def summary(s):
    lines = []
    for k, name in NAMES.items():
        if k not in s:
            continue
        g = signal(s[k])
        lines.append(
            f"{name}\n"
            f"  最新 {g['last']:.2f}（{g['last_d']:%-m/%-d}）\n"
            f"  高値 {g['hi']:.2f}（{g['hi_d']:%-m/%-d}）から {g['from_hi']*100:+.0f}%、高値更新なし {g['since_hi']}週\n"
            f"  高値後の安値 {g['lo']:.2f}（{g['lo_d']:%-m/%-d}）から {g['from_lo']*100:+.0f}%\n"
            f"  シグナル：{'、'.join(g['signals']) or 'なし'}")
    return "\n".join(lines)


def chart(s, out):
    for f in fm.findSystemFonts():
        if "NotoSansCJK-Regular" in f:
            fm.fontManager.addfont(f)
            plt.rcParams["font.family"] = "Noto Sans CJK JP"
    TXT, SUB, GRID = "#222", "#666", "#e6e6e6"
    C = ["#257de0", "#f47230", "#00b894"]
    fig, ax = plt.subplots(3, 1, figsize=(8, 10.5), sharex=True, gridspec_kw={"hspace": .42})

    def single(a, key, title):
        pts = s[key]
        xs, ys = [d for d, _ in pts], [v for _, v in pts]
        a.plot(xs, ys, color=C[0], lw=2, marker="o", ms=4)
        g = signal(pts)
        i = ys.index(g["hi"])
        a.annotate(f"高値 {g['hi']:.2f}（{g['hi_d']:%m/%d}）", (xs[i], ys[i]), xytext=(0, 8),
                   textcoords="offset points", ha="center", fontsize=9, color=TXT)
        lo, hi = min(ys), max(ys)
        a.set_ylim(lo - (hi - lo) * .12, hi + (hi - lo) * .18)
        a.annotate(f"{ys[-1]:.2f}（{xs[-1]:%m/%d}）\n高値から{g['from_hi']*100:+.0f}%", (xs[-1], ys[-1]),
                   xytext=(8, 0), textcoords="offset points", va="center", fontsize=9, color=TXT)
        a.set_title(title, loc="left", fontsize=11, color=TXT)
        a.yaxis.set_major_locator(plt.MaxNLocator(integer=True, steps=[1, 2, 5, 10]))

    single(ax[0], "nand_512gb_tlc_wafer_spot", "NAND：512Gb TLCウエハーのスポット価格（ドル）")
    single(ax[1], "ddr4_8gb_1gx8_3200_spot", "DRAM：DDR4 主力品（1Gx8 3200MT/s）のスポット価格（ドル）")
    for key, name, c in [("gpu_b200_usd_hr", "B200", C[2]), ("gpu_h200_usd_hr", "H200", C[1]),
                         ("gpu_h100_usd_hr", "H100", C[0])]:
        if key not in s:
            continue
        xs, ys = [d for d, _ in s[key]], [v for _, v in s[key]]
        ax[2].plot(xs, ys, color=c, lw=2, label=name)
        ax[2].annotate(f"{name} {ys[-1]:.2f}", (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points",
                       va="center", fontsize=9, color=TXT)
    ax[2].set_title("GPUの貸し出し料金（提示価格の中央値、ドル/1時間、週次）", loc="left", fontsize=11, color=TXT)
    ax[2].legend(loc="upper left", frameon=False, fontsize=9)
    first = min(d for v in s.values() for d, _ in v)
    last = max(d for v in s.values() for d, _ in v)
    start = date(first.year, first.month, 1)
    months, y, m = [], start.year, start.month
    while date(y, m, 1) <= last:
        months.append(date(y, m, 1))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    for a in ax:
        a.grid(axis="y", color=GRID, lw=.8)
        a.set_axisbelow(True)
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            a.spines[sp].set_color("#bbb")
        a.tick_params(colors=SUB, labelsize=9)
    ax[2].set_xticks(months)
    ax[2].xaxis.set_major_formatter(md.DateFormatter("%-m月"))
    pad = (last - start) * 0.08
    ax[2].set_xlim(start, last + pad)
    fig.suptitle(f"半導体の値段：{start:%Y年%-m月}から", x=.06, ha="left", fontsize=14, color=TXT,
                 fontweight="bold", y=.965)
    fig.text(.06, .03, "出所：TrendForce（各週のスポット価格の報告の「今週」の値。取得できた週のみ点で表示。11月のNANDの日付は報告週に合わせた）\n"
             "GetDeploying（GPU貸し出し料金の公開データ、提供会社ごとの中央値の週次中央値、CC BY 4.0。取引価格ではない）", fontsize=7.5, color=SUB)
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")


if __name__ == "__main__":
    s = load()
    chart(s, sys.argv[1] if len(sys.argv) > 1 else "semi_spot.png")
    print(summary(s))
