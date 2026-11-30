"""Institutional positioning from free, delayed disclosures (blueprint screen 7).

- CFTC Commitments of Traders (weekly, positions as of Tuesday, published Friday): speculators' net futures
  positions in S&P 500, Nasdaq 100, 10-year Treasury, gold, crude oil and the US dollar, with a 3-year percentile.
- Short interest (exchange data, twice a month, ~2 weeks delayed) and top institutional holders' latest 13F changes
  (quarterly, filed up to 45 days after quarter end), via Yahoo Finance, for research-list names.
"""
import datetime as dt
import pandas as pd
import yfinance as yf
from common import get, read_json, write_json, now_iso

COT_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"   # Legacy Commitments of Traders, futures only
CONTRACTS = [("13874A", "S&P 500 (E-mini)"), ("209742", "Nasdaq 100 (E-mini)"), ("043602", "10-year Treasury note"),
             ("088691", "Gold"), ("067651", "WTI crude oil"), ("098662", "US Dollar Index")]


def cot():
    out = []
    start = (dt.date.today() - dt.timedelta(days=3 * 365 + 30)).isoformat()
    for code, name in CONTRACTS:
        try:
            rows = get(COT_URL, params={"cftc_contract_market_code": code, "$where": f"report_date_as_yyyy_mm_dd >= '{start}'",
                                        "$order": "report_date_as_yyyy_mm_dd ASC", "$limit": 500}).json()
            d = pd.DataFrame(rows)
            if d.empty:
                continue
            for c in ("noncomm_positions_long_all", "noncomm_positions_short_all", "open_interest_all"):
                d[c] = pd.to_numeric(d[c], errors="coerce")
            d["net"] = d["noncomm_positions_long_all"] - d["noncomm_positions_short_all"]
            d["net_pct_oi"] = d["net"] / d["open_interest_all"] * 100
            last, prev = d.iloc[-1], d.iloc[-2]
            pctile = float((d["net_pct_oi"] <= last["net_pct_oi"]).mean() * 100)
            out.append({"code": code, "name": name, "as_of": str(last["report_date_as_yyyy_mm_dd"])[:10],
                        "net": int(last["net"]), "net_change_wk": int(last["net"] - prev["net"]),
                        "net_pct_oi": round(float(last["net_pct_oi"]), 1), "pctile_3y": round(pctile),
                        "extreme": "crowded long" if pctile >= 95 else "crowded short" if pctile <= 5 else "",
                        "history": [[str(r["report_date_as_yyyy_mm_dd"])[:10], round(float(r["net_pct_oi"]), 1)] for _, r in d.tail(78).iterrows()]})
        except Exception as e:
            print("COT", name, "failed:", e)
    return out


def stocks():
    names = [i["ticker"] for i in (read_json("canslim.json", {}) or {}).get("items", [])][:20]
    names += [r["ticker"] for r in (read_json("scores.json", {}) or {}).get("top", [])[:15]]
    out = []
    for t in list(dict.fromkeys(names))[:30]:
        row = {"ticker": t}
        try:
            tk = yf.Ticker(t)
            info = tk.info
            sh, prior = info.get("sharesShort"), info.get("sharesShortPriorMonth")
            row.update({"short_pct_float": round(info["shortPercentOfFloat"] * 100, 2) if info.get("shortPercentOfFloat") else None,
                        "short_change_pct": round((sh / prior - 1) * 100, 1) if sh and prior else None,
                        "days_to_cover": info.get("shortRatio"),
                        "short_as_of": dt.datetime.fromtimestamp(info["dateShortInterest"]).strftime("%Y-%m-%d") if info.get("dateShortInterest") else None,
                        "inst_pct": round(info["heldPercentInstitutions"] * 100, 1) if info.get("heldPercentInstitutions") else None})
            ih = tk.institutional_holders
            if ih is not None and len(ih) and "pctChange" in ih:
                pc = pd.to_numeric(ih["pctChange"], errors="coerce").dropna()
                row.update({"holders_adding": int((pc > 0.01).sum()), "holders_trimming": int((pc < -0.01).sum()),
                            "holders_as_of": str(pd.to_datetime(ih["Date Reported"]).max().date()) if "Date Reported" in ih else None,
                            "top_holder": str(ih.iloc[0]["Holder"]) if "Holder" in ih else None})
        except Exception as e:
            print("holders", t, e)
        out.append(row)
    return out


def run():
    c, s = cot(), stocks()
    write_json("institutional.json", {"generated_at": now_iso(), "cot": c, "stocks": s,
                                      "note": "Delayed disclosures, not live activity: CFTC positions are as of the prior Tuesday; "
                                              "short interest is twice-monthly and about two weeks old; 13F holdings are quarterly and "
                                              "filed up to 45 days after the quarter ends."})
    print(f"institutional: {len(c)} futures markets, {len(s)} stocks")
    if not c and not s:
        raise RuntimeError("no institutional data loaded")
