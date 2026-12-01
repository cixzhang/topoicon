/* TopoCore: the first-load runtime. Reads a model (container spec in
 * topology/encode_v3.py) and emits stored (exact) paths:
 *   TopoCore.svg(TopoCore.parse(bytes).icons.bell.variants.outline, {size: 20})
 * returns null for a variant without stored paths (build it with
 * TopoVariant or TopoRenderer). v3-decoder.js builds on this parser.
 * Browser global TopoCore, Node module.exports.
 */
(function (global) {
  'use strict';

  var MAGIC = [0x54, 0x50, 0x4F, 0x33]; // "TPO3"
  var VERSION = 3;
  var VERSION_EXACT = 4;   // v3 + per-master exact path data and axes (GR1)
  var VERSION_MORPHS = 5;  // v4 + per-variant morphs and point deltas (GR17)
  var COMMANDS = 'MmLlHhVvCcSsQqTtAaZz';
  var FLAG_SUBSET = 1;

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



  // Stored paths -> <svg>, the same markup as TopoRenderer.SVGIcon.

  var DEFAULT_INK = 'currentColor';
  var DEFAULT_SECONDARY = 'var(--icon-secondary, currentColor)';

  function escAttr(s) {
    return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;');
  }

  function escapeText(text) {
    return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function svg(variant, opts) {
    if (!variant || !variant.exact || !variant.exact.length) return null;
    var o = opts || {};
    var colors = o.colors || {};
    var ink = colors.ink || DEFAULT_INK;
    var secondary = colors.secondary || DEFAULT_SECONDARY;
    var grid = (variant.axes && variant.axes.size) || 24;
    var size = o.size === undefined ? grid : o.size;
    var a11y = (typeof o.title === 'string' && o.title)
      ? ' role="img"><title>' + escapeText(o.title) + '</title>'
      : ' aria-hidden="true" focusable="false">';
    var out = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + grid + ' ' + grid + '"'
      + ' width="' + size + '" height="' + size + '"' + a11y;
    for (var i = 0; i < variant.exact.length; i++) {
      var p = variant.exact[i];
      out += '<path d="' + escAttr(p.d) + '" fill="' + escAttr(p.role === 'secondary' ? secondary : ink) + '"'
        + (p.rule === 'evenodd' ? ' fill-rule="evenodd"' : '') + '/>';
    }
    return out + '</svg>';
  }

  var api = {
    parse: parse,
    isV3Bytes: isV3Bytes,
    svg: svg,
    VERBS: { line: VERB_LINE, quad: VERB_QUAD, cubic: VERB_CUBIC },
    // Internals exposed for QA (not part of the public API):
    _formatNumber: formatNumber
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.TopoCore = api;

})(typeof window !== 'undefined' ? window : globalThis);
