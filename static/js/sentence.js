// Фраза-фильтр (docs/redesign-v5/PROMPT.md, 6.5): слова в скобках — кнопки [data-sentence-toggle], каждая раскрывает
// свою панель [data-sentence-panel] (id в aria-controls) с полями формы. Открыта одна панель: другая закрывается.
// Раскрытие мгновенное, без анимации.
// Повторный клик и Esc закрывают (фокус возвращается на кнопку). Состояние — aria-expanded у кнопки и .is-open у панели.
// Без JS панели открыты все (CSS прячет закрытые только при html.js), форма работает обычной отправкой.
// Форма с data-autosubmit (вузы, GET) уходит сама при любом изменении; её кнопка [data-autosubmit-button] не нужна.
//
// Высота без скачков ([data-reserve], строка «Ещё условия · Сбросить фильтры · Найдено N» под фразой подбора; строки самой
// фразы задаёт разметка): невидимая копия блока той же ширины, в ней слова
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

  // Раскрытие мгновенное (v4, раздел 10): .is-open показывает панель, закрытая — display: none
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
      // Панель со списком вариантов — фокус сразу на отмеченный вариант, как у выпадающего списка: в разметке панели
      // стоят ниже всех слов фразы, и Tab до списка шёл бы через всю форму
      if (open) focusChoice(panelOf(toggle));
    });
  });

  // Варианты одного выбора абзацем ([data-choices], радиокнопки: город, места, «Какие вузы показать»).
  // Видимая отметка всегда = применённый выбор:
  //   панель открылась — фокус на отмеченном варианте (выше, у кнопок фразы);
  //   стрелки двигают отметку, ничего не применяя (их change до формы не доходит);
  //   Enter, Пробел или клик применяют: форма получает change, панель остаётся открытой;
  //   Esc и уход фокуса из абзаца (Tab, клик мимо) не применяют — отметка возвращается к применённому варианту.
  // Подбор применяет выбор через live-podbor.js, вузы — отправкой формы (data-autosubmit). Перед такой перезагрузкой
  // запоминаем панель (sessionStorage): после загрузки она снова открыта, фокус на выбранном варианте.
  const REOPEN_KEY = 'sentence-reopen';
  const focusChoice = (panel) => {
    const list = panel?.querySelector('[data-choices]');
    (list?.querySelector('input:checked') || list?.querySelector('input'))?.focus({ preventScroll: true });
  };
  document.querySelectorAll('[data-choices]').forEach((list) => {
    const panel = list.closest('[data-sentence-panel]');
    const form = list.closest('form');
    let applied = list.querySelector('input:checked');
    let byArrow = false;

    const revert = () => { if (applied && !applied.checked) applied.checked = true; };
    const apply = () => {
      const chosen = list.querySelector('input:checked');
      if (!chosen || chosen === applied) return;
      applied = chosen;
      if (panel && form?.hasAttribute('data-autosubmit')) {
        try { sessionStorage.setItem(REOPEN_KEY, panel.id); } catch (e) { /* без памяти — панель закрыта */ }
      }
      chosen.dispatchEvent(new Event('change', { bubbles: true }));
    };

    list.addEventListener('keydown', (event) => {
      if (event.key.startsWith('Arrow')) {
        byArrow = true; // click от стрелки (если браузер его шлёт) придёт в этом же нажатии — это не подтверждение
        setTimeout(() => { byArrow = false; });
      } else if (event.key === 'Enter') {
        event.preventDefault(); // без неявной отправки формы: применяем сами
        apply();
      } else if (event.key === 'Escape') {
        revert(); // панель закроет общий обработчик Esc ниже
      }
    });
    // Настоящий change (клик, стрелка, Пробел) форме не отдаём: применяет только apply() своим change
    list.addEventListener('change', (event) => { if (event.isTrusted) event.stopPropagation(); });
    // Клик мышью и Пробел (он тоже даёт click) — подтверждение; отметка уже стоит на выбранном варианте
    list.addEventListener('click', (event) => {
      if (byArrow || !event.target.matches('input')) return;
      apply();
    });
    list.addEventListener('focusout', (event) => {
      if (!list.contains(event.relatedTarget)) revert();
    });
  });

  // Вузы перезагрузились после выбора в панели — панель снова открыта, фокус на выбранном варианте
  try {
    const id = sessionStorage.getItem(REOPEN_KEY);
    if (id) {
      sessionStorage.removeItem(REOPEN_KEY);
      const toggle = toggles.find((t) => t.getAttribute('aria-controls') === id);
      if (toggle) {
        set(toggle, true);
        focusChoice(panelOf(toggle));
      }
    }
  } catch (e) { /* хранилище недоступно — панели закрыты, как обычно */ }

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    const open = toggles.find((toggle) => toggle.getAttribute('aria-expanded') === 'true');
    if (!open || document.querySelector('dialog[open]')) return;  // окно выбора вузов закрывается само
    set(open, false);
    open.focus();
  });
})();
