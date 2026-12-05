/*
 * rat-dots.js: redraws an image as a dot matrix on a canvas and animates it.
 * No dependencies. Exposes window.RatDots.
 *
 *   const ctl = RatDots.mount(elementOrCanvas, {
 *     src: '/images/rat-dots/lab-rat.webp',
 *     width: 660, height: 888,      // source size in px (read from the image if left out)
 *     base: 8, density: 10,         // cell = round(base * (1.6 - density * 0.1)), density 0..10
 *     cell: null,                   // or set the cell size (source px) directly
 *     minDot: 2.5,                  // smallest dot pitch in CSS px; small mounts get a coarser grid
 *     effect: 'wave',               // intro played once, when the canvas first scrolls into view; null for none
 *     shimmer: true,                // slow brightness ripple while idle
 *     blink: { box: [x0, y0, x1, y1], dark: 90 },  // dark dots inside box (source px) flash on now and then
 *     floor: 0.07,                  // opaque but dark pixels still get a small dim dot (0..1)
 *     bgCut: 14,                    // luminance under this (0..255) is treated as background
 *     color: '#ffffff',             // one color, [lowColor, highColor] blended by brightness, or 'source' (each dot keeps the art's color)
 *     sheen: false,                 // a light band sweeps across while idle (true, or { period, width } in ms / 0..1)
 *     background: null,             // null = transparent canvas, or any CSS color
 *     offset: null,                 // fn(dot, now) -> {dx, dy} in source px, for per-dot motion
 *     tail: null,                   // { amp, poly, path, dir? } in source px: idle tail sway
 *     label: 'RatLabs rat'          // aria-label for the canvas
 *   });
 *   ctl.play('wave'); ctl.redraw(); ctl.destroy(); ctl.ready.then(...)
 *
 *   RatDots.text(element, opts)   // redraws the element's own text, in its pixel font, as dots (one dot per font pixel)
 *   RatDots.image(img, opts)      // swaps an <img> for a dot matrix of the same size, in the image's own colors
 *
 * Behavior: devicePixelRatio aware, follows the container width, pauses when off screen
 * or when the tab is hidden, and draws a still frame under prefers-reduced-motion.
 */
(function (global) {
  'use strict';

  var reduceMQ = global.matchMedia ? global.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var clamp01 = function (v) { return v < 0 ? 0 : v > 1 ? 1 : v; };
  // ease with overshoot: the dot grows past full size, then settles
  var backOut = function (t) { var c = 1.9; return 1 + (c + 1) * Math.pow(t - 1, 3) + c * Math.pow(t - 1, 2); };
  var LEVELS = 48; // brightness steps; dots are batched into one path per step

  /* ---------- color ---------- */
  function parseColor(c) {
    if (Array.isArray(c) && typeof c[0] === 'number') return c;
    var m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(c).trim());
    if (!m) return [255, 255, 255];
    var h = m[1];
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  function makePalette(color) {
    var two = Array.isArray(color) && typeof color[0] !== 'number';
    var lo = parseColor(two ? color[0] : [0, 0, 0]);
    var hi = parseColor(two ? color[1] : (color || '#ffffff'));
    var out = [];
    for (var n = 0; n < LEVELS; n++) {
      var v = n / (LEVELS - 1);
      var g = Math.min(1, 0.25 + v * 0.85); // same brightness curve as the demo
      out.push('rgb(' + [0, 1, 2].map(function (k) { return Math.round(lo[k] + (hi[k] - lo[k]) * g); }).join(',') + ')');
    }
    return out;
  }

  /* ---------- intro effects ---------- */
  // Each returns { end, factor(dot, t) }: 0 = off, 1 = on, above 1 brightens.
  var EFFECTS = {
    wave: function (grid) {
      var span = grid.cols + grid.rows * 0.5;
      return {
        end: 1500,
        factor: function (p, t) {
          var local = clamp01((t - ((p.i + p.j * 0.5) / span) * 900) / 520);
          return local <= 0 ? 0 : backOut(local);
        }
      };
    }
  };

  /* ---------- tail sway ----------
   * `tail` = { amp, poly, path, dir? } in source px. poly bounds the tail, path runs root to tip.
   * Each dot inside poly gets its 0..1 position along the path and a sway direction (fixed `dir`,
   * or the path's local normal for a curled tail). The sway is a travelling sine wave, still at the
   * root and widest at the tip. It eases in over 400ms whenever it resumes (after the intro, or
   * after the instance was paused), so nothing jumps.
   */
  function makeTailOffset(tail) {
    if (!tail || !tail.path || !tail.poly) return null;
    var segs = [], len = 0;
    for (var n = 1; n < tail.path.length; n++) {
      var a = tail.path[n - 1], b = tail.path[n], l = Math.hypot(b[0] - a[0], b[1] - a[1]);
      segs.push({ ax: a[0], ay: a[1], dx: (b[0] - a[0]) / l, dy: (b[1] - a[1]) / l, l: l, s0: len });
      len += l;
    }
    function inPoly(x, y, poly) {
      var c = false;
      for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        var xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
        if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
      }
      return c;
    }
    function info(x, y) {
      if (!inPoly(x, y, tail.poly)) return false;
      var best = null;
      for (var k = 0; k < segs.length; k++) {
        var g = segs[k];
        var u = Math.max(0, Math.min(g.l, (x - g.ax) * g.dx + (y - g.ay) * g.dy));
        var d = Math.hypot(x - g.ax - g.dx * u, y - g.ay - g.dy * u);
        if (!best || d < best.d) best = { d: d, s: (g.s0 + u) / len, nx: tail.dir ? tail.dir[0] : -g.dy, ny: tail.dir ? tail.dir[1] : g.dx };
      }
      return best;
    }
    var amp = tail.amp || 10, period = tail.period || 1900, start = 0, last = -1e9;
    return function (p, now) {
      if (p.tail === undefined) p.tail = info(p.cx, p.cy); // cached per dot; a re-sample makes new dots
      if (!p.tail) return null;
      if (now - last > 100) start = now;
      last = now;
      var r = Math.min(1, (now - start) / 400), k = r * r * (3 - 2 * r);
      var t = p.tail, a = amp * k * Math.pow(t.s, 1.4) * Math.sin((now / period) * Math.PI * 2 - t.s * 5);
      return { dx: t.nx * a, dy: t.ny * a };
    };
  }

  /* ---------- shared frame ticker ---------- */
  var active = new Set();
  var rafId = 0;
  function tick(now) {
    rafId = 0;
    active.forEach(function (inst) { inst.frame(now); });
    if (active.size) rafId = global.requestAnimationFrame(tick);
  }
  function wake(inst) {
    active.add(inst);
    if (!rafId) rafId = global.requestAnimationFrame(tick);
  }
  function sleep(inst) { active.delete(inst); }

  /* ---------- one mounted matrix ---------- */
  function Instance(target, opts) {
    var o = this.o = Object.assign({
      density: 10, base: 7, cell: null, minDot: 2.5, effect: 'wave', shimmer: true, blink: null,
      floor: 0, bgCut: 0, color: '#ffffff', sheen: false, background: null, offset: null, tail: null, label: ''
    }, opts || {});
    if (!o.src) throw new Error('RatDots: src is required');

    var cv = target && target.tagName === 'CANVAS' ? target : document.createElement('canvas');
    if (cv !== target) target.appendChild(cv);
    cv.style.display = 'block';
    cv.style.width = '100%';
    cv.style.height = 'auto';
    if (o.label) { cv.setAttribute('role', 'img'); cv.setAttribute('aria-label', o.label); }
    if (o.width && o.height) cv.style.aspectRatio = o.width + ' / ' + o.height;
    this.cv = cv;
    this.ctx = cv.getContext('2d');
    this.source = o.color === 'source';
    this.palette = this.source ? null : makePalette(o.color);
    this.offset = o.offset || makeTailOffset(o.tail);
    this.visible = false;
    this.started = false; // intro has been triggered
    this.fx = null;
    this.blinkUntil = 0;
    this.nextBlink = 0;
    this.grid = null;

    var self = this;
    this.img = new Image();
    this.img.decoding = 'async';
    this.img.src = o.src;
    this.ready = this.img.decode().then(function () {
      o.width = o.width || self.img.naturalWidth;
      o.height = o.height || self.img.naturalHeight;
      cv.style.aspectRatio = o.width + ' / ' + o.height;
      self.resize();
      self.observe();
      return self;
    });
  }

  Instance.prototype.baseCell = function () {
    var o = this.o;
    return o.cell || Math.max(1, Math.round(o.base * (1.6 - o.density * 0.1)));
  };

  // Size the backing store to the CSS box times devicePixelRatio, and resample if the grid has to change.
  Instance.prototype.resize = function () {
    var o = this.o, cv = this.cv;
    var cssW = cv.clientWidth || cv.parentNode && cv.parentNode.clientWidth || o.width;
    var dpr = Math.min(global.devicePixelRatio || 1, 2);
    var w = Math.max(1, Math.round(cssW * dpr));
    var h = Math.max(1, Math.round(cssW * o.height / o.width * dpr));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    this.scale = w / o.width;                    // backing px per source px
    var cssScale = cssW / o.width;               // CSS px per source px
    var cell = Math.max(this.baseCell(), Math.ceil(o.minDot / cssScale));
    if (!this.grid || this.grid.cell !== cell) this.grid = this.sample(cell);
    this.redraw();
  };

  // Average the art into one brightness value per cell.
  Instance.prototype.sample = function (cell) {
    var o = this.o;
    var cols = Math.ceil(o.width / cell), rows = Math.ceil(o.height / cell);
    var off = document.createElement('canvas');
    off.width = cols; off.height = rows;
    var c = off.getContext('2d', { willReadFrequently: true });
    c.imageSmoothingEnabled = true; c.imageSmoothingQuality = 'high';
    c.drawImage(this.img, 0, 0, cols, rows);
    var d = c.getImageData(0, 0, cols, rows).data;
    var box = o.blink && o.blink.box, dark = o.blink && o.blink.dark != null ? o.blink.dark : 90;
    var dots = [];
    for (var j = 0; j < rows; j++) for (var i = 0; i < cols; i++) {
      var k = (j * cols + i) * 4;
      var lum = (0.299 * d[k] + 0.587 * d[k + 1] + 0.114 * d[k + 2]) * (d[k + 3] / 255);
      if (lum < o.bgCut) lum = 0;
      if (o.floor && d[k + 3] > 100) lum = Math.max(lum, o.floor * 255); // dark parts of the art stay as small dim dots
      var cx = (i + 0.5) * cell, cy = (j + 0.5) * cell;
      var eye = !!box && cx >= box[0] && cx <= box[2] && cy >= box[1] && cy <= box[3] && lum < dark;
      if (lum <= 0 && !eye && !(this.source && d[k + 3] > 50)) continue;
      var dot = { i: i, j: j, cx: cx, cy: cy, lum: lum / 255, eye: eye };
      if (this.source) {
        // Icons: size follows the shape (alpha), not brightness, and very dark colors are lifted
        // so dark logos still read on a dark page.
        var al = d[k + 3] / 255, lift = Math.max(0, 110 - lum / Math.max(al, 0.01)) * 0.8;
        if (al < 0.2) continue;
        dot.lum = 0.55 + 0.45 * al;
        dot.rgb = 'rgb(' + [0, 1, 2].map(function (q) { return Math.min(255, Math.round(d[k + q] + lift)); }).join(',') + ')';
      }
      dots.push(dot);
    }
    return { cell: cell, cols: cols, rows: rows, dots: dots };
  };

  Instance.prototype.draw = function (now, factor) {
    var o = this.o, ctx = this.ctx, cv = this.cv, g = this.grid;
    if (!g) return;
    if (o.background) { ctx.fillStyle = o.background; ctx.fillRect(0, 0, cv.width, cv.height); }
    else ctx.clearRect(0, 0, cv.width, cv.height);
    var s = this.scale, cs = g.cell * s;
    var blink = now < this.blinkUntil;
    var shimmer = o.shimmer && !factor && !reduceMQ.matches;
    var offset = this.offset;
    var sheen = o.sheen && !factor && !reduceMQ.matches ? o.sheen : null, band = 0, bw = 0;
    if (sheen) {
      // band center travels from just off the left edge to just off the right, then rests
      var per = sheen.period || 6000; bw = sheen.width || 0.12;
      band = ((now % per) / per) * (1 + 6 * bw) - 3 * bw;
    }
    var paths = new Array(LEVELS);
    for (var n = 0; n < g.dots.length; n++) {
      var p = g.dots[n];
      var lum = p.eye && blink ? 1 : p.lum;
      if (lum <= 0) continue;
      var f = factor ? factor(p) : 1;
      if (f <= 0) continue;
      var v = lum;
      if (f > 1) { v = Math.min(1, lum + (f - 1)); f = 1; }
      if (shimmer) f *= 0.86 + 0.14 * Math.sin(now / 520 - p.i * 0.22 + p.j * 0.12);
      if (sheen) { var near = 1 - Math.abs(p.cx / o.width - band) / bw; if (near > 0) v = Math.min(1, v + near * 0.55); }
      var r = cs * 0.46 * Math.pow(v, 0.35) * f; // diameter = 0.92 of the cell at full brightness
      if (r < 0.15) continue;
      var x = p.cx, y = p.cy;
      if (offset && !factor && !reduceMQ.matches) { var dxy = offset(p, now); if (dxy) { x += dxy.dx || 0; y += dxy.dy || 0; } }
      x *= s; y *= s;
      if (this.source) { ctx.fillStyle = p.rgb; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); continue; }
      var b = Math.round(v * (LEVELS - 1));
      var path = paths[b] || (paths[b] = new Path2D());
      path.moveTo(x + r, y);
      path.arc(x, y, r, 0, Math.PI * 2);
    }
    for (var L = 0; L < LEVELS; L++) if (paths[L]) { ctx.fillStyle = this.palette[L]; ctx.fill(paths[L]); }
  };

  // One animation frame. Returns nothing; decides by itself whether it still needs frames.
  Instance.prototype.frame = function (now) {
    var o = this.o;
    if (this.fx) {
      var t = now - this.t0, fx = this.fx;
      if (t < fx.end) { this.draw(now, function (p) { return fx.factor(p, t); }); return; }
      this.fx = null;
      this.nextBlink = now + 900;
    }
    if (o.blink && now > this.nextBlink) {
      this.blinkUntil = now + (o.blink.ms || 140);
      this.nextBlink = now + 2600 + Math.random() * 2400;
    }
    this.draw(now, null);
    if (!this.needsFrames()) sleep(this);
  };

  Instance.prototype.needsFrames = function () {
    if (reduceMQ.matches || !this.visible || document.hidden || !this.started) return false;
    return !!(this.fx || this.o.shimmer || this.o.sheen || this.o.blink || this.offset);
  };

  Instance.prototype.update = function () {
    if (this.needsFrames()) wake(this); else sleep(this);
  };

  // Still frame: blank before the intro has run, the full matrix otherwise.
  Instance.prototype.redraw = function () {
    if (!this.grid) return;
    var now = global.performance.now();
    if (this.fx) { var t = now - this.t0, fx = this.fx; this.draw(now, function (p) { return fx.factor(p, t); }); }
    else if (!this.started && this.o.effect && !reduceMQ.matches) this.draw(now, function () { return 0; });
    else this.draw(now, null);
  };

  Instance.prototype.play = function (name) {
    name = name || this.o.effect;
    this.started = true;
    var make = EFFECTS[name];
    this.fx = make && !reduceMQ.matches ? make(this.grid) : null;
    this.t0 = global.performance.now();
    this.redraw();
    this.update();
  };

  Instance.prototype.observe = function () {
    var self = this;
    var onView = function (visible) {
      self.visible = visible;
      if (visible && !self.started) self.play(self.o.effect); // intro runs once, on first view
      else self.update();
    };
    if ('IntersectionObserver' in global) {
      this.io = new IntersectionObserver(function (es) { onView(es[es.length - 1].isIntersecting); }, { threshold: 0.15 });
      this.io.observe(this.cv);
    } else onView(true);
    if ('ResizeObserver' in global) {
      var last = 0;
      this.ro = new ResizeObserver(function () {
        var w = self.cv.clientWidth;
        if (w && w !== last) { last = w; self.resize(); }
      });
      this.ro.observe(this.cv);
    } else global.addEventListener('resize', this._onResize = function () { self.resize(); });
    document.addEventListener('visibilitychange', this._onVis = function () { self.update(); });
    var onMotion = this._onMotion = function () { self.redraw(); self.update(); };
    if (reduceMQ.addEventListener) reduceMQ.addEventListener('change', onMotion);
  };

  Instance.prototype.destroy = function () {
    sleep(this);
    if (this.io) this.io.disconnect();
    if (this.ro) this.ro.disconnect();
    if (this._onResize) global.removeEventListener('resize', this._onResize);
    if (this._onVis) document.removeEventListener('visibilitychange', this._onVis);
    if (this._onMotion && reduceMQ.removeEventListener) reduceMQ.removeEventListener('change', this._onMotion);
  };


  /* ---------- text and icon helpers ---------- */

  // Draw the element's own text node(s) into a source canvas with one cell per font pixel.
  // Built for 8x8 pixel fonts like Press Start 2P: a glyph pixel is fontSize / 8.
  var K = 6; // source px per font pixel (divisible by 1, 2 and 3 for dotsPerPx)
  function textSource(text, cs, color) {
    var fs = parseFloat(cs.fontSize) || 16;
    var ls = cs.letterSpacing === 'normal' ? 0 : parseFloat(cs.letterSpacing) || 0;
    var gap = Math.round(ls / (fs / 8)) * K;          // letter spacing snapped to whole font pixels
    var c = document.createElement('canvas'), x = c.getContext('2d');
    var font = (8 * K) + 'px ' + cs.fontFamily;
    x.font = font;
    var m = x.measureText('M'), asc = Math.round((m.actualBoundingBoxAscent || 7 * K) / K) * K;
    var adv = Math.round(x.measureText('M').width / K) * K;
    var chars = Array.from(text);
    c.width = K * 2 + chars.length * adv + Math.max(0, chars.length - 1) * gap;
    c.height = K * 2 + asc + K;                          // pad, cap height, one row of descent room
    x.font = font; x.textBaseline = 'alphabetic';
    x.fillStyle = typeof color === 'function' ? color(x, c.width, c.height) : color; // ink can be a gradient
    chars.forEach(function (ch, n) { x.fillText(ch, K + n * (adv + gap), K + asc); });
    return { canvas: c, fontPx: fs / 8 };
  }

  function wrapBox(cls, w, h) {
    var span = document.createElement('span');
    span.className = cls;
    span.setAttribute('aria-hidden', 'true');
    span.style.cssText = 'display:inline-block;vertical-align:middle;flex:none;width:' + w + 'px;height:' + h + 'px';
    return span;
  }

  function mountText(el, opts) {
    opts = opts || {};
    // Only the element's own text nodes; child elements (badges etc.) stay as they are.
    var node = Array.prototype.find.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); });
    if (!node) return null;
    var text = node.textContent.trim();
    var sr = document.createElement('span');
    sr.className = 'rd-sr';
    sr.textContent = text;
    var cs = global.getComputedStyle(el);
    var holder = null, ctl = null, lastPx = 0;

    function build(replay) {
      var src = textSource(text, cs, opts.ink || '#bbbbbb');
      var per = opts.dotsPerPx || 1;                 // dots per font pixel: 2 gives a finer, denser matrix
      var cols = src.canvas.width / K, rows = src.canvas.height / K;
      var px = Math.max(src.fontPx, opts.minPx || 0);
      var avail = (opts.fitTo ? opts.fitTo(el) : el.parentNode.clientWidth) || 0;
      if (avail && cols * px > avail) px = Math.max(opts.floorPx || 1.5, avail / cols);
      px = Math.round(px * 4) / 4;
      if (px === lastPx && holder) return;
      lastPx = px;
      if (ctl) ctl.destroy();
      var box = wrapBox('rd-text', Math.round(cols * px), Math.round(rows * px));
      if (holder) holder.replaceWith(box); else node.replaceWith(sr, box);
      holder = box;
      ctl = global.RatDots.mount(box, Object.assign({ shimmer: true, effect: 'wave' }, opts, {
        src: src.canvas.toDataURL(), width: src.canvas.width, height: src.canvas.height,
        cell: K / per, minDot: 0, effect: replay ? opts.effect || 'wave' : null
      }));
    }
    build(true);
    var t = 0;
    global.addEventListener('resize', function () {
      clearTimeout(t);
      t = setTimeout(function () { cs = global.getComputedStyle(el); build(false); }, 200);
    });
    return { get control() { return ctl; } };
  }

  function mountImage(img, opts) {
    opts = opts || {};
    var cs = global.getComputedStyle(img);
    var w = parseFloat(cs.width) || img.width || 32, h = parseFloat(cs.height) || img.height || w;
    var box = wrapBox('rd-icon', w, h);
    box.style.borderRadius = cs.borderRadius;
    img.parentNode.insertBefore(box, img);
    img.style.display = 'none';
    return global.RatDots.mount(box, Object.assign({ color: 'source', shimmer: false, effect: 'wave' }, opts, {
      src: img.currentSrc || img.src, width: w * 8, height: h * 8
    }));
  }

  global.RatDots = {
    text: mountText,
    image: mountImage,
    effects: EFFECTS,
    mount: function (target, opts) {
      if (typeof target === 'string') target = document.querySelector(target);
      var inst = new Instance(target, opts);
      return {
        canvas: inst.cv,
        ready: inst.ready,
        play: function (name) { inst.ready.then(function () { inst.play(name); }); },
        redraw: function () { inst.redraw(); },
        destroy: function () { inst.destroy(); },
        _instance: inst
      };
    }
  };
})(window);
