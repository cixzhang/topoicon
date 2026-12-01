/* Point-preserving deltas (GR1 tier 2): a drawn master stored as residuals
 * against a predicted path (the anchor after its morphs, e.g. the weight
 * modulation). Decoding gives the drawn master exactly: the same commands,
 * letters and values.
 *
 *   TopoPointDelta.encode(masterPaths, predictedPaths) -> Uint8Array | null
 *   TopoPointDelta.decode(bytes, predictedPaths)      -> [{rule, d}]
 *
 * paths are [{rule, d}] in paint order. encode() returns null when the
 * master cannot be stored exactly this way (an exponent, more than 3
 * decimals); the caller ships the drawn path instead.
 *
 * Correspondence is geometric, not by command letter: every on-curve point
 * of the master is matched to the nearest on-curve point of the prediction
 * in order (dynamic programming, gaps allowed), so a master that spells a
 * corner as an arc where the prediction has a cubic, or adds a point, still
 * predicts well. Each number is predicted from the matched geometry and
 * stored as an integer residual on the master's own decimal grid.
 *
 * Stream, per variant (integers are LEB128 varints, signed = zigzag):
 *   pathCount
 *   per path:
 *     head = candidate x 2 + copy, where candidate is 0 (no prediction) or
 *       1 + an index into the candidates (the predicted paths, then any
 *       extra candidates such as the unmodulated anchor paths); copy = 1
 *       means the path equals that candidate and nothing else follows,
 *     rule (0 nonzero, 1 evenodd), decimals (0..3: the master's grid),
 *     letter edit script against the predicted path's letters:
 *       opCount, then per op: 0 n = copy n letters, 1 n letters = insert,
 *       2 n = skip n predicted letters,
 *     per segment except Z: header = match | mask << 2, where match is
 *       0 (next predicted point), 1 (no match) or 2 (jump: a signed skip
 *       follows) and mask has one bit per number whose residual is not 0;
 *       then those residuals (signed, on the master's grid; arc flags 0/1).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./modulate.js'));
  else root.TopoPointDelta = factory(root.TopoModulate);
}(typeof self !== 'undefined' ? self : this, function (M) {
  'use strict';

  var COMMANDS = 'MmLlHhVvCcSsQqTtAaZz';
  var ARITY = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0 };
  var GAP_U = 0.75;   // matching: cost of leaving a point unmatched (SVG units)

  // ------------------------------------------------------------ varints
  function Writer() { this.b = []; }
  Writer.prototype.u = function (n) {
    if (n < 0 || !Number.isSafeInteger(n)) throw new Error('uvarint out of range: ' + n);
    while (n >= 128) { this.b.push((n % 128) | 128); n = Math.floor(n / 128); }
    this.b.push(n);
  };
  Writer.prototype.s = function (n) { this.u(n >= 0 ? 2 * n : -2 * n - 1); };
  function Reader(bytes) { this.b = bytes; this.i = 0; }
  Reader.prototype.u = function () {
    var n = 0, mul = 1, x;
    do { x = this.b[this.i++]; n += (x & 127) * mul; mul *= 128; } while (x & 128);
    return n;
  };
  Reader.prototype.s = function () { var z = this.u(); return z % 2 ? -(z + 1) / 2 : z / 2; };

  // ------------------------------------------------- exact master parse
  // Numbers as integers in 1/1000 u; returns null when that is not exact.
  function exactTokens(d) {
    var out = [], i = 0, n = d.length, cmd = null, maxDec = 0;
    var re = /^[+-]?(\d*)(?:\.(\d*))?/;
    while (i < n) {
      var ch = d[i];
      if (ch === ' ' || ch === ',' || ch === '\n' || ch === '\t' || ch === '\r') { i++; continue; }
      if (COMMANDS.indexOf(ch) >= 0) { cmd = ch; out.push([ch, []]); i++; continue; }
      if (cmd === null) return null;
      var nums = out[out.length - 1][1];
      if ((cmd === 'A' || cmd === 'a') && (nums.length % 7 === 3 || nums.length % 7 === 4) && (ch === '0' || ch === '1')) {
        nums.push(ch === '1' ? 1000 : 0); i++; continue;
      }
      var m = re.exec(d.slice(i));
      if (!m || (!m[1] && !m[2])) return null;
      if (d[i + m[0].length] === 'e' || d[i + m[0].length] === 'E') return null;
      var frac = (m[2] || '').replace(/0+$/, '');
      if (frac.length > 3) return null;
      maxDec = Math.max(maxDec, frac.length);
      var v = parseInt((m[1] || '0') + (frac + '000').slice(0, 3), 10);
      nums.push(m[0][0] === '-' ? -v : v);
      i += m[0].length;
    }
    return { tokens: out, decimals: maxDec };
  }

  // tokens -> segments {letter, U, abs: absolute ints per number}
  function segmentsOf(tokens) {
    var segs = [], cx = 0, cy = 0, sx = 0, sy = 0;
    for (var t = 0; t < tokens.length; t++) {
      var cmd = tokens[t][0], nums = tokens[t][1], up = cmd.toUpperCase();
      if (up === 'Z') { segs.push({ letter: cmd, U: 'Z', abs: [] }); cx = sx; cy = sy; continue; }
      var a = ARITY[up];
      if (nums.length % a) return null;
      for (var j = 0; j < nums.length; j += a) {
        var letter = cmd;
        if (up === 'M' && j > 0) letter = cmd === 'm' ? 'l' : 'L';
        var U = letter.toUpperCase(), rel = letter !== U, v = nums.slice(j, j + a), abs;
        if (U === 'H') abs = [v[0] + (rel ? cx : 0)];
        else if (U === 'V') abs = [v[0] + (rel ? cy : 0)];
        else if (U === 'A') abs = [v[0], v[1], v[2], v[3], v[4], v[5] + (rel ? cx : 0), v[6] + (rel ? cy : 0)];
        else abs = v.map(function (x, k) { return x + (rel ? (k % 2 ? cy : cx) : 0); });
        segs.push({ letter: letter, U: U, abs: abs });
        if (U === 'H') cx = abs[0];
        else if (U === 'V') cy = abs[0];
        else { cx = abs[abs.length - 2]; cy = abs[abs.length - 1]; }
        if (U === 'M') { sx = cx; sy = cy; }
      }
    }
    return segs;
  }

  // segments -> path text with the master's spelling
  function fmt(v) {
    var neg = v < 0, a = Math.abs(v), w = Math.floor(a / 1000), f = String(a % 1000);
    f = ('000' + f).slice(-3).replace(/0+$/, '');
    var s = f ? (w ? String(w) : '') + '.' + f : String(w);
    if (s === '') s = '0';
    return (neg && a ? '-' : '') + s;
  }
  // Canonical spelling: a letter is left out when it repeats the previous
  // segment's letter (an L after M and an l after m too), the way SVG
  // optimisers write path data. encode() checks that the master is spelled
  // this way, so decoding gives the same command tokens and values.
  function pathText(segs) {
    var out = '', cx = 0, cy = 0, sx = 0, sy = 0, prev = null;
    segs.forEach(function (s) {
      var rel = s.letter !== s.U, v;
      if (s.U === 'Z') { out += s.letter; cx = sx; cy = sy; prev = s.letter; return; }
      if (s.U === 'H') v = [s.abs[0] - (rel ? cx : 0)];
      else if (s.U === 'V') v = [s.abs[0] - (rel ? cy : 0)];
      else if (s.U === 'A') v = [s.abs[0], s.abs[1], s.abs[2], s.abs[3], s.abs[4], s.abs[5] - (rel ? cx : 0), s.abs[6] - (rel ? cy : 0)];
      else v = s.abs.map(function (x, k) { return x - (rel ? (k % 2 ? cy : cx) : 0); });
      var body = v.map(function (x, k) { return s.U === 'A' && (k === 3 || k === 4) ? (x ? '1' : '0') : fmt(x); }).join(' ');
      var implicit = prev !== null && prev !== 'Z' && prev !== 'z' &&
        (s.letter === prev ? s.U !== 'M' : (prev === 'M' && s.letter === 'L') || (prev === 'm' && s.letter === 'l'));
      out += (implicit ? ' ' : s.letter) + body;
      prev = s.letter;
      if (s.U === 'H') cx = s.abs[0];
      else if (s.U === 'V') cy = s.abs[0];
      else { cx = s.abs[s.abs.length - 2]; cy = s.abs[s.abs.length - 1]; }
      if (s.U === 'M') { sx = cx; sy = cy; }
    });
    return out;
  }

  function sameTokens(a, b) {
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i][0] !== b[i][0] || a[i][1].length !== b[i][1].length) return false;
      for (var j = 0; j < a[i][1].length; j++) if (a[i][1][j] !== b[i][1][j]) return false;
    }
    return true;
  }

  // ------------------------------------------------------ prediction
  // On-curve points of the predicted path and the segment that ends at each.
  function predictedVertices(d) {
    var segs = M.parse(d), out = [];
    segs.forEach(function (s) {
      if (s.kind === 'Z') return;
      out.push({ pt: s.end, seg: s, contour: s.kind === 'M' });
    });
    return out;
  }

  function masterVertexPoints(segs) {
    var pts = [], cx = 0, cy = 0;
    segs.forEach(function (s) {
      if (s.U === 'Z') return;
      if (s.U === 'H') cx = s.abs[0];
      else if (s.U === 'V') cy = s.abs[0];
      else { cx = s.abs[s.abs.length - 2]; cy = s.abs[s.abs.length - 1]; }
      pts.push([cx / 1000, cy / 1000]);
    });
    return pts;
  }

  // Monotone matching of master points a[] to predicted points b[].
  function match(a, b) {
    var n = a.length, m = b.length, INF = 1e18;
    var cost = new Float64Array((n + 1) * (m + 1)), from = new Int8Array((n + 1) * (m + 1));
    var W = m + 1;
    for (var i = 0; i <= n; i++) for (var j = 0; j <= m; j++) {
      if (!i && !j) continue;
      var best = INF, f = 0;
      if (i && j) { var c = cost[(i - 1) * W + j - 1] + Math.hypot(a[i - 1][0] - b[j - 1][0], a[i - 1][1] - b[j - 1][1]); if (c < best) { best = c; f = 1; } }
      if (i) { var c2 = cost[(i - 1) * W + j] + GAP_U; if (c2 < best) { best = c2; f = 2; } }
      if (j) { var c3 = cost[i * W + j - 1] + GAP_U; if (c3 < best) { best = c3; f = 3; } }
      cost[i * W + j] = best; from[i * W + j] = f;
    }
    var out = new Array(n).fill(-1);
    for (var x = n, y = m; x || y;) {
      var g = from[x * W + y];
      if (g === 1) { out[x - 1] = y - 1; x--; y--; } else if (g === 2) x--; else y--;
    }
    return out;
  }

  function rnd(x, grid) { return Math.floor(x * 1000 / grid + 0.5) * grid; }

  // Predicted absolute numbers (1/1000 u, on the grid) for one master segment.
  // prevPt: the actual previous point (ints); mv: matched predicted vertex
  // (or null); pv: the predicted vertex matched to the previous master point.
  function predictNumbers(U, prevPt, mv, pvIdx, mvIdx, verts, grid) {
    var end = mv ? [rnd(mv.pt[0], grid), rnd(mv.pt[1], grid)] : prevPt.slice();
    var single = mv && pvIdx >= 0 && mvIdx === pvIdx + 1 ? mv.seg : null;
    var p0 = [prevPt[0] / 1000, prevPt[1] / 1000], p3 = [end[0] / 1000, end[1] / 1000];
    function lerp(t) { return [p0[0] + (p3[0] - p0[0]) * t, p0[1] + (p3[1] - p0[1]) * t]; }
    function cubicCtrls() {
      if (single && single.kind === 'C') return [single.c1, single.c2];
      if (single && single.kind === 'Q') {
        var q = single.c1, a = single.p0, b = single.end;
        return [[a[0] + 2 / 3 * (q[0] - a[0]), a[1] + 2 / 3 * (q[1] - a[1])], [b[0] + 2 / 3 * (q[0] - b[0]), b[1] + 2 / 3 * (q[1] - b[1])]];
      }
      if (single && single.kind === 'A') {
        var mid = M.pointAt ? null : null;   // arc -> cubic via tangents
        var t0 = M.startTangent(single), t1 = M.endTangent(single);
        if (t0 && t1) {
          var turn = Math.atan2(t0[0] * t1[1] - t0[1] * t1[0], t0[0] * t1[0] + t0[1] * t1[1]);
          var chord = Math.hypot(single.end[0] - single.p0[0], single.end[1] - single.p0[1]);
          var r = Math.abs(turn) > 1e-6 ? chord / (2 * Math.sin(Math.abs(turn) / 2)) : 0;
          var h = 4 / 3 * Math.tan(Math.abs(turn) / 4) * r;
          return [[single.p0[0] + t0[0] * h, single.p0[1] + t0[1] * h], [single.end[0] - t1[0] * h, single.end[1] - t1[1] * h]];
        }
      }
      return [lerp(1 / 3), lerp(2 / 3)];
    }
    function g(pt) { return [rnd(pt[0], grid), rnd(pt[1], grid)]; }
    if (U === 'M' || U === 'L' || U === 'T') return end;
    if (U === 'H') return [end[0]];
    if (U === 'V') return [end[1]];
    if (U === 'C') { var c = cubicCtrls(); return g(c[0]).concat(g(c[1]), end); }
    if (U === 'S') { var c2 = cubicCtrls(); return g(c2[1]).concat(end); }
    if (U === 'Q') {
      var q = single && single.kind === 'Q' ? single.c1 : lerp(0.5);
      return g(q).concat(end);
    }
    if (U === 'A') {
      if (single && single.kind === 'A') {
        return [rnd(single.arc.rx, grid), rnd(single.arc.ry, grid), rnd(single.arc.rot, grid),
                single.arc.large * 1000, single.arc.sweep * 1000].concat(end);
      }
      var rx = 0, sweep = 0, large = 0;
      if (single) {
        var a0 = M.startTangent(single), a1 = M.endTangent(single);
        if (a0 && a1) {
          var tr = Math.atan2(a0[0] * a1[1] - a0[1] * a1[0], a0[0] * a1[0] + a0[1] * a1[1]);
          var ch = Math.hypot(p3[0] - p0[0], p3[1] - p0[1]);
          rx = Math.abs(tr) > 1e-6 ? ch / (2 * Math.sin(Math.abs(tr) / 2)) : 0;
          sweep = tr > 0 ? 1 : 0; large = Math.abs(tr) > Math.PI ? 1 : 0;
        }
      }
      var r0 = rnd(rx, grid);
      return [r0, r0, 0, large * 1000, sweep * 1000].concat(end);
    }
    return [];
  }

  function endPoint(U, abs, prev) {
    if (U === 'H') return [abs[0], prev[1]];
    if (U === 'V') return [prev[0], abs[0]];
    return [abs[abs.length - 2], abs[abs.length - 1]];
  }

  // Letter edit script: the master's letters as copies of the predicted
  // path's letters plus insertions (LCS alignment).
  function letterOps(a, b) {   // a: master letters, b: predicted letters
    var n = a.length, m = b.length, W = m + 1, L = new Int32Array((n + 1) * W);
    for (var i = n - 1; i >= 0; i--) for (var j = m - 1; j >= 0; j--) {
      L[i * W + j] = a[i] === b[j] ? L[(i + 1) * W + j + 1] + 1 : Math.max(L[(i + 1) * W + j], L[i * W + j + 1]);
    }
    var ops = [], x = 0, y = 0;
    function push(type, v) {
      var top = ops[ops.length - 1];
      if (top && top[0] === type) { if (type === 1) top[1].push(v); else top[1]++; }
      else ops.push([type, type === 1 ? [v] : 1]);
    }
    while (x < n) {
      if (y < m && a[x] === b[y]) { push(0, 0); x++; y++; }
      else if (y < m && L[x * W + y + 1] >= L[(x + 1) * W + y]) { push(2, 0); y++; }
      else { push(1, a[x]); x++; }
    }
    return ops;   // [0, n] copy, [1, letters] insert, [2, n] skip predicted
  }

  function predictedLetters(d) {
    return M.parse(d).map(function (s) { return s.letter; });
  }

  // ------------------------------------------------------------ encode
  // Residual drift: neighbouring points of a drawn master usually differ
  // from the prediction in the same direction. The endpoint is coded first
  // with the previous endpoint's residual added to its prediction; then a
  // control point next to the start uses the start's residual and one next
  // to the end uses the end's residual.
  var ORDER = { M: [0, 1], L: [0, 1], T: [0, 1], H: [0], V: [0], C: [4, 5, 0, 1, 2, 3],
                S: [2, 3, 0, 1], Q: [2, 3, 0, 1], A: [5, 6, 0, 1, 2, 3, 4] };
  function driftFor(U, q, d0, d1) {
    if (U === 'H') return d0[0];
    if (U === 'V') return d0[1];
    if (U === 'A') return q === 5 ? d0[0] : q === 6 ? d0[1] : 0;
    var endAt = { M: 0, L: 0, T: 0, C: 4, S: 2, Q: 2 }[U];
    if (q >= endAt) return d0[q % 2];                         // the endpoint
    if (U === 'C' && q < 2) return d0[q % 2];                 // control at the start
    if (U === 'Q') return Math.round((d0[q % 2] + d1[q % 2]) / 2);
    return d1[q % 2];                                         // control at the end
  }
  function endDrift(U, abs, raw, d0) {
    if (U === 'H') return [abs[0] - raw[0], d0[1]];
    if (U === 'V') return [d0[0], abs[0] - raw[0]];
    var n = abs.length;
    return [abs[n - 2] - raw[n - 2], abs[n - 1] - raw[n - 1]];
  }

  // One master path against one predicted path (d text, or '' for none).
  function encodePath(w, mp, pd, tol) {
    var step = 2 * (tol || 0) + 1;
    var ex = exactTokens(mp.d);
    if (!ex) return null;
    var segs = segmentsOf(ex.tokens);
    if (!segs) return null;
    var canon = exactTokens(pathText(segs));
    if (!canon || !sameTokens(canon.tokens, ex.tokens)) return null;   // spelling the decoder cannot rebuild
    var grid = Math.pow(10, 3 - ex.decimals);
    var pred = pd ? predictedVertices(pd) : [];
    var mt = match(masterVertexPoints(segs), pred.map(function (v) { return v.pt; }));
    w.u(mp.rule === 'evenodd' ? 1 : 0);
    w.u(ex.decimals);
    w.u(step - 1 >> 1);
    var ops = letterOps(segs.map(function (s) { return s.letter; }), pd ? predictedLetters(pd) : []);
    w.u(ops.length);
    ops.forEach(function (op) {
      w.u(op[0]);
      if (op[0] === 1) { w.u(op[1].length); op[1].forEach(function (l) { w.u(COMMANDS.indexOf(l)); }); }
      else w.u(op[1]);
    });
    var prev = [0, 0], start = [0, 0], k = 0, last = -1, prevMatch = -1, drift = [0, 0];
    for (var i = 0; i < segs.length; i++) {
      var s = segs[i];
      if (s.U === 'Z') { prev = start.slice(); continue; }
      var j = mt[k], code = j < 0 ? 1 : (j === last + 1 ? 0 : 2);
      var raw = predictNumbers(s.U, prev, j >= 0 ? pred[j] : null, prevMatch, j, pred, grid);
      var d0 = j >= 0 ? drift : [0, 0], d1 = [0, 0];
      var res = [], mask = 0, order = ORDER[s.U], dec = raw.slice();
      for (var oi = 0; oi < order.length; oi++) {
        var q = order[oi], isFlag = s.U === 'A' && (q === 3 || q === 4);
        if (oi === (s.U === 'A' ? 2 : 2) && j >= 0 && s.U !== 'H' && s.U !== 'V') d1 = endDrift(s.U, dec, raw, d0);
        var base = raw[q] + (isFlag ? 0 : driftFor(s.U, q, d0, d1));
        var r = s.abs[q] - base;
        if (!isFlag && r % grid !== 0) return null;
        var v = isFlag ? r / 1000 : Math.round(r / grid / step);
        dec[q] = base + (isFlag ? v * 1000 : v * grid * step);
        if (v) { mask |= 1 << q; res.push(v); }
      }
      w.u(code | (mask << 2));
      if (code === 2) w.s(j - (last + 1));
      res.forEach(function (v) { w.s(v); });
      if (j >= 0) drift = endDrift(s.U, dec, raw, d0);
      s.dec = dec;
      prev = endPoint(s.U, dec, prev);
      if (s.U === 'M') start = prev.slice();
      if (j >= 0) last = j;
      prevMatch = j;
      k++;
    }
    return true;
  }

  function values(d) {
    var ex = exactTokens(d);
    return ex ? JSON.stringify(segmentsOf(ex.tokens).map(function (s) { return s.letter + s.abs.join(','); })) : null;
  }
  function sameValues(mp, cand) { var v = values(mp.d); return v !== null && mp.rule === cand.rule && v === values(cand.d); }
  function copyText(d) { return pathText(segmentsOf(exactTokens(d).tokens)); }

  // candidates: predicted paths the master may use, in a fixed order the
  // decoder rebuilds (by default the predicted paths, then the unmodulated
  // anchor paths, so a part that does not change with weight costs nothing).
  function encode(masterPaths, predictedPaths, extraCandidates, tolerance) {
    var cands = predictedPaths.concat(extraCandidates || []);
    var w = new Writer();
    w.u(masterPaths.length);
    for (var p = 0; p < masterPaths.length; p++) {
      var best = null, bestIdx = 0;
      for (var c = -1; c < cands.length; c++) {
        var t = new Writer();
        if (!encodePath(t, masterPaths[p], c < 0 ? '' : cands[c].d, tolerance)) return null;
        if (!best || t.b.length < best.length) { best = t.b; bestIdx = c + 1; }
      }
      var copy = bestIdx > 0 && sameValues(masterPaths[p], cands[bestIdx - 1]);
      w.u(bestIdx * 2 + (copy ? 1 : 0));
      if (!copy) for (var k = 0; k < best.length; k++) w.b.push(best[k]);
    }
    return Uint8Array.from(w.b);
  }

  // ------------------------------------------------------------ decode
  function decode(bytes, predictedPaths, extraCandidates) {
    var cands = predictedPaths.concat(extraCandidates || []);
    var r = new Reader(bytes), out = [];
    var n = r.u();
    for (var p = 0; p < n; p++) {
      var head = r.u(), ci = head >> 1;
      if (head & 1) { out.push({ rule: cands[ci - 1].rule, d: copyText(cands[ci - 1].d) }); continue; }
      var rule = r.u() ? 'evenodd' : 'nonzero';
      var decimals = r.u(), grid = Math.pow(10, 3 - decimals), step = 2 * r.u() + 1;
      var pd = ci ? cands[ci - 1].d : '';
      var pred = pd ? predictedVertices(pd) : [], plet = pd ? predictedLetters(pd) : [];
      var letters = [], y = 0, nops = r.u();
      for (var o = 0; o < nops; o++) {
        var type = r.u();
        if (type === 1) { var c = r.u(); for (var t0 = 0; t0 < c; t0++) letters.push(COMMANDS[r.u()]); }
        else { var cnt = r.u(); if (type === 0) for (var t1 = 0; t1 < cnt; t1++) letters.push(plet[y++]); else y += cnt; }
      }
      var segs = [], prev = [0, 0], start = [0, 0], last = -1, prevMatch = -1, drift = [0, 0];
      for (var t = 0; t < letters.length; t++) {
        var letter = letters[t], U = letter.toUpperCase();
        if (U === 'Z') { segs.push({ letter: letter, U: 'Z', abs: [] }); prev = start.slice(); continue; }
        var h = r.u(), code = h & 3, mask = h >> 2, j;
        if (code === 1) j = -1;
        else if (code === 0) j = last + 1;
        else j = last + 1 + r.s();
        var raw = predictNumbers(U, prev, j >= 0 ? pred[j] : null, prevMatch, j, pred, grid);
        var d0 = j >= 0 ? drift : [0, 0], abs = raw.slice(), order = ORDER[U], d1 = [0, 0];
        for (var oi = 0; oi < order.length; oi++) {
          var q = order[oi], isFlag = U === 'A' && (q === 3 || q === 4);
          if (oi === (U === 'A' ? 2 : (U === 'H' || U === 'V' ? 1 : 2)) && j >= 0) d1 = endDrift(U, abs, raw, d0);
          var res = mask & (1 << q) ? r.s() : 0;
          abs[q] = raw[q] + (isFlag ? res * 1000 : res * grid * step + driftFor(U, q, d0, d1));
        }
        if (j >= 0) drift = endDrift(U, abs, raw, d0);
        segs.push({ letter: letter, U: U, abs: abs });
        prev = endPoint(U, abs, prev);
        if (U === 'M') start = prev.slice();
        if (j >= 0) last = j;
        prevMatch = j;
      }
      out.push({ rule: rule, d: pathText(segs) });
    }
    return out;
  }

  // Bytes of the master stored in full by the exact codec (exact_path.py),
  // for the < 80% rule.
  function fullBytes(masterPaths) { return fullEncode(masterPaths).length; }
  function fullEncode(masterPaths) {
    var w = new Writer();
    masterPaths.forEach(function (mp) {
      var ex = exactTokens(mp.d);
      if (!ex) { w.u(0); for (var i = 0; i < mp.d.length + 1; i++) w.b.push(0); return; }
      w.u(ex.tokens.length + 1);
      ex.tokens.forEach(function (tk) {
        w.u(COMMANDS.indexOf(tk[0])); w.u(tk[1].length);
        tk[1].forEach(function (v) {
          // mantissa x 8 + decimals, as exact_path stores it
          var dec = 3, m = v;
          while (dec > 0 && m % 10 === 0) { m /= 10; dec--; }
          w.s(m * 8 + dec);
        });
      });
    });
    return Uint8Array.from(w.b);
  }

  return { encode: encode, decode: decode, fullBytes: fullBytes, fullEncode: fullEncode, exactTokens: exactTokens,
           segmentsOf: segmentsOf, pathText: pathText };
}));
