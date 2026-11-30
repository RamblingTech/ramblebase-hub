"""Reading and saving RambleBase settings.

Two files in the config folder:
  ramblebase.yaml  - everything you can see and edit (nano or the /setup page)
  secrets.yaml     - API keys and tokens saved from the /setup page (never shared, never committed)

A value in .env always wins over secrets.yaml, so existing setups keep working.

Every homelab app has its own section with "enabled: true/false". A section that's missing
counts as off. A section with no "enabled" line counts as on (that's how older config files look).
"""
import os
from pathlib import Path

import yaml
from ruamel.yaml import YAML
import re

from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

CONFIG_PATH = Path(os.environ.get("RAMBLEBASE_CONFIG", "/config/ramblebase.yaml"))
SECRETS_PATH = CONFIG_PATH.parent / "secrets.yaml"

# What each app needs before it can be used (on top of being switched on).
FEATURES = ("weather", "cameras", "requests", "plex", "jellyfin", "livetv", "ups")
SECTION = {"weather": "location", "cameras": "frigate", "requests": "seerr", "plex": "plex",
           "jellyfin": "jellyfin", "livetv": "tunarr", "ups": "ups", "status": "status"}

# Secrets: name -> (.env variable, key in secrets.yaml)
SECRETS = {"seerr": ("SEERR_API_KEY", "seerr_api_key"), "plex": ("PLEX_TOKEN", "plex_token"),
           "jellyfin": ("JELLYFIN_API_KEY", "jellyfin_api_key"),
           "tmdb": ("TMDB_API_KEY", "tmdb_api_key")}      # optional: trailers for the Suggested rows


# ---------- first start ----------

def ensure_config():
    """No ramblebase.yaml yet (a fresh install)? Start from the example, everything switched off."""
    example = CONFIG_PATH.parent / "ramblebase.example.yaml"
    if CONFIG_PATH.exists() or not example.exists():
        return
    st = CONFIG_PATH.parent.stat()
    CONFIG_PATH.write_text(example.read_text())
    try:
        os.chown(CONFIG_PATH, st.st_uid, st.st_gid)
    except PermissionError:
        pass


# ---------- reading ----------

def load_config() -> dict:
    try:
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


def load_secrets() -> dict:
    try:
        with open(SECRETS_PATH) as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


def secret(name: str) -> str:
    env_var, key = SECRETS[name]
    return os.environ.get(env_var, "").strip() or str(load_secrets().get(key) or "").strip()


def secret_source(name: str) -> str:
    """'env' (set in .env, which wins), 'file' (saved from /setup) or '' (not set)."""
    env_var, key = SECRETS[name]
    if os.environ.get(env_var, "").strip():
        return "env"
    return "file" if str(load_secrets().get(key) or "").strip() else ""


def section(c: dict, name: str) -> dict | None:
    s = c.get(name)
    if s is None:
        return None
    if isinstance(s, list):          # old style status list: "status: [ {name, host, port}, ... ]"
        return {"enabled": True, "servers": s}
    return s if isinstance(s, dict) else {}


def switched_on(c: dict, name: str) -> bool:
    s = section(c, name)
    return s is not None and s.get("enabled", True) is not False


def status_servers(c: dict) -> list:
    s = section(c, "status") or {}
    return [i for i in (s.get("servers") or []) if i.get("host") and i.get("port")]


def features(c: dict | None = None) -> dict:
    """Which apps are on AND set up well enough to use. Anything False is hidden on the TV."""
    c = load_config() if c is None else c
    loc = section(c, "location") or {}
    out = {
        "weather": switched_on(c, "location") and loc.get("lat") not in (None, "")
                   and loc.get("lon") not in (None, ""),
        "cameras": switched_on(c, "frigate") and bool((section(c, "frigate") or {}).get("url")),
        "requests": switched_on(c, "seerr") and bool((section(c, "seerr") or {}).get("url"))
                    and bool(secret("seerr")),
        "plex": switched_on(c, "plex") and bool(plex_url(c)) and bool(secret("plex")),
        "jellyfin": switched_on(c, "jellyfin") and bool(jellyfin_url(c)) and bool(secret("jellyfin")),
        "livetv": switched_on(c, "tunarr") and bool(tunarr_url(c)),
        "ups": switched_on(c, "ups") and bool((section(c, "ups") or {}).get("host")),
    }
    return out


def url_of(c: dict, name: str, env_var: str = "") -> str:
    s = section(c, name) or {}
    return str(s.get("url") or (os.environ.get(env_var, "") if env_var else "")).strip().rstrip("/")


def plex_url(c: dict | None = None) -> str:
    return url_of(load_config() if c is None else c, "plex", "PLEX_URL")


def jellyfin_url(c: dict | None = None) -> str:
    return url_of(load_config() if c is None else c, "jellyfin", "JELLYFIN_URL")


def tunarr_url(c: dict | None = None) -> str:
    return url_of(load_config() if c is None else c, "tunarr", "TUNARR_URL")


def save_apps(apps: list[dict]):
    """The Watch row, in order: [{"name": ..., "package": ..., "web": optional}]."""
    y = _yaml()
    doc = None
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            doc = y.load(f)
    if not isinstance(doc, CommentedMap):
        doc = CommentedMap()
    seq = CommentedSeq()
    for a in apps:
        m = CommentedMap([("name", a["name"]), ("package", a["package"])])
        if a.get("web"):
            m["web"] = a["web"]
        m.fa.set_flow_style()
        seq.append(m)
    if isinstance(doc.get("apps"), CommentedSeq):
        _replace_list(doc["apps"], list(seq))
    else:
        doc["apps"] = seq
    _write(CONFIG_PATH, doc)


def _load_doc() -> CommentedMap:
    doc = None
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            doc = _yaml().load(f)
    return doc if isinstance(doc, CommentedMap) else CommentedMap()


def save_tv(tv_id: str, values: dict, remove: tuple = ()):
    """Change one TV's settings under "tvs:" (see tvs.py). Only the keys given are changed."""
    doc = _load_doc()
    tvs = doc.get("tvs")
    if not isinstance(tvs, CommentedMap):
        tvs = CommentedMap()
        doc["tvs"] = tvs
        doc.yaml_set_comment_before_after_key(
            "tvs", before="\nEach Fire Stick's own settings, by its device ID. Added by itself the first time a stick\n"
                          "connects. Change them on the settings page (\"Settings for\" at the top) or here.")
    tv = tvs.get(tv_id)
    if not isinstance(tv, CommentedMap):
        tv = CommentedMap()
        tvs[tv_id] = tv
    for k, v in values.items():
        if k == "apps":
            seq = CommentedSeq()
            for a in v:
                m = CommentedMap([("name", a["name"]), ("package", a["package"])])
                if a.get("web"):
                    m["web"] = a["web"]
                m.fa.set_flow_style()
                seq.append(m)
            v = seq
        elif isinstance(v, dict):
            v = _flow(v)
        tv[k] = v
    for k in remove:
        tv.pop(k, None)
    _write(CONFIG_PATH, doc)


def delete_tv(tv_id: str):
    doc = _load_doc()
    tvs = doc.get("tvs")
    if isinstance(tvs, CommentedMap) and tv_id in tvs:
        del tvs[tv_id]
        _write(CONFIG_PATH, doc)


def theme(c: dict | None = None) -> dict:
    c = load_config() if c is None else c
    t = c.get("theme") or {}
    return {"accent": str(t.get("accent") or "#2fbf71"), "background": str(t.get("background") or "#0b1410")}


# ---------- saving ----------

def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 200
    return y


def _write(path: Path, data, mode: int | None = None):
    """Write next to the file, then swap it in, keeping the file's owner (so nano still works)."""
    owner = path if path.exists() else path.parent
    st = owner.stat()
    tmp = path.with_name("." + path.name + ".tmp")
    with open(tmp, "w") as f:
        _yaml().dump(data, f)
    if mode is not None:
        os.chmod(tmp, mode)
    elif path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)
    try:
        os.chown(tmp, st.st_uid, st.st_gid)
    except PermissionError:
        pass
    os.replace(tmp, path)


def _q(v):
    """Times like 23:00 must be written in quotes: unquoted, older YAML readers see 23:00 as the number 1380."""
    if isinstance(v, str) and re.fullmatch(r"\d{1,2}:\d{2}", v):
        return DoubleQuotedScalarString(v)
    return v


def _flow(d: dict) -> CommentedMap:
    m = CommentedMap({k: _q(v) for k, v in d.items()})
    m.fa.set_flow_style()
    return m


def _set(parent: CommentedMap, key: str, value):
    """Change one value. Keeps the comment on that line if there was one."""
    parent[key] = _q(value)


def _replace_list(seq: CommentedSeq, items: list):
    """Swap a list's items but keep the blank line / comment that followed it in the file."""
    tail = seq.ca.items.get(len(seq) - 1) if len(seq) else None
    seq.ca.items.clear()
    seq.clear()
    seq.extend(items)
    if tail and len(seq):
        seq.ca.items[len(seq) - 1] = tail


def _get_section(doc: CommentedMap, name: str) -> CommentedMap:
    cur = doc.get(name)
    if isinstance(cur, CommentedMap):
        return cur
    new = CommentedMap()
    if isinstance(cur, list):        # turn an old-style status list into {enabled, servers}
        new["enabled"] = True
        new["servers"] = cur
    doc[name] = new
    return new


def save(changes: dict):
    """changes = {section: {key: value}} for ramblebase.yaml, plus "secrets": {name: value}."""
    y = _yaml()
    doc = None
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            doc = y.load(f)
    if not isinstance(doc, CommentedMap):
        doc = CommentedMap()

    for name, vals in changes.items():
        if name == "secrets":
            continue
        if name == "theme":
            # Just two colours, no on/off switch.
            sec = doc.get("theme")
            if not isinstance(sec, CommentedMap):
                sec = CommentedMap()
                doc["theme"] = sec
            for k, v in vals.items():
                _set(sec, k, v)
            continue
        if name == "general":
            for k, v in vals.items():
                if k == "quiet_hours":
                    q = _get_section(doc, "quiet_hours")
                    if "enabled" not in q:
                        q.insert(0, "enabled", True)
                    _set(q, "enabled", bool(v.get("enabled", True)))
                    _set(q, "start", v.get("start", "23:00"))
                    _set(q, "end", v.get("end", "06:00"))
                else:
                    _set(doc, k, _flow(v) if isinstance(v, dict) else v)
            continue
        sec = _get_section(doc, name)
        if "enabled" not in sec:
            # Put the switch first so it's the first thing you see in the file.
            sec.insert(0, "enabled", vals.get("enabled", True))
        for k, v in vals.items():
            if k in ("servers", "cameras"):
                items = [_flow(s) for s in v] if k == "servers" else list(v)
                if isinstance(sec.get(k), CommentedSeq):
                    _replace_list(sec[k], items)
                    continue
                v = CommentedSeq(items)
            _set(sec, k, v)
    _write(CONFIG_PATH, doc)

    secrets = {k: v for k, v in (changes.get("secrets") or {}).items() if v is not None}
    if secrets:
        current = load_secrets()
        for name, value in secrets.items():
            current[SECRETS[name][1]] = value
        data = CommentedMap(current)
        data.yaml_set_start_comment("Saved by the RambleBase settings page. Keep this file private.")
        _write(SECRETS_PATH, data, mode=0o600)
