"""Screening universe: S&P 500 + Nasdaq-100, refreshed from Wikipedia with a cached fallback."""
import io
import pandas as pd
from common import ROOT, get

CACHE = ROOT / "engine" / "universe.csv"


def _table(url, col_options):
    html = get(url).text
    for t in pd.read_html(io.StringIO(html)):
        for c in col_options:
            if c in t.columns:
                return t[c].astype(str).str.strip().tolist()
    return []


def load():
    try:
        spx = _table("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", ["Symbol"])
        ndx = _table("https://en.wikipedia.org/wiki/Nasdaq-100", ["Ticker", "Symbol"])
        syms = sorted({s.replace(".", "-") for s in spx + ndx if s and s != "nan"})
        if len(syms) > 450:
            pd.DataFrame({"symbol": syms}).to_csv(CACHE, index=False)
            print(f"universe: {len(syms)} symbols (fresh)")
            return syms
    except Exception as e:
        print("universe refresh failed:", e)
    syms = pd.read_csv(CACHE)["symbol"].tolist()
    print(f"universe: {len(syms)} symbols (cached)")
    return syms
