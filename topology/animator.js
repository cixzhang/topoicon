/* TopoIcon animator — structure morphing for the topological icon format.
 *
 * Switching icons runs the animator between structures. Output is
 * interpolated MASTER data; render each frame with SVGIcon (renderer.js):
 *
 *   const frame = morphFrame(masterA, masterB, t);   // t in [0, 1]
 *   SVGIcon({ variant: 'outline', icon: { variants: { outline: frame } } })
 *
 * Same signature (same surface count + holes per surface): match surfaces
 * by mixed-cost greedy assignment (position + area + holes — see
 * matchSurfaces), match holes by centroid, then per loop port
 * align_loop_pair from
 * topology/build_demo_data.py — winding match, top-center start, shared
 * node count chosen from curvature (smallest n in [16..256] whose
 * corner-preserving resample is within 0.05u on BOTH loops), cyclic
 * best-shift minimizing total squared node distance — and interpolate
 * node positions linearly.
 *
 * Different signatures: KEYFRAMED discrete events, never a broken
 * interpolation. Extra holes in A die (scale toward centroid to zero
 * over t in [0, 0.3], then dropped); extra holes in B are born (scale
 * from centroid over t in [0.7, 1]); extra surfaces in A disappear
 * (scale from centroid + fade over [0, 0.3]); extra surfaces in B
 * appear (scale + fade over [0.7, 1]). Matched loops interpolate over
 * the full [0, 1]. Variant switching (outline <-> filled) uses the same
 * event keyframes, since masters have different structures.
 *
 * TEARS — honest limitation: a tear (a slit growing until it connects
 * two boundaries, O -> C or one surface splitting into two) is a boolean
 * operation, not a node transform. This dependency-free animator has no
 * boolean engine, so it CANNOT compute a tear: a ring morphing to a C
 * reads as a hole collapse + outer morph, which is the keyframed event
 * treatment, not a slit. If a caller knows a transition is a tear, the
 * supported rendering is a discrete switch at a keyframe — see
 * switchFrame / the demo's crossfade, which stacks two rendered SVGs
 * and fades between them over a short window around the keyframe. A
 * computed slit needs either a boolean engine at playback time or
 * precomputed frames (TOPOLOGY.md §10 does the latter).
 *
 * Also ported honestly from TOPOLOGY.md §10: linear node interpolation
 * cannot rotate rigidly (x <-> plus arms bend mid-morph), and alignment
 * is a search, not a given — the naive control (raw starts, no shift)
 * spins catastrophically, so the alignment step is part of the morph,
 * not optional.
 *
 * morphFrame(masterA, masterB, t) caches the alignment plan per (A, B)
 * pair (WeakMap), so per-frame calls during an animation are cheap.
 * Frames carry critical: null — weight/size transforms do not apply to
 * morph frames (the renderer renders the frame master as-is).
 *
 * Dependency-free: no imports. Browser global TopoAnimator (+ morphFrame
 * / animateSwitch), Node module.exports.
 */
(function (global) {
  'use strict';

  var N_CANDIDATES = [16, 24, 32, 48, 64, 96, 128, 192, 256];
  var ERR_TOL = 0.05;        // max resample error, SVG units
  var CORNER_DEG = 30;       // corner threshold for corner-preserving resample
  var EVENT_WINDOW = 0.3;    // death/disappear in [0, .3], birth/appear in [.7, 1]

  // ------------------------------------------------------------------
  // Geometry helpers (ported from src/topology.py + build_demo_data.py)
  // ------------------------------------------------------------------

  function signedArea(poly) {
    var a = 0;
    for (var i = 0; i < poly.length; i++) {
      var p = poly[i], q = poly[(i + 1) % poly.length];
      a += (q[0] - p[0]) * (q[1] + p[1]);
    }
    return a / 2;
  }

  function loopArea(poly) { return Math.abs(signedArea(poly)); }

  function centroid(poly) {
    var x = 0, y = 0;
    for (var i = 0; i < poly.length; i++) { x += poly[i][0]; y += poly[i][1]; }
    return [x / poly.length, y / poly.length];
  }

  function segLengths(poly) {
    var out = [];
    for (var i = 0; i < poly.length; i++) {
      var a = poly[i], b = poly[(i + 1) % poly.length];
      out.push(Math.hypot(b[0] - a[0], b[1] - a[1]));
    }
    return out;
  }

  function pointOnPoly(poly, s) {
    var lens = segLengths(poly);
    var total = lens.reduce(function (a, b) { return a + b; }, 0);
    s = ((s % total) + total) % total;
    for (var i = 0; i < poly.length; i++) {
      var a = poly[i], b = poly[(i + 1) % poly.length];
      var ln = lens[i];
      if (s <= ln) {
        var t = ln ? s / ln : 0;
        return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];
      }
      s -= ln;
    }
    return [poly[0][0], poly[0][1]];
  }

  function nearestArclength(poly, pt) {
    var bestS = 0, bestD2 = Infinity, acc = 0;
    for (var i = 0; i < poly.length; i++) {
      var a = poly[i], b = poly[(i + 1) % poly.length];
      var dx = b[0] - a[0], dy = b[1] - a[1];
      var ln2 = dx * dx + dy * dy;
      var t, d2;
      if (ln2 === 0) {
        t = 0; d2 = (pt[0] - a[0]) * (pt[0] - a[0]) + (pt[1] - a[1]) * (pt[1] - a[1]);
      } else {
        t = Math.max(0, Math.min(1, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / ln2));
        var px = a[0] + t * dx, py = a[1] + t * dy;
        d2 = (pt[0] - px) * (pt[0] - px) + (pt[1] - py) * (pt[1] - py);
      }
      if (d2 < bestD2) { bestD2 = d2; bestS = acc + t * Math.sqrt(ln2); }
      acc += Math.sqrt(ln2);
    }
    return bestS;
  }

  function cornerIndices(poly, thresholdDeg) {
    var m = poly.length, out = [];
    for (var i = 0; i < m; i++) {
      var p0 = poly[(i - 1 + m) % m], p1 = poly[i], p2 = poly[(i + 1) % m];
      var v1x = p1[0] - p0[0], v1y = p1[1] - p0[1];
      var v2x = p2[0] - p1[0], v2y = p2[1] - p1[1];
      var l1 = Math.hypot(v1x, v1y), l2 = Math.hypot(v2x, v2y);
      if (l1 === 0 || l2 === 0) continue;
      var cos = Math.max(-1, Math.min(1, (v1x * v2x + v1y * v2y) / (l1 * l2)));
      if (Math.acos(cos) * 180 / Math.PI > thresholdDeg) out.push(i);
    }
    return out;
  }

  function resampleClosed(poly, n, startPt) {
    var lens = segLengths(poly);
    var total = lens.reduce(function (a, b) { return a + b; }, 0);
    var s0 = nearestArclength(poly, startPt);
    var out = [];
    for (var k = 0; k < n; k++) out.push(pointOnPoly(poly, s0 + k * total / n));
    return out;
  }

  // Allocate node counts per corner-to-corner run so the resampled nodes
  // stay uniformly spaced by arclength. The old rule gave each run
  // 1 + floor((n - k) * runLen / total) nodes, which over-allocates short
  // runs by ~1 interval: a run 1.18 steps long got 2 nodes, so its gaps
  // were 0.59x the nominal step (album hole 0: 0.18u vs 0.32u).
  // This rule allocates by largest remainder against the ideal interval
  // counts m[j] = n * runLen[j] / total, so each run's gap is
  // runLen[j]/alloc[j] ~= total/n, and it refuses an extra interval when
  // that would push a run's gap below 0.75x the nominal step. A run
  // shorter than one step still gets exactly 1 node (its corner), so its
  // gap is the corner-to-corner distance itself — geometrically forced,
  // not an allocation artefact. The total is exact: leftover slots fall
  // back to the longest runs, and a surplus (many sub-step runs forced
  // to 1) is removed from the most over-allocated run.
  function allocateIntervals(runLen, total, n) {
    var k = runLen.length;
    var m = runLen.map(function (rl) { return n * rl / total; });
    var alloc = m.map(function (mj) { return Math.max(1, Math.floor(mj)); });
    var sum = alloc.reduce(function (a, b) { return a + b; }, 0);
    var order = [];
    for (var i = 0; i < k; i++) order.push(i);
    // Largest fractional part first; ties by larger ideal count, then
    // run index, so the result is deterministic.
    order.sort(function (u, v) {
      var fu = m[u] - Math.floor(m[u]), fv = m[v] - Math.floor(m[v]);
      if (fv !== fu) return fv - fu;
      if (m[v] !== m[u]) return m[v] - m[u];
      return u - v;
    });
    var guard = 0.75;
    while (sum < n) {
      var placed = false;
      for (var oi = 0; oi < order.length && sum < n; oi++) {
        var j = order[oi];
        if (alloc[j] + 1 <= m[j] / guard) {
          alloc[j]++; sum++; placed = true;
        }
      }
      if (!placed) {
        var byLen = order.slice().sort(function (u, v) { return m[v] - m[u]; });
        var bi = 0;
        while (sum < n) { alloc[byLen[bi % k]]++; sum++; bi++; }
      }
    }
    while (sum > n) {
      var worst = -1, worstExcess = -Infinity;
      for (var rj = 0; rj < k; rj++) {
        if (alloc[rj] > 1 && alloc[rj] - m[rj] > worstExcess) {
          worstExcess = alloc[rj] - m[rj]; worst = rj;
        }
      }
      if (worst < 0) break; // every run is at 1; cannot remove more
      alloc[worst]--; sum--;
    }
    return alloc;
  }

  function resampleClosedCorners(poly, n, startPt, thresholdDeg) {
    var corners = cornerIndices(poly, thresholdDeg);
    if (!corners.length || corners.length > n) {
      return resampleClosed(poly, n, startPt);
    }
    var lens = segLengths(poly);
    var acc = [0];
    for (var i = 0; i < lens.length; i++) acc.push(acc[i] + lens[i]);
    var total = acc[acc.length - 1];
    var k = corners.length;
    var cS = corners.map(function (i) { return acc[i]; });
    var runLen = [];
    for (var j = 0; j < k; j++) {
      var nxt = cS[(j + 1) % k] + (j === k - 1 ? total : 0);
      runLen.push(nxt - cS[j]);
    }
    var alloc = allocateIntervals(runLen, total, n);
    var sampled = [];
    for (var jj = 0; jj < k; jj++) {
      for (var q = 0; q < alloc[jj]; q++) {
        var s = cS[jj] + q * runLen[jj] / alloc[jj];
        sampled.push([((s % total) + total) % total, pointOnPoly(poly, s)]);
      }
    }
    var s0 = nearestArclength(poly, startPt);
    // Rotate so the node nearest the start point comes first. Ties are
    // exact on symmetric loops (the top-center start sits midway between
    // two samples), and the last-ulp float noise in s0 differs between
    // the JS and Python decoders, so a plain argmin flips the rotation
    // between them (life-buoy outline loop 5: 0.99u crosscheck dev).
    // Break near-ties (within 1e-9u, far below the step) toward the
    // smallest sampled index, which is identical in both decoders.
    var bestD = Infinity;
    for (var i2 = 0; i2 < sampled.length; i2++) {
      var dd = Math.min(Math.abs(sampled[i2][0] - s0),
                        total - Math.abs(sampled[i2][0] - s0));
      if (dd < bestD) bestD = dd;
    }
    var best = 0;
    for (var i2 = 0; i2 < sampled.length; i2++) {
      var dd = Math.min(Math.abs(sampled[i2][0] - s0),
                        total - Math.abs(sampled[i2][0] - s0));
      if (dd <= bestD + 1e-9) { best = i2; break; }
    }
    var out = [];
    for (var i3 = 0; i3 < sampled.length; i3++) {
      out.push(sampled[(best + i3) % sampled.length][1]);
    }
    return out;
  }

  function pointToPolyDistance(pt, poly) {
    var best = Infinity;
    for (var i = 0; i < poly.length; i++) {
      var a = poly[i], b = poly[(i + 1) % poly.length];
      var dx = b[0] - a[0], dy = b[1] - a[1];
      var ln2 = dx * dx + dy * dy;
      var d2;
      if (ln2 === 0) {
        d2 = (pt[0] - a[0]) * (pt[0] - a[0]) + (pt[1] - a[1]) * (pt[1] - a[1]);
      } else {
        var t = Math.max(0, Math.min(1, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / ln2));
        var px = a[0] + t * dx, py = a[1] + t * dy;
        d2 = (pt[0] - px) * (pt[0] - px) + (pt[1] - py) * (pt[1] - py);
      }
      if (d2 < best) best = d2;
    }
    return Math.sqrt(best);
  }

  function resampleError(poly, resampled) {
    if (!resampled || resampled.length < 3) return Infinity;
    var worst = 0;
    for (var i = 0; i < poly.length; i++) {
      worst = Math.max(worst, pointToPolyDistance(poly[i], resampled));
    }
    return worst;
  }

  function topCenterStart(poly) {
    var xs = poly.map(function (p) { return p[0]; });
    var ys = poly.map(function (p) { return p[1]; });
    var cx = (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2;
    var minY = Math.min.apply(null, ys);
    return pointOnPoly(poly, nearestArclength(poly, [cx, minY]));
  }

  function chooseN(polyA, polyB, startA, startB) {
    var ea = Infinity, eb = Infinity;
    for (var i = 0; i < N_CANDIDATES.length; i++) {
      var n = N_CANDIDATES[i];
      var ra = resampleClosedCorners(polyA, n, startA, CORNER_DEG);
      var rb = resampleClosedCorners(polyB, n, startB, CORNER_DEG);
      ea = resampleError(polyA, ra);
      eb = resampleError(polyB, rb);
      if (Math.max(ea, eb) < ERR_TOL) return { n: n, errA: ea, errB: eb };
    }
    return { n: N_CANDIDATES[N_CANDIDATES.length - 1], errA: ea, errB: eb };
  }

  function bestShift(aPts, bPts) {
    var n = aPts.length, bestJ = 0, bestCost = Infinity;
    for (var j = 0; j < n; j++) {
      var cost = 0;
      for (var i = 0; i < n; i++) {
        var b = bPts[(i + j) % n];
        var dx = aPts[i][0] - b[0], dy = aPts[i][1] - b[1];
        cost += dx * dx + dy * dy;
      }
      if (cost < bestCost) { bestCost = cost; bestJ = j; }
    }
    return bestJ;
  }

  // ------------------------------------------------------------------
  // Loop-pair alignment (port of align_loop_pair in build_demo_data.py)
  // ------------------------------------------------------------------

  function alignLoopPair(polyA, polyB) {
    var b = polyB;
    if ((signedArea(polyA) > 0) !== (signedArea(polyB) > 0)) {
      b = polyB.slice().reverse();
    }
    var startA = topCenterStart(polyA);
    var startB = topCenterStart(b);
    var choice = chooseN(polyA, b, startA, startB);
    var aPts = resampleClosedCorners(polyA, choice.n, startA, CORNER_DEG);
    var bPts = resampleClosedCorners(b, choice.n, startB, CORNER_DEG);
    var shift = bestShift(aPts, bPts);
    if (shift) {
      bPts = bPts.map(function (_p, i) { return bPts[(i + shift) % choice.n]; });
    }
    var travel = 0, maxTravel = 0;
    for (var i = 0; i < choice.n; i++) {
      var d = Math.hypot(bPts[i][0] - aPts[i][0], bPts[i][1] - aPts[i][1]);
      travel += d;
      if (d > maxTravel) maxTravel = d;
    }
    return {
      a: aPts, b: bPts, nodes: choice.n,
      errA: choice.errA, errB: choice.errB, shift: shift,
      meanTravel: travel / choice.n, maxTravel: maxTravel
    };
  }

  // ------------------------------------------------------------------
  // Surface / hole matching (port of match_surfaces + centroid sort)
  // ------------------------------------------------------------------

  function surfaceArea(s) {
    var a = loopArea(s.outer);
    s.holes.forEach(function (h) { a -= loopArea(h); });
    return a;
  }

  // Mixed-cost greedy surface assignment (landed 2026-11-24; see
  // topology/animator-pairing-test.md). Position is the signal; area
  // and hole count are tiebreakers. Per-pair cost, weights (1, 2, 0.5):
  //   |log(areaA / areaB)| + 2 * (centroid distance / 24)
  //                          + 0.5 * |holesA - holesB|
  // Greedy lowest-cost first: scan all remaining (i, j) pairs, take the
  // cheapest, repeat until one side is exhausted. Ties resolve to the
  // first pair in ascending-index scan order (strict < comparison).
  // O(n^2) per icon pair with n <= ~13 surfaces — negligible next to
  // one alignLoopPair call. Unpaired surfaces become extras (fade
  // events), exactly as before.
  var MIX_W_AREA = 1, MIX_W_POS = 2, MIX_W_HOLES = 0.5;

  function matchCost(statA, statB) {
    var areaTerm = Math.abs(Math.log(statA.area / statB.area));
    var posTerm = Math.hypot(statA.cx - statB.cx, statA.cy - statB.cy) / 24;
    var holeTerm = Math.abs(statA.holes - statB.holes);
    return MIX_W_AREA * areaTerm + MIX_W_POS * posTerm
      + MIX_W_HOLES * holeTerm;
  }

  function matchSurfaces(surfacesA, surfacesB) {
    var a = surfacesA.map(function (s, i) { return { s: s, i: i }; });
    var b = surfacesB.map(function (s, i) { return { s: s, i: i }; });
    // Per-surface stats, indexed by original surface index — the same
    // quantities the pairing test used (surfaceArea = outer minus holes).
    var statsA = a.map(function (e) {
      var c = centroid(e.s.outer);
      return { area: surfaceArea(e.s), holes: e.s.holes.length,
               cx: c[0], cy: c[1] };
    });
    var statsB = b.map(function (e) {
      var c = centroid(e.s.outer);
      return { area: surfaceArea(e.s), holes: e.s.holes.length,
               cx: c[0], cy: c[1] };
    });
    var remA = a.map(function (e) { return e.i; });
    var remB = b.map(function (e) { return e.i; });
    var pairs = [];
    while (remA.length && remB.length) {
      var bi = -1, bj = -1, bc = Infinity;
      remA.forEach(function (i) {
        remB.forEach(function (j) {
          var c = matchCost(statsA[i], statsB[j]);
          if (c < bc) { bc = c; bi = i; bj = j; }
        });
      });
      pairs.push([a[bi], b[bj]]);
      remA.splice(remA.indexOf(bi), 1);
      remB.splice(remB.indexOf(bj), 1);
    }
    // Extras in original index order (ascending).
    var extraA = remA.map(function (i) { return a[i]; });
    var extraB = remB.map(function (j) { return b[j]; });
    return { pairs: pairs, extraA: extraA, extraB: extraB };
  }

  function holeOrder(holes) {
    // Sort holes by centroid (y, then x), rounded to 0.1u — the same
    // reading order build_demo_data.py uses.
    return holes.map(function (h, i) { return { h: h, i: i }; }).sort(function (u, v) {
      var cu = centroid(u.h), cv = centroid(v.h);
      var ry = Math.round(cu[1] * 10) - Math.round(cv[1] * 10);
      if (ry !== 0) return ry;
      return Math.round(cu[0] * 10) - Math.round(cv[0] * 10);
    });
  }

  function scaleLoop(pts, center, s) {
    return pts.map(function (p) {
      return [center[0] + (p[0] - center[0]) * s,
              center[1] + (p[1] - center[1]) * s];
    });
  }

  function lerpLoop(a, b, t) {
    return a.map(function (p, i) {
      return [p[0] + (b[i][0] - p[0]) * t, p[1] + (b[i][1] - p[1]) * t];
    });
  }

  function smootherstep(x) {
    x = Math.max(0, Math.min(1, x));
    return x * x * x * (x * (x * 6 - 15) + 10);
  }

  // ------------------------------------------------------------------
  // Morph planning
  // ------------------------------------------------------------------

  function signature(master) {
    var holes = master.surfaces.map(function (s) { return s.holes.length; });
    holes.sort(function (a, b) { return b - a; });
    return { surfaces: master.surfaces.length, holes: holes };
  }

  function sameSignature(a, b) {
    var sa = signature(a), sb = signature(b);
    if (sa.surfaces !== sb.surfaces) return false;
    for (var i = 0; i < sa.holes.length; i++) {
      if (sa.holes[i] !== sb.holes[i]) return false;
    }
    return true;
  }

  /**
   * Plan a morph between two masters. The plan holds aligned loop pairs
   * plus the scheduled discrete events; frameAt(plan, t) is cheap.
   */
  function prepareMorph(masterA, masterB) {
    if (!masterA || !Array.isArray(masterA.surfaces)
        || !masterB || !Array.isArray(masterB.surfaces)) {
      throw new TypeError('prepareMorph needs two masters ({surfaces: [...]})');
    }
    var match = matchSurfaces(masterA.surfaces, masterB.surfaces);
    var surfaces = [];
    var events = [];
    var travels = [];
    match.pairs.forEach(function (pair, pi) {
      var sa = pair[0].s, sb = pair[1].s;
      var outer = alignLoopPair(sa.outer, sb.outer);
      travels.push(outer.meanTravel);
      var ha = holeOrder(sa.holes), hb = holeOrder(sb.holes);
      var holes = [];
      var nH = Math.min(ha.length, hb.length);
      for (var i = 0; i < nH; i++) {
        var aligned = alignLoopPair(ha[i].h, hb[i].h);
        travels.push(aligned.meanTravel);
        holes.push(aligned);
      }
      // Extra holes in A die; extra holes in B are born.
      var dying = ha.slice(nH).map(function (e) {
        return { pts: e.h, centroid: centroid(e.h),
                 surface: pi, hole: e.i };
      });
      var birthing = hb.slice(nH).map(function (e) {
        return { pts: e.h, centroid: centroid(e.h),
                 surface: pi, hole: e.i };
      });
      dying.forEach(function () {
        events.push({ type: 'hole-death', at: EVENT_WINDOW, surface: pi });
      });
      birthing.forEach(function () {
        events.push({ type: 'hole-birth', at: 1 - EVENT_WINDOW, surface: pi });
      });
      surfaces.push({
        outer: outer, holes: holes, dying: dying, birthing: birthing,
        depthA: sa.depth, depthB: sb.depth
      });
    });
    var disappearing = match.extraA.map(function (e) {
      events.push({ type: 'surface-disappear', at: EVENT_WINDOW,
                    surface: e.i });
      return { surface: e.s, centroid: centroid(e.s.outer) };
    });
    var appearing = match.extraB.map(function (e) {
      events.push({ type: 'surface-appear', at: 1 - EVENT_WINDOW,
                    surface: e.i });
      return { surface: e.s, centroid: centroid(e.s.outer) };
    });
    return {
      masterA: masterA, masterB: masterB,
      surfaces: surfaces, disappearing: disappearing, appearing: appearing,
      events: events, sameSignature: sameSignature(masterA, masterB),
      signatureA: signature(masterA), signatureB: signature(masterB),
      meanTravel: travels.length
        ? travels.reduce(function (a, b2) { return a + b2; }, 0) / travels.length
        : 0
    };
  }

  /**
   * Interpolate one frame from a prepared plan. t in [0, 1].
   * Returns a master-shaped object {surfaces, critical: null} plus
   * frame metadata (t, eventsFired). Surfaces mid-appear/disappear
   * carry an `opacity` field the renderer honours (separate path with
   * fill-opacity); holes mid-death/birth are scaled loops, dropped
   * entirely past their keyframe.
   */
  function frameAt(plan, t) {
    t = Math.max(0, Math.min(1, t));
    var out = [];
    var eventsFired = [];
    plan.surfaces.forEach(function (sp, pi) {
      var surf = {
        outer: lerpLoop(sp.outer.a, sp.outer.b, t),
        holes: sp.holes.map(function (h) { return lerpLoop(h.a, h.b, t); })
      };
      if (sp.depthA !== undefined) surf.depth = t < 0.5 ? sp.depthA : sp.depthB;
      // Dying holes: scale toward centroid over [0, EVENT_WINDOW],
      // then gone (topology jump at the keyframe).
      sp.dying.forEach(function (d) {
        if (t < EVENT_WINDOW) {
          var s = 1 - smootherstep(t / EVENT_WINDOW);
          surf.holes.push(scaleLoop(d.pts, d.centroid, s));
        } else {
          eventsFired.push('hole-death@surface' + pi);
        }
      });
      // Birthing holes: absent until 1-EVENT_WINDOW, then scale in.
      sp.birthing.forEach(function (b) {
        if (t > 1 - EVENT_WINDOW) {
          var s2 = smootherstep((t - (1 - EVENT_WINDOW)) / EVENT_WINDOW);
          surf.holes.push(scaleLoop(b.pts, b.centroid, s2));
        }
      });
      out.push(surf);
    });
    // Disappearing surfaces: scale + fade over [0, EVENT_WINDOW].
    plan.disappearing.forEach(function (d) {
      if (t < EVENT_WINDOW) {
        var s = 1 - smootherstep(t / EVENT_WINDOW);
        var surf = {
          outer: scaleLoop(d.surface.outer, d.centroid, s),
          holes: d.surface.holes.map(function (h) {
            return scaleLoop(h, d.centroid, s);
          }),
          opacity: 1 - smootherstep(t / EVENT_WINDOW)
        };
        if (d.surface.depth !== undefined) surf.depth = d.surface.depth;
        out.push(surf);
      } else {
        eventsFired.push('surface-disappear');
      }
    });
    // Appearing surfaces: scale + fade over [1-EVENT_WINDOW, 1].
    plan.appearing.forEach(function (a) {
      if (t > 1 - EVENT_WINDOW) {
        var s = smootherstep((t - (1 - EVENT_WINDOW)) / EVENT_WINDOW);
        var surf2 = {
          outer: scaleLoop(a.surface.outer, a.centroid, s),
          holes: a.surface.holes.map(function (h) {
            return scaleLoop(h, a.centroid, s);
          }),
          opacity: s
        };
        if (a.surface.depth !== undefined) surf2.depth = a.surface.depth;
        out.push(surf2);
      }
    });
    return {
      surfaces: out,
      critical: null,
      t: t,
      eventsFired: eventsFired,
      sameSignature: plan.sameSignature
    };
  }

  // ------------------------------------------------------------------
  // Public API
  // ------------------------------------------------------------------

  // Plan cache: morphFrame(masterA, masterB, t) is called once per
  // animation frame; the alignment plan is computed once per pair.
  var planCache = (typeof WeakMap !== 'undefined') ? new WeakMap() : null;

  function cachedPlan(masterA, masterB) {
    if (!planCache) return prepareMorph(masterA, masterB);
    var byA = planCache.get(masterA);
    if (!byA) {
      byA = new WeakMap();
      planCache.set(masterA, byA);
    }
    var plan = byA.get(masterB);
    if (!plan) {
      plan = prepareMorph(masterA, masterB);
      byA.set(masterB, plan);
    }
    return plan;
  }

  /**
   * Interpolated master data for one t in [0, 1] between two masters.
   * Same signature: pure node interpolation. Different signatures:
   * keyframed hole/surface events (see header). Returns a master-shaped
   * object; render it with SVGIcon.
   */
  function morphFrame(masterA, masterB, t) {
    return frameAt(cachedPlan(masterA, masterB), t);
  }

  /**
   * Discrete-switch frame for a TEAR transition. A tear cannot be
   * interpolated (no boolean engine): this returns masterA for
   * t < keyT and masterB for t >= keyT. The caller crossfades between
   * two rendered SVGs over a short window around keyT if it wants a
   * soft switch — the demo does exactly that. keyT defaults to 0.5.
   * This is a scheduled switch, NOT a computed slit — see header.
   */
  function switchFrame(masterA, masterB, t, keyT) {
    if (keyT === undefined) keyT = 0.5;
    var picked = t < keyT ? masterA : masterB;
    return {
      surfaces: picked.surfaces.map(function (s) {
        var c = { outer: s.outer.map(function (p) { return [p[0], p[1]]; }),
                  holes: s.holes.map(function (h) {
                    return h.map(function (p) { return [p[0], p[1]]; });
                  }) };
        if (s.depth !== undefined) c.depth = s.depth;
        return c;
      }),
      critical: null,
      t: t,
      switched: t >= keyT,
      keyT: keyT
    };
  }

  /**
   * rAF driver: animate from one master to another.
   *
   *   animateSwitch(from, to, {duration, onFrame, onDone, easing})
   *
   * onFrame(frameMaster, t) is called every frame (t eased, in [0, 1]);
   * render the frame with SVGIcon. Returns {cancel()} — cancelling
   * stops the loop without calling onDone. Default duration 600ms,
   * default easing is easeInOut (smootherstep); pass easing: null for
   * linear. In a non-browser environment (no requestAnimationFrame) it
   * falls back to setTimeout at ~60fps.
   */
  function animateSwitch(from, to, opts) {
    opts = opts || {};
    var duration = opts.duration === undefined ? 600 : opts.duration;
    var onFrame = opts.onFrame || function () {};
    var onDone = opts.onDone || function () {};
    var easing = opts.easing === undefined ? smootherstep : opts.easing;
    var plan = cachedPlan(from, to);
    var cancelled = false;
    var raf = (typeof requestAnimationFrame !== 'undefined')
      ? requestAnimationFrame : function (cb) { return setTimeout(cb, 16); };
    var caf = (typeof cancelAnimationFrame !== 'undefined')
      ? cancelAnimationFrame : clearTimeout;
    // Own clock: the setTimeout fallback passes no timestamp to the
    // callback, so the tick must not depend on its argument.
    var nowFn = (typeof performance !== 'undefined'
                 && typeof performance.now === 'function')
      ? function () { return performance.now(); } : Date.now;
    var start = null;
    var handle = null;
    function tick() {
      if (cancelled) return;
      var now = nowFn();
      if (start === null) start = now;
      var raw = duration <= 0 ? 1 : Math.min(1, (now - start) / duration);
      var t = easing ? easing(raw) : raw;
      onFrame(frameAt(plan, t), t);
      if (raw < 1) {
        handle = raf(tick);
      } else {
        onDone(frameAt(plan, 1));
      }
    }
    handle = raf(tick);
    return {
      cancel: function () {
        cancelled = true;
        if (handle !== null) caf(handle);
      },
      plan: plan
    };
  }

  var api = {
    morphFrame: morphFrame,
    animateSwitch: animateSwitch,
    prepareMorph: prepareMorph,
    frameAt: frameAt,
    switchFrame: switchFrame,
    sameSignature: sameSignature,
    signature: signature,
    // Internals exposed for QA (not part of the public API):
    _alignLoopPair: alignLoopPair,
    _resampleClosedCorners: resampleClosedCorners,
    _allocateIntervals: allocateIntervals,
    _resampleError: resampleError,
    _bestShift: bestShift,
    _topCenterStart: topCenterStart,
    _matchSurfaces: matchSurfaces,
    _signedArea: signedArea,
    _loopArea: loopArea,
    _centroid: centroid,
    EVENT_WINDOW: EVENT_WINDOW
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.morphFrame = morphFrame;
  global.animateSwitch = animateSwitch;
  global.TopoAnimator = api;

})(typeof window !== 'undefined' ? window : globalThis);
