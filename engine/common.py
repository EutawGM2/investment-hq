"""Shared helpers for the Investment HQ engine."""
import json, os, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data"
DATA.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "InvestmentHQ/1.0 (personal research dashboard)"}


def now_iso():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _clean(o):
    """Replace NaN/inf (invalid in JSON) with null, recursively."""
    import math
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if hasattr(o, "item"):  # numpy scalars
        try:
            return _clean(o.item())
        except Exception:
            return o
    return o


def write_json(name, obj):
    obj = _clean(obj)
    path = DATA / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":"), default=str, allow_nan=False))
    tmp.replace(path)
    print(f"wrote {path.name} ({path.stat().st_size:,} bytes)")


def read_json(name, default=None):
    try:
        return json.loads((DATA / name).read_text())
    except Exception:
        return default


def get(url, params=None, tries=3, timeout=30, headers=None):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers=headers or UA)
            if r.status_code == 429:
                time.sleep(5 * (i + 1)); continue
            r.raise_for_status()
            return r
        except Exception as e:  # noqa
            last = e
            time.sleep(2 * (i + 1))
    raise last


class Finnhub:
    """Tiny Finnhub client that stays under the free 60 calls/minute limit."""
    BASE = "https://finnhub.io/api/v1"

    def __init__(self):
        self.key = os.environ.get("FINNHUB_API_KEY", "").strip()
        self._last = 0.0

    @property
    def ok(self):
        return bool(self.key)

    def call(self, path, **params):
        wait = 1.1 - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()
        params["token"] = self.key
        r = requests.get(f"{self.BASE}/{path}", params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(20)
            return self.call(path, **{k: v for k, v in params.items() if k != "token"})
        if r.status_code in (401, 403):
            raise PermissionError(f"Finnhub {path}: {r.status_code} (not on free plan or bad key)")
        r.raise_for_status()
        return r.json()


def tv_exchange(raw):
    """Map an exchange name/code to the TradingView prefix."""
    s = (raw or "").upper()
    if "NASDAQ" in s or s in ("NMS", "NGM", "NCM", "NAS"):
        return "NASDAQ"
    if "NYSE ARCA" in s or "ARCA" in s or s in ("PCX", "ASE", "AMEX", "NYSE AMERICAN", "NYSEARCA"):
        return "AMEX"
    if "NYSE" in s or "NEW YORK STOCK EXCHANGE" in s or s in ("NYQ", "NYS"):
        return "NYSE"
    if "CBOE" in s or s == "BATS":
        return "CBOE"
    return ""
