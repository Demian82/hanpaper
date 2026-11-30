"""Is a newer Hanpaper released? Asks GitHub for the latest release at most every few hours.
Nothing about the user or their papers is sent; any failure (offline, rate limit) just means no notice."""
import json
import re
import threading
import time
import urllib.request

import paths

REPO = "Mingjaam/hanpaper"
EVERY = 6 * 3600
_lock = threading.Lock()
_last = {"at": 0.0, "info": None}


def _ver(s):
    """'v1.2.0' -> (1, 2, 0); anything else -> None."""
    m = re.match(r"^\s*v?(\d+)\.(\d+)(?:\.(\d+))?\s*$", str(s or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def newer(latest, current=None):
    a, b = _ver(latest), _ver(current or paths.VERSION)
    return bool(a and b and a > b)


def _fetch():
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": f"Hanpaper/{paths.VERSION}"})
    with urllib.request.urlopen(req, timeout=8) as r:
        d = json.load(r)
    tag = d.get("tag_name") or ""
    if d.get("draft") or d.get("prerelease") or not _ver(tag):
        return None
    return {"latest": tag.lstrip("v"), "url": d.get("html_url") or f"https://github.com/{REPO}/releases/latest",
            "notes": (d.get("body") or "").strip()[:1500]}


def check():
    with _lock:
        if _last["info"] is None or time.time() - _last["at"] > EVERY:
            try:
                _last["info"] = _fetch() or {}
            except Exception:  # noqa: BLE001  offline, rate-limited, GitHub down: try again later
                _last["info"] = {}
            _last["at"] = time.time()
        info = dict(_last["info"])
    info["current"] = paths.VERSION
    info["newer"] = newer(info.get("latest"))
    return info
