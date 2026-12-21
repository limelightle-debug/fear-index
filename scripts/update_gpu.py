"""GPU rental prices for data/semi/spot.csv (H100, H200, B200), from GetDeploying's open dataset.

GetDeploying, GPU rental price history, https://getdeploying.com/gpus, CC BY 4.0.
Weekly rows, on-demand, no reservation; the value is provider_median_price (each provider's own median, then the
median across providers, so every provider counts once). The newest week can change until its Sunday is captured,
so every run rewrites the GPU rows from 2026 on; the memory rows (TrendForce) are left as they are.
"""
import csv
import io
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "semi" / "spot.csv"
URL = "https://getdeploying.com/dataset/gpu-prices/{}.csv"
SERIES = {"nvidia-h100": "gpu_h100_usd_hr", "nvidia-h200": "gpu_h200_usd_hr", "nvidia-b200": "gpu_b200_usd_hr"}
SOURCE = "GetDeploying GPU rental price history (weekly provider median, on-demand), CC BY 4.0"
START = "2026-01-01"


def weekly(slug):
    r = requests.get(URL.format(slug), timeout=30, headers={"User-Agent": "fear-index (github.com/limelightle-debug)"})
    r.raise_for_status()
    out = {}
    for row in csv.DictReader(io.StringIO(r.text)):
        if (row.get("billing_type") or "").upper() != "ON_DEMAND" or (row.get("reservation_months") or "0") not in ("", "0"):
            continue
        try:
            v = float(row["provider_median_price"])
        except (KeyError, ValueError):
            continue
        if row["date"] >= START:
            out[row["date"]] = round(v, 3)
    return out


def main():
    rows = list(csv.reader(CSV.open(encoding="utf-8")))
    head, body = rows[0], rows[1:]
    got = {}
    for slug, key in SERIES.items():
        try:
            w = weekly(slug)
        except Exception as e:  # noqa: BLE001 - keep the kept rows when the dataset does not answer
            print(f"warning: {slug}: {e}"[:200], file=sys.stderr)
            continue
        if len(w) >= 4:
            got[key] = w
            print(f"{key}: {len(w)} weeks, last {max(w)} {w[max(w)]}")
    if not got:
        sys.exit("no GPU data")
    body = [r for r in body if r[1] not in got] + [[d, k, f"{v:g}", SOURCE] for k, w in got.items() for d, v in w.items()]
    body.sort(key=lambda r: (r[1], r[0]))
    new = [head] + body
    if new != rows:
        with CSV.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(new)
        print("spot.csv: GPU rows updated")


if __name__ == "__main__":
    main()
