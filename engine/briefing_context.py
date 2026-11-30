"""Print a compact, factual summary of the engine's data for the AI briefing writers.
Usage: python3 engine/briefing_context.py   (reads docs/data/*.json; no network)"""
import json, datetime as dt
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "docs" / "data"


def j(name):
    try:
        return json.loads((D / name).read_text())
    except Exception:
        return None


def age(iso):
    if not iso:
        return "unknown"
    h = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds() / 3600
    return f"{h:.1f} h ago"


def main():
    st = j("status.json") or {}
    print(f"# Engine data (status {age(st.get('generated_at'))}, mode {st.get('mode')})")
    for k, v in (st.get("steps") or {}).items():
        print(f"- step {k}: {'ok' if v.get('ok') else 'FAILED: ' + str(v.get('error'))} at {v.get('at')}")

    m = j("macro.json") or {}
    rg = m.get("regime") or {}
    print(f"\n## Macro (FRED, {age(m.get('generated_at'))})")
    if rg.get("name"):
        print(f"- Regime: {rg['name']} (growth {rg['growth']}, inflation {rg['inflation']}); inputs {rg.get('inputs')}")
    for s in m.get("series", []):
        print(f"- {s['name']}: {s['value']} {s['unit']} as of {s['date']} (1m chg {s.get('chg_1m')}, 1y chg {s.get('chg_1y')})")

    c = j("canslim.json") or {}
    mk = c.get("market") or {}
    print(f"\n## CAN SLIM screen ({age(c.get('generated_at'))}) - market (M): {mk.get('state')}, SPY {mk.get('spy_close')}, "
          f"above 50d {mk.get('spy_above_50d')}, above 200d {mk.get('spy_above_200d')}, distribution days (25) {mk.get('distribution_days_25')}")
    for i in c.get("items", [])[:15]:
        print(f"- {i['ticker']} ({i.get('name') or ''}; {i.get('industry') or ''}) tier {i['tier']} score {i['score']} RS {i['rs']} "
              f"{i['off_high']}% off high, EPS q/q {i.get('eps_q')}, EPS 3y {i.get('eps_3y')}, letters {i['L']}")

    sc = j("scorecard.json") or {}
    print(f"\n## Models (as of close {sc.get('as_of')}; live ledger since {sc.get('live_since')})")
    for mo in sc.get("models", []):
        lv = mo.get("live", {}).get("h20", {}); bt = (mo.get("backtest") or {}).get("h20", {})
        print(f"- {mo['name']}: status {mo['status']}; live signals {mo['live_signals']}; live 20d {lv}; backtest 20d {bt}")
        print(f"  today: {[t['ticker'] for t in mo.get('today', [])]}; new today: {mo.get('new_today')}")
    print(f"- On 2+ model lists: {[(x['ticker'], x['models']) for x in sc.get('confluence', [])]}")
    print(f"- Sector map: {[(s['etf'], s['name'], s['quadrant']) for s in sc.get('sectors', [])]}")
    print("- Recent ledger signals (since entry, vs S&P):")
    for r in sc.get("recent", [])[:20]:
        print(f"  {r['date']} {r['model']} {r['ticker']} in at {r['entry']}: {r.get('since')}% ({r.get('ex_since')}% vs SPY)")

    e = j("earnings.json") or {}
    print(f"\n## Earnings (Finnhub, {age(e.get('generated_at'))})")
    for r in e.get("upcoming", [])[:25]:
        print(f"- {r['date']} {r['hour'] or 'time TBA'} {r['ticker']}{' (on research list)' if r.get('on_list') else ''}: EPS est {r.get('eps_est')}, rev est {r.get('rev_est')}")
    for r in e.get("recent", [])[:12]:
        print(f"- reported {r['date']} {r['ticker']}: EPS {r.get('eps_act')} vs {r.get('eps_est')} ({r.get('surprise')}% surprise)")

    ins = j("insiders.json") or {}
    print(f"\n## Insider open-market buys, last 90 days ({age(ins.get('generated_at'))})")
    for r in ins.get("items", [])[:10]:
        print(f"- {r['ticker']}: {r['buyers']} insiders, ${r['value']:,} total, latest {r['latest']}{' (cluster)' if r['cluster'] else ''}")

    b = j("breadth.json") or {}
    if b:
        print(f"\n## Breadth ({b.get('as_of')}, {b.get('universe')} stocks): {b['advancing_pct']}% advancing, {b['above50_pct']}% above 50-day "
              f"({b['above50_5d_ago']} five days ago), {b['above200_pct']}% above 200-day, {b['new_highs']} new highs vs {b['new_lows']} new lows")

    sj = j("scores.json") or {}
    print(f"\n## Opportunity scores (bands {sj.get('counts')})")
    for r in sj.get("top", [])[:12]:
        print(f"- {r['ticker']} {r['score']} ({r['band']}): {r['why']}; key risk: {r['risk']}; factors {r['factors']}")

    inst = j("institutional.json") or {}
    print("\n## Institutional positioning (delayed disclosures)")
    for c in inst.get("cot", []):
        print(f"- CFTC {c['name']} as of {c['as_of']}: speculators net {c['net_pct_oi']}% of OI, {c['pctile_3y']}th pct of 3y {c['extreme']}")
    for r in inst.get("stocks", [])[:12]:
        print(f"- {r['ticker']}: short {r.get('short_pct_float')}% of float (1m chg {r.get('short_change_pct')}%), 13F top holders adding {r.get('holders_adding')} / trimming {r.get('holders_trimming')}")

    ev = j("events.json") or {}
    print("\n## Event studies (S&P 500 median % move after the event, from the close before; n = cases)")
    for e in ev.get("events", []):
        spy = next((a for a in e["assets"] if a["ticker"] == "SPY"), {})
        print(f"- {e['name']} (n={e['count']}, last {e['recent'][0] if e['recent'] else '-'}): " +
              ", ".join(f"{h}d {spy.get(f'h{h}', {}).get('median')}% ({spy.get(f'h{h}', {}).get('pos')}% up)" for h in ev.get("horizons", []))
              + f"; best sectors 30d vs SPY: {[(s['name'], s['median']) for s in e.get('sectors_30d_vs_spy', [])[:2]]}")

    print(f"\n## Market direction detail: {mk.get('note') or 'no rally attempt / follow-through note'}")
    bs = j("bases.json") or {}
    print("\n## Bases and pivots (O'Neil buy points)")
    for x in bs.get("bases", [])[:12]:
        print(f"- {x['ticker']}: {x['weeks']}-week {x['type']}, depth {x['depth_pct']}%, pivot {x['pivot']} ({x['pct_to_pivot']:+}% away), {x['status']}{', BREAKOUT TODAY' if x['breakout_today'] else ''}")
    ind = j("industries.json") or {}
    print("\n## Industry groups (top 10 by median RS)")
    for g in ind.get("groups", [])[:10]:
        print(f"- #{g['rank']} {g['name']}: RS {g['rs_median']}, 1m {g['ret_1m']}%, rank change 4w {g.get('rank_change_4w')}, new highs {g['new_highs']}, leaders {[x['ticker'] for x in g['leaders']]}")
    nw = j("news.json") or {}
    print("\n## News, filings and analyst trends for research names")
    for r in nw.get("items", []):
        if r["headlines"] or r["filings"]:
            print(f"- {r['ticker']}: " + " | ".join(h["headline"] for h in r["headlines"][:2])
                  + ("; filings: " + ", ".join(f"{f['form']} {f['date']} {'/'.join(f['labels'])}" for f in r["filings"]) if r["filings"] else "")
                  + (f"; analysts {r['analysts']['buy']}B/{r['analysts']['hold']}H/{r['analysts']['sell']}S net {r['analysts']['net_change']:+d}" if r.get("analysts") else ""))

    al = j("alerts.json") or {}
    print("\n## Recent alerts")
    for a in al.get("items", [])[:12]:
        print(f"- {a['ts'][:16]} {a['priority']} {a['kind']}: {a['title']}")

    idx = j("briefings/index.json") or {}
    print("\n## Previous briefings (avoid repeating)")
    for b in (idx.get("history") or [])[:8]:
        print(f"- {b['date']} {b['type']}: {b.get('headline')}")


if __name__ == "__main__":
    main()
