"""One-time Telegram setup: finds the chat(s) that messaged the bot and replies with the chat ID to store as a secret.
If TELEGRAM_CHAT_ID is already set, sends a test message instead."""
import os, requests
from notify import Telegram


def main():
    tg = Telegram()
    if not tg.token:
        raise SystemExit("Add the TELEGRAM_BOT_TOKEN secret first (from @BotFather).")
    if tg.chat:
        ok = tg.send("✅ <b>Investment HQ is connected.</b>\nHigh-priority alerts arrive here right away; "
                     "an evening digest bundles the rest, and AI briefings are forwarded as they publish.")
        print("test message sent" if ok else "test message FAILED (check the chat ID)")
        return
    r = requests.get(f"https://api.telegram.org/bot{tg.token}/getUpdates", timeout=20).json()
    chats = {}
    for u in r.get("result", []):
        m = u.get("message") or u.get("edited_message") or {}
        c = m.get("chat") or {}
        if c.get("type") == "private":
            chats[c["id"]] = c
    if not chats:
        raise SystemExit("No messages found. Open your bot in Telegram, tap Start, send 'hi', then run this again within 24 hours.")
    for cid in chats:
        requests.post(f"https://api.telegram.org/bot{tg.token}/sendMessage", timeout=20,
                      data={"chat_id": cid, "text": f"Your chat ID is {cid}\n\nAdd it in GitHub as the repository secret "
                                                    f"TELEGRAM_CHAT_ID, then run the telegram-setup workflow once more."})
    print(f"sent the chat ID to {len(chats)} chat(s) in Telegram (not printed here because this log is public)")


if __name__ == "__main__":
    main()
