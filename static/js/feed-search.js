// Поиск вузов в ленте: лупа плавно раскрывается в строку поиска (ширина и прозрачность по CSS).
// Ищем по короткому и обычному названию и городу, без учёта регистра и «ё»; все слова запроса должны найтись.
// Карточки плавно переезжают, исчезают и появляются (отключается при «уменьшить движение»).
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
  // Слово как набрано и в другой раскладке (layout-fix.js)
  const variants = (w) => (window.navQueryVariants ? window.navQueryVariants(w) : [w]).map(norm);
  const index = cards.map((card) => ({ card, text: norm(card.dataset.search) }));

  box.hidden = false;

  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const DUR = 320;   // переезд карточек, мс
  const FADE = 180;  // исчезновение, мс
  const EASE = getComputedStyle(document.documentElement).getPropertyValue('--ease').trim() || 'cubic-bezier(.2,.7,.2,1)';
  let ghosts = [];

  // Карточки, не прошедшие фильтр, исчезают (плавно гаснут на месте), остальные плавно переезжают
  // на новые места (FLIP: считаем позиции до и после, едем по transform), новые проявляются снизу.
  const filter = () => {
    const words = norm(input.value).split(' ').filter(Boolean);
    const active = words.length > 0;
    const animate = !reduceMotion.matches;

    ghosts.forEach((g) => g.remove());
    ghosts = [];
    const before = new Map();
    if (animate) {
      index.forEach(({ card }) => {
        card.getAnimations().forEach((an) => an.cancel());
        if (!card.hidden && card.offsetParent) before.set(card, card.getBoundingClientRect());
      });
    }

    let shown = 0;
    const entering = [];
    index.forEach(({ card, text }) => {
      const match = !active || words.every((w) => variants(w).some((v) => text.includes(v)));
      const old = before.get(card);
      if (!match && old) {
        const ghost = card.cloneNode(true);
        ghost.setAttribute('aria-hidden', 'true');
        ghost.querySelectorAll('a, button, input').forEach((el) => { el.tabIndex = -1; });
        Object.assign(ghost.style, {
          position: 'fixed', left: `${old.left}px`, top: `${old.top}px`, width: `${old.width}px`, height: `${old.height}px`,
          margin: '0', pointerEvents: 'none', zIndex: '5',
        });
        document.body.append(ghost);
        ghosts.push(ghost);
        ghost.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'scale(.96)' }], { duration: FADE, easing: EASE })
          .finished.then(() => ghost.remove(), () => {});
      }
      if (match && card.hidden) entering.push(card);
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

    if (!animate) return;
    index.forEach(({ card }) => {
      if (card.hidden || !card.offsetParent) return;
      const old = before.get(card);
      const now = card.getBoundingClientRect();
      if (old) {
        const dx = old.left - now.left;
        const dy = old.top - now.top;
        if (dx || dy) card.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'none' }], { duration: DUR, easing: EASE });
      } else if (entering.includes(card)) {
        card.animate([{ opacity: 0, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }], { duration: DUR, easing: EASE });
      }
    });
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
