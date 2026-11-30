"""Intraday scan (every ~30 minutes in market hours, via GitHub Actions).

Watches the research list, the top opportunity scores and the major ETFs for: big moves (5%+), breakouts to 52-week
highs on heavy volume, and time-adjusted unusual volume (3x). Prices from yfinance are delayed about 15 minutes.
"""
import datetime as dt
import numpy as np
import pandas as pd
import yfinance as yf
from common import read_json
from notify import Notifier, et_now

HOL = {"2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
       "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}
EARLY = {"2026-12-24", "2027-11-26"}
CORE = ["SPY", "QQQ", "IWM"]


def session_fraction(now):
    if now.weekday() >= 5 or now.date().isoformat() in HOL:
        return None
    close = 13 * 60 if now.date().isoformat() in EARLY else 16 * 60
    m = now.hour * 60 + now.minute
    if m < 9 * 60 + 45 or m > close + 5:
        return None
    return min(1.0, max(0.05, (m - 570) / (close - 570)))


def run():
    now = et_now()
    frac = session_fraction(now)
    if frac is None:
        print("market closed; nothing to scan"); return
    canslim = {i["ticker"]: i for i in (read_json("canslim.json", {}) or {}).get("items", [])}
    sj = read_json("scores.json", {}) or {}
    scores = sj.get("all", {})
    watch = list(dict.fromkeys(CORE + list(canslim)[:20] + [r["ticker"] for r in sj.get("top", [])[:25]]))
    df = yf.download(watch, period="1y", interval="1d", group_by="ticker", auto_adjust=True, threads=True, progress=False)
    n = Notifier()
    for t in watch:
        try:
            d = df[t][["Close", "Volume"]].dropna()
        except Exception:
            continue
        if len(d) < 60 or d.index[-1].date() != now.date():
            continue
        p, prev = float(d["Close"].iloc[-1]), float(d["Close"].iloc[-2])
        chg = (p / prev - 1) * 100
        hi = float(d["Close"].iloc[-253:-1].max())
        rvol = float(d["Volume"].iloc[-1]) / (float(d["Volume"].iloc[-51:-1].mean()) * frac)
        listed = t in canslim or scores.get(t, 0) >= 85
        tag = f"Opportunity score {scores[t]:.0f}." if t in scores else ("On the research list." if t in canslim else "")
        if t == "SPY" and chg <= -2:
            n.add("mkt:spy-2", "market", f"Market: S&P 500 (SPY) down {abs(chg):.1f}% today",
                  ["Broad selling. A high-volume down day counts as a distribution day for O'Neil's M."], ticker=t, priority="high", cooldown=1)
            continue
        if t in CORE:
            continue
        if abs(chg) >= 5:
            n.add(f"move:{t}", "move", f"{t} {'up' if chg > 0 else 'down'} {abs(chg):.1f}% today",
                  [f"${p:.2f}, {rvol:.1f}x normal volume so far. {tag}".strip(), "Check the news before reading anything into it."],
                  ticker=t, priority="high" if listed else "normal", cooldown=1)
            moved = True
        else:
            moved = False
        if p > hi and rvol >= 1.5:
            n.add(f"ibreak:{t}", "breakout", f"{t} breaking out to a 52-week high",
                  [f"${p:.2f} vs prior high {hi:.2f}, {rvol:.1f}x normal volume so far. {tag}".strip(),
                   "Intraday breakouts can fade by the close; the evening run confirms."],
                  ticker=t, priority="high" if listed and not moved else "normal", cooldown=5)
        elif rvol >= 3:
            n.add(f"ivol:{t}", "volume", f"{t}: unusual volume, {rvol:.1f}x normal for this time of day",
                  [f"{chg:+.1f}% at ${p:.2f}. {tag} Check the news.".replace("  ", " ")], ticker=t, priority="high" if listed else "normal", cooldown=2)
    n.finish()


if __name__ == "__main__":
    run()
