"""The US Treasury yield curve for the paper's rates panel: data/curve.json (same shape as the MRI app's).

The MRI app's own updater reads the Treasury's daily par yield curve CSV, which has answered 404 since December
2026, so its curve.json stopped at 2026-11-30. This one keeps the panel current on its own:
  - official days: FRED's copy of the Treasury constant-maturity yields (DGS1MO ... DGS30, the same numbers as the
    Treasury's par curve) and the 10-year real yield (DFII10); FRED posts a day later;
  - the latest session, while FRED has not posted it yet: CNBC's quotes for the on-the-run Treasuries (US1M ...
    US30Y), marked in "live" and replaced by the official day once FRED has it.
History (the 10Y-2Y and 10Y-3M spreads, the real yield) is carried over from the newer of this file and the MRI
app's, so nothing older is lost. The app reads whichever of the two files is newer.
"""
import csv
import io
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "curve.json"
MRI = "https://limelightle-debug.github.io/mri-app/data/curve.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
NY = ZoneInfo("America/New_York")
# key, years, FRED series, CNBC symbol
TENORS = [("1M", 1 / 12, "DGS1MO", "US1M"), ("3M", .25, "DGS3MO", "US3M"), ("6M", .5, "DGS6MO", "US6M"),
          ("1Y", 1, "DGS1", "US1Y"), ("2Y", 2, "DGS2", "US2Y"), ("3Y", 3, "DGS3", "US3Y"), ("5Y", 5, "DGS5", "US5Y"),
          ("7Y", 7, "DGS7", "US7Y"), ("10Y", 10, "DGS10", "US10Y"), ("20Y", 20, "DGS20", "US20Y"),
          ("30Y", 30, "DGS30", "US30Y")]
CNBC = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols={}"
        "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")


def get(url, timeout=(10, 60), tries=3):
    err = None
    for i in range(tries):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            err = e
            time.sleep(3 * (i + 1))
    raise err


def fred(ids, start):
    """{date: {series: value}} from FRED's CSV ('.' and blanks on holidays are left out)."""
    r = get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + ",".join(ids) + f"&cosd={start.isoformat()}")
    rows = list(csv.reader(io.StringIO(r.text)))
    head, out = rows[0], {}
    for row in rows[1:]:
        try:
            d = date.fromisoformat(row[0])
        except ValueError:
            continue
        vals = {}
        for i, v in enumerate(row[1:], 1):
            try:
                vals[head[i]] = float(v)
            except ValueError:
                pass
        if vals:
            out[d] = vals
    return out


def cnbc_day():
    """The latest session's curve from CNBC's quotes: (US date, {tenor: yield}) or None."""
    r = get(CNBC.format("|".join(t[3] for t in TENORS)), timeout=(10, 30), tries=2)
    q = {x.get("symbol"): x for x in r.json()["FormattedQuoteResult"]["FormattedQuote"]}
    vals, days = {}, []
    for k, _, _, sym in TENORS:
        x = q.get(sym) or {}
        try:
            vals[k] = round(float(str(x.get("last")).replace("%", "").replace(",", "")), 3)
        except ValueError:
            continue
        t = x.get("last_time") or ""
        if t[:10]:
            days.append(t[:10])
    if "2Y" not in vals or "10Y" not in vals or not days:
        return None
    return date.fromisoformat(max(days)), vals


def with_m3(series, keys):
    days = sorted(series)
    last = days[-1]
    d1 = series[days[-2]] if len(days) > 1 else None
    prev = [d for d in days if d <= last - timedelta(days=91)]
    m3 = series[prev[-1]] if prev else None
    out = {"date": last.isoformat()}
    for i, k in enumerate(keys):
        out[k] = series[last][i]
        out[k + "_m3"] = m3[i] if m3 else None
        out[k + "_d1"] = d1[i] if d1 else None
    return out


def load_base():
    """The newer of this file and the MRI app's (by the curve's date)."""
    cands = []
    if OUT.exists():
        cands.append(json.loads(OUT.read_text()))
    try:
        cands.append(get(MRI + f"?ts={int(time.time())}", timeout=(10, 30), tries=2).json())
    except Exception as e:  # noqa: BLE001
        print(f"mri-app curve.json: {e}", file=sys.stderr)
    cands = [c for c in cands if c.get("date")]
    return max(cands, key=lambda c: c["date"]) if cands else {}


def main():
    today = datetime.now(NY).date()
    base = load_base()
    ids = [t[2] for t in TENORS]
    raw = fred(ids + ["DFII10"], today - timedelta(days=400))
    rows, real = {}, {}
    for d, v in raw.items():
        y = {k: v[s] for k, _, s, _ in TENORS if s in v}
        if "2Y" in y and "10Y" in y:
            rows[d] = y
        if "DFII10" in v:
            real[d] = v["DFII10"]
    if not rows:
        sys.exit("no curve data from FRED")
    live = None
    try:
        c = cnbc_day()
        if c and c[0] > max(rows) and c[0] <= today:
            rows[c[0]] = c[1]
            live = c[0].isoformat()
    except Exception as e:  # noqa: BLE001
        print(f"cnbc: {e}", file=sys.stderr)
    days = sorted(rows)
    last = days[-1]

    def on_or_before(d):
        c = [x for x in days if x <= d]
        return c[-1] if c else days[0]

    snap = lambda d: {"date": d.isoformat(), "y": rows[d]}
    spread = {s[0]: s for s in base.get("spread", [])}
    for d in days:
        r = rows[d]
        spread[d.strftime("%Y%m%d")] = [d.strftime("%Y%m%d"), round(r["10Y"] - r["2Y"], 2),
                                        round(r["10Y"] - r["3M"], 2) if "3M" in r else None]
    start = (last - timedelta(days=5 * 365 + 2)).strftime("%Y%m%d")
    out = {
        "date": last.isoformat(),
        "tenors": [[k, yrs] for k, yrs, _, _ in TENORS],
        "now": snap(last),
        "prev": snap(days[-2]),
        "m3": snap(on_or_before(last - timedelta(days=91))),
        "m6": snap(on_or_before(last - timedelta(days=182))),
        "spread": [spread[k] for k in sorted(spread) if k >= start],
        "source": "FRED (U.S. Treasury constant maturity yields)" + ("; latest session: CNBC quotes" if live else ""),
    }
    if live:
        out["live"] = live
    # the 10-year real yield and breakeven: the history carried over, official days from FRED (DFII10)
    oldi = base.get("infl") or {}
    hist = {k: v for k, v in oldi.get("hist", [])}
    for d, v in real.items():
        hist[d.strftime("%Y%m%d")] = v
    s = {d: (v, round(rows[d]["10Y"] - v, 2)) for d, v in real.items() if d in rows}
    if s:
        infl = with_m3(s, ["real10", "be10"])
        infl["hist"] = [[k, hist[k]] for k in sorted(hist) if k >= start]
        out["infl"] = infl
    elif oldi:
        out["infl"] = oldi
    if base.get("oas"):
        out["oas"] = base["oas"]
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    if {k: v for k, v in old.items() if k != "updatedAt"} == out:
        return
    out["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    print(last, rows[last], "live" if live else "official")


if __name__ == "__main__":
    main()
