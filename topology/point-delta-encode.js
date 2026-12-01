/* Point-delta encoder (GR1 tier 2): the build-time half of topology/point-delta.js.
 *
 *   TopoPointDeltaEncode.encode(masterPaths, predictedPaths, extraCandidates, toleranceU) -> Uint8Array | null
 *   TopoPointDeltaEncode.encodeReport(...same) -> {bytes, maxErrorU} | null
 *   TopoPointDeltaEncode.fullBytes(masterPaths) -> bytes of the master stored in full
 *
 * toleranceU (SVG units, default PARAMS.deltaTolerance): a residual smaller
 * than this is left out, so the decoded master is near-exact: its outline
 * stays within toleranceU of the drawing (every number moves by whole steps
 * of the drawing's last decimal, and a path whose outline would move further,
 * such as an arc near a half circle, is coded exactly; 0 = exact). Cindy chose near-exact on 12/01 (decision card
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
      doc: 'Largest distance a stored point delta may move the outline from the drawing, in SVG units (0.02 = 1/50 px at 24 px). 0 = exact.' },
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


  // Geometry of a segment at fixed parameters (1/1000 u), for the near-exact
  // check: points at the same t on the drawn and decoded segment. Their
  // distance bounds how far the decoded outline is from the drawing.
  var GEO_T = 16;
  function arcAt(x1, y1, a) {
    var rx = Math.abs(a[0]), ry = Math.abs(a[1]), phi = a[2] / 1000 * Math.PI / 180, fa = a[3] ? 1 : 0, fs = a[4] ? 1 : 0, x2 = a[5], y2 = a[6];
    if (!rx || !ry) return function (t) { return [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t]; };
    var c = Math.cos(phi), sn = Math.sin(phi), dx = (x1 - x2) / 2, dy = (y1 - y2) / 2;
    var xp = c * dx + sn * dy, yp = -sn * dx + c * dy, L = xp * xp / (rx * rx) + yp * yp / (ry * ry);
    if (L > 1) { rx *= Math.sqrt(L); ry *= Math.sqrt(L); }
    var num = Math.max(0, rx * rx * ry * ry - rx * rx * yp * yp - ry * ry * xp * xp);
    var den = rx * rx * yp * yp + ry * ry * xp * xp, k = den ? Math.sqrt(num / den) : 0;
    if (fa === fs) k = -k;
    var cxp = k * rx * yp / ry, cyp = -k * ry * xp / rx;
    var cx = c * cxp - sn * cyp + (x1 + x2) / 2, cy = sn * cxp + c * cyp + (y1 + y2) / 2;
    var ang = function (ux, uy, vx, vy) { return Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy); };
    var t1 = ang(1, 0, (xp - cxp) / rx, (yp - cyp) / ry), dt = ang((xp - cxp) / rx, (yp - cyp) / ry, (-xp - cxp) / rx, (-yp - cyp) / ry);
    if (!fs && dt > 0) dt -= 2 * Math.PI; else if (fs && dt < 0) dt += 2 * Math.PI;
    return function (t) { var th = t1 + dt * t, ex = rx * Math.cos(th), ey = ry * Math.sin(th); return [c * ex - sn * ey + cx, sn * ex + c * ey + cy]; };
  }
  function bez(P) { return function (t) { var u = 1 - t; return [u*u*u*P[0][0] + 3*u*u*t*P[1][0] + 3*u*t*t*P[2][0] + t*t*t*P[3][0], u*u*u*P[0][1] + 3*u*u*t*P[1][1] + 3*u*t*t*P[2][1] + t*t*t*P[3][1]]; }; }
  // state: {cur, start, c2, q}; returns the point function and advances state
  function segGeo(U, n, st) {
    var cur = st.cur, f, end, c2 = null, q = null;
    if (U === 'M') { end = [n[0], n[1]]; st.start = end; f = function () { return end; }; }
    else if (U === 'L' || U === 'H' || U === 'V' || U === 'Z') {
      end = U === 'L' ? [n[0], n[1]] : U === 'H' ? [n[0], cur[1]] : U === 'V' ? [cur[0], n[0]] : st.start;
      f = function (t) { return [cur[0] + (end[0] - cur[0]) * t, cur[1] + (end[1] - cur[1]) * t]; };
    } else if (U === 'C' || U === 'S') {
      var p1 = U === 'C' ? [n[0], n[1]] : (st.c2 ? [2 * cur[0] - st.c2[0], 2 * cur[1] - st.c2[1]] : cur);
      c2 = U === 'C' ? [n[2], n[3]] : [n[0], n[1]]; end = U === 'C' ? [n[4], n[5]] : [n[2], n[3]];
      f = bez([cur, p1, c2, end]);
    } else if (U === 'Q' || U === 'T') {
      q = U === 'Q' ? [n[0], n[1]] : (st.q ? [2 * cur[0] - st.q[0], 2 * cur[1] - st.q[1]] : cur); end = U === 'Q' ? [n[2], n[3]] : [n[0], n[1]];
      f = bez([cur, [cur[0] + 2 / 3 * (q[0] - cur[0]), cur[1] + 2 / 3 * (q[1] - cur[1])], [end[0] + 2 / 3 * (q[0] - end[0]), end[1] + 2 / 3 * (q[1] - end[1])], end]);
    } else { end = [n[5], n[6]]; f = arcAt(cur[0], cur[1], n); }
    st.cur = end; st.c2 = c2; st.q = q;
    return f;
  }
  // Largest distance (1/1000 u) between the drawn and decoded outline of a path.
  function geoError(segs) {
    var a = { cur: [0, 0], start: [0, 0] }, b = { cur: [0, 0], start: [0, 0] }, worst = 0;
    for (var i = 0; i < segs.length; i++) {
      var s = segs[i], fa = segGeo(s.U, s.abs, a), fb = segGeo(s.U, s.dec || s.abs, b);
      for (var k = 0; k <= GEO_T; k++) {
        var pa = fa(k / GEO_T), pb = fb(k / GEO_T);
        worst = Math.max(worst, Math.hypot(pa[0] - pb[0], pa[1] - pb[1]));
      }
    }
    return worst;
  }

  // One master path against one predicted path (d text, or '' for none).
  // Whole steps of the drawing's own grid that fit inside the tolerance.
  function stepsFor(mp, toleranceU) {
    var ex = exactTokens(mp.d);
    return ex ? Math.floor((toleranceU || 0) * 1000 / Math.pow(10, 3 - ex.decimals) + 1e-9) : 0;
  }
  // steps: residuals are coded in units of (2 * steps + 1) grid steps
  function encodePath(w, mp, pd, toleranceU, err, steps) {
    var ex = exactTokens(mp.d);
    if (!ex) return null;
    var tol = steps === undefined ? stepsFor(mp, toleranceU) : steps;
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
    if (tol) {
      // near-exact means the OUTLINE stays within the tolerance, not only each
      // number: an arc moves its centre further than its radius or ends move
      // (far further close to a half circle). Such a path is coded again with
      // smaller steps, down to exact.
      var geo = geoError(segs);
      if (geo > (toleranceU || 0) * 1000 + 1e-6) return 'outline';
      if (err) err.max = Math.max(err.max, geo);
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
        var pdText = c < 0 ? '' : cands[c].d, steps = stepsFor(masterPaths[p], tolU);
        var ok = encodePath(t, masterPaths[p], pdText, tolU, err, steps);
        while (ok === 'outline' && steps > 0) {
          steps--; t = new Writer(); err = { max: 0 };
          ok = encodePath(t, masterPaths[p], pdText, tolU, err, steps);
        }
        if (!ok || ok === 'outline') return null;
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
