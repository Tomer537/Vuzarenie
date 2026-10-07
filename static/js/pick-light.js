// Свет от точки выбранной области (.is-chosen): уточняет центр по вертикали у строки программы.
// В CSS центр света (--pick-y) известен у всех выбранных элементов, кроме строки программы на странице вуза:
// там точка стоит под названием, а название и числа переносятся по ширине экрана. Скрипт замеряет точку и
// пишет --pick-y в px (от верха строки). Без JS остаётся запасное значение из pages.css (десктоп).
// Прогрессивное улучшение: строка следит за размером (ResizeObserver: поворот экрана, шрифт, вкладка стала
// видимой), новые строки подхватывает MutationObserver (живой подбор и вкладки подменяют куски страницы).
(() => {
  if (!window.ResizeObserver) return;

  const place = (row) => {
    const dot = row.querySelector('.dot');
    const box = row.getBoundingClientRect();
    if (!dot || !box.height) return; // вкладка скрыта: размер появится — наблюдатель сработает снова
    const d = dot.getBoundingClientRect();
    row.style.setProperty('--pick-y', `${Math.round(d.top + d.height / 2 - box.top)}px`);
  };

  const watched = new WeakSet();
  const resize = new ResizeObserver((entries) => entries.forEach((e) => place(e.target)));
  const watch = (root) => {
    root.querySelectorAll?.('.program.is-chosen').forEach((row) => {
      if (watched.has(row)) return;
      watched.add(row);
      resize.observe(row);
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
