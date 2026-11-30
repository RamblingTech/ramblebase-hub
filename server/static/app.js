/* RambleBase dashboard. Runs inside the Fire Stick app's WebView.
   window.RambleBase is the native bridge (only present on the stick). */
(function () {
  'use strict';
  var N = window.RambleBase || null;
  // On a stick: "?stick=ID&name=NAME", so the server sends this TV's own settings (see tvs.py).
  // In a computer's browser (or an older stick app) it's empty and you get the main settings.
  var STICK = '';
  try { STICK = N && N.stickQuery ? '?' + N.stickQuery() : ''; } catch (e) {}
  // In a browser, /?tv=ID shows exactly what that Fire TV looks like (its rows, apps, colours, photos).
  var PREVIEW_TV = !N ? (new URLSearchParams(location.search).get('tv') || '') : '';
  if (PREVIEW_TV) STICK = '?stick=' + encodeURIComponent(PREVIEW_TV) + '&preview=1';
  var cfg = null;
  var current = 'home';
  var standbyTemp = null;
  var lastHomeFocus = null;

  function $(s) { return document.querySelector(s); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function getJSON(url, opts) {
    return fetch(url, opts).then(function (r) {
      if (r.ok) return r.json();
      // Pass the server's explanation along so the screen can show it.
      return r.json().then(function (b) { throw new Error(b.detail || ('Error ' + r.status)); },
                           function () { throw new Error('Error ' + r.status); });
    });
  }
  function toast(msg, isError) {
    var t = $('#toast');
    t.textContent = msg;
    t.className = 'toast' + (isError ? ' error' : '');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.className = 'toast hidden'; }, 3500);
  }

  /* ---------------- views ---------------- */
  // In a computer's browser, each screen you open gets a history entry, so the browser's Back
  // button steps back through RambleBase instead of leaving it. (On the stick, Back is handled
  // by the stick app, which calls rbBack directly, so none of this runs there.)
  var fromHistory = false;
  window.addEventListener('popstate', function () {
    if (N || current === 'home') return;
    fromHistory = true;
    try { window.rbBack(); } finally { fromHistory = false; }
  });

  function show(name) {
    if (!N && !fromHistory && name !== 'home' && name !== current) history.pushState({ rb: name }, '');
    if (current === 'home') lastHomeFocus = document.activeElement;
    if (current === 'standby' && name !== 'standby') stopStandby();
    if (current === 'live' && name !== 'live') stopTV();
    stopPreview();
    current = name;
    var views = document.querySelectorAll('.view');
    for (var i = 0; i < views.length; i++) views[i].classList.toggle('active', views[i].id === name);
    document.body.classList.toggle('on-home', name === 'home');
    if (name !== 'standby' && location.hash) history.replaceState(null, '', '/');
    if (name === 'home') {
      refreshHome();
      focusFirst(lastHomeFocus && document.body.contains(lastHomeFocus) ? lastHomeFocus : null);
    } else if (name === 'requests') {
      loadRecent();
      $('#search').focus();
    } else if (name === 'standby') {
      startStandby();
    } else if (name === 'guide') {
      loadGuide();
    } else if (name === 'lab') {
      loadLab(true);
    }
  }

  /* ---------------- D-pad navigation ---------------- */
  function focusables() {
    var scope = !$('#trailer').classList.contains('hidden') ? $('#trailer')
      : !$('#info').classList.contains('hidden') ? $('#info')
      : $('#confirm').classList.contains('hidden') ? $('.view.active') : $('#confirm');
    var all = scope.querySelectorAll('.f');
    var out = [];
    for (var i = 0; i < all.length; i++) {
      if (all[i].offsetParent !== null) out.push(all[i]);
    }
    return out;
  }
  function focusFirst(pref) {
    var list = focusables();
    var target = pref && list.indexOf(pref) >= 0 ? pref : list[0];
    if (target) target.focus();
  }
  function move(dir) {
    var list = focusables();
    var cur = document.activeElement;
    if (list.indexOf(cur) < 0) { focusFirst(); return; }
    var a = cur.getBoundingClientRect();
    var ax = a.left + a.width / 2, ay = a.top + a.height / 2;
    var best = null, bestScore = Infinity;
    list.forEach(function (e) {
      if (e === cur) return;
      var b = e.getBoundingClientRect();
      var bx = b.left + b.width / 2, by = b.top + b.height / 2;
      var dx = bx - ax, dy = by - ay, main, cross;
      if (dir === 'left') { if (dx >= -5) return; main = -dx; cross = Math.abs(dy); }
      if (dir === 'right') { if (dx <= 5) return; main = dx; cross = Math.abs(dy); }
      if (dir === 'up') { if (dy >= -5) return; main = -dy; cross = Math.abs(dx); }
      if (dir === 'down') { if (dy <= 5) return; main = dy; cross = Math.abs(dx); }
      var score = main + cross * 2.5;
      if (score < bestScore) { bestScore = score; best = e; }
    });
    if (best) {
      best.focus();
      if (best.scrollIntoView) best.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
  }
  var KEYDIR = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down',
                 Left: 'left', Right: 'right', Up: 'up', Down: 'down' };

  document.addEventListener('keydown', function (ev) {
    if (current === 'standby') {
      ev.preventDefault();
      show('home');
      return;
    }
    if (current === 'live') { liveKey(ev); return; }
    // Computer keyboard: Esc (or Backspace outside a text box) works like the remote's Back button.
    if (!N && (ev.key === 'Escape' || (ev.key === 'Backspace' && document.activeElement.tagName !== 'INPUT'))) {
      ev.preventDefault();
      var popup = !$('#trailer').classList.contains('hidden') || !$('#info').classList.contains('hidden');
      if (!popup && current !== 'home' && history.state && history.state.rb) history.back(); else window.rbBack();
      return;
    }
    var dir = KEYDIR[ev.key];
    if (!dir) return;
    var a = document.activeElement;
    if (a && a.tagName === 'INPUT' && (dir === 'left' || dir === 'right')) return;
    ev.preventDefault();
    move(dir);
  });

  /* Back button (called by the native app). Returns true if handled. */
  window.rbBack = function () {
    if (!$('#trailer').classList.contains('hidden')) { closeTrailer(); return true; }
    if (!$('#info').classList.contains('hidden')) { closeInfo(); return true; }
    if (!$('#confirm').classList.contains('hidden')) { closeConfirm(); return true; }
    if (current === 'labd') { show(labdFrom); return true; }
    if (current !== 'home') { show('home'); return true; }
    return true;
  };
  window.rbStandby = function () { if (cfg) show('standby'); };
  window.rbHome = function () { if (current !== 'home') show('home'); };

  /* ---------------- home ---------------- */
  function tick() {
    var d = new Date();
    var t = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    $('#clock').textContent = t;
    $('#sb-clock').textContent = t + (standbyTemp != null ? '  ·  ' + standbyTemp + '°' : '');
    $('#date').textContent = d.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' });
  }

  function installTile(a) {
    var b = el('button', 'tile f get-apps');
    if (a.icon && a.icon_kind === 'logo') {
      var pic = el('img'); pic.className = 'get-logo'; pic.alt = '';
      pic.onerror = function () { pic.remove(); };
      pic.src = a.icon; b.appendChild(pic);
    }
    b.appendChild(el('span', 'tile-label', a.name));
    b.appendChild(el('span', 'tile-sub', 'Press to install'));
    b.addEventListener('click', function () {
      var ok = N.openAppStore ? N.openAppStore(a.name) : N.launch('com.amazon.venezia');
      if (!ok) toast("Couldn't open the Appstore", true);
    });
    return b;
  }

  function renderApps() {
    var row = $('#apps');
    row.innerHTML = '';
    (cfg.apps || []).forEach(function (a) {
      // On the row but not on this stick yet (added on the settings page): a tile that opens the Appstore.
      if (N && N.isInstalled && !N.isInstalled(a.package)) { row.appendChild(installTile(a)); return; }
      var b = el('button', 'tile f');
      var icon = N && N.getIcon ? N.getIcon(a.package) : '';
      if (icon) {
        var img = el('img');
        img.src = icon;
        img.alt = a.name;
        b.appendChild(img);
      } else if (a.icon) {
        // In a computer's browser: the banner a stick sent, or the app's logo, with its name under it.
        var pic = el('img');
        pic.alt = '';
        if (a.icon_kind === 'logo') { b.classList.add('logo-tile'); b.appendChild(pic); b.appendChild(el('span', 'tile-label', a.name)); }
        else b.appendChild(pic);
        pic.onerror = function () { b.classList.remove('logo-tile'); b.innerHTML = ''; b.appendChild(el('span', 'tile-label', a.name)); };
        pic.src = a.icon;
      } else {
        b.appendChild(el('span', 'tile-label', a.name));
      }
      b.addEventListener('click', function () {
        // On the Fire Stick: open the app. In a computer's browser: open its website instead.
        if (N && N.launch) { if (!N.launch(a.package)) toast(a.name + " couldn't be opened", true); }
        else if (a.web) window.open(a.web, '_blank');
        else toast(a.name + ' has no website to open. Add a web address for it on the settings page.');
      });
      row.appendChild(b);
    });
    // On the stick: a tile at the end that opens Amazon's Appstore. New apps you install there
    // are added to this row by themselves when you come back.
    if ((N && (N.openAppStore || N.launch)) || PREVIEW_TV) {
      var g = el('button', 'tile f get-apps');
      g.appendChild(el('span', 'tile-icon', '+'));
      g.appendChild(el('span', 'tile-label', 'Get apps'));
      g.addEventListener('click', function () {
        if (!N) { toast('On the TV, this opens Amazon\'s Appstore'); return; }
        var ok = N.openAppStore ? N.openAppStore('') : N.launch('com.amazon.venezia');
        if (!ok) toast("Couldn't open the Appstore", true);
      });
      row.appendChild(g);
    }
  }

  // A small label so it's clear this browser is showing a TV's screen, not the desktop one.
  function showPreviewBadge(tv) {
    var b = $('#tv-badge');
    if (!b) {
      b = el('a', 'tv-badge');
      b.id = 'tv-badge';
      b.href = '/';
      b.title = 'Back to the desktop dashboard';
      document.body.appendChild(b);
    }
    b.textContent = tv && tv.id ? '📺 Showing ' + tv.name + '  ·  ✕' : 'That TV isn\'t set up any more  ·  ✕';
  }

  // Put the home screen groups in the order picked on the settings page (Home screen rows).
  // Groups switched off there are hidden.
  function applyOrder(order, hidden) {
    var home = $('#home');
    (order || []).forEach(function (k) {
      var sec = home.querySelector('.home-sec[data-key="' + k + '"]');
      if (sec) home.appendChild(sec);   // moving each to the end in turn = that order
    });
    home.querySelectorAll('.home-sec').forEach(function (sec) {
      sec.classList.toggle('hidden', (hidden || []).indexOf(sec.dataset.key) >= 0);
    });
    var f = document.activeElement;
    if (!f || f.offsetParent === null) focusFirst();
  }

  // Which homelab apps are switched on (from the /setup page). Anything off is hidden.
  function on(name) { return !!(cfg && cfg.features && cfg.features[name]); }

  function applyFeatures() {
    $('#go-requests').classList.toggle('hidden', !on('requests'));
    $('#go-cameras').classList.toggle('hidden', !on('cameras'));
    $('#go-lab').classList.toggle('hidden', !on('hub'));
    if (!on('hub')) { $('#hubrow').classList.add('hidden'); $('#hubrow-title').classList.add('hidden'); $('#hubrow').innerHTML = ''; }
    if (!on('weather')) $('#weather').innerHTML = '';
    if (!on('ups')) { $('#ups').textContent = ''; $('#ups').className = 'ups'; }
    if (!on('plex')) hidePlexRows();
    if (!on('jellyfin')) hideJellyfinRows();
    labelMediaRows();
    if (!on('livetv')) { channels = []; $('#livetv').innerHTML = ''; $('#livetv').classList.add('hidden'); $('#livetv-title').classList.add('hidden'); }
    var f = document.activeElement;
    if (!f || f.offsetParent === null) focusFirst();
  }

  function refreshHome() {
    applyFeatures();
    if (on('livetv')) loadLiveTV();
    if (on('plex')) loadPlexRows();
    if (on('jellyfin')) loadJellyfinRows();
    if (on('hub')) loadHomeLab();
    loadBanners();
    if (on('weather')) getJSON('/api/weather').then(function (w) {
      $('#weather').innerHTML = '';
      if (!w) return;
      var b = el('b', null, w.temp + '°');
      if (window.RBWeatherIcon && w.kind) b.insertAdjacentHTML('afterbegin', RBWeatherIcon(w.kind, w.day));
      $('#weather').appendChild(b);
      $('#weather').appendChild(document.createTextNode(
        (cfg.location ? cfg.location + ' · ' : '') + w.text + ' · H ' + w.high + '° L ' + w.low + '°'));
    }).catch(function () {});

    if (on('ups')) getJSON('/api/ups').then(function (u) {
      var box = $('#ups');
      if (!u) { box.textContent = ''; return; }
      box.className = 'ups' + (u.on_battery ? ' warn' : '');
      box.textContent = 'UPS ' + u.charge + '%' + (u.load != null ? ' · load ' + u.load + '%' : '') +
        (u.runtime_min != null ? ' · ' + u.runtime_min + ' min' : '') +
        (u.on_battery ? ' · ON BATTERY' : '');
    }).catch(function () {});
  }

  /* ---------------- requests (Seerr) ---------------- */
  var pending = null;

  function posterTile(item, onClick) {
    var b = el('button', 'tile poster' + (onClick ? ' f' : ''));
    if (item.poster) { var img = el('img'); img.src = item.poster; img.alt = ''; b.appendChild(img); }
    if (item.status) b.appendChild(el('span', 'badge', item.status));
    b.appendChild(el('span', 'cap', item.title + (item.year ? ' (' + item.year + ')' : '')));
    if (onClick) b.addEventListener('click', onClick);
    return b;
  }

  $('#search-form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var q = $('#search').value.trim();
    if (!q) return;
    if (!cfg.seerr_enabled) { $('#search-msg').textContent = 'Requests are not set up yet (no Seerr API key on the server).'; return; }
    $('#search-msg').textContent = 'Searching…';
    $('#search').blur();
    getJSON('/api/seerr/search?q=' + encodeURIComponent(q)).then(function (list) {
      var grid = $('#results');
      grid.innerHTML = '';
      $('#search-msg').textContent = list.length ? '' : 'Nothing found for "' + q + '".';
      list.forEach(function (item) {
        grid.appendChild(posterTile(item, function () { openConfirm(item); }));
      });
      focusFirst(grid.querySelector('.f'));
    }).catch(function (e) { $('#search-msg').textContent = "Couldn't search: " + e.message; });
  });

  function openConfirm(item) {
    pending = item;
    $('#confirm-poster').src = item.poster || '';
    $('#confirm-poster').classList.toggle('hidden', !item.poster);
    var ready = item.status === 'Ready to watch';
    $('#confirm-yes').classList.toggle('hidden', ready);
    $('#confirm-no').textContent = ready ? 'OK' : 'Cancel';
    $('#confirm-title').textContent = item.title + (item.year ? ' (' + item.year + ')' : '');
    var already = item.status === 'Ready to watch' ? 'This is already in Plex. ' :
      item.status ? 'Status: ' + item.status + '. ' : '';
    $('#confirm-text').textContent = already + (item.type === 'tv' ? 'TV show — all seasons.' : 'Movie.');
    $('#confirm').classList.remove('hidden');
    (ready ? $('#confirm-no') : $('#confirm-yes')).focus();
  }
  function closeConfirm() {
    $('#confirm').classList.add('hidden');
    focusFirst($('#results .f'));
  }
  $('#confirm-no').addEventListener('click', closeConfirm);
  $('#confirm-yes').addEventListener('click', function () {
    var item = pending;
    closeConfirm();
    getJSON('/api/seerr/request', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: item.id, type: item.type })
    }).then(function () {
      toast('Requested ' + item.title + '!');
      loadRecent();
    }).catch(function (e) { toast("That request didn't go through: " + e.message, true); });
  });

  function loadRecent() {
    if (!cfg || !cfg.seerr_enabled) return;
    getJSON('/api/seerr/recent').then(function (list) {
      var row = $('#recent');
      row.innerHTML = '';
      list.forEach(function (item) { row.appendChild(posterTile(item, null)); });
    }).catch(function () {});
  }

  $('#go-requests').addEventListener('click', function () { show('requests'); });
  $('#go-cameras').addEventListener('click', function () { show('standby'); });
  $('#go-lab').addEventListener('click', function () { show('lab'); });
  $('#go-settings').addEventListener('click', function () {
    if (N && N.openSettings) N.openSettings(); else toast('Settings open on the Fire Stick only');
  });


  /* ---------------- live tv (Tunarr) ---------------- */
  var channels = [], chIndex = 0, hls = null, infoTimer = null, tvRetry = null;

  function hhmm(sec) {
    return new Date(sec * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  }

  function loadLiveTV() {
    getJSON('/api/livetv').then(function (list) {
      channels = list || [];
      var row = $('#livetv');
      var has = channels.length > 0;
      row.classList.toggle('hidden', !has);
      $('#livetv-title').classList.toggle('hidden', !has);
      // Update captions in place if the channel list is unchanged (keeps the remote's focus).
      var tiles = row.querySelectorAll('.channel');
      if (tiles.length === channels.length) {
        channels.forEach(function (ch, i) {
          tiles[i].querySelector('.ch-now').textContent = ch.now ? ch.now.title : '';
        });
        return;
      }
      row.innerHTML = '';
      var g = el('button', 'tile f guide-tile');
      g.appendChild(el('span', 'tile-icon', '▦'));
      g.appendChild(el('span', 'tile-label', 'TV Guide'));
      g.addEventListener('click', function () { show('guide'); });
      row.appendChild(g);
      channels.forEach(function (ch, i) {
        var b = el('button', 'tile channel f');
        if (ch.logo) {
          var img = el('img');
          img.onerror = function () { img.remove(); };
          img.src = ch.logo; img.alt = '';
          b.appendChild(img);
        }
        b.appendChild(el('span', 'ch-num', ch.number));
        var cap = el('span', 'ch-cap');
        cap.appendChild(el('div', 'ch-name', ch.name));
        cap.appendChild(el('div', 'ch-now', ch.now ? ch.now.title : ''));
        b.appendChild(cap);
        b.addEventListener('click', function () { playChannel(i); });
        row.appendChild(b);
      });
    }).catch(function () {});
  }

  function showInfo() {
    var ch = channels[chIndex];
    if (!ch) return;
    $('#tv-num').textContent = ch.number;
    $('#tv-name').textContent = ch.name;
    $('#tv-now').textContent = ch.now
      ? 'Now: ' + ch.now.title + (ch.now.sub ? ' — ' + ch.now.sub : '') + '  (' + hhmm(ch.now.start) + '–' + hhmm(ch.now.stop) + ')'
      : '';
    $('#tv-next').textContent = ch.next ? 'Next: ' + ch.next.title + ' at ' + hhmm(ch.next.start) : '';
    $('#tv-info').classList.remove('hidden');
    clearTimeout(infoTimer);
    infoTimer = setTimeout(function () { $('#tv-info').classList.add('hidden'); }, 5000);
  }

  function tvMsg(text) {
    var m = $('#tv-msg');
    m.textContent = text || '';
    m.classList.toggle('hidden', !text);
  }

  function stopTV() {
    clearTimeout(tvRetry);
    clearTimeout(infoTimer);
    if (hls) { try { hls.destroy(); } catch (e) {} hls = null; }
    var v = $('#tv');
    v.removeAttribute('src');
    try { v.load(); } catch (e) {}
    $('#tv-info').classList.add('hidden');
    tvMsg('');
  }

  function playChannel(i) {
    if (!channels.length) return;
    chIndex = (i + channels.length) % channels.length;
    try { localStorage.setItem('rb-channel', String(chIndex)); } catch (e) {}
    if (current !== 'live') show('live');
    stopTV();
    var ch = channels[chIndex];
    var url = '/stream/channels/' + encodeURIComponent(ch.number) + '.m3u8';
    var video = $('#tv');
    tvMsg('Tuning to ' + ch.name + '…');
    showInfo();
    video.onplaying = function () { tvMsg(''); };
    if (window.Hls && Hls.isSupported()) {
      hls = new Hls({ maxBufferLength: 20, maxMaxBufferLength: 30, backBufferLength: 10, liveSyncDurationCount: 3 });
      hls.on(Hls.Events.MANIFEST_PARSED, function () {
        var p = video.play();
        if (p && p.catch) p.catch(function () {});
      });
      hls.on(Hls.Events.ERROR, function (evt, data) {
        if (!data.fatal) return;
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR) { hls.recoverMediaError(); return; }
        tvMsg("Can't tune " + ch.name + ' — retrying…');
        clearTimeout(tvRetry);
        tvRetry = setTimeout(function () { if (current === 'live') playChannel(chIndex); }, 4000);
      });
      hls.loadSource(url);
      hls.attachMedia(video);
    } else {
      video.src = url;
    }
  }

  function liveKey(ev) {
    var k = ev.key;
    if (k === 'ArrowUp' || k === 'Up' || k === 'ChannelUp' || k === 'PageUp') { ev.preventDefault(); playChannel(chIndex + 1); }
    else if (k === 'ArrowDown' || k === 'Down' || k === 'ChannelDown' || k === 'PageDown') { ev.preventDefault(); playChannel(chIndex - 1); }
    else if (k === 'ArrowLeft' || k === 'Left') { ev.preventDefault(); show('guide'); }
    else if (k === 'Enter' || k === 'ArrowRight' || k === 'Right') { ev.preventDefault(); showInfo(); }
  }



  /* ---------------- plex rows + homelab banners ---------------- */
  function plexTile(item, withBar, open) {
    var b = el('button', 'tile plex-tile f');
    if (item.poster) {
      var img = el('img');
      img.onerror = function () { img.remove(); };
      img.src = item.poster; img.alt = '';
      b.appendChild(img);
    }
    var cap = el('span', 'cap', item.title);
    if (item.sub) cap.appendChild(el('small', null, item.sub));
    b.appendChild(cap);
    if (withBar && item.progress > 0) {
      var bar = el('span', 'bar'), fill = el('i');
      fill.style.width = Math.round(item.progress * 100) + '%';
      bar.appendChild(fill);
      b.appendChild(bar);
    }
    b.addEventListener('click', open ? function () { open(item); } : function () {
      if (N && N.openPlex) { if (!N.openPlex(item.uri || '')) toast("Couldn't open Plex", true); }
      else if (N && N.launch) N.launch('com.plexapp.android');
      else if (item.web) window.open(item.web, '_blank');      // on a computer: that item in Plex's web page
      else toast('Would open ' + item.title + ' in Plex');
    });
    return b;
  }

  /* ---------------- Suggested: info pop-up, trailers, muted preview ---------------- */
  // Rest on a Suggested tile for a second: its trailer plays in a window at the top right.
  // Press it: an info pop-up with Play trailer and Watch.
  var trailerCache = {}, previewTimer = null, previewFor = null, infoItem = null, infoFrom = null;

  function suggestedTile(item) {
    var b = plexTile(item, false, openInfo);
    b.addEventListener('focus', function () { schedulePreview(item); });
    b.addEventListener('mouseenter', function () { schedulePreview(item); });
    b._item = item;
    return b;
  }

  function trailerFor(item) {
    var k = item.src + ':' + (item.key || item.id);
    if (!trailerCache[k]) {
      trailerCache[k] = getJSON('/api/trailer?src=' + item.src + '&key=' + encodeURIComponent(item.key || item.id))
        .catch(function () { return { kind: 'none' }; })
        .then(function (t) { if (t.kind === 'none') delete trailerCache[k]; return t; });   // ask again next time
    }
    return trailerCache[k];
  }
  // preview = the quiet one behind the home screen, at this TV's preview volume (0 = muted).
  // Otherwise the full-screen trailer, at full volume with controls.
  function playerFor(t, preview) {
    var vol = preview ? Math.max(0, Math.min(100, +(cfg && cfg.preview_volume) || 0)) : 100;
    // A computer's browser only lets a video play with sound after you've clicked or pressed a key on the
    // page. Asking YouTube to unmute before that makes the browser stop it (you just see YouTube's play
    // button), so until then the preview plays muted. The Fire Stick has no such rule.
    var mayUseSound = N || !navigator.userActivation || navigator.userActivation.hasBeenActive;
    if (!mayUseSound) vol = 0;
    if (t.kind === 'youtube') {
      var f = el('iframe');
      f.allow = 'autoplay; encrypted-media; fullscreen';
      // Starts muted (so it's always allowed to start), then YouTube's player is told the volume.
      f.src = 'https://www.youtube-nocookie.com/embed/' + t.id + '?autoplay=1&controls=' + (preview ? 0 : 1) +
        '&mute=1&loop=1&playlist=' + t.id + '&modestbranding=1&rel=0&playsinline=1&iv_load_policy=3' +
        '&enablejsapi=1&origin=' + encodeURIComponent(location.origin);
      if (vol > 0) f.addEventListener('load', function () { setSound(f, vol); });
      return f;
    }
    var v = el('video');
    v.src = t.url; v.autoplay = true; v.playsInline = true; v.loop = !!preview;
    v.muted = vol === 0; v.volume = vol / 100;
    if (!preview) v.controls = true;
    var p = v.play && v.play();
    if (p && p.catch) p.catch(function () { v.muted = true; v.play(); });   // browser wants a click first: play quietly
    return v;
  }

  // Turn a playing trailer's sound up to vol (0-100).
  function setSound(player, vol) {
    if (player.tagName === 'VIDEO') { player.muted = false; player.volume = vol / 100; return; }
    [0, 600, 1500, 3000].forEach(function (ms) {
      setTimeout(function () {
        if (!player.contentWindow) return;
        [['unMute', []], ['setVolume', [vol]], ['playVideo', []]].forEach(function (c) {
          player.contentWindow.postMessage(JSON.stringify({ event: 'command', func: c[0], args: c[1] }), '*');
        });
      }, ms);
    });
  }
  function wantedVolume() { return Math.max(0, Math.min(100, +(cfg && cfg.preview_volume) || 0)); }
  // In a browser the preview starts muted until the page has been clicked: the first click (or key)
  // while one is playing turns its sound on, and later previews have sound straight away.
  function soundAfterClick() {
    var player = $('#preview video, #preview iframe');
    if (!player || !wantedVolume() || player._sound) return;
    player._sound = true;
    setSound(player, wantedVolume());
    var hint = $('#preview .pv-hint');
    if (hint) hint.remove();
  }
  if (!N) {
    document.addEventListener('pointerdown', soundAfterClick);
    document.addEventListener('keydown', soundAfterClick);
  }

  // The preview stops as soon as any other tile is picked (remote or mouse). Clicking an empty spot or the
  // trailer window doesn't pick a tile, so it keeps playing (that click is what lets a browser play sound).
  document.addEventListener('focusin', function (e) {
    var t = e.target;
    if (!t.classList || !t.classList.contains('f')) return;
    if (previewFor && t._item !== previewFor) stopPreview();
    else if (!previewFor && t._item === undefined) clearTimeout(previewTimer);
  });

  function schedulePreview(item) {
    clearTimeout(previewTimer);
    if (previewFor && previewFor !== item) stopPreview();
    previewTimer = setTimeout(function () {
      if (current !== 'home' || !$('#info').classList.contains('hidden')) return;
      trailerFor(item).then(function (t) {
        if (t.kind === 'none' || current !== 'home') return;
        var a = document.activeElement;
        var still = a && a.closest && a.closest('#plex-sug, #jf-sug');
        if (N && !still) return;                  // the remote moved on while we were looking it up
        stopPreview();
        previewFor = item;
        var box = $('#preview');
        var player = playerFor(t, true);
        box.appendChild(player);
        var name = el('div', 'pv-name', item.title + (item.year ? '  ·  ' + item.year : ''));
        if (!N && wantedVolume() && navigator.userActivation && !navigator.userActivation.hasBeenActive) {
          name.appendChild(el('span', 'pv-hint', '🔇 Click here for sound'));
        } else if (wantedVolume()) player._sound = true;
        box.appendChild(name);
        box.classList.remove('hidden');
        setTimeout(function () { box.classList.add('on'); }, 50);
      });
    }, 1000);   // how long you rest on a tile before its trailer starts
  }

  function stopPreview() {
    clearTimeout(previewTimer);
    previewFor = null;
    var box = $('#preview');
    box.classList.remove('on');
    box.innerHTML = '';             // removing the player stops it and frees its memory (1 GB stick)
    box.classList.add('hidden');
  }

  function openInfo(item) {
    stopPreview();
    infoItem = item;
    infoFrom = document.activeElement;   // back to this tile when the pop-up closes
    $('#info-poster').src = item.poster || '';
    $('#info-poster').classList.toggle('hidden', !item.poster);
    $('#info-title').textContent = item.title;
    var meta = [item.year, item.rated, item.minutes ? item.minutes + ' min' : (item.kind === 'show' || item.kind === 'series' ? 'TV show' : ''),
                item.rating ? '★ ' + item.rating : ''].filter(Boolean);
    $('#info-meta').textContent = meta.join('  ·  ');
    $('#info-summary').textContent = item.summary || '';
    $('#info-watch').textContent = 'Watch in ' + (item.src === 'plex' ? 'Plex' : 'Jellyfin');
    var tb = $('#info-trailer');
    tb.classList.add('hidden');
    trailerFor(item).then(function (t) {
      if (infoItem !== item) return;
      var has = t.kind !== 'none';
      tb.classList.toggle('hidden', !has);
      if (has && document.activeElement === $('#info-watch')) tb.focus();
    });
    $('#info').classList.remove('hidden');
    $('#info-watch').focus();
  }
  function closeInfo() {
    $('#info').classList.add('hidden');
    infoItem = null;
    focusFirst(infoFrom && document.body.contains(infoFrom) ? infoFrom : null);
  }
  $('#info-close').addEventListener('click', closeInfo);
  $('#info-watch').addEventListener('click', function () {
    var item = infoItem;
    closeInfo();
    if (item.src === 'plex') {
      if (N && N.openPlex) { if (!N.openPlex(item.uri || '')) toast("Couldn't open Plex", true); }
      else if (item.web) window.open(item.web, '_blank');
    } else openJellyfin(item);
  });
  $('#info-trailer').addEventListener('click', function () {
    var item = infoItem;
    trailerFor(item).then(function (t) {
      if (t.kind === 'none') { toast('No trailer for ' + item.title); return; }
      var box = $('#trailer-box');
      box.innerHTML = '';
      box.appendChild(playerFor(t, false));
      $('#trailer').classList.remove('hidden');
      $('#trailer-close').focus();
      if (N && N.setKeepAwake) N.setKeepAwake(true);
    });
  });
  function closeTrailer() {
    $('#trailer-box').innerHTML = '';
    $('#trailer').classList.add('hidden');
    if (N && N.setKeepAwake) N.setKeepAwake(false);
    $('#info-trailer').focus();
  }
  $('#trailer-close').addEventListener('click', closeTrailer);

  function hidePlexRows() {
    ['continue', 'recent-plex', 'plex-sug'].forEach(function (id) { delete rowSigs[id]; });
    ['continue', 'continue-title', 'recent-plex', 'recent-title', 'plex-sug', 'plex-sug-title'].forEach(function (id) {
      $('#' + id).classList.add('hidden');
    });
    $('#continue').innerHTML = '';
    $('#recent-plex').innerHTML = '';
    $('#plex-sug').innerHTML = '';
  }
  function loadPlexRows() {
    getJSON('/api/plex/rows').then(function (r) {
      if (r && !r.enabled) { hidePlexRows(); return; }
      if (!r) return;
      var key = function (i) { return i.key; };
      updateRow('continue', r.continue, on('plex_continue'), function (i) { return i.key + ':' + i.progress; },
                function (i) { return plexTile(i, true); }, 'continue-title');
      updateRow('recent-plex', r.recent, on('plex_recent'), key, function (i) { return plexTile(i, false); }, 'recent-title');
      updateRow('plex-sug', r.suggested || [], on('plex_suggested'), key, suggestedTile, 'plex-sug-title', true);
    }).catch(function () {});
  }

  /* One row, redrawn only if what's in it changed. The other rows, the page and the remote's place stay
     put. If the remote is on a tile that's still there afterwards, it stays on it. A Suggested row
     ("lazy") waits while you're on it, or while its pop-up or a trailer is open, and updates later. */
  var rowSigs = {};
  function updateRow(id, items, show, keyOf, makeTile, titleId, lazy) {
    var row = $('#' + id), title = $('#' + titleId);
    var sig = JSON.stringify([show, items.map(keyOf)]);
    if (rowSigs[id] === sig) return;
    var focusIn = row.contains(document.activeElement);
    if (lazy && rowSigs[id] && (focusIn || previewFor || !$('#info').classList.contains('hidden')
                                || !$('#trailer').classList.contains('hidden'))) return;
    rowSigs[id] = sig;
    var was = focusIn && document.activeElement._key, scroll = row.scrollLeft, again = null;
    row.innerHTML = '';
    if (show) items.forEach(function (item) {
      var b = makeTile(item);
      b._key = keyOf(item);
      if (was && b._key === was) again = b;
      row.appendChild(b);
    });
    var has = show && items.length > 0;
    row.classList.toggle('hidden', !has);
    title.classList.toggle('hidden', !has);
    row.scrollLeft = scroll;
    if (focusIn) focusFirst(again || row.querySelector('.f'));
  }

  /* ---------------- Homelab screen (Heimdall-style tiles) ---------------- */
  var labFocusId = null, labDetailId = null;

  function appIcon(icon, name) {
    // The app's logo if there is one, otherwise its first letter in a badge.
    var letter = el('div', 'lab-letter', (name || '?').charAt(0).toUpperCase());
    if (!icon) return letter;
    var img = el('img', 'lab-icon');
    img.alt = '';
    img.onerror = function () { img.replaceWith(letter); };
    img.src = '/api/icon/' + icon + '.png';
    return img;
  }

  function labCard(t) {
    var b = el('button', 'lab-card f ' + t.status);
    b.setAttribute('data-id', t.id);
    var top = el('div', 'lab-top');
    top.appendChild(appIcon(t.icon, t.name));
    top.appendChild(el('div', 'lab-name', t.name));
    top.appendChild(el('span', 'dot ' + t.status));
    b.appendChild(top);
    if (t.stats && t.stats.length) {
      // Heimdall-style: small labels with their numbers underneath, side by side.
      var st = el('div', 'lab-stats n' + Math.min(t.stats.length, 4));
      st.style.gridTemplateColumns = 'repeat(' + Math.min(t.stats.length, 4) + ', minmax(0, 1fr))';
      t.stats.slice(0, 4).forEach(function (x) {
        var cell = el('div', 'lab-stat');
        cell.appendChild(el('div', 'lab-stat-label', x.label));
        cell.appendChild(el('div', 'lab-stat-value', x.value));
        st.appendChild(cell);
      });
      b.appendChild(st);
      (t.lines || []).slice(0, 1).forEach(function (l) { b.appendChild(el('div', 'lab-line', l)); });
    } else {
      b.appendChild(el('div', 'lab-big', t.big || ''));
      (t.lines || []).slice(0, 2).forEach(function (l) { b.appendChild(el('div', 'lab-line', l)); });
    }
    b._t = t;
    b.addEventListener('click', function () {
      var t = b._t;
      labFocusId = t.id;
      if (t.detail) openLabDetail(t.id, current);
      else if (!N && t.url) window.open(t.url, '_blank');     // in a PC browser: open the app, like Heimdall
      else toast(t.name + ': ' + (t.big || (t.stats || []).map(function (x) { return x.label + ' ' + x.value; }).join(' · '))
                 + (t.lines && t.lines[0] ? ' · ' + t.lines[0] : ''), t.status === 'bad');
    });
    return b;
  }

  function loadLab(first) {
    getJSON('/api/hub').then(function (tiles) {
      if (current !== 'lab') return;
      var box = $('#lab-groups');
      var keep = (document.activeElement && document.activeElement.getAttribute('data-id')) || labFocusId;
      box.innerHTML = '';
      if (!tiles.length) {
        box.appendChild(el('div', 'lab-empty', 'No apps yet. Add them on the settings page: http://<this server>:8088/setup'));
        return;
      }
      var cats = [], byCat = {};
      tiles.forEach(function (t) {
        if (!byCat[t.category]) { byCat[t.category] = []; cats.push(t.category); }
        byCat[t.category].push(t);
      });
      cats.forEach(function (c) {
        box.appendChild(el('h2', 'lab-cat', c));
        var grid = el('div', 'lab-grid');
        byCat[c].forEach(function (t) { grid.appendChild(labCard(t)); });
        box.appendChild(grid);
      });
      var bad = tiles.filter(function (t) { return t.status === 'bad'; }).length;
      $('#lab-sum').textContent = tiles.length + ' apps · ' + (bad ? bad + ' need attention' : 'all good');
      var again = keep && box.querySelector('[data-id="' + keep + '"]');
      if (again) again.focus(); else if (first) focusFirst();
    }).catch(function (e) { toast("Couldn't load the Homelab screen: " + e.message, true); });
  }
  setInterval(function () { if (current === 'lab') loadLab(false); }, 30000);

  /* Homelab quick view on the home screen. Updated in place every 30 seconds,
     so the numbers change without the remote losing its spot. */
  function loadHomeLab() {
    getJSON('/api/hub').then(function (tiles) {
      var row = $('#hubrow'), title = $('#hubrow-title');
      tiles = tiles.filter(function (t) { return t.home; });
      row.classList.toggle('hidden', !tiles.length);
      title.classList.toggle('hidden', !tiles.length);
      var old = Array.prototype.slice.call(row.children);
      var same = old.length === tiles.length && old.every(function (b, i) { return b._t && b._t.id === tiles[i].id; });
      if (same) {
        old.forEach(function (b, i) {
          var fresh = labCard(tiles[i]);
          b.className = fresh.className + ' mini';
          b.innerHTML = '';
          while (fresh.firstChild) b.appendChild(fresh.firstChild);
          b._t = tiles[i];
        });
        return;
      }
      var had = row.contains(document.activeElement);
      row.innerHTML = '';
      tiles.forEach(function (t) { var b = labCard(t); b.classList.add('mini'); row.appendChild(b); });
      if (had) focusFirst(row.querySelector('.f'));
    }).catch(function () {});
  }
  setInterval(function () { if (current === 'home' && on('hub')) loadHomeLab(); }, 30000);

  var labdFrom = 'lab';   // where Back goes from a details page: the Homelab screen or home
  function openLabDetail(id, from) {
    labDetailId = id;
    labdFrom = from === 'home' ? 'home' : 'lab';
    show('labd');
    $('#labd-body').innerHTML = '';
    $('#labd-head').innerHTML = '';
    $('#labd-sub').textContent = 'Loading…';
    loadLabDetail(true);
  }

  function loadLabDetail(first) {
    var id = labDetailId;
    getJSON('/api/hub/' + id + '/detail').then(function (d) {
      if (current !== 'labd' || id !== labDetailId) return;
      var head = $('#labd-head');
      head.innerHTML = '';
      head.appendChild(appIcon(d.icon, d.name));
      head.appendChild(el('span', null, d.name));
      var sub = $('#labd-sub');
      sub.innerHTML = '';
      if (!N && d.url) {   // PC browser: a button to open the app's own page
        var open = el('button', 'labd-open f', 'Open ' + d.name + ' ↗');
        open.addEventListener('click', function () { window.open(d.url, '_blank'); });
        sub.appendChild(open);
      }
      // Keep the remote on the same row after a refresh.
      var rows = Array.prototype.slice.call(document.querySelectorAll('#labd-body tr.f'));
      var at = rows.indexOf(document.activeElement);
      var body = $('#labd-body');
      body.innerHTML = '';
      d.sections.forEach(function (sec) {
        body.appendChild(el('h2', 'lab-sec', sec.title));
        var table = el('table', 'lab-table');
        var hr = el('tr');
        hr.appendChild(el('th'));
        sec.columns.forEach(function (c) { hr.appendChild(el('th', null, c)); });
        table.appendChild(hr);
        sec.rows.forEach(function (r) {
          var tr = el('tr', 'f ' + (r.status === 'off' ? 'off' : ''));
          tr.tabIndex = 0;
          var td = el('td');
          td.appendChild(el('span', 'dot ' + r.status));
          tr.appendChild(td);
          r.cells.forEach(function (c) { tr.appendChild(el('td', null, c)); });
          table.appendChild(tr);
        });
        body.appendChild(table);
      });
      var now = document.querySelectorAll('#labd-body tr.f');
      if (at >= 0 && now[at]) now[at].focus(); else if (first) focusFirst();
    }).catch(function (e) {
      if (current === 'labd') { $('#labd-sub').textContent = e.message; }
    });
  }
  setInterval(function () { if (current === 'labd') loadLabDetail(false); }, 15000);

  /* ---------------- Jellyfin rows ---------------- */
  // The Jellyfin TV app can't be opened straight to one movie, so a poster opens the Jellyfin app,
  // where the same item is first in its own Continue Watching row.
  function openJellyfin(item) {
    if (N && N.launch) N.launch('org.jellyfin.androidtv');
    else if (item.web) window.open(item.web, '_blank');        // on a computer: that item in Jellyfin's web page
    else toast('Would open Jellyfin for ' + item.title);
  }

  function hideJellyfinRows() {
    ['jf-continue', 'jf-recent', 'jf-sug'].forEach(function (id) { delete rowSigs[id]; });
    ['jf-continue', 'jf-continue-title', 'jf-recent', 'jf-recent-title', 'jf-sug', 'jf-sug-title'].forEach(function (id) {
      $('#' + id).classList.add('hidden');
    });
    $('#jf-continue').innerHTML = '';
    $('#jf-recent').innerHTML = '';
    $('#jf-sug').innerHTML = '';
  }
  function loadJellyfinRows() {
    getJSON('/api/jellyfin/rows').then(function (r) {
      if (r && !r.enabled) { hideJellyfinRows(); return; }
      if (!r) return;
      var key = function (i) { return i.id; };
      updateRow('jf-continue', r.continue, on('jf_continue'), function (i) { return i.id + ':' + i.progress; },
                function (i) { return plexTile(i, true, openJellyfin); }, 'jf-continue-title');
      updateRow('jf-recent', r.recent, on('jf_recent'), key, function (i) { return plexTile(i, false, openJellyfin); },
                'jf-recent-title');
      updateRow('jf-sug', r.suggested || [], on('jf_suggested'), key, suggestedTile, 'jf-sug-title', true);
    }).catch(function () {});
  }

  // With both Plex and Jellyfin on, say which row is which.
  function labelMediaRows() {
    var both = on('plex') && on('jellyfin');
    $('#continue-title').textContent = 'Continue Watching' + (both ? ' · Plex' : '');
    $('#recent-title').textContent = 'Recently Added' + (both ? ' · Plex' : '');
    $('#jf-continue-title').textContent = 'Continue Watching' + (both ? ' · Jellyfin' : '');
    $('#jf-recent-title').textContent = 'Recently Added' + (both ? ' · Jellyfin' : '');
    $('#plex-sug-title').textContent = 'Suggested' + (both ? ' · Plex' : '');
    $('#jf-sug-title').textContent = 'Suggested' + (both ? ' · Jellyfin' : '');
  }

  function loadBanners() {
    getJSON('/api/banners').then(function (list) {
      var box = $('#banners');
      box.innerHTML = '';
      if (!on('hub') && !on('ups')) return;   // this TV has its Homelab row switched off
      (list || []).forEach(function (b) { box.appendChild(el('div', 'banner', '⚠ ' + b.text)); });
    }).catch(function () {});
  }
  setInterval(function () { if (current === 'home') loadBanners(); }, 30000);

  /* ---------------- tv guide ---------------- */
  var G_PX = 1500, G_MIN = 180;   // 3 hours across 1500px
  function loadGuide() {
    $('#g-clock').textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    $('#g-body').innerHTML = '';
    $('#g-detail').innerHTML = '';
    getJSON('/api/livetv/guide?hours=3').then(function (g) {
      if (!g || !g.channels.length) {
        $('#g-detail').appendChild(el('div', 't', 'No channels yet'));
        return;
      }
      if (!channels.length) loadLiveTV();
      renderGuide(g);
    }).catch(function () { $('#g-detail').appendChild(el('div', 't', "Couldn't load the guide")); });
  }

  function renderGuide(g) {
    var ppm = G_PX / G_MIN;   // pixels per minute
    var times = $('#g-times');
    times.innerHTML = '';
    for (var m = 0; m < G_MIN; m += 30) {
      var sp = el('span', null, hhmm(g.start + m * 60));
      sp.style.left = (m * ppm) + 'px';
      times.appendChild(sp);
    }
    var body = $('#g-body');
    body.innerHTML = '';
    var firstNow = null;
    g.channels.forEach(function (ch) {
      var row = el('div', 'g-row');
      var c = el('div', 'g-ch');
      c.appendChild(el('b', null, ch.number));
      c.appendChild(el('span', null, ch.name));
      row.appendChild(c);
      var progs = el('div', 'g-progs');
      ch.programs.forEach(function (p) {
        var left = Math.max(0, (p.start - g.start) / 60 * ppm);
        var right = Math.min(G_PX, (p.stop - g.start) / 60 * ppm);
        if (right - left < 4) return;
        var isNow = p.start <= g.now && g.now < p.stop;
        var b = el('button', 'g-prog f' + (isNow ? ' now' : ''));
        b.style.left = left + 'px';
        b.style.width = (right - left - 4) + 'px';
        b.appendChild(el('span', 't', p.title));
        if (p.sub) b.appendChild(el('span', 's', p.sub));
        b.addEventListener('focus', function () {
          var d = $('#g-detail');
          d.innerHTML = '';
          d.appendChild(el('div', 't', ch.number + '  ' + ch.name + ' — ' + p.title));
          d.appendChild(el('div', 's', (p.sub ? p.sub + '  ·  ' : '') + hhmm(p.start) + '–' + hhmm(p.stop) +
            (isNow ? '  ·  On now' : '')));
        });
        b.addEventListener('click', function () {
          var idx = -1;
          channels.forEach(function (c2, i) { if (c2.number === ch.number) idx = i; });
          if (idx >= 0) playChannel(idx);
        });
        if (isNow && !firstNow) firstNow = b;
        progs.appendChild(b);
      });
      row.appendChild(progs);
      body.appendChild(row);
    });
    var line = el('div', 'g-nowline');
    line.style.left = (240 + (g.now - g.start) / 60 * ppm) + 'px';
    body.appendChild(line);
    focusFirst(firstNow);
  }

  /* ---------------- standby (cameras) ---------------- */
  var ws = null, ms = null, sb = null, queue = [], timers = [], liveTimers = [];

  function hm(s) { var p = String(s).split(':'); return (+p[0]) * 60 + (+p[1] || 0); }
  function inQuiet() {
    var q = cfg.quiet_hours || {};
    if (q.enabled === false || !q.start || !q.end) return false;   // switched off on the settings page
    var d = new Date(), now = d.getHours() * 60 + d.getMinutes();
    var s = hm(q.start), e = hm(q.end);
    return s < e ? (now >= s && now < e) : (now >= s || now < e);
  }
  function keepAwake(on) { if (N && N.setKeepAwake) N.setKeepAwake(on); }
  function sleepMode(m) { if (N && N.setSleepMode) N.setSleepMode(m); }

  function drift() {
    var x = Math.round((Math.random() - 0.5) * 30);
    var y = Math.round((Math.random() - 0.5) * 30);
    $('#drift').style.transform = 'translate(' + x + 'px,' + y + 'px)';
    var c = $('#sb-clock');
    // The big clock-only version needs more room, so it stays further from the edges.
    var big = $('#standby').classList.contains('clock-only');
    c.style.left = (40 + Math.random() * (big ? 1200 : 1600)) + 'px';
    c.style.top = (30 + Math.random() * (big ? 880 : 950)) + 'px';
  }

  function loadStandbyTemp() {
    getJSON('/api/weather').then(function (w) {
      standbyTemp = w ? w.temp : null;
      tick();
    }).catch(function () {});
  }

  function startStandby() {
    stopStandby();
    // No cameras switched on: standby is just the time and temperature, drifting around a black screen.
    $('#standby').classList.toggle('clock-only', !on('cameras'));
    loadStandbyTemp();
    timers.push(setInterval(loadStandbyTemp, 600000));
    timers.push(setInterval(tick, 10000));
    tick();
    drift();
    timers.push(setInterval(drift, (cfg.drift_seconds || 120) * 1000));
    timers.push(setInterval(checkQuiet, 60000));
    checkQuiet(true);
  }

  var quietNow = null;
  function checkQuiet(force) {
    var q = inQuiet();
    if (!force && q === quietNow) return;
    quietNow = q;
    $('#standby').classList.toggle('quiet', q);
    if (q) {
      stopLive();
      keepAwake(false);
      sleepMode('soon');   // quiet hours: let the stick (and TV, via HDMI-CEC) go to sleep
    } else {
      keepAwake(true);
      sleepMode('never');  // cameras up: don't let Fire TV's 20-minute sleep timer kick in
      if (on('cameras')) startLive();
    }
  }

  function stopStandby() {
    timers.forEach(clearInterval);
    timers = [];
    quietNow = null;
    stopLive();
    keepAwake(false);
    sleepMode('normal');
  }

  function codecs() {
    var list = ['avc1.640029', 'avc1.64002A', 'avc1.640033', 'avc1.4D401F', 'avc1.42E01E',
                'hvc1.1.6.L153.B0', 'mp4a.40.2', 'mp4a.40.5', 'opus'];
    return list.filter(function (c) {
      return window.MediaSource && MediaSource.isTypeSupported('video/mp4; codecs="' + c + '"');
    }).join(',');
  }

  function startLive() {
    stopLive();
    var video = $('#camvideo');
    $('#snapgrid').classList.add('hidden');
    video.classList.remove('hidden');
    if (!window.MediaSource || !cfg.frigate_url) { startSnapshots(); return; }

    var gotData = false;
    ms = new MediaSource();
    video.src = URL.createObjectURL(ms);
    ms.addEventListener('sourceopen', function () {
      var url = cfg.frigate_url.replace(/^http/, 'ws') + '/live/mse/api/ws?src=' +
        encodeURIComponent(cfg.standby_stream || 'birdseye');
      ws = new WebSocket(url);
      ws.binaryType = 'arraybuffer';
      ws.onopen = function () { ws.send(JSON.stringify({ type: 'mse', value: codecs() })); };
      ws.onmessage = function (ev) {
        if (typeof ev.data === 'string') {
          var msg = JSON.parse(ev.data);
          if (msg.type === 'mse' && !sb) {
            try {
              sb = ms.addSourceBuffer(msg.value);
              sb.mode = 'segments';
              sb.addEventListener('updateend', pump);
            } catch (e) { startSnapshots(); }
          } else if (msg.type === 'error') {
            startSnapshots();
          }
        } else {
          gotData = true;
          queue.push(ev.data);
          pump();
        }
      };
      ws.onclose = function () {
        if (current === 'standby' && !quietNow && sb) {
          liveTimers.push(setTimeout(startLive, 5000));
        }
      };
    });
    // No video after 10 seconds? Fall back to snapshots.
    liveTimers.push(setTimeout(function () { if (!gotData && current === 'standby') startSnapshots(); }, 10000));
    // Keep the player at the live edge and the buffer small (1 GB of RAM).
    // Stall watchdog: if the picture hasn't moved for 15 seconds, reconnect.
    var lastPos = -1, stuckSince = Date.now();
    liveTimers.push(setInterval(function () {
      if (current !== 'standby' || quietNow || video.classList.contains('hidden')) return;
      if (video.currentTime !== lastPos) { lastPos = video.currentTime; stuckSince = Date.now(); return; }
      if (Date.now() - stuckSince > 15000) { stuckSince = Date.now(); startLive(); }
    }, 3000));
    liveTimers.push(setInterval(function () {
      if (!sb || sb.updating || !video.buffered.length) return;
      var start = video.buffered.start(0), end = video.buffered.end(video.buffered.length - 1);
      if (end - video.currentTime > 2) video.currentTime = end - 0.3;
      if (video.currentTime - start > 20) { try { sb.remove(start, video.currentTime - 5); } catch (e) {} }
      if (video.paused) { var p = video.play(); if (p && p.catch) p.catch(function () {}); }
    }, 1000));
  }

  function pump() {
    if (!sb || sb.updating || !queue.length) return;
    try { sb.appendBuffer(queue.shift()); } catch (e) { queue = []; }
  }

  function stopLive() {
    liveTimers.forEach(function (t) { clearInterval(t); clearTimeout(t); });
    liveTimers = [];
    if (ws) { ws.onclose = null; try { ws.close(); } catch (e) {} ws = null; }
    sb = null;
    queue = [];
    ms = null;
    var v = $('#camvideo');
    v.removeAttribute('src');
    try { v.load(); } catch (e) {}
    $('#snapgrid').innerHTML = '';
  }

  function startSnapshots() {
    if (ws) { ws.onclose = null; try { ws.close(); } catch (e) {} ws = null; }
    $('#camvideo').classList.add('hidden');
    var grid = $('#snapgrid');
    grid.classList.remove('hidden');
    grid.innerHTML = '';
    var imgs = (cfg.cameras || []).map(function (cam) {
      var img = el('img');
      img.alt = cam;
      // An offline camera (like an unplugged Tapo) shows as an empty tile, not a broken image.
      img.onerror = function () { img.classList.add('off'); };
      img.onload = function () { img.classList.remove('off'); };
      grid.appendChild(img);
      return { img: img, cam: cam };
    });
    function refresh() {
      imgs.forEach(function (o) {
        o.img.src = '/api/frigate/' + encodeURIComponent(o.cam) + '/latest.jpg?t=' + Date.now();
      });
    }
    refresh();
    liveTimers.push(setInterval(refresh, 1500));
    // Snapshots are only a fallback: try the live stream again every minute.
    liveTimers.push(setTimeout(function () {
      if (current === 'standby' && !quietNow) startLive();
    }, 60000));
  }


  /* ---------------- background photos ---------------- */
  var bgList = [], bgIdx = -1, bgFront = 'a';
  function loadBackgrounds() {
    getJSON('/api/backgrounds' + STICK).then(function (list) {
      bgList = list || [];
      if (bgList.length && bgIdx < 0) nextBackground();
      if (!bgList.length) { $('#bg-a').classList.remove('show'); $('#bg-b').classList.remove('show'); }
    }).catch(function () {});
  }
  function nextBackground() {
    if (!bgList.length || current !== 'home') return;
    var i = Math.floor(Math.random() * bgList.length);
    if (bgList.length > 1 && i === bgIdx) i = (i + 1) % bgList.length;
    bgIdx = i;
    var url = '/bg/' + bgList[i].split('/').map(encodeURIComponent).join('/');
    var img = new Image();
    img.onload = function () {
      var back = bgFront === 'a' ? 'b' : 'a';
      var nb = $('#bg-' + back), fb = $('#bg-' + bgFront);
      nb.style.backgroundImage = 'url("' + url + '")';
      nb.classList.add('show');
      fb.classList.remove('show');
      bgFront = back;
      // Free the old photo's memory once the fade is done (1 GB stick).
      setTimeout(function () { if (!fb.classList.contains('show')) fb.style.backgroundImage = 'none'; }, 3000);
    };
    img.src = url;
  }
  // Every 5 minutes: check for photos added or deleted on the settings page, then show the next one.
  setInterval(function () {
    getJSON('/api/backgrounds' + STICK).then(function (list) {
      bgList = list || [];
      if (!bgList.length) { bgIdx = -1; $('#bg-a').classList.remove('show'); $('#bg-b').classList.remove('show'); }
      else nextBackground();
    }).catch(function () { nextBackground(); });
  }, 300000);
  setInterval(loadBackgrounds, 600000);

  /* ---------------- start up ---------------- */
  // Tell the server which apps are installed on this stick, so the settings page can offer them
  // for the Watch row. (Needs stick app 1.9 or newer; older ones just skip this.)
  function reportApps() {
    if (!N || !N.listApps) return Promise.resolve();
    try {
      return fetch('/api/sticks/apps' + STICK, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                  body: JSON.stringify({ apps: JSON.parse(N.listApps()) }) }).catch(function () {});
    } catch (e) { return Promise.resolve(); }
  }
  // On a stick: send the server the Fire TV banners of the Watch row apps it doesn't have yet,
  // so a computer's browser can show the same pictures.
  function uploadIcons() {
    if (!N || !N.getIcon || !cfg) return;
    var icons = {}, n = 0;
    (cfg.apps || []).forEach(function (a) {
      if (a.icon_from_stick || n >= 20) return;
      var d = '';
      try { d = N.getIcon(a.package); } catch (e) {}
      if (d) { icons[a.package] = d; n++; }
    });
    if (!n) return;
    fetch('/api/sticks/icons', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                 body: JSON.stringify({ icons: icons }) }).catch(function () {});
  }

  // Called by the stick app when you come back to RambleBase from another app (e.g. after installing
  // something from the Appstore): report the apps, then reload settings so a new tile shows straight away.
  window.rbResume = function () {
    reportApps().then(function () { return loadConfig(); }).then(renderApps).catch(function () {});
  };
  setInterval(reportApps, 3600000);

  function loadConfig() {
    return getJSON('/api/config' + STICK).then(function (c) {
      var appsChanged = !cfg || JSON.stringify(cfg.apps) !== JSON.stringify(c.apps);
      cfg = c;
      if (PREVIEW_TV) showPreviewBadge(c.tv);
      if (window.RBTheme) RBTheme.apply(c.theme);   // your colours from Look and colours
      // Screen edges: older TVs zoom in and cut off the edges (overscan). Shrink the whole page to fit.
      var edge = Math.max(0, Math.min(10, +c.screen_edges || 0));
      document.body.style.transform = edge ? 'scale(' + (1 - edge / 50) + ')' : '';
      if (appsChanged) { renderApps(); uploadIcons(); }
      applyOrder(c.order, c.hidden_sections);
      applyFeatures();
    });
  }

  tick();
  setInterval(tick, 10000);
  document.body.classList.add('on-home');

  /* ---------------- computer's browser: mouse controls for the rows ----------------
     On the stick the remote moves along a row. With a mouse, each row gets ‹ › buttons at its ends
     (shown when there's more to see) and you can click-and-drag a row sideways. */
  if (!N) {
    document.body.classList.add('pc');
    // Pointing at a tile highlights it, the same as moving onto it with the remote. Its trailer
    // preview (Suggested row) starts the same way too.
    // Only once the pointer rests on it for a moment, so sweeping across the screen (say, to click the
    // trailer window for sound) doesn't jump from tile to tile on the way.
    var hoverTimer = null;
    document.addEventListener('mouseover', function (e) {
      var t = e.target.closest && e.target.closest('.view.active .f');
      clearTimeout(hoverTimer);
      if (t && t !== document.activeElement) {
        hoverTimer = setTimeout(function () {
          try { t.focus({ preventScroll: true }); } catch (err) { t.focus(); }
        }, 250);
      }
    });
    document.querySelectorAll('.row').forEach(function (row) {
      var wrap = el('div', 'row-wrap');
      row.parentNode.insertBefore(wrap, row);
      wrap.appendChild(row);
      var left = el('button', 'row-arrow left', '‹'), right = el('button', 'row-arrow right', '›');
      [left, right].forEach(function (b, i) {
        b.tabIndex = -1;
        b.setAttribute('aria-label', i ? 'Scroll right' : 'Scroll left');
        b.addEventListener('click', function () {
          row.scrollBy({ left: (i ? 1 : -1) * row.clientWidth * 0.8, behavior: 'smooth' });
        });
        wrap.appendChild(b);
      });
      function arrows() {
        var more = row.scrollWidth > row.clientWidth + 4 && !row.classList.contains('hidden');
        left.hidden = !more || row.scrollLeft < 4;
        right.hidden = !more || row.scrollLeft + row.clientWidth > row.scrollWidth - 4;
      }
      row.addEventListener('scroll', arrows);
      new MutationObserver(arrows).observe(row, { childList: true, attributes: true, attributeFilter: ['class'] });
      window.addEventListener('resize', arrows);
      arrows();

      // Click and drag sideways. A drag doesn't count as a click on the tile you started on.
      var downX = null, startLeft = 0, dragged = false;
      row.addEventListener('mousedown', function (e) {
        if (e.button !== 0) return;
        downX = e.clientX; startLeft = row.scrollLeft; dragged = false;
      });
      window.addEventListener('mousemove', function (e) {
        if (downX === null) return;
        var dx = e.clientX - downX;
        if (Math.abs(dx) > 6) { dragged = true; row.classList.add('dragging'); }
        if (dragged) row.scrollLeft = startLeft - dx;
      });
      window.addEventListener('mouseup', function () {
        downX = null;
        setTimeout(function () { row.classList.remove('dragging'); }, 0);
      });
      row.addEventListener('click', function (e) {
        if (dragged) { e.stopPropagation(); e.preventDefault(); dragged = false; }
      }, true);
      row.addEventListener('dragstart', function (e) { e.preventDefault(); });   // don't drag the pictures
    });
  }
  loadBackgrounds();
  loadConfig().then(function () {
    reportApps();
    refreshHome();
    focusFirst();
    if (location.hash === '#standby') show('standby');
  }).catch(function () {
    $('#clock').textContent = 'Server unreachable';
  });
  /* Updates. Nothing on the home screen refreshes itself on a timer any more:
     - Push (settings page): this screen quietly picks up its new settings, without reloading the page.
     - A new version of RambleBase (./scripts/update.sh): the page reloads once to load it.
     The check itself is one tiny request every 10 seconds and never redraws anything. */
  var myVersion = null, myPush = null;
  function pushed() {
    loadConfig().then(function () {
      if (current === 'home') refreshHome();
      else if (current === 'lab') loadLab(false);
      loadBackgrounds();
    }).catch(function () {});
  }
  function checkVersion() {
    getJSON('/api/version' + STICK).then(function (v) {
      if (myVersion === null) { myVersion = v.version; myPush = v.push; return; }
      if (v.push !== myPush) { myPush = v.push; pushed(); }
      if (v.version === myVersion) return;
      // Never interrupt someone watching Live TV or typing a request; wait until they're back home.
      if (current !== 'home' && current !== 'standby') return;
      // Reload to pick up the update. If the cameras are up, come straight back to them.
      if (current === 'standby') location.replace('/#standby');
      else location.replace('/');
      location.reload();
    }).catch(function () {});
  }
  checkVersion();
  setInterval(checkVersion, 10000);
})();
