"""The Homelab screen: your apps as tiles, like Heimdall, with live numbers where the app allows it.

Saved in ramblebase.yaml under "hub:" (one entry per tile). Keys and passwords for each tile are
kept in secrets.yaml under "hub:", never in ramblebase.yaml.

Every tile gets a "card":
    {"status": "good" | "warn" | "bad" | "unknown", "big": "12/15 running", "lines": ["CPU 23% · RAM 41 of 64 GB"],
     "detail": True}
Apps without live stats get an up/down check of their address.
To add live stats for another app: write a fetch_<id>(item) and detail_<id>(item) below and add them
to STATS.
"""
import asyncio
import json
import os
import re
import secrets as _secrets
import ssl
from urllib.parse import urlparse

import httpx
from ruamel.yaml.comments import CommentedMap, CommentedSeq

import settings
from hub_catalog import BY_ID

ID_RE = re.compile(r"^[a-z0-9]{6,16}$")


# ---------- saved tiles ----------

def items(c: dict | None = None) -> list[dict]:
    c = settings.load_config() if c is None else c
    out = []
    for it in c.get("hub") or []:
        if isinstance(it, dict) and it.get("id") and it.get("app") in BY_ID:
            out.append(dict(it))
    return out


def tiles(c: dict | None = None) -> list[dict]:
    """The ones shown on the Homelab screen (Plex, Frigate... can be added for their TV feature only)."""
    return [i for i in items(c) if i.get("tile", True) is not False]


def find(item_id: str) -> dict | None:
    return next((i for i in items() if i["id"] == item_id), None)


def secret(item_id: str, key: str) -> str:
    return str(((settings.load_secrets().get("hub") or {}).get(item_id) or {}).get(key) or "")


def secret_fields(app_id: str) -> list[str]:
    return [f.key for f in BY_ID[app_id].fields if f.kind == "password"]


def new_id() -> str:
    return _secrets.token_hex(4)


def _load_doc():
    y = settings._yaml()
    doc = None
    if settings.CONFIG_PATH.exists():
        with open(settings.CONFIG_PATH) as f:
            doc = y.load(f)
    return doc if isinstance(doc, CommentedMap) else CommentedMap()


def save_item(item: dict, new_secrets: dict):
    """Add a tile, or replace the one with the same id. new_secrets: {key: value}; blank = keep."""
    doc = _load_doc()
    seq = doc.get("hub")
    if not isinstance(seq, CommentedSeq):
        seq = CommentedSeq()
        doc["hub"] = seq
    entry = CommentedMap()
    for k in ("id", "app", "name", "url"):
        entry[k] = item[k]
    for k, v in item.items():
        if k not in entry:
            entry[k] = v
    for i, old in enumerate(seq):
        if isinstance(old, dict) and old.get("id") == item["id"]:
            seq[i] = entry
            break
    else:
        seq.append(entry)
    settings._write(settings.CONFIG_PATH, doc)

    new_secrets = {k: v for k, v in (new_secrets or {}).items() if v}
    if new_secrets:
        cur = settings.load_secrets()
        hub = dict(cur.get("hub") or {})
        hub[item["id"]] = {**(hub.get(item["id"]) or {}), **new_secrets}
        cur["hub"] = hub
        data = CommentedMap(cur)
        data.yaml_set_start_comment("Saved by the RambleBase settings page. Keep this file private.")
        settings._write(settings.SECRETS_PATH, data, mode=0o600)


def delete_item(item_id: str):
    doc = _load_doc()
    seq = doc.get("hub") or []
    doc["hub"] = CommentedSeq([i for i in seq if not (isinstance(i, dict) and i.get("id") == item_id)])
    settings._write(settings.CONFIG_PATH, doc)
    cur = settings.load_secrets()
    if item_id in (cur.get("hub") or {}):
        cur["hub"] = {k: v for k, v in cur["hub"].items() if k != item_id}
        data = CommentedMap(cur)
        data.yaml_set_start_comment("Saved by the RambleBase settings page. Keep this file private.")
        settings._write(settings.SECRETS_PATH, data, mode=0o600)


def move_item(item_id: str, step: int):
    doc = _load_doc()
    seq = doc.get("hub") or []
    idx = next((n for n, i in enumerate(seq) if isinstance(i, dict) and i.get("id") == item_id), None)
    if idx is None:
        return
    to = max(0, min(len(seq) - 1, idx + step))
    seq.insert(to, seq.pop(idx))
    settings._write(settings.CONFIG_PATH, doc)


# ---------- helpers ----------

def _gb(n) -> str:
    """Bytes as GB/TB the way Proxmox and TrueNAS show them (1 GB = 1024 MB)."""
    n = float(n or 0)
    if n >= 1024 ** 4:
        return f"{n / 1024 ** 4:.1f} TB"
    g = n / 1024 ** 3
    return f"{g:.0f} GB" if g >= 10 else f"{g:.1f} GB"


def _pct(a, b) -> int:
    return round(100 * float(a or 0) / float(b)) if b else 0


def _uptime(sec) -> str:
    sec = int(sec or 0)
    d, h = sec // 86400, (sec % 86400) // 3600
    return f"{d}d {h}h" if d else f"{h}h {(sec % 3600) // 60}m"


def _host_port(url: str) -> tuple[str, int]:
    u = urlparse(url)
    return u.hostname or "", u.port or (443 if u.scheme == "https" else 80)


async def probe(url: str) -> bool:
    host, port = _host_port(url)
    if not host:
        return False
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, port), 3)
        w.close()
        return True
    except Exception:
        return False


def _ctx(verify: bool):
    if verify:
        return True
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    return c


# ---------- Proxmox ----------
# One read-only API call (cluster/resources) gives every node, VM, container and storage pool.

async def _pve(item: dict, path: str, sec: dict | None = None):
    token = (sec or {}).get("secret") or secret(item["id"], "secret")
    if not item.get("token_id") or not token:
        raise ValueError("Needs the API token ID and secret")
    headers = {"Authorization": f"PVEAPIToken={item['token_id']}={token}"}
    async with httpx.AsyncClient(timeout=8, verify=_ctx(bool(item.get("verify_ssl")))) as c:
        r = await c.get(f"{item['url'].rstrip('/')}/api2/json{path}", headers=headers)
        if r.status_code == 401:
            raise PermissionError("Proxmox rejected the token. Check the token ID and secret.")
        r.raise_for_status()
        return r.json()["data"]


def _pve_split(res: list):
    nodes = [r for r in res if r.get("type") == "node"]
    guests = [r for r in res if r.get("type") in ("qemu", "lxc") and not r.get("template")]
    pools, seen = [], set()
    for r in res:
        if r.get("type") != "storage" or not r.get("maxdisk") or r.get("status") != "available":
            continue
        key = r.get("storage") if r.get("shared") else r.get("id")
        if key in seen:
            continue
        seen.add(key)
        pools.append(r)
    return nodes, guests, pools


async def fetch_proxmox(item: dict, sec: dict | None = None) -> dict:
    nodes, guests, pools = _pve_split(await _pve(item, "/cluster/resources", sec))
    if not nodes:
        return {"status": "warn", "big": "No access",
                "lines": ["The token can't see anything. Give it the PVEAuditor role on path /"]}
    online = [n for n in nodes if n.get("status") == "online"]
    running = sum(1 for g in guests if g.get("status") == "running")
    cores = sum(n.get("maxcpu") or 0 for n in online)
    cpu = round(100 * sum((n.get("cpu") or 0) * (n.get("maxcpu") or 0) for n in online) / cores) if cores else 0
    mem, maxmem = sum(n.get("mem") or 0 for n in online), sum(n.get("maxmem") or 0 for n in online)
    full = [p for p in pools if _pct(p.get("disk"), p.get("maxdisk")) >= 90]
    status = "bad" if len(online) < len(nodes) else \
             "warn" if cpu >= 90 or _pct(mem, maxmem) >= 90 or full else "good"
    lines = [f"CPU {cpu}% · RAM {_gb(mem)} of {_gb(maxmem)}"]
    if len(online) < len(nodes):
        lines.append(f"{len(nodes) - len(online)} of {len(nodes)} nodes offline")
    elif full:
        lines.append(f"Storage almost full: {', '.join(p.get('storage', '') for p in full)}")
    else:
        lines.append(f"{len(nodes)} node{'s' if len(nodes) != 1 else ''} · {len(pools)} storage pools")
    return {"status": status, "big": f"{running}/{len(guests)} running", "lines": lines, "detail": True}


async def detail_proxmox(item: dict) -> list:
    nodes, guests, pools = _pve_split(await _pve(item, "/cluster/resources"))
    guests.sort(key=lambda g: (g.get("status") != "running", int(g.get("vmid") or 0)))
    return [
        {"title": "Nodes", "columns": ["Node", "Status", "CPU", "RAM", "Up for"],
         "rows": [{"status": "good" if n.get("status") == "online" else "bad",
                   "cells": [n.get("node", ""), n.get("status", ""), f"{round(100 * (n.get('cpu') or 0))}%",
                             f"{_gb(n.get('mem'))} of {_gb(n.get('maxmem'))}", _uptime(n.get("uptime"))]}
                  for n in nodes]},
        {"title": f"VMs and containers ({sum(1 for g in guests if g.get('status') == 'running')} of {len(guests)} running)",
         "columns": ["Name", "ID", "Type", "Status", "CPU", "RAM", "Node"],
         "rows": [{"status": "good" if g.get("status") == "running" else "off",
                   "cells": [g.get("name", ""), str(g.get("vmid", "")), "VM" if g.get("type") == "qemu" else "LXC",
                             g.get("status", ""),
                             f"{round(100 * (g.get('cpu') or 0))}%" if g.get("status") == "running" else "",
                             f"{_gb(g.get('mem'))} of {_gb(g.get('maxmem'))}" if g.get("status") == "running" else "",
                             g.get("node", "")]} for g in guests]},
        {"title": "Storage", "columns": ["Pool", "Node", "Used", "Full"],
         "rows": [{"status": "warn" if _pct(p.get("disk"), p.get("maxdisk")) >= 90 else "good",
                   "cells": [p.get("storage", ""), "shared" if p.get("shared") else p.get("node", ""),
                             f"{_gb(p.get('disk'))} of {_gb(p.get('maxdisk'))}",
                             f"{_pct(p.get('disk'), p.get('maxdisk'))}%"]} for p in pools]},
    ]


# ---------- TrueNAS ----------
# TrueNAS 26 removed the old REST API, so this uses its current JSON-RPC API over a secure websocket.

async def _tn(item: dict, calls: list, sec: dict | None = None) -> list:
    from websockets.asyncio.client import connect
    key = (sec or {}).get("api_key") or secret(item["id"], "api_key")
    if not key:
        raise ValueError("Needs an API key")
    u = urlparse(item["url"])
    if u.scheme != "https":
        raise ValueError("Use an https:// address. TrueNAS switches off API keys that are used over plain http.")
    async with connect(f"wss://{u.netloc}/api/current", ssl=_ctx(bool(item.get("verify_ssl"))),
                       open_timeout=8, max_size=2 ** 24) as ws:
        async def call(n: int, method: str, params: list):
            await ws.send(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}))
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg.get("id") == n:
                    if "error" in msg:
                        err = msg["error"]
                        raise RuntimeError((err.get("data") or {}).get("reason") or err.get("message") or str(err))
                    return msg.get("result")
        if not await call(0, "auth.login_with_api_key", [key]):
            raise PermissionError("TrueNAS rejected the API key.")
        out = []
        for n, (method, params) in enumerate(calls, 1):
            try:
                out.append(await call(n, method, params))
            except RuntimeError:
                out.append(None)   # e.g. apps not set up yet: show the rest anyway
        return out


TN_CALLS = [("system.info", []), ("pool.query", []), ("alert.list", []), ("app.query", [])]
BAD_LEVELS = {"CRITICAL", "ERROR", "ALERT", "EMERGENCY"}


def _tn_alerts(alerts) -> list:
    return [a for a in (alerts or []) if not a.get("dismissed")]


async def fetch_truenas(item: dict, sec: dict | None = None) -> dict:
    info, pools, alerts, apps = await _tn(item, TN_CALLS, sec)
    pools = pools or []
    alerts = _tn_alerts(alerts)
    size = sum(p.get("size") or 0 for p in pools)
    used = sum(p.get("allocated") or 0 for p in pools)
    unhealthy = [p for p in pools if not p.get("healthy", True) or p.get("status") not in (None, "ONLINE")]
    bad_alerts = [a for a in alerts if a.get("level") in BAD_LEVELS]
    status = "bad" if unhealthy or bad_alerts else "warn" if alerts or _pct(used, size) >= 90 else "good"
    running = sum(1 for a in (apps or []) if a.get("state") == "RUNNING")
    big = (f"{len(unhealthy)} pool{'s' if len(unhealthy) != 1 else ''} degraded" if unhealthy
           else f"{_pct(used, size)}% used" if size else f"{len(pools)} pools")
    lines = [f"{len(pools)} pool{'s' if len(pools) != 1 else ''} · {_gb(used)} of {_gb(size)}" if size
             else f"{len(pools)} pools",
             f"{len(alerts)} alert{'s' if len(alerts) != 1 else ''}" + (f" · {running} app{'s' if running != 1 else ''} running" if apps is not None else "")]
    return {"status": status, "big": big, "lines": lines, "detail": True}


async def detail_truenas(item: dict) -> list:
    info, pools, alerts, apps = await _tn(item, TN_CALLS)
    info = info or {}
    out = [{"title": "System", "columns": ["Name", "Version", "Up for"],
            "rows": [{"status": "good", "cells": [info.get("hostname", ""), info.get("version", ""),
                                                  _uptime(info.get("uptime_seconds"))]}]},
           {"title": "Pools", "columns": ["Pool", "Status", "Used", "Full"],
            "rows": [{"status": "good" if p.get("healthy", True) and p.get("status") in (None, "ONLINE") else "bad",
                      "cells": [p.get("name", ""), p.get("status", ""),
                                f"{_gb(p.get('allocated'))} of {_gb(p.get('size'))}" if p.get("size") else "",
                                f"{_pct(p.get('allocated'), p.get('size'))}%" if p.get("size") else ""]}
                     for p in pools or []]}]
    al = _tn_alerts(alerts)
    out.append({"title": f"Alerts ({len(al)})", "columns": ["Level", "Alert"],
                "rows": [{"status": "bad" if a.get("level") in BAD_LEVELS else "warn",
                          "cells": [a.get("level", "").title(), (a.get("formatted") or a.get("text") or "")[:160]]}
                         for a in al] or [{"status": "good", "cells": ["", "No alerts"]}]})
    if apps is not None:
        out.append({"title": "Apps", "columns": ["App", "State"],
                    "rows": [{"status": "good" if a.get("state") == "RUNNING" else "off",
                              "cells": [a.get("name", ""), (a.get("state") or "").title()]} for a in apps]})
    return out


# ---------- every tile ----------

STATS = {"proxmox": (fetch_proxmox, detail_proxmox), "truenas": (fetch_truenas, detail_truenas)}


def register(fetchers: dict, details: dict):
    """hub_apps.py adds its apps here (kept separate so this file stays readable)."""
    for app_id, fn in fetchers.items():
        STATS[app_id] = (fn, details.get(app_id))


def _explain(e: Exception, url: str) -> str:
    if isinstance(e, (PermissionError, ValueError)):
        return str(e)
    if isinstance(e, httpx.ConnectError) or isinstance(e, OSError):
        return f"Couldn't connect to {url}. Check the address and port."
    if isinstance(e, (httpx.TimeoutException, asyncio.TimeoutError)):
        return f"{url} didn't answer in time."
    if isinstance(e, httpx.HTTPStatusError):
        return f"It answered with error {e.response.status_code}. Is that the right address?"
    return f"{type(e).__name__}: {e}"[:200]


async def card(item: dict, sec: dict | None = None) -> dict:
    """The tile's live status. sec = keys typed on the settings page but not saved yet (for Test)."""
    try:
        if item["app"] in STATS:
            c = await STATS[item["app"]][0](item, sec)
            c.setdefault("detail", STATS[item["app"]][1] is not None)
            c.setdefault("lines", [])
            return c
        up = await probe(item["url"])
        return {"status": "good" if up else "bad", "big": "Up" if up else "Down", "lines": [], "detail": False}
    except Exception as e:
        return {"status": "bad", "big": "Can't connect", "lines": [_explain(e, item.get("url", ""))], "detail": False,
                "error": _explain(e, item.get("url", ""))}


async def detail(item: dict) -> list:
    if item["app"] not in STATS or not STATS[item["app"]][1]:
        return []
    return await STATS[item["app"]][1](item)
