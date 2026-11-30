"""News and filings for research names (blueprint screen 8 'AI news intelligence', alert 'Acquisition').

- Company headlines (Finnhub, last 3 days)
- SEC EDGAR filings in the last 10 days: 8-Ks with their item meanings, 13D/13G stakes, 10-Q/10-K
- Analyst recommendation trends (Finnhub monthly counts: strong buy ... strong sell)
The AI briefings interpret these; this step only collects and labels them.
"""
import os, datetime as dt
from common import get, read_json, write_json, now_iso, Finnhub

ITEMS = {"1.01": "material agreement", "1.02": "agreement terminated", "1.03": "bankruptcy", "1.05": "cybersecurity incident",
         "2.01": "acquisition or sale completed", "2.02": "quarterly results", "2.03": "new debt", "2.05": "restructuring costs",
         "2.06": "impairment", "3.01": "listing problem", "3.02": "unregistered share sale", "4.01": "auditor change",
         "4.02": "past results unreliable (restatement)", "5.01": "change in control", "5.02": "executive or director change",
         "5.03": "bylaws change", "5.07": "shareholder vote results", "7.01": "Reg FD disclosure", "8.01": "other event",
         "9.01": "financial exhibits"}
MATERIAL = {"1.01", "1.03", "1.05", "2.01", "2.05", "2.06", "3.01", "4.01", "4.02", "5.01", "5.02"}


def sec_headers():
    contact = os.environ.get("SEC_CONTACT", "").strip() or "investment-hq research dashboard github.com/EutawGM2/investment-hq"
    return {"User-Agent": f"InvestmentHQ {contact}", "Accept-Encoding": "gzip, deflate"}


def cik_map():
    try:
        j = get("https://www.sec.gov/files/company_tickers.json", headers=sec_headers()).json()
        return {v["ticker"].upper().replace(".", "-"): str(v["cik_str"]).zfill(10) for v in j.values()}
    except Exception as e:
        print("SEC ticker map failed:", e)
        return {}


def filings(cik, since):
    j = get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=sec_headers()).json()
    r = j.get("filings", {}).get("recent", {})
    out = []
    for i, form in enumerate(r.get("form", [])):
        d = r["filingDate"][i]
        if d < since:
            break
        if form not in ("8-K", "8-K/A", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "10-Q", "10-K", "S-3", "424B5"):
            continue
        items = [x.strip() for x in (r.get("items", [""] * (i + 1))[i] or "").split(",") if x.strip()]
        acc = r["accessionNumber"][i].replace("-", "")
        out.append({"form": form, "date": d, "items": items, "labels": [ITEMS.get(x, x) for x in items if x != "9.01"],
                    "material": any(x in MATERIAL for x in items) or form.startswith("SC 13D") or form in ("S-3", "424B5"),
                    "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{r['primaryDocument'][i]}"})
    return out[:6]


def run():
    fh = Finnhub()
    names = [i["ticker"] for i in (read_json("canslim.json", {}) or {}).get("items", [])][:20]
    names += [r["ticker"] for r in (read_json("scores.json", {}) or {}).get("top", [])[:15]]
    names = list(dict.fromkeys(names))[:30]
    today = dt.date.today()
    ciks = cik_map()
    out = []
    for t in names:
        sym = t.replace("-", ".")
        row = {"ticker": t, "headlines": [], "filings": [], "analysts": None}
        if fh.ok:
            try:
                news = fh.call("company-news", symbol=sym, **{"from": (today - dt.timedelta(days=3)).isoformat(), "to": today.isoformat()})
                seen = set()
                for n in sorted(news, key=lambda x: -x.get("datetime", 0)):
                    h = (n.get("headline") or "").strip()
                    if h and h.lower() not in seen:
                        seen.add(h.lower())
                        row["headlines"].append({"headline": h[:200], "source": n.get("source"), "url": n.get("url"),
                                                 "time": dt.datetime.fromtimestamp(n.get("datetime", 0), dt.timezone.utc).isoformat()})
                    if len(row["headlines"]) >= 4:
                        break
            except Exception as e:
                print("news", t, e)
            try:
                rec = fh.call("stock/recommendation", symbol=sym)
                if len(rec) >= 2:
                    a, b = rec[0], rec[1]
                    bull = lambda x: (x.get("strongBuy", 0) + x.get("buy", 0))
                    bear = lambda x: (x.get("sell", 0) + x.get("strongSell", 0))
                    row["analysts"] = {"period": a.get("period"), "buy": bull(a), "hold": a.get("hold", 0), "sell": bear(a),
                                       "net_change": (bull(a) - bear(a)) - (bull(b) - bear(b))}
            except Exception as e:
                print("recommendation", t, e)
        since = (today - dt.timedelta(days=10)).isoformat()
        if t in ciks:
            try:
                row["filings"] = filings(ciks[t], since)
            except Exception as e:
                print("filings", t, e)
        elif fh.ok:   # fallback when SEC.gov refuses (it needs a contact email: SEC_CONTACT secret)
            try:
                fl = fh.call("stock/filings", symbol=sym, **{"from": since, "to": today.isoformat()})
                for f in fl[:6]:
                    form = f.get("form", "")
                    if form in ("8-K", "8-K/A", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "10-Q", "10-K", "S-3", "424B5"):
                        row["filings"].append({"form": form, "date": (f.get("filedDate") or "")[:10], "items": [],
                                               "labels": ["details on SEC.gov"] if form.startswith("8-K") else [],
                                               "material": form.startswith("SC 13D") or form in ("S-3", "424B5"),
                                               "url": f.get("reportUrl") or f.get("filingUrl")})
            except Exception as e:
                print("finnhub filings", t, e)
        out.append(row)
    write_json("news.json", {"generated_at": now_iso(), "items": out,
                             "note": "Headlines from Finnhub (last 3 days), filings from SEC EDGAR (last 10 days), analyst counts from Finnhub (monthly)."})
    print(f"news: {len(out)} names, {sum(len(r['headlines']) for r in out)} headlines, {sum(len(r['filings']) for r in out)} filings")
