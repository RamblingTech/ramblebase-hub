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
