// Новости вуза (components/_news_grid.html): «Показать ещё».
// Сначала виден первый блок (7 новостей), кнопка открывает следующий.
// Раскладка целиком на CSS, без JS все блоки видны, кнопки нет.
(() => {
  const grid = document.querySelector('[data-news-grid]');
  if (!grid) return;

  const blocks = [...grid.querySelectorAll('.news-block')];
  const more = grid.querySelector('[data-news-more]');

  // Прячем все блоки, кроме первого; кнопка нужна, только если есть что открыть
  blocks.slice(1).forEach((block) => { block.hidden = true; });
  more.hidden = blocks.length < 2;

  more.addEventListener('click', () => {
    const next = blocks.find((block) => block.hidden);
    if (!next) return;
    next.hidden = false;
    more.hidden = !blocks.some((block) => block.hidden);
    // Фокус на первую новую новость: с клавиатуры удобно читать дальше,
    // а если кнопка исчезла, фокус не теряется
    next.querySelector('a')?.focus();
  });
})();
