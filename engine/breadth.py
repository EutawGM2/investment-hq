"""Market breadth from the 500-stock universe: % advancing, % above 50/200-day averages, new 52-week highs vs lows."""
import pandas as pd
from common import write_json, now_iso
import prices


def run():
    C = prices.matrix("Close")
    S = C[[t for t in prices.tickers() if t in C]]
    valid = S.notna()
    adv = ((S > S.shift(1)) & valid).sum(axis=1) / (valid & S.shift(1).notna()).sum(axis=1) * 100
    a50 = (S > S.rolling(50).mean()).sum(axis=1) / S.rolling(50).mean().notna().sum(axis=1) * 100
    a200 = (S > S.rolling(200).mean()).sum(axis=1) / S.rolling(200).mean().notna().sum(axis=1) * 100
    hi = (S >= S.rolling(252, min_periods=200).max()).sum(axis=1)
    lo = (S <= S.rolling(252, min_periods=200).min()).sum(axis=1)
    last = S.index[-1]
    tail = lambda s, n=130: [[d.strftime("%Y-%m-%d"), round(float(v), 1)] for d, v in s.iloc[-n:].items()]
    write_json("breadth.json", {
        "generated_at": now_iso(), "as_of": last.strftime("%Y-%m-%d"), "universe": int(S.shape[1]),
        "advancing_pct": round(float(adv.iloc[-1]), 1), "above50_pct": round(float(a50.iloc[-1]), 1),
        "above200_pct": round(float(a200.iloc[-1]), 1), "new_highs": int(hi.iloc[-1]), "new_lows": int(lo.iloc[-1]),
        "above50_5d_ago": round(float(a50.iloc[-6]), 1), "above200_5d_ago": round(float(a200.iloc[-6]), 1),
        "history": {"above50": tail(a50), "above200": tail(a200), "advancing": tail(adv, 30),
                    "net_highs": tail(hi - lo, 60)}})
    print(f"breadth {last.date()}: adv {adv.iloc[-1]:.0f}%, >50d {a50.iloc[-1]:.0f}%, >200d {a200.iloc[-1]:.0f}%, NH {hi.iloc[-1]} NL {lo.iloc[-1]}")
