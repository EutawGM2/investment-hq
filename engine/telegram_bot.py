"""Answer Telegram commands from Chris's chat (polled every ~15 minutes by GitHub Actions; replies come from the
latest published data). Only the configured chat is answered."""
import requests
from common import read_json
from notify import Telegram, esc

HELP = ("<b>Investment HQ commands</b>\n/top — top 10 opportunity scores\n/score NVDA — one stock's score, factors, base and group\n"
        "/market — market direction, breadth, regime\n/setups — bases in or near their buy zone\n/brief — latest briefing\n"
        "/alerts — last 5 alerts\nReplies can take up to ~15 minutes.")
FN = ["Fund", "Tech", "Catal", "RS", "Mkt", "R/R"]


def top():
    sj = read_json("scores.json", {}) or {}
    rows = [f"{i + 1}. <b>{esc(r['ticker'])}</b> {r['score']:.0f} — {esc(r['band'].lower())}" for i, r in enumerate(sj.get("top", [])[:10])]
    return "<b>Top opportunity scores</b>\n" + "\n".join(rows) + f"\nMarket factor: {esc(sj.get('market', '?'))}"


def score(t):
    t = t.upper().replace(".", "-")
    sj = read_json("scores.json", {}) or {}
    if t not in sj.get("all", {}):
        return f"{esc(t)} isn't in the S&amp;P 500 + Nasdaq-100 universe the engine scores."
    s = sj["all"][t]
    f = sj.get("factors_all", {}).get(t, [])
    out = [f"<b>{esc(t)}: {s:.0f}/100</b>", " · ".join(f"{n} {v}" for n, v in zip(FN, f))]
    r = next((x for x in sj.get("top", []) if x["ticker"] == t), None)
    if r:
        out += [f"{esc(r['band'])}. {esc(r['why'])}.", f"Key risk: {esc(r['risk'])}."]
    c = next((x for x in (read_json("canslim.json", {}) or {}).get("items", []) if x["ticker"] == t), None)
    if c:
        out.append(f"CAN SLIM tier {c['tier']} (score {c['score']}, RS {c['rs']}); fails {', '.join(k for k, v in c['L'].items() if v == 'f') or 'none'}")
    b = next((x for x in (read_json("bases.json", {}) or {}).get("bases", []) if x["ticker"] == t), None)
    if b:
        out.append(f"Base: {b['weeks']}-week {esc(b['type'])}, pivot {b['pivot']:.2f} ({b['pct_to_pivot']:+.1f}% away), {esc(b['status'])}")
    ind = read_json("industries.json", {}) or {}
    g = ind.get("stock_group", {}).get(t)
    gr = next((x for x in ind.get("groups", []) if x["name"] == g), None)
    if gr:
        out.append(f"Group: {esc(g)}, rank {gr['rank']} of {gr['of']}")
    return "\n".join(out)


def market():
    mk = (read_json("canslim.json", {}) or {}).get("market", {})
    b = read_json("breadth.json", {}) or {}
    rg = (read_json("macro.json", {}) or {}).get("regime", {}) or {}
    out = [f"<b>Market: {esc(mk.get('state', '?'))}</b>"]
    if mk.get("note"):
        out.append(esc(mk["note"]))
    out.append(f"SPY {mk.get('spy_close')} · {mk.get('distribution_days_25')} distribution days in 25 sessions")
    if b:
        out.append(f"Breadth: {b['advancing_pct']}% advancing, {b['above50_pct']}% above 50-day, {b['new_highs']} new highs / {b['new_lows']} lows ({b['as_of']})")
    if rg.get("name"):
        out.append(f"Regime: {esc(rg['name'])} (growth {rg['growth']}, inflation {rg['inflation']})")
    return "\n".join(out)


def setups():
    bs = [b for b in (read_json("bases.json", {}) or {}).get("bases", []) if b["status"] in ("in buy zone", "near pivot")][:10]
    if not bs:
        return "No bases in or near a buy zone right now."
    return "<b>Setups near their buy point</b>\n" + "\n".join(
        f"<b>{esc(b['ticker'])}</b> {esc(b['type'])}, pivot {b['pivot']:.2f} ({b['pct_to_pivot']:+.1f}%), {esc(b['status'])}" for b in bs)


def brief():
    idx = read_json("briefings/index.json", {}) or {}
    if not idx.get("latest"):
        return "No briefing published yet."
    b = max(idx["latest"].values(), key=lambda x: x.get("generated_at", ""))
    return f"<b>{esc(b['title'])}</b>\n{esc(b['headline'])}\n" + "\n".join(f"• {esc(x)}" for x in b.get("bullets", [])[:5])


def alerts():
    items = (read_json("alerts.json", {}) or {}).get("items", [])[:5]
    return "<b>Latest alerts</b>\n" + ("\n".join(f"• {esc(a['title'])} ({a['ts'][:10]})" for a in items) or "None yet.")


def respond(text):
    parts = text.strip().split()
    if not parts:
        return None
    c = parts[0].lower().split("@")[0]
    if c in ("/start", "/help", "help"):
        return HELP
    if c == "/top": return top()
    if c == "/score": return score(parts[1]) if len(parts) > 1 else "Usage: /score NVDA"
    if c == "/market": return market()
    if c == "/setups": return setups()
    if c == "/brief": return brief()
    if c == "/alerts": return alerts()
    if c.startswith("/"): return "Unknown command.\n" + HELP
    return None


def main():
    tg = Telegram()
    if not tg.ok:
        print("Telegram not configured"); return
    base = f"https://api.telegram.org/bot{tg.token}"
    ups = requests.get(f"{base}/getUpdates", params={"timeout": 0}, timeout=20).json().get("result", [])
    handled = 0
    for u in ups:
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != tg.chat:
            continue
        reply = respond(m.get("text") or "")
        if reply:
            tg.send(reply); handled += 1
    if ups:
        requests.get(f"{base}/getUpdates", params={"offset": ups[-1]["update_id"] + 1, "timeout": 0}, timeout=20)
    print(f"handled {handled} command(s)")


if __name__ == "__main__":
    main()
