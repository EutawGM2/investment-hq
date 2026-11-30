"""Run the Investment HQ engine. Usage: python engine/run_all.py [evening|morning]"""
import sys, traceback, time
from common import write_json, read_json, now_iso
import macro, canslim, models, earnings, insiders, scoring, alerts, breadth, events, institutional, bases, industries, news

STEPS = {"evening": [("macro", macro.run), ("canslim", canslim.run), ("earnings", earnings.run), ("insiders", insiders.run),
                     ("industries", industries.run), ("scores", scoring.run), ("models", models.run), ("bases", bases.run),
                     ("breadth", breadth.run), ("institutional", institutional.run), ("news", news.run), ("events", events.run)],
         "morning": [("macro", macro.run), ("earnings", earnings.run)]}


def main():
    mode = (sys.argv[1] if len(sys.argv) > 1 else "evening").strip() or "evening"
    status = read_json("status.json", {}) or {}
    status.setdefault("steps", {})
    failed = 0
    for name, fn in STEPS.get(mode, STEPS["evening"]):
        t0 = time.time()
        print(f"\n=== {name} ===")
        try:
            fn()
            status["steps"][name] = {"ok": True, "at": now_iso(), "seconds": round(time.time() - t0)}
        except Exception as e:
            failed += 1
            traceback.print_exc()
            prev = status["steps"].get(name, {})
            status["steps"][name] = {"ok": False, "at": now_iso(), "error": str(e)[:300], "last_ok": prev.get("at") if prev.get("ok") else prev.get("last_ok")}
    status["mode"] = mode
    status["generated_at"] = now_iso()
    write_json("status.json", status)
    try:  # alerts last, so they can see every step's output (and any failures)
        alerts.run(mode)
    except Exception:
        traceback.print_exc()
    print(f"\nfinished {mode}: {failed} step(s) failed")


if __name__ == "__main__":
    main()
