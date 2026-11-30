"""Each Fire Stick (TV) can have its own settings.

Every stick sends a permanent ID (Android's device ID, so it survives an IP change) and its
Fire TV name. The first time a stick connects it gets its own entry under "tvs:" in
ramblebase.yaml, starting blank: just the clock and weather, until you set it up on the
settings page.

Per TV:   Watch row apps, which home screen rows show, screen edges, standby, idle minutes,
          quiet hours and colours (or "use the main colours").
Shared:   every connection (Plex, Frigate, Seerr, Homelab tiles...), so keys are typed once.

"Main" is what a computer's browser shows, and what older stick apps (without an ID) use.
"""
import json
import re
import time

import settings
from settings import CONFIG_PATH, load_config

# Rows on the home screen that can be switched off per TV.
ROWS = ("watch", "homelab", "plex_continue", "plex_recent", "plex_suggested", "jf_continue", "jf_recent",
        "jf_suggested", "livetv", "home",
        "requests", "cameras")
# On unless switched off (older files don't have them).
DEFAULT_ON = {"watch", "home"}
ROW_NAMES = {"watch": "Watch (your apps)", "home": "Home tiles",
             "homelab": "Homelab (tiles, quick view, UPS and homelab alerts)",
             "plex_continue": "Plex: Continue Watching", "plex_recent": "Plex: Recently Added",
             "plex_suggested": "Plex: Suggested", "jf_suggested": "Jellyfin: Suggested",
             "jf_continue": "Jellyfin: Continue Watching", "jf_recent": "Jellyfin: Recently Added",
             "livetv": "Live TV", "requests": "Requests tile (Seerr)",
             "cameras": "Cameras (standby view and person pop-ups)"}
# Older files had one "plex" / "jellyfin" switch for both rows.
OLD_ROWS = {"plex": ("plex_continue", "plex_recent"), "jellyfin": ("jf_continue", "jf_recent")}
# The groups on the home screen, top to bottom by default. Each TV (and main) can reorder them.
SECTIONS = {"watch": "Watch (your apps)", "homelab": "Homelab quick view",
            "plex_continue": "Continue Watching · Plex", "jf_continue": "Continue Watching · Jellyfin",
            "livetv": "Live TV", "plex_recent": "Recently Added · Plex", "jf_recent": "Recently Added · Jellyfin",
            "plex_suggested": "Suggested · Plex (with trailers)", "jf_suggested": "Suggested · Jellyfin (with trailers)",
            "home": "Home tiles (Requests, Cameras, Homelab, Fire TV settings)"}


# Which on/off switch each group in the order list uses (Requests and Cameras are switches of their own).
SECTION_ROW = {"watch": "watch", "homelab": "homelab", "plex_continue": "plex_continue", "jf_continue": "jf_continue",
               "livetv": "livetv", "plex_recent": "plex_recent", "jf_recent": "jf_recent", "home": "home",
               "plex_suggested": "plex_suggested", "jf_suggested": "jf_suggested"}
EXTRA_ROWS = ("requests", "cameras")


def hidden_sections(eff: dict) -> list:
    return [k for k in SECTIONS if not eff["rows"].get(SECTION_ROW[k], True)]


def clean_order(v) -> list:
    """The saved order, minus anything unknown, plus anything new."""
    out = [k for k in (v if isinstance(v, list) else []) if k in SECTIONS]
    out = list(dict.fromkeys(out))
    # A group added in a newer version goes in just after the one it follows in the default order.
    keys = list(SECTIONS)
    for i, k in enumerate(keys):
        if k not in out:
            prev = next((p for p in reversed(keys[:i]) if p in out), None)
            out.insert(out.index(prev) + 1 if prev else 0, k)
    return out


# Which home screen rows each TV feature belongs to (on if any of them is on).
FEATURE_ROW = {"hub": ("homelab",), "ups": ("homelab",), "plex": ("plex_continue", "plex_recent", "plex_suggested"),
               "jellyfin": ("jf_continue", "jf_recent", "jf_suggested"), "livetv": ("livetv",), "requests": ("requests",),
               "cameras": ("cameras",)}

# What the server knows about each stick: name, address, when it was last seen, installed apps.
REGISTRY_PATH = CONFIG_PATH.parent / "sticks.json"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
HHMM = re.compile(r"^\d{2}:\d{2}$")
COLOR = re.compile(r"^#[0-9a-f]{6}$")


def clean_id(v) -> str:
    v = str(v or "").strip()
    return v if ID_RE.match(v) else ""


# ---------- the sticks file ----------

def registry() -> dict:
    try:
        data = json.loads(REGISTRY_PATH.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_registry(data: dict):
    try:
        tmp = REGISTRY_PATH.with_name("." + REGISTRY_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=1))
        tmp.replace(REGISTRY_PATH)
    except OSError:
        pass


def seen(stick: str, device_name: str, ip: str):
    """A stick asked for its settings: note its name, address and the time."""
    data = registry()
    r = data.setdefault(stick, {})
    r.update({"seen": int(time.time()), "ip": ip})
    if device_name:
        r["device_name"] = device_name[:60]
    save_registry(data)


# ---------- reading ----------

def entries(c: dict) -> dict:
    t = c.get("tvs")
    return {str(k): v for k, v in t.items() if isinstance(v, dict)} if isinstance(t, dict) else {}


def blank(name: str, idle: int = 10) -> dict:
    """A new stick: clock and weather only, nothing else switched on yet."""
    return {"name": name, "rows": {r: r == "watch" for r in ROWS}, "apps": [], "screen_edges": 0,
            "standby": True, "idle_minutes": idle,
            "quiet_hours": {"enabled": True, "start": "23:00", "end": "06:00"}}


def ensure(stick: str, device_name: str):
    """First time we hear from this stick: give it its own (blank) entry in ramblebase.yaml."""
    c = load_config()
    if stick in entries(c):
        return
    # Standby delay starts at the one set in Frigate's settings (Homelab apps), if any.
    settings.save_tv(stick, blank(device_name or ("Fire TV " + stick[-4:]), int(c.get("idle_minutes", 10) or 10)))


def _hhmm(v, default: str) -> str:
    # An unquoted 23:00 in the file is read by YAML as the number 1380 (minutes): turn it back.
    if isinstance(v, int):
        return f"{v // 60 % 24:02d}:{v % 60:02d}"
    v = str(v or "")
    return v if HHMM.match(v) else default


def _quiet(q, fallback: dict) -> dict:
    q = q if isinstance(q, dict) else fallback
    return {"enabled": q.get("enabled", True) is not False,
            "start": _hhmm(q.get("start"), "23:00"), "end": _hhmm(q.get("end"), "06:00")}


def effective(c: dict, stick: str = "") -> dict:
    """The settings one TV actually uses. No stick (or an unknown one) = the main settings."""
    main_quiet = _quiet(c.get("quiet_hours"), {})
    tv = entries(c).get(stick) if stick else None
    if tv is None:
        return {"id": "", "name": "Computer / main", "apps": [a for a in c.get("apps") or [] if isinstance(a, dict)],
                "rows": _rows(c.get("home_rows"), True), "order": clean_order(c.get("home_order")),
                "screen_edges": c.get("screen_edges", 0), "standby": True,
                "preview_volume": _vol(c.get("preview_volume")),
                "idle_minutes": c.get("idle_minutes", 10), "quiet_hours": main_quiet,
                "theme": settings.theme(c), "theme_custom": True}
    rows = tv.get("rows")
    t = tv.get("theme") if isinstance(tv.get("theme"), dict) else None
    custom = bool(t and COLOR.match(str(t.get("accent", ""))) and COLOR.match(str(t.get("background", ""))))
    return {"id": stick, "name": str(tv.get("name") or "Fire TV"),
            "apps": [a for a in tv.get("apps") or [] if isinstance(a, dict)],
            "rows": _rows(rows, False), "order": clean_order(tv.get("order")),
            "screen_edges": tv.get("screen_edges", 0), "standby": tv.get("standby", True) is not False,
            "preview_volume": _vol(tv.get("preview_volume")),
            "idle_minutes": tv.get("idle_minutes", 10), "quiet_hours": _quiet(tv.get("quiet_hours"), main_quiet),
            "theme": {"accent": t["accent"], "background": t["background"]} if custom else settings.theme(c),
            "theme_custom": custom}


def _vol(v) -> int:
    """Trailer preview volume, 0 (muted) to 100."""
    try:
        return max(0, min(100, int(v)))
    except (TypeError, ValueError):
        return 0


def _rows(saved, missing_on: bool) -> dict:
    """Every switch, from what's saved. A switch that isn't saved: main = on; a TV = off (it started blank),
    except Watch and Home tiles, which older TVs didn't have."""
    rows = dict(saved) if isinstance(saved, dict) else {}
    for old, new in OLD_ROWS.items():
        if old in rows:
            for n in new:
                rows.setdefault(n, rows[old])
    return {r: rows[r] is True if r in rows else (missing_on or r in DEFAULT_ON) for r in ROWS}


def features(on: dict, eff: dict) -> dict:
    """A feature shows on this TV only if it's set up (shared) AND its row is on for this TV.
    Plex and Jellyfin also say which of their two rows to show."""
    rows = eff["rows"]
    out = {k: bool(v) and any(rows.get(r, True) for r in FEATURE_ROW[k]) if k in FEATURE_ROW else bool(v)
           for k, v in on.items()}
    for k in ("plex_continue", "plex_recent", "plex_suggested"):
        out[k] = bool(on.get("plex")) and rows.get(k, True)
    for k in ("jf_continue", "jf_recent", "jf_suggested"):
        out[k] = bool(on.get("jellyfin")) and rows.get(k, True)
    return out


def listing(c: dict) -> list:
    """Every TV for the picker on the settings page."""
    reg = registry()
    out = []
    for sid, tv in entries(c).items():
        r = reg.get(sid, {})
        out.append({"id": sid, "name": str(tv.get("name") or "Fire TV"), "device_name": r.get("device_name", ""),
                    "ip": r.get("ip", ""), "seen": r.get("seen", 0)})
    return sorted(out, key=lambda t: t["name"].lower())
