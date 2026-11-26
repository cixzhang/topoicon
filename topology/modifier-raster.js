/* TopoIcon modifier raster — sliver check for GR12 knockouts.
 *
 * Rasterizes the base ink (even-odd) and a knockout at the target size,
 * 4 x 4 samples per device pixel, and finds slivers: connected pieces of
 * ink left next to the knockout that are thinner than 0.5 px (one
 * 4-neighbour erosion removes them entirely), and leftover fragments:
 * pieces next to the knockout smaller than minArea. Only a window around the
 * knockout is sampled.
 *
 *   const r = TopoModifierRaster.slivers(loops, knock, size);
 *   r.slivers   // [{ cells: [[ix, iy], ...] }] in sample coordinates
 *   r.pitch     // sample size in u
 *
 * knock: { kind: 'strokes', strokes, knockoutWidth, cap }
 *      | { kind: 'dot' | 'disc', cx, cy, knockoutR }
 *      , optional extra: [[x0, y0, x1, y1], ...] rectangles also knocked out.
 *
 * Dependency-free. Browser global TopoModifierRaster, Node module.exports.
 */
(function (global) {
  'use strict';

  var GRID = 24;
  var SS = 4; // samples per device pixel, each axis

  function distToSegment(x, y, a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1];
    var len2 = dx * dx + dy * dy;
    var t = len2 ? ((x - a[0]) * dx + (y - a[1]) * dy) / len2 : 0;
    t = Math.max(0, Math.min(1, t));
    var ex = a[0] + t * dx - x, ey = a[1] + t * dy - y;
    return Math.sqrt(ex * ex + ey * ey);
  }

  // Square cap: the first and last segment extend by half the width.
  function inSquareCap(x, y, a, b, hw) {
    var dx = b[0] - a[0], dy = b[1] - a[1];
    var len = Math.sqrt(dx * dx + dy * dy) || 1;
    var ux = dx / len, uy = dy / len;
    var along = (x - a[0]) * ux + (y - a[1]) * uy;
    var across = Math.abs(-(x - a[0]) * uy + (y - a[1]) * ux);
    return across <= hw && along >= -hw && along <= len + hw;
  }

  function knockTest(knock) {
    var extra = knock.extra || [];
    var inExtra = function (x, y) {
      for (var i = 0; i < extra.length; i++) {
        var r = extra[i];
        if (x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3]) return true;
      }
      return false;
    };
    if (knock.kind === 'dot' || knock.kind === 'disc') {
      var r2 = knock.knockoutR * knock.knockoutR;
      return function (x, y) {
        var dx = x - knock.cx, dy = y - knock.cy;
        return dx * dx + dy * dy <= r2 || inExtra(x, y);
      };
    }
    var hw = knock.knockoutWidth / 2;
    var lines = knock.strokes;
    return function (x, y) {
      for (var i = 0; i < lines.length; i++) {
        var l = lines[i];
        for (var j = 0; j + 1 < l.length; j++) {
          if (distToSegment(x, y, l[j], l[j + 1]) <= hw) return true;
        }
        if (knock.cap === 'square') {
          if (inSquareCap(x, y, l[0], l[1], hw)) return true;
          var n = l.length;
          if (inSquareCap(x, y, l[n - 2], l[n - 1], hw)) return true;
        }
      }
      return inExtra(x, y);
    };
  }

  function knockBounds(knock) {
    var b;
    if (knock.kind === 'dot' || knock.kind === 'disc') {
      b = [knock.cx - knock.knockoutR, knock.cy - knock.knockoutR,
           knock.cx + knock.knockoutR, knock.cy + knock.knockoutR];
    } else {
      var reach = knock.knockoutWidth / 2 * (knock.cap === 'square' ? Math.SQRT2 : 1);
      b = [Infinity, Infinity, -Infinity, -Infinity];
      knock.strokes.forEach(function (l) {
        l.forEach(function (p) {
          b[0] = Math.min(b[0], p[0] - reach); b[1] = Math.min(b[1], p[1] - reach);
          b[2] = Math.max(b[2], p[0] + reach); b[3] = Math.max(b[3], p[1] + reach);
        });
      });
    }
    (knock.extra || []).forEach(function (r) {
      b[0] = Math.min(b[0], r[0]); b[1] = Math.min(b[1], r[1]);
      b[2] = Math.max(b[2], r[2]); b[3] = Math.max(b[3], r[3]);
    });
    return b;
  }

  // minArea (u², optional): a piece next to the knockout with less area is
  // a leftover fragment and is reported too.
  // Sample grid of a window around the knockout:
  // 0 = empty, 1 = remaining ink, 2 = knocked out (inside the knockout).
  function sampleWindow(loops, knock, size, pad) {
    var n = Math.round(size * SS);
    var pitch = GRID / n;
    var kb = knockBounds(knock);
    var ix0 = Math.max(0, Math.floor(kb[0] / pitch) - pad);
    var iy0 = Math.max(0, Math.floor(kb[1] / pitch) - pad);
    var ix1 = Math.min(n - 1, Math.ceil(kb[2] / pitch) + pad);
    var iy1 = Math.min(n - 1, Math.ceil(kb[3] / pitch) + pad);
    var w = ix1 - ix0 + 1, h = iy1 - iy0 + 1;
    var inKnock = knockTest(knock);
    var edges = [];
    loops.forEach(function (l) {
      for (var i = 0; i < l.length; i++) {
        var a = l[i], b = l[(i + 1) % l.length];
        if (a[1] !== b[1]) edges.push([a[0], a[1], b[0], b[1]]);
      }
    });
    var grid = new Uint8Array(Math.max(0, w * h));
    var inkKnocked = 0;
    for (var gy = 0; gy < h; gy++) {
      var y = (iy0 + gy + 0.5) * pitch;
      var xs = [];
      for (var e = 0; e < edges.length; e++) {
        var E = edges[e];
        if ((E[1] <= y) !== (E[3] <= y)) {
          xs.push(E[0] + (y - E[1]) * (E[2] - E[0]) / (E[3] - E[1]));
        }
      }
      xs.sort(function (p, q) { return p - q; });
      for (var gx = 0; gx < w; gx++) {
        var x = (ix0 + gx + 0.5) * pitch;
        var c = 0;
        for (var k = 0; k < xs.length && xs[k] < x; k++) c++;
        var ink = c % 2 === 1;
        if (inKnock(x, y)) { grid[gy * w + gx] = 2; if (ink) inkKnocked++; continue; }
        if (ink) grid[gy * w + gx] = 1;
      }
    }
    return { n: n, pitch: pitch, ix0: ix0, iy0: iy0, w: w, h: h, grid: grid,
             inkKnocked: inkKnocked * pitch * pitch };
  }

  // Ink area (u²) the knockout removes.
  function knockedInk(loops, knock, size) {
    return sampleWindow(loops, knock, size, 0).inkKnocked;
  }

  // Cut-end rounding: remaining ink near the knockout that a disk of
  // radius r (u) cannot reach from inside the ink (a morphological opening).
  // Returns sample cells to knock out, so convex cut corners get radius r.
  function roundCutCells(loops, knock, size, r) {
    var S = sampleWindow(loops, knock, size, Math.ceil(r * size / GRID * SS) * 3 + 3);
    var w = S.w, h = S.h, grid = S.grid;
    var rs = r / S.pitch;
    var R = Math.ceil(rs);
    var offs = [];
    for (var dy = -R; dy <= R; dy++) for (var dx = -R; dx <= R; dx++) {
      if (dx * dx + dy * dy <= rs * rs) offs.push([dx, dy]);
    }
    var inkAt = function (x, y) {
      if (x < 0 || y < 0 || x >= w || y >= h) {
        var gx = S.ix0 + x, gy = S.iy0 + y;
        return gx >= 0 && gy >= 0 && gx < S.n && gy < S.n; // unknown: ink
      }
      return grid[y * w + x] === 1;
    };
    var centre = new Uint8Array(w * h);
    for (var y = 0; y < h; y++) for (var x = 0; x < w; x++) {
      if (grid[y * w + x] !== 1) continue;
      var ok = true;
      for (var i = 0; i < offs.length && ok; i++) ok = inkAt(x + offs[i][0], y + offs[i][1]);
      if (ok) centre[y * w + x] = 1;
    }
    var near = function (x, y) {
      for (var i = 0; i < offs.length; i++) {
        var xx = x + 2 * offs[i][0], yy = y + 2 * offs[i][1];
        if (xx >= 0 && yy >= 0 && xx < w && yy < h && grid[yy * w + xx] === 2) return true;
      }
      return false;
    };
    var cells = [];
    for (var y2 = 0; y2 < h; y2++) for (var x2 = 0; x2 < w; x2++) {
      if (grid[y2 * w + x2] !== 1) continue;
      var covered = false;
      for (var j = 0; j < offs.length && !covered; j++) {
        var cx = x2 + offs[j][0], cy = y2 + offs[j][1];
        if (cx < 0 || cy < 0 || cx >= w || cy >= h) { covered = true; break; }
        if (centre[cy * w + cx]) covered = true;
      }
      if (!covered && near(x2, y2)) cells.push([S.ix0 + x2, S.iy0 + y2]);
    }
    return { cells: cells, pitch: S.pitch };
  }

  // minArea (u², optional): a piece next to the knockout with less area is
  // a leftover fragment and is reported too.
  function slivers(loops, knock, size, minArea) {
    var S = sampleWindow(loops, knock, size, 3);
    var n = S.n, pitch = S.pitch, ix0 = S.ix0, iy0 = S.iy0, w = S.w, h = S.h;
    var grid = S.grid;
    if (w <= 0 || h <= 0) return { slivers: [], pitch: pitch };
    var seen = new Uint8Array(w * h);
    var out = [];
    var at = function (x, y) {
      if (x < 0 || y < 0 || x >= w || y >= h) return -1; // outside window
      return grid[y * w + x];
    };
    for (var s = 0; s < w * h; s++) {
      if (grid[s] !== 1 || seen[s]) continue;
      var stack = [s], cells = [], touchesKnock = false, core = false;
      var touchesWindow = false;
      seen[s] = 1;
      while (stack.length) {
        var cur = stack.pop();
        var cx = cur % w, cy = (cur - cx) / w;
        cells.push([ix0 + cx, iy0 + cy]);
        var allInk = true;
        var nb = [[cx + 1, cy], [cx - 1, cy], [cx, cy + 1], [cx, cy - 1]];
        for (var q = 0; q < 4; q++) {
          var v = at(nb[q][0], nb[q][1]);
          if (v === 2) touchesKnock = true;
          if (v === -1) {
            // The window edge inside the frame: unknown ink beyond it.
            var gxw = ix0 + nb[q][0], gyw = iy0 + nb[q][1];
            if (gxw >= 0 && gyw >= 0 && gxw < n && gyw < n) touchesWindow = true;
            else allInk = false;
          } else if (v !== 1) {
            allInk = false;
          }
          if (v === 1) {
            var ni = nb[q][1] * w + nb[q][0];
            if (!seen[ni]) { seen[ni] = 1; stack.push(ni); }
          }
        }
        if (allInk) core = true;
      }
      if (!touchesKnock || touchesWindow) continue;
      if (!core) out.push({ cells: cells, reason: 'sliver' });
      else if (minArea && cells.length * pitch * pitch < minArea) {
        out.push({ cells: cells, reason: 'fragment' });
      }
    }
    return { slivers: out, pitch: pitch };
  }

  // Sliver cells as rectangles (one run of cells per row), in u.
  function cellsToRects(cells, pitch) {
    var rows = {};
    cells.forEach(function (c) { (rows[c[1]] = rows[c[1]] || []).push(c[0]); });
    var rects = [];
    Object.keys(rows).forEach(function (k) {
      var xs = rows[k].sort(function (a, b) { return a - b; });
      var y = Number(k);
      var start = xs[0], prev = xs[0];
      for (var i = 1; i <= xs.length; i++) {
        if (i < xs.length && xs[i] === prev + 1) { prev = xs[i]; continue; }
        rects.push([start * pitch, y * pitch, (prev + 1) * pitch, (y + 1) * pitch]);
        if (i < xs.length) { start = xs[i]; prev = xs[i]; }
      }
    });
    return rects;
  }

  var api = { slivers: slivers, cellsToRects: cellsToRects, knockedInk: knockedInk,
              roundCutCells: roundCutCells, SAMPLES_PER_PX: SS };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.TopoModifierRaster = api;

})(typeof window !== 'undefined' ? window : globalThis);
