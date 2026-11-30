/* Animated weather icons, drawn as SVG so they stay sharp on any TV.
   RBWeatherIcon(kind, isDay) -> an <svg> string. kind: clear, partly, cloudy, rain, snow, storm, fog.
   The movement lives in style.css (look for "weather icons"). */
(function () {
  'use strict';
  var SUN = '#ffc940', CLOUD = '#e3eaee', DARK = '#9aa7b0', RAIN = '#5fb3ff', SNOW = '#ffffff', BOLT = '#ffd23f', MOON = '#efe8c8';

  function sun(cx, cy, r, rays) {
    var lines = '';
    for (var i = 0; i < 8; i++) {
      var a = i * Math.PI / 4, x1 = cx + Math.cos(a) * (r + 5), y1 = cy + Math.sin(a) * (r + 5);
      var x2 = cx + Math.cos(a) * (r + 5 + rays), y2 = cy + Math.sin(a) * (r + 5 + rays);
      lines += '<line x1="' + x1.toFixed(1) + '" y1="' + y1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) + '"/>';
    }
    return '<g class="wx-rays" style="transform-origin:' + cx + 'px ' + cy + 'px" stroke="' + SUN + '" stroke-width="3" stroke-linecap="round">' + lines + '</g>' +
           '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="' + SUN + '"/>';
  }
  function moon(cx, cy, r) {
    // A crescent: a full circle with a darker circle bitten out of it.
    return '<g class="wx-bob"><path fill="' + MOON + '" d="M' + (cx + r * 0.35) + ' ' + (cy - r) +
           'A' + r + ' ' + r + ' 0 1 0 ' + (cx + r) + ' ' + (cy + r * 0.45) +
           'A' + (r * 0.8) + ' ' + (r * 0.8) + ' 0 1 1 ' + (cx + r * 0.35) + ' ' + (cy - r) + 'Z"/></g>' +
           '<circle class="wx-tw" cx="' + (cx + r + 8) + '" cy="' + (cy - r + 2) + '" r="1.6" fill="#fff"/>' +
           '<circle class="wx-tw wx-d2" cx="' + (cx + r + 2) + '" cy="' + (cy + 4) + '" r="1.2" fill="#fff"/>';
  }
  function cloud(x, y, s, fill, cls) {
    // A fluffy cloud whose bottom-left corner sits at (x, y), s = scale.
    // Outer layer = where the cloud sits; inner layer = the drift (an animation would wipe out the position).
    return '<g transform="translate(' + x + ' ' + y + ') scale(' + s + ')"><g class="' + (cls || 'wx-drift') + '">' +
           '<path fill="' + fill + '" d="M8 30h34a10 10 0 0 0 0-20 14 14 0 0 0-26-3A10 10 0 0 0 8 30z"/></g></g>';
  }
  function drops(xs, y0, colour, cls, shape) {
    return xs.map(function (x, i) {
      var d = ' style="animation-delay:' + (i * 0.35).toFixed(2) + 's"';
      return shape === 'dot'
        ? '<circle class="' + cls + '"' + d + ' cx="' + x + '" cy="' + y0 + '" r="2.4" fill="' + colour + '"/>'
        : '<line class="' + cls + '"' + d + ' x1="' + x + '" y1="' + y0 + '" x2="' + (x - 2) + '" y2="' + (y0 + 7) +
          '" stroke="' + colour + '" stroke-width="3" stroke-linecap="round"/>';
    }).join('');
  }

  var ICONS = {
    clear: function (day) { return day ? sun(32, 32, 11, 7) : moon(30, 32, 14); },
    partly: function (day) {
      // The sun (or moon) peeks out top-right, the cloud sits in front, lower left.
      return (day ? sun(41, 20, 9, 5) : moon(40, 19, 10)) + cloud(3, 22, 0.92, CLOUD);
    },
    cloudy: function () { return cloud(14, 10, 0.8, DARK, 'wx-drift wx-slow') + cloud(2, 20, 1, CLOUD); },
    rain: function () { return cloud(6, 6, 1, CLOUD) + drops([22, 32, 42], 44, RAIN, 'wx-fall'); },
    snow: function () { return cloud(6, 6, 1, CLOUD) + drops([22, 32, 42], 46, SNOW, 'wx-snow', 'dot'); },
    storm: function () {
      return cloud(6, 4, 1, DARK) +
             '<path class="wx-flash" fill="' + BOLT + '" d="M35 36l-7 12h6l-3 10 10-14h-6l4-8z"/>' +
             drops([20, 46], 42, RAIN, 'wx-fall');
    },
    fog: function () {
      return cloud(8, 4, 0.9, DARK) + [38, 46, 54].map(function (y, i) {
        return '<line class="wx-fog" style="animation-delay:' + (i * 0.6) + 's" x1="' + (10 + i * 2) + '" y1="' + y +
               '" x2="' + (54 - i * 2) + '" y2="' + y + '" stroke="' + CLOUD + '" stroke-width="3" stroke-linecap="round"/>';
      }).join('');
    }
  };

  window.RBWeatherIcon = function (kind, isDay) {
    var draw = ICONS[kind] || ICONS.cloudy;
    return '<svg class="wx" viewBox="0 0 64 64" aria-hidden="true">' + draw(isDay !== false) + '</svg>';
  };
})();
