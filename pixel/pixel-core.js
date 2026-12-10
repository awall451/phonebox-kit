/* The animation core of Rocky, the pixel buddy, by Carl Herbst: sprite painting with its water reflection,
   particles, the red tint for errors, and the pace of each mood. It draws on a canvas it is given and knows
   nothing of the page around it.
   Used twice: tools/rocky-sprite.mjs builds it into tiles/rocky-tile.html (Carl's own tile), and apply.py puts
   it into tiles/buddy-tile.html when the buddy's species is a pixel animal (pixel/<species>.json).
   One function expression, old-style JavaScript: (core)(S, canvas) -> { W, H, setMood, mood, wake }.
   S is the sprite data that tools/rocky-sprite.mjs writes. The canvas gets W x H pixels; scaling it up (by a
   whole number, with image-rendering: pixelated) is the caller's job. Frames are painted only while the page
   is visible and only when the picture changes. */
(function (S, cv) {
  // ms = time per frame; after `burst` seconds a mood settles to the `slow` pace, so only the
  // first moments of a mood cost frames.
  var MOODS = {
    quiet:  { ms: 1000, steps: ['rest', 'rest', 'rest', 'breathe', 'breathe', 'breathe', 'rest', 'rest', 'blink', 'rest', 'rest', 'step'] },
    busy:   { ms: 500,  steps: ['work1', 'work2'] },
    busy3:  { ms: 320,  steps: ['work1', 'work2'], burst: 30, slow: 500 },
    asking: { ms: 400,  steps: ['ask1', 'ask2'], burst: 20, slow: 800 },
    error:  { ms: 200,  steps: ['err1', 'err2'], burst: 6, slow: 1000 },
    done:   { ms: 300,  steps: ['bump1', 'bump2', 'bump2', 'bump1'] },
    asleep: { ms: 2500, steps: ['doze1', 'doze2'] }
  };
  var BITS = {
    note:  ['..#.', '..##', '..#.', '###.', '###.'],
    chord: ['...#', '...#', '.###', '.###', '...#', '####', '###.'],
    pair:  ['.#####', '.#...#', '.#...#', '##..##', '##..##'],
    q:     ['.###.', '#...#', '...#.', '..#..', '.....', '..#..'],
    z:     ['###', '.#.', '###'],
    Z:     ['####', '..#.', '.#..', '####'],
    dot:   ['#'],
    plus:  ['.#.', '###', '.#.']
  };
  var PL = 3, PR = 6, PT = 8, RR = 9;
  var W = S.w + PL + PR, H = S.refl + PT + RR;
  var ctx = cv.getContext('2d');
  cv.width = W; cv.height = H;

  function mix(a, b, t) {
    var o = '#';
    for (var i = 1; i < 6; i += 2) {
      var v = Math.round(parseInt(a.substr(i, 2), 16) * (1 - t) + parseInt(b.substr(i, 2), 16) * t).toString(16);
      o += v.length < 2 ? '0' + v : v;
    }
    return o;
  }
  function tint(t) { var p = {}; for (var k in S.pal) p[k] = 'gGHw'.indexOf(k) >= 0 ? S.pal[k] : mix(S.pal[k], '#e5383b', t); return p; }
  var PALS = [S.pal, tint(0.45), tint(0.65)];

  // Frames are unpacked and painted once each (sprite plus its water reflection) and kept.
  var rowsOf = {}, painted = {};
  function rows(name) {
    return rowsOf[name] || (rowsOf[name] = S.frames[name].r.split('/').map(function (r) {
      return r.replace(/(\D)(\d+)/g, function (m, c, n) { return new Array(+n + 1).join(c); });
    }));
  }
  function picture(name, p) {
    var key = name + p;
    if (painted[key]) return painted[key];
    var c = document.createElement('canvas'), x, y, r, g = c.getContext('2d'), R = rows(name), pal = PALS[p];
    c.width = W; c.height = H;
    for (y = 0; y < R.length; y++) for (x = 0; x < R[y].length; x++) if (R[y][x] !== '.') { g.fillStyle = pal[R[y][x]]; g.fillRect(PL + x, PT + y, 1, 1); }
    var gy = PT + S.refl;
    g.fillStyle = '#1d2a3a'; g.fillRect(0, gy, W, 1);
    for (r = 1; r < RR; r++) {
      var row = R[S.refl - 1 - (r - 1) * 2]; if (!row) break;
      var sh = r > 1 ? Math.round(Math.sin(name.length * 2 + r * 1.3) * 1.2) : 0, t = [0.42, 0.58, 0.74][Math.min(2, Math.floor((r - 1) / 3))];
      for (x = 0; x < row.length; x++) if (row[x] !== '.' && (x * 3 + r * 5 + name.length) % 11) { g.fillStyle = mix(pal[row[x]], '#0b1522', t); g.fillRect(PL + x + sh, gy + r, 1, 1); }
    }
    return (painted[key] = c);
  }

  var mood = 'quiet', since = Date.now(), n = 0, parts = [], shown = '', timer = null, seed = 7;
  function rnd() { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }
  function add(bit, x, y, vx, vy, life, col) { parts.push({ bit: bit, x: x, y: y, vx: vx, vy: vy, life: life, col: col }); }
  function bit(b, x, y, col) {
    ctx.fillStyle = col;
    for (var j = 0; j < BITS[b].length; j++) for (var i = 0; i < BITS[b][j].length; i++)
      if (BITS[b][j][i] === '#') ctx.fillRect(Math.round(x) + i, Math.round(y) + j, 1, 1);
  }
  function pace() {
    var m = MOODS[mood];
    return m.burst && Date.now() - since > m.burst * 1000 ? m.slow : m.ms;
  }
  function tick() {
    var m = MOODS[mood], name = m.steps[n % m.steps.length], f = S.frames[name];
    var ax = PL + f.ax, ay = PT + f.ay, top = PT + 4, mid = PL + S.w / 2, i;
    for (i = 0; i < parts.length; i++) { parts[i].x += parts[i].vx; parts[i].y += parts[i].vy; parts[i].life--; }
    parts = parts.filter(function (p) { return p.life > 0 && p.y < PT + S.refl - 2; });
    if (mood === 'quiet' && name === 'blink') add('note', mid + 8, top - 4, 1, -2, 3, '#2dd4bf');
    if (mood === 'busy' || mood === 'busy3') {
      if (name === 'work2') for (i = 0; i < 3; i++) add('dot', ax - 3 + rnd() * 6, ay + 2 + rnd() * 4, 0, 0, 1, i ? '#ffd76a' : '#ffffff');
      if (n % 8 === 3) add('pair', mid - 12, top - 3, -1, -2, 3, '#2dd4bf');
    }
    if (mood === 'asking' && n % 6 === 0) add('chord', PL + 6, top, -1, -2, 4, '#f0b429');
    if (mood === 'error' && n % 2 === 0) add(n % 4 ? 'note' : 'chord', mid - 10 + rnd() * 20, top - 2, rnd() * 4 - 2, -2, 3, '#ef5f5f');
    if (mood === 'done') {
      for (i = 0; i < 3; i++) add(rnd() < 0.25 ? 'plus' : 'dot', rnd() * W, -2 + rnd() * 6, rnd() - 0.5, 3 + rnd() * 2, 14, ['#f0b429', '#2dd4bf', '#ef5f5f', '#4cc38a', '#e8edf3'][Math.floor(rnd() * 5)]);
      if (n % 4 === 0) add('chord', PL + 5, top, -1, -2, 4, '#4cc38a');
    }
    if (mood === 'asleep' && n % 2 === 0) add(n % 4 ? 'z' : 'Z', mid + 10, PT + 12, 2, -3, 2, '#8591a0');
    var p = mood === 'error' ? 1 + n % 2 : 0, dx = mood === 'error' ? (n % 2 ? 1 : -1) : 0;
    var ask = mood === 'asking' && n % 4 !== 3;
    // Draw only when the picture differs from what is on the canvas.
    var sig = name + p + dx + ask + parts.map(function (q) { return q.bit + Math.round(q.x) + ',' + Math.round(q.y); }).join(';');
    if (sig !== shown) {
      shown = sig;
      ctx.clearRect(0, 0, W, H);
      ctx.drawImage(picture(name, p), dx, 0);
      for (i = 0; i < parts.length; i++) bit(parts[i].bit, parts[i].x, parts[i].y, parts[i].col);
      if (ask) bit('q', Math.min(W - 6, ax + 4), Math.max(0, ay - 9), '#f0b429');
    }
    n++;
  }
  function loop() { timer = null; if (document.hidden) return; tick(); timer = setTimeout(loop, pace()); }
  function wake() { if (!timer && !document.hidden) loop(); }
  document.addEventListener('visibilitychange', wake);
  function setMood(m) {
    if (m === mood) return false;
    mood = m; since = Date.now(); n = 0; parts = [];
    clearTimeout(timer); timer = null; wake();
    return true;
  }
  return { W: W, H: H, setMood: setMood, mood: function () { return mood; }, wake: wake };
})
