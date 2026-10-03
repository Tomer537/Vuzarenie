// Новости вуза: «газетная» сетка (components/_news_grid.html, стили — pages.css).
// 1) Masonry от 600 px: строки сетки по 1 px, каждой карточке ставим grid-row: span N,
//    где N = её высота + отступ. Так карточки разной высоты плотно встают друг под друга.
// 2) «Показать ещё»: сначала виден первый блок (7 новостей), кнопка открывает следующий.
// Без JS всё видно обычной сеткой, кнопки нет.
(() => {
  const grid = document.querySelector('[data-news-grid]');
  if (!grid) return;

  const blocks = [...grid.querySelectorAll('.news-block')];
  const more = grid.querySelector('[data-news-more]');
  const wide = window.matchMedia('(min-width: 600px)');  // на телефоне masonry нет

  // Раскладка одного блока: меряем карточки и ставим им высоту в строках по 1 px
  function layoutBlock(block) {
    const gap = parseFloat(getComputedStyle(block).columnGap) || 0;  // тот же отступ, что между колонками
    for (const card of block.children) {
      const height = card.getBoundingClientRect().height;
      card.style.gridRow = `span ${Math.ceil(height + gap)}`;
    }
  }

  // Раскладка всей сетки. Вызывается при загрузке, после шрифтов, при ресайзе,
  // при открытии вкладки и после «Показать ещё»
  function layout() {
    // Вкладка скрыта → у карточек нулевая высота, мерить нечего. Пересчитаем на tabs:show
    if (!grid.offsetWidth) return;

    if (!wide.matches) {
      // Телефон: обычная колонка, убираем всё, что ставили для masonry
      grid.classList.remove('is-masonry');
      grid.querySelectorAll('.news-card').forEach((card) => card.style.removeProperty('grid-row'));
      return;
    }
    grid.classList.add('is-masonry');
    blocks.filter((block) => !block.hidden).forEach(layoutBlock);
  }

  // «Показать ещё»: прячем все блоки, кроме первого; кнопка нужна, только если есть что открыть
  blocks.slice(1).forEach((block) => { block.hidden = true; });
  more.hidden = blocks.length < 2;

  more.addEventListener('click', () => {
    const next = blocks.find((block) => block.hidden);
    if (!next) return;
    next.hidden = false;
    if (grid.classList.contains('is-masonry')) layoutBlock(next);  // блок только что появился — меряем его
    more.hidden = !blocks.some((block) => block.hidden);
    // Фокус на первую новую новость: с клавиатуры удобно читать дальше, а если кнопка
    // исчезла, фокус не теряется
    next.querySelector('a')?.focus();
  });

  // Пересчёт при изменении ширины сетки (поворот экрана, ресайз окна, появление вкладки).
  // Высоту мы меняем сами, поэтому реагируем только на ширину, и через кадр —
  // иначе браузер ругается на зацикливание ResizeObserver
  let lastWidth = 0;
  new ResizeObserver(([entry]) => {
    const width = entry.contentRect.width;
    if (width === lastWidth) return;
    lastWidth = width;
    requestAnimationFrame(layout);
  }).observe(grid);

  // Вкладка «Новости» открылась (tabs.js) — пересчитываем сразу, до отрисовки, без мигания
  document.addEventListener('tabs:show', (event) => {
    if (event.target.contains(grid)) layout();
  });

  // Golos Text догружается позже: с ним строки другой ширины и карточки другой высоты
  document.fonts?.ready.then(layout);

  layout();
})();
