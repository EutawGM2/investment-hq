"""Validate a briefing JSON and publish it for the dashboard.
Usage: python3 engine/publish_briefing.py path/to/briefing.json"""
import json, sys, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "data" / "briefings"
TYPES = {"premarket", "close", "weekly", "outlook", "monthly"}


def fail(msg):
    sys.exit("INVALID BRIEFING: " + msg)


def main():
    b = json.loads(Path(sys.argv[1]).read_text())
    if b.get("type") not in TYPES: fail(f"type must be one of {sorted(TYPES)}")
    for k in ("title", "date", "headline"):
        if not isinstance(b.get(k), str) or not b[k].strip(): fail(f"missing {k}")
    dt.date.fromisoformat(b["date"])
    if not isinstance(b.get("bullets"), list) or not b["bullets"]: fail("bullets must be a non-empty list")
    for s in b.get("sections", []):
        if not s.get("title") or not isinstance(s.get("bullets"), list): fail("each section needs title + bullets")
    for c in b.get("candidates", []):
        for k in ("ticker", "why", "case_for", "case_against"):
            if not c.get(k): fail(f"candidate missing {k}")
    for s in b.get("sources", []):
        if not str(s.get("url", "")).startswith("http"): fail("source urls must be http(s)")
    b["generated_at"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{b['date']}-{b['type']}.json").write_text(json.dumps(b, indent=1))
    ip = OUT / "index.json"
    idx = json.loads(ip.read_text()) if ip.exists() else {"latest": {}, "history": []}
    idx["latest"][b["type"]] = b
    idx["history"] = [h for h in idx["history"] if not (h["date"] == b["date"] and h["type"] == b["type"])]
    idx["history"].insert(0, {"date": b["date"], "type": b["type"], "title": b["title"], "headline": b["headline"],
                              "file": f"{b['date']}-{b['type']}.json"})
    idx["history"] = idx["history"][:60]
    idx["generated_at"] = b["generated_at"]
    ip.write_text(json.dumps(idx, indent=1))
    print("published", b["type"], b["date"])


if __name__ == "__main__":
    main()
