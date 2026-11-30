"""RambleBase server: serves the Fire TV dashboard and talks to the homelab for it."""
import asyncio
import base64
import binascii
import collections
import os
import random
import re
import shutil
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import hmac
import json

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

import app_links
import hub
import hub_apps
import hub_catalog
import settings
import tvs
from settings import (CONFIG_PATH, features, jellyfin_url, load_config, plex_url, secret, switched_on,
                      tunarr_url)

hub.register(hub_apps.APPS, hub_apps.DETAILS)

APK_PATH = Path(os.environ.get("RAMBLEBASE_APK", "/apk/ramblebase.apk"))
SETUP_PIN = os.environ.get("SETUP_PIN", "").strip()
STATIC = Path(__file__).parent / "static"
BG_DIR = Path(os.environ.get("RAMBLEBASE_BACKGROUNDS", "/backgrounds"))
BG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
TMDB_IMG = "https://image.tmdb.org/t/p/w300"

app = FastAPI(title="RambleBase")
_cache: dict = {}


@app.middleware("http")
async def no_stale_dashboard(request: Request, call_next):
    # Make the Fire Stick pick up dashboard edits on the next reload.
    resp = await call_next(request)
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


async def cached(key: str, ttl: float, fn, fail_ttl: float = 30):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < hit[2]:
        return hit[1]
    value = await fn()
    # A failed lookup (None) is only remembered briefly so it gets retried soon.
    _cache[key] = (time.time(), value, ttl if value is not None else fail_ttl)
    return value


# ---------- config for the TV ----------

@app.get("/api/config")
async def api_config(request: Request, stick: str = "", name: str = "", preview: int = 0):
    # A stick sends its ID (and Fire TV name) so it gets its own settings. See tvs.py.
    # preview=1: a computer's browser showing what that TV looks like (the TV isn't registered or touched).
    sid = tvs.clean_id(stick)
    if sid and preview:
        sid = sid if sid in tvs.entries(load_config()) else ""
    elif sid:
        tvs.seen(sid, name.strip(), request.client.host if request.client else "")
        try:
            await asyncio.to_thread(tvs.ensure, sid, name.strip()[:60])
        except OSError:
            pass
    c = load_config()
    fr = c.get("frigate") or {}
    tv = tvs.effective(c, sid)
    on = tvs.features({**features(c), "hub": bool(hub.tiles(c))}, tv)
    return {
        "tv": {"id": tv["id"], "name": tv["name"]},
        "features": on,
        "theme": tv["theme"],
        "location": c.get("location", {}).get("name", ""),
        # 0 = this TV never goes to standby by itself.
        "idle_minutes": tv["idle_minutes"] if tv["standby"] else 0,
        "standby": tv["standby"],
        "screen_edges": tv["screen_edges"],
        "preview_volume": tv["preview_volume"],     # Suggested row's trailer preview, 0 = muted
        "order": tv["order"],
        "hidden_sections": tvs.hidden_sections(tv),   # groups switched off for this TV
        "quiet_hours": tv["quiet_hours"],
        "drift_seconds": c.get("drift_seconds", 120),
        "frigate_url": fr.get("url", "").rstrip("/"),
        "standby_stream": fr.get("standby_stream", "birdseye"),
        "cameras": fr.get("cameras") or (await _frigate_cameras(fr) if on["cameras"] else []),
        # Each app tile also gets its website, for when the page is opened on a computer.
        "apps": [_app_tile(a, c) for a in tv["apps"]],
        "seerr_enabled": on["requests"],
    }


def _app_tile(a: dict, c: dict) -> dict:
    """One Watch row tile: its website and its picture for a computer's browser."""
    pkg = str(a.get("package") or "")
    from_stick = PKG_RE.match(pkg) is not None and (ICON_DIR / f"app-{pkg}.png").exists()
    logo = app_links.logo_for(a)
    name = app_links.RENAMED.get((pkg, str(a.get("name") or "")), a.get("name"))
    return {**a, "name": name, "web": app_links.web_for(a, plex_url(c), settings.jellyfin_url(c)),
            # The app's own Fire TV banner (sent by a stick) beats a logo from dashboard-icons.
            "icon": f"/api/appicon/{pkg}.png" if from_stick else (f"/api/icon/{logo}.png" if logo else ""),
            "icon_kind": "banner" if from_stick else "logo",
            "icon_from_stick": from_stick}


async def _frigate_cameras(fr: dict) -> list:
    """No cameras listed in Frigate's settings = every camera Frigate has (asked once every 10 minutes)."""
    url = str(fr.get("url") or "").rstrip("/")

    async def run():
        async with httpx.AsyncClient(timeout=5) as cl:
            r = await cl.get(f"{url}/api/config")
            r.raise_for_status()
            return sorted((r.json().get("cameras") or {}).keys())
    try:
        return await cached("frigate-cams", 600, run) or []
    except Exception:
        return []


# ---------- server up/down ----------

async def _probe(host: str, port: int) -> bool:
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=1.5)
        w.close()
        return True
    except Exception:
        return False


@app.get("/api/status")
async def api_status():
    # The old "Server status" chips were replaced by Homelab tiles (they also raise the down alerts).
    return []


# ---------- weather (Open-Meteo, no key needed) ----------

WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
       51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
       61: "Rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
       71: "Snow", 73: "Snow", 75: "Heavy snow", 77: "Snow", 80: "Showers", 81: "Showers",
       82: "Heavy showers", 85: "Snow showers", 86: "Snow showers", 95: "Storms", 96: "Storms", 99: "Storms"}


def _weather_kind(code: int) -> str:
    """Open-Meteo weather code -> one of the TV's icons."""
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "partly"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    return "cloudy"


@app.get("/api/weather")
async def api_weather():
    async def run():
        c = load_config()
        if not features(c)["weather"]:
            return None
        loc = c.get("location") or {}
        url = ("https://api.open-meteo.com/v1/forecast"
               f"?latitude={loc.get('lat')}&longitude={loc.get('lon')}"
               "&current=temperature_2m,weather_code,is_day"
               "&daily=temperature_2m_max,temperature_2m_min"
               "&temperature_unit=fahrenheit&timezone=auto&forecast_days=1")
        try:
            async with httpx.AsyncClient(timeout=8) as c:
                d = (await c.get(url)).json()
            code = d["current"]["weather_code"]
            return {
                "temp": round(d["current"]["temperature_2m"]),
                "text": WMO.get(code, ""),
                "kind": _weather_kind(code),            # which animated icon the TV draws
                "day": bool(d["current"].get("is_day", 1)),
                "high": round(d["daily"]["temperature_2m_max"][0]),
                "low": round(d["daily"]["temperature_2m_min"][0]),
            }
        except Exception:
            return None
    return await cached("weather", 600, run)


# ---------- UPS via NUT ----------

async def _nut(host: str, port: int, name: str) -> dict | None:
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=2)

        async def ask(cmd: str, multi: bool = False) -> list[str]:
            w.write((cmd + "\n").encode())
            await w.drain()
            lines = []
            while True:
                line = (await asyncio.wait_for(r.readline(), timeout=2)).decode().strip()
                if not line:
                    break
                lines.append(line)
                if not multi or line.startswith("END") or line.startswith("ERR"):
                    break
            return lines

        if not name:
            for line in await ask("LIST UPS", multi=True):
                if line.startswith("UPS "):
                    name = line.split()[1]
                    break
        out = {"name": name}
        for var in ("battery.charge", "ups.load", "ups.status", "battery.runtime"):
            lines = await ask(f"GET VAR {name} {var}")
            if lines and lines[0].startswith("VAR"):
                out[var] = lines[0].split('"')[1]
        w.write(b"LOGOUT\n")
        w.close()
        if "battery.charge" not in out:
            return None
        status = out.get("ups.status", "")
        return {
            "charge": int(float(out["battery.charge"])),
            "load": int(float(out["ups.load"])) if "ups.load" in out else None,
            "on_battery": "OB" in status.split(),
            "low": "LB" in status.split(),
            "runtime_min": int(float(out["battery.runtime"]) // 60) if "battery.runtime" in out else None,
        }
    except Exception:
        return None


async def _nut_tile(item: dict, sec: dict | None = None) -> dict:
    """The UPS (NUT) Homelab tile."""
    host, port = hub._host_port(item["url"])
    u = await _nut(host, port or 3493, str(item.get("ups_name") or ""))
    if not u:
        return {"status": "bad", "big": "Can't reach NUT", "lines": [f"Nothing answered at {host}:{port}"]}
    stats = [{"label": "Charge", "value": f"{u['charge']}%"}]
    if u["runtime_min"] is not None:
        stats.append({"label": "Time left", "value": f"{u['runtime_min']} min"})
    if u["load"] is not None:
        stats.append({"label": "Load", "value": f"{u['load']}%"})
    return {"status": "bad" if u["low"] else "warn" if u["on_battery"] else "good", "stats": stats,
            "lines": ["On battery" if u["on_battery"] else "On mains power"]}

hub.register({"nut": _nut_tile}, {})


@app.get("/api/ups")
async def api_ups():
    async def run():
        c = load_config()
        if not features(c)["ups"]:
            return None
        u = c.get("ups") or {}
        return await _nut(u["host"], int(u.get("port", 3493)), u.get("name", ""))
    return await cached("ups", 15, run)


# ---------- Seerr ----------

def _seerr_url() -> str:
    return str((load_config().get("seerr") or {}).get("url") or "").rstrip("/")


async def _seerr(method: str, path: str, **kw):
    if not features()["requests"]:
        raise HTTPException(503, "Requests are switched off or not set up (see the /setup page)")
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            resp = await c.request(method, _seerr_url() + path,
                                   headers={"X-Api-Key": secret("seerr")}, **kw)
    except Exception as e:
        raise HTTPException(502, f"Can't reach Seerr at {_seerr_url()}: {type(e).__name__}")
    if resp.status_code == 401 or resp.status_code == 403:
        raise HTTPException(502, "Seerr rejected the API key (check it on the /setup page)")
    if resp.status_code >= 400:
        raise HTTPException(502, f"Seerr error {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError:
        raise HTTPException(502, "Seerr sent back something that isn't JSON (wrong URL?)")


def _status_label(media_status) -> str:
    return {2: "Requested", 3: "Coming soon", 4: "Partly ready", 5: "Ready to watch"}.get(media_status, "")


@app.get("/api/seerr/search")
async def seerr_search(q: str):
    data = await _seerr("GET", f"/api/v1/search?query={quote(q, safe='')}&page=1")
    out = []
    for r in data.get("results", []):
        if r.get("mediaType") not in ("movie", "tv"):
            continue
        date = r.get("releaseDate") or r.get("firstAirDate") or ""
        info = r.get("mediaInfo") or {}
        out.append({
            "id": r["id"],
            "type": r["mediaType"],
            "title": r.get("title") or r.get("name") or "",
            "year": date[:4],
            "poster": TMDB_IMG + r["posterPath"] if r.get("posterPath") else None,
            "status": _status_label(info.get("status")),
        })
    return out[:18]


@app.post("/api/seerr/request")
async def seerr_request(req: Request):
    body = await req.json()
    media_type = body.get("type")
    if media_type not in ("movie", "tv"):
        raise HTTPException(400, "type must be movie or tv")
    payload = {"mediaType": media_type, "mediaId": int(body["id"])}
    if media_type == "tv":
        payload["seasons"] = "all"
    await _seerr("POST", "/api/v1/request", json=payload)
    _cache.pop("recent", None)
    return {"ok": True}


async def _title(media_type: str, tmdb_id: int):
    async def run():
        try:
            d = await _seerr("GET", f"/api/v1/{media_type}/{tmdb_id}")
            return {"title": d.get("title") or d.get("name") or "",
                    "poster": TMDB_IMG + d["posterPath"] if d.get("posterPath") else None}
        except Exception:
            return {"title": "", "poster": None}
    return await cached(f"title:{media_type}:{tmdb_id}", 86400, run)


@app.get("/api/seerr/recent")
async def seerr_recent():
    async def run():
        data = await _seerr("GET", "/api/v1/request?take=12&skip=0&sort=added")
        rows = data.get("results", [])
        metas = await asyncio.gather(*[
            _title(r["media"]["mediaType"], r["media"]["tmdbId"]) for r in rows])
        out = []
        for r, m in zip(rows, metas):
            label = _status_label(r["media"].get("status"))
            if r.get("status") == 1:
                label = "Waiting for approval"
            elif r.get("status") == 3:
                label = "Declined"
            out.append({**m, "status": label})
        return out
    return await cached("recent", 30, run)


# ---------- Live TV (Tunarr) ----------

def _tunarr_url() -> str:
    return tunarr_url()


_ATTR = re.compile(r'([\w-]+)="([^"]*)"')


def _parse_m3u(text: str) -> list[dict]:
    chans, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            attrs = dict(_ATTR.findall(line))
            name = line.rsplit(",", 1)[-1].strip() if "," in line else attrs.get("tvg-name", "")
            cur = {"id": attrs.get("tvg-id", ""), "number": attrs.get("tvg-chno", ""),
                   "name": name or attrs.get("tvg-name", ""), "logo": attrs.get("tvg-logo") or None}
        elif line and not line.startswith("#") and cur is not None:
            chans.append(cur)
            cur = None
    return chans


def _xmltv_time(s: str) -> float:
    s = s.strip()
    fmt = "%Y%m%d%H%M%S %z" if " " in s else "%Y%m%d%H%M%S"
    dt = datetime.strptime(s, fmt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _parse_xmltv(text: str) -> dict:
    """channel id -> list of (start, stop, title, subtitle), sorted."""
    guide: dict = {}
    root = ET.fromstring(text)
    for p in root.iter("programme"):
        try:
            start, stop = _xmltv_time(p.get("start", "")), _xmltv_time(p.get("stop", ""))
        except ValueError:
            continue
        title = (p.findtext("title") or "").strip()
        sub = (p.findtext("sub-title") or "").strip()
        guide.setdefault(p.get("channel", ""), []).append((start, stop, title, sub))
    for v in guide.values():
        v.sort()
    return guide


async def _tunarr_data():
    """(channels, guide) from Tunarr, cached for a minute. None if Tunarr is unreachable."""
    async def run():
        if not features()["livetv"]:
            return None
        base = _tunarr_url()
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                m3u = (await c.get(f"{base}/api/channels.m3u")).text
                xml = (await c.get(f"{base}/api/xmltv.xml")).text
        except Exception:
            return None
        chans = _parse_m3u(m3u)
        try:
            guide = _parse_xmltv(xml)
        except ET.ParseError:
            guide = {}
        chans.sort(key=lambda c: float(c["number"]) if c["number"].replace(".", "", 1).isdigit() else 9999)
        return chans, guide
    return await cached("tunarr", 60, run)


@app.get("/api/livetv")
async def api_livetv():
    data = await _tunarr_data()
    if data is None:
        return None
    chans, guide = data
    now = time.time()
    out = []
    for ch in chans:
        progs = guide.get(ch["id"], [])
        cur = next((p for p in progs if p[0] <= now < p[1]), None)
        nxt = next((p for p in progs if p[0] > now), None)
        out.append({
            "number": ch["number"], "name": ch["name"], "logo": ch["logo"],
            "now": {"title": cur[2], "sub": cur[3], "start": cur[0], "stop": cur[1]} if cur else None,
            "next": {"title": nxt[2], "start": nxt[0]} if nxt else None,
        })
    return out


@app.get("/api/livetv/guide")
async def api_livetv_guide(hours: float = 3):
    """Every channel's shows from the current half hour to `hours` ahead (for the guide grid)."""
    data = await _tunarr_data()
    if data is None:
        return None
    chans, guide = data
    now = time.time()
    start = now - (now % 1800)          # round down to the half hour
    end = start + max(1, min(hours, 12)) * 3600
    out = []
    for ch in chans:
        progs = [{"title": p[2], "sub": p[3], "start": p[0], "stop": p[1]}
                 for p in guide.get(ch["id"], []) if p[1] > start and p[0] < end]
        out.append({"number": ch["number"], "name": ch["name"], "logo": ch["logo"], "programs": progs})
    return {"start": start, "end": end, "now": now, "channels": out}


# The TV plays channels through this server so the browser never has to talk to Tunarr directly.
_tunarr_client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=False)


@app.get("/stream/{path:path}")
async def tunarr_stream(path: str, request: Request):
    if not features()["livetv"]:
        raise HTTPException(404, "Live TV is switched off")
    base = _tunarr_url()
    url = f"{base}/stream/{path}" + (f"?{request.url.query}" if request.url.query else "")
    try:
        resp = await _tunarr_client.send(_tunarr_client.build_request("GET", url), stream=True)
    except Exception:
        raise HTTPException(502, "Tunarr unreachable")
    if resp.is_redirect:
        loc = resp.headers.get("location", "")
        await resp.aclose()
        if loc.startswith(base):
            loc = loc[len(base):]
        return RedirectResponse(loc, status_code=302)
    ctype = resp.headers.get("content-type", "")
    if "mpegurl" in ctype.lower() or path.endswith(".m3u8"):
        body = (await resp.aread()).decode("utf-8", "replace").replace(base, "")
        await resp.aclose()
        return Response(body, status_code=resp.status_code,
                        media_type=ctype or "application/vnd.apple.mpegurl",
                        headers={"Cache-Control": "no-store"})

    async def body_iter():
        try:
            async for chunk in resp.aiter_raw():
                yield chunk
        finally:
            await resp.aclose()
    return StreamingResponse(body_iter(), status_code=resp.status_code,
                             media_type=ctype or "video/mp2t", headers={"Cache-Control": "no-store"})


# ---------- Person alerts (Frigate -> TV pop-ups) ----------
#
# Optional settings in ramblebase.yaml (these are the defaults):
#   alerts:
#     enabled: true
#     labels: [person]
#     cameras: []            # empty = every camera
#     cooldown_seconds: 120  # one pop-up per camera per 2 minutes
#     require_zone: false    # true = only pop up when the person walks INTO a Frigate zone

_alerts: collections.deque = collections.deque(maxlen=50)
_alert_seen: set = set()
_alert_last_by_cam: dict = {}


def _alert_cfg() -> dict:
    a = load_config().get("alerts") or {}
    return {
        "enabled": a.get("enabled", True),
        "labels": a.get("labels") or ["person"],
        "cameras": a.get("cameras") or [],
        "cooldown": float(a.get("cooldown_seconds", 120)),
        "require_zone": bool(a.get("require_zone", False)),
    }


async def _alert_poller():
    started = time.time()
    async with httpx.AsyncClient(timeout=8) as c:
        while True:
            await asyncio.sleep(3)
            try:
                cfg = _alert_cfg()
                c_all = load_config()
                if not cfg["enabled"] or not features(c_all)["cameras"]:
                    continue
                base = str((c_all.get("frigate") or {}).get("url") or "").rstrip("/")
                window = max(started - 30, time.time() - 600)  # only look at the last 10 minutes
                params = {"labels": ",".join(cfg["labels"]), "after": str(window),
                          "limit": "20", "include_thumbnails": "0"}
                if cfg["cameras"]:
                    params["cameras"] = ",".join(cfg["cameras"])
                events = (await c.get(f"{base}/api/events", params=params)).json()
                for ev in sorted(events, key=lambda e: e.get("start_time", 0)):
                    eid = ev.get("id")
                    if not eid or eid in _alert_seen:
                        continue
                    if ev.get("start_time", 0) < started:
                        _alert_seen.add(eid)
                        continue  # was already going on before we started watching
                    if cfg["require_zone"] and not ev.get("zones"):
                        # Not in a zone (yet). Keep checking until it enters one or the event ends.
                        if ev.get("end_time"):
                            _alert_seen.add(eid)
                        continue
                    _alert_seen.add(eid)
                    cam = ev.get("camera", "")
                    now = time.time()
                    if now - _alert_last_by_cam.get(cam, 0) < cfg["cooldown"]:
                        continue
                    _alert_last_by_cam[cam] = now
                    _alerts.append({"ts": now, "kind": "camera", "camera": cam,
                                    "label": ev.get("label", "person"), "id": eid})
                if len(_alert_seen) > 2000:
                    _alert_seen.clear()
            except Exception:
                pass  # Frigate down or busy: try again next round


# ---------- Homelab watcher (servers down / UPS on battery) ----------

_banners: dict = {}          # key -> {"key", "level", "text"}
_fails: dict = {}            # server name -> consecutive failed checks
_ups_on_battery = False


def _push_homelab(text: str, level: str):
    _alerts.append({"ts": time.time(), "kind": "homelab", "level": level, "text": text})


def _tile_problem(name: str, cd: dict) -> str:
    """Short words for a red tile: 'Proxmox is down' or 'Uptime Kuma: 1 monitor down'."""
    if cd.get("big") in ("Down", "Can't connect"):
        return f"{name} is down"
    if cd.get("lines"):
        return f"{name}: {cd['lines'][0]}"[:90]
    if cd.get("big"):
        return f"{name}: {cd['big']}"
    bad = [s for s in cd.get("stats") or [] if s["label"].lower() in ("down", "failing", "firing", "unhealthy")]
    return f"{name}: {bad[0]['value']} {bad[0]['label'].lower()}" if bad else f"{name} needs attention"


async def _homelab_watcher():
    global _ups_on_battery
    await asyncio.sleep(10)
    while True:
        try:
            c = load_config()
            on = features(c)
            if not on["ups"]:
                for key in ("down:NUT", "ups", "ups-low"):
                    _banners.pop(key, None)

            # Homelab tiles: a tile that's red twice in a row (about a minute) pops up over any app
            # and puts a banner on the home screen until it's fixed. Uses the same numbers the
            # tiles show (shared cache), so it adds no extra load.
            tiles = hub.tiles(c)
            keep = {f"tile:{t['id']}" for t in tiles}
            for key in list(_banners):
                if (key.startswith("tile:") and key not in keep) or key.startswith("down:") and key != "down:NUT":
                    del _banners[key]
            cards = await asyncio.gather(*[cached(f"hub:{t['id']}", 20, (lambda t=t: hub.card(t))) for t in tiles])
            for t, cd in zip(tiles, cards):
                name = t.get("name") or hub_catalog.BY_ID[t["app"]].name
                key = f"tile:{t['id']}"
                if cd and cd.get("status") == "bad":
                    _fails[key] = _fails.get(key, 0) + 1
                    if _fails[key] == 2:
                        _banners[key] = {"key": key, "level": "bad", "text": _tile_problem(name, cd)}
                        _push_homelab(f"\u26a0 {_tile_problem(name, cd)}", "bad")
                else:
                    if key in _banners:
                        del _banners[key]
                        _push_homelab(f"\u2713 {name} is back to normal", "good")
                    _fails[key] = 0

            u = c.get("ups") or {}
            if on["ups"]:
                ups = await _nut(u["host"], int(u.get("port", 3493)), u.get("name", ""))
                # The UPS monitor itself counts as a server: two missed checks = down.
                if ups is None:
                    _fails["NUT"] = _fails.get("NUT", 0) + 1
                    if _fails["NUT"] == 2:
                        _banners["down:NUT"] = {"key": "down:NUT", "level": "bad",
                                                "text": "UPS monitor (NUT) is down \u2014 power alerts are off"}
                        _push_homelab("\u26a0 UPS monitor (NUT) is down", "bad")
                else:
                    if "down:NUT" in _banners:
                        del _banners["down:NUT"]
                        _push_homelab("\u2713 UPS monitor (NUT) is back up", "good")
                    _fails["NUT"] = 0
                if ups:
                    left = f" \u00b7 about {ups['runtime_min']} min left" if ups.get("runtime_min") is not None else ""
                    if ups["on_battery"]:
                        _banners["ups"] = {"key": "ups", "level": "bad",
                                           "text": f"UPS on battery \u2014 {ups['charge']}%{left}"}
                        if not _ups_on_battery:
                            _push_homelab(f"\u26a0 UPS on battery \u2014 {ups['charge']}%{left}", "bad")
                        low = ups.get("low") or ups["charge"] < 30
                        if low and "ups-low" not in _banners:
                            _banners["ups-low"] = {"key": "ups-low", "level": "bad",
                                                   "text": f"UPS battery low \u2014 {ups['charge']}%"}
                            _push_homelab(f"\u26a0 UPS battery low \u2014 {ups['charge']}%{left}", "bad")
                    elif _ups_on_battery:
                        _banners.pop("ups", None)
                        _banners.pop("ups-low", None)
                        _push_homelab("\u2713 Power is back \u2014 UPS on line", "good")
                    _ups_on_battery = ups["on_battery"]
        except Exception:
            pass
        await asyncio.sleep(30)


@app.get("/api/banners")
async def api_banners():
    return list(_banners.values())


@app.on_event("startup")
async def _start_alert_poller():
    try:
        settings.ensure_config()
    except OSError:
        pass
    asyncio.create_task(_alert_poller())
    asyncio.create_task(_homelab_watcher())


@app.get("/api/alerts")
async def api_alerts(since: float = 0, stick: str = ""):
    """New pop-ups since a server timestamp. Call with since=0 first to get the current time.
    With a stick ID, only the pop-ups that TV wants (its Cameras / Homelab rows switched on)."""
    now = time.time()
    if since <= 0:
        return {"now": now, "alerts": []}
    rows = tvs.effective(load_config(), tvs.clean_id(stick))["rows"]
    return {"now": now, "alerts": [a for a in _alerts if a["ts"] > since
                                   and rows["homelab" if a.get("kind") == "homelab" else "cameras"]]}


# ---------- Frigate snapshot fallback ----------

@app.get("/api/frigate/{camera}/latest.jpg")
async def frigate_snapshot(camera: str, bbox: int = 0, h: int = 360):
    c = load_config()
    if not features(c)["cameras"]:
        raise HTTPException(404, "Cameras are switched off")
    base = str((c.get("frigate") or {}).get("url") or "").rstrip("/")
    h = max(120, min(h, 1080))
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            resp = await c.get(f"{base}/api/{quote(camera)}/latest.jpg?h={h}" + ("&bbox=1" if bbox else ""))
        return Response(resp.content, media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})
    except Exception:
        raise HTTPException(502, "Frigate unreachable")



# ---------- Jellyfin rows (Continue Watching / Recently Added) ----------
#
# One API key covers the whole Jellyfin server, so the settings also say whose rows to show
# (blank = the first admin account).

def _jf_headers(key: str | None = None) -> dict:
    return {"Authorization": f'MediaBrowser Token="{key or secret("jellyfin")}"', "Accept": "application/json"}


async def _jf(path: str, params: dict | None = None, url: str | None = None, key: str | None = None):
    async with httpx.AsyncClient(timeout=8) as c:
        r = await c.get((url or jellyfin_url()) + path, params=params, headers=_jf_headers(key))
        r.raise_for_status()
        return r.json()


def _jf_pick_user(users: list, want: str) -> dict | None:
    want = want.strip().lower()
    if want:
        return next((u for u in users if str(u.get("Name", "")).lower() == want), None)
    return next((u for u in users if (u.get("Policy") or {}).get("IsAdministrator")), None) or \
        (users[0] if users else None)


async def _jf_user_id() -> str | None:
    want = str((load_config().get("jellyfin") or {}).get("user") or "")

    async def run():
        u = _jf_pick_user(await _jf("/Users"), want)
        return u.get("Id") if u else None
    return await cached(f"jf_user:{want.lower()}", 600, run)


async def _jf_try(new_path: str, old_path: str, params: dict):
    """Newer Jellyfin (10.9+) uses the first form; older versions only know the second."""
    try:
        return await _jf(new_path, params)
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 404:
            raise
        params = {k: v for k, v in params.items() if k != "userId"}
        return await _jf(old_path, params)


def _jf_item(m: dict) -> dict:
    t = m.get("Type")
    if t == "Episode":
        title = m.get("SeriesName", "")
        sub = f"S{m.get('ParentIndexNumber', 0)} E{m.get('IndexNumber', 0)} \u00b7 {m.get('Name', '')}"
        img = m.get("SeriesId") or m.get("Id")
    elif t in ("Season", "Series"):
        title = m.get("SeriesName") or m.get("Name", "")
        sub = m.get("Name", "") if t == "Season" else ""
        img = m.get("SeriesId") or m.get("Id")
    else:
        title = m.get("Name", "")
        sub = str(m.get("ProductionYear", "")) if m.get("ProductionYear") else ""
        img = m.get("Id")
    pct = ((m.get("UserData") or {}).get("PlayedPercentage") or 0) / 100
    ticks = m.get("RunTimeTicks") or 0
    return {"title": title, "sub": sub, "id": m.get("Id"), "src": "jf",
            # For the info pop-up (Suggested row).
            "year": m.get("ProductionYear"), "summary": (m.get("Overview") or "")[:600],
            "rating": round(float(m["CommunityRating"]), 1) if m.get("CommunityRating") else None,
            "rated": m.get("OfficialRating") or "", "kind": (t or "").lower(),
            "minutes": round(ticks / 600_000_000) if ticks and t == "Movie" else None,
            "poster": f"/api/jellyfin/img?id={img}" if img else None,
            "progress": round(pct, 3),
            # The same item in Jellyfin's web page, for when the home screen is open on a computer.
            "web": f"{jellyfin_url()}/web/#/details?id={m.get('Id')}" if m.get("Id") else f"{jellyfin_url()}/web/"}


@app.get("/api/jellyfin/rows")
async def api_jellyfin_rows():
    async def run():
        if not features()["jellyfin"]:
            return {"enabled": False, "continue": [], "recent": []}
        try:
            uid = await _jf_user_id()
            if not uid:
                return None
            common = {"userId": uid, "enableImageTypes": "Primary", "fields": "PrimaryImageAspectRatio,Overview"}
            resume = await _jf_try("/UserItems/Resume", f"/Users/{uid}/Items/Resume",
                                   {**common, "limit": 15, "mediaTypes": "Video"})
            latest = await _jf_try("/Items/Latest", f"/Users/{uid}/Items/Latest", {**common, "limit": 20})
        except Exception:
            return None
        items = resume.get("Items", []) if isinstance(resume, dict) else (resume or [])
        try:
            sug = await _jf_try("/Items/Suggestions", f"/Users/{uid}/Suggestions",
                                {"userId": uid, "type": "Movie,Series", "limit": 18})
            sug = sug.get("Items", []) if isinstance(sug, dict) else (sug or [])
            if not sug:      # some servers return nothing: unwatched, best-rated, shuffled
                got = await _jf_try("/Items", f"/Users/{uid}/Items",
                                    {"userId": uid, "recursive": "true", "includeItemTypes": "Movie,Series",
                                     "isPlayed": "false", "sortBy": "CommunityRating", "sortOrder": "Descending",
                                     "fields": "Overview", "limit": 60})
                sug = list(got.get("Items", []) if isinstance(got, dict) else [])
                random.shuffle(sug)
        except Exception:
            sug = []
        return {"enabled": True,
                "continue": [_jf_item(m) for m in items][:15],
                "recent": [_jf_item(m) for m in (latest or [])][:20],
                "suggested": [_jf_item(m) for m in sug][:18]}
    return await cached("jf_rows", 60, run)


@app.get("/api/jellyfin/img")
async def jellyfin_img(id: str):
    if not features()["jellyfin"] or not re.fullmatch(r"[0-9a-fA-F-]{8,40}", id):
        raise HTTPException(404, "No image")
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"{jellyfin_url()}/Items/{id}/Images/Primary",
                            params={"maxHeight": "360", "quality": "85"}, headers=_jf_headers())
    except httpx.HTTPError:
        raise HTTPException(502, "Jellyfin unreachable")
    if r.status_code != 200:
        raise HTTPException(r.status_code, "Jellyfin image error")
    return Response(r.content, media_type=r.headers.get("content-type", "image/jpeg"),
                    headers={"Cache-Control": "max-age=3600"})


# ---------- Plex rows (Continue Watching / Recently Added) ----------

def _plex_url() -> str:
    return plex_url()


async def _plex(path: str, **params):
    if not features()["plex"]:
        return None
    params["X-Plex-Token"] = secret("plex")
    async with httpx.AsyncClient(timeout=8) as c:
        r = await c.get(_plex_url() + path, params=params, headers={"Accept": "application/json"})
    r.raise_for_status()
    return r.json().get("MediaContainer", {})


async def _plex_machine_id():
    async def run():
        try:
            mc = await _plex("/identity")
            return (mc or {}).get("machineIdentifier")
        except Exception:
            return None
    return await cached("plex_mid", 3600, run)


def _plex_item(m: dict, mid: str | None) -> dict:
    t = m.get("type")
    if t == "episode":
        title = m.get("grandparentTitle", "")
        sub = f"S{m.get('parentIndex', 0)} E{m.get('index', 0)} \u00b7 {m.get('title', '')}"
        thumb = m.get("grandparentThumb") or m.get("thumb")
    elif t == "season":
        title = m.get("parentTitle", "") or m.get("title", "")
        sub = m.get("title", "")
        thumb = m.get("thumb") or m.get("parentThumb")
    else:
        title = m.get("title", "")
        sub = str(m.get("year", "")) if m.get("year") else ""
        thumb = m.get("thumb")
    dur, off = m.get("duration") or 0, m.get("viewOffset") or 0
    key = m.get("ratingKey", "")
    rating = m.get("audienceRating") or m.get("rating")
    return {
        "title": title, "sub": sub, "src": "plex", "key": key,
        # For the info pop-up (Suggested row): the show's or movie's own details.
        "year": m.get("year") or m.get("parentYear"), "summary": (m.get("summary") or "")[:600],
        "rating": round(float(rating), 1) if rating else None, "rated": m.get("contentRating") or "",
        "minutes": round(dur / 60000) if dur and t == "movie" else None, "kind": t,
        "poster": f"/api/plex/img?path={quote(thumb, safe='')}" if thumb else None,
        "progress": round(off / dur, 3) if dur and off else 0,
        "uri": (f"plex://server://{mid}/com.plexapp.plugins.library/library/metadata/{key}"
                if mid and key else None),
        # The same item in Plex's web page, for when the home screen is open on a computer.
        "web": (f"{_plex_url()}/web/index.html#!/server/{mid}/details?key=%2Flibrary%2Fmetadata%2F{key}"
                if mid and key else f"{_plex_url()}/web"),
    }


@app.get("/api/plex/rows")
async def api_plex_rows():
    async def run():
        if not features()["plex"]:
            return {"enabled": False, "continue": [], "recent": []}
        try:
            mid = await _plex_machine_id()
            deck = await _plex("/library/onDeck")
            recent = await _plex("/library/recentlyAdded",
                                 **{"X-Plex-Container-Start": "0", "X-Plex-Container-Size": "20"})
        except Exception:
            return None
        return {
            "enabled": True,
            "continue": [_plex_item(m, mid) for m in (deck or {}).get("Metadata", [])][:15],
            "recent": [_plex_item(m, mid) for m in (recent or {}).get("Metadata", [])][:20],
            "suggested": [_plex_item(m, mid) for m in await _plex_suggested()],
        }
    return await cached("plex_rows", 60, run)


async def _plex_suggested() -> list:
    """Suggested: movies and shows you haven't watched yet, best-rated first, a different mix each hour."""
    async def run():
        try:
            secs = (await _plex("/library/sections") or {}).get("Directory", [])
            pool = []
            for d in secs:
                if d.get("type") not in ("movie", "show"):
                    continue
                mc = await _plex(f"/library/sections/{d['key']}/all", unwatched="1", sort="audienceRating:desc",
                                 **{"X-Plex-Container-Start": "0", "X-Plex-Container-Size": "60"})
                pool += [m for m in (mc or {}).get("Metadata", []) if not m.get("viewCount")]
            random.shuffle(pool)
            return pool[:18]
        except Exception:
            return None
    return await cached("plex_suggested", 3600, run) or []


# ---------- Trailers (Suggested row: muted preview while you rest on a tile, and "Play trailer") ----------
#
# Where a trailer comes from, first one that has it:
#   Plex      a trailer saved with the movie (an "extra"), if it's a format browsers play (mp4 / m4v / webm)
#   Jellyfin  its YouTube trailer link, or a trailer saved with the movie
#   TMDB      (optional free key on the settings page) the official YouTube trailer, looked up by the
#             TMDB number Plex and Jellyfin already keep for each title. Only for titles in your library.
# Saved trailers are passed through this server, so the TV never sees your Plex token or Jellyfin key.

YT_RE = re.compile(r"(?:youtube\.com/(?:watch\?v=|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})")
PLAYABLE = (".mp4", ".m4v", ".webm", ".mov")


async def _tmdb(path: str, params: dict | None = None, key: str = ""):
    """TMDB accepts either the short API key (v3) or the long Read Access Token (v4); both are free."""
    key = key or secret("tmdb")
    params = dict(params or {})
    headers = {"Accept": "application/json"}
    if len(key) > 40:
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    async with httpx.AsyncClient(timeout=8) as c:
        r = await c.get("https://api.themoviedb.org/3" + path, params=params, headers=headers)
        r.raise_for_status()
        return r.json()


async def _tmdb_trailer(kind: str, tmdb_id: str = "", imdb_id: str = "") -> dict:
    """kind = movie or tv. The best YouTube trailer: official English trailers first, then teasers."""
    if not secret("tmdb"):
        return {"kind": "none"}
    try:
        if not tmdb_id and imdb_id:
            found = await _tmdb(f"/find/{imdb_id}", {"external_source": "imdb_id"})
            hits = found.get("movie_results" if kind == "movie" else "tv_results") or []
            tmdb_id = str(hits[0]["id"]) if hits else ""
        if not tmdb_id:
            return {"kind": "none"}
        vids = (await _tmdb(f"/{kind}/{tmdb_id}/videos", {"include_video_language": "en,null"})).get("results") or []
    except Exception:
        return {"kind": "none"}
    vids = [v for v in vids if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser") and v.get("key")]
    vids.sort(key=lambda v: (v.get("type") != "Trailer", not v.get("official"), v.get("iso_639_1") not in ("en", None)))
    return {"kind": "youtube", "id": vids[0]["key"]} if vids else {"kind": "none"}


def _guid_ids(guids) -> tuple[str, str]:
    tmdb = imdb = ""
    for g in guids or []:
        gid = str(g.get("id") if isinstance(g, dict) else g)
        if gid.startswith("tmdb://"):
            tmdb = gid[7:]
        elif gid.startswith("imdb://"):
            imdb = gid[7:]
    return tmdb, imdb


async def _plex_trailer(key: str) -> dict:
    found = await _plex_saved_trailer(key)
    if found["kind"] != "none" or not secret("tmdb"):
        return found
    meta = ((await _plex(f"/library/metadata/{key}", includeGuids="1") or {}).get("Metadata") or [{}])[0]
    if meta.get("type") in ("season", "episode"):        # use the show's own trailer
        show = meta.get("grandparentRatingKey") or meta.get("parentRatingKey")
        if show:
            meta = ((await _plex(f"/library/metadata/{show}", includeGuids="1") or {}).get("Metadata") or [{}])[0]
    tmdb, imdb = _guid_ids(meta.get("Guid"))
    return await _tmdb_trailer("movie" if meta.get("type") == "movie" else "tv", tmdb, imdb)


async def _plex_saved_trailer(key: str) -> dict:
    mc = await _plex(f"/library/metadata/{key}/extras") or {}
    for m in mc.get("Metadata", []):
        if m.get("subtype") != "trailer" and str(m.get("extraType")) != "1":
            continue
        for media in m.get("Media", []):
            for part in media.get("Part", []):
                pk = str(part.get("key") or "")
                if pk.startswith("/library/parts/") and str(part.get("file") or pk).lower().endswith(PLAYABLE):
                    return {"kind": "video", "url": f"/api/trailer/plex?path={quote(pk, safe='')}"}
    return {"kind": "none"}


async def _jf_trailer(item_id: str) -> dict:
    uid = await _jf_user_id()
    m = await _jf_try(f"/Items/{item_id}", f"/Users/{uid}/Items/{item_id}", {"userId": uid})
    for t in m.get("RemoteTrailers") or []:
        hit = YT_RE.search(str(t.get("Url") or ""))
        if hit:
            return {"kind": "youtube", "id": hit.group(1)}
    if m.get("LocalTrailerCount"):
        loc = await _jf_try(f"/Items/{item_id}/LocalTrailers", f"/Users/{uid}/Items/{item_id}/LocalTrailers",
                            {"userId": uid})
        if loc:
            return {"kind": "video", "url": f"/api/trailer/jf?id={loc[0]['Id']}"}
    ids = {k.lower(): str(v) for k, v in (m.get("ProviderIds") or {}).items()}
    return await _tmdb_trailer("movie" if m.get("Type") == "Movie" else "tv", ids.get("tmdb", ""), ids.get("imdb", ""))


@app.get("/api/trailer")
async def api_trailer(src: str, key: str):
    """{kind: youtube, id} / {kind: video, url} / {kind: none} for one Plex or Jellyfin item."""
    if not re.fullmatch(r"[0-9A-Za-z-]{1,40}", key):
        raise HTTPException(400, "Bad item")

    async def run():
        try:
            if src == "plex" and features()["plex"]:
                return await _plex_trailer(key)
            if src == "jf" and features()["jellyfin"]:
                return await _jf_trailer(key)
        except Exception:
            return None
        return {"kind": "none"}
    return await cached(f"trailer:{src}:{key}", 3600, run) or {"kind": "none"}


async def _pass_through(url: str, request: Request, headers: dict | None = None):
    """Stream a video from Plex/Jellyfin to the TV, passing the Range header so it can seek."""
    h = dict(headers or {})
    if request.headers.get("range"):
        h["Range"] = request.headers["range"]
    client = httpx.AsyncClient(timeout=httpx.Timeout(15, read=60))
    try:
        resp = await client.send(client.build_request("GET", url, headers=h), stream=True)
    except Exception:
        await client.aclose()
        raise HTTPException(502, "Couldn't reach the media server")

    async def body():
        try:
            async for chunk in resp.aiter_raw():
                yield chunk
        finally:
            await resp.aclose()
            await client.aclose()
    keep = {k: v for k, v in resp.headers.items()
            if k.lower() in ("content-type", "content-length", "content-range", "accept-ranges")}
    return StreamingResponse(body(), status_code=resp.status_code, headers=keep)


@app.get("/api/trailer/plex")
async def trailer_plex(path: str, request: Request):
    if not features()["plex"] or not re.fullmatch(r"/library/parts/[0-9A-Za-z/._-]+", path):
        raise HTTPException(404, "No trailer")
    return await _pass_through(f"{_plex_url()}{path}?X-Plex-Token={quote(secret('plex'))}", request)


@app.get("/api/trailer/jf")
async def trailer_jf(id: str, request: Request):
    if not features()["jellyfin"] or not re.fullmatch(r"[0-9a-fA-F-]{8,40}", id):
        raise HTTPException(404, "No trailer")
    return await _pass_through(f"{jellyfin_url()}/Videos/{id}/stream?static=true", request,
                               {"Authorization": _jf_headers()["Authorization"]})


@app.get("/api/plex/img")
async def plex_img(path: str):
    if not features()["plex"] or not path.startswith("/library/"):
        raise HTTPException(404, "No image")
    params = {"width": "240", "height": "360", "minSize": "1", "upscale": "1",
              "url": path, "X-Plex-Token": secret("plex")}
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(_plex_url() + "/photo/:/transcode", params=params)
    except Exception:
        raise HTTPException(502, "Plex unreachable")
    if r.status_code != 200:
        raise HTTPException(r.status_code, "Plex image error")
    return Response(r.content, media_type=r.headers.get("content-type", "image/jpeg"),
                    headers={"Cache-Control": "max-age=86400"})


# ---------- Background photos ----------

# Each TV has its own photos, in backgrounds/tv-<its ID>/. Everything else in backgrounds/ (subfolders too,
# e.g. a whole folder copied over with scp -r) is the main set, shown in a computer's browser.

def _bg_files() -> list[Path]:
    """Every photo, any TV's or main."""
    if not BG_DIR.is_dir():
        return []
    return sorted(p for p in BG_DIR.rglob("*") if p.is_file() and p.suffix.lower() in BG_EXTS
                  and not any(part.startswith(".") for part in p.relative_to(BG_DIR).parts))


def _bg_folder(tid: str) -> Path:
    return BG_DIR / f"tv-{tid}" if tid else BG_DIR


def _bg_for(tid: str) -> list[str]:
    """One TV's photos (or main's), as names relative to the backgrounds folder."""
    out = []
    for p in _bg_files():
        rel = p.relative_to(BG_DIR)
        first = rel.parts[0] if len(rel.parts) > 1 else ""
        if (tid and first == f"tv-{tid}") or (not tid and not first.startswith("tv-")):
            out.append(rel.as_posix())
    return out


@app.get("/api/backgrounds")
async def api_backgrounds(stick: str = "", tv: str = ""):
    """?stick= from a TV, ?tv= from the settings page; neither = main."""
    sid = tvs.clean_id(stick or tv)
    if sid and sid not in tvs.entries(load_config()):
        sid = ""
    return _bg_for(sid)


_bg_cache: dict = {}


def _render_bg(path: Path, w: int = 1920) -> bytes:
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = ImageOps.fit(im, (w, w * 9 // 16), Image.LANCZOS)
        from io import BytesIO
        buf = BytesIO()
        im.save(buf, "JPEG", quality=82, optimize=True)
        return buf.getvalue()


@app.get("/bg/{name:path}")
async def background(name: str, w: int = 1920):
    """A background photo cropped to the TV's shape. ?w=320 = a small preview for the settings page."""
    files = {p.relative_to(BG_DIR).as_posix(): p for p in _bg_files()}
    path = files.get(name)
    if not path:
        raise HTTPException(404, "No such background")
    w = 320 if w <= 320 else 1920
    key = (name, path.stat().st_mtime, w)
    data = _bg_cache.get(key)
    if data is None:
        try:
            data = await asyncio.to_thread(_render_bg, path, w)
        except Exception:
            raise HTTPException(415, "Couldn't read that image")
        if len(_bg_cache) > 40:
            _bg_cache.clear()
        _bg_cache[key] = data
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


# Adding and removing photos from the settings page (no command line needed).

def _bg_name(name: str, folder: Path) -> str:
    stem, dot, ext = Path(name).name.rpartition(".")
    stem = re.sub(r"[^A-Za-z0-9 _-]+", "", stem if dot else ext).strip()[:60] or "photo"
    ext = ("." + ext.lower()) if dot else ""
    if ext not in BG_EXTS:
        raise HTTPException(400, "Use a JPG, PNG or WebP picture. (iPhone HEIC photos: export them as JPG first.)")
    out, n = stem + ext, 2
    while (folder / out).exists():
        out, n = f"{stem}-{n}{ext}", n + 1
    return out


@app.post("/api/setup/backgrounds")
async def api_bg_upload(request: Request, name: str = ""):
    """One photo for the TV picked on the settings page (?tv=), sent as the request body."""
    _check_pin(request)
    folder = _bg_folder(_tv_arg(request))
    data = await request.body()
    if not data:
        raise HTTPException(400, "That file was empty")
    if len(data) > 30_000_000:
        raise HTTPException(400, "That picture is over 30 MB. Use a smaller one.")
    fname = _bg_name(name, folder)

    def check():
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(data)) as im:
            im.verify()
    try:
        await asyncio.to_thread(check)
    except Exception:
        raise HTTPException(400, f"{name or 'That file'} isn't a picture RambleBase can read.")
    try:
        new_folder = not folder.exists()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / fname).write_bytes(data)
        try:
            st = BG_DIR.stat()                               # keep them owned like the backgrounds folder
            os.chown(folder / fname, st.st_uid, st.st_gid)
            if new_folder:
                os.chown(folder, st.st_uid, st.st_gid)
        except OSError:
            pass
    except OSError as e:
        if e.errno == 30:   # read-only
            raise HTTPException(500, "The backgrounds folder is read-only. In docker-compose.yml change "
                                     "./backgrounds:/backgrounds:ro to ./backgrounds:/backgrounds, then run "
                                     "docker compose up -d")
        raise HTTPException(500, f"Couldn't save it ({e.strerror}).")
    return {"ok": True, "name": (folder / fname).relative_to(BG_DIR).as_posix()}


@app.delete("/api/setup/backgrounds/{name:path}")
async def api_bg_delete(name: str, request: Request):
    _check_pin(request)
    path = {p.relative_to(BG_DIR).as_posix(): p for p in _bg_files()}.get(name)
    if not path:
        raise HTTPException(404, "No such photo")
    try:
        path.unlink()
    except OSError as e:
        if e.errno == 30:
            raise HTTPException(500, "The backgrounds folder is read-only (see docker-compose.yml).")
        raise HTTPException(500, f"Couldn't delete it ({e.strerror}).")
    return {"ok": True}


# ---------- Homelab screen (Heimdall-style tiles) ----------

def _hub_public(it: dict) -> dict:
    app_ = hub_catalog.BY_ID[it["app"]]
    return {"id": it["id"], "app": it["app"], "name": it.get("name") or app_.name, "url": it.get("url", ""),
            "icon": app_.icon, "category": app_.category, "stats": app_.stats,
            "home": it.get("home", True) is not False}


@app.get("/api/hub")
async def api_hub():
    """Every tile with its live status, in the order they're saved."""
    async def one(it):
        return {**_hub_public(it), **await cached(f"hub:{it['id']}", 20, lambda: hub.card(it))}
    return await asyncio.gather(*[one(i) for i in hub.tiles()])


@app.get("/api/hub/{item_id}/detail")
async def api_hub_detail(item_id: str):
    it = hub.find(item_id)
    if not it:
        raise HTTPException(404, "No such tile")
    try:
        sections = await cached(f"hubd:{item_id}", 10, lambda: hub.detail(it))
    except Exception as e:
        raise HTTPException(502, hub._explain(e, it.get("url", "")))
    return {**_hub_public(it), "sections": sections or []}


ICON_DIR = CONFIG_PATH.parent / "icons"
ICON_SOURCES = ["https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/{}.png",
                "https://cdn.jsdelivr.net/gh/walkxcode/dashboard-icons/png/{}.png"]


@app.get("/api/icon/{name}.png")
async def api_icon(name: str):
    """App icons, downloaded once from the dashboard-icons collection and kept in config/icons."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", name):
        raise HTTPException(404, "No icon")
    path, missing = ICON_DIR / f"{name}.png", ICON_DIR / f"{name}.missing"
    if not path.exists():
        if missing.exists() and time.time() - missing.stat().st_mtime < 86400:
            raise HTTPException(404, "No icon")
        data = None
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as c:
            for src in ICON_SOURCES:
                try:
                    r = await c.get(src.format(name))
                    if r.status_code == 200 and r.content[:4] == b"\x89PNG":
                        data = r.content
                        break
                except httpx.HTTPError:
                    continue
        try:
            ICON_DIR.mkdir(exist_ok=True)
            if data:
                path.write_bytes(data)
            else:
                missing.touch()
        except OSError:
            pass
        if not data:
            raise HTTPException(404, "No icon")
        return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=604800"})
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=604800"})


# ---------- apps that also switch on a TV feature (Plex rows, cameras, Requests, Live TV, UPS) ----------
#
# On the settings page these are added like any Homelab app. Behind the scenes the TV still reads
# its plex: / frigate: / seerr: / jellyfin: / tunarr: / ups: sections, so saving such a tile also
# writes its section (and its key to secrets.yaml). The first tile of each kind drives the feature.

def _driver(feature: str, items: list) -> dict | None:
    return next((i for i in items if hub_catalog.FEATURE_OF.get(i["app"]) == feature), None)


def _num(v, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(str(v).strip())))
    except ValueError:
        return default


def _sync_feature(feature: str):
    """Write the TV feature's section from the tile that drives it (or switch it off if none does)."""
    it = _driver(feature, hub.items())
    if not it:
        if switched_on(load_config(), feature):
            settings.save({feature: {"enabled": False}})
        return
    url = it["url"].rstrip("/")
    key = hub.secret(it["id"], "api_key")
    ch: dict = {}
    if feature in ("plex", "seerr", "tunarr"):
        ch[feature] = {"enabled": True, "url": url}
    elif feature == "jellyfin":
        ch[feature] = {"enabled": True, "url": url, "user": str(it.get("user") or "").strip()}
    elif feature == "frigate":
        cams = [x.strip() for x in str(it.get("cameras") or "").split(",") if x.strip()]
        ch["frigate"] = {"enabled": True, "url": url, "standby_stream": str(it.get("standby_stream") or "birdseye").strip(),
                         "cameras": cams}
        ch["alerts"] = {"enabled": it.get("alerts", True) is not False, "require_zone": bool(it.get("require_zone")),
                        "cooldown_seconds": _num(it.get("cooldown_seconds"), 120, 10, 3600)}
        ch["general"] = {"idle_minutes": _num(it.get("idle_minutes"), 10, 1, 240)}
    elif feature == "ups":
        host, port = hub._host_port(it["url"])
        ch["ups"] = {"enabled": True, "host": host, "port": port or 3493, "name": str(it.get("ups_name") or "").strip()}
    if key and feature in settings.SECRETS:
        ch["secrets"] = {feature: key}
    settings.save(ch)


def _adopt_features():
    """Older setups had separate Plex / Cameras / Seerr / Jellyfin / Live TV / UPS cards. If one is set up
    but there's no Homelab app for it yet, add one (without a tile) so it shows in Homelab apps."""
    c = load_config()
    items = hub.items(c)
    sec = lambda n: settings.section(c, n) or {}
    for feature, app_id in (("plex", "plex"), ("jellyfin", "jellyfin"), ("seerr", "seerr"), ("tunarr", "tunarr"),
                            ("frigate", "frigate"), ("ups", "nut")):
        if not switched_on(c, feature) or _driver(feature, items):
            continue
        s_ = sec(feature)
        if feature == "ups":
            if not s_.get("host"):
                continue
            url = f"http://{s_['host']}:{s_.get('port') or 3493}"
        else:
            url = str(s_.get("url") or "").strip()
            if not url:
                continue
        item = {"id": hub.new_id(), "app": app_id, "name": hub_catalog.BY_ID[app_id].name, "url": url,
                "home": False, "tile": False}
        if feature == "jellyfin":
            item["user"] = str(s_.get("user") or "")
        if feature == "ups":
            item["ups_name"] = str(s_.get("name") or "")
        if feature == "frigate":
            al = c.get("alerts") or {}
            item.update({"idle_minutes": str(c.get("idle_minutes", 10)),
                         "standby_stream": str(s_.get("standby_stream") or "birdseye"),
                         "cameras": ", ".join(s_.get("cameras") or []),
                         "alerts": al.get("enabled", True) is not False,
                         "cooldown_seconds": str(al.get("cooldown_seconds", 120)),
                         "require_zone": bool(al.get("require_zone", False))})
        key = settings.secret(feature) if feature in settings.SECRETS else ""
        hub.save_item(item, {"api_key": key} if key else {})


@app.get("/api/setup/hub")
async def api_setup_hub(request: Request):
    _check_pin(request)
    try:
        await asyncio.to_thread(_adopt_features)
    except OSError:
        pass
    out = []
    for it in hub.items():
        keys = {k: bool(hub.secret(it["id"], k)) for k in hub.secret_fields(it["app"])}
        out.append({**{k: v for k, v in it.items()}, **_hub_public(it), "secrets_set": keys})
    return {"items": out, "catalog": hub_catalog.as_json()}


def _hub_from_body(b: dict) -> tuple[dict, dict]:
    app_id = str(b.get("app") or "")
    if app_id not in hub_catalog.BY_ID:
        raise HTTPException(400, "Unknown app")
    a = hub_catalog.BY_ID[app_id]
    item_id = str(b.get("id") or "") or hub.new_id()
    if not hub.ID_RE.match(item_id):
        raise HTTPException(400, "Bad tile id")
    url = _clean_url(b.get("url"))
    if not url:
        raise HTTPException(400, "Type the app's IP address")
    item = {"id": item_id, "app": app_id, "name": str(b.get("name") or a.name).strip()[:40], "url": url,
            "home": bool(b.get("home", True))}
    sec = {}
    for f in a.fields:
        if f.kind == "password":
            sec[f.key] = _clean_key(b.get(f.key))
        elif f.kind == "checkbox":
            item[f.key] = bool(b.get(f.key, f.default))
        else:
            item[f.key] = str(b.get(f.key) or "").strip()
    return item, sec


@app.post("/api/setup/hub")
async def api_setup_hub_save(request: Request):
    _check_pin(request)
    item, sec = _hub_from_body(await request.json())
    feature = hub_catalog.FEATURE_OF.get(item["app"])
    try:
        await asyncio.to_thread(hub.save_item, item, sec)
        if feature:
            await asyncio.to_thread(_sync_feature, feature)
    except OSError as e:
        raise HTTPException(500, f"Couldn't save the settings file ({e.strerror}).")
    _cache.clear()
    _cache.pop(f"hub:{item['id']}", None)
    _cache.pop(f"hubd:{item['id']}", None)
    return {"ok": True, "id": item["id"]}


@app.post("/api/setup/hub/test")
async def api_setup_hub_test(request: Request):
    _check_pin(request)
    item, sec = _hub_from_body(await request.json())
    sec = {k: v for k, v in sec.items() if v}          # blank = use the saved one
    c = await hub.card(item, sec)
    if c.get("error"):
        return {"ok": False, "message": c["error"]}
    if not hub_catalog.BY_ID[item["app"]].stats:
        return {"ok": c["status"] == "good",
                "message": "It answered. The tile will show it as up." if c["status"] == "good"
                else "Nothing answered at that address. Check the IP and port."}
    shown = [c["big"]] if c.get("big") else [f"{x['label']} {x['value']}" for x in c.get("stats") or []]
    return {"ok": True, "message": "Works: " + " · ".join(shown + (c.get("lines") or []))}


@app.post("/api/setup/hub/{item_id}/move")
async def api_setup_hub_move(item_id: str, request: Request):
    _check_pin(request)
    step = -1 if (await request.json()).get("dir") == "up" else 1
    await asyncio.to_thread(hub.move_item, item_id, step)
    it = hub.find(item_id)
    if it and hub_catalog.FEATURE_OF.get(it["app"]):
        await asyncio.to_thread(_sync_feature, hub_catalog.FEATURE_OF[it["app"]])
    return {"ok": True}


@app.delete("/api/setup/hub/{item_id}")
async def api_setup_hub_delete(item_id: str, request: Request):
    _check_pin(request)
    it = hub.find(item_id)
    await asyncio.to_thread(hub.delete_item, item_id)
    feature = hub_catalog.FEATURE_OF.get(it["app"]) if it else None
    if feature:
        await asyncio.to_thread(_sync_feature, feature)   # the next tile of that kind takes over, or it's off
        _cache.clear()
    return {"ok": True}


# ---------- Watch row: the apps installed on your sticks ----------
#
# Each stick sends the list of apps installed on it when its home screen loads. The settings page
# uses that to offer them for the Watch row (switch each on/off, set the order).

PKG_RE = re.compile(r"^[A-Za-z0-9_.]{2,120}$")


def _tv_arg(request: Request) -> str:
    """?tv=ID on the settings page: which TV's settings to show or save. Empty = main."""
    tid = tvs.clean_id(request.query_params.get("tv"))
    if tid and tid not in tvs.entries(load_config()):
        raise HTTPException(404, "That TV isn't in the settings file any more. Reload the page.")
    return tid


@app.post("/api/sticks/apps")
async def api_stick_apps(request: Request, stick: str = ""):
    """Sent by a stick: the apps installed on it."""
    b = await request.json()
    apps = []
    for a in (b.get("apps") or [])[:400]:
        pkg, label = str(a.get("package") or ""), str(a.get("label") or "")[:60]
        if PKG_RE.match(pkg):
            apps.append({"package": pkg, "label": label or pkg, "system": bool(a.get("system"))})
    sid = tvs.clean_id(stick)
    ip = request.client.host if request.client else "?"
    key = sid or "ip-" + ip.replace(".", "-")        # older stick apps don't send an ID
    data = tvs.registry()
    before = data.get(key, {}).get("apps")
    data.setdefault(key, {}).update({"seen": int(time.time()), "ip": ip, "apps": apps})
    tvs.save_registry(data)
    added = []
    if before is not None:
        # Something installed since this stick last reported (e.g. from the Appstore): put it on
        # this TV's Watch row by itself. Amazon's own apps and other built-in extras are left out. The very first report
        # adds nothing, so a new stick doesn't fill the row with everything it came with.
        had = {a.get("package") for a in before}
        c = load_config()
        own = bool(sid) and sid in tvs.entries(c)
        row = tvs.effective(c, sid if own else "")["apps"]
        shown = {a.get("package") for a in row}
        for a in apps:
            if a["package"] not in had and a["package"] not in shown \
                    and not app_links.is_clutter(a["package"], a["label"], a["system"]):
                row.append({"name": a["label"][:40], "package": a["package"]})
                added.append(a["label"])
        if added:
            clean = [{"name": str(a.get("name") or a["package"]), "package": a["package"],
                      "web": str(a.get("web") or "")} for a in row]
            try:
                if own:
                    await asyncio.to_thread(settings.save_tv, sid, {"apps": clean})
                else:
                    await asyncio.to_thread(settings.save_apps, clean)
            except OSError:
                added = []
    return {"ok": True, "count": len(apps), "added": added}


@app.get("/api/setup/apps")
async def api_setup_apps(request: Request):
    """One TV's Watch row (switched on, in order) plus the other apps installed on it.
    For main: every app any stick has reported."""
    _check_pin(request)
    tid = _tv_arg(request)
    c = load_config()
    reg = tvs.registry()
    names = {t["id"]: t["name"] for t in tvs.listing(c)}
    sticks = {k: v for k, v in reg.items() if v.get("apps") is not None and (not tid or k == tid)}
    installed: dict = {}
    for sid, rep_ in sticks.items():
        for a in rep_.get("apps") or []:
            e = installed.setdefault(a["package"], {"label": a["label"], "system": a.get("system", False), "on": []})
            e["on"].append(names.get(sid) or rep_.get("ip") or sid)
    items = []
    for a in tvs.effective(c, tid)["apps"]:
        if not a.get("package"):
            continue
        inst = installed.pop(a["package"], None)
        nm = app_links.RENAMED.get((a["package"], str(a.get("name") or "")), a.get("name"))
        items.append({"package": a["package"], "name": nm or (inst or {}).get("label") or a["package"],
                      "web": a.get("web", ""), "auto_web": app_links.web_for({**a, "web": ""}, plex_url(c),
                                                                             settings.jellyfin_url(c)),
                      "shown": True, "installed_on": (inst or {}).get("on", [])})
    for pkg, inst in sorted(installed.items(), key=lambda kv: (kv[1]["system"], kv[1]["label"].lower())):
        items.append({"package": pkg, "name": inst["label"], "web": "", "system": inst["system"],
                      "clutter": app_links.is_clutter(pkg, inst["label"], inst["system"]),
                      "auto_web": app_links.web_for({"package": pkg, "name": inst["label"]}, plex_url(c),
                                                    settings.jellyfin_url(c)),
                      "shown": False, "installed_on": inst["on"]})
    return {"items": items, "tv": tid,
            "popular": [{"name": n, "package": pk,
                         "auto_web": app_links.web_for({"package": pk, "name": n}, plex_url(c), settings.jellyfin_url(c))}
                        for n, pk in app_links.POPULAR],
            "sticks": [{"id": k, "seen": r.get("seen", 0), "count": len(r.get("apps") or [])} for k, r in sticks.items()]}


@app.post("/api/setup/apps")
async def api_setup_apps_save(request: Request):
    _check_pin(request)
    tid = _tv_arg(request)
    out = []
    for a in (await request.json()).get("apps") or []:
        pkg, name = str(a.get("package") or "").strip(), str(a.get("name") or "").strip()[:40]
        if not PKG_RE.match(pkg):
            raise HTTPException(400, f"{pkg or 'An app'} doesn't look like an Android package name")
        web = str(a.get("web") or "").strip()
        if web and not re.match(r"^https?://", web):
            raise HTTPException(400, f"{name}'s web address should start with http:// or https://")
        out.append({"name": name or pkg, "package": pkg, "web": web})
    try:
        if tid:
            await asyncio.to_thread(settings.save_tv, tid, {"apps": out})
        else:
            await asyncio.to_thread(settings.save_apps, out)
    except OSError as e:
        raise HTTPException(500, f"Couldn't save the settings file ({e.strerror}).")
    return {"ok": True}


@app.post("/api/sticks/icons")
async def api_stick_icons(request: Request):
    """Sent by a stick: the Fire TV banners of the apps on its Watch row, so a computer's browser
    can show the same pictures. Saved as config/icons/app-<package>.png."""
    b = await request.json()
    saved = 0
    for pkg, url in list((b.get("icons") or {}).items())[:40]:
        if not PKG_RE.match(str(pkg)) or not isinstance(url, str) or not url.startswith("data:image/png;base64,"):
            continue
        try:
            data = base64.b64decode(url.split(",", 1)[1], validate=True)
        except (ValueError, binascii.Error):
            continue
        if len(data) > 400_000 or data[:4] != b"\x89PNG":
            continue
        try:
            ICON_DIR.mkdir(exist_ok=True)
            (ICON_DIR / f"app-{pkg}.png").write_bytes(data)
            saved += 1
        except OSError:
            pass
    return {"ok": True, "saved": saved}


@app.get("/api/appicon/{pkg}.png")
async def api_app_icon(pkg: str):
    path = ICON_DIR / f"app-{pkg}.png"
    if not PKG_RE.match(pkg) or not path.exists():
        raise HTTPException(404, "No icon")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.delete("/api/setup/tvs/{tv_id}")
async def api_setup_tv_delete(tv_id: str, request: Request):
    """Forget a TV. If that stick connects again it starts blank."""
    _check_pin(request)
    tid = tvs.clean_id(tv_id)
    if not tid:
        raise HTTPException(404, "No such TV")
    try:
        await asyncio.to_thread(settings.delete_tv, tid)
    except OSError as e:
        raise HTTPException(500, f"Couldn't save the settings file ({e.strerror}).")
    data = tvs.registry()
    data.pop(tid, None)
    tvs.save_registry(data)
    shutil.rmtree(_bg_folder(tid), ignore_errors=True)   # its background photos go too
    return {"ok": True}


# ---------- Settings page (/setup) ----------
#
# A web page for switching apps on and off and filling in their addresses, so nobody has to
# edit ramblebase.yaml by hand (they still can: the page writes to the same file).
# Set SETUP_PIN in .env to make the page ask for a PIN before showing or saving anything.

def _check_pin(request: Request):
    if SETUP_PIN and not hmac.compare_digest(request.headers.get("x-setup-pin", ""), SETUP_PIN):
        raise HTTPException(401, "PIN needed")


def _clean_url(v) -> str:
    v = str(v or "").strip().rstrip("/")
    if v and not re.match(r"^https?://[^\s/]+", v):
        raise HTTPException(400, f"{v} doesn't look like an address. Start it with http://")
    return v


def _int(v, name: str, lo: int, hi: int) -> int:
    try:
        n = int(str(v).strip())
    except ValueError:
        raise HTTPException(400, f"{name} must be a number")
    if not lo <= n <= hi:
        raise HTTPException(400, f"{name} must be between {lo} and {hi}")
    return n


def _hhmm(v, name: str) -> str:
    v = str(v or "").strip()
    if not re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", v):
        raise HTTPException(400, f"{name} must look like 23:00")
    return v


def _clean_key(v) -> str:
    """Forgiving paste: accept a bare key/token, "X-Plex-Token=abc", or a whole address with the
    token in it, and return just the token."""
    v = str(v or "").strip().strip('"').strip("'")
    if v.lower().startswith("bearer "):
        v = v[7:]
    m = re.search(r"(?:X-Plex-Token|api_key|apikey|token)=([^&#\s]+)", v, re.I)
    if m:
        v = m.group(1)
    return v.strip()


def _setup_view(tid: str = "") -> dict:
    c = load_config()
    tv = tvs.effective(c, tid)
    loc = c.get("location") or {}
    fr = c.get("frigate") or {}
    al = c.get("alerts") or {}
    ups = c.get("ups") or {}
    sec = lambda n: settings.section(c, n) or {}
    return {
        "pin_required": bool(SETUP_PIN),
        "ready": features(c),
        # Which TV these per-TV cards are for ("" = main), and the list for the picker.
        "tv": {"id": tid, "name": tv["name"], "rows": tv["rows"], "order": tv["order"],
               "theme_custom": tv["theme_custom"]},
        "section_names": tvs.SECTIONS,
        "section_row": tvs.SECTION_ROW,
        "extra_rows": {r: tvs.ROW_NAMES[r] for r in tvs.EXTRA_ROWS},
        "tvs": tvs.listing(c),
        "row_names": tvs.ROW_NAMES,
        "theme": tv["theme"],
        "main_theme": settings.theme(c),
        "general": {"idle_minutes": tv["idle_minutes"], "drift_seconds": c.get("drift_seconds", 120),
                    "screen_edges": tv["screen_edges"], "standby": tv["standby"],
                    "preview_volume": tv["preview_volume"],
                    "quiet_enabled": tv["quiet_hours"]["enabled"],
                    "quiet_start": tv["quiet_hours"]["start"], "quiet_end": tv["quiet_hours"]["end"]},
        "tmdb": {"key": settings.secret_source("tmdb")},
        "location": {"enabled": switched_on(c, "location"), "name": loc.get("name", ""),
                     "lat": loc.get("lat", ""), "lon": loc.get("lon", "")},
        "frigate": {"enabled": switched_on(c, "frigate"), "url": fr.get("url", ""),
                    "standby_stream": fr.get("standby_stream", "birdseye"),
                    "cameras": fr.get("cameras") or [],
                    "alerts": al.get("enabled", True) is not False,
                    "require_zone": bool(al.get("require_zone", False))},
        "seerr": {"enabled": switched_on(c, "seerr"), "url": sec("seerr").get("url", ""),
                  "key": settings.secret_source("seerr")},
        "plex": {"enabled": switched_on(c, "plex"), "url": sec("plex").get("url", ""),
                 "key": settings.secret_source("plex")},
        "jellyfin": {"enabled": switched_on(c, "jellyfin"), "url": sec("jellyfin").get("url", ""),
                     "user": sec("jellyfin").get("user", ""), "key": settings.secret_source("jellyfin")},
        "tunarr": {"enabled": switched_on(c, "tunarr"), "url": sec("tunarr").get("url", "")},
        "ups": {"enabled": switched_on(c, "ups"), "host": ups.get("host", ""),
                "port": ups.get("port", 3493), "name": ups.get("name", "")},
    }


@app.get("/api/setup")
async def api_setup_get(request: Request):
    _check_pin(request)
    return _setup_view(_tv_arg(request))


def _theme_from(t: dict) -> dict:
    out = {}
    for k in ("accent", "background"):
        v = str((t or {}).get(k) or "").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", v):
            raise HTTPException(400, "Pick a colour")
        out[k] = v
    return out


async def _save_tv_settings(tid: str, b: dict):
    """The per-TV cards (Screen and timers, Look and colours, Home screen rows, the TV's name)."""
    vals: dict = {}
    drop: tuple = ()
    if "general" in b:
        g = b["general"]
        vals.update({"screen_edges": _int(g.get("screen_edges", 0), "Screen edges", 0, 10),
                     "preview_volume": _int(g.get("preview_volume", 0), "Preview volume", 0, 100),
                     "standby": bool(g.get("standby", True)),
                     "idle_minutes": _int(g.get("idle_minutes", 10), "Idle minutes", 1, 240),
                     "quiet_hours": {"enabled": bool(g.get("quiet_enabled", True)),
                                     "start": _hhmm(g.get("quiet_start"), "Quiet hours start"),
                                     "end": _hhmm(g.get("quiet_end"), "Quiet hours end")}})
    if "theme" in b:
        if (b["theme"] or {}).get("follow_main"):
            drop = ("theme",)
        else:
            vals["theme"] = _theme_from(b["theme"])
    if "rows" in b:
        vals["rows"] = {r: bool((b["rows"] or {}).get(r)) for r in tvs.ROWS}
        if "order" in (b["rows"] or {}):
            vals["order"] = tvs.clean_order(b["rows"]["order"])
    if "tvname" in b:
        name = str((b["tvname"] or {}).get("name") or "").strip()[:40]
        if not name:
            raise HTTPException(400, "Give the TV a name")
        vals["name"] = name
    try:
        await asyncio.to_thread(settings.save_tv, tid, vals, drop)
    except OSError as e:
        raise HTTPException(500, f"Couldn't save the settings file ({e.strerror}).")


@app.post("/api/setup")
async def api_setup_save(request: Request):
    _check_pin(request)
    b = await request.json()
    tid = _tv_arg(request)
    if tid:
        # A TV is picked: the per-TV cards go to that TV; the shared cards (Plex, Frigate...) still
        # save below as normal.
        mine = {k: b.pop(k) for k in ("general", "theme", "rows", "tvname") if k in b}
        if mine:
            await _save_tv_settings(tid, mine)
    ch: dict = {}
    if "rows" in b:
        # Main (what a browser shows): the same switches and order as a TV, kept as home_rows / home_order.
        r_ = b["rows"] or {}
        ch.setdefault("general", {}).update({"home_order": tvs.clean_order(r_.get("order")),
                                             "home_rows": {r: bool(r_.get(r)) for r in tvs.ROWS}})
    if "general" in b:
        g = b["general"]
        ch.setdefault("general", {}).update({
            "idle_minutes": _int(g.get("idle_minutes", 10), "Idle minutes", 1, 240),
            "drift_seconds": _int(g.get("drift_seconds", 120), "Drift seconds", 10, 3600),
            "screen_edges": _int(g.get("screen_edges", 0), "Screen edges", 0, 10),
            "preview_volume": _int(g.get("preview_volume", 0), "Preview volume", 0, 100),
            "quiet_hours": {"enabled": bool(g.get("quiet_enabled", True)),
                            "start": _hhmm(g.get("quiet_start"), "Quiet hours start"),
                            "end": _hhmm(g.get("quiet_end"), "Quiet hours end")},
        })
    if "theme" in b:
        ch["theme"] = _theme_from(b["theme"])
    if "tmdb" in b:
        new_key = _clean_key((b["tmdb"] or {}).get("new_key"))
        if new_key:
            ch.setdefault("secrets", {})["tmdb"] = new_key
    if "location" in b:
        l = b["location"]
        lat, lon = str(l.get("lat", "")).strip(), str(l.get("lon", "")).strip()
        try:
            lat_v = round(float(lat), 2) if lat else ""
            lon_v = round(float(lon), 2) if lon else ""
        except ValueError:
            raise HTTPException(400, "Latitude and longitude must be numbers (use Find to look them up)")
        ch["location"] = {"enabled": bool(l.get("enabled")), "name": str(l.get("name", "")).strip(),
                          "lat": lat_v, "lon": lon_v}
    if "frigate" in b:
        f = b["frigate"]
        cams = [str(x).strip() for x in (f.get("cameras") or []) if str(x).strip()]
        ch["frigate"] = {"enabled": bool(f.get("enabled")), "url": _clean_url(f.get("url")),
                         "standby_stream": str(f.get("standby_stream") or "birdseye").strip(),
                         "cameras": cams}
        ch["alerts"] = {"enabled": bool(f.get("alerts", True)), "require_zone": bool(f.get("require_zone"))}
    for name in ("seerr", "plex", "jellyfin"):
        if name in b:
            ch[name] = {"enabled": bool(b[name].get("enabled")), "url": _clean_url(b[name].get("url"))}
            if name == "jellyfin":
                ch[name]["user"] = str(b[name].get("user") or "").strip()
            new_key = _clean_key(b[name].get("new_key"))
            if new_key:
                ch.setdefault("secrets", {})[name] = new_key
    if "tunarr" in b:
        ch["tunarr"] = {"enabled": bool(b["tunarr"].get("enabled")), "url": _clean_url(b["tunarr"].get("url"))}
    if "ups" in b:
        u = b["ups"]
        ch["ups"] = {"enabled": bool(u.get("enabled")), "host": str(u.get("host", "")).strip(),
                     "port": _int(u.get("port") or 3493, "UPS port", 1, 65535),
                     "name": str(u.get("name", "")).strip()}
    if ch:
        try:
            await asyncio.to_thread(settings.save, ch)
        except OSError as e:
            raise HTTPException(500, f"Couldn't save the settings file ({e.strerror}). "
                                     "Is the config folder mounted read-only in docker-compose.yml?")
    _cache.clear()   # so the TV sees the change straight away
    return _setup_view(tid)


async def _try_get(url: str, **kw):
    async with httpx.AsyncClient(timeout=6, follow_redirects=True) as c:
        return await c.get(url, **kw)


def _why(e: Exception, what: str, url: str) -> str:
    if isinstance(e, httpx.ConnectError):
        return f"Couldn't connect to {url}. Check the address and port, and that {what} is running."
    if isinstance(e, httpx.TimeoutException):
        return f"{url} didn't answer in time. Is that the right address?"
    return f"Couldn't reach {what}: {type(e).__name__}"


US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}


async def _find_town(q: str) -> list:
    """Look up a town for the weather. The lookup service only understands a bare town name, so
    "Springfield IL", "Springfield, IL" and "Springfield Illinois" are split into the town and a hint
    (state or country) that's used to put the right Springfield first."""
    words = q.replace(",", " ").split()
    for cut in range(len(words), 0, -1):          # try "Springfield IL", then "Springfield"
        name, hint = " ".join(words[:cut]), " ".join(words[cut:])
        r = await _try_get("https://geocoding-api.open-meteo.com/v1/search",
                           params={"name": name, "count": 10, "language": "en"})
        found = r.json().get("results") or []
        if not found:
            continue
        hint_full = US_STATES.get(hint.upper(), hint).lower()
        if hint_full:
            matches = [p for p in found if hint_full in f"{p.get('admin1', '')} {p.get('country', '')} "
                                                       f"{p.get('country_code', '')}".lower()]
            found = matches or found
        return [{"name": p.get("name", ""), "area": ", ".join(x for x in (p.get("admin1"), p.get("country")) if x),
                 "lat": round(p["latitude"], 2), "lon": round(p["longitude"], 2)} for p in found[:5]]
    return []


@app.post("/api/setup/test/{name}")
async def api_setup_test(name: str, request: Request):
    """Try the settings typed on the page (before saving). Returns {ok, message, ...}."""
    _check_pin(request)
    b = await request.json()
    try:
        if name == "frigate":
            url = _clean_url(b.get("url"))
            r = await _try_get(f"{url}/api/config")
            cams = sorted((r.json().get("cameras") or {}).keys())
            bird = (r.json().get("birdseye") or {})
            note = "" if bird.get("restream") else " Birdseye restream is off, so the TV will show snapshots instead of live video."
            return {"ok": True, "cameras": cams,
                    "message": f"Found Frigate with {len(cams)} camera(s): {', '.join(cams) or 'none'}.{note}"}
        if name == "seerr":
            url = _clean_url(b.get("url"))
            key = _clean_key(b.get("new_key")) or secret("seerr")
            if not key:
                return {"ok": False, "message": "Paste the API key from Seerr > Settings > General first."}
            r = await _try_get(f"{url}/api/v1/request?take=1", headers={"X-Api-Key": key})
            if r.status_code in (401, 403):
                return {"ok": False, "message": "Seerr answered, but it rejected that API key."}
            r.raise_for_status()
            return {"ok": True, "message": "Seerr answered and the API key works."}
        if name == "plex":
            url = _clean_url(b.get("url"))
            token = _clean_key(b.get("new_key")) or secret("plex")
            if not token:
                return {"ok": False, "message": "Paste your Plex token first."}
            r = await _try_get(f"{url}/library/sections", params={"X-Plex-Token": token},
                               headers={"Accept": "application/json"})
            if r.status_code == 401:
                return {"ok": False, "message": "Plex answered, but it rejected that token."}
            r.raise_for_status()
            libs = [d.get("title", "") for d in r.json().get("MediaContainer", {}).get("Directory", [])]
            return {"ok": True, "message": f"Plex works. Libraries: {', '.join(libs) or 'none'}."}
        if name == "jellyfin":
            url = _clean_url(b.get("url"))
            key = _clean_key(b.get("new_key")) or secret("jellyfin")
            if not key:
                return {"ok": False, "message": "Paste an API key from Jellyfin > Dashboard > API Keys first."}
            try:
                info = await _jf("/System/Info", url=url, key=key)
                users = await _jf("/Users", url=url, key=key)
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (401, 403):
                    return {"ok": False, "message": "Jellyfin answered, but it rejected that API key."}
                raise
            names = [u.get("Name", "") for u in users]
            want = str(b.get("user") or "")
            picked = _jf_pick_user(users, want)
            if want and not picked:
                return {"ok": False, "message": f"No Jellyfin user called {want}. Users: {', '.join(names)}."}
            return {"ok": True, "message": f"Jellyfin works ({info.get('ServerName', 'server')}, version "
                                           f"{info.get('Version', '?')}). Showing rows for {picked.get('Name') if picked else 'nobody'}."}
        if name == "tunarr":
            url = _clean_url(b.get("url"))
            r = await _try_get(f"{url}/api/channels.m3u")
            r.raise_for_status()
            chans = _parse_m3u(r.text)
            return {"ok": True, "message": f"Tunarr works with {len(chans)} channel(s)."
                                           + ("" if chans else " Make a channel in Tunarr first.")}
        if name == "ups":
            host = str(b.get("host", "")).strip()
            port = _int(b.get("port") or 3493, "UPS port", 1, 65535)
            if not host:
                return {"ok": False, "message": "Type the address of the computer running NUT."}
            u = await _nut(host, port, str(b.get("name", "")).strip())
            if not u:
                return {"ok": False, "message": f"No UPS answered at {host}:{port}. NUT must allow "
                                                "connections from this server (LISTEN 0.0.0.0 in upsd.conf)."}
            return {"ok": True, "message": f"UPS found: {u['charge']}% charged"
                                           + (", on battery" if u["on_battery"] else ", on mains power") + "."}
        if name == "tmdb":
            key = _clean_key(b.get("new_key")) or secret("tmdb")
            if not key:
                return {"ok": False, "message": "Paste your TMDB API key first."}
            try:
                await _tmdb("/movie/550/videos", key=key)     # any movie will do
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 401:
                    return {"ok": False, "message": "TMDB says that key isn't valid. Copy it again from "
                                                    "themoviedb.org > Settings > API."}
                raise
            return {"ok": True, "message": "Works. Press Save, and the Suggested rows get trailers."}
        if name == "location":
            q = str(b.get("name", "")).strip()
            if not q:
                return {"ok": False, "message": "Type a town or city first."}
            places = await _find_town(q)
            if not places:
                return {"ok": False, "message": f"Couldn't find {q}. Check the spelling, or try the nearest bigger town."}
            return {"ok": True, "places": places, "message": "Pick your town below."}
    except HTTPException:
        raise
    except httpx.HTTPStatusError as e:
        return {"ok": False, "message": f"It answered with error {e.response.status_code}. Is that the right address?"}
    except (ValueError, KeyError, AttributeError, TypeError):
        return {"ok": False, "message": "Something answered, but it isn't the app we expected. Check the port."}
    except Exception as e:
        if name == "location":
            return {"ok": False, "message": "Couldn't reach the weather service to look up towns. "
                                            "Type the latitude and longitude instead."}
        return {"ok": False, "message": _why(e, name.capitalize(), str(b.get("url") or b.get("host") or ""))}
    raise HTTPException(404, "Unknown app")


@app.get("/setup")
async def setup_page():
    return FileResponse(STATIC / "setup.html", headers={"Cache-Control": "no-cache"})


# ---------- APK download + dashboard ----------

@app.get("/ramblebase.apk")
async def apk():
    if not APK_PATH.exists():
        raise HTTPException(404, "APK not built yet")
    return FileResponse(APK_PATH, media_type="application/vnd.android.package-archive",
                        filename="ramblebase.apk", headers={"Cache-Control": "no-store"})


# Settings changes reach a TV only when you press Push on the settings page, so a TV never redraws
# itself while you're still clicking around. "push" is the time of the last push for this TV (or all).
_push: dict = {"all": 0.0}


@app.get("/api/version")
async def api_version(stick: str = ""):
    """version: changes when the dashboard's own files change (after an update), and the TV reloads.
    push: changes when Push is pressed for this TV, and the TV quietly picks up its new settings."""
    stamp = max(f.stat().st_mtime for f in STATIC.rglob("*") if f.is_file())
    sid = tvs.clean_id(stick)
    return {"version": str(int(stamp)), "push": str(max(_push["all"], _push.get(sid, 0.0) if sid else 0.0))}


@app.post("/api/setup/push")
async def api_setup_push(request: Request):
    """Send the saved settings to one TV (?tv=ID), or to every TV and browser (no tv)."""
    _check_pin(request)
    tid = _tv_arg(request)
    _push[tid or "all"] = time.time()
    _cache.clear()
    return {"ok": True}


@app.get("/healthz")
async def healthz():
    return JSONResponse({"ok": True})


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
