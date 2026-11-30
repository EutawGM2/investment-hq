"""Historical event studies (blueprint section 09).

For each event type, what did stocks, sectors, gold, Treasuries, the dollar and the VIX do 1, 5, 10 and 30 trading
days later? Returns are measured from the close BEFORE the event (so the event-day reaction is included).
Sample sizes and limitations are reported with every study. History: FRED + yfinance (SPY from 1993).
"""
import os, datetime as dt
import numpy as np
import pandas as pd
import yfinance as yf
from common import get, write_json, now_iso

H = [1, 5, 10, 30]
ASSETS = [("SPY", "S&P 500"), ("QQQ", "Nasdaq 100"), ("IWM", "Small caps"), ("TLT", "Long Treasuries"),
          ("GLD", "Gold"), ("UUP", "US dollar"), ("^VIX", "VIX (points)")]
SECTORS = {"XLK": "Technology", "XLF": "Financials", "XLV": "Health care", "XLY": "Discretionary", "XLI": "Industrials",
           "XLC": "Communication", "XLE": "Energy", "XLP": "Staples", "XLU": "Utilities", "XLB": "Materials", "XLRE": "Real estate"}
# Government shutdown start dates (public record)
SHUTDOWNS = ["1995-11-14", "1995-12-16", "2013-10-01", "2018-01-20", "2018-12-22", "2025-10-01"]


def fred(sid, start="1980-01-01"):
    key = os.environ.get("FRED_API_KEY", "").strip()
    r = get("https://api.stlouisfed.org/fred/series/observations",
            params={"series_id": sid, "api_key": key, "file_type": "json", "observation_start": start})
    s = pd.Series({pd.Timestamp(o["date"]): float(o["value"]) for o in r.json()["observations"] if o["value"] not in (".", "")})
    return s.sort_index()


def cpi_release_dates():
    key = os.environ.get("FRED_API_KEY", "").strip()
    r = get("https://api.stlouisfed.org/fred/release/dates",
            params={"release_id": 10, "api_key": key, "file_type": "json", "limit": 1000, "sort_order": "asc",
                    "include_release_dates_with_no_data": "false"})
    return [pd.Timestamp(d["date"]) for d in r.json().get("release_dates", [])]


def spaced(dates, gap_days=45):
    out = []
    for d in sorted(dates):
        if not out or (d - out[-1]).days >= gap_days:
            out.append(d)
    return out


def build_events(px):
    ev = {}
    # Fed target rate changes
    tgt = pd.concat([fred("DFEDTAR", "1990-01-01"), fred("DFEDTARU", "2008-12-16")]).sort_index()
    tgt = tgt[~tgt.index.duplicated(keep="last")]
    ch = tgt.diff()
    hikes = list(ch[ch > 0].index); cuts = list(ch[ch < 0].index)
    ev["fed_hike"] = ("Fed rate hike", "Days the Fed raised its target rate (from 1990).", hikes)
    ev["fed_first_hike"] = ("First hike of a cycle", "A hike with no hike in the prior 12 months.",
                            [d for d in hikes if not any(0 < (d - h).days <= 365 for h in hikes)])
    ev["fed_cut"] = ("Fed rate cut", "Days the Fed lowered its target rate (from 1990).", cuts)
    # CPI prints (core CPI month-over-month on release day)
    try:
        core = fred("CPILFESL", "1990-01-01")
        mom = core.pct_change() * 100
        hot, cool = [], []
        for d in cpi_release_dates():
            ref = (d - pd.DateOffset(months=1)).to_period("M").to_timestamp()
            if ref in mom.index and not np.isnan(mom[ref]):
                (hot if mom[ref] >= 0.4 else cool if mom[ref] <= 0.1 else []).append(d)
        ev["cpi_hot"] = ("Hot core CPI print", "Release days when core CPI rose 0.4%+ in a month (no free consensus data, so 'hot' is absolute, not a surprise vs forecasts).", hot)
        ev["cpi_cool"] = ("Cool core CPI print", "Release days when core CPI rose 0.1% or less in a month.", cool)
    except Exception as e:
        print("CPI events failed:", e)
    # Oil shock: WTI up 15%+ over 10 trading days
    try:
        oil = fred("DCOILWTICO", "1990-01-01").replace(0, np.nan).dropna()
        r10 = oil / oil.shift(10) - 1
        ev["oil_shock"] = ("Oil price shock", "WTI crude up 15%+ in 10 trading days (first day, 60-day spacing).",
                           spaced(list(r10[r10 >= 0.15].index), 60))
    except Exception as e:
        print("oil events failed:", e)
    # Corrections and bear markets in the S&P 500 (SPY), VIX spikes
    spy = px["SPY"].dropna()
    dd = spy / spy.rolling(252, min_periods=20).max() - 1
    for key, thr, name in [("correction", -0.10, "S&P 500 enters a correction (-10%)"), ("bear", -0.20, "S&P 500 enters a bear market (-20%)")]:
        dates, inside = [], False
        for d, v in dd.items():
            if not inside and v <= thr:
                dates.append(d); inside = True
            elif inside and v > -0.02:
                inside = False
        ev[key] = (name, f"First close {abs(thr) * 100:.0f}% or more below the prior 52-week high; resets after a near-full recovery.", dates)
    if "^VIX" in px:
        vix = px["^VIX"].dropna()
        cross = vix[(vix >= 30) & (vix.shift(1) < 30)]
        ev["vix30"] = ("VIX spikes above 30", "First close of the VIX at 30 or higher (60-day spacing).", spaced(list(cross.index), 60))
    ev["shutdown"] = ("Government shutdown begins", "Start dates of federal government shutdowns since 1995.", [pd.Timestamp(d) for d in SHUTDOWNS])
    return ev


def stats(vals):
    v = pd.Series(vals, dtype=float).dropna()
    if not len(v):
        return {"n": 0}
    return {"n": int(len(v)), "median": round(float(v.median()), 2), "mean": round(float(v.mean()), 2),
            "pos": round(float((v > 0).mean() * 100)), "worst": round(float(v.min()), 2), "best": round(float(v.max()), 2)}


def forward(series, dates, h, points=False):
    s = series.dropna()
    idx = s.index
    out = []
    for d in dates:
        i = idx.searchsorted(d)           # first trading day on/after the event
        if i == 0 or i + h - 1 >= len(idx):
            continue
        base, end = s.iloc[i - 1], s.iloc[i + h - 1]
        out.append(end - base if points else (end / base - 1) * 100)
    return out


def run():
    names = [a for a, _ in ASSETS] + list(SECTORS)
    raw = yf.download(names, period="max", interval="1d", group_by="ticker", auto_adjust=True, threads=True, progress=False)
    px = pd.DataFrame({t: raw[t]["Close"] for t in names if t in raw.columns.get_level_values(0)})
    px = px[px.index >= "1993-01-01"]
    events = build_events(px)
    out = []
    for key, (name, desc, dates) in events.items():
        dates = [pd.Timestamp(d) for d in dates if pd.Timestamp(d) >= px["SPY"].dropna().index[0]]
        if not dates:
            continue
        assets = []
        for t, label in ASSETS:
            if t not in px:
                continue
            row = {"ticker": t, "name": label}
            for h in H:
                row[f"h{h}"] = stats(forward(px[t], dates, h, points=(t == "^VIX")))
            assets.append(row)
        base = {f"h{h}": stats([(px["SPY"].dropna().iloc[i + h] / px["SPY"].dropna().iloc[i] - 1) * 100
                                for i in range(0, len(px["SPY"].dropna()) - h, 5)]) for h in H}
        spy30 = dict(zip(dates, forward(px["SPY"], dates, 30)))
        secs = []
        for t, label in SECTORS.items():
            if t not in px:
                continue
            ex = []
            for d in dates:
                r = forward(px[t], [d], 30)
                s = forward(px["SPY"], [d], 30)
                if r and s:
                    ex.append(r[0] - s[0])
            st = stats(ex)
            if st["n"] >= 3:
                secs.append({"etf": t, "name": label, **st})
        secs.sort(key=lambda r: -r["median"])
        n = len(dates)
        lim = [f"{n} occurrences" + (" — a small sample; treat as anecdotes, not odds." if n < 15 else ".")]
        lim.append("Markets, rates and Fed policy differ across eras; past reactions are tendencies, not forecasts.")
        if key.startswith("cpi"):
            lim.append("'Hot' and 'cool' are absolute readings; the market reacts to surprises vs forecasts, which free data doesn't include.")
        if key in ("correction", "bear", "vix30"):
            lim.append("These events are defined by price itself, so some of the move has already happened by day 0.")
        out.append({"id": key, "name": name, "desc": desc, "count": n, "baseline_spy": base,
                    "recent": [d.strftime("%Y-%m-%d") for d in dates[-10:]][::-1], "assets": assets,
                    "sectors_30d_vs_spy": secs, "limitations": lim})
    write_json("events.json", {"generated_at": now_iso(), "horizons": H, "events": out,
                               "method": "Returns from the close before the event to the close 1/5/10/30 trading days after "
                                         "(VIX in index points). Median shown with % of cases positive. Baseline = all 1/5/10/30-day "
                                         "S&P 500 windows since 1993. Sources: FRED (Fed target, core CPI and its release dates, WTI) and "
                                         "Yahoo Finance prices."})
    print("events:", {e["id"]: e["count"] for e in out})
