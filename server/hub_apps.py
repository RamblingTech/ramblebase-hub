"""Live stats for homelab apps, Heimdall-style: a few labelled numbers on each tile.

Each fetch_<app>(item, sec) returns a card:
    {"status": "good" | "warn" | "bad", "stats": [{"label": "Missing", "value": "7"}, ...], "lines": [...]}
  item = the tile's saved settings (url, username, ...); keys/passwords come from _s(item, sec, "api_key").
Register new ones in APPS at the bottom, and give the app fields + stats=True in hub_catalog.py.
"""
import asyncio
import re
import time

import httpx

import hub


# ---------- helpers ----------

def _s(item: dict, sec: dict | None, key: str) -> str:
    """A key or password: the one typed on the settings page (for Test), else the saved one."""
    return ((sec or {}).get(key) or hub.secret(item["id"], key) or "").strip()


def _client(item: dict, **kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=item["url"].rstrip("/"), timeout=8, follow_redirects=True,
                             verify=hub._ctx(bool(item.get("verify_ssl"))), **kw)


def _ok(r: httpx.Response, what: str = "API key") -> httpx.Response:
    if r.status_code in (401, 403):
        raise PermissionError(f"It answered, but rejected the {what}.")
    r.raise_for_status()
    return r


def S(label: str, value) -> dict:
    return {"label": label, "value": str(value)}


def _n(v) -> str:
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return str(v if v is not None else "?")


def _speed(bps) -> str:
    b = float(bps or 0)
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if b < 1024 or unit == "GB/s":
            return f"{b:.0f} {unit}" if unit in ("B/s", "KB/s") else f"{b:.1f} {unit}"
        b /= 1024


def _need(value: str, what: str):
    if not value:
        raise ValueError(f"Needs the {what}")


# ---------- Sonarr, Radarr, Lidarr, Readarr ----------

ARR_VERSION = {"sonarr": "v3", "radarr": "v3", "lidarr": "v1", "readarr": "v1"}


async def _arr_total(c, path: str) -> int:
    j = _ok(await c.get(path, params={"pageSize": 1})).json()
    return int(j.get("totalRecords", 0)) if isinstance(j, dict) else len(j)


async def fetch_arr(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > General)")
    v = ARR_VERSION[item["app"]]
    async with _client(item, headers={"X-Api-Key": key}) as c:
        try:
            missing = await _arr_total(c, f"/api/{v}/wanted/missing")
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404 or item["app"] != "radarr":
                raise
            # Older Radarr has no "wanted" list: count monitored movies without a file.
            movies = _ok(await c.get("/api/v3/movie")).json()
            missing = sum(1 for m in movies if m.get("monitored") and not m.get("hasFile") and m.get("isAvailable"))
        queue = await _arr_total(c, f"/api/{v}/queue")
        health = _ok(await c.get(f"/api/{v}/health")).json()
    errors = [h for h in health if h.get("type") == "error"]
    warns = [h for h in health if h.get("type") == "warning"]
    return {"status": "bad" if errors else "warn" if warns else "good",
            "stats": [S("Missing", _n(missing)), S("Queue", _n(queue))],
            "lines": [(errors or warns)[0].get("message", "")] if errors or warns else []}


async def fetch_prowlarr(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > General)")
    async with _client(item, headers={"X-Api-Key": key}) as c:
        idx = _ok(await c.get("/api/v1/indexer")).json()
        failing = _ok(await c.get("/api/v1/indexerstatus")).json()
    enabled = sum(1 for i in idx if i.get("enable"))
    return {"status": "warn" if failing else "good",
            "stats": [S("Enabled", f"{enabled} / {len(idx)}"), S("Failing", len(failing))]}


async def fetch_bazarr(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > General)")
    async with _client(item, headers={"X-API-KEY": key}) as c:
        b = _ok(await c.get("/api/badges")).json()
    return {"status": "good", "stats": [S("Episodes wanted", _n(b.get("episodes", 0))),
                                        S("Movies wanted", _n(b.get("movies", 0)))]}


# ---------- DNS blockers ----------

async def fetch_adguard(item, sec=None):
    auth = (item.get("username") or "", _s(item, sec, "password"))
    async with _client(item, auth=auth if auth[0] else None) as c:
        st = _ok(await c.get("/control/stats"), "username or password").json()
        on = _ok(await c.get("/control/status"), "username or password").json().get("protection_enabled", True)
    q, b = st.get("num_dns_queries", 0), st.get("num_blocked_filtering", 0)
    return {"status": "good" if on else "warn",
            "stats": [S("Queries", _n(q)), S("Blocked", _n(b)), S("Blocked %", f"{(100 * b / q if q else 0):.1f}%")],
            "lines": [] if on else ["Protection is switched off"]}


_PIHOLE_SID: dict = {}   # Pi-hole limits logins, so the session is kept and reused


async def fetch_pihole(item, sec=None):
    pw = _s(item, sec, "password")
    async with _client(item) as c:
        r = await c.get("/api/stats/summary", headers={"X-FTL-SID": _PIHOLE_SID.get(item["id"], "")})
        if r.status_code == 404:
            # Pi-hole 5
            j = _ok(await c.get("/admin/api.php", params={"summaryRaw": "", "auth": pw}), "password").json()
            if not j or "dns_queries_today" not in j:
                raise PermissionError("Pi-hole answered, but rejected the password (Pi-hole 5: use the API token).")
            q, b = j.get("dns_queries_today", 0), j.get("ads_blocked_today", 0)
            on = j.get("status", "enabled") == "enabled"
            pct = float(j.get("ads_percentage_today") or 0)
        else:
            if r.status_code == 401:
                a = await c.post("/api/auth", json={"password": pw})
                sess = (a.json() or {}).get("session") or {}
                if not sess.get("valid"):
                    raise PermissionError("Pi-hole answered, but rejected the password.")
                _PIHOLE_SID[item["id"]] = sess.get("sid") or ""
                r = await c.get("/api/stats/summary", headers={"X-FTL-SID": _PIHOLE_SID[item["id"]]})
            j = _ok(r, "password").json()
            qs = j.get("queries") or {}
            q, b, pct = qs.get("total", 0), qs.get("blocked", 0), float(qs.get("percent_blocked") or 0)
            bl = await c.get("/api/dns/blocking", headers={"X-FTL-SID": _PIHOLE_SID.get(item["id"], "")})
            on = bl.status_code != 200 or bl.json().get("blocking", "enabled") == "enabled"
    return {"status": "good" if on else "warn",
            "stats": [S("Queries", _n(q)), S("Blocked", _n(b)), S("Blocked %", f"{pct:.1f}%")],
            "lines": [] if on else ["Blocking is switched off"]}


async def fetch_technitium(item, sec=None):
    tok = _s(item, sec, "api_key")
    _need(tok, "API token")
    async with _client(item) as c:
        j = _ok(await c.get("/api/dashboard/stats/get", params={"token": tok, "type": "LastDay"})).json()
    if j.get("status") != "ok":
        raise PermissionError("Technitium answered, but rejected the token.")
    st = (j.get("response") or {}).get("stats") or {}
    q, b = st.get("totalQueries", 0), st.get("totalBlocked", 0)
    return {"status": "good", "stats": [S("Queries", _n(q)), S("Blocked", _n(b)),
                                        S("Blocked %", f"{(100 * b / q if q else 0):.1f}%")]}


# ---------- downloaders ----------

LEECH = {"downloading", "stalledDL", "metaDL", "forcedDL", "queuedDL", "checkingDL", "forcedMetaDL"}
SEED = {"uploading", "stalledUP", "forcedUP", "queuedUP", "checkingUP"}


async def fetch_qbittorrent(item, sec=None):
    async with _client(item, headers={"Referer": item["url"]}) as c:
        r = await c.get("/api/v2/transfer/info")
        if r.status_code in (401, 403):
            login = await c.post("/api/v2/auth/login", data={"username": item.get("username") or "",
                                                              "password": _s(item, sec, "password")})
            if login.status_code == 403:
                raise PermissionError("qBittorrent has blocked this server's IP for too many wrong logins.")
            if "ok" not in login.text.lower():
                raise PermissionError("qBittorrent answered, but rejected the username or password.")
            r = await c.get("/api/v2/transfer/info")
        t = _ok(r, "username or password").json()
        torrents = _ok(await c.get("/api/v2/torrents/info")).json()
    leech = sum(1 for x in torrents if x.get("state") in LEECH)
    seed = sum(1 for x in torrents if x.get("state") in SEED)
    return {"status": "good", "stats": [S("Leech", leech), S("Seed", seed),
                                        S("Down", _speed(t.get("dl_info_speed"))), S("Up", _speed(t.get("up_info_speed")))]}


async def fetch_transmission(item, sec=None):
    user = item.get("username") or ""
    async with _client(item, auth=(user, _s(item, sec, "password")) if user else None) as c:
        path = "/transmission/rpc"
        body = {"method": "session-stats"}
        r = await c.post(path, json=body)
        if r.status_code == 409:   # Transmission hands out a session id on the first call
            r = await c.post(path, json=body, headers={"X-Transmission-Session-Id": r.headers.get("X-Transmission-Session-Id", "")})
        a = (_ok(r, "username or password").json() or {}).get("arguments") or {}
    return {"status": "good", "stats": [S("Active", a.get("activeTorrentCount", 0)), S("Total", a.get("torrentCount", 0)),
                                        S("Down", _speed(a.get("downloadSpeed"))), S("Up", _speed(a.get("uploadSpeed")))]}


async def fetch_sabnzbd(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Config > General)")
    async with _client(item) as c:
        j = _ok(await c.get("/api", params={"mode": "queue", "output": "json", "apikey": key})).json()
    if j.get("error"):
        raise PermissionError(f"SABnzbd: {j['error']}")
    q = j.get("queue") or {}
    paused = bool(q.get("paused"))
    return {"status": "warn" if paused else "good",
            "stats": [S("Queue", q.get("noofslots", 0)), S("Speed", _speed(float(q.get("kbpersec") or 0) * 1024)),
                      S("Left", q.get("timeleft", "0:00:00"))],
            "lines": ["Paused"] if paused else []}


# ---------- media ----------

async def fetch_plex(item, sec=None):
    tok = _s(item, sec, "api_key")
    _need(tok, "Plex token")
    async with _client(item, headers={"Accept": "application/json"}, params={"X-Plex-Token": tok}) as c:
        secs = _ok(await c.get("/library/sections"), "token").json()["MediaContainer"].get("Directory", [])

        async def count(key):
            r = await c.get(f"/library/sections/{key}/all",
                            params={"X-Plex-Container-Start": 0, "X-Plex-Container-Size": 0})
            return _ok(r).json()["MediaContainer"].get("totalSize", 0)
        movies = sum(await asyncio.gather(*[count(s["key"]) for s in secs if s.get("type") == "movie"]))
        shows = sum(await asyncio.gather(*[count(s["key"]) for s in secs if s.get("type") == "show"]))
        playing = _ok(await c.get("/status/sessions")).json()["MediaContainer"].get("size", 0)
    return {"status": "good", "stats": [S("Movies", _n(movies)), S("TV shows", _n(shows)), S("Playing", playing)]}


async def fetch_jellyfin(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key")
    pre = "/emby" if item["app"] == "emby" else ""
    headers = {"X-Emby-Token": key, "Authorization": f'MediaBrowser Token="{key}"'}
    async with _client(item, headers=headers) as c:
        n = _ok(await c.get(f"{pre}/Items/Counts")).json()
        sessions = _ok(await c.get(f"{pre}/Sessions")).json()
    playing = sum(1 for s in sessions if s.get("NowPlayingItem"))
    return {"status": "good", "stats": [S("Movies", _n(n.get("MovieCount", 0))), S("Shows", _n(n.get("SeriesCount", 0))),
                                        S("Episodes", _n(n.get("EpisodeCount", 0))), S("Playing", playing)]}


async def fetch_tautulli(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > Web Interface)")
    async with _client(item) as c:
        j = _ok(await c.get("/api/v2", params={"apikey": key, "cmd": "get_activity"})).json()
    resp = j.get("response") or {}
    if resp.get("result") != "success":
        raise PermissionError(f"Tautulli: {resp.get('message') or 'rejected the API key'}")
    d = resp.get("data") or {}
    return {"status": "good", "stats": [S("Streams", d.get("stream_count", 0)),
                                        S("Transcoding", d.get("stream_count_transcode", 0)),
                                        S("Bandwidth", f"{float(d.get('total_bandwidth') or 0) / 1000:.1f} Mbps")]}


async def fetch_seerr(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > General)")
    async with _client(item, headers={"X-Api-Key": key}) as c:
        r = _ok(await c.get("/api/v1/request/count")).json()
        i = _ok(await c.get("/api/v1/issue/count")).json()
    return {"status": "good", "stats": [S("Pending", r.get("pending", 0)), S("Processing", r.get("processing", 0)),
                                        S("Available", _n(r.get("available", 0))), S("Issues", i.get("open", 0))]}


async def fetch_immich(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (from an admin account)")
    async with _client(item, headers={"x-api-key": key}) as c:
        j = _ok(await c.get("/api/server/statistics")).json()
    return {"status": "good", "stats": [S("Photos", _n(j.get("photos", 0))), S("Videos", _n(j.get("videos", 0))),
                                        S("Storage", hub._gb(j.get("usage", 0)))]}


# ---------- monitoring ----------

async def fetch_uptimekuma(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > API Keys)")
    async with _client(item, auth=("", key)) as c:
        text = _ok(await c.get("/metrics")).text
    up = down = other = 0
    for m in re.finditer(r'^monitor_status\{[^}]*\}\s+(\d+)', text, re.M):
        v = int(m.group(1))
        up += v == 1
        down += v == 0
        other += v not in (0, 1)
    return {"status": "bad" if down else "good",
            "stats": [S("Up", up), S("Down", down), S("Paused / other", other)], "detail": True}


async def detail_uptimekuma(item):
    async with _client(item, auth=("", hub.secret(item["id"], "api_key"))) as c:
        text = _ok(await c.get("/metrics")).text
    rows = []
    for m in re.finditer(r'^monitor_status\{([^}]*)\}\s+(\d+)', text, re.M):
        labels = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        v = int(m.group(2))
        rows.append({"status": "good" if v == 1 else "bad" if v == 0 else "off",
                     "cells": [labels.get("monitor_name", ""), {1: "Up", 0: "Down", 2: "Pending", 3: "Maintenance"}.get(v, "?"),
                               labels.get("monitor_type", ""), labels.get("monitor_hostname") or labels.get("monitor_url", "")]})
    rows.sort(key=lambda r: (r["status"] != "bad", r["cells"][0].lower()))
    return [{"title": "Monitors", "columns": ["Monitor", "Status", "Type", "Checks"], "rows": rows}]


async def fetch_glances(item, sec=None):
    async with _client(item) as c:
        r = await c.get("/api/4/quicklook")
        if r.status_code == 404:
            r = await c.get("/api/3/quicklook")
        q = _ok(r).json()
    cpu, mem = round(q.get("cpu") or 0), round(q.get("mem") or 0)
    return {"status": "warn" if cpu >= 90 or mem >= 90 else "good",
            "stats": [S("CPU", f"{cpu}%"), S("RAM", f"{mem}%"), S("Swap", f"{round(q.get('swap') or 0)}%")]}


async def fetch_scrutiny(item, sec=None):
    async with _client(item) as c:
        j = _ok(await c.get("/api/summary")).json()
    disks = ((j.get("data") or {}).get("summary") or {}).values()
    failed = [d for d in disks if (d.get("device") or {}).get("device_status", 0) != 0]
    temps = [(d.get("smart") or {}).get("temp") for d in disks if (d.get("smart") or {}).get("temp")]
    return {"status": "bad" if failed else "good",
            "stats": [S("Disks", len(list(disks))), S("Failing", len(failed)), S("Hottest", f"{max(temps)}°C" if temps else "?")]}


async def fetch_portainer(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "access token (My account > Access tokens)")
    async with _client(item, headers={"X-API-Key": key}) as c:
        envs = _ok(await c.get("/api/endpoints")).json()
    run = stop = sick = 0
    for e in envs:
        snap = (e.get("Snapshots") or [{}])[-1]
        run += snap.get("RunningContainerCount", 0)
        stop += snap.get("StoppedContainerCount", 0)
        sick += snap.get("UnhealthyContainerCount", 0)
    return {"status": "warn" if sick else "good",
            "stats": [S("Running", run), S("Stopped", stop), S("Unhealthy", sick), S("Environments", len(envs))]}


async def fetch_grafana(item, sec=None):
    key = _s(item, sec, "api_key")
    async with _client(item) as c:
        h = _ok(await c.get("/api/health")).json()          # needs no key
        stats = [S("Version", h.get("version", "?"))]
        status = "good" if h.get("database") == "ok" else "bad"
        lines = [] if status == "good" else ["Grafana can't reach its database"]
        if key:
            auth = {"Authorization": f"Bearer {key}"}
            dash = _ok(await c.get("/api/search", params={"type": "dash-db", "limit": 5000}, headers=auth), "token").json()
            r = await c.get("/api/alertmanager/grafana/api/v2/alerts",
                            params={"active": "true", "silenced": "false", "inhibited": "false"}, headers=auth)
            firing = len(_ok(r, "token").json()) if r.status_code != 404 else 0
            stats = [S("Firing", firing), S("Dashboards", len(dash))] + stats
            if firing and status == "good":
                status = "bad"
        else:
            lines.append("Add a service account token to see alerts and dashboards")
    return {"status": status, "stats": stats, "lines": lines}


# ---------- smart home and cameras ----------

async def fetch_homeassistant(item, sec=None):
    tok = _s(item, sec, "api_key")
    _need(tok, "long-lived access token (your profile > Security)")
    wanted = [e.strip() for e in str(item.get("entities") or "").split(",") if e.strip()][:4]
    async with _client(item, headers={"Authorization": f"Bearer {tok}"}) as c:
        _ok(await c.get("/api/"), "token")
        if wanted:
            stats = []
            for eid in wanted:
                r = await c.get(f"/api/states/{eid}")
                if r.status_code == 404:
                    stats.append(S(eid, "not found"))
                    continue
                st = _ok(r).json()
                attrs = st.get("attributes") or {}
                stats.append(S(attrs.get("friendly_name") or eid,
                               f"{st.get('state')}{(' ' + attrs['unit_of_measurement']) if attrs.get('unit_of_measurement') else ''}"))
            return {"status": "good", "stats": stats}
        states = _ok(await c.get("/api/states")).json()
    unavailable = sum(1 for s in states if s.get("state") == "unavailable")
    return {"status": "good", "stats": [S("Entities", _n(len(states))), S("Unavailable", unavailable)],
            "lines": ["Tip: list entities on the settings page to show their values here"]}


async def fetch_frigate(item, sec=None):
    async with _client(item) as c:
        r = await c.get("/api/stats")
        if r.status_code in (401, 403):
            # The login port (8971): log in, Frigate hands back a cookie, then try again.
            user, pw = item.get("username") or "", _s(item, sec, "password")
            if not user or not pw:
                raise PermissionError("That's Frigate's login port (8971). Use http://FRIGATE-IP:5000 instead: "
                                      "same numbers, no password needed.")
            login = await c.post("/api/login", json={"user": user, "password": pw})
            if login.status_code not in (200, 204):
                raise PermissionError("Frigate answered, but rejected the username or password.")
            r = await c.get("/api/stats")
        st = _ok(r, "login").json()
    cams = st.get("cameras") or {}
    live = sum(1 for v in cams.values() if (v.get("camera_fps") or 0) > 0)
    dets = [d.get("inference_speed") for d in (st.get("detectors") or {}).values() if d.get("inference_speed")]
    up = (st.get("service") or {}).get("uptime", 0)
    return {"status": "warn" if live < len(cams) else "good",
            "stats": [S("Cameras", f"{live} / {len(cams)}"), S("Detector", f"{round(min(dets))} ms" if dets else "?"),
                      S("Up for", hub._uptime(up))]}


# ---------- network ----------

async def fetch_unifi(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (UniFi Network > Settings > Control Plane > Integrations)")
    async with _client(item, headers={"X-API-KEY": key, "Accept": "application/json"}) as c:
        base = "/proxy/network/integration/v1"
        r = await c.get(f"{base}/sites")
        if r.status_code == 404:          # self-hosted Network app (not a UniFi console)
            base = "/integration/v1"
            r = await c.get(f"{base}/sites")
        sites = _ok(r).json().get("data") or []
        if not sites:
            raise ValueError("UniFi answered but has no sites")
        want = str(item.get("site") or "").lower()
        site = next((s for s in sites if want and want in (s.get("name", "").lower(), s.get("internalReference", "").lower())), sites[0])
        devs = _ok(await c.get(f"{base}/sites/{site['id']}/devices", params={"limit": 200})).json()
        clients = _ok(await c.get(f"{base}/sites/{site['id']}/clients", params={"limit": 1})).json()
    dl = devs.get("data") or []
    online = sum(1 for d in dl if str(d.get("state", "")).upper() == "ONLINE")
    return {"status": "warn" if online < len(dl) else "good",
            "stats": [S("Devices", f"{online} / {len(dl)}"), S("Clients", _n(clients.get("totalCount", 0)))]}


async def fetch_opnsense(item, sec=None):
    key, secret = item.get("api_key_id") or "", _s(item, sec, "api_secret")
    _need(key and secret, "API key and secret (System > Access > Users > your user > API keys)")
    async with _client(item, auth=(key, secret)) as c:
        gw = _ok(await c.get("/api/routes/gateway/status"), "API key and secret").json()
        fw = await c.get("/api/core/firmware/status")
    items = gw.get("items") or []
    online = [g for g in items if str(g.get("status_translated", "")).lower() == "online"]
    stats = [S("Gateways", f"{len(online)} / {len(items)}")]
    lines = [f"Down: {', '.join(g.get('name', '') for g in items if g not in online)}"] if len(online) < len(items) else []
    updates = None
    if fw.status_code == 200:
        f = fw.json()
        updates = f.get("status") in ("update", "upgrade")
        stats.append(S("Updates", "Waiting" if updates else "None"))
    return {"status": "bad" if len(online) < len(items) else "warn" if updates else "good",
            "stats": stats, "lines": lines}


def _short_uptime(u) -> str:
    """'12 Days 03 Hours 10 Minutes' (or seconds) -> '12d 3h'."""
    if isinstance(u, (int, float)):
        return hub._uptime(u)
    parts = dict((unit[0].lower(), int(n)) for n, unit in re.findall(r"(\d+)\s*(day|hour|min)", str(u), re.I))
    if not parts:
        return str(u or "?")
    return f"{parts['d']}d {parts.get('h', 0)}h" if parts.get("d") else f"{parts.get('h', 0)}h {parts.get('m', 0)}m"


async def fetch_pfsense(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key from the REST API package (System > REST API > Keys)")
    async with _client(item, headers={"X-API-Key": key}) as c:
        r = await c.get("/api/v2/status/system")
        if r.status_code == 404:
            raise ValueError("pfSense answered, but the REST API package isn't installed (or is v1). See the help text.")
        st = (_ok(r).json().get("data") or {})
        gws = (_ok(await c.get("/api/v2/status/gateways")).json().get("data") or [])
    online = [g for g in gws if str(g.get("status", "")).lower() in ("online", "none")]
    cpu, mem = round(float(st.get("cpu_usage") or 0)), round(float(st.get("mem_usage") or 0))
    return {"status": "bad" if len(online) < len(gws) else "warn" if cpu >= 90 or mem >= 90 else "good",
            "stats": [S("CPU", f"{cpu}%"), S("RAM", f"{mem}%"), S("Gateways", f"{len(online)} / {len(gws)}"),
                      S("Up for", _short_uptime(st.get("uptime")))],
            "lines": [f"Down: {', '.join(g.get('name', '') for g in gws if g not in online)}"] if len(online) < len(gws) else []}


# ---------- 3D printers ----------

async def fetch_octoprint(item, sec=None):
    key = _s(item, sec, "api_key")
    _need(key, "API key (Settings > Application Keys)")
    async with _client(item, headers={"X-Api-Key": key}) as c:
        job = _ok(await c.get("/api/job")).json()
        pr = await c.get("/api/printer", params={"exclude": "sd,state"})
    temps = pr.json().get("temperature", {}) if pr.status_code == 200 else {}
    state = job.get("state", "")
    prog = (job.get("progress") or {}).get("completion")
    left = (job.get("progress") or {}).get("printTimeLeft")
    stats = [S("State", state.split(" ")[0] or "?")]
    if prog is not None and "Printing" in state:
        stats += [S("Done", f"{round(prog)}%"), S("Left", hub._uptime(left) if left else "?")]
    if temps.get("tool0"):
        stats.append(S("Nozzle", f"{round(temps['tool0'].get('actual') or 0)}°"))
    if temps.get("bed") and len(stats) < 4:
        stats.append(S("Bed", f"{round(temps['bed'].get('actual') or 0)}°"))
    return {"status": "bad" if "Error" in state or "Offline" in state else "good", "stats": stats[:4]}


async def fetch_moonraker(item, sec=None):
    async with _client(item) as c:
        j = _ok(await c.get("/printer/objects/query?print_stats&display_status&extruder&heater_bed")).json()
    s = (j.get("result") or {}).get("status") or {}
    state = (s.get("print_stats") or {}).get("state", "?")
    prog = (s.get("display_status") or {}).get("progress") or 0
    stats = [S("State", state.title())]
    if state == "printing":
        stats.append(S("Done", f"{round(prog * 100)}%"))
    stats += [S("Nozzle", f"{round((s.get('extruder') or {}).get('temperature') or 0)}°"),
              S("Bed", f"{round((s.get('heater_bed') or {}).get('temperature') or 0)}°")]
    return {"status": "bad" if state == "error" else "good", "stats": stats[:4]}


# ---------- registry ----------

APPS = {
    "sonarr": fetch_arr, "radarr": fetch_arr, "lidarr": fetch_arr, "readarr": fetch_arr,
    "prowlarr": fetch_prowlarr, "bazarr": fetch_bazarr,
    "adguard": fetch_adguard, "pihole": fetch_pihole, "technitium": fetch_technitium,
    "qbittorrent": fetch_qbittorrent, "transmission": fetch_transmission, "sabnzbd": fetch_sabnzbd,
    "plex": fetch_plex, "jellyfin": fetch_jellyfin, "emby": fetch_jellyfin, "tautulli": fetch_tautulli,
    "seerr": fetch_seerr, "jellyseerr": fetch_seerr, "immich": fetch_immich,
    "uptimekuma": fetch_uptimekuma, "grafana": fetch_grafana, "glances": fetch_glances, "scrutiny": fetch_scrutiny, "portainer": fetch_portainer,
    "homeassistant": fetch_homeassistant, "frigate": fetch_frigate, "unifi": fetch_unifi, "opnsense": fetch_opnsense, "pfsense": fetch_pfsense,
    "octoprint": fetch_octoprint, "mainsail": fetch_moonraker, "fluidd": fetch_moonraker,
}
DETAILS = {"uptimekuma": detail_uptimekuma}
