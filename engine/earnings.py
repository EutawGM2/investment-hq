"""Earnings calendar + recent surprises from Finnhub (free tier), filtered to the screening universe."""
import datetime as dt
from common import write_json, read_json, now_iso, Finnhub
import universe


def run():
    fh = Finnhub()
    if not fh.ok:
        raise RuntimeError("FINNHUB_API_KEY secret is missing")
    uni = {s.replace("-", ".") for s in universe.load()}
    today = dt.date.today()
    data = fh.call("calendar/earnings", **{"from": (today - dt.timedelta(days=10)).isoformat(),
                                           "to": (today + dt.timedelta(days=21)).isoformat()})
    watch = {i["ticker"].replace("-", ".") for i in (read_json("canslim.json", {}) or {}).get("items", [])}
    upcoming, recent = [], []
    for e in data.get("earningsCalendar", []):
        sym = e.get("symbol")
        if sym not in uni:
            continue
        row = {"ticker": sym.replace(".", "-"), "date": e.get("date"), "hour": e.get("hour") or "",
               "eps_est": e.get("epsEstimate"), "eps_act": e.get("epsActual"),
               "rev_est": e.get("revenueEstimate"), "rev_act": e.get("revenueActual"),
               "on_list": sym in watch}
        if e.get("date", "") >= today.isoformat() and e.get("epsActual") is None:
            upcoming.append(row)
        elif e.get("epsActual") is not None:
            est = e.get("epsEstimate")
            if est not in (None, 0):
                row["surprise"] = round((e["epsActual"] - est) / abs(est) * 100, 1)
            recent.append(row)
    upcoming.sort(key=lambda r: (r["date"], {"bmo": 0, "dmh": 1, "amc": 2}.get(r["hour"], 3), -(r["rev_est"] or 0)))
    recent.sort(key=lambda r: (r["date"], abs(r.get("surprise") or 0)), reverse=True)
    write_json("earnings.json", {"generated_at": now_iso(), "source": "Finnhub", "universe": "S&P 500 + Nasdaq-100",
                                 "upcoming": upcoming[:150], "recent": recent[:80]})
