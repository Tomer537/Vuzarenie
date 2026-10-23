// Вкладки страницы вуза (PROMPT 6.7: «Программы» первая и открыта по умолчанию) и профиля.
// Без JS вкладки — обычные ссылки-якоря, все разделы видны подряд.
// С JS: role="tablist" / "tab" / "tabpanel", aria-selected, видна одна панель,
// стрелки ←/→ и Home/End переключают, активная вкладка — в адресе (#programs).
// Клик по вкладке пишет адрес через replaceState (без записи в истории) и страницу не прокручивает.
// Ссылки [data-tab-link] открывают вкладку через pushState и плавно
// прокручивают к ряду вкладок; «назад» возвращает прежнюю вкладку (popstate / hashchange).
//
// Строка программы (#program-<id>: ссылки из подбора и «Моего списка»): открывается вкладка «Программы», папка факультета и сама строка,
// строка встаёт под шапку (scroll-margin-top в base.css, от видимой шапки) и на 2 с подсвечивается (.is-target).
// Адрес остаётся #program-<id>. Такой программы на странице нет — просто вкладка «Программы».
// Старый #scores (вкладки «Баллы» больше нет) открывает «Программы».
// Вкладки без адреса — [data-tabs="local"] (подбор: группы шансов, docs/redesign-v5/PROMPT.md 6.5).
// Без JS — ссылки-якоря на группы, группы идут подряд. С JS: tablist / tab / tabpanel, видна одна группа,
// ←/→ и Home/End переключают; адрес не меняется. Живой подбор подменяет результаты целиком и вызывает
// window.navTabs(новый узел, hash выбранной вкладки) — выбранная группа сохраняется, если она ещё есть.
// Ряд вкладок, который не помещается (телефон), прокручивается вбок внутри себя (components.css); выбранная
// вкладка подкручивается в видимую часть ряда целиком. Страница вбок не прокручивается.
// Сменили вкладку — новая панель проявляется за --dur-ui (только прозрачность, fold.js appear). Начальный выбор и
// вкладки после живого обновления подбора — без проявления: там уже светлеет вся выдача.
{
// Прокрутка к месту — через шапку (header.js): отступ от видимой шапки, без полосы над целью
const scrollToPlace = (el, options) => (window.navScrollTo ? window.navScrollTo(el, options) : el.scrollIntoView(options));

const keepVisible = (tab) => {
  const list = tab.parentElement;
  if (list.scrollWidth <= list.clientWidth) return;
  const box = list.getBoundingClientRect();
  const rect = tab.getBoundingClientRect();
  if (rect.left < box.left) list.scrollLeft -= box.left - rect.left;
  else if (rect.right > box.right) list.scrollLeft += rect.right - box.right;
};

(() => {
  function init(root = document, keep = '') {
    const lists = root.matches?.('[data-tabs="local"]') ? [root] : [...root.querySelectorAll('[data-tabs="local"]')];
    lists.forEach((list) => {
      const tabs = [...list.querySelectorAll('a[href^="#"]')];
      const panels = tabs.map((tab) => document.getElementById(tab.hash.slice(1)));
      if (!tabs.length || panels.some((panel) => !panel)) return;
      list.setAttribute('role', 'tablist');
      const select = (index, focus = false, appear = true) => {
        const fresh = appear && tabs[index].getAttribute('aria-selected') !== 'true';
        tabs.forEach((tab, i) => {
          tab.setAttribute('aria-selected', String(i === index));
          tab.tabIndex = i === index ? 0 : -1;
          panels[i].hidden = i !== index;
        });
        if (fresh) window.vzFold?.appear([panels[index]]); // после показа: переход идёт от уже видимой панели
        keepVisible(tabs[index]);
    if (focus) tabs[index].focus();
      };
      tabs.forEach((tab, i) => {
        tab.id = tab.id || `tab-${panels[i].id}`;
        tab.setAttribute('role', 'tab');
        tab.setAttribute('aria-controls', panels[i].id);
        panels[i].setAttribute('role', 'tabpanel');
        panels[i].setAttribute('aria-labelledby', tab.id);
        tab.addEventListener('click', (event) => { event.preventDefault(); select(i); });
      });
      list.addEventListener('keydown', (event) => {
        const current = tabs.indexOf(document.activeElement);
        if (current === -1) return;
        const last = tabs.length - 1;
        const next = { ArrowRight: current === last ? 0 : current + 1, ArrowLeft: current === 0 ? last : current - 1, Home: 0, End: last }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        select(next, true);
      });
      const kept = tabs.findIndex((tab) => tab.hash === keep);
      select(kept === -1 ? 0 : kept, false, false);
    });
  }
  window.navTabs = init;
  init();
})();

// Вкладки страницы вуза и профиля — с адресом (ниже).
(() => {
  const list = document.querySelector('[data-tabs]:not([data-tabs="local"])');
  if (!list) return;

  const tabs = [...list.querySelectorAll('a[href^="#"]')];
  const panels = tabs.map((tab) => document.getElementById(tab.hash.slice(1)));
  if (panels.some((panel) => !panel)) return;

  const PROGRAMS = 'programs';
  const ALIASES = { scores: PROGRAMS };  // вкладки, которых больше нет: старые ссылки
  const PROGRAM_HASH = /^#program-\d+$/;
  const FLASH_MS = 2000;
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');

  list.setAttribute('role', 'tablist');
  tabs.forEach((tab, i) => {
    tab.id = tab.id || `tab-${panels[i].id}`;
    tab.setAttribute('role', 'tab');
    tab.setAttribute('aria-controls', panels[i].id);
    panels[i].setAttribute('role', 'tabpanel');
    panels[i].setAttribute('aria-labelledby', tab.id);
    panels[i].tabIndex = 0;
  });

  // history: 'replace' — клик по вкладке, 'push' — переход с плитки, false — адрес уже нужный.
  // hash — что записать в адрес (по умолчанию id панели; для строки программы — #program-<id>)
  function select(index, { focus = false, history: mode = 'replace', hash = `#${panels[index].id}`, appear = true } = {}) {
    const fresh = appear && tabs[index].getAttribute('aria-selected') !== 'true';
    tabs.forEach((tab, i) => {
      const active = i === index;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      panels[i].hidden = !active;
    });
    if (fresh) window.vzFold?.appear([panels[index]]); // после показа: переход идёт от уже видимой панели
    if (mode === 'push' && location.hash !== hash) history.pushState(null, '', hash);
    else if (mode) history.replaceState(null, '', hash);
    keepVisible(tabs[index]);
    if (focus) tabs[index].focus();
  }

  // Хеш → { index, target, alias }: вкладка, якорь внутри панели (#comment-12, #program-5) или null,
  // alias — хеш старой вкладки, его стоит заменить в адресе. Без хеша или с неизвестным — первая вкладка
  function resolve(hash) {
    let id = '';
    try { id = decodeURIComponent(hash.slice(1)); } catch (error) { /* битый хеш — первая вкладка */ }
    const alias = Object.hasOwn(ALIASES, id);
    if (alias) id = ALIASES[id];
    const target = id ? document.getElementById(id) : null;
    const index = target ? panels.findIndex((panel) => panel.contains(target)) : -1;
    if (index !== -1) return { index, target: target === panels[index] ? null : target, alias };
    // Программы с таким id на странице нет (удалили, другой вуз) — хотя бы вкладка «Программы»
    const programs = panels.findIndex((panel) => panel.id === PROGRAMS);
    if (PROGRAM_HASH.test(hash) && programs !== -1) return { index: programs, target: null, alias: false };
    return { index: 0, target: null, alias: false };
  }

  // Якорь внутри панели: раскрыть всех предков-<details> и сам якорь, если это <details>,
  // докрутить к нему; строку программы — подсветить
  let flashTimer;
  let flashed;
  function reveal(target, { smooth = false } = {}) {
    // Из кода — сразу, без анимации: вне хода fold.js держит содержимое <details> раскрытым
    for (let d = target.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
    scrollToPlace(target, { behavior: smooth && !reduceMotion.matches ? 'smooth' : 'auto', block: 'start' });
    const row = target.matches('.prow') ? target.closest('.prog') : null;
    if (!row) return;
    clearTimeout(flashTimer);
    flashed?.classList.remove('is-target');
    flashed = row;
    row.classList.add('is-target');
    flashTimer = setTimeout(() => row.classList.remove('is-target'), FLASH_MS);
  }

  tabs.forEach((tab, i) => {
    tab.addEventListener('click', (event) => {
      event.preventDefault();
      select(i);
    });
  });

  list.addEventListener('keydown', (event) => {
    const current = tabs.indexOf(document.activeElement);
    if (current === -1) return;
    const last = tabs.length - 1;
    const next = {
      ArrowRight: current === last ? 0 : current + 1,
      ArrowLeft: current === 0 ? last : current - 1,
      Home: 0,
      End: last,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    select(next, { focus: true });
  });

  // Плитки-ссылки и ссылки на строку программы внутри страницы: та же вкладка, запись в историю,
  // плавная прокрутка — к ряду вкладок или к самой строке.
  // Ctrl/⌘/Shift-клик и средняя кнопка — как у обычной ссылки
  const bar = list.closest('.uni-tabs') || list;
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-tab-link], a[href^="#program-"]');
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const { index, target } = resolve(link.hash);
    if (!target && !panels.some((panel) => `#${panel.id}` === link.hash) && !PROGRAM_HASH.test(link.hash)) return;
    event.preventDefault();
    select(index, { history: 'push', hash: target ? link.hash : `#${panels[index].id}` });
    if (target) reveal(target, { smooth: true });
    else scrollToPlace(bar, { behavior: reduceMotion.matches ? 'auto' : 'smooth', block: 'start' });
  });

  // «Назад» / «вперёд» и ручная смена хеша: только выбрать вкладку. Прокрутку при «назад»
  // браузер восстанавливает сам; якорь внутри панели (#comment-12, #program-5) — докручиваем к нему
  function syncWithUrl() {
    const { index, target, alias } = resolve(location.hash);
    if (tabs[index].getAttribute('aria-selected') === 'true' && !target && !alias) return;
    select(index, { history: alias ? 'replace' : false });
    if (target) reveal(target);
  }
  window.addEventListener('popstate', syncWithUrl);
  window.addEventListener('hashchange', syncWithUrl);

  // Начальная вкладка — из адреса
  const initial = resolve(location.hash);
  select(initial.index, { history: initial.alias ? 'replace' : false, appear: false });
  if (initial.target) {
    reveal(initial.target);
    // При первом открытии адреса браузер может прокрутить к якорю ещё раз после
    // раскрытия деталей и загрузки страницы. Выравниваем по итоговой вёрстке;
    // ручная прокрутка или другое действие пользователя отменяют повтор.
    const initialHash = location.hash;
    let interrupted = false;
    const stop = () => { interrupted = true; };
    const inputs = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
    inputs.forEach((type) => window.addEventListener(type, stop, { once: true, passive: true }));
    const settleInitial = () => {
      const fontsReady = document.fonts ? document.fonts.ready : Promise.resolve();
      fontsReady.then(() => requestAnimationFrame(() => {
        inputs.forEach((type) => window.removeEventListener(type, stop));
        if (!interrupted && location.hash === initialHash && initial.target.isConnected) reveal(initial.target);
      }));
    };
    if (document.readyState === 'complete') settleInitial();
    else window.addEventListener('load', settleInitial, { once: true });
  }
})();
}
