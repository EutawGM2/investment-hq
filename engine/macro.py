"""Macro conditions from FRED (St. Louis Fed). Needs FRED_API_KEY."""
import os, datetime as dt
from common import get, write_json, now_iso

# id, label, unit, transform, which direction is "good" for markets/economy
SERIES = [
    ("DGS2", "2-yr Treasury yield", "%", "level", None),
    ("DGS10", "10-yr Treasury yield", "%", "level", None),
    ("DGS30", "30-yr Treasury yield", "%", "level", None),
    ("T10Y2Y", "Yield curve (10y minus 2y)", "pts", "level", "up"),
    ("T10Y3M", "Yield curve (10y minus 3m)", "pts", "level", "up"),
    ("DFF", "Fed funds rate", "%", "level", None),
    ("CPIAUCSL", "CPI inflation", "% y/y", "yoy", "down"),
    ("PCEPILFE", "Core PCE inflation (Fed target 2%)", "% y/y", "yoy", "down"),
    ("T5YIE", "5-yr inflation expectations", "%", "level", "down"),
    ("UNRATE", "Unemployment rate", "%", "level", "down"),
    ("PAYEMS", "Jobs added (payrolls)", "k / month", "diff", "up"),
    ("ICSA", "Initial jobless claims", "k / week", "thousands", "down"),
    ("BAMLH0A0HYM2", "High-yield credit spread", "pts", "level", "down"),
    ("VIXCLS", "VIX (daily close)", "", "level", "down"),
    ("DTWEXBGS", "US dollar (broad index)", "", "level", None),
]


def fetch(sid, key, start):
    r = get("https://api.stlouisfed.org/fred/series/observations",
            params={"series_id": sid, "api_key": key, "file_type": "json", "observation_start": start})
    pts = []
    for o in r.json().get("observations", []):
        if o["value"] not in (".", ""):
            pts.append((o["date"], float(o["value"])))
    return pts


def transform(pts, how):
    if how == "yoy":
        return [(d, round((v / pts[i - 12][1] - 1) * 100, 2)) for i, (d, v) in enumerate(pts) if i >= 12]
    if how == "diff":
        return [(d, round(v - pts[i - 1][1], 1)) for i, (d, v) in enumerate(pts) if i >= 1]
    if how == "thousands":
        return [(d, round(v / 1000, 1)) for d, v in pts]
    return pts


def value_at(pts, days_back):
    """Latest value on or before (last date - days_back)."""
    if not pts:
        return None
    target = dt.date.fromisoformat(pts[-1][0]) - dt.timedelta(days=days_back)
    best = None
    for d, v in pts:
        if dt.date.fromisoformat(d) <= target:
            best = v
        else:
            break
    return best


def thin(pts, n=120):
    if len(pts) <= n:
        return pts
    step = len(pts) / n
    out = [pts[int(i * step)] for i in range(n)]
    if out[-1] != pts[-1]:
        out[-1] = pts[-1]
    return out


def regime(by):
    """Blueprint section 10: growth x inflation quadrant from the latest releases (rule-based, not a forecast)."""
    try:
        un = by["UNRATE"]["_pts"]; pay = by["PAYEMS"]["_pts"]; cpi = by["CPIAUCSL"]["_pts"]
        un_chg = un[-1][1] - un[-4][1]                 # 3-month change in unemployment
        pay_avg = sum(v for _, v in pay[-3:]) / 3      # 3-month average jobs added (k)
        cpi_chg = cpi[-1][1] - cpi[-4][1]              # 3-month change in CPI y/y
        growth_up = un_chg <= 0.1 and pay_avg >= 75
        infl_up = cpi_chg > 0
        name = {(True, False): "Goldilocks", (True, True): "Reflation",
                (False, False): "Disinflationary slowdown", (False, True): "Stagflation"}[(growth_up, infl_up)]
        favored = {"Goldilocks": "Growth stocks, technology, quality",
                   "Reflation": "Cyclicals, industrials, commodities",
                   "Disinflationary slowdown": "Treasuries, defensive stocks",
                   "Stagflation": "Gold, selected commodities, defensive assets"}[name]
        return {"name": name, "growth": "rising" if growth_up else "slowing", "inflation": "rising" if infl_up else "cooling",
                "favored": favored,
                "inputs": {"unemployment_3m_change": round(un_chg, 2), "payrolls_3m_avg_k": round(pay_avg, 1),
                           "cpi_yoy_3m_change": round(cpi_chg, 2)},
                "note": "Rule-based read of the latest releases. Historical tendencies, not a forecast."}
    except Exception as e:
        return {"name": None, "error": str(e)}


def run():
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        raise RuntimeError("FRED_API_KEY secret is missing")
    start = (dt.date.today() - dt.timedelta(days=365 * 3)).isoformat()
    by, out, errors = {}, [], []
    for sid, label, unit, how, good in SERIES:
        try:
            pts = transform(fetch(sid, key, start), how)
            if not pts:
                raise ValueError("no data")
            last_d, last_v = pts[-1]
            m1, y1 = value_at(pts, 30), value_at(pts, 365)
            two_years = [p for p in pts if p[0] >= (dt.date.today() - dt.timedelta(days=730)).isoformat()]
            item = {"id": sid, "name": label, "unit": unit, "good": good, "value": last_v, "date": last_d,
                    "chg_1m": None if m1 is None else round(last_v - m1, 2),
                    "chg_1y": None if y1 is None else round(last_v - y1, 2),
                    "history": thin(two_years)}
            out.append(item); by[sid] = dict(item, _pts=pts)
        except Exception as e:
            errors.append(f"{sid}: {e}")
            print("FRED", sid, "failed:", e)
    write_json("macro.json", {"generated_at": now_iso(), "source": "FRED, Federal Reserve Bank of St. Louis",
                              "series": out, "regime": regime(by), "errors": errors})
    if not out:
        raise RuntimeError("no FRED series loaded: " + "; ".join(errors[:3]))
