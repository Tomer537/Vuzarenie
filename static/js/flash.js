/* Подключается в base.html с defer. Разметка — templates/components/_flash.html; размеры — у места (base.css, pages.css).
   Эталон: docs/redesign-v5/PROMPT.md, 4.1 (код проверен в preview-v5.html). */
/* Вспышка «озарение»: логотип, разрезанный на шесть лучей, луч = тип Холланда.
   В покое лучи серые (--flash-stub), выбранный плавно наливается цветом типа (меняется только прозрачность). */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var LOGO_D = "M6932 10478 c-287 -720 -433 -1088 -658 -1668 -304 -781 -463 -1179 -511 -1278 -54 -111 -132 -201 -207 -239 -68 -35 -181 -43 -257 -18 -68 22 -130 57 -194 109 -49 40 -234 201 -656 572 -186 164 -477 417 -919 799 -58 50 -236 203 -396 341 -160 137 -349 299 -419 359 -139 119 -178 147 -129 94 137 -151 1014 -1152 1329 -1518 248 -289 262 -306 504 -595 276 -330 296 -364 296 -496 0 -66 -5 -96 -22 -132 -43 -94 -143 -168 -293 -216 -36 -12 -182 -48 -325 -81 -396 -91 -1189 -270 -1575 -356 -190 -43 -543 -122 -785 -177 -242 -54 -487 -109 -545 -121 -58 -12 -98 -23 -88 -25 21 -4 421 35 1723 167 936 96 1627 161 1703 161 100 0 192 -19 260 -54 62 -31 127 -102 160 -174 34 -74 41 -196 18 -297 -20 -83 -35 -117 -431 -985 -146 -319 -468 -990 -744 -1550 -60 -123 -109 -225 -108 -227 2 -1 60 70 130 160 69 89 154 198 189 242 34 44 190 244 347 445 157 201 346 442 420 535 383 481 913 1094 1008 1166 163 124 346 142 526 53 29 -13 232 -156 452 -315 868 -630 1786 -1281 2720 -1927 285 -198 893 -636 1500 -1082 138 -101 324 -237 415 -303 91 -67 232 -170 313 -230 82 -60 151 -107 153 -104 4 4 -1000 998 -1366 1352 -471 455 -1752 1636 -2490 2295 -352 315 -456 407 -635 562 -99 85 -201 178 -227 205 -59 64 -88 122 -95 187 -4 41 -1 61 15 93 12 22 36 53 54 68 74 63 146 85 988 303 341 89 1142 301 1620 429 278 74 631 168 785 208 154 41 399 106 545 145 146 38 311 82 368 96 56 15 101 28 99 31 -4 4 -783 -99 -1602 -212 -220 -31 -616 -82 -880 -115 -744 -93 -1653 -213 -1977 -260 -146 -22 -297 -5 -401 43 -149 69 -236 227 -237 428 0 97 15 180 101 568 84 377 140 642 260 1216 119 568 159 758 214 1010 108 497 184 859 181 862 -2 2 -103 -245 -224 -549z"; // атрибут d пути из static/img/logo.svg, целиком
  var LOGO_T = "translate(0,1254) scale(0.1,-0.1)"; // как у <g id="mark"> в logo.svg
  var C = { x: 576, y: 612 }; // центр ядра, координаты viewBox 0 0 1254 1254 (ось y вниз)
  // По часовой, как шестиугольник Холланда R-I-A-S-E-C. a — угол луча в градусах, l — длина луча от центра.
  var TYPES = [
    { k: "realistic", a: -73, l: 474 },
    { k: "investigative", a: -11, l: 578 },
    { k: "artistic", a: 39, l: 774 },
    { k: "social", a: 121, l: 408 },
    { k: "enterprising", a: 173, l: 464 },
    { k: "conventional", a: 225, l: 446 }
  ];
  TYPES.forEach(function (t, i) { // границы сектора — середины между соседними лучами
    var p = TYPES[(i + 5) % 6], n = TYPES[(i + 1) % 6];
    var pa = p.a > t.a ? p.a - 360 : p.a, na = n.a < t.a ? n.a + 360 : n.a;
    t.from = (t.a + pa) / 2; t.to = (t.a + na) / 2;
  });
  var RM = matchMedia("(prefers-reduced-motion: reduce)"), uid = 0;

  function el(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function pt(a, r) { a = a * Math.PI / 180; return (C.x + Math.cos(a) * r).toFixed(1) + "," + (C.y + Math.sin(a) * r).toFixed(1); }
  function logoPath(parent, attrs) { attrs.d = LOGO_D; attrs.transform = LOGO_T; return el("path", attrs, parent); }
  function ease(x) { return -(Math.cos(Math.PI * x) - 1) / 2; }
  function tween(ray, to, dur, delay) {
    var token = ++ray.token, from = ray.v, t0 = null;
    function step(ts) {
      if (ray.token !== token) return; // пришла новая команда — эта анимация больше не нужна
      if (t0 === null) t0 = ts + delay;
      var x = Math.min(1, Math.max(0, (ts - t0) / dur));
      ray.v = from + (to - from) * ease(x);
      ray.col.style.opacity = ray.v;
      if (x < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function build(svg) {
    svg.textContent = ""; // убираем запасной серый логотип (вид без JS)
    svg.setAttribute("viewBox", "-40 -40 1334 1334");
    var id = "vzf" + (uid++), defs = el("defs", {}, svg), rays = {};
    // ядро под лучами: закрывает тонкие швы между секторами
    var cc = el("clipPath", { id: id + "core" }, defs);
    el("circle", { cx: C.x, cy: C.y, r: 130 }, cc);
    logoPath(el("g", { "clip-path": "url(#" + id + "core)" }, svg), { style: "fill:var(--flash-under)" });
    // градиент задаётся в координатах пути логотипа (масштаб 0.1, ось y вверх)
    function grad(gid, t, col, core) {
      var g = el("radialGradient", { id: gid, gradientUnits: "userSpaceOnUse", cx: C.x * 10, cy: (1254 - C.y) * 10, r: t.l * 10 }, defs);
      [[0, core], [70 / t.l, core], [0.58, col], [1, col]].forEach(function (s) {
        el("stop", { offset: s[0] }, g).style.stopColor = s[1];
      });
    }
    TYPES.forEach(function (t) {
      var cp = el("clipPath", { id: id + "c" + t.k }, defs);
      el("polygon", { points: C.x + "," + C.y + " " + pt(t.from, 2400) + " " + pt(t.a, 2400) + " " + pt(t.to, 2400) }, cp);
      grad(id + "s" + t.k, t, "var(--flash-stub)", "var(--flash-stub-core)");
      grad(id + "g" + t.k, t, "var(--c-" + t.k + ")", "var(--c-" + t.k + "-core)");
      var wrap = el("g", { "clip-path": "url(#" + id + "c" + t.k + ")" }, svg); // клип на <g>: у path свой transform
      logoPath(wrap, { style: "fill:url(#" + id + "s" + t.k + ")" });
      var col = logoPath(wrap, { style: "fill:url(#" + id + "g" + t.k + ")" });
      col.style.opacity = 0;
      rays[t.k] = { col: col, v: 0, token: 0 };
    });
    // set("investigative", true | false | 0..1, задержка в мс, без анимации)
    return function set(k, to, delay, instant) {
      var r = rays[k];
      if (!r) return;
      to = to === true ? 1 : to === false ? 0 : Math.max(0, Math.min(1, +to || 0));
      if (instant || RM.matches) { r.token++; r.v = to; r.col.style.opacity = to; return; }
      tween(r, to, to >= r.v ? 1100 : 700, delay || 0);
    };
  }

  function levels(svg) { // data-lit="investigative social" (1) и/или data-levels='{"social":0.5}'
    var out = {};
    (svg.dataset.lit || "").split(/\s+/).forEach(function (k) { if (k) out[k] = 1; });
    if (svg.dataset.levels) { try { var o = JSON.parse(svg.dataset.levels); for (var k in o) out[k] = o[k]; } catch (e) {} }
    return out;
  }
  function play(svg, set) { // лучи загораются по очереди: data-order, data-start (мс), data-step (мс)
    var lv = levels(svg), i = 0;
    var order = svg.dataset.order ? svg.dataset.order.split(/\s+/) : TYPES.map(function (t) { return t.k; });
    var start = +(svg.dataset.start || 300), step = +(svg.dataset.step || 350);
    order.forEach(function (k) { if (lv[k]) { set(k, lv[k], start + i * step); i++; } });
  }
  function init(svg) {
    if (svg.vzFlash) return svg.vzFlash;
    var set = build(svg), mode = svg.dataset.play || "instant";
    svg.vzFlash = set;
    if (mode === "load") play(svg, set);
    else if (mode === "view" && "IntersectionObserver" in window) {
      new IntersectionObserver(function (es, o) {
        if (!es[0].isIntersecting) return;
        o.disconnect(); play(svg, set);
        // Отметка на svg, а не только событие: скрипт, подключённый позже (result.js), увидит, что вспышка уже загорелась
        svg.dataset.played = String(performance.now());
        svg.dispatchEvent(new CustomEvent("flash:play", { bubbles: true }));
      }, { threshold: 0.35 }).observe(svg);
    } else { var lv = levels(svg); for (var k in lv) set(k, lv[k], 0, true); }
    return set;
  }
  window.vzFlash = init;
  function all() { document.querySelectorAll("svg[data-flash]").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", all); else all();
})();
