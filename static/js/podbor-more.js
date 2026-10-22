// «Показать ещё» в результатах подбора: в каждой группе сразу видны первые карточки, остальные открываются по 12.
// Прогрессивное улучшение: без JS на странице видны все карточки, блок с кнопкой скрыт (hidden).
//
// Разметка: группа с data-more; лишние карточки и строки — data-extra; блок data-more-box с кнопкой
// data-more-btn и подписью data-more-note (podbor/_more.html). Скрипт прячет лишние (hidden) и открывает
// следующие STEP за нажатие; когда всё открыто, блок убираем. У каждой группы счётчик свой.
// Живой подбор подменяет results целиком — его скрипт вызывает window.navPodborMore(node) для новых узлов,
// а число открытых начинается заново (состояние хранится в самих узлах, новые приходят уже свёрнутыми).
// Список длинный, поэтому высоту не анимируем: открытые строки встают сразу и только проявляются (fold.js, appear).
(() => {
  const STEP = 12;
  const hiddenExtras = (group) => [...group.querySelectorAll('[data-extra][hidden]')];

  function render(group) {
    const box = group.querySelector('[data-more-box]');
    if (!box) return;
    const left = hiddenExtras(group).length;
    if (!left) { box.hidden = true; return; }
    const total = Number(box.dataset.total);
    const next = Math.min(STEP, left);
    box.querySelector('[data-more-btn]').textContent = `Показать ещё ${next}`;
    const shown = total - left;
    box.querySelector('[data-more-note]').textContent = `Показано ${shown} из ${total}`;
    box.hidden = false;
  }

  function init(root = document) {
    const groups = root.matches?.('[data-more]') ? [root] : [];
    groups.push(...root.querySelectorAll('[data-more]'));
    groups.forEach((group) => {
      group.querySelectorAll('[data-extra]').forEach((el) => { el.hidden = true; });
      render(group);
    });
  }

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-more-btn]');
    if (!button) return;
    const group = button.closest('[data-more]');
    const batch = hiddenExtras(group).slice(0, STEP);
    batch.forEach((el) => {
      el.hidden = false;
    });
    window.vzFold?.appear(batch);
    render(group);
    // Кнопка исчезла — фокус на первой открытой карточке, а не в никуда
    if (group.querySelector('[data-more-box]')?.hidden) {
      (batch[0]?.querySelector('a') ?? batch[0])?.focus?.({ preventScroll: true });
    }
  });

  window.navPodborMore = init;
  init();
})();
