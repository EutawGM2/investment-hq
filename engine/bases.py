"""O'Neil chart bases: cup / cup-with-handle / flat base, pivot point and buy zone (pivot to +5%).

Heuristics (no pattern recognition is perfect): a prior uptrend of 20%+ into a left-side high; a correction of
5-35% lasting 5+ weeks; the pivot is the handle's high when a shallow handle forms in the upper half of the base,
otherwise the left-side high. Breakout = close through the pivot on volume at least 40% above its 50-day average.
"""
import numpy as np
import pandas as pd
from common import write_json, read_json, now_iso
import prices


def detect(c, v):
    c, v = c.dropna(), v.reindex(c.index)
    if len(c) < 160:
        return None
    p = float(c.iloc[-1])
    win = c.iloc[-325:]
    left = win.iloc[:-25]
    if left.empty:
        return None
    hp = int(np.argmax(left.values))
    H, start = float(left.iloc[hp]), left.index[hp]
    after = win.loc[start:]
    low = float(after.min())
    depth = (1 - low / H) * 100
    length = len(after)
    pre = c.loc[:start].iloc[-130:]
    prior_up = (H / float(pre.min()) - 1) * 100 if len(pre) > 20 else 0
    if prior_up < 20 or depth < 5 or depth > 35 or length < 25:
        return None
    low_pos = int(np.argmin(after.values)) / max(length - 1, 1)
    btype = "flat base" if depth <= 15 else ("cup" if 0.2 <= low_pos <= 0.8 and length >= 35 else "consolidation")
    pivot, handle = H, False
    recent = c.iloc[-15:]
    hh = float(recent.max())
    if btype == "cup" and hh < H and hh >= low + 0.5 * (H - low) and (1 - float(recent.iloc[recent.values.argmax():].min()) / hh) * 100 <= 12:
        pivot, handle, btype = hh, True, "cup with handle"
    pivot = round(pivot * 1.001, 2)
    vol50 = float(v.iloc[-51:-1].mean()) if v.notna().sum() > 60 else np.nan
    vr = float(v.iloc[-1]) / vol50 if vol50 and not np.isnan(vol50) else None
    if p < low:
        status = "failed (below base low)"
    elif p > pivot * 1.05:
        status = "extended (over 5% past pivot)"
    elif p >= pivot:
        status = "in buy zone"
    elif p >= pivot * 0.95:
        status = "near pivot"
    else:
        status = "forming"
    breakout = bool(p >= pivot and float(c.iloc[-2]) < pivot and vr is not None and vr >= 1.4)
    return {"type": btype, "start": str(start.date()), "weeks": round(length / 5), "depth_pct": round(depth, 1),
            "pivot": pivot, "buy_zone_top": round(pivot * 1.05, 2), "price": round(p, 2), "status": status,
            "pct_to_pivot": round((pivot / p - 1) * 100, 1), "handle": handle, "breakout_today": breakout,
            "volume_ratio": None if vr is None else round(vr, 2)}


def run():
    C, V = prices.matrix("Close"), prices.matrix("Volume")
    names = [i["ticker"] for i in (read_json("canslim.json", {}) or {}).get("items", [])]
    names += (read_json("candidates.json", {}) or {}).get("tickers", [])
    names += [r["ticker"] for r in (read_json("scores.json", {}) or {}).get("top", [])[:40]]
    out = []
    for t in dict.fromkeys(names):
        if t in C and t in V:
            b = detect(C[t], V[t])
            if b:
                out.append({"ticker": t, **b})
    order = {"in buy zone": 0, "near pivot": 1, "forming": 2, "extended (over 5% past pivot)": 3, "failed (below base low)": 4}
    out.sort(key=lambda r: (order.get(r["status"], 9), abs(r["pct_to_pivot"])))
    write_json("bases.json", {"generated_at": now_iso(), "checked": len(dict.fromkeys(names)), "bases": out,
                              "method": __doc__.strip()})
    print(f"bases: {len(out)} found; in buy zone {sum(r['status'] == 'in buy zone' for r in out)}, breakouts today {sum(r['breakout_today'] for r in out)}")
