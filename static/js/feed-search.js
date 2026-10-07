// Поиск вузов в ленте: строка под заголовком, всегда видна. Ищем по короткому и обычному названию и городу,
// без учёта регистра и «ё», с поправкой на раскладку (layout-fix.js) и мелкие опечатки; все слова запроса должны найтись.
// Пока запрос не пуст, лента превращается в ровную сетку одинаковых карточек (вуз-фаворит — одна из них, график интересов
// и приглашение теста скрыты), результаты идут по релевантности, совпадения подсвечены. Карточки не «переезжают»:
// сетка целиком мягко проявляется. Запрос хранится в адресе (?q=). Клавиши: «/» — в поиск, Esc — очистить.
// Пока строка не в фокусе и пуста, в ней сам «печатается» пример запроса. Без JS поиска нет (блок скрыт).
(() => {
  const box = document.querySelector('[data-feed-search]');
  if (!box) return;
  const input = box.querySelector('input');
  const clear = box.querySelector('.feed-search__clear');
  const counter = document.querySelector('[data-search-count]');
  const cards = [...document.querySelectorAll('article[data-search]')];
  const extras = [...document.querySelectorAll('[data-search-hide]')];
  const empty = document.querySelector('[data-search-empty]');
  const sections = [...document.querySelectorAll('section[aria-label]')].filter((s) => s.querySelector('article[data-search]'));
  if (!cards.length) return;

  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const EASE = getComputedStyle(document.documentElement).getPropertyValue('--ease').trim() || 'cubic-bezier(.2,.7,.2,1)';
  const lower = (s) => s.toLowerCase().replace(/ё/g, 'е');
  const norm = (s) => lower(s).replace(/\s+/g, ' ').trim();
  const variants = (w) => (window.navQueryVariants ? window.navQueryVariants(w) : [w]).map(norm);
  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const index = cards.map((card, order) => {
    const title = card.querySelector('.card__title a');
    return {
      card, order, title, titleText: title ? title.textContent : '',
      short: norm(card.dataset.short || ''), name: norm(card.dataset.name || ''), city: norm(card.dataset.city || ''),
      text: norm(card.dataset.search),
      home: { parent: card.parentNode, className: card.className },
    };
  });

  // Расстояние Левенштейна для мелких опечаток («баумна» → «баумана»)
  const dist = (a, b) => {
    const prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i += 1) {
      let diag = prev[0];
      prev[0] = i;
      for (let j = 1; j <= b.length; j += 1) {
        const tmp = prev[j];
        prev[j] = Math.min(prev[j] + 1, prev[j - 1] + 1, diag + (a[i - 1] === b[j - 1] ? 0 : 1));
        diag = tmp;
      }
    }
    return prev[b.length];
  };
  const tokensOf = (item) => item.text.split(/[\s\-–—.,()«»"]+/).filter(Boolean);

  // Оценка слова для вуза: меньше — лучше, null — не подходит
  const scoreWord = (item, word) => {
    let best = null;
    const take = (v) => { if (best === null || v < best) best = v; };
    variants(word).forEach((v) => {
      if (item.short === v) take(0);
      else if (item.short.startsWith(v)) take(1);
      else if (item.short.includes(v)) take(2);
      else if (item.name.split(' ').some((t) => t.startsWith(v))) take(3);
      else if (item.name.includes(v)) take(4);
      else if (item.city.startsWith(v)) take(5);
      else if (item.text.includes(v)) take(6);
    });
    // Опечатки прощаем только в длинных словах: иначе «мифи» находит и «МИСИС»
    if (best === null && word.length >= 5) {
      const tol = word.length >= 8 ? 2 : 1;
      variants(word).forEach((v) => {
        if (tokensOf(item).some((t) => dist(v, t.slice(0, v.length)) <= tol || dist(v, t) <= tol)) take(8);
      });
    }
    return best;
  };

  // Подсветка найденного в названии (по точным совпадениям; нормализация не меняет длину строки)
  const highlight = (item, words) => {
    if (!item.title) return;
    const text = item.titleText;
    const flat = lower(text);
    const ranges = [];
    words.forEach((w) => variants(w).forEach((v) => {
      if (!v) return;
      let at = flat.indexOf(v);
      while (at !== -1) { ranges.push([at, at + v.length]); at = flat.indexOf(v, at + v.length); }
    }));
    if (!ranges.length) { item.title.textContent = text; return; }
    ranges.sort((a, b) => a[0] - b[0]);
    const merged = [];
    ranges.forEach((r) => {
      const last = merged[merged.length - 1];
      if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
      else merged.push([...r]);
    });
    let html = '';
    let pos = 0;
    merged.forEach(([s, e]) => {
      html += `${escapeHtml(text.slice(pos, s))}<mark>${escapeHtml(text.slice(s, e))}</mark>`;
      pos = e;
    });
    item.title.innerHTML = html + escapeHtml(text.slice(pos));
  };

  // Сетка результатов: все подходящие карточки одинакового размера. Создаётся один раз, пустая — скрыта.
  const results = document.createElement('section');
  results.className = 'section';
  results.setAttribute('aria-label', 'Результаты поиска');
  results.hidden = true;
  const grid = document.createElement('div');
  grid.className = 'compose';
  results.append(grid);
  const anchor = document.querySelector('.feed-searchbar');
  anchor.after(results);

  const toResults = (item) => {
    // Карточка ниже первого экрана ещё ждёт всплытия при прокрутке (motion.js, .reveal — прозрачная):
    // в результатах она должна быть видна сразу
    item.card.classList.remove('reveal', 'is-visible');
    item.card.style.transitionDelay = '';
    item.card.classList.remove('span-xl');
    item.card.classList.add('span-m', 'is-result');
    item.card.hidden = false;  // свёрнутые «Показать ещё» (data-extra) тоже ищутся
    grid.append(item.card);
  };
  const toHome = (item) => {
    item.card.className = item.home.className.replace(/\s*\b(reveal|is-visible)\b/g, '');
    if (item.title) item.title.textContent = item.titleText;
  };
  // Вернуть карточки на свои места в исходном порядке (вуз-фаворит — первым в своей композиции)
  const restore = () => {
    index.forEach((item) => {
      toHome(item);
      item.card.hidden = item.wasHidden;  // лента снова свёрнута, как до поиска
    });
    index.forEach((item) => {
      if (item.order === 0) item.home.parent.prepend(item.card);
      else item.home.parent.append(item.card);
    });
  };

  const plural = (n) => {
    const n10 = n % 10;
    const n100 = n % 100;
    if (n10 === 1 && n100 !== 11) return 'вуз';
    if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) return 'вуза';
    return 'вузов';
  };

  let searching = false;
  const fade = () => {
    if (reduceMotion.matches) return;
    results.getAnimations().forEach((an) => an.cancel());
    results.animate([{ opacity: 0.5, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }], { duration: 220, easing: EASE });
  };

  const filter = () => {
    const words = norm(input.value).split(' ').filter(Boolean);
    const active = words.length > 0;
    clear.hidden = input.value === '';

    if (!active) {
      if (searching) {
        searching = false;
        restore();
        results.hidden = true;
        sections.forEach((s) => { s.hidden = false; });
        extras.forEach((el) => { el.hidden = false; });
        document.documentElement.classList.remove('is-searching');
      }
      counter.hidden = true;
      if (empty) empty.hidden = true;
      return;
    }

    const ranked = [];
    index.forEach((item) => {
      let total = 0;
      for (const w of words) {
        const s = scoreWord(item, w);
        if (s === null) return;
        total += s;
      }
      ranked.push({ item, total });
    });
    ranked.sort((a, b) => a.total - b.total || a.item.order - b.item.order);

    if (!searching) {
      searching = true;
      index.forEach((item) => { item.wasHidden = item.card.hidden; });
      sections.forEach((s) => { s.hidden = true; });
      extras.forEach((el) => { el.hidden = true; });
      document.documentElement.classList.add('is-searching');
    }
    index.forEach((item) => toHome(item));
    grid.replaceChildren();
    ranked.forEach(({ item }) => {
      toResults(item);
      highlight(item, words);
    });
    results.hidden = ranked.length === 0;
    counter.hidden = false;
    counter.textContent = ranked.length ? `Найдено: ${ranked.length} ${plural(ranked.length)}` : '';
    counter.hidden = ranked.length === 0;
    if (empty) empty.hidden = ranked.length > 0;
    if (ranked.length) fade();
  };

  // Запрос в адресе: ссылкой можно поделиться, при обновлении страницы он не теряется
  const syncUrl = () => {
    const url = new URL(location.href);
    if (input.value.trim()) url.searchParams.set('q', input.value.trim());
    else url.searchParams.delete('q');
    history.replaceState(null, '', url);
  };

  // ===== «Печатающийся» пример в пустой строке =====
  let typing = null;
  const samples = (() => {
    const pool = [...new Set(index.flatMap((i) => [i.card.dataset.short, i.card.dataset.city]).filter(Boolean))];
    const pick = pool.sort(() => Math.random() - 0.5).slice(0, 5);
    return pick.length ? pick : ['МГУ', 'Москва'];
  })();
  const basePlaceholder = input.placeholder;
  const stopTyping = () => {
    clearTimeout(typing);
    typing = null;
    input.placeholder = basePlaceholder;
  };
  const startTyping = () => {
    if (reduceMotion.matches || typing || document.activeElement === input || input.value) return;
    let word = 0;
    let pos = 0;
    let deleting = false;
    const step = () => {
      const text = samples[word % samples.length];
      pos += deleting ? -1 : 1;
      input.placeholder = pos > 0 ? text.slice(0, pos) : ' ';
      let delay = deleting ? 35 : 85;
      if (!deleting && pos === text.length) { deleting = true; delay = 1500; }
      else if (deleting && pos === 0) { deleting = false; word += 1; delay = 450; }
      typing = setTimeout(step, delay);
    };
    typing = setTimeout(step, 600);
  };
  input.addEventListener('focus', stopTyping);
  input.addEventListener('blur', () => { if (!input.value) startTyping(); });

  box.hidden = false;

  // Ищем не на каждую букву, а когда пользователь перестал печатать (DEBOUNCE мс тишины).
  // Очистка строки, Esc, «×» и Enter срабатывают сразу.
  const DEBOUNCE = 300;
  let timer = null;
  const run = () => { clearTimeout(timer); filter(); syncUrl(); };
  input.addEventListener('input', () => {
    clear.hidden = input.value === '';
    clearTimeout(timer);
    if (!input.value.trim()) run();
    else timer = setTimeout(run, DEBOUNCE);
  });
  clear.addEventListener('click', () => { input.value = ''; run(); input.focus(); });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      if (input.value) { input.value = ''; run(); } else input.blur();
    }
    if (event.key === 'Enter') { event.preventDefault(); run(); }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return;
    const el = document.activeElement;
    if (el && (el.isContentEditable || /^(input|textarea|select)$/i.test(el.tagName))) return;
    event.preventDefault();
    input.focus();
  });

  const initial = new URLSearchParams(location.search).get('q');
  if (initial) { input.value = initial; filter(); } else startTyping();
})();
