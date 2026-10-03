// Вкладки страницы вуза (визуальный план v3, 12.7).
// Без JS вкладки — обычные ссылки-якоря, все разделы видны подряд.
// С JS: role="tablist" / "tab" / "tabpanel", aria-selected, видна одна панель,
// стрелки ←/→ и Home/End переключают, активная вкладка — в адресе (#programs).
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

  function select(index, { focus = false, push = true } = {}) {
    tabs.forEach((tab, i) => {
      const active = i === index;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      panels[i].hidden = !active;
    });
    // Сообщаем панели, что её показали: скрытые элементы имеют нулевой размер,
    // и тому, кто считает размеры (news-grid.js), нужно пересчитать их сейчас
    panels[index].dispatchEvent(new CustomEvent('tabs:show', { bubbles: true }));
    if (push) history.replaceState(null, '', `#${panels[index].id}`);
    if (focus) tabs[index].focus();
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

  // Начальная вкладка — из адреса: #programs или якорь внутри панели (#comment-12, #reviews)
  const target = location.hash ? document.getElementById(location.hash.slice(1)) : null;
  const fromUrl = target ? panels.findIndex((panel) => panel.contains(target)) : -1;
  select(fromUrl === -1 ? 0 : fromUrl, { push: false });
  if (fromUrl !== -1 && target !== panels[fromUrl]) target.scrollIntoView();
})();
