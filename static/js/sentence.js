// Фраза-фильтр (docs/redesign-v5/PROMPT.md, 6.5): слова в скобках — кнопки [data-sentence-toggle], каждая раскрывает
// свою панель [data-sentence-panel] (id в aria-controls) с полями формы. Открыта одна панель: другая закрывается.
// Повторный клик и Esc закрывают (фокус возвращается на кнопку). Состояние — aria-expanded у кнопки и .is-open у панели.
// Без JS панели открыты все (CSS прячет закрытые только при html.js), форма работает обычной отправкой.
// Форма с data-autosubmit (вузы, GET) уходит сама при любом изменении; её кнопка [data-autosubmit-button] не нужна.
//
// Высота без скачков ([data-reserve], фраза подбора и строка под ней): невидимая копия блока той же ширины, в ней слова
// [data-longest] по очереди заменяются вариантами (через «|»), [data-reserve-show] показываются; блоку ставится
// min-height по самому высокому сочетанию. Пересчёт — когда загрузились шрифты и когда меняется ширина окна.
// Без JS ничего не резервируется.
(() => {
  document.querySelectorAll('form[data-autosubmit]').forEach((form) => {
    form.classList.add('is-auto');
    form.addEventListener('change', () => (form.requestSubmit ? form.requestSubmit() : form.submit()));
  });

  const reserves = [...document.querySelectorAll('[data-reserve]')];
  const MAX_COMBOS = 64;

  function fit(block) {
    const copy = block.cloneNode(true);
    copy.removeAttribute('data-reserve');
    copy.setAttribute('aria-hidden', 'true');
    copy.inert = true;
    copy.querySelectorAll('[data-reserve-show]').forEach((el) => el.removeAttribute('hidden'));
    Object.assign(copy.style, {
      position: 'absolute', visibility: 'hidden', pointerEvents: 'none', left: '0', top: '0',
      width: `${block.getBoundingClientRect().width}px`, minHeight: '0', margin: '0',
    });
    const slots = [...copy.querySelectorAll('[data-longest]')].map((el) => ({ el, variants: el.dataset.longest.split('|') }));
    block.after(copy); // рядом с оригиналом: те же правила CSS
    let tallest = 0;
    const total = Math.min(MAX_COMBOS, slots.reduce((n, slot) => n * slot.variants.length, 1));
    for (let combo = 0; combo < total; combo += 1) {
      let rest = combo;
      slots.forEach(({ el, variants }) => {
        el.textContent = variants[rest % variants.length];
        rest = Math.floor(rest / variants.length);
      });
      tallest = Math.max(tallest, copy.getBoundingClientRect().height);
    }
    copy.remove();
    block.style.minHeight = `${Math.ceil(tallest)}px`;
  }

  if (reserves.length) {
    const fitAll = () => reserves.forEach(fit);
    let width = window.innerWidth;
    let timer = 0;
    // После всех defer-скриптов: live-podbor.js прячет кнопку «Показать программы», она не должна попасть в замер
    if (document.readyState === 'complete') fitAll(); else document.addEventListener('DOMContentLoaded', fitAll);
    document.fonts?.ready.then(fitAll);
    window.addEventListener('resize', () => {
      if (window.innerWidth === width) return;
      width = window.innerWidth;
      clearTimeout(timer);
      timer = setTimeout(fitAll, 150);
    });
  }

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

  // Список вариантов в панели ([data-choices], радиокнопки): клик, Enter или Пробел выбирают, панель закрывается,
  // фокус возвращается на слово фразы. Стрелки только двигают выбор: их change придерживаем и отдаём форме, когда выбор
  // подтвердили или фокус ушёл из списка — иначе вузы (data-autosubmit) перезагружались бы на первой же стрелке.
  // Подбор применяет выбор через live-podbor.js, вузы — отправкой формы.
  document.querySelectorAll('[data-choices]').forEach((list) => {
    const panel = list.closest('[data-sentence-panel]');
    const toggle = toggles.find((t) => panelOf(t) === panel);
    let byArrow = false;
    let held = null; // радиокнопка, выбранная стрелками: change ещё не отдан форме
    const release = () => {
      const input = held;
      held = null;
      if (input?.checked) input.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const done = () => {
      release();
      if (!toggle) return;
      set(toggle, false);
      toggle.focus();
    };
    list.addEventListener('keydown', (event) => {
      if (event.key.startsWith('Arrow')) {
        byArrow = true; // click и change от стрелки придут сразу, в этом же нажатии
        setTimeout(() => { byArrow = false; });
      } else if (event.key === 'Enter') {
        event.preventDefault(); // без неявной отправки формы: применяем сами
        done();
      }
    });
    list.addEventListener('change', (event) => {
      if (!byArrow || !event.isTrusted) return;
      event.stopPropagation(); // форма узнает о выборе при подтверждении
      held = event.target;
    });
    // Клик мышью и Пробел (он тоже даёт click) — выбор подтверждён; change, если выбор новый, придёт следом сам
    list.addEventListener('click', (event) => {
      if (byArrow || !event.target.matches('input')) return;
      if (held === event.target) release();
      held = null;
      setTimeout(done);
    });
    list.addEventListener('focusout', (event) => {
      if (!list.contains(event.relatedTarget)) release();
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
