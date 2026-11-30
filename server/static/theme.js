/* RambleBase theme: turns two colours (accent + background) into every shade the screens use.
   Shared by the TV page and the settings page preview. */
(function () {
  'use strict';
  var DEFAULT = { accent: '#2fbf71', background: '#0b1410' };
  function rgb(hex) {
    var h = String(hex || '').replace('#', '');
    if (h.length === 3) h = h.replace(/(.)/g, '$1$1');
    var n = parseInt(h, 16);
    return isNaN(n) || h.length !== 6 ? null : [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function mix(a, b, t) { return [0, 1, 2].map(function (i) { return Math.round(a[i] + (b[i] - a[i]) * t); }); }
  function css(c, alpha) { return alpha == null ? 'rgb(' + c.join(',') + ')' : 'rgba(' + c.join(',') + ',' + alpha + ')'; }
  function light(c) { return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255; }

  /* Every colour the screens use, worked out from the two you picked. */
  function shades(theme) {
    var acc = rgb(theme && theme.accent) || rgb(DEFAULT.accent);
    var bg = rgb(theme && theme.background) || rgb(DEFAULT.background);
    var white = [255, 255, 255];
    return {
      '--accent': css(acc),
      '--on-accent': light(acc) > 0.55 ? '#0b0f0d' : light(acc) > 0.35 ? '#04130b' : '#ffffff',
      '--bg': css(bg),
      '--bg-rgb': bg.join(','),
      '--panel': css(mix(mix(bg, acc, 0.07), white, 0.025), 0.82),
      '--raise': css(mix(mix(bg, acc, 0.12), white, 0.06)),
      '--line2': css(mix(mix(bg, acc, 0.06), white, 0.04)),
      '--focusrow': css(mix(bg, acc, 0.16)),
      '--muted': css(mix(mix(bg, white, 0.58), acc, 0.12))   // quiet grey text, tinted to match
    };
  }
  function apply(theme, el) {
    var s = shades(theme), root = (el || document.documentElement).style;
    Object.keys(s).forEach(function (k) { root.setProperty(k, s[k]); });
  }
  window.RBTheme = { apply: apply, shades: shades, DEFAULT: DEFAULT,
    ACCENTS: [['Green', '#2fbf71'], ['Blue', '#2d8cf0'], ['Purple', '#9b6bff'], ['Pink', '#ff5fa2'],
              ['Red', '#ef4b4b'], ['Orange', '#ff8a3d'], ['Gold', '#f2c230'], ['Teal', '#22c3b5']],
    BACKGROUNDS: [['Dark green', '#0b1410'], ['Black', '#000000'], ['Charcoal', '#141518'],
                  ['Navy', '#0b1222'], ['Plum', '#160d1f']] };
})();
