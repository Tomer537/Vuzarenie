// Согласованный мобильный план Глеба: подробные фильтры и сводки раскрываются
// заголовком. Только < 600 px; без JS и на широком экране — исходная разметка.
(() => {
  const phone = matchMedia('(max-width: 599.98px)');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const folds = new Map();
  const cardActions = new Map();
  let serial = 0;

  const whereState = (host) => {
    const city = host.querySelector('select[name="city"]');
    const place = host.querySelector('select[name="place"]');
    const fee = host.querySelector('input[name="max_fee"]');
    const unis = host.querySelector('[data-unis-text]');
    const parts = [city?.selectedOptions[0]?.textContent, place?.selectedOptions[0]?.textContent];
    if (unis && !unis.hidden && unis.textContent.trim() !== unis.dataset.all) parts.push(unis.textContent.trim());
    if (fee?.value && place?.value !== 'budget') parts.push(`До ${Number(fee.value).toLocaleString('ru-RU')} ₽/год`);
    return parts.filter(Boolean).join(', ');
  };
  const examsState = (host) => {
    const stats = host.querySelectorAll('.stats .stat');
    const bonus = [...stats].find((stat) => stat.querySelector('dt')?.textContent.trim() === 'Достижения');
    const count = stats.length - (bonus ? 1 : 0);
    return `Предметов: ${count}${bonus ? `, достижения: ${bonus.querySelector('dd').textContent.trim()}` : ''}`;
  };
  const valuesState = (host) => {
    const stats = [...host.querySelectorAll('.stats .stat')];
    const parts = stats.slice(0, 3).map((stat) => `${stat.querySelector('dt').textContent.trim()} ${stat.querySelector('dd').textContent.trim()}`);
    return parts.join(', ') + (stats.length > 3 ? `, ещё ${stats.length - 3}` : '');
  };
  const countsState = (host) => {
    return [...host.querySelectorAll('.my-list__counts .list__row')].map((row) => `${row.querySelector('.list__name').textContent.trim()}: ${row.querySelector('.list__value').textContent.trim()}`).join(', ');
  };
  const specs = [
    { selector: '.podbor-exams', heading: '.card__title', panels: ['.stats'], state: valuesState },
    { selector: '.where', heading: '.card__title', panels: ['.where__fields'], state: whereState },
    { selector: '.filters', heading: '.filters__title', panels: ['.filters__areas'] },
    { selector: '.my-result', heading: '.card__title', panels: ['.bars'] },
    { selector: '.my-exams', heading: '.card__title', panels: ['.stats'], state: examsState },
    { selector: '.my-list', heading: '.card__title', panels: ['.my-list__counts'], state: countsState },
    { selector: '.feed-result', heading: '.card__title', panels: ['.bars'] },
  ];

  function settle(fold, open) {
    fold.animation?.cancel();
    fold.animation = null;
    fold.details.open = open;
    fold.panels.forEach(({ el, hidden }) => { el.hidden = !open || hidden; });
    if (fold.state) fold.state.hidden = open;
    fold.body.style.overflow = '';
    fold.body.inert = false;
    if (open) window.navMotion?.refresh(fold.host);
  }

  // Как у disclosure.js (v3, 11.1 и 11.3): анимируется только содержимое
  // нативного details. Высота в покое обычная; повторный клик идёт с текущего места.
  function setOpen(fold, open, animate = false) {
    const current = fold.animation ? {
      height: `${fold.body.getBoundingClientRect().height}px`,
      opacity: getComputedStyle(fold.body).opacity,
      transform: getComputedStyle(fold.body).transform,
    } : null;
    fold.animation?.cancel();
    fold.animation = null;
    fold.open = open;
    fold.button.setAttribute('aria-expanded', String(open));
    fold.host.classList.toggle('is-expanded', open);
    if (!open && fold.body.contains(document.activeElement)) fold.button.focus({ preventScroll: true });
    if (!animate || reduce.matches || !fold.body.animate) { settle(fold, open); return; }

    fold.details.open = true;
    fold.panels.forEach(({ el, hidden }) => { el.hidden = hidden; });
    if (fold.state) fold.state.hidden = true;
    const summaryHeight = fold.button.getBoundingClientRect().height;
    // Закрытая сводка заменяет подробности. Учитываем её высоту, чтобы карточка
    // не прыгала ни в начале открытия, ни после завершения закрытия.
    if (fold.state) fold.state.hidden = false;
    const collapsedHeight = fold.button.getBoundingClientRect().height - summaryHeight;
    if (fold.state) fold.state.hidden = true;
    const natural = fold.body.getBoundingClientRect().height;
    const style = getComputedStyle(fold.host);
    const shift = `translateY(${-parseFloat(style.getPropertyValue('--reveal-shift')) / 2}px)`;
    const hidden = { height: `${collapsedHeight}px`, opacity: 0, transform: shift };
    const shown = { height: `${natural}px`, opacity: 1, transform: 'translateY(0px)' };
    fold.body.style.overflow = 'hidden';
    fold.body.inert = !open;
    const animation = fold.body.animate([current || (open ? hidden : shown), open ? shown : hidden], {
      duration: parseFloat(style.getPropertyValue('--dur-slow')),
      easing: style.getPropertyValue('--ease').trim(),
    });
    fold.animation = animation;
    animation.onfinish = () => {
      if (fold.animation === animation) settle(fold, open);
    };
    if (open) window.navMotion?.refresh(fold.host);
  }

  function restore(fold) {
    const active = document.activeElement;
    const focused = active === fold.button;
    const keepFocus = fold.details.contains(active);
    fold.animation?.cancel();
    fold.headingAnchor.replaceWith(fold.headingBlock);
    fold.panels.forEach(({ el, hidden, ownsId, anchor }) => {
      anchor.replaceWith(el);
      el.hidden = hidden;
      if (ownsId) el.removeAttribute('id');
    });
    fold.details.remove();
    fold.host.classList.remove('mobile-fold', 'is-expanded');
    if (focused) {
      [...fold.host.querySelectorAll('input, select, a[href], button')]
        .find((el) => el.tabIndex >= 0 && !el.disabled && el.getClientRects().length)?.focus({ preventScroll: true });
    } else if (keepFocus && active.isConnected) active.focus({ preventScroll: true });
  }

  function create(host, spec) {
    const heading = host.querySelector(spec.heading);
    const elements = spec.panels.map((selector) => host.querySelector(selector)).filter(Boolean);
    if (!heading || !elements.length) return;
    const id = ++serial;
    const headingBlock = heading.parentElement === host ? heading : heading.parentElement;
    const headingAnchor = document.createComment('mobile heading');
    headingBlock.before(headingAnchor);
    const details = document.createElement('details');
    details.className = 'mobile-fold__details';
    headingBlock.before(details);
    const button = document.createElement('summary');
    button.className = 'mobile-fold__toggle';
    button.append(headingBlock);
    const body = document.createElement('div');
    body.className = 'mobile-fold__body';
    details.append(button, body);
    const panels = elements.map((el, i) => {
      const ownsId = !el.id;
      if (ownsId) el.id = `mobile-panel-${id}-${i}`;
      const anchor = document.createComment('mobile panel');
      el.before(anchor);
      body.append(el);
      return { el, hidden: el.hidden, ownsId, anchor };
    });
    button.setAttribute('aria-controls', panels.map(({ el }) => el.id).join(' '));
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.classList.add('mobile-fold__chevron');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', 'm6 9 6 6 6-6');
    svg.append(path);
    button.append(svg);
    let state;
    if (spec.state) {
      state = document.createElement('p');
      state.className = 'mobile-fold__state';
      button.append(state);
    }
    const fold = { host, headingBlock, headingAnchor, details, body, button, panels, state, spec };
    folds.set(host, fold);
    host.classList.add('mobile-fold');
    button.addEventListener('click', (event) => {
      event.preventDefault();
      spec.open = !fold.open;
      setOpen(fold, spec.open, true);
    });
    setOpen(fold, !!spec.open || !!host.querySelector('[aria-invalid="true"], .field__error'));
  }

  // На телефоне «Как посчитали» и закладка делят одну строку. Метка шанса
  // остаётся над ними. Те же узлы, формы и обработчики; при >= 600 px всё назад.
  function compactCard(card) {
    if (cardActions.has(card)) return;
    const how = card.querySelector(':scope > .program-card__how');
    const footer = card.querySelector(':scope > .card__footer');
    if (!how || !footer) return;
    const anchor = document.createComment('mobile card actions');
    how.before(anchor);
    footer.prepend(how);
    footer.classList.add('mobile-card__footer');
    cardActions.set(card, { how, footer, anchor });
  }

  function restoreCard({ how, footer, anchor }) {
    const active = document.activeElement;
    const keepFocus = how.contains(active);
    anchor.replaceWith(how);
    footer.classList.remove('mobile-card__footer');
    if (keepFocus && active.isConnected) active.focus({ preventScroll: true });
  }

  // Вкладка из адреса или плитки тоже должна быть видна в мобильном ряду.
  // Двигаем только сам ряд по горизонтали, без прокрутки страницы к нему.
  function revealActiveTabs() {
    document.querySelectorAll('.tabs [aria-selected="true"]').forEach((tab) => {
      const list = tab.closest('.tabs');
      const bounds = list.getBoundingClientRect();
      const selected = tab.getBoundingClientRect();
      const left = bounds.left + list.clientLeft;
      const right = left + list.clientWidth;
      if (selected.left < left) list.scrollLeft += selected.left - left;
      else if (selected.right > right) list.scrollLeft += selected.right - right;
    });
  }

  function refresh() {
    if (!phone.matches) observer.disconnect();
    folds.forEach((fold, host) => {
      if (!phone.matches || !host.isConnected) {
        restore(fold);
        folds.delete(host);
      }
    });
    cardActions.forEach((entry, card) => {
      if (!phone.matches || !card.isConnected) {
        restoreCard(entry);
        cardActions.delete(card);
      }
    });
    if (!phone.matches) return;
    if (main) observer.observe(main, { childList: true, subtree: true, attributes: true, attributeFilter: ['aria-selected'] });
    specs.forEach((spec) => document.querySelectorAll(spec.selector).forEach((host) => {
      if (!folds.has(host)) create(host, spec);
    }));
    document.querySelectorAll('.program-card').forEach(compactCard);
    folds.forEach((fold) => {
      if (fold.state) {
        const text = fold.spec.state(fold.host);
        if (fold.state.textContent !== text) fold.state.textContent = text;
      }
      // Сетевая проверка может вернуть ошибку уже в закрытый фильтр.
      if (!fold.open && fold.host.querySelector('[aria-invalid="true"], .field__error')) setOpen(fold, true);
    });
  }

  // Живой подбор заменяет сводки и результаты, сохраняя саму форму.
  const observer = new MutationObserver((records) => {
    refresh();
    // Ручной свайп ряда не сбрасывается из-за обновления фильтра или карточки.
    if (phone.matches && records.some((record) => record.type === 'attributes' && record.target.closest('.tabs'))) revealActiveTabs();
  });
  const main = document.getElementById('main');
  phone.addEventListener('change', () => {
    refresh();
    if (phone.matches) revealActiveTabs();
  });
  window.addEventListener('resize', () => {
    if (!phone.matches) return;
    // Новые переносы меняют естественную высоту. Завершаем только идущие
    // раскрытия; открытые поля и выпадающие списки остаются как были.
    folds.forEach((fold) => { if (fold.animation) settle(fold, fold.open); });
    revealActiveTabs();
  });
  reduce.addEventListener('change', () => {
    if (reduce.matches) folds.forEach((fold) => setOpen(fold, fold.open));
  });
  document.addEventListener('change', refresh);
  document.addEventListener('input', refresh);
  document.addEventListener('invalid', (event) => {
    folds.forEach((fold) => {
      if (fold.panels.some(({ el }) => el.contains(event.target))) setOpen(fold, true);
    });
  }, true);
  refresh();
  if (phone.matches) revealActiveTabs();
})();
