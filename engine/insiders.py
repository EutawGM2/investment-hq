"""Open-market insider purchases (Form 4, code P) over the last 90 days for screen candidates, via Finnhub."""
import datetime as dt
from common import write_json, read_json, now_iso, Finnhub

EXTRA = ["NVDA", "MSFT", "AAPL", "AMZN", "GOOGL", "META", "JPM", "XOM", "UNH", "LLY"]


def run():
    fh = Finnhub()
    if not fh.ok:
        raise RuntimeError("FINNHUB_API_KEY secret is missing")
    cands = (read_json("candidates.json", {}) or {}).get("tickers", [])
    tickers = list(dict.fromkeys(cands + EXTRA))[:90]
    since = (dt.date.today() - dt.timedelta(days=90)).isoformat()
    out, errors = [], []
    for t in tickers:
        try:
            d = fh.call("stock/insider-transactions", symbol=t.replace("-", "."), **{"from": since})
        except PermissionError as e:
            errors.append(str(e)); break
        except Exception as e:
            errors.append(f"{t}: {e}"); continue
        buys = [x for x in d.get("data", []) if x.get("transactionCode") == "P" and (x.get("change") or 0) > 0]
        if not buys:
            continue
        people = sorted({b.get("name", "") for b in buys})
        value = sum((b.get("change") or 0) * (b.get("transactionPrice") or 0) for b in buys)
        out.append({"ticker": t, "buyers": len(people), "names": people[:4], "shares": int(sum(b["change"] for b in buys)),
                    "value": round(value), "latest": max(b.get("transactionDate") or "" for b in buys),
                    "cluster": len(people) >= 2})
    out.sort(key=lambda r: (r["cluster"], r["value"]), reverse=True)
    write_json("insiders.json", {"generated_at": now_iso(), "source": "Finnhub (SEC Form 4)", "window_days": 90,
                                 "checked": len(tickers), "items": out, "errors": errors[:5]})
