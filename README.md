# RambleBase

One dashboard for your homelab, served from your own server. Open it in any browser on your desktop as a
Heimdall-style start page with live stats, and use the same dashboard as your Fire TV's home screen.

- **Your apps only.** One clean row, no ads, no Amazon rows. Your sticks report what's installed, and you
  pick and order the row on the settings page. Open the home screen in a computer's browser and the
  same tiles open the websites instead (Netflix opens netflix.com, Plex opens your own Plex server).
- **Switch on what you have.** Every homelab feature has an on/off switch on a settings page.
  Don't run Frigate or Plex? Leave them off and they never show up on the TV.
- **Request movies and shows from the couch** (Seerr / Overseerr / Jellyseerr).
- **Cameras when nobody's watching** (Frigate Birdseye), with person pop-ups over any app.
  No cameras? Standby is a big drifting clock instead.
- **Your own Live TV channels** with a TV guide (Tunarr).
- **Your streaming apps up top.** A **Get apps** tile opens Amazon's Appstore. Anything you install there
  shows up on the Watch row by itself when you come back, and you can switch apps off or reorder them on the settings page.
- **Plex and Jellyfin rows:** Continue Watching, Recently Added, and **Suggested** (unwatched, well-rated picks).
  Rest on a Suggested tile and its trailer plays in a window at the top right; press it for the summary,
  **Play trailer** and **Watch**. Plex usually has no trailers of its own, so paste a free **TMDB** key in the
  settings page's **Trailers** card and each title gets its official YouTube trailer (only titles in your library).
  Without a key it uses what Plex and Jellyfin have: Jellyfin's YouTube links, or trailers saved next to your movies.
- **A Homelab screen, like Heimdall:** pick from about 100 homelab apps and each becomes a tile with its
  icon and an up/down check. About 30 of them also show live numbers, Heimdall-style: Proxmox, TrueNAS,
  Sonarr, Radarr, Lidarr, Readarr, Prowlarr, Bazarr, AdGuard, Pi-hole, Technitium, qBittorrent,
  Transmission, SABnzbd, Plex, Jellyfin, Emby, Tautulli, Seerr, Jellyseerr, Immich, Uptime Kuma, Glances,
  Scrutiny, Portainer, Home Assistant, Frigate, UniFi, OctoPrint and Klipper (Mainsail/Fluidd).
- **Alerts over any app:** if a Homelab tile goes red (an app down, a pool degraded, a monitor failing),
  a pop-up appears over whatever is playing and a banner stays on the home screen until it's fixed.
  The UPS (NUT) warns when the power goes out.
- **Your colours.** Pick an accent colour and background on the settings page (Look and colours),
  with a live preview. Up/down dots stay green and red so they keep their meaning.
- **One-command updates.** Run `./scripts/update.sh` and every TV picks up the new version, no reinstalling.

It's two pieces:

| Piece | Where it runs | What it does |
|---|---|---|
| **Server** | A Docker container on any box on your network | Serves the home screen, the settings page, and talks to your homelab |
| **Stick app** | The Fire TV Stick | Takes over the Home button, launches your apps, switches to standby when idle |

All the screens are web pages from the server, so changing the look, the apps or a setting never
means reinstalling anything on the stick.

---

## What you need

### A Fire TV device that runs **Fire OS**, not Vega OS

Amazon's newest sticks run **Vega OS**, which can't install outside apps at all. Those will not work.

| Device | Works? |
|---|---|
| Fire TV Stick 4K Select | ❌ Vega OS |
| Fire TV Stick HD (2026) | ❌ Vega OS |
| Fire TV Stick 4K Max (2nd gen, 2023) | ✅ Fire OS 8, should work, not tested yet |
| Fire TV Stick 4K Plus | ✅ Fire OS 8, should work, not tested yet |
| Fire TV Cube | ✅ Fire OS, should work, not tested yet |
| Fire TV Stick 3rd gen / Lite / older 4K | ✅ Fire OS 7, **tested** (3rd gen, Fire OS 7.7.1.7) |

**Check before you buy or set up:** *Settings → My Fire TV → About*. It must say **Fire OS**.

Tip: once it's set up, block Amazon's update servers in your DNS (Pi-hole / AdGuard) so a future update
can't break the Home button takeover:

```
softwareupdates.amazon.com
d1s31zyz7dcc2d.cloudfront.net
```

(That also stops security updates. Your call.)

### A box to run the server

Anything on your home network with **Docker + Docker Compose** that stays on: a VM, an LXC with Docker,
a Raspberry Pi 4/5, an old PC. It must be on the same network as the stick.

### Optional: the homelab apps it can talk to

All optional. Switch on the ones you have on the settings page.

| App | What it adds | Usual port |
|---|---|---|
| Frigate | Camera standby view + person pop-ups | 5000 |
| Seerr / Overseerr / Jellyseerr | Request screen | 5055 |
| Plex | Continue Watching + Recently Added rows | 32400 |
| Jellyfin | Continue Watching + Recently Added rows | 8096 |
| Tunarr | Live TV channels + TV guide | 8000 |
| NUT | UPS battery + power-out alerts | 3493 |
| Anything with a web page | A tile with an up/down check + down alerts | any |

---

## Getting started (from scratch)

Replace `SERVER-IP` with your Docker box's IP and `STICK-IP` with the stick's IP everywhere below.

### 1. Get the code onto your Docker box

```
sudo apt update && sudo apt install -y git && git clone https://github.com/RamblingTech/ramblebase-hub.git && cd ramblebase-hub
```

### 2. Tell it which stick to install on

```
cp .env.example .env && nano .env
```

Set `STICKS=` to your stick's IP (several sticks: comma-separated). Save: **Ctrl+X**, **Y**, **Enter**.

### 3. Start the server

```
docker compose up -d --build && docker compose logs --tail 20 ramblebase
```

### 4. Switch on your apps

Open `http://SERVER-IP:8088/setup` in a browser on your PC or phone.

- Under **Homelab apps** press **+ Add an app** for each app you have, type its address, press **Test**, then **Save**.
  Adding **Plex** or **Jellyfin** turns on their media rows, **Seerr** the Requests tile, **Frigate** the camera view
  and person pop-ups, **Tunarr** Live TV, and **UPS (NUT)** the battery line and power alerts. Their extra settings
  (standby minutes, cameras, pop-ups...) are in the same form. Untick **Also show it as a tile** if you only want
  the TV feature.
- Weather: type your town, press **Find**, pick it, **Save**.
- Background photos: pick a TV at the top, then **+ Add photos** (or drag them onto the box). Each TV has its own
  photos (saved in `backgrounds/tv-<its ID>/`). Any size; they're cropped to fit.
- Anything you don't add simply doesn't appear on the TV.

Check the home screen in a browser: `http://SERVER-IP:8088`

> Prefer files? Everything on that page is saved in `config/ramblebase.yaml`, so `nano` works too
> (`docker compose restart ramblebase` after editing). API keys and tokens are kept in
> `config/secrets.yaml`, which is never committed.

### 5. Get the stick ready

On the stick:

1. *Settings → My Fire TV → About* → highlight the device name → press the center button **7 times**
   until it says you're a developer.
2. *Back* → *Developer Options* → turn on **ADB Debugging**.
3. *About → Network* → note the stick's IP address (that's the one in `STICKS`).

### 6. Build the stick app

```
docker compose --profile build run --rm apkbuilder
```

The first build takes 10–15 minutes (it downloads the Android tools once). It ends with
`APK ready: apk/ramblebase.apk`.

> **Back up the `android-keys/` folder** it creates. That's the app's signing key. Lose it and
> future updates won't install over the top (you'd have to uninstall and reinstall once).

### 7. Install it on the stick

```
docker compose --profile build run --rm stickupdate
```

The first time, the TV asks **Allow USB debugging?** Tick *Always allow from this computer*, press
**OK**, then run the same command again. It ends with `updated stick STICK-IP (server http://SERVER-IP:8088/)`.

That one command installs the app, tells it where your server is, hands it the Home button, and turns
off Amazon's screensaver. Run it again any time to repair a stick.

### 8. Test it

- Press **Home** → RambleBase.
- Open an app, press **Home** → back to RambleBase.
- Leave it alone for `idle_minutes` (10 by default) with nothing playing → standby comes up.
  Any button → back home.

---

## More than one TV

Every Fire Stick gets its own settings. Put all their IPs in `STICKS=` (comma-separated) and run step 7 again.

- The first time a stick connects it **starts blank**: just the clock, the weather and a **+ Get apps** tile.
- On the settings page, pick it in **Settings for** at the top. These cards are then just for that TV:
  **Home screen rows** (Homelab, Plex, Jellyfin, Live TV, Requests, Cameras), **Screen and timers**
  (screen edges, standby, quiet hours), **Look and colours** and the **Watch row**.
- **Home screen rows** also sets the **order** of the groups (Watch, Homelab, Continue Watching, Live TV,
  Recently Added, Home tiles) with ↑ ↓. Pick **Computer / main** to set the order a browser shows.
- Everything under **Shared by all TVs** (Plex, Frigate, Seerr, Homelab tiles...) is set up once.
- Each stick is known by Android's device ID, so it keeps its settings even if its IP changes.
  Rename it or **Forget this TV** from the same bar. They're saved under `tvs:` in `config/ramblebase.yaml`.
- **Computer / main** is what a computer's browser shows.
- **Push:** a TV only picks up saved changes when you press **Push to this TV** (or **Push to every screen** under
  Computer / main) at the top of the settings page. It updates within about 10 seconds, without reloading, so
  a TV never flashes or redraws itself while you're still making changes.
- **See this TV's screen** (next to the TV's name) opens the home screen in your browser exactly as that TV
  shows it: its rows, order, apps, colours and photos. Handy for setting up a TV from your desk.

---

## Homelab screen: adding your apps

On the settings page, open **Homelab apps** → **+ Add an app**, pick an app (or search), type its address,
press **Test**, then **Save**. Apps with live stats ask for what they need (an API key, or a username and
password) and say where to find it. Ticked "Show on the home screen" (the default), a tile also appears in
the **Homelab** row under your apps, as a quick view that updates every 30 seconds. On the TV, the
**Homelab** tile opens the full screen with every app grouped by category. In a PC browser, clicking a tile opens
that app, like Heimdall.

**Proxmox (live stats): a read-only user, not root.** In the Proxmox web page, click a node → **Shell**:

```
pveum user add ramblebase@pve --comment "RambleBase read-only" && pveum acl modify / --users ramblebase@pve --roles PVEAuditor && pveum user token add ramblebase@pve dashboard --privsep 0
```

That makes a user that can look but never change anything (role **PVEAuditor**), and a token for it.
Copy the `value` it prints (shown only once). In RambleBase use token ID `ramblebase@pve!dashboard`,
that value as the secret, and the address `https://PROXMOX-IP:8006`.

Why not a token under root? A root token is only read-only if *Privilege Separation* stays ticked and the
role is added separately. One wrong tick gives it full control. A read-only user can't be made more
powerful by a token setting.

**TrueNAS (live stats):** your user icon (top right) → *My API Keys* → *Add*. Use an `https://` address:
TrueNAS switches off any API key that's used over plain http. Works with TrueNAS 25.04 and newer
(including 26, which removed the old API).

Icons come from the free [dashboard-icons](https://github.com/homarr-labs/dashboard-icons) collection and
are saved in `config/icons` the first time they're used.

---

## Frigate: turning on Birdseye

For live video in standby (instead of snapshots), add this to Frigate's config at the top level
(no spaces before `birdseye:`), then **Save & Restart**:

```yaml
birdseye:
  enabled: true
  mode: continuous
  restream: true
  width: 1280
  height: 960
  quality: 8
```

Use `height: 720` if your cameras are 16:9 rather than 4:3. Check it at `http://FRIGATE-IP:5000/#birdseye`.

Person pop-ups also need Frigate's object detection switched on (`detect: enabled: true`).

---

## Updating

```
cd ~/ramblebase-hub && ./scripts/update.sh
```

It downloads any changes, rebuilds the server (the TVs reload themselves within about 10 seconds), and
only if the stick app changed, rebuilds it and installs it on your sticks. If nothing changed it says
so and does nothing.

## Optional: debloat the stick

Behind RambleBase, Amazon's extras still run: telemetry, crash reports, Amazon Music, Photos, Luna, Live
Shopping and so on. Switching them off gives a 1 GB stick more memory for your apps. **Nothing is uninstalled**:
it only disables them, and one command switches them all back on.

```
cd ~/ramblebase-hub && docker compose --profile build run --rm stickupdate sh /scripts/debloat.sh
```

It runs on every stick in `STICKS`, prints what it switched off, and skips anything your stick doesn't have.
Then restart the stick (*Settings → My Fire TV → Restart*).

| Add after `debloat.sh` | What it does |
|---|---|
| `--updates` | Also switches off Amazon's system updates (and with them security updates: your call) |
| `--alexa` | Also switches off Alexa (voice search on the remote stops working) |
| `--undo` | Switches everything in the list back on |

It never touches what RambleBase or the stick needs: Amazon's launcher (Fire TV Settings and the Appstore
search live in it), the Appstore (**+ Get apps**), the keyboard, Settings, the remote, casting or Prime Video.
The full list, with what each one is, is at the top of `scripts/debloat.sh`.

## Undo everything

From a PC with ADB (Windows: `winget install Google.PlatformTools`, then a new **Command Prompt**):

```
adb connect STICK-IP:5555 && adb uninstall com.theramblingtech.ramblebase
```

Amazon's home screen comes straight back.

---

## Troubleshooting — The Common Snags

- **The clock or weather is cut off at the top or edges** → your TV is zooming in (overscan). First look in the
  TV's own menu or remote for a picture size called **Dot by Dot**, **Just Scan**, **Full Pixel** or **Native**. If it has
  none, open the settings page → **Screen and timers** → slide **Screen edges** to 3, save, and go up until it fits.
- **"RambleBase doesn't know where its server is yet"** on the TV → run step 7 again.
  If it says it couldn't work out the server's address, add `SERVER_URL=http://SERVER-IP:8088/` to `.env`.
- **"RambleBase can't reach the server"** → the container is down. `docker compose ps`, then press
  **Try again** on the TV.
- **`stickupdate` says FAILED** → the stick is off, ADB Debugging is off, or you haven't approved this
  server on the TV yet (look for the prompt, tick *Always allow*).
- **A Homelab app is red, or its TV feature doesn't show** → on the settings page press **Edit** on it, then
  **Test** to see what's wrong (usually the address or key). Also check that TV's **Home screen rows** card.
- **Settings page says it couldn't save** → `config` must not be mounted read-only in `docker-compose.yml`.
- **Standby shows snapshots instead of smooth video** → Birdseye `restream: true` is missing in Frigate.
- **No person pop-ups** → Frigate's detection is off, or nobody's been seen yet. Check Frigate's *Review* page.
- **UPS Test fails** → NUT only answers machines it's told to: set `LISTEN 0.0.0.0 3493` in `upsd.conf`
  on the NUT box and allow this server in `upsd.users`.
- **A Homelab tile is red but the app is fine** → press Edit on it and Test: the message says what's wrong (wrong port, key or protocol).
- **Home button shows Amazon's screen and stays there** → Fire OS switched the takeover off (it does this
  sometimes after a restart or an Amazon update). Since stick app 1.13 RambleBase switches it back on by
  itself: at start-up, after an update, and every 5 minutes. If it still happens, run step 7 again.

## Known limits

- **Not tested on Fire OS 8 yet** (4K Max 2nd gen, 4K Plus). It should work. Reports welcome.
- **The Fire TV Settings tile** opens Settings but can bounce back to RambleBase. Hold **Home** for
  2 seconds → *Settings* instead.
- **Pausing counts as idle.** A paused movie with nobody touching the remote switches to standby
  after `idle_minutes`.
- **The settings page has no password by default.** Anyone on your network can open it. Set
  `SETUP_PIN` in `.env` to require a PIN.
- **Google TV / Chromecast with Google TV** isn't supported (different home screen app).
- **Amazon can break the Home button takeover** with a firmware update. Another reason to block updates.

## Credits

Trailers (optional): this product uses the TMDB API but is not endorsed or certified by TMDB.
Each person uses their own free TMDB key; RambleBase never ships one.
