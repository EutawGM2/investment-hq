"""Opportunity scoring (blueprint section 04): a 0-100 research ranking for every stock in the universe.

Factors and weights: fundamental strength 25, technical setup 20, catalyst strength 20, relative strength 15,
market conditions 10, risk/reward quality 10. Each factor is scored 0-100, then weighted.
Scores are research rankings, not probabilities of profit; the ledger tracks whether high scores actually work.
"""
import datetime as dt
import numpy as np
import pandas as pd
from common import write_json, read_json, now_iso
import prices, fundamentals

W = {"fundamental": 25, "technical": 20, "catalyst": 20, "relative": 15, "market": 10, "riskreward": 10}
LABEL = {"fundamental": "Fundamentals", "technical": "Technical setup", "catalyst": "Catalysts", "relative": "Relative strength",
         "market": "Market conditions", "riskreward": "Risk/reward"}
BANDS = [(90, "Immediate research alert"), (85, "High-priority candidate"), (75, "Add to research watchlist"),
         (60, "Continue monitoring"), (0, "No action")]


def band(s):
    for lo, name in BANDS:
        if s >= lo:
            return name
    return "No action"


def rsi_last(S, n=14):
    d = S.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn.replace(0, np.nan))).iloc[-1]


def compute():
    C, V = prices.matrix("Close"), prices.matrix("Volume")
    stocks = [t for t in prices.tickers() if t in C and t in V]
    S, VV = C[stocks], V[stocks]
    last = S.iloc[-1]
    ma50, ma200 = S.rolling(50).mean().iloc[-1], S.rolling(200).mean().iloc[-1]
    hi = S.iloc[-252:].max()
    off_high = (1 - last / hi) * 100
    ret = S.pct_change()
    roc = lambda n: S.iloc[-1] / S.iloc[-n - 1] - 1
    rs = ((2 * roc(63) + roc(126) + roc(189) + roc(252)).rank(pct=True) * 98 + 1).round()
    upday = S.diff() > 0
    upv = VV.where(upday).iloc[-50:].sum()
    dnv = VV.where(~upday & S.diff().notna()).iloc[-50:].sum()
    ud = upv / dnv.replace(0, np.nan)
    rsi = rsi_last(S)
    vol20 = ret.iloc[-20:].std() * np.sqrt(252)
    ext = last / ma50 - 1

    # technical setup (0-100)
    tech = (25 * (last > ma50) + 25 * (ma50 > ma200) + 20 * (off_high <= 10) + 15 * (ud >= 1.0)
            + 15 * ((rsi >= 45) & (rsi <= 75))).astype(float)

    # fundamentals (percentile ranks of growth, profitability, leverage)
    f = pd.DataFrame.from_dict(fundamentals.load().get("data", {}), orient="index").reindex(stocks)
    parts = []
    for col, higher in [("epsGrowthQuarterlyYoy", True), ("epsGrowth3Y", True), ("revenueGrowthQuarterlyYoy", True),
                        ("roeTTM", True), ("netProfitMarginTTM", True), ("totalDebt/totalEquityQuarterly", False)]:
        if col in f:
            x = pd.to_numeric(f[col], errors="coerce").clip(-200, 500)
            parts.append((x.rank(pct=True) if higher else (-x).rank(pct=True)) * 100)
    F = pd.concat(parts, axis=1) if parts else pd.DataFrame(index=stocks)
    fund = F.mean(axis=1).where(F.notna().sum(axis=1) >= 3, 40.0)

    # catalysts
    cat = pd.Series(10.0, index=stocks)
    notes = {t: [] for t in stocks}
    today = dt.date.today()
    e = read_json("earnings.json", {}) or {}
    for r in e.get("upcoming", []):
        t = r["ticker"]
        if t in cat.index and (dt.date.fromisoformat(r["date"]) - today).days <= 14:
            cat[t] += 25; notes[t].append(f"earnings {r['date']}")
    for r in e.get("recent", []):
        t = r["ticker"]
        if t in cat.index and (r.get("surprise") or 0) >= 5:
            cat[t] += 25; notes[t].append(f"beat estimates by {r['surprise']:.0f}%")
    for r in (read_json("insiders.json", {}) or {}).get("items", []):
        t = r["ticker"]
        if t in cat.index:
            cat[t] += 30 if r["cluster"] else 15
            notes[t].append(f"{r['buyers']} insider buyer{'s' if r['buyers'] > 1 else ''}")
    sc = read_json("scorecard.json", {}) or {}
    onlists = {}
    for m in sc.get("models", []):
        if m["id"] in ("momentum", "meanrev", "value", "canslim"):
            for x in m.get("today", []):
                onlists.setdefault(x["ticker"], []).append(m["name"])
    for t, ms in onlists.items():
        if t in cat.index:
            cat[t] += 15 * min(len(ms), 2); notes[t].append("on " + " + ".join(ms) + " list" + ("s" if len(ms) > 1 else ""))
    cat = cat.clip(0, 100)

    # relative strength blends the stock's RS (70%) with its industry group's rank (30%): leaders in leading groups
    ind = read_json("industries.json", {}) or {}
    gpct = {g["name"]: 100 * (1 - (g["rank"] - 1) / max(g["of"] - 1, 1)) for g in ind.get("groups", [])}
    sg = ind.get("stock_group", {})
    grp = pd.Series({t: gpct.get(sg.get(t), 50.0) for t in stocks})
    rs = (0.7 * rs + 0.3 * grp).round()
    for t in stocks:
        if sg.get(t) in gpct and gpct[sg[t]] >= 80:
            notes[t].append(f"leading group ({sg[t]})")

    # market conditions (O'Neil M)
    mk = (read_json("canslim.json", {}) or {}).get("market", {})
    mstate = mk.get("state", "")
    mscore = 100.0 if mstate.startswith("Confirmed") else 60.0 if mstate.startswith("Uptrend under") else 20.0

    # risk/reward: penalize extended, very volatile or broken charts
    rr = (100 - ((ext - 0.05).clip(lower=0) * 300).clip(upper=50) - vol20.rank(pct=True) * 40
          - 20 * (off_high > 25)).clip(0, 100)

    fac = pd.DataFrame({"fundamental": fund, "technical": tech, "catalyst": cat, "relative": rs,
                        "market": mscore, "riskreward": rr}).fillna(30)
    total = sum(fac[k] * w for k, w in W.items()) / 100
    return fac, total.round(1), dict(last=last, off_high=off_high, ext=ext, vol20=vol20, rsi=rsi, notes=notes,
                                     mstate=mstate, onlists=onlists, earnings=e)


def explain(t, fac, ctx):
    r = fac.loc[t]
    strong = [LABEL[k] for k, v in r.sort_values(ascending=False).items() if v >= 75][:2]
    weak = [LABEL[k] for k, v in r.sort_values().items() if v < 45][:1]
    why = ("Strong " + " and ".join(s.lower() for s in strong)) if strong else "Solid across factors"
    if ctx["notes"].get(t):
        why += "; " + ", ".join(ctx["notes"][t][:3])
    risks = []
    for x in ctx["earnings"].get("upcoming", []):
        if x["ticker"] == t:
            risks.append(f"earnings {x['date']} can gap the stock"); break
    if ctx["ext"][t] > 0.15:
        risks.append(f"extended {ctx['ext'][t] * 100:.0f}% above its 50-day average")
    if not ctx["mstate"].startswith("Confirmed"):
        risks.append(f"market direction: {ctx['mstate'].lower()}")
    if weak:
        risks.append(f"weak {weak[0].lower()}")
    if ctx["vol20"][t] > 0.6:
        risks.append("very volatile")
    return why, (risks[0] if risks else "no single standout risk; check the news")


def run():
    fac, total, ctx = compute()
    order = total.sort_values(ascending=False)
    top = []
    for t in order.index[:40]:
        why, risk = explain(t, fac, ctx)
        top.append({"ticker": t, "score": float(total[t]), "band": band(total[t]),
                    "factors": {k: round(float(fac.loc[t, k]), 0) for k in W},
                    "price": round(float(ctx["last"][t]), 2), "off_high": round(float(ctx["off_high"][t]), 1),
                    "models": ctx["onlists"].get(t, []), "why": why, "risk": risk})
    counts = {name: int(sum(1 for s in total if band(s) == name)) for _, name in BANDS}
    write_json("scores.json", {"generated_at": now_iso(), "weights": W, "bands": [{"min": lo, "action": n} for lo, n in BANDS],
                               "counts": counts, "market": ctx["mstate"], "top": top,
                               "all": {t: float(s) for t, s in total.items()},
                               "factors_all": {t: [int(round(fac.loc[t, k])) for k in W] for t in total.index},
                               "note": "Research rankings, not probabilities of profit. Validate historically before relying on them."})
    print(f"scores: {len(total)} stocks; top {order.index[0]} {order.iloc[0]}; bands {counts}")
