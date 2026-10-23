// На телефоне освобождаем место при чтении. На ПК и без JS шапка закреплена.
// --header-visible — сколько шапка сейчас закрывает сверху (её высота или 0, если спрятана): от него считается отступ
// прокрутки к месту (scroll-margin-top в base.css). window.navScrollTo(el, options) — прокрутка из скриптов (вкладки,
// #program-…, панель баллов): шапка заранее встаёт так, как окажется после прокрутки (вниз дальше DOWN — прячется,
// вверх дальше UP — показывается), поэтому над целью нет пустой полосы и цель не уходит под показавшуюся шапку.
(() => {
  const header = document.querySelector('.site-header');
  if (!header) return;

  const html = document.documentElement;
  const phone = matchMedia('(max-width: 599.98px)');
  const DOWN = 64; // Не реагировать на короткую прокрутку вниз.
  const UP = 24;   // Вернуть после заметного движения вверх.
  let lastY = window.scrollY;
  let distance = 0;
  let direction = 0;
  let frame = null;
  let keyboard = false;
  let topZone = header.offsetHeight * 2;
  let width = window.innerWidth;
  let menuOpen = html.classList.contains('nav-open');
  let measuredHeight = 0;

  function measure() {
    const height = header.offsetHeight;
    if (height === measuredHeight) return;
    measuredHeight = height;
    html.style.setProperty('--header-space', `${height}px`);
    topZone = height * 2;
  }

  const visible = (on) => html.style.setProperty('--header-visible', on ? 'var(--header-space)' : '0px');
  const show = () => { header.classList.remove('is-hidden'); visible(true); };
  const hide = () => { header.classList.add('is-hidden'); visible(false); };
  const editing = () => document.activeElement?.matches('input, textarea, select') || document.activeElement?.isContentEditable;
  const pinned = () => html.classList.contains('nav-open') || keyboard || editing()
    || (header.contains(document.activeElement) && document.activeElement.matches(':focus-visible'));

  function reset() {
    show();
    lastY = window.scrollY;
    distance = 0;
    direction = 0;
  }

  function update() {
    frame = null;
    // Ограничение отсекает отскок страницы у верхнего и нижнего краёв (iOS).
    const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    const y = Math.max(0, Math.min(window.scrollY, maxY));
    const delta = y - lastY;
    lastY = y;
    if (y <= topZone || pinned()) {
      show();
      distance = 0;
      direction = 0;
      return;
    }
    if (!delta) return;
    const next = Math.sign(delta);
    if (next !== direction) { distance = 0; direction = next; }
    distance += Math.abs(delta);
    if (direction > 0 && distance >= DOWN) hide();
    else if (direction < 0 && distance >= UP) show();
  }

  // Насколько сдвинется окно, если прокрутить к el (block: start | nearest | center, как у scrollIntoView)
  function shiftTo(el, block, gap) {
    const rect = el.getBoundingClientRect();
    const line = header.classList.contains('is-hidden') ? 0 : measuredHeight;
    if (block === 'center') return rect.top + rect.height / 2 - window.innerHeight / 2;
    if (block === 'nearest') {
      if (rect.top < line + gap) return rect.top - line - gap;
      if (rect.bottom > window.innerHeight) return Math.min(rect.bottom - window.innerHeight, rect.top - gap);
      return 0;
    }
    return rect.top - gap;
  }

  window.navScrollTo = (el, options = {}) => {
    if (phone.matches && !pinned()) {
      const margin = parseFloat(getComputedStyle(el).scrollMarginTop) || 0;
      const gap = margin - (header.classList.contains('is-hidden') ? 0 : measuredHeight); // отступ без шапки
      const shift = shiftTo(el, options.block || 'start', gap);
      const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      const dest = Math.max(0, Math.min(window.scrollY + shift, maxY));
      if (dest > topZone && dest - window.scrollY >= DOWN) hide();
      else if (dest <= topZone || window.scrollY - dest >= UP) show();
      distance = 0; // дальше прокрутка в ту же сторону — состояние то же
      direction = Math.sign(dest - window.scrollY);
    }
    el.scrollIntoView(options);
  };

  function onScroll() {
    if (frame === null) frame = requestAnimationFrame(update);
  }

  function configure() {
    cancelAnimationFrame(frame);
    frame = null;
    window.removeEventListener('scroll', onScroll);
    if (phone.matches) window.addEventListener('scroll', onScroll, { passive: true });
    measure();
    reset();
  }

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Tab' || ['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) {
      keyboard = true;
      reset();
    }
  });
  const pointerInput = () => { keyboard = false; };
  ['pointerdown', 'touchstart', 'wheel'].forEach((type) => {
    document.addEventListener(type, pointerInput, { passive: true });
  });
  document.addEventListener('focusin', (event) => {
    if (header.contains(event.target) || editing()) reset();
  });
  // Открытие/закрытие меню не считается прокруткой страницы.
  new MutationObserver(() => {
    const next = html.classList.contains('nav-open');
    if (next === menuOpen) return;
    menuOpen = next;
    if (phone.matches) reset();
  }).observe(html, { attributes: true, attributeFilter: ['class'] });
  phone.addEventListener('change', configure);
  window.addEventListener('resize', () => {
    // Панель браузера и экранная клавиатура меняют высоту при чтении на телефоне.
    if (window.innerWidth === width) return;
    width = window.innerWidth;
    configure();
  });
  window.addEventListener('pageshow', configure);
  window.addEventListener('hashchange', reset);
  // Фиксированная шапка сохраняет место и при загрузке шрифта/увеличении текста.
  if ('ResizeObserver' in window) new ResizeObserver(measure).observe(header);
  configure();
})();
