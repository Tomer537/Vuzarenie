// «Как посчитали» в подборе: содержимое раскрытия открывается широкой панелью под рядом карточек, а не внутри
// карточки — так ряды остаются ровными, а график и чек получают место рядом.
// Работает в результатах подбора ([data-live="results"]) и во вкладке «Программы» профиля ([data-detail-panel]).
// Прогрессивное улучшение: без JS это обычный <details> внутри карточки.
//
// Клик по summary в области результатов перехватываем (в фазе перехвата, раньше disclosure.js), берём копию
// .program-card__how-body и вставляем панель .program-detail в сетку после последней карточки того же ряда
// (ряд — карточки с одинаковым offsetTop). Одновременно открыта одна панель. Карточка из того же ряда меняет
// содержимое панели на месте; из другого — старая панель закрывается, новая раскрывается. Закрыть: повторный клик,
// кнопка ×, Esc. При изменении ширины ряды перестраиваются — панель переезжает за своим рядом.
// Живой подбор подменяет results целиком, вместе с панелью: состояние открытого сбрасывается.
(() => {
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const CLOSE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
  let current = null; // { card, panel }

  const isCard = (el) => el.classList.contains('program-card') && !el.hidden;

  // Последняя карточка в том же ряду, что и card: после неё встанет панель
  function anchorFor(card) {
    const top = card.offsetTop;
    let last = card;
    let after = false;
    for (const el of card.parentElement.children) {
      if (el === card) { after = true; continue; }
      if (!after || !isCard(el)) continue;
      if (Math.abs(el.offsetTop - top) < 4) last = el; else break;
    }
    return last;
  }

  function place(panel, card) {
    const anchor = anchorFor(card);
    if (panel.previousElementSibling !== anchor) anchor.after(panel);
    const c = card.getBoundingClientRect();
    const p = panel.getBoundingClientRect();
    panel.style.setProperty('--notch', `${Math.round(c.left + c.width / 2 - p.left)}px`);
  }

  function fill(panel, card) {
    const link = card.querySelector('.card__title a');
    const meta = card.querySelector('.card__meta');
    panel.querySelector('.program-detail__title').innerHTML = '<strong></strong> · <span></span>';
    panel.querySelector('.program-detail__title strong').textContent = link?.textContent.trim() ?? '';
    panel.querySelector('.program-detail__title span').textContent = meta?.textContent.trim() ?? '';
    panel.setAttribute('aria-label', `Как посчитали: ${link?.textContent.trim() ?? ''}`);
    // Цвет области карточки (c--<тип>): им рисуются график, указатель и верхняя линия панели
    [...panel.classList].filter((name) => name.startsWith('c--')).forEach((name) => panel.classList.remove(name));
    [...card.classList].filter((name) => name.startsWith('c--')).forEach((name) => panel.classList.add(name));
    const body = panel.querySelector('.program-detail__body');
    body.replaceChildren(...[...card.querySelector('.program-card__how-body').children].map((el) => el.cloneNode(true)));
    window.navMotion?.refresh(panel); // график рисуется заново
  }

  const mark = (card, open) => {
    card.classList.toggle('is-open', open);
    card.querySelector('.program-card__how-summary')?.setAttribute('aria-expanded', String(open));
  };

  function close() {
    if (!current) return;
    const { card, panel } = current;
    current = null;
    mark(card, false);
    panel.classList.remove('is-open');
    const done = () => panel.remove();
    if (reduce.matches) { done(); return; }
    panel.addEventListener('transitionend', (event) => { if (event.target === panel && event.propertyName === 'grid-template-rows') done(); });
    setTimeout(done, 700);
  }

  function create() {
    const panel = document.createElement('div');
    panel.className = 'program-detail';
    panel.setAttribute('role', 'region');
    panel.innerHTML = `<div class="program-detail__inner"><div class="program-detail__panel">
      <div class="program-detail__head"><p class="program-detail__title"></p>
      <button type="button" class="program-detail__close" aria-label="Закрыть">${CLOSE}</button></div>
      <div class="program-detail__body"></div></div></div>`;
    return panel;
  }

  function toggle(card) {
    if (current && !current.card.isConnected) current = null; // результаты обновились
    if (current?.card === card) { close(); return; }
    if (!card.querySelector('.program-card__how-body')) return;

    // Тот же ряд — меняем содержимое панели на месте
    if (current && current.panel.previousElementSibling === anchorFor(card)) {
      mark(current.card, false);
      current.card = card;
      mark(card, true);
      fill(current.panel, card);
      place(current.panel, card);
      return;
    }
    close();
    const panel = create();
    fill(panel, card);
    place(panel, card);
    mark(card, true);
    current = { card, panel };
    requestAnimationFrame(() => requestAnimationFrame(() => {
      panel.classList.add('is-open');
      setTimeout(() => panel.scrollIntoView({ block: 'nearest', behavior: reduce.matches ? 'auto' : 'smooth' }), 180);
    }));
  }

  document.addEventListener('click', (event) => {
    const closeButton = event.target.closest('.program-detail__close');
    if (closeButton) { const card = current?.card; close(); card?.querySelector('.program-card__how-summary')?.focus(); return; }
    const summary = event.target.closest('.program-card__how-summary');
    if (!summary) return;
    const card = summary.closest('.program-card');
    if (!card || !card.closest('[data-live="results"], [data-detail-panel]')) return;
    event.preventDefault();
    event.stopImmediatePropagation(); // disclosure.js не раскрывает <details> внутри карточки
    toggle(card);
  }, true);

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !current) return;
    const card = current.card;
    close();
    card.querySelector('.program-card__how-summary')?.focus();
  });

  let timer = null;
  window.addEventListener('resize', () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (current?.card.isConnected) place(current.panel, current.card); }, 150);
  });
})();
