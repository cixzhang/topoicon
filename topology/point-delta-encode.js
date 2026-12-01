/* Point-delta encoder (GR1 tier 2): the build-time half of topology/point-delta.js.
 *
 *   TopoPointDeltaEncode.encode(masterPaths, predictedPaths, extraCandidates, toleranceU) -> Uint8Array | null
 *   TopoPointDeltaEncode.encodeReport(...same) -> {bytes, maxErrorU} | null
 *   TopoPointDeltaEncode.fullBytes(masterPaths) -> bytes of the master stored in full
 *
 * toleranceU (SVG units, default PARAMS.deltaTolerance): a residual smaller
 * than this is left out, so the decoded master is near-exact: every number
 * within toleranceU of the drawing (whole steps of the drawing's last
 * decimal; 0 = exact). Cindy chose near-exact on 12/01 (decision card
 * 938941522520076, option B).
 *
 * The stream format is described in point-delta.js. This module re-exports
 * its decode() and helpers, so packaging tools need only this file.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./point-delta.js'));
  else root.TopoPointDeltaEncode = factory(root.TopoPointDelta);
}(typeof self !== 'undefined' ? self : this, function (PD) {
  'use strict';

  var _ = PD._, COMMANDS = _.COMMANDS, ORDER = _.ORDER;
  var exactTokens = PD.exactTokens, segmentsOf = PD.segmentsOf, pathText = PD.pathText;
  var predictedVertices = _.predictedVertices, predictedLetters = _.predictedLetters;
  var predictNumbers = _.predictNumbers, endPoint = _.endPoint, driftFor = _.driftFor, endDrift = _.endDrift;
  var GAP_U = 0.75;   // matching: cost of leaving a point unmatched (SVG units)

  // Named, typed parameters (set level; a glyph or build may override).
  var PARAMS = {
    deltaTolerance: { type: 'number', default: 0.02, min: 0, max: 0.1,
      doc: 'Largest error a stored point delta may leave, in SVG units (0.02 = 1/50 px at 24 px). 0 = exact.' },
  };
  function toleranceOf(t) {
    var v = t === undefined || t === null ? PARAMS.deltaTolerance.default : t;
    if (typeof v !== 'number' || !isFinite(v)) throw new TypeError('deltaTolerance must be a finite number');
    return Math.min(PARAMS.deltaTolerance.max, Math.max(PARAMS.deltaTolerance.min, v));
  }
  function Writer() { this.b = []; }
  Writer.prototype.u = function (n) {
    if (n < 0 || !Number.isSafeInteger(n)) throw new Error('uvarint out of range: ' + n);
    while (n >= 128) { this.b.push((n % 128) | 128); n = Math.floor(n / 128); }
    this.b.push(n);
  };
  Writer.prototype.s = function (n) { this.u(n >= 0 ? 2 * n : -2 * n - 1); };
  function sameTokens(a, b) {
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i][0] !== b[i][0] || a[i][1].length !== b[i][1].length) return false;
      for (var j = 0; j < a[i][1].length; j++) if (a[i][1][j] !== b[i][1][j]) return false;
    }
    return true;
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

  // One master path against one predicted path (d text, or '' for none).
  function encodePath(w, mp, pd, toleranceU, err) {
    var ex = exactTokens(mp.d);
    if (!ex) return null;
    // whole steps of the drawing's own grid that fit inside the tolerance
    var tol = Math.floor((toleranceU || 0) * 1000 / Math.pow(10, 3 - ex.decimals) + 1e-9);
    var step = 2 * tol + 1;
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
        if (!isFlag && err) err.max = Math.max(err.max, Math.abs(s.abs[q] - dec[q]));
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
  // candidates: predicted paths the master may use, in a fixed order the
  // decoder rebuilds (by default the predicted paths, then the unmodulated
  // anchor paths, so a part that does not change with weight costs nothing).
  function encodeReport(masterPaths, predictedPaths, extraCandidates, toleranceU) {
    var tolU = toleranceOf(toleranceU);
    var cands = predictedPaths.concat(extraCandidates || []);
    var w = new Writer(), maxErr = 0;
    w.u(masterPaths.length);
    for (var p = 0; p < masterPaths.length; p++) {
      var best = null, bestIdx = 0, bestErr = 0;
      for (var c = -1; c < cands.length; c++) {
        var t = new Writer(), err = { max: 0 };
        if (!encodePath(t, masterPaths[p], c < 0 ? '' : cands[c].d, tolU, err)) return null;
        if (!best || t.b.length < best.length) { best = t.b; bestIdx = c + 1; bestErr = err.max; }
      }
      var copy = bestIdx > 0 && sameValues(masterPaths[p], cands[bestIdx - 1]);
      w.u(bestIdx * 2 + (copy ? 1 : 0));
      if (!copy) { for (var k = 0; k < best.length; k++) w.b.push(best[k]); maxErr = Math.max(maxErr, bestErr); }
    }
    return { bytes: Uint8Array.from(w.b), maxErrorU: maxErr / 1000, toleranceU: tolU };
  }

  function encode(masterPaths, predictedPaths, extraCandidates, toleranceU) {
    var r = encodeReport(masterPaths, predictedPaths, extraCandidates, toleranceU);
    return r ? r.bytes : null;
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


  return { PARAMS: PARAMS, encodeReport: encodeReport, encode: encode, decode: PD.decode, fullBytes: fullBytes, fullEncode: fullEncode, exactTokens: exactTokens,
           segmentsOf: segmentsOf, pathText: pathText };
}));
