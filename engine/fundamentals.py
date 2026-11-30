"""Weekly cache of Finnhub fundamentals for the value model (60 calls/min free limit, ~10 min for 500 names)."""
import json, datetime as dt
from common import ROOT, Finnhub, now_iso
import universe

CACHE = ROOT / "engine" / "cache" / "fundamentals.json"
FIELDS = ["peTTM", "pfcfShareTTM", "roeTTM", "epsGrowth3Y", "epsGrowthQuarterlyYoy", "epsGrowthTTMYoy", "revenueGrowthQuarterlyYoy",
          "totalDebt/totalEquityQuarterly", "netProfitMarginTTM", "dividendYieldIndicatedAnnual", "marketCapitalization"]


def load():
    try:
        return json.loads(CACHE.read_text())
    except Exception:
        return {"updated": None, "data": {}}


def refresh(max_age_days=6):
    cur = load()
    if cur.get("updated"):
        age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(cur["updated"])
        if age.days < max_age_days:
            print(f"fundamentals cache is {age.days} days old; keeping it")
            return cur
    fh = Finnhub()
    if not fh.ok:
        print("no Finnhub key; fundamentals not refreshed"); return cur
    data = {}
    for t in universe.load():
        try:
            m = fh.call("stock/metric", symbol=t.replace("-", "."), metric="all").get("metric", {}) or {}
            data[t] = {k: m.get(k) for k in FIELDS}
        except Exception as e:
            print("metric", t, e)
    out = {"updated": now_iso(), "data": data}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(out, separators=(",", ":")))
    print(f"fundamentals refreshed for {len(data)} names")
    return out
