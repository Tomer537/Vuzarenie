// Фраза-фильтр (docs/redesign-v5/PROMPT.md, 6.5): слова в скобках — кнопки [data-sentence-toggle], каждая раскрывает
// свою панель [data-sentence-panel] (id в aria-controls) с полями формы. Открыта одна панель: другая закрывается
// сразу, новая раскрывается (высота и прозрачность за 200 мс, закрытие 150 мс; «уменьшить движение» — мгновенно).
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
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const durationOf = (name, fallback) => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(name)) || fallback;

  // Раскрытие (CSS, pages.css: .podbor-panel): .is-open запускает переход высоты и прозрачности. Когда панель открылась,
  // .is-settled снимает обрезку содержимого. instant — без перехода: прежняя панель при переключении закрывается сразу,
  // чтобы страница не дёргалась двумя движениями
  function set(toggle, open, instant = false) {
    const panel = panelOf(toggle);
    if (!panel) return;
    toggle.setAttribute('aria-expanded', String(open));
    clearTimeout(panel.settleTimer);
    panel.classList.remove('is-settled');
    if (instant) panel.classList.add('is-instant');
    panel.classList.toggle('is-open', open);
    if (instant) {
      getComputedStyle(panel).gridTemplateRows; // применить без перехода, потом вернуть переходы
      panel.classList.remove('is-instant');
    }
    if (!open) return;
    const settle = () => { if (panel.classList.contains('is-open')) panel.classList.add('is-settled'); };
    if (reduceMotion.matches || instant) settle();
    else panel.settleTimer = setTimeout(settle, durationOf('--dur-base', 200) + 30);
  }

  toggles.forEach((toggle) => {
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggles.forEach((other) => {
        if (other !== toggle && other.getAttribute('aria-expanded') === 'true') set(other, false, true);
      });
      set(toggle, open);
      // Панель со списком вариантов — фокус сразу на отмеченный вариант, как у выпадающего списка: в разметке панели
      // стоят ниже всех слов фразы, и Tab до списка шёл бы через всю форму
      const list = open && panelOf(toggle)?.querySelector('[data-choices]');
      (list?.querySelector('input:checked') || list?.querySelector('input'))?.focus({ preventScroll: true });
    });
  });

  // Список вариантов в панели ([data-choices], радиокнопки). Видимая отметка всегда = применённый выбор:
  //   стрелки двигают отметку, ничего не применяя (их change до формы не доходит);
  //   панель открылась — фокус на отмеченном варианте (выше, у кнопок фразы);
  //   Enter, Пробел или клик применяют: форма получает change, панель закрывается, фокус — на слово фразы;
  //   Esc и уход фокуса из списка (Tab, клик мимо) не применяют — отметка возвращается к применённому варианту.
  // Подбор применяет выбор через live-podbor.js, вузы — отправкой формы (data-autosubmit). Перед такой перезагрузкой
  // запоминаем, какое слово фразы вернуть в фокус (sessionStorage): только когда перезагрузка пришла из панели.
  const FOCUS_KEY = 'sentence-focus';
  document.querySelectorAll('[data-choices]').forEach((list) => {
    const panel = list.closest('[data-sentence-panel]');
    const toggle = toggles.find((t) => panelOf(t) === panel);
    const form = list.closest('form');
    let applied = list.querySelector('input:checked');
    let byArrow = false;

    const revert = () => { if (applied && !applied.checked) applied.checked = true; };
    const apply = () => {
      const chosen = list.querySelector('input:checked');
      if (chosen && chosen !== applied) {
        applied = chosen;
        if (toggle && form?.hasAttribute('data-autosubmit')) {
          try { sessionStorage.setItem(FOCUS_KEY, toggle.getAttribute('aria-controls')); } catch (e) { /* без памяти — без фокуса */ }
        }
        chosen.dispatchEvent(new Event('change', { bubbles: true }));
      }
      if (!toggle) return;
      set(toggle, false);
      toggle.focus();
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

  // Вузы перезагрузились после выбора в панели — фокус на слово фразы, с которого начали
  try {
    const id = sessionStorage.getItem(FOCUS_KEY);
    if (id) {
      sessionStorage.removeItem(FOCUS_KEY);
      toggles.find((t) => t.getAttribute('aria-controls') === id)?.focus();
    }
  } catch (e) { /* хранилище недоступно — фокус как обычно */ }

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    const open = toggles.find((toggle) => toggle.getAttribute('aria-expanded') === 'true');
    if (!open || document.querySelector('dialog[open]')) return;  // окно выбора вузов закрывается само
    set(open, false);
    open.focus();
  });
})();
