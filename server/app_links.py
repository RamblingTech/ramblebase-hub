"""Where each streaming app lives on the web, so clicking its tile in a PC browser opens the website
(on the Fire Stick the tile opens the app itself). Matched by Android package name first, then by
words in the app's name. Any app can also have its own "web:" address in ramblebase.yaml."""

BY_PACKAGE = {
    "com.netflix.ninja": "https://www.netflix.com",
    "com.disney.disneyplus": "https://www.disneyplus.com",
    "com.hulu.plus": "https://www.hulu.com",
    "com.hbo.hbonow": "https://play.hbomax.com",
    "com.cbs.ott": "https://www.paramountplus.com",
    "com.amazon.firebat": "https://www.primevideo.com",
    "com.amazon.firetv.youtube": "https://www.youtube.com",
    "com.google.android.youtube.tv": "https://www.youtube.com",
    "com.google.android.youtube.tvunplugged": "https://tv.youtube.com",
    "com.peacocktv.peacockandroid": "https://www.peacocktv.com",
    "com.tubitv": "https://tubitv.com",
    "tv.pluto.android": "https://pluto.tv",
    "com.apple.atve.amazon.appletv": "https://tv.apple.com",
    "com.spotify.tv.android": "https://open.spotify.com",
    "tv.twitch.android.app": "https://www.twitch.tv",
    "com.crunchyroll.crunchyroid": "https://www.crunchyroll.com",
    "com.sling": "https://watch.sling.com",
    "com.fubo.firetv.screen": "https://www.fubo.tv",
}

# Fallback: a word in the app's name -> website (for app versions with a different package name).
BY_NAME = [
    ("netflix", "https://www.netflix.com"), ("disney", "https://www.disneyplus.com"),
    ("hulu", "https://www.hulu.com"), ("hbo", "https://play.hbomax.com"), ("max", "https://play.hbomax.com"),
    ("paramount", "https://www.paramountplus.com"), ("prime video", "https://www.primevideo.com"),
    ("youtube tv", "https://tv.youtube.com"), ("youtube", "https://www.youtube.com"),
    ("peacock", "https://www.peacocktv.com"), ("tubi", "https://tubitv.com"), ("pluto", "https://pluto.tv"),
    ("discovery", "https://www.discoveryplus.com"), ("apple tv", "https://tv.apple.com"),
    ("spotify", "https://open.spotify.com"), ("twitch", "https://www.twitch.tv"),
    ("crunchyroll", "https://www.crunchyroll.com"), ("sling", "https://watch.sling.com"),
    ("fubo", "https://www.fubo.tv"), ("espn", "https://www.espn.com/watch"),
    ("pbs kids", "https://pbskids.org/video"), ("pbs", "https://www.pbs.org/video"),
]

# Apps that changed their name back: an old name in ramblebase.yaml is shown as the new one.
RENAMED = {("com.hbo.hbonow", "Max"): "HBO Max"}

PLEX = {"com.plexapp.android"}
JELLYFIN = {"org.jellyfin.androidtv"}
EMBY = {"tv.emby.embyatv"}


def web_for(app: dict, plex_url: str = "", jellyfin_url: str = "") -> str:
    """The website for an app tile, or "" if there isn't one."""
    if app.get("web"):
        return str(app["web"])
    pkg = str(app.get("package") or "")
    if pkg in PLEX:
        return f"{plex_url}/web" if plex_url else "https://app.plex.tv"
    if pkg in JELLYFIN:
        return jellyfin_url or ""
    if pkg in BY_PACKAGE:
        return BY_PACKAGE[pkg]
    name = str(app.get("name") or "").lower()
    for word, url in BY_NAME:
        if word == "max":
            if name.strip() in ("max", "hbo max"):
                return url
        elif word in name:
            return url
    return ""


# Logos for the Watch row in a computer's browser (the stick uses each app's own Fire TV banner).
# Names in the dashboard-icons collection, which /api/icon/<name>.png downloads and keeps.
ICON_BY_PACKAGE = {
    "com.netflix.ninja": "netflix", "com.disney.disneyplus": "disney-plus", "com.hulu.plus": "hulu",
    "com.hbo.hbonow": "hbo", "com.cbs.ott": "paramount-plus", "com.amazon.firebat": "prime-video",
    "com.amazon.firetv.youtube": "youtube", "com.google.android.youtube.tv": "youtube",
    "com.google.android.youtube.tvunplugged": "youtube-tv", "com.peacocktv.peacockandroid": "peacock",
    "tv.pluto.android": "pluto-tv", "com.apple.atve.amazon.appletv": "apple-tv-plus",
    "com.spotify.tv.android": "spotify", "tv.twitch.android.app": "twitch",
    "com.crunchyroll.crunchyroid": "crunchyroll", "com.plexapp.android": "plex-alt",
    "org.jellyfin.androidtv": "jellyfin", "tv.emby.embyatv": "emby", "org.xbmc.kodi": "kodi",
    "com.stremio.one": "stremio",
}
ICON_BY_NAME = [("netflix", "netflix"), ("disney", "disney-plus"), ("hulu", "hulu"), ("paramount", "paramount-plus"),
                ("prime video", "prime-video"), ("youtube tv", "youtube-tv"), ("youtube", "youtube"),
                ("peacock", "peacock"), ("pluto", "pluto-tv"), ("apple tv", "apple-tv-plus"),
                ("spotify", "spotify"), ("twitch", "twitch"), ("crunchyroll", "crunchyroll"), ("plex", "plex-alt"),
                ("jellyfin", "jellyfin"), ("emby", "emby"), ("kodi", "kodi"), ("stremio", "stremio")]


def logo_for(app: dict) -> str:
    """A dashboard-icons name for this app, or "" if we don't know one."""
    pkg = str(app.get("package") or "")
    if pkg in ICON_BY_PACKAGE:
        return ICON_BY_PACKAGE[pkg]
    name = str(app.get("name") or "").lower()
    if name.strip() in ("max", "hbo max") or "hbo" in name:
        return "hbo"
    for word, icon in ICON_BY_NAME:
        if word in name:
            return icon
    return ""


# Streaming apps that come built in (or from Amazon) but you'd still want on the Watch row.
# Every other built-in app and anything else from Amazon (Appstore, Music, Photos, Luna...)
# is tucked away on the settings page.
WANTED_BUILT_IN = set(BY_PACKAGE) | set(ICON_BY_PACKAGE) | {"com.amazon.avod"}


def is_clutter(package: str, label: str, system: bool) -> bool:
    if package in WANTED_BUILT_IN:
        return False
    return system or package.startswith("com.amazon.") or "amazon" in label.lower()


# The "Add a popular app" dropdown on the settings page (Watch row). Fire TV package names.
POPULAR = [
    ("Netflix", "com.netflix.ninja"), ("Prime Video", "com.amazon.firebat"), ("Disney+", "com.disney.disneyplus"),
    ("Hulu", "com.hulu.plus"), ("HBO Max", "com.hbo.hbonow"), ("Paramount+", "com.cbs.ott"),
    ("Peacock", "com.peacocktv.peacockandroid"), ("YouTube", "com.amazon.firetv.youtube"),
    ("YouTube TV", "com.google.android.youtube.tvunplugged"), ("Apple TV", "com.apple.atve.amazon.appletv"),
    ("Pluto TV", "tv.pluto.android"), ("Tubi", "com.tubitv"), ("Sling TV", "com.sling"),
    ("Fubo", "com.fubo.firetv.screen"), ("Crunchyroll", "com.crunchyroll.crunchyroid"),
    ("Twitch", "tv.twitch.android.app"), ("Spotify", "com.spotify.tv.android"), ("Plex", "com.plexapp.android"),
    ("Jellyfin", "org.jellyfin.androidtv"), ("Emby", "tv.emby.embyatv"), ("Kodi", "org.xbmc.kodi"),
    ("Stremio", "com.stremio.one"),
]
