/* Абзац проявляется при прокрутке (docs/redesign-v5/PROMPT.md, 4.3): серое продолжение крупного абзаца
   (.lightup .g) по словам загорается чернилами, пока страницу прокручивают. Слова — <span class="w">, пробелы
   остаются текстом, поэтому скринридер читает обычную фразу. Без JS продолжение просто серое.
   p = clamp((0.62·высота окна − верх .g) / (0.34·высота окна), 0, 1); первые round(p·N) слов получают .on. */
(function () {
  "use strict";
  var groups = [];

  function split(g) {
    var words = [];
    Array.prototype.slice.call(g.childNodes).forEach(function (node) {
      if (node.nodeType !== 3) return; // только текстовые узлы; вложенные элементы оставляем как есть
      var frag = document.createDocumentFragment();
      node.textContent.split(/(\s+)/).forEach(function (part) {
        if (!part) return;
        if (/^\s+$/.test(part)) { frag.appendChild(document.createTextNode(part)); return; }
        var w = document.createElement("span");
        w.className = "w";
        w.textContent = part;
        frag.appendChild(w);
        words.push(w);
      });
      g.replaceChild(frag, node);
    });
    return words;
  }

  function update() {
    var vh = window.innerHeight;
    groups.forEach(function (r) {
      var top = r.el.getBoundingClientRect().top;
      var p = Math.max(0, Math.min(1, (vh * 0.62 - top) / (vh * 0.34)));
      var n = Math.round(p * r.words.length);
      r.words.forEach(function (w, i) { w.classList.toggle("on", i < n); });
    });
  }

  var queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () { queued = false; update(); });
  }

  // Можно вызвать снова, когда абзац подменили (страница вуза после сохранения баллов): window.navLightup()
  var listening = false;
  function init() {
    groups = groups.filter(function (r) { return r.el.isConnected; });
    document.querySelectorAll(".lightup .g").forEach(function (g) {
      if (g.dataset.lightup) return;
      g.dataset.lightup = "1";
      groups.push({ el: g, words: split(g) });
    });
    if (!groups.length) return;
    if (!listening) {
      listening = true;
      window.addEventListener("scroll", schedule, { passive: true });
      window.addEventListener("resize", schedule);
    }
    update();
  }

  window.navLightup = init;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
