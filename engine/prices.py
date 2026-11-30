"""One shared yfinance download per engine run (3 years of daily bars) for every model."""
import time
import pandas as pd
import yfinance as yf
import universe

SECTORS = ["XLK", "XLF", "XLV", "XLY", "XLI", "XLC", "XLE", "XLP", "XLU", "XLB", "XLRE"]
SECTOR_NAMES = {"XLK": "Technology", "XLF": "Financials", "XLV": "Health care", "XLY": "Consumer discretionary",
                "XLI": "Industrials", "XLC": "Communication", "XLE": "Energy", "XLP": "Consumer staples",
                "XLU": "Utilities", "XLB": "Materials", "XLRE": "Real estate"}
_RAW = None


def tickers():
    return universe.load()


def raw(_ignored=None):
    """Multi-index (ticker, field) frame for the universe + SPY + sector ETFs; downloaded once per run."""
    global _RAW
    if _RAW is not None:
        return _RAW
    names = list(dict.fromkeys(tickers() + ["SPY"] + SECTORS))
    frames = []
    for i in range(0, len(names), 100):
        chunk = names[i:i + 100]
        for attempt in range(3):
            try:
                frames.append(yf.download(chunk, period="3y", interval="1d", group_by="ticker",
                                          auto_adjust=True, threads=True, progress=False))
                break
            except Exception as e:
                print("yfinance chunk failed:", e); time.sleep(10)
    _RAW = pd.concat(frames, axis=1) if frames else pd.DataFrame()
    return _RAW


def matrix(field="Close"):
    df = raw()
    out = {}
    for t in df.columns.get_level_values(0).unique():
        try:
            s = df[t][field]
            if s.notna().sum() > 60:
                out[t] = s
        except Exception:
            pass
    m = pd.DataFrame(out).sort_index()
    m = m[m.index.dayofweek < 5]
    # drop rows where the market clearly wasn't open (SPY missing)
    if "SPY" in m:
        m = m[m["SPY"].notna()]
    return m.ffill(limit=3)
