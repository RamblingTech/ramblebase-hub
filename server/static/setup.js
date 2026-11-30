/* RambleBase settings page. Runs in a normal browser on your PC or phone, not on the TV. */
(function () {
  'use strict';
  var view = null;
  var READY_KEY = { location: 'weather', frigate: 'cameras', seerr: 'requests', plex: 'plex',
                    jellyfin: 'jellyfin', tunarr: 'livetv', ups: 'ups', status: 'status' };

  function $(s, root) { return (root || document).querySelector(s); }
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

  function serverRow(s) {
    var row = document.createElement('div');
    row.className = 'grid3 srv';
    row.innerHTML = '<input type="text" class="s-name" aria-label="Server name">' +
      '<input type="text" class="s-host" aria-label="Server address">' +
      '<input type="number" class="s-port" aria-label="Port">' +
      '<button class="x" title="Remove">Remove</button>';
    $('.s-name', row).value = s.name || '';
    $('.s-host', row).value = s.host || '';
    $('.s-port', row).value = s.port || '';
    $('.x', row).addEventListener('click', function () { row.remove(); });
    $('#servers').appendChild(row);
  }

  // Puts the server's saved settings into the page. With "only", just that one card is refilled,
  // so saving one card never throws away what you've typed (but not saved) in another.
  function fill(v, only) {
    view = v;
    function want(sec) { return !only || only === sec; }
    if (want('general')) {
      $('#g-idle').value = v.general.idle_minutes;
      $('#g-drift').value = v.general.drift_seconds;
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
    if (want('frigate')) {
      $('#f-url').value = v.frigate.url || '';
      $('#f-stream').value = v.frigate.standby_stream || 'birdseye';
      $('#f-cams').value = (v.frigate.cameras || []).join(', ');
      $('#f-alerts').checked = v.frigate.alerts;
      $('#f-zone').checked = v.frigate.require_zone;
    }
    if (want('seerr')) { $('#s-url').value = v.seerr.url || ''; keyField($('#s-key'), v.seerr.key); }
    if (want('plex')) { $('#p-url').value = v.plex.url || ''; keyField($('#p-key'), v.plex.key); }
    if (want('jellyfin')) {
      $('#j-url').value = v.jellyfin.url || '';
      keyField($('#j-key'), v.jellyfin.key);
      $('#j-user').value = v.jellyfin.user || '';
    }
    if (want('tunarr')) $('#t-url').value = v.tunarr.url || '';
    if (want('ups')) {
      $('#u-host').value = v.ups.host || '';
      $('#u-port').value = v.ups.port || 3493;
      $('#u-name').value = v.ups.name || '';
    }
    if (want('status')) {
      $('#servers').innerHTML = '';
      (v.status.servers.length ? v.status.servers : [{}]).forEach(serverRow);
      $('.results', card('status')).innerHTML = '';
    }
    Object.keys(READY_KEY).forEach(function (sec) {
      if (want(sec)) $('.on', card(sec)).checked = !!v[sec].enabled;
      setChip(sec);   // every chip, so "Needs setup" / "On" stays right
    });
    document.querySelectorAll('.card[data-sec]').forEach(function (c) {
      if (want(c.getAttribute('data-sec'))) delete c.dataset.dirty;
    });
  }

  /* ---------- "Not saved yet" ---------- */
  function markDirty(sec) {
    var c = card(sec);
    c.dataset.dirty = '1';
    msg(sec, 'Not saved yet. Press Save when you\'re done.', 'note');
  }
  window.addEventListener('beforeunload', function (e) {
    if (document.querySelector('.card[data-dirty]')) { e.preventDefault(); e.returnValue = ''; }
  });

  function load() {
    api('GET', '/api/setup').then(function (v) {
      $('#pinbox').hidden = true;
      $('#cards').hidden = false;
      fill(v);
    }).catch(function (e) {
      if (e.message !== 'PIN needed') document.querySelector('.lead').textContent = "Couldn't load the settings: " + e.message;
    });
  }

  /* ---------- reading a card ---------- */
  function read(sec) {
    var on = $('.on', card(sec));
    var enabled = on ? on.checked : true;
    switch (sec) {
      case 'general': return { idle_minutes: $('#g-idle').value, drift_seconds: $('#g-drift').value,
                               quiet_enabled: $('#g-qon').checked, quiet_start: $('#g-qs').value, quiet_end: $('#g-qe').value };
      case 'location': return { enabled: enabled, name: $('#l-name').value, lat: $('#l-lat').value, lon: $('#l-lon').value };
      case 'frigate': return { enabled: enabled, url: $('#f-url').value, standby_stream: $('#f-stream').value,
                               cameras: $('#f-cams').value.split(',').map(function (s) { return s.trim(); }).filter(Boolean),
                               alerts: $('#f-alerts').checked, require_zone: $('#f-zone').checked };
      case 'seerr': return { enabled: enabled, url: $('#s-url').value, new_key: $('#s-key').value };
      case 'plex': return { enabled: enabled, url: $('#p-url').value, new_key: $('#p-key').value };
      case 'jellyfin': return { enabled: enabled, url: $('#j-url').value, new_key: $('#j-key').value, user: $('#j-user').value };
      case 'tunarr': return { enabled: enabled, url: $('#t-url').value };
      case 'ups': return { enabled: enabled, host: $('#u-host').value, port: $('#u-port').value, name: $('#u-name').value };
      case 'status':
        var servers = [];
        document.querySelectorAll('#servers .srv').forEach(function (r) {
          servers.push({ name: $('.s-name', r).value, host: $('.s-host', r).value, port: $('.s-port', r).value });
        });
        return { enabled: enabled, servers: servers };
    }
  }

  function save(sec, quiet) {
    var body = {};
    body[sec] = read(sec);
    var btn = $('.save', card(sec));
    if (btn) btn.disabled = true;
    return api('POST', '/api/setup', body).then(function (v) {
      fill(v, sec);
      if (!quiet) {
        var ready = sec === 'general' || !body[sec].enabled || v.ready[READY_KEY[sec]];
        msg(sec, ready ? 'Saved.' : 'Saved, but it still needs its address' +
          (sec === 'seerr' || sec === 'plex' || sec === 'jellyfin' ? ' and key' : '') + ' before it shows on the TV.', ready);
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
      if (sec === 'frigate' && r.cameras && r.cameras.length && !$('#f-cams').value.trim()) {
        $('#f-cams').value = r.cameras.join(', ');
      }
      if (sec === 'status' && r.results) {
        var box = $('.results', card(sec));
        box.innerHTML = '';
        r.results.forEach(function (x) {
          var s = document.createElement('span');
          s.className = 'chip ' + (x.up ? 'on' : 'need');
          s.textContent = (x.up ? '✓ ' : '✕ ') + x.name;
          box.appendChild(s);
        });
      }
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
  $('#g-qon').addEventListener('change', function () { $('#g-qtimes').hidden = !$('#g-qon').checked; });

  $('.add', card('status')).addEventListener('click', function () { serverRow({}); });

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

  load();
})();
