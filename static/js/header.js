// На телефоне освобождаем место при чтении. На ПК и без JS шапка закреплена.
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

  const show = () => header.classList.remove('is-hidden');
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
    if (direction > 0 && distance >= DOWN) header.classList.add('is-hidden');
    else if (direction < 0 && distance >= UP) show();
  }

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
