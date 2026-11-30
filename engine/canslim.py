"""Nightly CAN SLIM screen (William O'Neil) over the S&P 500 + Nasdaq-100.

Stage 1 (prices, whole universe, yfinance): RS rating, N (near highs), S (accumulation), L (leader), M (market).
Stage 2 (fundamentals, top technical candidates, Finnhub): C (quarterly EPS growth), A (multi-year EPS growth),
exchange/name/industry. I (institutional sponsorship) from yfinance where available.
"""
import math, time
import numpy as np
import pandas as pd
import yfinance as yf
from common import write_json, now_iso, Finnhub, tv_exchange
import universe
import prices

WEIGHTS = {"C": 20, "A": 15, "N": 15, "S": 10, "L": 20, "I": 10, "M": 10}
MAX_CANDIDATES = 70


def download(tickers):
    return prices.raw()


def series(df, t):
    try:
        sub = df[t][["Close", "Volume"]].dropna()
        return sub if len(sub) >= 200 else None
    except Exception:
        return None


def market(spy):
    """O'Neil's M: trend, distribution days, rally attempts and follow-through days (SPY as the index proxy)."""
    c, v = spy["Close"], spy["Volume"]
    ma50, ma200 = c.rolling(50).mean(), c.rolling(200).mean()
    ret = c.pct_change()
    dd_flag = (ret <= -0.002) & (v > v.shift(1))
    dist = int(dd_flag.iloc[-25:].sum())
    above50, above200 = bool(c.iloc[-1] > ma50.iloc[-1]), bool(c.iloc[-1] > ma200.iloc[-1])
    # rally attempt / follow-through day since the lowest close of the last 60 sessions
    look = c.iloc[-60:]
    lp = int(np.argmin(look.values))
    low, low_date = float(look.iloc[lp]), look.index[lp]
    since = len(look) - 1 - lp
    dd_low = low / float(c.iloc[-252:].max()) - 1
    ftd = None
    for k in range(lp + 4, len(look)):
        i = c.index.get_loc(look.index[k])
        if ret.iloc[i] >= 0.0125 and v.iloc[i] > v.iloc[i - 1]:
            ftd = look.index[k]
            break
    dist_after_ftd = int(dd_flag.loc[ftd:].iloc[1:].sum()) if ftd is not None else None
    note = ""
    if above50 and above200 and dist <= 4:
        state, ok = "Confirmed uptrend", True
    elif ftd is not None and dd_low <= -0.07 and dist_after_ftd <= 4:
        state, ok = "Confirmed uptrend", True
        note = f"follow-through day {ftd.date()} (day {look.index.get_loc(ftd) - lp} of the rally attempt)"
    elif above200 and dist <= 6:
        state, ok = "Uptrend under pressure", True
    elif dd_low <= -0.07 and since >= 1:
        state, ok = f"Rally attempt (day {since})", False
        note = f"waiting for a follow-through day (day 4+ gain of 1.25% or more on higher volume); low {low:.2f} on {low_date.date()}"
    else:
        state, ok = "Market in correction", False
    return {"state": state, "pass": ok, "note": note, "spy_above_50d": above50, "spy_above_200d": above200,
            "distribution_days_25": dist, "spy_close": round(float(c.iloc[-1]), 2), "rally_day": since,
            "rally_low": round(low, 2), "rally_low_date": str(low_date.date()), "ftd_date": str(ftd.date()) if ftd is not None else None,
            "drawdown_at_low_pct": round(dd_low * 100, 1)}


def run():
    fh = Finnhub()
    tickers = universe.load()
    df = download(tickers + ["SPY"])
    spy = series(df, "SPY")
    if spy is None:
        raise RuntimeError("could not load SPY prices from yfinance")
    mkt = market(spy)

    rows = []
    for t in tickers:
        s = series(df, t)
        if s is None:
            continue
        c, v = s["Close"], s["Volume"]
        p = float(c.iloc[-1])
        roc = lambda n: float(c.iloc[-1] / c.iloc[-n - 1] - 1) if len(c) > n else np.nan
        rs_raw = 2 * roc(63) + roc(126) + roc(189) + roc(252)
        hi = float(c.iloc[-252:].max())
        ma50 = float(c.rolling(50).mean().iloc[-1])
        up = c.diff() > 0
        last50 = slice(-50, None)
        upv, dnv = float(v[up].iloc[-50:].sum()), float(v[~up].iloc[-50:].sum())
        rows.append({"ticker": t, "price": round(p, 2), "high52": round(hi, 2), "rs_raw": rs_raw, "off_high": round((1 - p / hi) * 100, 1),
                     "above50": p > ma50, "ud_ratio": round(upv / dnv, 2) if dnv else None,
                     "chg_1m": round(roc(21) * 100, 1)})
    tab = pd.DataFrame(rows).dropna(subset=["rs_raw"])
    tab["rs"] = (tab["rs_raw"].rank(pct=True) * 98 + 1).round().astype(int)
    tab["N"] = tab["off_high"] <= 15
    tab["S"] = tab["ud_ratio"].fillna(0) >= 1.0
    tab["L"] = tab["rs"] >= 80
    print(f"stage 1: {len(tab)} stocks priced; market: {mkt['state']}")

    cand = tab[(tab["rs"] >= 70) & (tab["off_high"] <= 25) & tab["above50"]].sort_values("rs", ascending=False)
    cand = cand.head(MAX_CANDIDATES)
    items = []
    for _, r in cand.iterrows():
        t = r["ticker"]
        it = {"ticker": t, "price": r["price"], "high52": r["high52"], "rs": int(r["rs"]), "off_high": r["off_high"], "chg_1m": r["chg_1m"],
              "ud_ratio": r["ud_ratio"], "L": {}}
        sym = t.replace("-", ".")
        eps_q = eps_3y = None
        if fh.ok:
            try:
                m = fh.call("stock/metric", symbol=sym, metric="all").get("metric", {})
                eps_q = m.get("epsGrowthQuarterlyYoy")
                eps_3y = m.get("epsGrowth3Y") if m.get("epsGrowth3Y") is not None else m.get("epsGrowth5Y")
                it["rev_q"] = m.get("revenueGrowthQuarterlyYoy")
                it["roe"] = m.get("roeTTM")
            except Exception as e:
                print("metric", t, e)
            try:
                pr = fh.call("stock/profile2", symbol=sym)
                it["name"] = pr.get("name")
                it["industry"] = pr.get("finnhubIndustry")
                it["exchange"] = tv_exchange(pr.get("exchange"))
            except Exception as e:
                print("profile", t, e)
        inst = None
        try:
            inst = yf.Ticker(t).info.get("heldPercentInstitutions")
        except Exception:
            pass
        it["eps_q"], it["eps_3y"] = eps_q, eps_3y
        it["inst"] = None if inst is None else round(inst * 100, 1)
        it["L"] = {
            "C": "" if eps_q is None else ("p" if eps_q >= 25 else "f"),
            "A": "" if eps_3y is None else ("p" if eps_3y >= 25 else "f"),
            "N": "p" if r["N"] else "f",
            "S": "p" if r["S"] else "f",
            "L": "p" if r["L"] else "f",
            "I": "" if inst is None else ("p" if 0.30 <= inst <= 0.95 else "f"),
            "M": "p" if mkt["pass"] else "f",
        }
        it["score"] = int(round(sum(WEIGHTS[k] for k, v in it["L"].items() if v == "p")))
        known = [k for k, v in it["L"].items() if v]
        if it["score"] >= 80 and it["L"]["C"] == "p" and it["L"]["L"] == "p":
            it["tier"] = "A"
        elif it["score"] >= 65:
            it["tier"] = "B"
        elif it["score"] >= 50:
            it["tier"] = "WATCH"
        else:
            it["tier"] = ""
        bits = []
        if eps_q is not None: bits.append(f"EPS {eps_q:+.0f}% y/y")
        bits.append(f"{r['off_high']:.0f}% off high")
        if it.get("industry"): bits.append(it["industry"])
        it["note"] = " · ".join(bits)
        it["missing"] = [k for k in "CANSLIM" if not it["L"][k]]
        items.append(it)

    items = [i for i in items if i["tier"]]
    items.sort(key=lambda i: ({"A": 0, "B": 1, "WATCH": 2}[i["tier"]], -i["score"], -i["rs"]))
    write_json("canslim.json", {
        "generated_at": now_iso(), "market": mkt, "universe": "S&P 500 + Nasdaq-100",
        "universe_size": int(len(tab)), "candidates_checked": int(len(cand)), "items": items[:30],
        "method": "RS = IBD-style weighted 12-month strength percentile. C: quarterly EPS growth >= 25%. "
                  "A: 3-yr EPS growth >= 25%. N: within 15% of 52-wk high. S: up-day volume > down-day volume (50d). "
                  "L: RS >= 80. I: institutions hold 30-95% (snapshot). M: SPY trend + distribution days. "
                  "Tier A >= 80 with C and L; B >= 65; Watch >= 50. Research ranking, not a buy signal.",
    })
    # candidates list for the insider step
    write_json("candidates.json", {"generated_at": now_iso(), "tickers": [i["ticker"] for i in items] +
                                   [t for t in cand["ticker"] if t not in {i["ticker"] for i in items}]})
