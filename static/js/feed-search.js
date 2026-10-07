// Поиск вузов в ленте: лупа плавно раскрывается в строку поиска (ширина и прозрачность по CSS).
// Ищем по короткому и обычному названию и городу, без учёта регистра и «ё»; все слова запроса должны найтись.
// Пока запрос не пуст, карточки результата/приглашения теста скрыты, вуз-фаворит показывается, только если подходит.
// Esc или повторный клик по лупе при пустой строке — свернуть. Без JS поиска нет (блок скрыт).
(() => {
  const box = document.querySelector('[data-feed-search]');
  if (!box) return;
  const input = box.querySelector('input');
  const button = box.querySelector('button');
  const cards = [...document.querySelectorAll('article[data-search]')];
  const extras = [...document.querySelectorAll('[data-search-hide]')];
  const empty = document.querySelector('[data-search-empty]');
  const norm = (s) => s.toLowerCase().replace(/ё/g, 'е').replace(/\s+/g, ' ').trim();
  const index = cards.map((card) => ({ card, text: norm(card.dataset.search) }));

  box.hidden = false;

  const filter = () => {
    const words = norm(input.value).split(' ').filter(Boolean);
    const active = words.length > 0;
    let shown = 0;
    index.forEach(({ card, text }) => {
      const match = !active || words.every((w) => text.includes(w));
      card.hidden = !match;
      if (match) shown += 1;
    });
    extras.forEach((el) => { el.hidden = active; });
    // Секции без видимых карточек не оставляют пустых отступов
    document.querySelectorAll('section[aria-label]').forEach((section) => {
      if (!section.querySelector('article')) return;
      section.hidden = ![...section.querySelectorAll('article')].some((a) => !a.hidden);
    });
    if (empty) empty.hidden = !active || shown > 0;
  };

  const setOpen = (open) => {
    box.classList.toggle('is-open', open);
    button.setAttribute('aria-expanded', String(open));
    input.tabIndex = open ? 0 : -1;
    if (open) {
      input.focus();
    } else {
      input.value = '';
      filter();
    }
  };

  button.addEventListener('click', () => {
    const open = box.classList.contains('is-open');
    setOpen(!open || input.value !== '' ? true : false);
    if (open && input.value !== '') input.focus();
  });
  input.addEventListener('input', filter);
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') { setOpen(false); button.focus(); }
    if (event.key === 'Enter') event.preventDefault();
  });
})();
