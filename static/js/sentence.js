// Фраза-фильтр (docs/redesign-v5/PROMPT.md, 6.5): слова в скобках — кнопки [data-sentence-toggle], каждая раскрывает
// свою панель [data-sentence-panel] (id в aria-controls) с полями формы. Открыта одна панель: другая закрывается.
// Повторный клик и Esc закрывают (фокус возвращается на кнопку). Состояние — aria-expanded у кнопки и .is-open у панели.
// Без JS панели открыты все (CSS прячет закрытые только при html.js), форма работает обычной отправкой.
// Форма с data-autosubmit (вузы, GET) уходит сама при любом изменении; её кнопка [data-autosubmit-button] не нужна.
(() => {
  document.querySelectorAll('form[data-autosubmit]').forEach((form) => {
    form.classList.add('is-auto');
    form.addEventListener('change', () => (form.requestSubmit ? form.requestSubmit() : form.submit()));
  });

  const toggles = [...document.querySelectorAll('[data-sentence-toggle]')];
  if (!toggles.length) return;
  const panelOf = (toggle) => document.getElementById(toggle.getAttribute('aria-controls'));

  function set(toggle, open) {
    const panel = panelOf(toggle);
    if (!panel) return;
    toggle.setAttribute('aria-expanded', String(open));
    panel.classList.toggle('is-open', open);
  }

  toggles.forEach((toggle) => {
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggles.forEach((other) => { if (other !== toggle) set(other, false); });
      set(toggle, open);
    });
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    const open = toggles.find((toggle) => toggle.getAttribute('aria-expanded') === 'true');
    if (!open || document.querySelector('dialog[open]')) return;  // окно выбора вузов закрывается само
    set(open, false);
    open.focus();
  });
})();
