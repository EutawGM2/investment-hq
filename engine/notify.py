"""Alert delivery (blueprint section 06): Telegram for meaningful alerts, the dashboard for everything.

- Deduplication and cooldowns per alert key (same alert for the same ticker isn't re-sent inside its cooldown).
- High-priority alerts go out immediately, up to DAILY_CAP a day; quiet hours 10 PM-6:30 AM ET hold them for the morning.
- Everything else is bundled into the evening digest. Every alert is also written to docs/data/alerts.json for the tablet.
Secrets: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (if missing, alerts still reach the dashboard).
"""
import json, os, html, datetime as dt
from zoneinfo import ZoneInfo
import requests
from common import ROOT, read_json, write_json, now_iso

STATE = ROOT / "engine" / "cache" / "alerts_state.json"
ET = ZoneInfo("America/New_York")
DAILY_CAP = 6
FEED_MAX = 150


def et_now():
    return dt.datetime.now(ET)


def esc(s):
    return html.escape(str(s), quote=False)


class Telegram:
    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    @property
    def ok(self):
        return bool(self.token and self.chat)

    def send(self, text):
        if not self.ok:
            return False
        try:
            r = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage", timeout=20,
                              data={"chat_id": self.chat, "text": text[:4000], "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"})
            if not r.ok:
                print("telegram error", r.status_code, r.text[:200])
            return r.ok
        except Exception as e:
            print("telegram failed:", e)
            return False


class Notifier:
    def __init__(self):
        try:
            self.state = json.loads(STATE.read_text())
        except Exception:
            self.state = {}
        self.state.setdefault("sent", {})      # key -> ISO date last alerted
        self.state.setdefault("queue", [])     # held for quiet hours / cap / digest
        self.state.setdefault("last", {})      # previous values for change detection
        self.new = []
        self.tg = Telegram()

    # ---- create ----
    def add(self, key, kind, title, lines, ticker=None, priority="normal", cooldown=5):
        today = et_now().date()
        last = self.state["sent"].get(key)
        if last and (today - dt.date.fromisoformat(last)).days < cooldown:
            return False
        self.state["sent"][key] = today.isoformat()
        self.new.append({"id": f"{key}:{today.isoformat()}", "ts": now_iso(), "kind": kind, "ticker": ticker,
                         "priority": priority, "title": title, "lines": [str(x) for x in lines if x], "phone": False})
        return True

    # ---- deliver ----
    @staticmethod
    def fmt(a):
        return f"<b>{esc(a['title'])}</b>\n" + "\n".join(esc(x) for x in a["lines"])

    def finish(self, digest=None):
        """digest: None (immediate only), or a dict {title, header:[lines]} to send the bundled digest now."""
        now = et_now()
        quiet = now.hour >= 22 or (now.hour * 60 + now.minute) < 390
        day = now.date().isoformat()
        if self.state.get("cap_day") != day:
            self.state["cap_day"], self.state["cap_n"] = day, 0
        for a in self.new:
            if a["priority"] == "high" and not quiet and self.state["cap_n"] < DAILY_CAP:
                a["phone"] = self.tg.send("\U0001F6A8 " + self.fmt(a)) if self.tg.ok else False
                if a["phone"]:
                    self.state["cap_n"] += 1
                    continue
            self.state["queue"].append(a)
        if digest is not None and quiet:
            digest = None   # quiet hours: hold everything for the morning run's overnight digest
        if digest is not None and (self.state["queue"] or (digest.get("header") and self.state.get("digest_day") != day)):
            self.state["digest_day"] = day
            q = self.state["queue"]
            body = [f"<b>{esc(digest['title'])}</b>"] + [esc(x) for x in digest.get("header", [])]
            if q:
                body.append("")
                for a in q[:25]:
                    body.append(f"• <b>{esc(a['title'])}</b>" + (f" — {esc(a['lines'][0])}" if a["lines"] else ""))
                if len(q) > 25:
                    body.append(f"… and {len(q) - 25} more on the tablet")
            body.append("\nFull detail on the Investment HQ tablet. Research, not trade instructions.")
            sent = self.tg.send("\n".join(body)) if self.tg.ok else False
            if sent or not self.tg.ok:
                for a in q:
                    a["phone"] = a["phone"] or sent
                self.state["queue"] = []
        self.state["queue"] = self.state["queue"][-80:]
        # trim old cooldown keys
        cutoff = (now.date() - dt.timedelta(days=120)).isoformat()
        self.state["sent"] = {k: v for k, v in self.state["sent"].items() if v >= cutoff}
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(self.state))
        feed = read_json("alerts.json", {}) or {}
        items = self.new + [x for x in feed.get("items", []) if x["id"] not in {a["id"] for a in self.new}]
        write_json("alerts.json", {"generated_at": now_iso(), "telegram": self.tg.ok, "items": items[:FEED_MAX]})
        print(f"alerts: {len(self.new)} new, telegram={'on' if self.tg.ok else 'off'}, queued {len(self.state['queue'])}")
