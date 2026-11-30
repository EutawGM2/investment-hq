"""Industry-group strength (O'Neil: buy leaders in leading industries) and emerging-theme detection.

Industry labels come from Finnhub company profiles, cached for 30 days. Group strength = median RS of the group's
stocks; groups are ranked and the rank is tracked daily so rising groups stand out.
"""
import json, datetime as dt
import pandas as pd
from common import ROOT, write_json, now_iso, Finnhub, tv_exchange
import prices

CACHE = ROOT / "engine" / "cache" / "industries.json"
RANKS = ROOT / "engine" / "cache" / "group_ranks.json"


def labels():
    try:
        cur = json.loads(CACHE.read_text())
    except Exception:
        cur = {"updated": None, "data": {}}
    uni = prices.tickers()
    fresh = cur.get("updated") and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(cur["updated"])).days < 30
    missing = [t for t in uni if t not in cur["data"]]
    if fresh and len(missing) < 25:
        return cur["data"]
    fh = Finnhub()
    if not fh.ok:
        return cur["data"]
    todo = uni if not fresh else missing
    for t in todo:
        try:
            p = fh.call("stock/profile2", symbol=t.replace("-", "."))
            cur["data"][t] = {"industry": p.get("finnhubIndustry") or "Other", "name": p.get("name"), "exchange": tv_exchange(p.get("exchange"))}
        except Exception as e:
            print("profile", t, e)
    cur["updated"] = now_iso()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cur, separators=(",", ":")))
    print(f"industry labels refreshed for {len(todo)} names")
    return cur["data"]


def run():
    lab = labels()
    C = prices.matrix("Close")
    stocks = [t for t in prices.tickers() if t in C and t in lab]
    S = C[stocks]
    roc = lambda n: S.iloc[-1] / S.iloc[-n - 1] - 1
    rs = (2 * roc(63) + roc(126) + roc(189) + roc(252)).rank(pct=True) * 98 + 1
    newhi = S.iloc[-1] >= S.iloc[-252:].max()
    df = pd.DataFrame({"industry": [lab[t]["industry"] for t in stocks], "rs": rs, "r1m": roc(21) * 100, "r3m": roc(63) * 100,
                       "newhi": newhi}, index=stocks)
    g = df.groupby("industry").agg(n=("rs", "size"), rs=("rs", "median"), r1m=("r1m", "median"), r3m=("r3m", "median"),
                                   new_highs=("newhi", "sum"))
    g = g[g["n"] >= 3].sort_values("rs", ascending=False)
    g["rank"] = range(1, len(g) + 1)
    today = str(S.index[-1].date())
    try:
        hist = json.loads(RANKS.read_text())
    except Exception:
        hist = {}
    hist[today] = {k: int(v) for k, v in g["rank"].items()}
    hist = dict(sorted(hist.items())[-90:])
    RANKS.write_text(json.dumps(hist))
    past = [d for d in sorted(hist) if d <= str((S.index[-1] - pd.Timedelta(days=28)).date())]
    old = hist[past[-1]] if past else {}
    groups = []
    for name, r in g.iterrows():
        members = df[df["industry"] == name].sort_values("rs", ascending=False)
        groups.append({"name": name, "n": int(r["n"]), "rank": int(r["rank"]), "of": len(g),
                       "leading": bool(r["rank"] <= max(1, round(len(g) * 0.2))), "rs_median": round(float(r["rs"])),
                       "ret_1m": round(float(r["r1m"]), 1), "ret_3m": round(float(r["r3m"]), 1), "new_highs": int(r["new_highs"]),
                       "rank_change_4w": (old[name] - int(r["rank"])) if name in old else None,
                       "leaders": [{"ticker": t, "rs": round(float(x))} for t, x in members["rs"].head(3).items()]})
    write_json("industries.json", {"generated_at": now_iso(), "as_of": today, "groups": groups,
                                   "stock_group": {t: lab[t]["industry"] for t in stocks},
                                   "note": "Group strength = median 12-month relative strength of its S&P 500/Nasdaq-100 members (groups with 3+ members)."})
    print(f"industries: {len(groups)} groups; leaders {[x['name'] for x in groups[:3]]}")
