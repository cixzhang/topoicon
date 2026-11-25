/* GR16 — Pixel grid: draw a glyph on a coarse grid of square cells.
 *
 *   TopoPixel.pixelate(master, {grid: 12, threshold: 0.5, symmetric: 'auto'})
 *     -> {grid, cells (Uint8Array, row-major), d (SVG path, 24u frame), flags}
 *
 * `grid` is the number of cells across the 24u frame (the "times x" of a
 * pixel-art style: 8, 10, 12, 16, 24). A cell is ink when its coverage
 * (sampled 6x6) reaches `threshold`. Features are kept:
 *   - the threshold scales with the stroke when a stroke is thinner than a
 *     cell (`stroke`, default 2u), so thin stems still reach the grid;
 *   - every part (a stem, a dot) keeps at least one cell, and stays connected
 *     (8-connected) by bridging with its best-covered cells;
 *   - every counter that is at least one cell large keeps at least one empty
 *     cell, so holes and apertures stay open;
 *   - a glyph that is mirror-symmetric (left-right) stays symmetric: cells
 *     decide on the average coverage of a cell and its mirror.
 * The result is cells, so the frame holds by construction. Emit it with
 * shape-rendering="crispEdges" for hard pixel edges.
 *
 * Dependency-free. Browser global TopoPixel, Node module.exports.
 */
(function (global) {
  'use strict';

  var SAMPLES = 6;

  function inside(x, y, poly) {
    var c = false;
    for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      var a = poly[i], b = poly[j];
      if ((a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  }

  function bounds(poly) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    for (var i = 0; i < poly.length; i++) {
      var p = poly[i];
      if (p[0] < b[0]) b[0] = p[0];
      if (p[1] < b[1]) b[1] = p[1];
      if (p[0] > b[2]) b[2] = p[0];
      if (p[1] > b[3]) b[3] = p[1];
    }
    return b;
  }

  // Coverage of each cell by one region (outer minus holes), in [0, 1].
  function coverage(regions, grid) {
    var cov = new Float32Array(grid * grid), size = 24 / grid, step = size / SAMPLES;
    regions.forEach(function (rg) {
      var b = bounds(rg.outer);
      var c0 = Math.max(0, Math.floor(b[0] / size)), c1 = Math.min(grid - 1, Math.floor(b[2] / size));
      var r0 = Math.max(0, Math.floor(b[1] / size)), r1 = Math.min(grid - 1, Math.floor(b[3] / size));
      for (var r = r0; r <= r1; r++) {
        for (var c = c0; c <= c1; c++) {
          var hit = 0;
          for (var sy = 0; sy < SAMPLES; sy++) {
            for (var sx = 0; sx < SAMPLES; sx++) {
              var x = c * size + (sx + 0.5) * step, y = r * size + (sy + 0.5) * step;
              if (!inside(x, y, rg.outer)) continue;
              var inHole = false;
              for (var h = 0; h < rg.holes.length && !inHole; h++) inHole = inside(x, y, rg.holes[h]);
              if (!inHole) hit++;
            }
          }
          if (hit) cov[r * grid + c] = Math.min(1, cov[r * grid + c] + hit / (SAMPLES * SAMPLES));
        }
      }
    });
    return cov;
  }

  function mirrorScore(cov, grid) {
    var num = 0, den = 0;
    for (var r = 0; r < grid; r++) {
      for (var c = 0; c < grid; c++) {
        var a = cov[r * grid + c], b = cov[r * grid + (grid - 1 - c)];
        num += Math.min(a, b); den += Math.max(a, b);
      }
    }
    return den ? num / den : 1;
  }

  function pixelate(master, options) {
    var o = options || {};
    var grid = o.grid || 12, cellU = 24 / grid;
    // a stroke thinner than a cell cannot reach half coverage: scale the threshold with it
    var strokeCells = (o.stroke || 2) / cellU;
    var threshold = o.threshold === undefined ? Math.max(0.2, 0.45 * Math.min(1, strokeCells)) : o.threshold;
    var surfaces = master.surfaces || [];
    var cov = coverage(surfaces, grid);
    var flags = [];
    var symmetric = o.symmetric === 'auto' || o.symmetric === undefined ? mirrorScore(cov, grid) > 0.92 : !!o.symmetric;
    var dec = new Float32Array(cov.length);
    for (var r = 0; r < grid; r++) {
      for (var c = 0; c < grid; c++) {
        var v = cov[r * grid + c];
        dec[r * grid + c] = symmetric ? (v + cov[r * grid + (grid - 1 - c)]) / 2 : v;
      }
    }
    var cells = new Uint8Array(cov.length);
    for (var i = 0; i < cov.length; i++) cells[i] = dec[i] >= threshold ? 1 : 0;
    // thin back to one cell across: drop low-coverage edge cells that do not
    // change topology (simple points), weakest first
    var order = [];
    for (var q = 0; q < cells.length; q++) if (cells[q] && dec[q] < 0.5) order.push(q);
    order.sort(function (a, b) { return dec[a] - dec[b]; });
    order.forEach(function (k) {
      var mk = Math.floor(k / grid) * grid + (grid - 1 - k % grid);
      if (!cells[k] || !simplePoint(cells, grid, k)) return;
      cells[k] = 0;
      if (symmetric && mk !== k && cells[mk]) {
        if (simplePoint(cells, grid, mk)) cells[mk] = 0; else cells[k] = 1;
      }
    });
    // every part keeps at least one cell (its best covered; mirrored when symmetric)
    surfaces.forEach(function (s, si) {
      var pc = coverage([s], grid), best = -1, bv = 0, any = false;
      for (var k = 0; k < pc.length; k++) {
        if (pc[k] > 0 && cells[k]) any = true;
        if (pc[k] > bv) { bv = pc[k]; best = k; }
      }
      if (!any && best >= 0) {
        cells[best] = 1;
        if (symmetric) cells[Math.floor(best / grid) * grid + (grid - 1 - best % grid)] = 1;
        flags.push('part ' + si + ' kept with one cell');
      }
    });
    // every part stays connected: bridge its pieces with its best-covered cells
    surfaces.forEach(function (s, si) {
      var pc = coverage([s], grid);
      for (var guard = 0; guard < grid * 2; guard++) {
        var comp = components(cells, grid, pc);
        if (comp.count <= 1) break;
        // shortest bridge over cells the part covers, from piece 1 to any other piece
        var prev = new Int32Array(cells.length).fill(-2), queue = [], head = 0, hit = -1;
        for (var k = 0; k < cells.length; k++) if (comp.label[k] === 1) { prev[k] = -1; queue.push(k); }
        while (head < queue.length && hit < 0) {
          var cur = queue[head++], r = Math.floor(cur / grid), c = cur % grid;
          for (var dr = -1; dr <= 1 && hit < 0; dr++) for (var dc = -1; dc <= 1 && hit < 0; dc++) {
            var rr = r + dr, cc = c + dc;
            if (rr < 0 || cc < 0 || rr >= grid || cc >= grid) continue;
            var j2 = rr * grid + cc;
            if (prev[j2] !== -2 || pc[j2] <= 0) continue;
            prev[j2] = cur;
            if (comp.label[j2] > 1) hit = j2; else queue.push(j2);
          }
        }
        if (hit < 0) break;
        for (var at = prev[hit]; at >= 0 && comp.label[at] !== 1; at = prev[at]) {
          cells[at] = 1;
          if (symmetric) cells[Math.floor(at / grid) * grid + (grid - 1 - at % grid)] = 1;
        }
        flags.push('part ' + si + ' bridged');
      }
    });
    // every counter of at least one cell keeps an empty cell (its least covered)
    var cellArea = (24 / grid) * (24 / grid);
    surfaces.forEach(function (s) {
      s.holes.forEach(function (h, hi) {
        var a = 0;
        for (var k = 0; k < h.length; k++) { var p = h[k], q = h[(k + 1) % h.length]; a += p[0] * q[1] - q[0] * p[1]; }
        if (Math.abs(a / 2) < cellArea) return;
        var hb = bounds(h), size = 24 / grid, open = false, best = -1, bv = 2;
        for (var r2 = Math.max(0, Math.floor(hb[1] / size)); r2 <= Math.min(grid - 1, Math.floor(hb[3] / size)); r2++) {
          for (var c2 = Math.max(0, Math.floor(hb[0] / size)); c2 <= Math.min(grid - 1, Math.floor(hb[2] / size)); c2++) {
            var cx = (c2 + 0.5) * size, cy = (r2 + 0.5) * size;
            if (!inside(cx, cy, h)) continue;
            var k2 = r2 * grid + c2;
            if (!cells[k2]) open = true;
            if (dec[k2] < bv) { bv = dec[k2]; best = k2; }
          }
        }
        if (!open && best >= 0) {
          cells[best] = 0;
          if (symmetric) cells[Math.floor(best / grid) * grid + (grid - 1 - best % grid)] = 0;
          flags.push('counter ' + hi + ' kept open');
        }
      });
    });
    return {grid: grid, cells: cells, d: cellsToPath(cells, grid), flags: flags, symmetric: symmetric};
  }

  // A cell is a simple point when removing it keeps the topology: it touches
  // paper on a side, and its ink neighbours form one 8-connected run.
  function simplePoint(cells, grid, k) {
    var r = Math.floor(k / grid), c = k % grid;
    var at = function (dr, dc) {
      var rr = r + dr, cc = c + dc;
      return rr >= 0 && cc >= 0 && rr < grid && cc < grid && cells[rr * grid + cc] ? 1 : 0;
    };
    if (at(-1, 0) && at(1, 0) && at(0, -1) && at(0, 1)) return false;
    var ring = [at(-1, -1), at(-1, 0), at(-1, 1), at(0, 1), at(1, 1), at(1, 0), at(1, -1), at(0, -1)];
    var inkCount = ring.reduce(function (a, b) { return a + b; }, 0);
    if (inkCount < 2) return false;                     // an end or an island: keep it
    var runs = 0;
    for (var i = 0; i < 8; i++) {
      // count 4-connected transitions paper -> ink on the ring (corners join only through sides)
      if (!ring[i] && ring[(i + 1) % 8]) runs++;
    }
    return runs === 1;
  }

  // 8-connected components of the ink cells that a part covers.
  function components(cells, grid, pc) {
    var label = new Int32Array(cells.length), count = 0;
    for (var i = 0; i < cells.length; i++) {
      if (!cells[i] || pc[i] <= 0 || label[i]) continue;
      count++;
      var stack = [i];
      label[i] = count;
      while (stack.length) {
        var k = stack.pop(), r = Math.floor(k / grid), c = k % grid;
        for (var dr = -1; dr <= 1; dr++) for (var dc = -1; dc <= 1; dc++) {
          var rr = r + dr, cc = c + dc;
          if (rr < 0 || cc < 0 || rr >= grid || cc >= grid) continue;
          var j = rr * grid + cc;
          if (cells[j] && pc[j] > 0 && !label[j]) { label[j] = count; stack.push(j); }
        }
      }
    }
    return {count: count, label: label};
  }

  // One rectangle per horizontal run of ink cells.
  function cellsToPath(cells, grid) {
    var size = 24 / grid, out = [];
    var f = function (v) { return +(v * size).toFixed(3); };
    for (var r = 0; r < grid; r++) {
      var c = 0;
      while (c < grid) {
        if (!cells[r * grid + c]) { c++; continue; }
        var start = c;
        while (c < grid && cells[r * grid + c]) c++;
        out.push('M' + f(start) + ' ' + f(r) + 'H' + f(c) + 'V' + f(r + 1) + 'H' + f(start) + 'Z');
      }
    }
    return out.join('');
  }

  // Counters of the cell image: empty regions that do not touch the border (4-connected).
  function cellCounters(cells, grid) {
    var seen = new Uint8Array(cells.length), count = 0;
    for (var i = 0; i < cells.length; i++) {
      if (cells[i] || seen[i]) continue;
      var stack = [i], border = false;
      seen[i] = 1;
      while (stack.length) {
        var k = stack.pop(), r = Math.floor(k / grid), c = k % grid;
        if (r === 0 || c === 0 || r === grid - 1 || c === grid - 1) border = true;
        [[r - 1, c], [r + 1, c], [r, c - 1], [r, c + 1]].forEach(function (n) {
          if (n[0] < 0 || n[1] < 0 || n[0] >= grid || n[1] >= grid) return;
          var j = n[0] * grid + n[1];
          if (!cells[j] && !seen[j]) { seen[j] = 1; stack.push(j); }
        });
      }
      if (!border) count++;
    }
    return count;
  }

  var api = {pixelate: pixelate, cellsToPath: cellsToPath, _cellCounters: cellCounters, _coverage: coverage};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoPixel = api;
})(typeof window !== 'undefined' ? window : globalThis);
