"""The list of homelab apps you can add as tiles on the Homelab screen.

Every app gets a tile with its icon and an up/down check. Apps marked stats=True also show
live numbers (see hub.py). Adding an app to this list is one line:

    App("id", "Name", "Category", port, "icon-name", "http"),

"icon-name" is the file name in the dashboard-icons collection
(https://github.com/homarr-labs/dashboard-icons). A wrong or missing name just shows a letter.
"""
from dataclasses import dataclass, field


@dataclass
class Field:
    key: str
    label: str
    kind: str = "text"          # text, password (kept in secrets.yaml), checkbox
    placeholder: str = ""
    help: str = ""
    default: object = None      # what a new tile starts with (checkbox True/False, or text)


@dataclass
class App:
    id: str
    name: str
    category: str
    port: int
    icon: str
    scheme: str = "http"
    stats: bool = False
    fields: list = field(default_factory=list)
    help: str = ""


SSL_FIELD = Field("verify_ssl", "Check the security certificate (leave off for the built-in self-signed one)", "checkbox")

PROXMOX_FIELDS = [
    Field("token_id", "API token ID", placeholder="ramblebase@pve!dashboard",
          help="Best: a read-only user just for this. In the Proxmox Shell run: "
               "pveum user add ramblebase@pve && pveum acl modify / --users ramblebase@pve --roles PVEAuditor "
               "&& pveum user token add ramblebase@pve dashboard --privsep 0. "
               "The token ID is then ramblebase@pve!dashboard."),
    Field("secret", "API token secret", "password",
          help="The 'value' shown once when the token is made."),
    SSL_FIELD,
]

TRUENAS_FIELDS = [
    Field("api_key", "API key", "password",
          help="In TrueNAS: your user icon (top right) > My API Keys > Add. Use an https:// address: "
               "TrueNAS switches off any API key that's used over plain http."),
    SSL_FIELD,
]

CATALOG = [
    # Servers and storage
    App("nut", "UPS (NUT)", "Servers and storage", 3493, "nut"),
    App("proxmox", "Proxmox", "Servers and storage", 8006, "proxmox", "https", True, PROXMOX_FIELDS,
        "VMs and containers running, CPU, memory and storage for every node."),
    App("truenas", "TrueNAS", "Servers and storage", 443, "truenas-scale", "https", True, TRUENAS_FIELDS,
        "Pool health, space used, alerts and apps running."),
    App("unraid", "Unraid", "Servers and storage", 80, "unraid"),
    App("synology", "Synology DSM", "Servers and storage", 5001, "synology", "https"),
    App("omv", "OpenMediaVault", "Servers and storage", 80, "openmediavault"),
    App("portainer", "Portainer", "Servers and storage", 9443, "portainer", "https"),
    App("dockge", "Dockge", "Servers and storage", 5001, "dockge"),
    App("pbs", "Proxmox Backup Server", "Servers and storage", 8007, "proxmox", "https"),
    App("xcpng", "Xen Orchestra", "Servers and storage", 443, "xen-orchestra", "https"),
    App("cockpit", "Cockpit", "Servers and storage", 9090, "cockpit", "https"),
    App("webmin", "Webmin", "Servers and storage", 10000, "webmin", "https"),

    # Media
    App("plex", "Plex", "Media", 32400, "plex-alt"),
    App("jellyfin", "Jellyfin", "Media", 8096, "jellyfin"),
    App("emby", "Emby", "Media", 8096, "emby"),
    App("tautulli", "Tautulli", "Media", 8181, "tautulli"),
    App("seerr", "Seerr / Overseerr", "Media", 5055, "overseerr"),
    App("jellyseerr", "Jellyseerr", "Media", 5055, "jellyseerr"),
    App("tunarr", "Tunarr", "Media", 8000, "tunarr"),
    App("ersatztv", "ErsatzTV", "Media", 8409, "ersatztv"),
    App("navidrome", "Navidrome", "Media", 4533, "navidrome"),
    App("audiobookshelf", "Audiobookshelf", "Media", 13378, "audiobookshelf"),
    App("kavita", "Kavita", "Media", 5000, "kavita"),
    App("komga", "Komga", "Media", 25600, "komga"),
    App("calibreweb", "Calibre-Web", "Media", 8083, "calibre-web"),
    App("tdarr", "Tdarr", "Media", 8265, "tdarr"),
    App("handbrake", "HandBrake", "Media", 5800, "handbrake"),

    # Downloads and the *arr apps
    App("sonarr", "Sonarr", "Downloads", 8989, "sonarr"),
    App("radarr", "Radarr", "Downloads", 7878, "radarr"),
    App("lidarr", "Lidarr", "Downloads", 8686, "lidarr"),
    App("readarr", "Readarr", "Downloads", 8787, "readarr"),
    App("prowlarr", "Prowlarr", "Downloads", 9696, "prowlarr"),
    App("bazarr", "Bazarr", "Downloads", 6767, "bazarr"),
    App("sabnzbd", "SABnzbd", "Downloads", 8080, "sabnzbd"),
    App("nzbget", "NZBGet", "Downloads", 6789, "nzbget"),
    App("qbittorrent", "qBittorrent", "Downloads", 8080, "qbittorrent"),
    App("transmission", "Transmission", "Downloads", 9091, "transmission"),
    App("deluge", "Deluge", "Downloads", 8112, "deluge"),
    App("flaresolverr", "FlareSolverr", "Downloads", 8191, "flaresolverr"),

    # Network and DNS
    App("unifi", "UniFi", "Network", 443, "unifi", "https"),
    App("opnsense", "OPNsense", "Network", 443, "opnsense", "https"),
    App("pfsense", "pfSense", "Network", 443, "pfsense", "https"),
    App("pihole", "Pi-hole", "Network", 80, "pi-hole"),
    App("adguard", "AdGuard Home", "Network", 3000, "adguard-home"),
    App("technitium", "Technitium DNS", "Network", 5380, "technitium"),
    App("npm", "Nginx Proxy Manager", "Network", 81, "nginx-proxy-manager"),
    App("traefik", "Traefik", "Network", 8080, "traefik"),
    App("caddy", "Caddy", "Network", 2019, "caddy"),
    App("wireguard", "WireGuard (wg-easy)", "Network", 51821, "wireguard"),
    App("tailscale", "Tailscale", "Network", 443, "tailscale", "https"),
    App("speedtest", "Speedtest Tracker", "Network", 8080, "speedtest-tracker"),

    # Monitoring
    App("uptimekuma", "Uptime Kuma", "Monitoring", 3001, "uptime-kuma"),
    App("grafana", "Grafana", "Monitoring", 3000, "grafana"),
    App("prometheus", "Prometheus", "Monitoring", 9090, "prometheus"),
    App("netdata", "Netdata", "Monitoring", 19999, "netdata"),
    App("glances", "Glances", "Monitoring", 61208, "glances"),
    App("scrutiny", "Scrutiny", "Monitoring", 8080, "scrutiny"),
    App("beszel", "Beszel", "Monitoring", 8090, "beszel"),
    App("dozzle", "Dozzle", "Monitoring", 8080, "dozzle"),
    App("ntfy", "ntfy", "Monitoring", 80, "ntfy"),
    App("gotify", "Gotify", "Monitoring", 80, "gotify"),

    # Smart home and cameras
    App("homeassistant", "Home Assistant", "Smart home", 8123, "home-assistant"),
    App("nodered", "Node-RED", "Smart home", 1880, "node-red"),
    App("esphome", "ESPHome", "Smart home", 6052, "esphome"),
    App("zigbee2mqtt", "Zigbee2MQTT", "Smart home", 8080, "zigbee2mqtt"),
    App("frigate", "Frigate", "Smart home", 5000, "frigate"),
    App("scrypted", "Scrypted", "Smart home", 10443, "scrypted", "https"),
    App("blueiris", "Blue Iris", "Smart home", 81, "blue-iris"),

    # Files, photos and documents
    App("immich", "Immich", "Files and photos", 2283, "immich"),
    App("photoprism", "PhotoPrism", "Files and photos", 2342, "photoprism"),
    App("nextcloud", "Nextcloud", "Files and photos", 443, "nextcloud", "https"),
    App("paperless", "Paperless-ngx", "Files and photos", 8000, "paperless-ngx"),
    App("syncthing", "Syncthing", "Files and photos", 8384, "syncthing"),
    App("filebrowser", "File Browser", "Files and photos", 8080, "filebrowser"),
    App("seafile", "Seafile", "Files and photos", 80, "seafile"),

    # Security and remote access
    App("vaultwarden", "Vaultwarden", "Security and access", 80, "vaultwarden"),
    App("authentik", "authentik", "Security and access", 9000, "authentik"),
    App("authelia", "Authelia", "Security and access", 9091, "authelia"),
    App("guacamole", "Guacamole", "Security and access", 8080, "guacamole"),
    App("meshcentral", "MeshCentral", "Security and access", 443, "meshcentral", "https"),
    App("rustdesk", "RustDesk", "Security and access", 21114, "rustdesk"),

    # Productivity and home
    App("mealie", "Mealie", "Home and family", 9000, "mealie"),
    App("tandoor", "Tandoor Recipes", "Home and family", 8080, "tandoor-recipes"),
    App("grocy", "Grocy", "Home and family", 80, "grocy"),
    App("actual", "Actual Budget", "Home and family", 5006, "actual-budget"),
    App("firefly", "Firefly III", "Home and family", 8080, "firefly-iii"),
    App("homebox", "Homebox", "Home and family", 7745, "homebox"),
    App("bookstack", "BookStack", "Home and family", 80, "bookstack"),

    # Developer and AI
    App("gitea", "Gitea", "Developer and AI", 3000, "gitea"),
    App("forgejo", "Forgejo", "Developer and AI", 3000, "forgejo"),
    App("codeserver", "code-server", "Developer and AI", 8443, "code-server"),
    App("ollama", "Ollama", "Developer and AI", 11434, "ollama"),
    App("openwebui", "Open WebUI", "Developer and AI", 3000, "open-webui"),
    App("n8n", "n8n", "Developer and AI", 5678, "n8n"),

    # 3D printing
    App("octoprint", "OctoPrint", "3D printing", 80, "octoprint"),
    App("mainsail", "Mainsail (Klipper)", "3D printing", 80, "mainsail"),
    App("fluidd", "Fluidd (Klipper)", "3D printing", 80, "fluidd"),
    App("prusalink", "PrusaLink", "3D printing", 80, "prusa-research"),
    App("bambu", "Bambu Lab printer", "3D printing", 80, "bambu-lab"),

    # Anything else
    App("custom", "Any other web app", "Other", 80, "", "http", False, [],
        "Anything with a web page: give it a name and its address."),
]

# ---------- apps with live stats (see hub_apps.py): what each one asks for ----------

def KEY(label: str, help: str) -> Field:
    return Field("api_key", label, "password", help=help)


def USERPASS(help: str = "") -> list:
    return [Field("username", "Username"), Field("password", "Password", "password", help=help)]


ARR_KEY = KEY("API key", "In the app: Settings > General > API Key.")
LIVE = {
    "sonarr": ([ARR_KEY], "Missing episodes, download queue, and health warnings."),
    "radarr": ([ARR_KEY], "Missing movies, download queue, and health warnings."),
    "lidarr": ([ARR_KEY], "Missing albums, download queue, and health warnings."),
    "readarr": ([ARR_KEY], "Missing books, download queue, and health warnings."),
    "prowlarr": ([ARR_KEY], "Indexers enabled and failing."),
    "bazarr": ([ARR_KEY], "Episodes and movies still wanting subtitles."),
    "adguard": (USERPASS("The username and password you log in to AdGuard Home with."), "Queries, blocked, and blocked %."),
    "pihole": ([Field("password", "Password", "password",
                      help="Pi-hole 6: your web password, or an app password (Settings > Web interface / API). "
                           "Pi-hole 5: the API token (Settings > API). Leave blank if Pi-hole has no password.")],
               "Queries, blocked, and blocked %. Works with Pi-hole 5 and 6."),
    "technitium": ([KEY("API token", "Administration > Sessions > Create Token.")], "Queries and blocked today."),
    "qbittorrent": (USERPASS("Your qBittorrent Web UI login. Leave blank if this server is on its bypass list."),
                    "Leeching, seeding, and speeds."),
    "transmission": (USERPASS("Only if you set a username and password in Transmission."), "Active torrents and speeds."),
    "sabnzbd": ([KEY("API key", "Config > General > Security > API Key.")], "Queue, speed, and time left."),
    "plex": ([KEY("Plex token", "Open any movie in Plex's web page > ... > Get Info > View XML, and paste the whole "
                                "address from the address bar. RambleBase picks out the token.")],
             "Movies, TV shows, and what's playing now."),
    "jellyfin": ([KEY("API key", "Dashboard > API Keys > +.")], "Movies, shows, episodes, and what's playing."),
    "emby": ([KEY("API key", "Settings > Advanced > API Keys > New API Key.")], "Movies, shows, episodes, and what's playing."),
    "tautulli": ([KEY("API key", "Settings > Web Interface > API key.")], "Streams, transcodes, and bandwidth."),
    "seerr": ([KEY("API key", "Settings > General > API Key.")], "Requests pending, processing, available, and open issues."),
    "jellyseerr": ([KEY("API key", "Settings > General > API Key.")], "Requests pending, processing, available, and open issues."),
    "immich": ([KEY("API key", "From an admin account: Account Settings > API Keys > New API Key.")],
               "Photos, videos, and storage used."),
    "uptimekuma": ([KEY("API key", "Settings > API Keys > Add API Key.")], "Monitors up and down, with a details page."),
    "grafana": ([Field("api_key", "Service account token (optional)", "password",
                       help="Administration > Users and access > Service accounts > Add service account "
                            "(role Viewer) > Add service account token. Without it the tile shows version and health only.")],
                "Alerts firing now, number of dashboards, and version."),
    "glances": ([], "CPU, RAM and swap for the machine Glances runs on (start it with glances -w)."),
    "scrutiny": ([], "Disks, any failing, and the hottest temperature."),
    "portainer": ([KEY("Access token", "My account (top right) > Access tokens > Add access token."), SSL_FIELD],
                  "Containers running, stopped, and unhealthy."),
    "homeassistant": ([KEY("Long-lived access token", "Your profile (bottom left) > Security > Long-lived access tokens > Create token."),
                       Field("entities", "Entities to show (optional, up to 4, comma-separated)",
                             placeholder="sensor.living_room_temperature, lock.front_door",
                             help="Their names and values appear on the tile. Leave blank for a count of everything.")],
                      "Up to 4 of your sensors, switches or locks, or a count of everything."),
    "frigate": ([Field("username", "Username (only if you use the login port 8971)"),
                 Field("password", "Password (only if you use the login port 8971)", "password",
                       help="Leave both blank and use port 5000."),
                 SSL_FIELD],
                "Use http://FRIGATE-IP:5000. It gives the same numbers as the login port 8971, needs no "
                "password, and the TV's camera view uses it too. Keep 5000 inside your home "
                "network (never forward it to the internet). Shows cameras streaming, detector speed and uptime."),
    "unifi": ([KEY("API key", "In UniFi Network, click the plug icon (Integrations) in the narrow icon bar on the far left, "
                              "or open https://YOUR-CONSOLE-IP/network/default/integrations. Then Create New API Key. "
                              "Older versions: Settings > Control Plane > Integrations. Log in as the owner or a super "
                              "admin, and make it on the console itself, not on unifi.ui.com."),
               Field("site", "Site name (optional)", placeholder="Default"), SSL_FIELD],
              "Devices online and clients connected."),
    "opnsense": ([Field("api_key_id", "API key", placeholder="the 'key' line from apikey.txt",
                        help="Best: a user just for this. System > Access > Users > Add, with only the privileges "
                             "'System: Gateways' and 'System: Firmware'. Then on that user: API keys > + . "
                             "OPNsense downloads apikey.txt with the key and secret."),
                  Field("api_secret", "API secret", "password", help="The 'secret' line from apikey.txt."),
                  SSL_FIELD],
                 "Gateways online and firmware updates waiting."),
    "pfsense": ([KEY("API key", "pfSense has no built-in API: install the free community REST API package "
                                "(github.com/pfrest/pfSense-pkg-RESTAPI), then System > REST API > Keys > Add. "
                                "Reinstall the package after every pfSense update."), SSL_FIELD],
                "CPU, RAM, gateways and uptime (needs the REST API package)."),
    "octoprint": ([KEY("API key", "Settings > Application Keys (or Settings > API).")], "Print progress, time left, temperatures."),
    "mainsail": ([], "Print state, progress and temperatures (via Moonraker, no key needed)."),
    "fluidd": ([], "Print state, progress and temperatures (via Moonraker, no key needed)."),
}
LIVE["nut"] = ([Field("ups_name", "UPS name (optional)", help="Leave blank to use the first UPS the NUT server has.")],
               "The computer running NUT (often a Raspberry Pi), port 3493. Shows the battery charge, "
               "time left and load, a UPS line on the home screen, and a pop-up when the power goes out.")

for _a in CATALOG:
    if _a.id in LIVE:
        _a.stats = True
        _a.fields, _a.help = LIVE[_a.id]


# ---------- apps that also switch on something on the TV ----------
#
# Adding one of these does two things: a Homelab tile (optional, the tickbox) and a TV feature
# (Plex rows, the camera view, the Requests tile...). Their extra settings are asked for in the same
# form. The first tile of each kind drives the feature; see _sync_feature in app.py.

TILE_FIELD = Field("tile", "Also show it as a tile on the Homelab screen", "checkbox", default=True)
FEATURE_OF = {"plex": "plex", "jellyfin": "jellyfin", "seerr": "seerr", "jellyseerr": "seerr",
              "tunarr": "tunarr", "frigate": "frigate", "nut": "ups"}
TV_FEATURE = {
    "plex": ([], "On the TV: Continue Watching and Recently Added rows. Each TV picks which of the two it "
                 "shows in its Home screen rows card."),
    "jellyfin": ([Field("user", "Jellyfin user for Continue Watching (optional)",
                        help="Whose Continue Watching to show. Blank = the first user.")],
                 "On the TV: Continue Watching and Recently Added rows. Each TV picks which of the two it "
                 "shows in its Home screen rows card."),
    "seerr": ([], "On the TV: a Requests tile, so the family can search for a movie or show and request it."),
    "jellyseerr": ([], "On the TV: a Requests tile, so the family can search for a movie or show and request it."),
    "tunarr": ([], "On the TV: a Live TV row and a TV guide for your Tunarr channels."),
    "frigate": ([Field("idle_minutes", "Minutes with no remote presses before the camera view comes up",
                       placeholder="10", default="10",
                       help="New TVs start with this. Each TV can change it in its Screen and timers card."),
                 Field("standby_stream", "Camera view stream", placeholder="birdseye", default="birdseye",
                       help="birdseye shows every camera at once. For live video turn on "
                            "birdseye: restream: true in Frigate; without it the TV shows snapshots."),
                 Field("cameras", "Cameras for the snapshot view (comma-separated)",
                       placeholder="driveway, front_door", help="Blank = every camera Frigate has."),
                 Field("alerts", "Pop up on the TV when a person shows up", "checkbox", default=True),
                 Field("cooldown_seconds", "Seconds before the same camera can pop up again", placeholder="120",
                       default="120"),
                 Field("require_zone", "Only when the person is inside a zone you drew in Frigate", "checkbox",
                       default=False)],
                "On the TV: the camera view when nobody's using the remote, and person pop-ups over any app."),
    "nut": ([], ""),
}
for _a in CATALOG:
    if _a.id in TV_FEATURE:
        extra, what = TV_FEATURE[_a.id]
        _a.fields = list(_a.fields) + list(extra) + [TILE_FIELD]
        _a.help = " ".join(x for x in (_a.help, what) if x)

BY_ID = {a.id: a for a in CATALOG}


def as_json() -> list:
    return [{"id": a.id, "name": a.name, "category": a.category, "port": a.port, "icon": a.icon,
             "scheme": a.scheme, "stats": a.stats, "help": a.help, "tv_feature": a.id in FEATURE_OF,
             "fields": [f.__dict__ for f in a.fields]} for a in CATALOG]
