"""Evening and morning alert triggers (blueprint section 05). Runs after the engine's other steps."""
import datetime as dt
import numpy as np
import pandas as pd
from common import read_json, ROOT
from notify import Notifier, et_now
import prices, fundamentals

MAX_LIST = 5   # cap per noisy trigger type per day


def pct(x):
    return f"{x:+.1f}%"


def market_alerts(n, st):
    """Market direction (M), regime and sector changes; engine failures."""
    last = n.state["last"]
    mk = (read_json("canslim.json", {}) or {}).get("market", {})
    if mk.get("state") and last.get("m_state") and mk["state"] != last["m_state"]:
        n.add(f"m:{mk['state']}", "market", f"Market direction changed: {mk['state']}",
              ([mk["note"].capitalize() + "."] if mk.get("note") else []) +
              [f"Was: {last['m_state']}. SPY above 50-day: {mk.get('spy_above_50d')}, above 200-day: {mk.get('spy_above_200d')}, "
               f"distribution days (25): {mk.get('distribution_days_25')}.",
               "O'Neil: new stock buys only in a confirmed uptrend; core index funds are unaffected."],
              priority="high", cooldown=1)
    if mk.get("state"):
        last["m_state"] = mk["state"]
    rg = ((read_json("macro.json", {}) or {}).get("regime") or {})
    if rg.get("name") and last.get("regime") and rg["name"] != last["regime"]:
        n.add(f"regime:{rg['name']}", "macro", f"Macro regime changed: {rg['name']}",
              [f"Was: {last['regime']}. Growth {rg['growth']}, inflation {rg['inflation']}.",
               f"Historically favored: {rg.get('favored')} (a tendency, not a forecast)."], priority="high", cooldown=7)
    if rg.get("name"):
        last["regime"] = rg["name"]
    sc = read_json("scorecard.json", {}) or {}
    quads = {s["etf"]: s["quadrant"] for s in sc.get("sectors", [])}
    prev = last.get("quads") or {}
    for etf, q in quads.items():
        if prev and prev.get(etf) != "Leading" and q == "Leading":
            name = next((s["name"] for s in sc["sectors"] if s["etf"] == etf), etf)
            n.add(f"sector:{etf}", "rotation", f"Sector rotation: {name} ({etf}) moved into Leading",
                  [f"Was {prev.get(etf)}. Strength vs the S&P is above its 3-month norm and rising."], cooldown=10)
    if quads:
        last["quads"] = quads
    inst = read_json("institutional.json", {}) or {}
    for c in inst.get("cot", []):
        if c.get("extreme"):
            n.add(f"cot:{c['code']}:{c['extreme']}", "positioning", f"Futures positioning: speculators {c['extreme']} in {c['name']}",
                  [f"Net {c['net_pct_oi']}% of open interest, {c['pctile_3y']}th percentile of 3 years (as of {c['as_of']}).",
                   "Crowded positioning can unwind sharply; a contrarian signal, not a timing tool."], cooldown=30)
    for r in inst.get("stocks", []):
        if (r.get("short_change_pct") or 0) >= 30 and (r.get("short_pct_float") or 0) >= 3:
            n.add(f"short:{r['ticker']}:{r.get('short_as_of')}", "positioning", f"{r['ticker']}: short interest up {r['short_change_pct']:.0f}% in a month",
                  [f"{r['short_pct_float']}% of float sold short, {r.get('days_to_cover')} days to cover (as of {r.get('short_as_of')})."],
                  ticker=r["ticker"], cooldown=20)
    bad = [k for k, v in (st.get("steps") or {}).items() if not v.get("ok")]
    if bad:
        n.add("engine:fail:" + ",".join(bad), "system", "Engine step failed: " + ", ".join(bad),
              [str((st["steps"][bad[0]] or {}).get("error", ""))[:200], "The tablet shows the last good data until the next run."],
              priority="high", cooldown=1)


def stock_alerts(n):
    C, V = prices.matrix("Close"), prices.matrix("Volume")
    stocks = [t for t in prices.tickers() if t in C and t in V]
    S, VV = C[stocks], V[stocks]
    ret1 = S.iloc[-1] / S.iloc[-2] - 1
    vol50 = VV.iloc[-51:-1].mean()
    rvol = VV.iloc[-1] / vol50.replace(0, np.nan)
    prior_hi = S.iloc[-253:-1].max()
    sd60 = S.pct_change().iloc[-61:-1].std()
    scores = (read_json("scores.json", {}) or {}).get("all", {})
    canslim = {i["ticker"]: i for i in (read_json("canslim.json", {}) or {}).get("items", [])}
    roc = lambda k: S.iloc[-1] / S.iloc[-k - 1] - 1
    rs = (2 * roc(63) + roc(126) + roc(189) + roc(252)).rank(pct=True) * 100
    day = str(S.index[-1].date())

    # opportunity scores
    sj = read_json("scores.json", {}) or {}
    for r in sj.get("top", []):
        if r["score"] >= 90:
            n.add(f"score90:{r['ticker']}", "score", f"{r['ticker']} scores {r['score']:.0f}/100: immediate research alert",
                  [r["why"], f"Key risk: {r['risk']}.", "Action: investigate before considering an entry."],
                  ticker=r["ticker"], priority="high", cooldown=10)
        elif r["score"] >= 85:
            n.add(f"score85:{r['ticker']}", "score", f"{r['ticker']} scores {r['score']:.0f}/100: high-priority candidate",
                  [r["why"], f"Key risk: {r['risk']}."], ticker=r["ticker"], cooldown=10)

    # breakouts: new 52-week closing high on 1.5x volume, RS 80+
    bo = [t for t in stocks if S[t].iloc[-1] > prior_hi[t] and rvol[t] >= 1.5 and rs[t] >= 80]
    for t in sorted(bo, key=lambda t: -rvol[t])[:MAX_LIST]:
        hot = t in canslim or scores.get(t, 0) >= 85
        n.add(f"breakout:{t}", "breakout", f"{t} broke out to a 52-week high on {rvol[t]:.1f}x volume",
              [f"Close {S[t].iloc[-1]:.2f} ({pct(ret1[t] * 100)} today), RS {rs[t]:.0f}, score {scores.get(t, 0):.0f}.",
               "O'Neil reads heavy-volume breakouts as institutional demand; in a correction they fail more often."],
              ticker=t, priority="high" if hot else "normal", cooldown=10)

    # unusual volume (3x) and overreactions (-10% on a quality name)
    uv = [t for t in stocks if rvol[t] >= 3 and t not in bo]
    for t in sorted(uv, key=lambda t: -rvol[t])[:MAX_LIST]:
        n.add(f"uvol:{t}", "volume", f"{t}: unusual volume, {rvol[t]:.1f}x normal",
              [f"{pct(ret1[t] * 100)} today. Check the news: no reason is known to the engine."], ticker=t, cooldown=5)
    fund = fundamentals.load().get("data", {})
    for t in [t for t in stocks if ret1[t] <= -0.10]:
        f = fund.get(t, {})
        quality = (f.get("roeTTM") or 0) >= 15 and (f.get("epsGrowth3Y") or 0) > 0
        n.add(f"drop:{t}", "overreaction", f"{t} fell {abs(ret1[t]) * 100:.1f}% today",
              ["Quality company (ROE 15%+, growing EPS)." if quality else "Check fundamentals before reading this as an overreaction.",
               "Possible overreaction if guidance is unchanged: confirm with the news and filings."],
              ticker=t, priority="high" if quality else "normal", cooldown=5)

    # anomaly detector: moves beyond 4 standard deviations of the last 60 days
    z = (ret1 / sd60.replace(0, np.nan)).abs()
    for t in [t for t in z.sort_values(ascending=False).index[:MAX_LIST] if z[t] >= 4 and abs(ret1[t]) < 0.10]:
        n.add(f"anom:{t}", "anomaly", f"Anomaly: {t} moved {pct(ret1[t] * 100)} ({z[t]:.1f} standard deviations)",
              ["Outside its normal range for the last 60 days; outside any model's rules."], ticker=t, cooldown=5)

    # earnings acceleration (latest quarter well above the trailing year)
    acc = []
    for t in stocks:
        f = fund.get(t, {})
        q, ttm = f.get("epsGrowthQuarterlyYoy"), f.get("epsGrowthTTMYoy")
        if q is not None and ttm is not None and q >= 25 and q >= ttm + 15 and rs.get(t, 0) >= 70:
            acc.append((t, q, ttm))
    for t, q, ttm in sorted(acc, key=lambda x: -(x[1] - x[2]))[:MAX_LIST]:
        n.add(f"accel:{t}", "earnings", f"{t}: earnings accelerating",
              [f"Latest quarter EPS {q:+.0f}% y/y vs {ttm:+.0f}% over the trailing year; RS {rs[t]:.0f}."], ticker=t, cooldown=30)

    # insider cluster buys
    for r in (read_json("insiders.json", {}) or {}).get("items", []):
        if r["cluster"]:
            n.add(f"insider:{r['ticker']}:{r['latest']}", "insider", f"{r['ticker']}: {r['buyers']} insiders bought on the open market",
                  [f"${r['value']:,} total, latest {r['latest']} ({', '.join(r['names'][:3])})."],
                  ticker=r["ticker"], priority="high" if r["value"] >= 1_000_000 else "normal", cooldown=60)

    # pivot breakouts from proper bases (O'Neil's buy point)
    for b in (read_json("bases.json", {}) or {}).get("bases", []):
        if b.get("breakout_today"):
            t = b["ticker"]; strong = rs.get(t, 0) >= 80
            n.add(f"pivot:{t}:{b['pivot']}", "breakout", f"{t} broke out of a {b['weeks']}-week {b['type']} at its {b['pivot']:.2f} pivot",
                  [f"Volume {b['volume_ratio']}x normal; buy zone up to {b['buy_zone_top']:.2f}. Base depth {b['depth_pct']}%.",
                   "O'Neil's classic buy point; in a correction or rally attempt, breakouts fail more often."],
                  ticker=t, priority="high" if strong else "normal", cooldown=20)
    # emerging themes: an industry group with 3+ stocks at new highs, or a big rank jump
    for g in (read_json("industries.json", {}) or {}).get("groups", []):
        if g["new_highs"] >= 3:
            n.add(f"theme:{g['name']}", "theme", f"Emerging theme: {g['new_highs']} {g['name']} stocks at 52-week highs",
                  [f"Group rank {g['rank']} of {g['of']}; leaders {', '.join(x['ticker'] for x in g['leaders'])}."], cooldown=14)
        elif (g.get("rank_change_4w") or 0) >= max(8, g["of"] // 4):
            n.add(f"grouprise:{g['name']}", "theme", f"{g['name']} climbed {g['rank_change_4w']} places in 4 weeks",
                  [f"Now rank {g['rank']} of {g['of']}; 1-month return {g['ret_1m']:+.1f}%."], cooldown=21)
    # material SEC filings and analyst upgrades on research names
    nitems = (read_json("news.json", {}) or {}).get("items", [])
    upgrades = sorted([r for r in nitems if ((r.get("analysts") or {}).get("net_change") or 0) >= 2],
                      key=lambda r: -r["analysts"]["net_change"])[:MAX_LIST]
    up_ok = {r["ticker"] for r in upgrades}
    for r in nitems:
        for f in r.get("filings", []):
            if f.get("material"):
                what = ", ".join(f["labels"]) or f["form"]
                n.add(f"filing:{r['ticker']}:{f['date']}:{f['form']}:{','.join(f['items'])}", "filing",
                      f"{r['ticker']} filed a {f['form']}: {what}", [f"Filed {f['date']}. {f['url']}"],
                      ticker=r["ticker"], priority="high" if any(x in ("1.03", "1.05", "4.02", "5.01", "2.01") for x in f["items"]) else "normal", cooldown=30)
        a = r.get("analysts") or {}
        if r["ticker"] in up_ok:
            n.add(f"upgrade:{r['ticker']}:{a.get('period')}", "analysts", f"{r['ticker']}: analysts turning more bullish",
                  [f"{a['buy']} buy / {a['hold']} hold / {a['sell']} sell ({a['period']}); net {a['net_change']:+d} vs last month."],
                  ticker=r["ticker"], cooldown=30)

    # risk warnings: live ledger signals down 8% from entry (O'Neil's loss line)
    lp = ROOT / "engine" / "ledger.csv"
    if lp.exists():
        L = pd.read_csv(lp, dtype={"date": str})
        recent = L[L["date"] >= (dt.date.today() - dt.timedelta(days=90)).isoformat()]
        for _, r in recent.iterrows():
            t = r["ticker"]
            if t in C and r["entry"] and C[t].iloc[-1] <= r["entry"] * 0.92:
                n.add(f"loss8:{r['model']}:{t}:{r['date']}", "risk", f"Risk warning: {t} is {(1 - C[t].iloc[-1] / r['entry']) * 100:.0f}% below its signal entry",
                      [f"{r['model']} signal on {r['date']} at {r['entry']:.2f}; now {C[t].iloc[-1]:.2f}. O'Neil cuts losses at 7-8%."],
                      ticker=t, cooldown=365)
    return day


def run(mode="evening"):
    n = Notifier()
    st = read_json("status.json", {}) or {}
    market_alerts(n, st)
    header = []
    if mode == "evening":
        day = stock_alerts(n)
        mk = (read_json("canslim.json", {}) or {}).get("market", {})
        sj = read_json("scores.json", {}) or {}
        sc = read_json("scorecard.json", {}) or {}
        newsig = sum(len(m.get("new_today") or []) for m in sc.get("models", []))
        top = ", ".join(f"{r['ticker']} {r['score']:.0f}" for r in sj.get("top", [])[:5])
        header = [f"Close {day} · market: {mk.get('state', '?')} ({mk.get('distribution_days_25', '?')} distribution days)",
                  f"Top opportunity scores: {top}", f"New model signals today: {newsig}"]
        n.finish(digest={"title": "Investment HQ · Evening digest", "header": header})
    else:
        n.finish(digest={"title": "Investment HQ · Overnight alerts", "header": []} if n.state.get("queue") or n.new else None)
