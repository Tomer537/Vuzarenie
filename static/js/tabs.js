// Вкладки страницы вуза (визуальный план v3, 12.7).
// Без JS вкладки — обычные ссылки-якоря, все разделы видны подряд.
// С JS: role="tablist" / "tab" / "tabpanel", aria-selected, видна одна панель,
// стрелки ←/→ и Home/End переключают, активная вкладка — в адресе (#programs).
// Клик по вкладке пишет адрес через replaceState (без записи в истории) и страницу не прокручивает.
// Ссылки-плитки [data-tab-link] (верх страницы вуза) открывают вкладку через pushState и плавно
// прокручивают к ряду вкладок; «назад» возвращает прежнюю вкладку (popstate / hashchange).
(() => {
  const list = document.querySelector('[data-tabs]');
  if (!list) return;

  const tabs = [...list.querySelectorAll('a[href^="#"]')];
  const panels = tabs.map((tab) => document.getElementById(tab.hash.slice(1)));
  if (panels.some((panel) => !panel)) return;

  list.setAttribute('role', 'tablist');
  tabs.forEach((tab, i) => {
    tab.id = tab.id || `tab-${panels[i].id}`;
    tab.setAttribute('role', 'tab');
    tab.setAttribute('aria-controls', panels[i].id);
    panels[i].setAttribute('role', 'tabpanel');
    panels[i].setAttribute('aria-labelledby', tab.id);
    panels[i].tabIndex = 0;
  });

  // history: 'replace' — клик по вкладке, 'push' — переход с плитки, false — адрес уже нужный
  function select(index, { focus = false, history: mode = 'replace' } = {}) {
    tabs.forEach((tab, i) => {
      const active = i === index;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      panels[i].hidden = !active;
    });
    const hash = `#${panels[index].id}`;
    if (mode === 'push' && location.hash !== hash) history.pushState(null, '', hash);
    else if (mode) history.replaceState(null, '', hash);
    if (focus) tabs[index].focus();
  }

  // Вкладка по адресу: #programs или якорь внутри панели (#comment-12, #reviews).
  // Без хеша или с неизвестным хешем — первая вкладка
  function fromHash() {
    const target = location.hash ? document.getElementById(location.hash.slice(1)) : null;
    const index = target ? panels.findIndex((panel) => panel.contains(target)) : -1;
    return { index: index === -1 ? 0 : index, target: index === -1 ? null : target };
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

  // Плитки-ссылки: та же вкладка, запись в историю, плавная прокрутка к ряду вкладок.
  // Ctrl/⌘/Shift-клик и средняя кнопка — как у обычной ссылки
  const bar = list.closest('.uni-tabs') || list;
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-tab-link]');
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const index = panels.findIndex((panel) => `#${panel.id}` === link.hash);
    if (index === -1) return;
    event.preventDefault();
    select(index, { history: 'push' });
    bar.scrollIntoView({ behavior: reduceMotion.matches ? 'auto' : 'smooth', block: 'start' });
  });

  // «Назад» / «вперёд» и ручная смена хеша: только выбрать вкладку. Прокрутку при «назад»
  // браузер восстанавливает сам; якорь внутри панели (#comment-12) — докручиваем к нему
  function syncWithUrl() {
    const { index, target } = fromHash();
    if (tabs[index].getAttribute('aria-selected') === 'true' && !target) return;
    select(index, { history: false });
    if (target && target !== panels[index]) target.scrollIntoView();
  }
  window.addEventListener('popstate', syncWithUrl);
  window.addEventListener('hashchange', syncWithUrl);

  // Начальная вкладка — из адреса
  const initial = fromHash();
  select(initial.index, { history: false });
  if (initial.target && initial.target !== panels[initial.index]) initial.target.scrollIntoView();
})();
