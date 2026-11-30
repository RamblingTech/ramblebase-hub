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
    Field("token_id", "API token ID", placeholder="root@pam!ramblebase",
          help="Datacenter > Permissions > API Tokens > Add. User root@pam, Token ID ramblebase. "
               "Copy the Token ID it shows (looks like root@pam!ramblebase)."),
    Field("secret", "API token secret", "password",
          help="Shown once when you create the token. Then: Datacenter > Permissions > Add > "
               "API Token Permission, Path /, your token, Role PVEAuditor (read-only)."),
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
    App("plex", "Plex", "Media", 32400, "plex"),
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

BY_ID = {a.id: a for a in CATALOG}


def as_json() -> list:
    return [{"id": a.id, "name": a.name, "category": a.category, "port": a.port, "icon": a.icon,
             "scheme": a.scheme, "stats": a.stats, "help": a.help,
             "fields": [f.__dict__ for f in a.fields]} for a in CATALOG]
