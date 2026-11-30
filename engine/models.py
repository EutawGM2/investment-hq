"""Phase 3: independent screening models, the signal ledger and model accountability.

Each model produces a daily "active" list. A ticker that newly enters a model's list is a signal.
Live signals are appended to engine/ledger.csv (never rewritten) and scored 1, 5, 20 and 60 trading days later
against the S&P 500 (SPY). Price-only models are also backtested over ~2 years; that simulation is labelled as such
(it uses today's index members, so it carries survivorship bias).
"""
import json, datetime as dt
import numpy as np
import pandas as pd
from common import ROOT, write_json, read_json, now_iso
import prices, fundamentals

LEDGER = ROOT / "engine" / "ledger.csv"
REG = None
ACTIVE = ROOT / "engine" / "cache" / "active.json"
H = [1, 5, 20, 60]
TOP = 10
COLS = ["date", "model", "ticker", "entry", "score"] + [f"ret{h}" for h in H] + [f"ex{h}" for h in H]

MODELS = {
    "momentum": {"name": "Momentum", "horizon": "Days to weeks", "color": "#ff9f43",
                 "desc": "Top 10% by 12-month strength (skipping the last month), above rising 50- and 200-day averages, within 10% of a 52-week high."},
    "meanrev": {"name": "Mean reversion", "horizon": "Days to weeks", "color": "#38bdf8",
                "desc": "Stocks still above their 200-day average that are short-term oversold (14-day RSI under 30). Bets on a bounce."},
    "value": {"name": "Value", "horizon": "Months to years", "color": "#8bd450",
              "desc": "Cheapest on earnings yield and free-cash-flow yield among profitable companies (ROE 12%+, EPS growing, debt under 2x equity)."},
    "sector": {"name": "Sector rotation", "horizon": "Weeks to months", "color": "#2ec4b6",
               "desc": "Top 3 sector ETFs by strength relative to the S&P 500 over 1, 3 and 6 months."},
    "canslim": {"name": "CAN SLIM", "horizon": "Weeks to months", "color": "#ffd84a",
                "desc": "A- and B-tier names from the nightly CAN SLIM screen."},
    "oppscore": {"name": "Opportunity score 85+", "horizon": "Weeks to months", "color": "#ff5d8f",
                 "desc": "Stocks scoring 85+ on the blueprint's six-factor opportunity score (high-priority candidates and above)."},
}


def topn(score, n):
    return score.rank(axis=1, ascending=False, method="first") <= n


def rsi(C, n=14):
    d = C.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def price_models(C, stocks):
    S = C[stocks]
    ma50, ma200 = S.rolling(50).mean(), S.rolling(200).mean()
    hi = S.rolling(252, min_periods=200).max()
    mom = S.shift(21) / S.shift(252) - 1
    elig = (mom.rank(axis=1, pct=True) >= 0.9) & (S > ma50) & (ma50 > ma200) & (S >= 0.9 * hi)
    mom_score = mom.where(elig) * 100
    r = rsi(S)
    mr_score = (100 - r).where((S > ma200) & (r < 30))
    sec = [s for s in prices.SECTORS if s in C]
    rel = C[sec].div(C["SPY"], axis=0)
    sec_score = (0.2 * rel.pct_change(21) + 0.5 * rel.pct_change(63) + 0.3 * rel.pct_change(126)) * 100
    return {"momentum": (topn(mom_score, TOP), mom_score),
            "meanrev": (topn(mr_score, TOP), mr_score),
            "sector": (topn(sec_score, 3), sec_score)}, rel


def stats(rets, exs):
    rets, exs = pd.Series(rets, dtype=float).dropna(), pd.Series(exs, dtype=float).dropna()
    if not len(exs):
        return {"n": 0}
    return {"n": int(len(exs)), "avg": round(float(rets.mean()) * 100, 2), "excess": round(float(exs.mean()) * 100, 2),
            "hit": round(float((exs > 0).mean()) * 100, 1), "median_excess": round(float(exs.median()) * 100, 2)}


def status(live20):
    n = live20.get("n", 0)
    if n < 30:
        return "Collecting data", n
    if live20["excess"] > 0.5 and live20["hit"] >= 55:
        return "Beating the S&P", n
    if live20["excess"] < -0.5:
        return "Lagging the S&P — review", n
    return "No clear edge yet", n


REGIMES = ["Uptrend, calm", "Uptrend, volatile", "Downtrend, calm", "Downtrend, volatile"]


def regime_series(C):
    spy = C["SPY"]
    up = spy > spy.rolling(200).mean()
    vol = spy.pct_change().rolling(20).std() * np.sqrt(252) > 0.20
    lab = np.where(up, np.where(vol, REGIMES[1], REGIMES[0]), np.where(vol, REGIMES[3], REGIMES[2]))
    return pd.Series(lab, index=C.index)


def payoff(rets):
    r = pd.Series(rets, dtype=float).dropna()
    w, l = r[r > 0], r[r <= 0]
    return {"avg_win": round(float(w.mean()) * 100, 2) if len(w) else None,
            "avg_loss": round(float(l.mean()) * 100, 2) if len(l) else None,
            "payoff": round(float(w.mean() / -l.mean()), 2) if len(w) and len(l) and l.mean() < 0 else None}


def portfolio_stats(C, E, hold=20):
    """Equal-weight portfolio holding each signal for `hold` days after entry: max drawdown and Sharpe vs SPY."""
    held = E.astype(float).rolling(hold, min_periods=1).sum().shift(1).fillna(0) > 0
    dr = C[E.columns].pct_change().reindex(E.index)
    n = held.sum(axis=1)
    port = (dr.where(held).sum(axis=1) / n.replace(0, np.nan)).fillna(0)
    active = n > 0
    if active.sum() < 40:
        return None
    first = active.idxmax()
    port = port.loc[first:]
    spy = C["SPY"].pct_change().reindex(port.index).fillna(0)
    def dd(r):
        eq = (1 + r).cumprod(); return round(float((eq / eq.cummax() - 1).min()) * 100, 1)
    def sh(r):
        return round(float(r.mean() / r.std() * np.sqrt(252)), 2) if r.std() > 0 else None
    return {"max_drawdown": dd(port), "sharpe": sh(port), "total_return": round(float((1 + port).prod() - 1) * 100, 1),
            "spy_max_drawdown": dd(spy), "spy_sharpe": sh(spy), "spy_total_return": round(float((1 + spy).prod() - 1) * 100, 1),
            "invested_pct": round(float(active.loc[first:].mean()) * 100), "hold_days": hold}


def backtest(C, mats):
    spy = C["SPY"]
    fwd = {h: C.shift(-h) / C - 1 for h in H}
    sfwd = {h: spy.shift(-h) / spy - 1 for h in H}
    start = 260
    out = {}
    for m, (A, _) in mats.items():
        A = A.fillna(False).astype(bool)
        E = A & ~A.shift(1, fill_value=False)
        E = E.iloc[start:]
        res = {"signals": int(E.values.sum()), "from": str(E.index[0].date()), "to": str(E.index[-1].date())}
        for h in H:
            v = fwd[h].reindex_like(E)[E].stack().dropna()
            if not len(v):
                res[f"h{h}"] = {"n": 0}; continue
            dates = v.index.get_level_values(0)
            ex = v.values - sfwd[h].reindex(dates).values
            res[f"h{h}"] = stats(v.values, ex)
            if h == 20:
                res["payoff20"] = payoff(v.values)
                reg = REG.reindex(dates).values
                res["by_regime"] = {r: stats(v.values[reg == r], ex[reg == r]) for r in REGIMES}
        try:
            res["portfolio"] = portfolio_stats(C, E)
        except Exception as e:
            print("portfolio stats", m, e)
        out[m] = res
    return out


def value_active(C):
    f = fundamentals.refresh().get("data", {})
    rows = []
    for t, m in f.items():
        pe, pf, roe = m.get("peTTM"), m.get("pfcfShareTTM"), m.get("roeTTM")
        g3, de = m.get("epsGrowth3Y"), m.get("totalDebt/totalEquityQuarterly")
        if not (pe and pf and roe) or t not in C:
            continue
        if pe <= 0 or pe > 60 or pf <= 0 or roe < 12 or (g3 is not None and g3 <= 0) or (de is not None and de > 2):
            continue
        rows.append({"ticker": t, "ey": 1 / pe, "fy": 1 / pf, "pe": pe, "pfcf": pf, "roe": roe})
    if not rows:
        return {}
    d = pd.DataFrame(rows)
    d["score"] = (d["ey"].rank(pct=True) + d["fy"].rank(pct=True)) * 50
    d = d.sort_values("score", ascending=False).head(TOP)
    return {r.ticker: {"score": round(r.score, 1), "note": f"P/E {r.pe:.1f} · P/FCF {r.pfcf:.1f} · ROE {r.roe:.0f}%"} for r in d.itertuples()}


def canslim_active():
    c = read_json("canslim.json", {}) or {}
    return {i["ticker"]: {"score": i.get("score"), "note": f"Tier {i['tier']} · RS {i.get('rs')}"}
            for i in c.get("items", []) if i.get("tier") in ("A", "B")}


def stateful_entries(model, today, cur):
    """Entries for fundamentals-based models: compare today's set to the last different day's set."""
    try:
        st = json.loads(ACTIVE.read_text())
    except Exception:
        st = {}
    rec = st.get(model, {})
    if rec.get("date") == today:
        prev = set(rec.get("prev", []))
    else:
        prev = set(rec.get("cur", [])) if rec else None
    st[model] = {"date": today, "cur": sorted(cur), "prev": sorted(prev or [])}
    ACTIVE.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE.write_text(json.dumps(st))
    if prev is None:          # first run ever: everything on the list counts as a new signal
        return set(cur)
    return set(cur) - prev


def run():
    C = prices.matrix("Close")
    stocks = [t for t in prices.tickers() if t in C]
    mats, rel = price_models(C, stocks)
    today_ts = C.index[-1]
    today = str(today_ts.date())
    print(f"models: {len(stocks)} stocks, last close {today}")

    # ---- today's active lists ----
    active = {}
    for m, (A, S) in mats.items():
        row = A.iloc[-1].fillna(False)
        names = list(row[row].index)
        active[m] = {t: {"score": round(float(S.iloc[-1][t]), 1)} for t in names}
    try:
        active["value"] = value_active(C)
    except Exception as e:
        print("value model failed:", e); active["value"] = {}
    active["canslim"] = canslim_active()
    active["oppscore"] = {t: {"score": s} for t, s in ((read_json("scores.json", {}) or {}).get("all", {})).items() if s >= 85}

    # ---- new signals ----
    new = {}
    for m in ("momentum", "meanrev", "sector"):
        A = mats[m][0].fillna(False).astype(bool)
        e = A.iloc[-1] & ~A.iloc[-2]
        new[m] = list(e[e].index)
    for m in ("value", "canslim", "oppscore"):
        new[m] = sorted(stateful_entries(m, today, set(active[m])))

    # ---- ledger: append (idempotent per date/model/ticker) ----
    led = pd.read_csv(LEDGER, dtype={"date": str}) if LEDGER.exists() else pd.DataFrame(columns=COLS)
    have = set(zip(led["date"], led["model"], led["ticker"]))
    add = []
    for m, names in new.items():
        for t in names:
            if (today, m, t) in have or t not in C:
                continue
            add.append({"date": today, "model": m, "ticker": t, "entry": round(float(C[t].iloc[-1]), 2),
                        "score": active[m].get(t, {}).get("score")})
    if add:
        led = pd.concat([led, pd.DataFrame(add)], ignore_index=True)
    print(f"ledger: +{len(add)} new signals ({', '.join(f'{m} {len(v)}' for m, v in new.items())})")

    # ---- outcomes: fill horizons that have now elapsed ----
    idx = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(C.index)}
    spy = C["SPY"]
    for k, r in led.iterrows():
        i = idx.get(str(r["date"]))
        t = r["ticker"]
        if i is None or t not in C:
            continue
        p0, s0 = C[t].iloc[i], spy.iloc[i]
        for h in H:
            if i + h < len(C) and pd.isna(r.get(f"ret{h}")):
                ret = C[t].iloc[i + h] / p0 - 1
                led.at[k, f"ret{h}"] = round(float(ret), 5)
                led.at[k, f"ex{h}"] = round(float(ret - (spy.iloc[i + h] / s0 - 1)), 5)
    led = led[COLS]
    led.to_csv(LEDGER, index=False)

    # ---- scorecard ----
    global REG
    REG = regime_series(C)
    bt = backtest(C, mats)
    models = []
    for m, meta in MODELS.items():
        L = led[led["model"] == m]
        live = {f"h{h}": stats(L[f"ret{h}"], L[f"ex{h}"]) for h in H}
        live["payoff20"] = payoff(L["ret20"])
        lreg = REG.reindex(pd.to_datetime(L["date"])).values
        live["by_regime"] = {r: stats(L["ret20"][lreg == r], L["ex20"][lreg == r]) for r in REGIMES}
        st, n = status(live["h20"])
        models.append(dict(meta, id=m, live_signals=int(len(L)), live=live, status=st,
                           backtest=bt.get(m), new_today=new.get(m, []),
                           today=[dict(ticker=t, **v) for t, v in sorted(active[m].items(), key=lambda kv: -(kv[1].get("score") or 0))]))
    # confluence: stocks on 2+ model lists today
    hits = {}
    for m in ("momentum", "meanrev", "value", "canslim"):
        for t in active[m]:
            hits.setdefault(t, []).append(MODELS[m]["name"])
    confluence = sorted([{"ticker": t, "models": v} for t, v in hits.items() if len(v) >= 2], key=lambda x: -len(x["models"]))
    # sector quadrants (relative-rotation style)
    ratio = rel / rel.rolling(63).mean() * 100
    momo = ratio.pct_change(10) * 100
    sectors = []
    for s in rel.columns:
        x, y = float(ratio[s].iloc[-1]), float(momo[s].iloc[-1])
        quad = "Leading" if x >= 100 and y >= 0 else "Weakening" if x >= 100 else "Improving" if y >= 0 else "Lagging"
        sectors.append({"etf": s, "name": prices.SECTOR_NAMES.get(s, s), "strength": round(x, 2), "momentum": round(y, 2),
                        "quadrant": quad, "score": round(float(mats["sector"][1][s].iloc[-1]), 2)})
    sectors.sort(key=lambda r: -r["score"])
    # recent live signals with progress so far
    recent = []
    for _, r in led.tail(60).iloc[::-1].iterrows():
        i = idx.get(str(r["date"])); t = r["ticker"]
        so_far = ex_so_far = None
        if i is not None and t in C:
            so_far = float(C[t].iloc[-1] / C[t].iloc[i] - 1); ex_so_far = so_far - float(spy.iloc[-1] / spy.iloc[i] - 1)
        recent.append({"date": r["date"], "model": r["model"], "ticker": t, "entry": r["entry"],
                       "since": None if so_far is None else round(so_far * 100, 2),
                       "ex_since": None if ex_so_far is None else round(ex_so_far * 100, 2),
                       "ret20": None if pd.isna(r["ret20"]) else round(float(r["ret20"]) * 100, 2)})
    write_json("scorecard.json", {
        "generated_at": now_iso(), "as_of": today, "live_since": str(led["date"].min()) if len(led) else today,
        "horizons": H, "regimes": REGIMES, "regime_now": str(REG.iloc[-1]), "models": models, "confluence": confluence, "sectors": sectors, "recent": recent,
        "notes": "Live = signals recorded as they happened, scored against the S&P 500 (SPY) 1/5/20/60 trading days later. "
                 "Backtest = the same price rules replayed over ~2 years on today's S&P 500 + Nasdaq-100 members "
                 "(survivorship bias makes it optimistic; no trading costs). Value and CAN SLIM have no backtest because "
                 "point-in-time fundamentals aren't available for free. A model needs 30+ scored signals before its "
                 "record means much. Research rankings, not buy signals."})
