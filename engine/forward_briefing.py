"""Send the newest AI briefing to Telegram (runs when a briefing is pushed to docs/data/briefings)."""
import json
from pathlib import Path
from notify import Telegram, esc

IDX = Path(__file__).resolve().parents[1] / "docs" / "data" / "briefings" / "index.json"


def main():
    tg = Telegram()
    if not tg.ok:
        print("Telegram not configured"); return
    idx = json.loads(IDX.read_text())
    b = max(idx.get("latest", {}).values(), key=lambda x: x.get("generated_at", ""))
    out = [f"\U0001F4F0 <b>{esc(b['title'])}</b>", esc(b["headline"]), ""]
    out += [f"• {esc(x)}" for x in b.get("bullets", [])[:5]]
    for c in b.get("candidates", [])[:5]:
        out += ["", f"<b>{esc(c['ticker'])}</b> — {esc(c['why'])}", f"For: {esc(c['case_for'])}", f"Against: {esc(c['case_against'])}"]
    out += ["", "Full briefing on the Investment HQ tablet. Research, not trade instructions."]
    text = "\n".join(out)
    while text:
        tg.send(text[:3900]); text = text[3900:]


if __name__ == "__main__":
    main()
