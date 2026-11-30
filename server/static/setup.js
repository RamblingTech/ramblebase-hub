/* RambleBase settings page. Runs in a normal browser on your PC or phone, not on the TV. */
(function () {
  'use strict';
  var view = null;
  // Cards with an on/off switch, and which feature says they're set up. (Plex, Frigate, Seerr... are
  // added under Homelab apps now.)
  var READY_KEY = { location: 'weather' };

  function $(s, root) { return (root || document).querySelector(s); }

  // Which TV the per-TV cards are showing ("" = Computer / main). Kept in the address (?tv=...)
  // so a reload or a bookmark stays on the same TV.
  var tvId = new URLSearchParams(location.search).get('tv') || '';
  function tq() { return tvId ? '?tv=' + encodeURIComponent(tvId) : ''; }
  function card(sec) { return $('.card[data-sec="' + sec + '"]'); }
  function pin() { try { return sessionStorage.getItem('rb-pin') || ''; } catch (e) { return ''; } }

  function api(method, url, body) {
    return fetch(url, {
      method: method,
      headers: { 'Content-Type': 'application/json', 'X-Setup-Pin': pin() },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (b) {
        if (r.status === 401) { showPin(pin() ? 'That PIN is wrong.' : ''); throw new Error('PIN needed'); }
        if (!r.ok) throw new Error(b.detail || ('Error ' + r.status));
        return b;
      });
    });
  }

  function msg(sec, text, ok) {
    var m = $('.msg', card(sec));
    m.textContent = text || '';
    m.className = 'msg' + (text ? (ok === 'note' ? ' note' : ok ? ' ok' : ' bad') : '');
  }

  /* ---------- PIN ---------- */
  function showPin(text) {
    $('#cards').hidden = true;
    $('#pinbox').hidden = false;
    $('#pin-msg').textContent = text || '';
    $('#pin').focus();
  }
  $('#pin-go').addEventListener('click', function () {
    try { sessionStorage.setItem('rb-pin', $('#pin').value); } catch (e) {}
    load();
    loadHub();
    loadApps();
    loadBgs();
  });
  $('#pin').addEventListener('keydown', function (e) { if (e.key === 'Enter') $('#pin-go').click(); });

  /* ---------- filling the page ---------- */
  function setChip(sec) {
    var c = card(sec), chip = $('.chip', c);
    if (!chip) return;
    var on = $('.on', c).checked, ready = view.ready[READY_KEY[sec]];
    chip.className = 'chip' + (on ? (ready ? ' on' : ' need') : '');
    chip.textContent = on ? (ready ? 'On' : 'Needs setup') : 'Off';
    c.classList.toggle('off', !on);
  }

  function keyField(input, source) {
    input.value = '';
    input.disabled = source === 'env';
    input.placeholder = source === 'env' ? 'Set in the .env file (that one wins)'
      : source === 'file' ? 'Saved. Leave blank to keep it.' : 'Paste it here';
  }

  // Puts the server's saved settings into the page. With "only", just that one card is refilled,
  // so saving one card never throws away what you've typed (but not saved) in another.
  function fill(v, only) {
    view = v;
    function want(sec) { return !only || only === sec; }
    var isTv = !!v.tv.id;
    if (!only || only === 'tvname') drawTvBar(v);
    if (want('rows')) drawRows(v);
    if (want('theme') && v.theme) {
      themePick = { accent: v.theme.accent, background: v.theme.background };
      $('#th-followbox').hidden = !isTv;
      $('#th-follow').checked = isTv && !v.tv.theme_custom;
      $('#th-own').hidden = $('#th-follow').checked;
      drawTheme();
    }
    if (want('general')) {
      // Standby on/off is per TV. The burn-in shift is shared, so it's only shown under main.
      $('#g-sbbox').hidden = !isTv;
      $('#g-sb').checked = v.general.standby !== false;
      $('#g-idlebox').hidden = isTv && !$('#g-sb').checked;
      $('#g-driftbox').hidden = isTv;
      $('#g-idle').value = v.general.idle_minutes;
      $('#g-drift').value = v.general.drift_seconds;
      $('#g-edges').value = v.general.screen_edges || 0;
      edgesLabel();
      $('#g-pvol').value = v.general.preview_volume || 0;
      pvolLabel();
      $('#g-qon').checked = v.general.quiet_enabled;
      $('#g-qtimes').hidden = !v.general.quiet_enabled;
      $('#g-qs').value = v.general.quiet_start;
      $('#g-qe').value = v.general.quiet_end;
    }
    if (want('location')) {
      $('#l-name').value = v.location.name || '';
      $('#l-lat').value = v.location.lat;
      $('#l-lon').value = v.location.lon;
    }
    if (want('tmdb')) {
      keyField($('#tm-key'), v.tmdb.key);
      $('#tm-chip').textContent = v.tmdb.key ? 'On' : 'Off';
      $('#tm-chip').className = 'chip' + (v.tmdb.key ? ' on' : '');
    }
    Object.keys(READY_KEY).forEach(function (sec) {
      if (want(sec)) $('.on', card(sec)).checked = !!v[sec].enabled;
      setChip(sec);   // every chip, so "Needs setup" / "On" stays right
    });
    document.querySelectorAll('.card[data-sec]').forEach(function (c) {
      if (want(c.getAttribute('data-sec'))) delete c.dataset.dirty;
    });
    refreshSaveAll();
  }

  /* ---------- Settings for: which TV ---------- */
  function ago(t) {
    if (!t) return 'not seen yet';
    var m = Math.round((Date.now() / 1000 - t) / 60);
    return m < 2 ? 'on now' : m < 60 ? 'seen ' + m + ' min ago' : m < 2880 ? 'seen ' + Math.round(m / 60) + ' h ago'
      : 'seen ' + Math.round(m / 1440) + ' days ago';
  }
  function drawTvBar(v) {
    var sel = $('#tv-pick');
    sel.innerHTML = '';
    var main = document.createElement('option');
    main.value = ''; main.textContent = 'Computer / main (a browser, or older stick apps)';
    sel.appendChild(main);
    v.tvs.forEach(function (t) {
      var o = document.createElement('option');
      o.value = t.id;
      o.textContent = t.name + ' · ' + ago(t.seen) + (t.ip ? ' · ' + t.ip : '');
      sel.appendChild(o);
    });
    sel.value = v.tv.id;
    $('#tv-namebox').hidden = !v.tv.id;
    $('#push').innerHTML = '&#10227; ' + (v.tv.id ? 'Push to this TV' : 'Push to every screen');
    $('#tv-name').value = v.tv.id ? v.tv.name : '';
    $('#tv-view').href = '/?tv=' + encodeURIComponent(v.tv.id);   // the home screen as that TV shows it
    $('#tv-help').textContent = v.tv.id
      ? 'The cards marked "' + v.tv.name + '" are just for this TV. Everything under "Shared by all TVs" is the same on every TV.'
      : (v.tvs.length ? 'Pick a TV to set it up. ' : 'No Fire Stick has connected yet. When one does, it appears here, starting blank. ') +
        'These main settings are what a computer\'s browser shows.';
    document.querySelectorAll('.tvtag').forEach(function (t) { t.textContent = v.tv.name; });
  }
  var order = [];
  function drawOrder() {
    var box = $('#order-list');
    box.innerHTML = '';
    order.forEach(function (k, i) {
      var r = document.createElement('div'); r.className = 'order-row';
      // Tick = shown on this TV; ↑ ↓ = where.
      var row = view.section_row[k];
      var cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = !!rowOn[row];
      cb.setAttribute('aria-label', 'Show ' + view.section_names[k]);
      cb.addEventListener('change', function () { rowOn[row] = cb.checked; r.classList.toggle('off', !cb.checked); });
      var n = document.createElement('span'); n.className = 'n'; n.textContent = (i + 1) + '.';
      var t = document.createElement('span'); t.className = 't'; t.textContent = view.section_names[k];
      r.classList.toggle('off', !cb.checked);
      r.appendChild(cb); r.appendChild(n); r.appendChild(t);
      [['↑', -1], ['↓', 1]].forEach(function (x) {
        var b = document.createElement('button'); b.className = 'small'; b.textContent = x[0];
        b.disabled = x[1] < 0 ? i === 0 : i === order.length - 1;
        b.addEventListener('click', function () {
          order.splice(i, 1); order.splice(i + x[1], 0, k);
          drawOrder(); markDirty('rows');
        });
        r.appendChild(b);
      });
      box.appendChild(r);
    });
  }
  var rowOn = {};
  function drawRows(v) {
    order = v.tv.order.slice();
    rowOn = Object.assign({}, v.tv.rows);
    drawOrder();
    // Requests and Cameras aren't groups of their own (Requests is a Home tile; Cameras is the
    // standby view and pop-ups), so they get their own switches under the list.
    var box = $('#rows-list');
    box.innerHTML = '';
    Object.keys(v.extra_rows).forEach(function (k) {
      var lab = document.createElement('label'); lab.className = 'check';
      var cb = document.createElement('input'); cb.type = 'checkbox'; cb.dataset.row = k; cb.checked = !!v.tv.rows[k];
      lab.appendChild(cb); lab.appendChild(document.createTextNode(' ' + v.extra_rows[k]));
      box.appendChild(lab);
    });
  }
  function anyDirty() { return !!document.querySelector('.card[data-dirty]'); }
  // "Save all" at the top: saves every card with unsaved changes (and a new TV name), one after another.
  function dirtyCards() {
    return Array.prototype.slice.call(document.querySelectorAll('.card[data-dirty]'));
  }
  function cardTitle(c) { var h = $('h2', c); return h ? h.firstChild.textContent.trim() : ''; }
  function nameChanged() { return !!(view && view.tv.id) && $('#tv-name').value.trim() !== view.tv.name; }
  function refreshSaveAll() {
    var names = dirtyCards().map(cardTitle);
    if (nameChanged()) names.unshift('TV name');
    $('#save-all').disabled = !names.length;
    $('#dirty-note').hidden = !names.length;
    $('#dirty-note').textContent = names.length ? 'Not saved yet: ' + names.join(', ') : '';
  }
  function saveAll() {
    var b = $('#save-all'); b.disabled = true;
    var steps = dirtyCards().map(function (c) {
      return c.id === 'appscard' ? saveApps : function () { return save(c.getAttribute('data-sec')); };
    });
    if (nameChanged()) steps.unshift(rename);
    return steps.reduce(function (p, step) { return p.then(step); }, Promise.resolve()).then(function () {
      refreshSaveAll();
      var left = dirtyCards().length || nameChanged();
      hubMsg('#tv-msg', left ? 'Some cards couldn\'t be saved. Their message says why.' : 'Everything is saved.', !left);
      return !left;
    });
  }
  $('#save-all').addEventListener('click', saveAll);

  /* Push: TVs only pick up saved changes when you press this, so they never redraw while you're editing. */
  function pushReady() { $('#push').classList.add('ready'); }
  $('#push').addEventListener('click', function () {
    var go = function () {
      return api('POST', '/api/setup/push' + tq()).then(function () {
        $('#push').classList.remove('ready');
        hubMsg('#tv-msg', (tvId ? view.tv.name : 'Every screen') + ' is updating now (within about 10 seconds).', true);
      });
    };
    // Unsaved changes? Save them first, so what's pushed is what's on the page.
    (anyDirty() || nameChanged() ? saveAll().then(function (ok) { if (ok) return go(); }) : go())
      .catch(function (e) { hubMsg('#tv-msg', e.message, false); });
  });
  $('#tv-name').addEventListener('input', refreshSaveAll);

  function switchTv(id) {
    if (anyDirty() || nameChanged()) {
      if (!confirm('Save your changes before switching TV?\n\nOK = save them and switch.  Cancel = stay here.')) {
        $('#tv-pick').value = tvId; return;
      }
      $('#tv-pick').value = tvId;
      return saveAll().then(function (ok) { if (ok) { $('#tv-pick').value = id; switchTv(id); } });
    }
    tvId = id;
    history.replaceState(null, '', location.pathname + tq());
    document.querySelectorAll('.card[data-dirty]').forEach(function (c) { delete c.dataset.dirty; });
    refreshSaveAll();
    document.querySelectorAll('.card .msg').forEach(function (m) { m.textContent = ''; m.className = 'msg'; });
    load();
    loadApps();
    loadBgs();
  }
  $('#tv-pick').addEventListener('change', function () { switchTv($('#tv-pick').value); });
  function rename() {
    return api('POST', '/api/setup' + tq(), { tvname: { name: $('#tv-name').value } }).then(function (v) {
      fill(v, 'tvname');
      hubMsg('#tv-msg', 'Name saved.', true);
      refreshSaveAll();
    }).catch(function (e) { hubMsg('#tv-msg', e.message, false); });
  }
  // The name saves by itself when you press Enter or click away (and with Save all). No button needed.
  $('#tv-name').addEventListener('change', function () { if (nameChanged()) rename(); });
  $('#tv-name').addEventListener('keydown', function (e) { if (e.key === 'Enter') $('#tv-name').blur(); });
  $('#tv-forget').addEventListener('click', function () {
    if (!confirm('Forget "' + view.tv.name + '"? Its settings are deleted. If the stick connects again it starts blank.')) return;
    api('DELETE', '/api/setup/tvs/' + encodeURIComponent(tvId)).then(function () { switchTv(''); })
      .catch(function (e) { hubMsg('#tv-msg', e.message, false); });
  });
  $('#g-sb').addEventListener('change', function () { $('#g-idlebox').hidden = !$('#g-sb').checked; });
  $('#th-follow').addEventListener('change', function () {
    $('#th-own').hidden = $('#th-follow').checked;
    if ($('#th-follow').checked) { themePick = { accent: view.main_theme.accent, background: view.main_theme.background }; drawTheme(); }
  });

  /* ---------- Look and colours ---------- */
  var themePick = { accent: RBTheme.DEFAULT.accent, background: RBTheme.DEFAULT.background };
  function swatchRow(box, list, key) {
    box.innerHTML = '';
    var known = false;
    list.forEach(function (x) {
      var b = document.createElement('button');
      b.className = 'sw small' + (themePick[key] === x[1] ? ' on' : '');
      known = known || themePick[key] === x[1];
      var dot = document.createElement('i'); dot.style.background = x[1];
      b.appendChild(dot); b.appendChild(document.createTextNode(x[0]));
      b.addEventListener('click', function () { themePick[key] = x[1]; drawTheme(); markDirty('theme'); });
      box.appendChild(b);
    });
    // Any colour at all: the browser's own colour picker.
    var lab = document.createElement('label');
    lab.className = 'sw small' + (known ? '' : ' on');
    var pick = document.createElement('input'); pick.type = 'color'; pick.value = themePick[key];
    pick.addEventListener('input', function () { themePick[key] = pick.value; drawTheme(true); markDirty('theme'); });
    lab.appendChild(pick); lab.appendChild(document.createTextNode('Custom'));
    box.appendChild(lab);
  }
  function drawTheme(keepPickers) {
    if (!keepPickers) {
      swatchRow($('#th-acc'), RBTheme.ACCENTS, 'accent');
      swatchRow($('#th-bg'), RBTheme.BACKGROUNDS, 'background');
    }
    RBTheme.apply(themePick, $('#th-preview'));
  }
  $('#th-reset').addEventListener('click', function () {
    themePick = { accent: RBTheme.DEFAULT.accent, background: RBTheme.DEFAULT.background };
    drawTheme(); markDirty('theme');
  });

  /* ---------- "Not saved yet" ---------- */
  function markDirty(sec) {
    var c = card(sec);
    c.dataset.dirty = '1';
    msg(sec, 'Not saved yet. Press Save when you\'re done.', 'note');
    refreshSaveAll();
  }
  window.addEventListener('beforeunload', function (e) {
    if (document.querySelector('.card[data-dirty]')) { e.preventDefault(); e.returnValue = ''; }
  });

  function load() {
    api('GET', '/api/setup' + tq()).then(function (v) {
      $('#pinbox').hidden = true;
      $('#cards').hidden = false;
      fill(v);
    }).catch(function (e) {
      if (tvId && /any more/.test(e.message)) { tvId = ''; history.replaceState(null, '', location.pathname); return load(); }
      if (e.message !== 'PIN needed') document.querySelector('.lead').textContent = "Couldn't load the settings: " + e.message;
    });
  }

  /* ---------- reading a card ---------- */
  function read(sec) {
    var on = $('.on', card(sec));
    var enabled = on ? on.checked : true;
    switch (sec) {
      case 'theme': return { accent: themePick.accent, background: themePick.background,
                             follow_main: !!tvId && $('#th-follow').checked };
      case 'rows': var r = Object.assign({}, rowOn, { order: order.slice() });
        document.querySelectorAll('#rows-list input').forEach(function (cb) { r[cb.dataset.row] = cb.checked; });
        return r;
      case 'general': return { idle_minutes: $('#g-idle').value, drift_seconds: $('#g-drift').value,
                               screen_edges: $('#g-edges').value, standby: $('#g-sb').checked,
                               preview_volume: $('#g-pvol').value,
                               quiet_enabled: $('#g-qon').checked, quiet_start: $('#g-qs').value, quiet_end: $('#g-qe').value };
      case 'tmdb': return { new_key: $('#tm-key').value };
      case 'location': return { enabled: enabled, name: $('#l-name').value, lat: $('#l-lat').value, lon: $('#l-lon').value };
    }
  }

  function save(sec, quiet) {
    var body = {};
    body[sec] = read(sec);
    var btn = $('.save', card(sec));
    if (btn) btn.disabled = true;
    return api('POST', '/api/setup' + tq(), body).then(function (v) {
      fill(v, sec);
      pushReady();
      if (!quiet) {
        var ready = !READY_KEY[sec] || !body[sec].enabled || v.ready[READY_KEY[sec]];
        msg(sec, ready ? 'Saved.' : 'Saved, but it still needs its town before it shows on the TV.', ready);
      }
    }).catch(function (e) { msg(sec, e.message, false); })
      .then(function () { if (btn) btn.disabled = false; });
  }

  function test(sec) {
    var btn = $('.test', card(sec));
    btn.disabled = true;
    msg(sec, 'Testing…', true);
    api('POST', '/api/setup/test/' + sec, read(sec)).then(function (r) {
      msg(sec, r.message, r.ok);
    }).catch(function (e) { msg(sec, e.message, false); })
      .then(function () { btn.disabled = false; });
  }

  /* ---------- wiring ---------- */
  document.querySelectorAll('.card[data-sec]').forEach(function (c) {
    var sec = c.getAttribute('data-sec');
    var on = $('.on', c), s = $('.save', c), t = $('.test', c);
    // Flipping a switch off saves straight away; flipping it on opens the card so you can fill it in.
    if (on) on.addEventListener('change', function () {
      setChip(sec);
      msg(sec, '');
      if (!on.checked) save(sec, true).then(function () { msg(sec, 'Switched off. It will disappear from the TV.', true); });
      else if (view.ready[READY_KEY[sec]] || sec === 'location' && $('#l-lat').value) save(sec);
    });
    if (s) s.addEventListener('click', function () { save(sec); });
    // Typing or ticking anything in this card (except a switch that saves itself) = unsaved.
    c.addEventListener('input', function (e) { if (!e.target.classList.contains('on')) markDirty(sec); });
    c.addEventListener('change', function (e) {
      if (e.target.classList.contains('on')) { if (e.target.checked && !view.ready[READY_KEY[sec]]) markDirty(sec); }
      else if (e.target.type === 'checkbox') markDirty(sec);
    });
    if (t) t.addEventListener('click', function () { test(sec); });
  });

  // Quiet hours switch: show or hide the start/end times as you tick it.
  function edgesLabel() { var n = +$('#g-edges').value; $('#g-edges-v').textContent = n ? n + '% smaller' : 'Full size'; }
  $('#g-edges').addEventListener('input', edgesLabel);
  function pvolLabel() { var n = +$('#g-pvol').value; $('#g-pvol-v').textContent = n ? n + '%' : 'Muted'; }
  $('#g-pvol').addEventListener('input', pvolLabel);
  $('#g-qon').addEventListener('change', function () { $('#g-qtimes').hidden = !$('#g-qon').checked; });


  $('.find', card('location')).addEventListener('click', function () {
    var box = $('.places', card('location'));
    box.innerHTML = '';
    msg('location', 'Looking…', true);
    api('POST', '/api/setup/test/location', { name: $('#l-name').value }).then(function (r) {
      msg('location', r.message, r.ok);
      (r.places || []).forEach(function (p) {
        var b = document.createElement('button');
        b.className = 'small';
        b.textContent = p.name + (p.area ? ', ' + p.area : '');
        b.addEventListener('click', function () {
          $('#l-name').value = p.name;
          $('#l-lat').value = p.lat;
          $('#l-lon').value = p.lon;
          box.innerHTML = '';
          msg('location', 'Got it. Press Save.', true);
        });
        box.appendChild(b);
      });
    }).catch(function (e) { msg('location', e.message, false); });
  });

  /* ---------- Homelab apps (Heimdall-style tiles) ---------- */
  var catalog = [], hubItems = [], hubEditing = null;
  function icoEl(icon, name) {
    var letter = document.createElement('div');
    letter.className = 'ico letter';
    letter.textContent = (name || '?').charAt(0).toUpperCase();
    if (!icon) return letter;
    var img = document.createElement('img');
    img.className = 'ico'; img.alt = '';
    img.onerror = function () { img.replaceWith(letter); };
    img.src = '/api/icon/' + icon + '.png';
    return img;
  }
  function hubMsg(id, text, ok) {
    var m = $(id);
    m.textContent = text || '';
    m.className = 'msg' + (text ? (ok === 'note' ? ' note' : ok ? ' ok' : ' bad') : '');
  }
  // What each of these apps switches on on the TV (shown in the list).
  var TV_DOES = { plex: 'Plex rows', jellyfin: 'Jellyfin rows', seerr: 'Requests', jellyseerr: 'Requests',
                  frigate: 'camera view and pop-ups', tunarr: 'Live TV', nut: 'UPS line and power alerts' };
  function appById(id) { return catalog.filter(function (a) { return a.id === id; })[0]; }

  function loadHub() {
    return api('GET', '/api/setup/hub').then(function (r) {
      catalog = r.catalog; hubItems = r.items;
      renderHubList();
    }).catch(function (e) { hubMsg('#hub-msg', e.message, false); });
  }

  function renderHubList() {
    var box = $('#hub-list');
    box.innerHTML = '';
    $('#hub-count').textContent = hubItems.length ? hubItems.length + ' app' + (hubItems.length === 1 ? '' : 's') : 'None yet';
    $('#hub-count').className = 'chip' + (hubItems.length ? ' on' : '');
    if (!hubItems.length) {
      var p = document.createElement('p');
      p.className = 'hub-empty';
      p.textContent = 'No apps yet. Press "+ Add an app" to put your first tile on the TV.';
      box.appendChild(p);
      return;
    }
    hubItems.forEach(function (it, i) {
      var row = document.createElement('div');
      row.className = 'hub-row';
      row.appendChild(icoEl(it.icon, it.name));
      var who = document.createElement('div');
      who.className = 'who';
      var a = appById(it.app);
      who.innerHTML = '<b></b><small></small>';
      who.querySelector('b').textContent = it.name;
      var tv = TV_DOES[it.app] ? ' · TV: ' + TV_DOES[it.app] : '';
      var tile = it.tile === false ? ' · no tile' : (it.stats ? ' · live stats' : '') + (it.home !== false ? ' · on home screen' : '');
      who.querySelector('small').textContent = (a ? a.name : it.app) + tv + tile + ' · ' + it.url;
      row.appendChild(who);
      [['↑', 'Move up', function () { moveHub(it.id, 'up'); }, i === 0],
       ['↓', 'Move down', function () { moveHub(it.id, 'down'); }, i === hubItems.length - 1],
       ['Edit', '', function () { openHubForm(appById(it.app), it); }, false],
       ['Remove', '', function () { removeHub(it); }, false]].forEach(function (x) {
        var b = document.createElement('button');
        b.className = 'small'; b.textContent = x[0]; if (x[1]) b.title = x[1]; b.disabled = x[3];
        b.addEventListener('click', x[2]);
        row.appendChild(b);
      });
      box.appendChild(row);
    });
  }

  function moveHub(id, dir) {
    api('POST', '/api/setup/hub/' + id + '/move', { dir: dir }).then(function () { pushReady(); return loadHub(); })
      .catch(function (e) { hubMsg('#hub-msg', e.message, false); });
  }
  function removeHub(it) {
    if (!confirm('Remove ' + it.name + ' from the Homelab screen?')) return;
    api('DELETE', '/api/setup/hub/' + it.id).then(function () {
      hubMsg('#hub-msg', it.name + ' removed.', true); pushReady(); return loadHub();
    }).catch(function (e) { hubMsg('#hub-msg', e.message, false); });
  }

  /* picking an app */
  function renderPicker() {
    var q = $('#hub-search').value.trim().toLowerCase();
    var box = $('#hub-cats');
    box.innerHTML = '';
    var cats = [];
    catalog.forEach(function (a) { if (cats.indexOf(a.category) < 0) cats.push(a.category); });
    cats.forEach(function (c) {
      var apps = catalog.filter(function (a) {
        return a.category === c && (!q || (a.name + ' ' + a.id + ' ' + c).toLowerCase().indexOf(q) >= 0);
      });
      if (!apps.length) return;
      var h = document.createElement('div'); h.className = 'hub-cat'; h.textContent = c; box.appendChild(h);
      var grid = document.createElement('div'); grid.className = 'hub-apps';
      apps.forEach(function (a) {
        var b = document.createElement('button');
        b.className = 'hub-app';
        b.appendChild(icoEl(a.icon, a.name));
        var t = document.createElement('span');
        t.textContent = a.name;
        if (a.stats) { var s = document.createElement('span'); s.className = 'badge'; s.textContent = 'Live stats'; t.appendChild(s); }
        b.appendChild(t);
        b.addEventListener('click', function () { openHubForm(a, null); });
        grid.appendChild(b);
      });
      box.appendChild(grid);
    });
  }
  $('#hub-add').addEventListener('click', function () {
    $('#hub-form').hidden = true;
    $('#hub-picker').hidden = false;
    $('#hub-search').value = '';
    renderPicker();
    $('#hub-search').focus();
  });
  $('#hub-search').addEventListener('input', renderPicker);
  $('#hub-pick-cancel').addEventListener('click', function () { $('#hub-picker').hidden = true; });

  /* the form for one app */
  function openHubForm(a, it) {
    if (!a) return;
    hubEditing = { app: a, item: it };
    $('#hub-picker').hidden = true;
    $('#hub-form').hidden = false;
    var head = $('#hf-head'); head.innerHTML = '';
    head.appendChild(icoEl(a.icon, a.name));
    head.appendChild(document.createTextNode((it ? 'Edit ' : 'Add ') + a.name));
    $('#hf-help').textContent = a.help || (a.stats ? '' : 'The tile shows whether it\'s up. In a PC browser, clicking it opens the app.');
    $('#hf-name').value = it ? it.name : a.name;
    setAddress(it ? it.url : '', a);
    $('#hf-home').checked = it ? it.home !== false : true;
    var box = $('#hf-fields'); box.innerHTML = '';
    a.fields.forEach(function (f) {
      var id = 'hff-' + f.key;
      if (f.kind === 'checkbox') {
        var lab = document.createElement('label'); lab.className = 'check';
        var cb = document.createElement('input'); cb.type = 'checkbox'; cb.id = id;
        // A saved tile keeps its choice; a new one (or a setting the tile didn't have yet) starts at the default.
        cb.checked = it && f.key in it ? !!it[f.key] : !!f.default;
        lab.appendChild(cb); lab.appendChild(document.createTextNode(' ' + f.label));
        box.appendChild(lab);
      } else {
        var l = document.createElement('label'); l.setAttribute('for', id); l.textContent = f.label; box.appendChild(l);
        var inp = document.createElement('input'); inp.id = id; inp.autocomplete = 'off';
        inp.type = f.kind === 'password' ? 'password' : 'text';
        if (f.kind === 'password') inp.placeholder = it && it.secrets_set && it.secrets_set[f.key] ? 'Saved. Leave blank to keep it.' : 'Paste it here';
        else {
          inp.placeholder = f.placeholder || '';
          inp.value = it && it[f.key] != null ? it[f.key] : (it ? '' : (f.default || ''));
        }
        box.appendChild(inp);
      }
      if (f.help) { var hp = document.createElement('p'); hp.className = 'help'; hp.style.margin = '6px 0 0'; hp.textContent = f.help; box.appendChild(hp); }
    });
    hubMsg('#hf-msg', '');
    delete $('#hubcard').dataset.dirty;
    $('#hf-host').focus();
  }
  function readHubForm() {
    var a = hubEditing.app, body = { app: a.id, name: $('#hf-name').value, url: buildAddress(),
                                     home: $('#hf-home').checked };
    if (hubEditing.item) body.id = hubEditing.item.id;
    a.fields.forEach(function (f) {
      var e = $('#hff-' + f.key);
      body[f.key] = f.kind === 'checkbox' ? e.checked : e.value;
    });
    return body;
  }
  $('#hf-test').addEventListener('click', function () {
    var b = $('#hf-test'); b.disabled = true;
    hubMsg('#hf-msg', 'Testing…', true);
    api('POST', '/api/setup/hub/test', readHubForm()).then(function (r) { hubMsg('#hf-msg', r.message, r.ok); })
      .catch(function (e) { hubMsg('#hf-msg', e.message, false); })
      .then(function () { b.disabled = false; });
  });
  $('#hf-save').addEventListener('click', function () {
    var b = $('#hf-save'); b.disabled = true;
    var name = $('#hf-name').value || hubEditing.app.name;
    api('POST', '/api/setup/hub', readHubForm()).then(function () {
      delete $('#hubcard').dataset.dirty;
      $('#hub-form').hidden = true;
      hubMsg('#hub-msg', name + ' saved. Press Push at the top to send it to your screens.', true);
      pushReady();
      return loadHub();
    }).catch(function (e) { hubMsg('#hf-msg', e.message, false); })
      .then(function () { b.disabled = false; });
  });
  $('#hf-cancel').addEventListener('click', function () {
    $('#hub-form').hidden = true;
    delete $('#hubcard').dataset.dirty;
  });
  /* The address in three boxes: protocol, IP and port (port preset to the app's usual one). */
  function setAddress(url, a) {
    var scheme = a.scheme, host = '', port = a.port, path = '';
    if (url) {
      try {
        var u = new URL(url);
        scheme = u.protocol.replace(':', '');
        host = u.hostname;
        port = u.port || (scheme === 'https' ? 443 : 80);
        path = u.pathname === '/' ? '' : u.pathname.replace(/\/$/, '');
      } catch (e) { host = url; }
    }
    $('#hf-scheme').value = scheme;
    $('#hf-host').value = host;
    $('#hf-port').value = port;
    $('#hf-path').value = path;
    showPreview();
  }
  function buildAddress() {
    var host = $('#hf-host').value.trim();
    if (!host) return '';
    var path = $('#hf-path').value.trim().replace(/\/$/, '');
    if (path && path.charAt(0) !== '/') path = '/' + path;
    var port = String($('#hf-port').value || '').trim();
    return $('#hf-scheme').value + '://' + host + (port ? ':' + port : '') + path;
  }
  function showPreview() {
    var url = buildAddress(), p = $('#hf-preview');
    p.innerHTML = '';
    if (!url) return;
    p.appendChild(document.createTextNode('RambleBase will connect to '));
    var b = document.createElement('b'); b.textContent = url; p.appendChild(b);
  }
  // Someone pasted a whole address into the IP box: split it into the three boxes.
  $('#hf-host').addEventListener('input', function () {
    var v = $('#hf-host').value.trim();
    if (/^https?:\/\//i.test(v) && hubEditing) setAddress(v, hubEditing.app);
    else if (/[:/]/.test(v) && !/^\[/.test(v)) {
      var m = v.match(/^([^:/]+)(?::(\d+))?(\/.*)?$/);
      if (m) { $('#hf-host').value = m[1]; if (m[2]) $('#hf-port').value = m[2]; if (m[3]) $('#hf-path').value = m[3]; }
    }
    showPreview();
  });
  // Switching http <-> https: if the port was just the standard one (80 / 443), switch it too.
  // An app's own port (Proxmox 8006, Frigate 5000...) stays as it is.
  $('#hf-scheme').addEventListener('change', function () {
    var port = String($('#hf-port').value || '').trim();
    var https = $('#hf-scheme').value === 'https';
    if (port === '' || port === '80' || port === '443') $('#hf-port').value = https ? 443 : 80;
    showPreview();
  });
  ['#hf-scheme', '#hf-port', '#hf-path'].forEach(function (id) {
    $(id).addEventListener('input', showPreview);
    $(id).addEventListener('change', showPreview);
  });

  $('#hub-form').addEventListener('input', function () {
    $('#hubcard').dataset.dirty = '1';
    hubMsg('#hf-msg', 'Not saved yet. Press Save when you\'re done.', 'note');
  });

  /* ---------- Watch row (apps installed on the sticks) ---------- */
  var appItems = [];
  function loadApps() {
    return api('GET', '/api/setup/apps' + tq()).then(function (r) {
      appItems = r.items;
      popular = r.popular || [];
      var n = r.sticks.length;
      $('#apps-note').textContent = r.tv
        ? (n ? 'The apps installed on this TV. Tick the ones to show; ↑ ↓ sets the order. Apps you install from ' +
               'the Appstore (the "+ Get apps" tile) are added by themselves.'
             : 'This TV hasn\'t sent its app list yet. Open RambleBase on it and its apps appear here.')
        : (n ? 'The Watch row a computer\'s browser shows. Apps from every stick are listed. ' +
               'The web address is what opens when you click the tile on a computer.'
             : 'No stick has reported its apps yet. Open RambleBase on a Fire Stick and its apps appear here.');
      drawApps();
    }).catch(function (e) { hubMsg('#apps-msg', e.message, false); });
  }
  function drawApps() {
    var box = $('#apps-list');
    box.innerHTML = '';
    drawPopular();
    var shown = appItems.filter(function (a) { return a.shown; });
    var hidden = appItems.filter(function (a) { return !a.shown; });
    $('#apps-count').textContent = shown.length + ' shown';
    $('#apps-count').className = 'chip' + (shown.length ? ' on' : '');
    function row(a, i, list) {
      var r = document.createElement('div');
      r.className = 'app-row' + (a.shown ? '' : ' off');
      var cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = a.shown;
      cb.setAttribute('aria-label', 'Show ' + a.name);
      cb.addEventListener('change', function () {
        a.shown = cb.checked;
        // Switched on: goes to the end of the row. Switched off: drops down to the others.
        appItems.splice(appItems.indexOf(a), 1);
        var lastShown = appItems.filter(function (x) { return x.shown; }).length;
        appItems.splice(a.shown ? lastShown : appItems.length, 0, a);
        appsDirty(); drawApps();
      });
      r.appendChild(cb);
      var who = document.createElement('div');
      var b = document.createElement('b'); b.textContent = a.name; who.appendChild(b);
      var sm = document.createElement('small');
      if (!a.installed_on.length) {
        sm.textContent = a.package + (tvId ? ' · not on this TV yet (its tile opens the Appstore)'
                                           : ' · not installed on any stick that has reported');
        sm.className = 'warn';
      }
      else sm.textContent = a.package + (a.system ? ' · built in' : '');
      who.appendChild(sm);
      r.appendChild(who);
      var web = document.createElement('input'); web.type = 'text'; web.value = a.web || '';
      web.placeholder = a.auto_web || 'No website (optional)';
      web.title = 'Opens when you click the tile in a computer\'s browser';
      web.addEventListener('input', function () { a.web = web.value; appsDirty(); });
      r.appendChild(web);
      [['↑', -1], ['↓', 1]].forEach(function (x) {
        var btn = document.createElement('button'); btn.className = 'small'; btn.textContent = x[0];
        btn.disabled = x[1] < 0 ? i === 0 : i === list.length - 1;
        if (!a.shown) btn.style.visibility = 'hidden';   // only the apps on the row have an order
        btn.addEventListener('click', function () {
          var at = appItems.indexOf(a), to = at + x[1];
          appItems.splice(at, 1); appItems.splice(to, 0, a);
          appsDirty(); drawApps();
        });
        r.appendChild(btn);
      });
      box.appendChild(r);
    }
    shown.forEach(function (a, i) { row(a, i, shown); });
    // Amazon's own apps and other built-in extras (Appstore, Music, Photos...) are tucked away
    // unless you ask for them.
    var clutter = hidden.filter(function (a) { return a.clutter; });
    var list = showClutter ? hidden : hidden.filter(function (a) { return !a.clutter; });
    if (list.length) {
      var sep = document.createElement('div'); sep.className = 'app-sep'; sep.textContent = 'Not on the home screen';
      box.appendChild(sep);
      list.forEach(function (a, i) { row(a, i, list); });
    }
    if (clutter.length) {
      var more = document.createElement('button'); more.className = 'small x';
      more.textContent = showClutter ? 'Hide Amazon\'s built-in apps'
        : 'Show Amazon\'s built-in apps (' + clutter.length + ')';
      more.addEventListener('click', function () { showClutter = !showClutter; drawApps(); });
      box.appendChild(more);
    }
  }
  var showClutter = false;

  /* Add apps by hand: a popular one from the dropdown, or your own. They go on the end of the row. */
  var popular = [];
  function drawPopular() {
    var sel = $('#add-pop');
    sel.innerHTML = '';
    var have = {};
    appItems.forEach(function (a) { if (a.shown) have[a.package] = 1; });
    var left = popular.filter(function (p) { return !have[p.package]; });
    var first = document.createElement('option');
    first.value = ''; first.textContent = left.length ? 'Pick an app…' : 'They\'re all on the row already';
    sel.appendChild(first);
    left.forEach(function (p) {
      var o = document.createElement('option'); o.value = p.package; o.textContent = p.name; sel.appendChild(o);
    });
  }
  function addApp(a) {
    var existing = appItems.filter(function (x) { return x.package === a.package; })[0];
    if (existing) {
      if (existing.shown) { hubMsg('#apps-msg', existing.name + ' is already on the row.', 'note'); return; }
      appItems.splice(appItems.indexOf(existing), 1);
      a = existing;
    } else {
      a = { package: a.package, name: a.name, web: a.web || '', auto_web: a.auto_web || '', installed_on: [] };
    }
    a.shown = true;
    appItems.splice(appItems.filter(function (x) { return x.shown; }).length, 0, a);
    appsDirty(); drawApps();
    hubMsg('#apps-msg', a.name + ' added. Press Save.' + (a.installed_on.length ? ''
      : ' It isn\'t installed on ' + (tvId ? 'this TV' : 'any stick') + ' yet: pressing it on the TV opens the Appstore to get it.'), 'note');
  }
  $('#add-pop-go').addEventListener('click', function () {
    var pk = $('#add-pop').value;
    var p = popular.filter(function (x) { return x.package === pk; })[0];
    if (p) addApp(p);
  });
  $('#own-go').addEventListener('click', function () {
    var name = $('#own-name').value.trim(), pkg = $('#own-pkg').value.trim(), web = $('#own-web').value.trim();
    if (!name || !/^[A-Za-z0-9_.]{2,120}$/.test(pkg)) {
      hubMsg('#apps-msg', 'Fill in a name and a package name like com.example.app', false); return;
    }
    if (web && !/^https?:\/\//.test(web)) { hubMsg('#apps-msg', 'The website should start with http:// or https://', false); return; }
    addApp({ name: name, package: pkg, web: web });
    $('#own-name').value = ''; $('#own-pkg').value = ''; $('#own-web').value = '';
  });
  function appsDirty() {
    $('#appscard').dataset.dirty = '1';
    hubMsg('#apps-msg', 'Not saved yet. Press Save when you\'re done.', 'note');
    refreshSaveAll();
  }
  function saveApps() {
    var b = $('#apps-save'); b.disabled = true;
    var apps = appItems.filter(function (a) { return a.shown; })
      .map(function (a) { return { name: a.name, package: a.package, web: (a.web || '').trim() }; });
    return api('POST', '/api/setup/apps' + tq(), { apps: apps }).then(function () {
      delete $('#appscard').dataset.dirty;
      hubMsg('#apps-msg', 'Saved. Press Push at the top to send it to the TV.', true);
      pushReady();
      refreshSaveAll();
      return loadApps();
    }).catch(function (e) { hubMsg('#apps-msg', e.message, false); })
      .then(function () { b.disabled = false; });
  }
  $('#apps-save').addEventListener('click', saveApps);

  /* ---------- Background photos ---------- */
  function loadBgs() {
    return api('GET', '/api/backgrounds' + tq()).then(function (list) {
      var box = $('#bg-list');
      box.innerHTML = '';
      $('#bg-empty').hidden = list.length > 0;
      $('#bg-count').textContent = list.length ? list.length + ' photo' + (list.length === 1 ? '' : 's') : 'None';
      $('#bg-count').className = 'chip' + (list.length ? ' on' : '');
      list.forEach(function (name) {
        var it = document.createElement('div'); it.className = 'bgitem';
        var img = document.createElement('img'); img.loading = 'lazy'; img.alt = name;
        img.src = '/bg/' + name.split('/').map(encodeURIComponent).join('/') + '?w=320';
        var del = document.createElement('button'); del.textContent = 'Delete';
        del.addEventListener('click', function () {
          if (!confirm('Delete ' + name + '?')) return;
          api('DELETE', '/api/setup/backgrounds/' + name.split('/').map(encodeURIComponent).join('/'))
            .then(function () { pushReady(); return loadBgs(); }).catch(function (e) { hubMsg('#bg-msg', e.message, false); });
        });
        var cap = document.createElement('span'); cap.textContent = name;
        it.appendChild(img); it.appendChild(del); it.appendChild(cap);
        box.appendChild(it);
      });
    }).catch(function (e) { hubMsg('#bg-msg', e.message, false); });
  }
  // Each picked photo is sent on its own, one after another.
  function uploadBgs(files) {
    files = Array.prototype.slice.call(files || []);
    if (!files.length) return;
    var done = 0, failed = [];
    files.reduce(function (p, f) {
      return p.then(function () {
        hubMsg('#bg-msg', 'Adding ' + (done + 1) + ' of ' + files.length + '…', 'note');
        return fetch('/api/setup/backgrounds?name=' + encodeURIComponent(f.name) + (tvId ? '&tv=' + encodeURIComponent(tvId) : ''), {
          method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-Setup-Pin': pin() }, body: f
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (b) {
            if (!r.ok) failed.push(b.detail || f.name);
            else done++;
          });
        }).catch(function () { failed.push(f.name + ': upload failed'); });
      });
    }, Promise.resolve()).then(function () {
      hubMsg('#bg-msg', failed.length ? (done ? done + ' added. ' : '') + failed.join(' ')
        : done + ' photo' + (done === 1 ? '' : 's') + ' added. Press Push at the top to send them to the screen.',
        !failed.length);
      $('#bg-file').value = '';
      if (done) pushReady();
      loadBgs();
    });
  }
  $('#bg-file').addEventListener('change', function () { uploadBgs($('#bg-file').files); });
  var drop = $('#bg-drop');
  ['dragenter', 'dragover'].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add('over'); });
  });
  ['dragleave', 'drop'].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove('over'); });
  });
  drop.addEventListener('drop', function (e) { uploadBgs(e.dataTransfer.files); });

  load();
  loadHub();
  loadApps();
  loadBgs();
})();
