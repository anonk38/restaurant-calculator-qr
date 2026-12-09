/* Tiny QR code generator (byte mode, error correction M, versions 1-10: up to 213 bytes). No dependencies. */
(function (g) {
  'use strict';
  // [ec codewords per block, [[blocks, data codewords per block], ...]] for ECC level M, index = version
  var EC = [null, [10, [[1, 16]]], [16, [[1, 28]]], [26, [[1, 44]]], [18, [[2, 32]]], [24, [[2, 43]]], [16, [[4, 27]]],
    [18, [[4, 31]]], [22, [[2, 38], [2, 39]]], [22, [[3, 36], [2, 37]]], [26, [[4, 43], [1, 44]]]];
  var ALIGN = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];

  var EXP = new Array(512), LOG = new Array(256), x = 1, i;
  for (i = 0; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11d; }
  for (i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  function mul(a, b) { return a && b ? EXP[LOG[a] + LOG[b]] : 0; }
  function rsGen(n) {
    var p = [1], k, j;
    for (k = 0; k < n; k++) {
      var q = new Array(p.length + 1).fill(0);
      for (j = 0; j < p.length; j++) { q[j] ^= p[j]; q[j + 1] ^= mul(p[j], EXP[k]); }
      p = q;
    }
    return p; // highest degree first, leading coeff 1
  }
  function rsRem(data, n) {
    var gen = rsGen(n), res = new Array(n).fill(0), k, j;
    for (k = 0; k < data.length; k++) {
      var f = data[k] ^ res[0];
      res.shift(); res.push(0);
      for (j = 0; j < n; j++) res[j] ^= mul(gen[j + 1], f);
    }
    return res;
  }
  function dataCap(v) { return EC[v][1].reduce(function (s, b) { return s + b[0] * b[1]; }, 0); }

  function matrix(text) {
    var bytes = Array.from(new TextEncoder().encode(String(text))), v, n = bytes.length;
    for (v = 1; v <= 10; v++) if (n <= Math.floor((dataCap(v) * 8 - 4 - (v < 10 ? 8 : 16)) / 8)) break;
    if (v > 10) throw new Error('QR: text too long');
    var size = 17 + 4 * v, dc = dataCap(v), bits = [];
    function put(val, len) { for (var b = len - 1; b >= 0; b--) bits.push((val >>> b) & 1); }
    put(4, 4); put(n, v < 10 ? 8 : 16); bytes.forEach(function (b) { put(b, 8); });
    for (i = 0; i < 4 && bits.length < dc * 8; i++) bits.push(0);
    while (bits.length % 8) bits.push(0);
    for (i = 0; bits.length < dc * 8; i++) put(i % 2 ? 0x11 : 0xEC, 8);
    var cw = []; for (i = 0; i < bits.length; i += 8) { var c = 0; for (var k = 0; k < 8; k++) c = c << 1 | bits[i + k]; cw.push(c); }
    // split into blocks, add error correction, interleave
    var ecn = EC[v][0], blocks = [], pos = 0;
    EC[v][1].forEach(function (g2) { for (var b = 0; b < g2[0]; b++) { var d = cw.slice(pos, pos + g2[1]); pos += g2[1]; blocks.push({ d: d, e: rsRem(d, ecn) }); } });
    var out = [], maxd = Math.max.apply(null, blocks.map(function (b) { return b.d.length; }));
    for (i = 0; i < maxd; i++) blocks.forEach(function (b) { if (i < b.d.length) out.push(b.d[i]); });
    for (i = 0; i < ecn; i++) blocks.forEach(function (b) { out.push(b.e[i]); });

    var M = [], F = [], y, xx;
    for (y = 0; y < size; y++) { M.push(new Array(size).fill(false)); F.push(new Array(size).fill(false)); }
    function setF(cx, cy, dark) { M[cy][cx] = !!dark; F[cy][cx] = true; }
    for (i = 0; i < size; i++) { setF(6, i, i % 2 === 0); setF(i, 6, i % 2 === 0); }
    function finder(cx, cy) {
      for (var dy = -4; dy <= 4; dy++) for (var dx = -4; dx <= 4; dx++) {
        var d = Math.max(Math.abs(dx), Math.abs(dy)), ax = cx + dx, ay = cy + dy;
        if (ax >= 0 && ax < size && ay >= 0 && ay < size) setF(ax, ay, d !== 2 && d !== 4);
      }
    }
    finder(3, 3); finder(size - 4, 3); finder(3, size - 4);
    var ap = ALIGN[v], last = ap.length - 1;
    ap.forEach(function (px, a) { ap.forEach(function (py, b) {
      if ((a === 0 && b === 0) || (a === 0 && b === last) || (a === last && b === 0)) return;
      for (var dy = -2; dy <= 2; dy++) for (var dx = -2; dx <= 2; dx++) setF(px + dx, py + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }); });
    function fmt(mask) {
      var data = 0 << 3 | mask, rem = data, k2; // ECC level M = 00
      for (k2 = 0; k2 < 10; k2++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
      var b = (data << 10 | rem) ^ 0x5412, bit = function (n2) { return ((b >>> n2) & 1) !== 0; };
      for (k2 = 0; k2 <= 5; k2++) setF(8, k2, bit(k2));
      setF(8, 7, bit(6)); setF(8, 8, bit(7)); setF(7, 8, bit(8));
      for (k2 = 9; k2 < 15; k2++) setF(14 - k2, 8, bit(k2));
      for (k2 = 0; k2 < 8; k2++) setF(size - 1 - k2, 8, bit(k2));
      for (k2 = 8; k2 < 15; k2++) setF(8, size - 15 + k2, bit(k2));
      setF(8, size - 8, true);
    }
    fmt(0);
    if (v >= 7) {
      var rem2 = v, k3; for (k3 = 0; k3 < 12; k3++) rem2 = (rem2 << 1) ^ ((rem2 >>> 11) * 0x1F25);
      var vb = v << 12 | rem2;
      for (k3 = 0; k3 < 18; k3++) { var col = ((vb >>> k3) & 1) !== 0, a2 = size - 11 + k3 % 3, b2 = Math.floor(k3 / 3); setF(a2, b2, col); setF(b2, a2, col); }
    }
    // place data
    var bi = 0, right, vert, j;
    for (right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (vert = 0; vert < size; vert++) for (j = 0; j < 2; j++) {
        xx = right - j; var up = ((right + 1) & 2) === 0; y = up ? size - 1 - vert : vert;
        if (!F[y][xx] && bi < out.length * 8) { M[y][xx] = ((out[bi >>> 3] >>> (7 - (bi & 7))) & 1) !== 0; bi++; }
      }
    }
    function applyMask(mask) {
      for (y = 0; y < size; y++) for (xx = 0; xx < size; xx++) {
        var inv;
        switch (mask) {
          case 0: inv = (xx + y) % 2 === 0; break;
          case 1: inv = y % 2 === 0; break;
          case 2: inv = xx % 3 === 0; break;
          case 3: inv = (xx + y) % 3 === 0; break;
          case 4: inv = (Math.floor(xx / 3) + Math.floor(y / 2)) % 2 === 0; break;
          case 5: inv = xx * y % 2 + xx * y % 3 === 0; break;
          case 6: inv = (xx * y % 2 + xx * y % 3) % 2 === 0; break;
          default: inv = ((xx + y) % 2 + xx * y % 3) % 2 === 0;
        }
        if (!F[y][xx] && inv) M[y][xx] = !M[y][xx];
      }
    }
    function penalty() {
      var p = 0, r, c, run, dark = 0, pat = [1, 0, 1, 1, 1, 0, 1], line, k4;
      function runs(get) {
        var pp = 0, a, b2, cnt;
        for (a = 0; a < size; a++) {
          cnt = 1;
          for (b2 = 1; b2 < size; b2++) {
            if (get(a, b2) === get(a, b2 - 1)) cnt++; else { if (cnt >= 5) pp += 3 + cnt - 5; cnt = 1; }
          }
          if (cnt >= 5) pp += 3 + cnt - 5;
          line = []; for (b2 = 0; b2 < size; b2++) line.push(get(a, b2) ? 1 : 0);
          for (b2 = 0; b2 + 7 <= size; b2++) {
            var mt = true, mr = true;
            for (k4 = 0; k4 < 7; k4++) { if (line[b2 + k4] !== pat[k4]) mt = false; if (line[b2 + k4] !== pat[6 - k4]) mr = false; }
            if (!mt && !mr) continue;
            var before = b2 >= 4 && line.slice(b2 - 4, b2).every(function (z) { return z === 0; });
            var after = b2 + 11 <= size && line.slice(b2 + 7, b2 + 11).every(function (z) { return z === 0; });
            if (before || after) pp += 40;
          }
        }
        return pp;
      }
      p += runs(function (a, b2) { return M[a][b2]; });
      p += runs(function (a, b2) { return M[b2][a]; });
      for (r = 0; r < size - 1; r++) for (c = 0; c < size - 1; c++) if (M[r][c] === M[r][c + 1] && M[r][c] === M[r + 1][c] && M[r][c] === M[r + 1][c + 1]) p += 3;
      for (r = 0; r < size; r++) for (c = 0; c < size; c++) if (M[r][c]) dark++;
      var total = size * size; p += (Math.ceil(Math.abs(dark * 20 - total * 10) / total) - 1) * 10;
      return p;
    }
    var best = 0, bestP = Infinity, m;
    for (m = 0; m < 8; m++) {
      applyMask(m); fmt(m); var pp2 = penalty();
      if (pp2 < bestP) { bestP = pp2; best = m; }
      applyMask(m); // undo (xor is its own inverse)
    }
    applyMask(best); fmt(best);
    return { size: size, version: v, get: function (cx, cy) { return M[cy][cx]; } };
  }

  // SVG string with a 4-module quiet zone. Colours default to black on white (best for scanning).
  function svg(text, o) {
    o = o || {};
    var q = matrix(text), n = q.size, z = 4, d = '', r, c, s;
    for (r = 0; r < n; r++) {
      c = 0;
      while (c < n) {
        if (q.get(c, r)) { s = c; while (c < n && q.get(c, r)) c++; d += 'M' + (s + z) + ' ' + (r + z) + 'h' + (c - s) + 'v1h-' + (c - s) + 'z'; } else c++;
      }
    }
    var t = n + 2 * z;
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + t + ' ' + t + '" shape-rendering="crispEdges" role="img" aria-label="' + (o.label || 'QR code') + '">' +
      '<rect width="' + t + '" height="' + t + '" fill="' + (o.bg || '#fff') + '"/><path d="' + d + '" fill="' + (o.fg || '#000') + '"/></svg>';
  }
  g.QR = { matrix: matrix, svg: svg };
})(typeof window !== 'undefined' ? window : globalThis);
