// Свет от точки выбранной области (.is-chosen): точный центр круга света у плитки типа и строки программы.
// В CSS центр (--pick-x, --pick-y) известен у большинства выбранных элементов (строка, чип, метка). Но у плитки типа
// и у строки программы точка стоит под названием, и её место зависит от переносов и ширины экрана: расчёт по вёрстке
// уходит на десятки пикселей. Скрипт замеряет саму точку и пишет --pick-x и --pick-y в px от левого верхнего угла
// элемента, так что свет всегда ровно под точкой. Без JS остаются запасные значения из pages.css.
// Прогрессивное улучшение: элемент под наблюдением (ResizeObserver: поворот экрана, шрифт, вкладка стала видимой),
// новые элементы подхватывает MutationObserver (живой подбор и вкладки подменяют куски страницы).
(() => {
  if (!window.ResizeObserver) return;

  const SELECTOR = '.program.is-chosen, .type-tile.is-chosen';

  const place = (el) => {
    const dot = el.querySelector('.dot');
    const box = el.getBoundingClientRect();
    if (!dot || !box.height) return; // вкладка скрыта: размер появится — наблюдатель сработает снова
    // Плитка при наведении приподнимается (transform), строка при появлении всплывает: берём разность двух
    // прямоугольников, а не координаты на экране — сдвиг обоих сокращается.
    const d = dot.getBoundingClientRect();
    el.style.setProperty('--pick-x', `${Math.round(d.left + d.width / 2 - box.left)}px`);
    el.style.setProperty('--pick-y', `${Math.round(d.top + d.height / 2 - box.top)}px`);
  };

  const watched = new WeakSet();
  const resize = new ResizeObserver((entries) => entries.forEach((e) => place(e.target)));
  const watch = (root) => {
    root.querySelectorAll?.(SELECTOR).forEach((el) => {
      if (watched.has(el)) return;
      watched.add(el);
      resize.observe(el);
    });
  };

  watch(document);
  let queued = false;
  new MutationObserver((records) => {
    if (queued || !records.some((r) => r.addedNodes.length)) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; watch(document); });
  }).observe(document.body, { childList: true, subtree: true });
})();
