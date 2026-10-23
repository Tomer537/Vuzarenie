// Меню (docs/redesign-v5/PROMPT.md, 6.1): до 900 px бургер открывает полноэкранную панель.
// Закрытие: крестик, Esc, выбор пункта. Пока открыто — страница не прокручивается,
// фокус ходит только по бургеру и панели и после закрытия возвращается на бургер,
// а остальная страница недоступна (inert) — в том числе для программ чтения с экрана.
(() => {
  const burger = document.querySelector('[data-nav-toggle]');
  const panel = document.getElementById('nav-panel');
  if (!burger || !panel) return;

  const html = document.documentElement;
  const narrow = matchMedia('(max-width: 899.98px)');  // ширина, где ссылки шапки уходят в бургер
  let hideTimer;
  let showFrame;

  const isOpen = () => burger.getAttribute('aria-expanded') === 'true';

  // Шапка и панель — соседи .page, поэтому скрываем от фокуса всю страницу.
  const behind = () => document.querySelectorAll('.skip-link, .page');
  const setInert = (on) => behind().forEach((el) => { el.inert = on; });

  // Длительность перехода панели из CSS (--dur-ui; при «уменьшить движение» почти 0)
  const panelDuration = () => parseFloat(getComputedStyle(panel).transitionDuration) * 1000 || 0;

  function open() {
    clearTimeout(hideTimer);
    cancelAnimationFrame(showFrame);
    panel.hidden = false;
    html.classList.add('nav-open');
    setInert(true);
    burger.setAttribute('aria-expanded', 'true');
    burger.setAttribute('aria-label', 'Закрыть меню');
    // С клавиатуры фокус и так на кнопке; после клика ставить его не нужно (общее правило, input-mode.js): всё вне
    // меню inert, и Tab всё равно начнётся в меню.
    if (window.navKeyboard?.()) burger.focus({ preventScroll: true });
    // Два кадра: браузер успевает отрисовать панель прозрачной, и переход запускается
    showFrame = requestAnimationFrame(() => {
      showFrame = requestAnimationFrame(() => {
        showFrame = null;
        if (isOpen() && narrow.matches) panel.classList.add('is-open');
      });
    });
    document.addEventListener('keydown', onKeydown);
  }

  function close({ returnFocus = true } = {}) {
    // Быстрый повторный клик или смена ширины могут закрыть панель до второго кадра.
    cancelAnimationFrame(showFrame);
    showFrame = null;
    panel.classList.remove('is-open');
    html.classList.remove('nav-open');
    setInert(false);
    burger.setAttribute('aria-expanded', 'false');
    burger.setAttribute('aria-label', 'Открыть меню');
    document.removeEventListener('keydown', onKeydown);
    hideTimer = setTimeout(() => { panel.hidden = true; }, panelDuration());
    if (returnFocus && window.navKeyboard?.()) burger.focus({ preventScroll: true }); // Esc — фокус обратно на кнопку
  }

  // Esc закрывает; Tab не выпускает фокус за пределы бургера и панели
  function onKeydown(event) {
    if (event.key === 'Escape') {
      close();
      return;
    }
    if (event.key !== 'Tab') return;
    const items = [burger, ...panel.querySelectorAll('a[href], button:not([disabled])')];
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  burger.addEventListener('click', () => (isOpen() ? close() : open()));

  // Выбор пункта закрывает меню (переход по ссылке всё равно произойдёт)
  panel.addEventListener('click', (event) => {
    if (event.target.closest('a')) close({ returnFocus: false });
  });

  // Экран стал шире 900 px — ссылки снова в шапке, меню не нужно
  narrow.addEventListener('change', (event) => {
    if (!event.matches && isOpen()) close({ returnFocus: false });
  });
})();
