/* TopoIcon v3 decoder — the "munched" binary format (EXPECTATIONS.md #22).
 *
 * v3 stores union contours as Bezier segments (line/quad/cubic + control
 * points) in a binary container (magic "TPO3"), instead of the resampled
 * polygons v1/v2 store. The decoder flattens each loop's curves (0.05u,
 * de Casteljau — the encoder's tolerance) and re-runs the
 * corner-preserving resample to the stored node count n, reproducing
 * the v1 loop geometry. Corners are the union of segment-join corners
 * (analytic tangents) and wide-stencil flatten corners (sustained
 * turns over +/- 3 grid steps): the flatten's ~0.1u edges turn 0.1u
 * quantization noise into false corners that starve the resample
 * (virus outline hole: 0.70u deviation before this fix), while joins
 * alone miss sharp bends inside a segment (pen-tool nib hole's quad
 * apexes: 0.55u). Everything downstream (renderer, animator) runs on
 * the decoded v1 shape, unchanged.
 *
 *   const parsed = TopoV3.parse(bytes);        // Uint8Array/ArrayBuffer
 *   const model = TopoV3.decodeModel(parsed);  // v1-shape whole model
 *   const icon = TopoV3.decodeIcon(parsed, iconData); // v1-shape icon
 *   TopoV3.decode(bytes) === decodeModel(parse(bytes)) (one-shot).
 *
 * decodeIcon is lazy: it flattens + resamples only the loops the icon
 * references (decoded loops are cached on the parsed model), so a
 * single-icon render never pays for the whole table. decodeModel is
 * eager (every loop) — use it for whole-model QA, not per-render.
 *
 * The binary format is specified in topology/encode_v3.py's module
 * docstring (the authoritative spec); this file implements the same
 * spec. The resample helpers below are ported from animator.js (which
 * ports src/topology.py); the flatten helpers mirror
 * topology._flatten_quad/_flatten_cubic. Duplication is deliberate:
 * like renderer.js and animator.js, this module is dependency-free.
 *
 * Dependency-free: no imports. Browser global TopoV3, Node module.exports.
 */
(function (global) {
  'use strict';

  var MAGIC = [0x54, 0x50, 0x4F, 0x33]; // "TPO3"
  var VERSION = 3;
  var VERSION_EXACT = 4;   // v3 + per-master exact path data and axes (GR1)
  var VERSION_MORPHS = 5;  // v4 + per-variant morphs and point deltas (GR17)
  var COMMANDS = 'MmLlHhVvCcSsQqTtAaZz';
  var FLAG_SUBSET = 1;
  var FLATTEN_TOL = 0.05;  // encoder's flatten tolerance, SVG units
  var CORNER_DEG = 30;     // corner threshold for the resample

  var BINDING = ['gap', 'hole', 'none', 'notch'];
  var DEATH_KIND = ['merge', 'hole', 'island', 'notch', 'gap'];
  var MODE = ['hole-wash', 'implied-closure', 'plate', 'mixed', 'new-region'];
  var WASH_CLASS = ['all-voids', 'some-voids', 'mixed', 'new-region'];
  var VERB_LINE = 0, VERB_QUAD = 1, VERB_CUBIC = 2;
  var ESCAPE = 0xFF;
  var DEATH_ESCAPE = 7;

  // ------------------------------------------------------------------
  // Binary reader
  // ------------------------------------------------------------------

  function Reader(bytes) {
    this.data = bytes;
    this.pos = 0;
  }

  Reader.prototype.eof = function () { return this.pos >= this.data.length; };

  Reader.prototype.remaining = function () {
    return this.data.length - this.pos;
  };

  Reader.prototype.u8 = function () {
    if (this.pos >= this.data.length) {
      throw new Error('unexpected end of v3 data');
    }
    return this.data[this.pos++];
  };

  Reader.prototype.raw = function (n) {
    if (this.pos + n > this.data.length) {
      throw new Error('unexpected end of v3 data');
    }
    var out = this.data.subarray(this.pos, this.pos + n);
    this.pos += n;
    return out;
  };

  Reader.prototype.uvarint = function () {
    var result = 0, shift = 0;
    for (;;) {
      var b = this.u8();
      result += (b & 0x7F) * Math.pow(2, shift);
      if (!(b & 0x80)) return result;
      shift += 7;
      if (shift > 53) throw new Error('uvarint too long');
    }
  };

  Reader.prototype.svarint = function () {
    var n = this.uvarint();
    return (n % 2 === 0) ? n / 2 : -((n - 1) / 2 + 1);
  };

  Reader.prototype.string = function () {
    var n = this.uvarint();
    var bytes = this.raw(n);
    // UTF-8 decode without TextDecoder (works in old browsers + Node).
    var out = '', i = 0;
    while (i < bytes.length) {
      var b0 = bytes[i++];
      if (b0 < 0x80) {
        out += String.fromCharCode(b0);
      } else if ((b0 & 0xE0) === 0xC0) {
        var b1 = bytes[i++];
        out += String.fromCharCode(((b0 & 0x1F) << 6) | (b1 & 0x3F));
      } else if ((b0 & 0xF0) === 0xE0) {
        var b1e = bytes[i++], b2e = bytes[i++];
        out += String.fromCharCode(((b0 & 0x0F) << 12)
          | ((b1e & 0x3F) << 6) | (b2e & 0x3F));
      } else {
        var b1f = bytes[i++], b2f = bytes[i++], b3f = bytes[i++];
        var cp = ((b0 & 0x07) << 18) | ((b1f & 0x3F) << 12)
          | ((b2f & 0x3F) << 6) | (b3f & 0x3F);
        cp -= 0x10000;
        out += String.fromCharCode(0xD800 + (cp >> 10),
                                   0xDC00 + (cp & 0x3FF));
      }
    }
    return out;
  };

  function isV3Bytes(input) {
    var bytes = null;
    if (input instanceof Uint8Array) bytes = input;
    else if (typeof ArrayBuffer !== 'undefined'
             && input instanceof ArrayBuffer) {
      bytes = new Uint8Array(input);
    }
    if (!bytes || bytes.length < 4) return false;
    for (var i = 0; i < 4; i++) {
      if (bytes[i] !== MAGIC[i]) return false;
    }
    return true;
  }

  function toUint8(input) {
    if (input instanceof Uint8Array) return input;
    if (typeof ArrayBuffer !== 'undefined' && input instanceof ArrayBuffer) {
      return new Uint8Array(input);
    }
    if (typeof Buffer !== 'undefined' && Buffer.isBuffer(input)) {
      return new Uint8Array(input.buffer, input.byteOffset, input.length);
    }
    throw new TypeError('expected a Uint8Array or ArrayBuffer');
  }

  // ------------------------------------------------------------------
  // Parsing (inverse of encode_v3.serialize_model)
  // ------------------------------------------------------------------

  function readEnum(r, table, strings) {
    var b = r.u8();
    if (b === ESCAPE) {
      var s = strings[r.uvarint()];
      return s === '' ? null : s;
    }
    if (b >= table.length) {
      throw new Error('enum byte ' + b + ' out of range');
    }
    return table[b];
  }

  function readLoop(r) {
    // Loop record, kept in INTEGER grid units (like the Python
    // parser): the delta accumulation is exact on integers, and the
    // single division by quant happens in flattenLoopWithEnds. Dividing
    // during the read accumulates float error, so the closing point
    // no longer equals the start and the flatten keeps a duplicated
    // closing vertex (aperture filled: 12 points instead of 11, and a
    // 1.74u JS/Python decode divergence).
    var n = r.uvarint();
    var segcount = r.uvarint();
    var verbs = [];
    var nVerbBytes = Math.ceil(segcount / 4);
    for (var i = 0; i < nVerbBytes; i++) {
      var b = r.u8();
      for (var k = 0; k < 4 && verbs.length < segcount; k++) {
        verbs.push((b >> (2 * k)) & 3);
      }
    }
    var x = r.svarint();
    var y = r.svarint();
    var start = [x, y];
    var segments = [];
    for (var s = 0; s < verbs.length; s++) {
      var verb = verbs[s];
      var npts = verb === VERB_LINE ? 1 : verb === VERB_QUAD ? 2
        : verb === VERB_CUBIC ? 3 : -1;
      if (npts < 0) throw new Error('unknown verb ' + verb + ' in v3 loop');
      var pts = [];
      for (var p = 0; p < npts; p++) {
        x += r.svarint();
        y += r.svarint();
        pts.push([x, y]);
      }
      segments.push([verb, pts]);
    }
    return { n: n, start: start, segments: segments };
  }

  // Exact path data: see topology/exact_path.py for the token stream.
  function formatNumber(mantissa, decimals) {
    var neg = mantissa < 0;
    var digits = String(Math.abs(mantissa));
    while (digits.length < decimals + 1) digits = '0' + digits;
    var text;
    if (decimals) {
      var whole = digits.slice(0, digits.length - decimals).replace(/^0+/, '');
      text = (whole || '0') + '.' + digits.slice(digits.length - decimals);
    } else {
      text = digits;
    }
    return (neg ? '-' : '') + text;
  }

  function readExactPath(r) {
    var count = r.uvarint();
    if (count === 0) return r.string();
    var parts = [];
    for (var t = 0; t < count - 1; t++) {
      var cmd = COMMANDS.charAt(r.uvarint());
      var n = r.uvarint();
      var nums = [];
      for (var k = 0; k < n; k++) {
        var v = r.svarint();
        var dec = ((v % 8) + 8) % 8;
        nums.push(formatNumber((v - dec) / 8, dec));
      }
      parts.push(cmd + nums.join(' '));
    }
    return parts.join('');
  }

  function readMaster(r, strings, version) {
    var surfaces = [];
    var nSurfaces = r.uvarint();
    for (var i = 0; i < nSurfaces; i++) {
      var outer = r.uvarint();
      var nHoles = r.uvarint();
      var holes = [];
      for (var h = 0; h < nHoles; h++) holes.push(r.uvarint());
      surfaces.push({ outer: outer, holes: holes, depth: r.uvarint() });
    }
    var critical = null;
    if (r.u8()) {
      var flags = r.u8();
      critical = {
        delta_max_u: (flags & 1) ? r.svarint() / 1000 : null,
        delta_vis_u: (flags & 2) ? r.svarint() / 1000 : null,
        delta_predicted_u: (flags & 4) ? r.svarint() / 1000 : null,
        delta_binding: readEnum(r, BINDING, strings),
        deaths: []
      };
      var nDeaths = r.uvarint();
      for (var d = 0; d < nDeaths; d++) {
        var b = r.u8();
        var kindIdx = b & 7;
        var kind = kindIdx === DEATH_ESCAPE
          ? strings[r.uvarint()] : DEATH_KIND[kindIdx];
        var surface = (b & 8) ? r.uvarint() : null;
        var hole = (b & 16) ? r.uvarint() : null;
        var sizePx = r.uvarint() / 100;
        critical.deaths.push([kind, surface, hole, sizePx]);
      }
    }
    var master = { surfaces: surfaces, critical: critical };
    if (version >= VERSION_EXACT) {
      var ext = r.u8();
      if (ext & 1) {
        var nPaths = r.uvarint();
        master.exact = [];
        for (var e = 0; e < nPaths; e++) {
          var pf = r.u8();
          var ep = { rule: (pf & 1) ? 'evenodd' : 'nonzero', d: readExactPath(r) };
          if (pf & 2) ep.role = 'secondary';
          master.exact.push(ep);
        }
      }
      if (ext & 2) {
        var weight = r.uvarint(), size = r.uvarint();
        master.axes = { weight: weight || null, size: size || null };
      }
      if (ext & 4) {
        var nRoles = r.uvarint();
        master.roles = [];
        for (var q = 0; q < nRoles; q++) master.roles.push(r.u8() ? 'secondary' : 'primary');
      }
      if (ext & 8) {
        master.morphs = [];
        for (var mi = 0, nm = r.uvarint(); mi < nm; mi++) {
          var mname = strings[r.uvarint()], params = {};
          for (var pi = 0, np = r.uvarint(); pi < np; pi++) params[strings[r.uvarint()]] = r.svarint() / 1000;
          master.morphs.push([mname, params]);
        }
      }
      if (ext & 16) master.delta = r.raw(r.uvarint());
    }
    return master;
  }

  function readColoring(r, strings, variants) {
    var base = strings[r.uvarint()];
    var mode = readEnum(r, MODE, strings);
    var washClass = readEnum(r, WASH_CLASS, strings);
    var ruleIdx = r.uvarint();
    var bestRule = ruleIdx ? strings[ruleIdx - 1] : null;
    var baseMaster = variants[base];
    if (!baseMaster || !Array.isArray(baseMaster.surfaces)) {
      throw new Error('duotone base "' + base + '" not decoded before its '
        + 'coloring (v3 requires masters before colorings within an icon)');
    }
    var h = 0;
    baseMaster.surfaces.forEach(function (s) { h += s.holes.length; });
    var bits = [];
    var nBytes = Math.ceil(h / 8);
    for (var i = 0; i < nBytes; i++) {
      var b = r.u8();
      for (var k = 0; k < 8 && bits.length < h; k++) {
        bits.push(!!(b & (1 << k)));
      }
    }
    var washGeometry = null;
    if (r.u8()) {
      var nLoops = r.uvarint();
      var loops = [];
      for (var l = 0; l < nLoops; l++) loops.push(r.uvarint());
      washGeometry = { loops: loops };
    }
    var coloring = { base: base, mode: mode, wash_class: washClass,
                     best_rule: bestRule, holes: bits,
                     wash_geometry: washGeometry };
    if (r.u8()) coloring.line_xor_rel = r.uvarint() / 10000;
    return coloring;
  }

  function parse(input) {
    var bytes = toUint8(input);
    var r = new Reader(bytes);
    var magic = r.raw(4);
    for (var i = 0; i < 4; i++) {
      if (magic[i] !== MAGIC[i]) throw new Error('not a v3 model (bad magic)');
    }
    var version = r.uvarint();
    if (version !== VERSION && version !== VERSION_EXACT && version !== VERSION_MORPHS) {
      throw new Error('unsupported v3 version ' + version);
    }
    var grid = r.uvarint();
    var quant = r.uvarint();
    var flags = r.uvarint();
    var nStrings = r.uvarint();
    var strings = [];
    for (var s = 0; s < nStrings; s++) strings.push(r.string());
    var sources = {};
    var nSources = r.uvarint();
    for (var k = 0; k < nSources; k++) {
      sources[strings[r.uvarint()]] = strings[r.uvarint()];
    }
    var subset = null;
    if (flags & FLAG_SUBSET) {
      subset = {
        source: strings[r.uvarint()],
        full_icons: r.uvarint(),
        icons_requested: r.uvarint(),
        icons_included: r.uvarint(),
        loops_included: r.uvarint(),
        loops_full: r.uvarint(),
        missing: []
      };
      var nMissing = r.uvarint();
      for (var m = 0; m < nMissing; m++) subset.missing.push(r.string());
    }
    var nLoops = r.uvarint();
    var loops = [];
    for (var l = 0; l < nLoops; l++) loops.push(readLoop(r));
    var nIcons = r.uvarint();
    var icons = {};
    for (var n = 0; n < nIcons; n++) {
      var name = r.string();
      var variants = {};
      var nVariants = r.uvarint();
      for (var v = 0; v < nVariants; v++) {
        var vname = strings[r.uvarint()];
        var kind = r.u8();
        if (kind === 0) variants[vname] = readMaster(r, strings, version);
        else if (kind === 1) {
          variants[vname] = readColoring(r, strings, variants);
        } else throw new Error('unknown variant kind ' + kind);
      }
      icons[name] = { variants: variants };
    }
    if (!r.eof()) {
      throw new Error('trailing ' + r.remaining() + ' bytes after v3 model');
    }
    var model = { format: 'topo-icon-model', version: 3, grid: grid,
                  quant: quant, sources: sources, loops: loops,
                  icons: icons, _decodedLoops: [] };
    if (subset) model.subset = subset;
    return model;
  }


  // ------------------------------------------------------------------
  // Curve flattening (mirrors topology._flatten_quad/_flatten_cubic:
  // de Casteljau subdivision until every control point is within tol
  // of its chord).
  // ------------------------------------------------------------------

  function flattenQuad(p0, p1, p2, tol, out) {
    var dx = p2[0] - p0[0], dy = p2[1] - p0[1];
    var ln2 = dx * dx + dy * dy;
    var dist;
    if (ln2 === 0) {
      dist = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
    } else {
      var t = Math.max(0, Math.min(1,
        ((p1[0] - p0[0]) * dx + (p1[1] - p0[1]) * dy) / ln2));
      dist = Math.hypot(p1[0] - (p0[0] + t * dx), p1[1] - (p0[1] + t * dy));
    }
    if (dist <= tol) {
      out.push([p2[0], p2[1]]);
      return;
    }
    var mx01 = [(p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2];
    var mx12 = [(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2];
    var mid = [(mx01[0] + mx12[0]) / 2, (mx01[1] + mx12[1]) / 2];
    flattenQuad(p0, mx01, mid, tol, out);
    flattenQuad(mid, mx12, p2, tol, out);
  }

  function flattenCubic(p0, p1, p2, p3, tol, out) {
    var dx = p3[0] - p0[0], dy = p3[1] - p0[1];
    var ln2 = dx * dx + dy * dy;
    function dist(px, py) {
      if (ln2 === 0) return Math.hypot(px - p0[0], py - p0[1]);
      var t = Math.max(0, Math.min(1,
        ((px - p0[0]) * dx + (py - p0[1]) * dy) / ln2));
      return Math.hypot(px - (p0[0] + t * dx), py - (p0[1] + t * dy));
    }
    if (Math.max(dist(p1[0], p1[1]), dist(p2[0], p2[1])) <= tol) {
      out.push([p3[0], p3[1]]);
      return;
    }
    var m01 = [(p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2];
    var m12 = [(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2];
    var m23 = [(p2[0] + p3[0]) / 2, (p2[1] + p3[1]) / 2];
    var m012 = [(m01[0] + m12[0]) / 2, (m01[1] + m12[1]) / 2];
    var m123 = [(m12[0] + m23[0]) / 2, (m12[1] + m23[1]) / 2];
    var mid = [(m012[0] + m123[0]) / 2, (m012[1] + m123[1]) / 2];
    flattenCubic(p0, m01, m012, mid, tol, out);
    flattenCubic(mid, m123, m23, p3, tol, out);
  }

  function flattenLoopWithEnds(loop, quant) {
    // Segments -> polygon (float SVG units) + the flatten index of
    // each segment's endpoint. Drops a duplicated closing point, like
    // flatten_contour; the closing join (last segment -> first) is
    // the start point, index 0. The record stores integer grid units;
    // the division by quant happens here, once per point (mirrors the
    // Python decoder's flatten_loop_segments_with_ends exactly).
    var q = quant || 10;
    var s0 = [loop.start[0] / q, loop.start[1] / q];
    var out = [[s0[0], s0[1]]];
    var ends = [];
    var cur = [s0[0], s0[1]];
    loop.segments.forEach(function (seg) {
      var verb = seg[0];
      var pts = seg[1].map(function (p) { return [p[0] / q, p[1] / q]; });
      if (verb === VERB_LINE) {
        out.push([pts[0][0], pts[0][1]]);
        cur = pts[0];
      } else if (verb === VERB_QUAD) {
        flattenQuad(cur, pts[0], pts[1], FLATTEN_TOL, out);
        cur = pts[1];
      } else {
        flattenCubic(cur, pts[0], pts[1], pts[2], FLATTEN_TOL, out);
        cur = pts[2];
      }
      ends.push(out.length - 1);
    });
    if (out.length > 1) {
      var f = out[0], l = out[out.length - 1];
      if (f[0] === l[0] && f[1] === l[1]) {
        out.pop();
        ends[ends.length - 1] = 0;
      }
    }
    return { poly: out, ends: ends };
  }

  function flattenLoop(loop, quant) {
    return flattenLoopWithEnds(loop, quant).poly;
  }

  // Segment tangents for corner detection (mirrors the Python
  // decoder's _seg_tangents / segment_join_corners). Corners are
  // detected at segment joins from the analytic tangents, NOT from
  // the flattened polygon: the flatten's ~0.1u edges turn 0.1u
  // quantization noise into >30-degree kinks at smooth curve joins
  // (the virus outline hole: 32 false corners on a circle, exactly n,
  // so the resample pinned all of them and starved the even
  // distribution — 0.70u deviation). Tangents from control points
  // ~1u apart keep the same noise to a few degrees.
  function segTangents(verb, startPt, pts) {
    function chord() {
      var e = pts[pts.length - 1];
      return [e[0] - startPt[0], e[1] - startPt[1]];
    }
    function nonzero(t) { return t[0] !== 0 || t[1] !== 0; }
    var st, et;
    if (verb === VERB_LINE) {
      st = chord(); et = st;
    } else if (verb === VERB_QUAD) {
      st = [pts[0][0] - startPt[0], pts[0][1] - startPt[1]];
      if (!nonzero(st)) st = chord();
      et = [pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]];
      if (!nonzero(et)) et = chord();
    } else {
      st = [pts[0][0] - startPt[0], pts[0][1] - startPt[1]];
      if (!nonzero(st)) {
        st = [pts[1][0] - startPt[0], pts[1][1] - startPt[1]];
      }
      if (!nonzero(st)) st = chord();
      et = [pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]];
      if (!nonzero(et)) {
        et = [pts[2][0] - pts[0][0], pts[2][1] - pts[0][1]];
      }
      if (!nonzero(et)) et = chord();
    }
    if (!nonzero(st) || !nonzero(et)) return null;
    return [st, et];
  }

  function segmentJoinCorners(loop, ends, thresholdDeg) {
    var segs = loop.segments, m = segs.length;
    if (m < 2) return [];
    var tang = [];
    var cur = loop.start;
    for (var k = 0; k < m; k++) {
      tang.push(segTangents(segs[k][0], cur, segs[k][1]));
      cur = segs[k][1][segs[k][1].length - 1];
    }
    var out = [];
    for (var j = 0; j < m; j++) {
      var nxt = (j + 1) % m;
      var tEnd = tang[j] ? tang[j][1] : null;
      var tStart = tang[nxt] ? tang[nxt][0] : null;
      if (!tEnd || !tStart) continue;
      var l1 = Math.hypot(tEnd[0], tEnd[1]);
      var l2 = Math.hypot(tStart[0], tStart[1]);
      if (l1 === 0 || l2 === 0) continue;
      var cos = Math.max(-1, Math.min(1,
        (tEnd[0] * tStart[0] + tEnd[1] * tStart[1]) / (l1 * l2)));
      if (Math.acos(cos) * 180 / Math.PI > thresholdDeg) {
        out.push(ends[j]);
      }
    }
    out.sort(function (a, b) { return a - b; });
    var dedup = [];
    for (var i = 0; i < out.length; i++) {
      if (i === 0 || out[i] !== out[i - 1]) dedup.push(out[i]);
    }
    return dedup;
  }

  // ------------------------------------------------------------------
  // Resampling (ported from animator.js, which ports src/topology.py)
  // ------------------------------------------------------------------

  function segLengths(poly) {
    var out = [];
    for (var i = 0; i < poly.length; i++) {
      var a = poly[i], b = poly[(i + 1) % poly.length];
      out.push(Math.hypot(b[0] - a[0], b[1] - a[1]));
    }
    return out;
  }

  // lens/total: optional, precomputed by callers that sample one polygon often.
  function pointOnPoly(poly, s, lens, total) {
    if (!lens) {
      lens = segLengths(poly);
      total = lens.reduce(function (a, b) { return a + b; }, 0);
    }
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
        t = 0;
        d2 = (pt[0] - a[0]) * (pt[0] - a[0])
          + (pt[1] - a[1]) * (pt[1] - a[1]);
      } else {
        t = Math.max(0, Math.min(1,
          ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / ln2));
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
      var cos = Math.max(-1, Math.min(1,
        (v1x * v2x + v1y * v2y) / (l1 * l2)));
      if (Math.acos(cos) * 180 / Math.PI > thresholdDeg) out.push(i);
    }
    return out;
  }

  function resampleClosed(poly, n, startPt) {
    var lens = segLengths(poly);
    var total = lens.reduce(function (a, b) { return a + b; }, 0);
    var s0 = nearestArclength(poly, startPt);
    var out = [];
    for (var k = 0; k < n; k++) {
      out.push(pointOnPoly(poly, s0 + k * total / n, lens, total));
    }
    return out;
  }

  // Allocate node counts per corner-to-corner run so the resampled nodes
  // stay uniformly spaced by arclength. Ported from animator.js
  // allocateIntervals (2026-11-24): largest remainder against the ideal
  // interval counts m[j] = n * runLen[j] / total, with a 0.75x-step guard
  // that refuses an extra interval when it would push a run's gap below
  // 0.75x the nominal step. The old rule (1 + floor((n - k) *
  // runLen / total)) over-allocated short runs by ~1 interval.
  function allocateIntervals(runLen, total, n) {
    var k = runLen.length;
    var m = runLen.map(function (rl) { return n * rl / total; });
    var alloc = m.map(function (mj) { return Math.max(1, Math.floor(mj)); });
    var sum = alloc.reduce(function (a, b) { return a + b; }, 0);
    var order = [];
    for (var i = 0; i < k; i++) order.push(i);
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
      if (worst < 0) break;
      alloc[worst]--; sum--;
    }
    return alloc;
  }

  function resampleClosedCornersWith(poly, n, startPt, corners) {
    if (!corners.length || corners.length > n) {
      return resampleClosed(poly, n, startPt);
    }
    var lens = segLengths(poly);
    var totalLen = lens.reduce(function (a, b) { return a + b; }, 0);
    var acc = [0];
    for (var i = 0; i < lens.length; i++) acc.push(acc[i] + lens[i]);
    var total = acc[acc.length - 1];
    var k = corners.length;
    var cS = corners.map(function (idx) { return acc[idx]; });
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
        sampled.push([((s % total) + total) % total, pointOnPoly(poly, s, lens, totalLen)]);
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

  function resampleClosedCorners(poly, n, startPt, thresholdDeg) {
    // Flatten-based corners (the v1 behaviour); kept for callers that
    // resample an already-flattened polygon. The v3 loop decoder uses
    // segment-join corners instead (see segmentJoinCorners).
    return resampleClosedCornersWith(poly, n, startPt,
                                     cornerIndices(poly, thresholdDeg));
  }

  function topCenterStart(poly) {
    var xs = poly.map(function (p) { return p[0]; });
    var ys = poly.map(function (p) { return p[1]; });
    var cx = (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2;
    var minY = Math.min.apply(null, ys);
    return pointOnPoly(poly, nearestArclength(poly, [cx, minY]));
  }

  function stencilCorners(poly, lens, total, d, thresholdDeg) {
    // Flatten indices where the polygon turns sharply, measured over
    // a fixed arc-length stencil (+/- d) instead of adjacent edges.
    // (Mirrors the Python decoder's stencil_corners.) Adjacent-edge
    // angles read quantization wiggles as corners; the stencil
    // measures the SUSTAINED turn, so true corners (quad apexes,
    // kinked joins) still register while wiggles and smooth curves
    // stay below threshold. d is 3 grid steps (0.3u at quant=10).
    var m = poly.length;
    if (m < 3 || total <= 0) return [];
    d = Math.min(d, total / 4);
    if (d <= 0) return [];
    var acc = [0];
    for (var i = 0; i < lens.length; i++) acc.push(acc[i] + lens[i]);
    function pointAt(s) {
      s = ((s % total) + total) % total;
      var lo = 0, hi = m;
      while (lo < hi) {
        var mid = (lo + hi + 1) >> 1;
        if (acc[mid] <= s) lo = mid; else hi = mid - 1;
      }
      var j = Math.min(lo, m - 1);
      var segLen = acc[j + 1] - acc[j];
      var t = segLen === 0 ? 0 : (s - acc[j]) / segLen;
      var a = poly[j], b = poly[(j + 1) % m];
      return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];
    }
    var out = [];
    for (var k = 0; k < m; k++) {
      var s = acc[k];
      var behind = pointAt(s - d), ahead = pointAt(s + d);
      var p = poly[k];
      var v1x = p[0] - behind[0], v1y = p[1] - behind[1];
      var v2x = ahead[0] - p[0], v2y = ahead[1] - p[1];
      var l1 = Math.hypot(v1x, v1y), l2 = Math.hypot(v2x, v2y);
      if (l1 === 0 || l2 === 0) continue;
      var cos = Math.max(-1, Math.min(1,
        (v1x * v2x + v1y * v2y) / (l1 * l2)));
      if (Math.acos(cos) * 180 / Math.PI > thresholdDeg) out.push(k);
    }
    return out;
  }

  function decodeLoopRecord(loop, quant) {
    // One loop record -> resampled point list (v1 shape), rounded to
    // 2 decimals like the v1 encoder. Degenerate polygons (zero
    // arclength) return n copies of the single point. Corners are the
    // union of segment-join corners (analytic tangents — robust to
    // quantization noise) and wide-stencil flatten corners (sustained
    // turns over +/- 3 grid steps — catches sharp bends inside a
    // segment, like the pen-tool nib hole's quad apexes).
    var q = quant || 10;
    var flat = flattenLoopWithEnds(loop, q);
    var poly = flat.poly;
    var n = loop.n;
    if (poly.length < 3) {
      return poly.map(function (p) {
        return [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100];
      });
    }
    var lens = segLengths(poly);
    var total = lens.reduce(function (a, b) { return a + b; }, 0);
    if (total <= 0) {
      var pt = [Math.round(poly[0][0] * 100) / 100,
                Math.round(poly[0][1] * 100) / 100];
      var out = [];
      for (var i = 0; i < n; i++) out.push([pt[0], pt[1]]);
      return out;
    }
    var start = topCenterStart(poly);
    var joinCorners = segmentJoinCorners(loop, flat.ends, CORNER_DEG);
    var stencil = stencilCorners(poly, lens, total, 3 / q, CORNER_DEG);
    var cornerSet = {};
    joinCorners.concat(stencil).forEach(function (c) {
      cornerSet[c] = true;
    });
    var corners = Object.keys(cornerSet).map(Number).sort(function (a, b) {
      return a - b;
    });
    var rs = resampleClosedCornersWith(poly, n, start, corners);
    return rs.map(function (p) {
      return [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100];
    });
  }

  // ------------------------------------------------------------------
  // Model / icon decoding (-> v1 shape, like renderer.decodeModel)
  // ------------------------------------------------------------------

  function expandCritical(critical) {
    // Compact deaths [kind, surface, hole, size_px] -> v1 dict form
    // (mirrors renderer.js decodeCritical).
    if (!critical) return null;
    var deaths = critical.deaths;
    if (!Array.isArray(deaths) || !deaths.length
        || !Array.isArray(deaths[0])) {
      return critical;
    }
    var out = {};
    Object.keys(critical).forEach(function (k) {
      if (k !== 'deaths') out[k] = critical[k];
    });
    out.deaths = deaths.map(function (d) {
      var e = { kind: d[0], size_px: d[3] };
      if (typeof d[1] === 'number') e.surface = d[1];
      if (typeof d[2] === 'number') e.hole = d[2];
      return e;
    });
    return out;
  }

  function resolveLoop(parsed, ref) {
    var cache = parsed._decodedLoops;
    if (!cache[ref]) {
      var record = parsed.loops[ref];
      if (!record) {
        throw new RangeError('loop table entry ' + ref + ' does not exist '
          + '(table has ' + parsed.loops.length + ' entries)');
      }
      cache[ref] = decodeLoopRecord(record, parsed.quant || 10);
    }
    // Fresh copy: callers (the renderer) may mutate loops.
    return cache[ref].map(function (p) { return [p[0], p[1]]; });
  }

  function decodeMasterV3(parsed, master) {
    return {
      surfaces: master.surfaces.map(function (s, i) {
        return { outer: resolveLoop(parsed, s.outer),
                 holes: s.holes.map(function (h) {
                   return resolveLoop(parsed, h);
                 }),
                 depth: s.depth, role: (master.roles && master.roles[i]) || undefined };
      }),
      critical: expandCritical(master.critical || null),
      exact: master.exact,
      axes: master.axes,
      morphs: master.morphs,
      delta: master.delta
    };
  }

  function decodeColoringV3(parsed, coloring) {
    if (!coloring) return coloring;
    var wg = coloring.wash_geometry;
    if (!wg || !wg.loops || !wg.loops.length) return coloring;
    var out = {};
    Object.keys(coloring).forEach(function (k) { out[k] = coloring[k]; });
    out.wash_geometry = {
      loops: wg.loops.map(function (ref) {
        return resolveLoop(parsed, ref);
      })
    };
    return out;
  }

  function decodeIcon(parsed, icon) {
    // One icon's data ({variants} or a bare variants map) -> v1 shape.
    // Lazy: only the referenced loops are flattened + resampled.
    if (!parsed || parsed.version !== 3 || !Array.isArray(parsed.loops)) {
      throw new TypeError('decodeIcon needs a parsed v3 model '
        + '(TopoV3.parse) as its first argument');
    }
    var variants = icon.variants || icon;
    var out = {};
    Object.keys(variants).forEach(function (name) {
      var v = variants[name];
      out[name] = (v && Array.isArray(v.surfaces))
        ? decodeMasterV3(parsed, v)
        : decodeColoringV3(parsed, v);
    });
    return icon.variants ? { variants: out } : out;
  }

  function decodeModel(parsed, options) {
    // Whole-model decode: parsed v3 -> v1 shape (fresh object,
    // version 1, no loop table). Eager by default: every loop is
    // decoded. With {lazy: true} an icon is decoded the first time it is
    // read (model.icons[name]), so a page pays only for the icons it
    // renders; Object.keys(model.icons) still lists every icon.
    if (!parsed || parsed.version !== 3 || !Array.isArray(parsed.loops)) {
      throw new TypeError('decodeModel needs a parsed v3 model '
        + '(TopoV3.parse) as its first argument');
    }
    var lazy = !!(options && options.lazy);
    var icons = {};
    Object.keys(parsed.icons || {}).forEach(function (name) {
      if (!lazy) {
        icons[name] = decodeIcon(parsed, parsed.icons[name]);
        return;
      }
      Object.defineProperty(icons, name, {
        enumerable: true, configurable: true,
        get: function () {
          var icon = decodeIcon(parsed, parsed.icons[name]);
          Object.defineProperty(icons, name, { value: icon, enumerable: true,
                                               configurable: true, writable: true });
          return icon;
        }
      });
    });
    var out = { format: parsed.format || 'topo-icon-model', version: 1,
                grid: parsed.grid || 24, icons: icons };
    if (parsed.sources) {
      out.sources = parsed.sources;
      // GR15: per-icon value axes ("axes:<icon>" -> JSON).
      Object.keys(parsed.sources).forEach(function (key) {
        if (key.indexOf('axes:') !== 0) return;
        var name = key.slice(5);
        if (!(name in icons)) return;
        var axes = JSON.parse(parsed.sources[key]);
        if (lazy) {
          var get = Object.getOwnPropertyDescriptor(icons, name).get;
          Object.defineProperty(icons, name, { enumerable: true, configurable: true,
            get: function () { var icon = get(); icon.axes = axes; return icon; } });
        } else {
          icons[name].axes = axes;
        }
      });
    }
    return out;
  }

  function decode(input) {
    // One-shot: bytes -> v1-shape model.
    return decodeModel(parse(input));
  }

  // ------------------------------------------------------------------
  // Exports
  // ------------------------------------------------------------------

  var api = {
    parse: parse,
    decode: decode,
    decodeModel: decodeModel,
    decodeIcon: decodeIcon,
    isV3Bytes: isV3Bytes,
    // Internals exposed for QA (not part of the public API):
    _decodeLoopRecord: decodeLoopRecord,
    _flattenLoop: flattenLoop,
    _flattenLoopWithEnds: flattenLoopWithEnds,
    _segmentJoinCorners: segmentJoinCorners,
    _stencilCorners: stencilCorners,
    _resampleClosedCorners: resampleClosedCorners,
    _resampleClosedCornersWith: resampleClosedCornersWith,
    _pointOnPoly: pointOnPoly,
    _allocateIntervals: allocateIntervals,
    _topCenterStart: topCenterStart,
    _expandCritical: expandCritical,
    _formatNumber: formatNumber
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.TopoV3 = api;

})(typeof window !== 'undefined' ? window : globalThis);
