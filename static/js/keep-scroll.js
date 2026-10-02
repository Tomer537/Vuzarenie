// Место на странице после отправки формы (лайк, «В мой список», фильтры подбора).
// Формы работают без JS (POST → редирект на ту же страницу или GET с новыми параметрами),
// поэтому после перезагрузки браузер открывал страницу сверху. Здесь перед отправкой формы
// с атрибутом data-keep-scroll запоминаем прокрутку, а на новой странице возвращаем её,
// если это тот же адрес (без учёта параметров) и прошло не больше нескольких секунд.
// Адрес с якорем (#reviews после комментария) не трогаем: туда прокручивает сам браузер.
// Подключается до motion.js: всплытие решает, что видно, уже на восстановленном месте.
(() => {
  const KEY = 'navigator:scroll';
  const MAX_AGE_MS = 10000;

  const read = () => {
    try {
      const raw = sessionStorage.getItem(KEY);
      sessionStorage.removeItem(KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (error) {
      return null;
    }
  };

  const saved = read();
  if (saved && !location.hash && saved.path === location.pathname && Date.now() - saved.time < MAX_AGE_MS) {
    window.scrollTo(0, saved.y);
    // Шрифты и картинки могут догрузиться и изменить высоту: повторяем на load,
    // если человек сам ещё не начал прокручивать
    let touched = false;
    const touch = () => { touched = true; };
    ['wheel', 'touchstart', 'keydown'].forEach((type) => addEventListener(type, touch, { once: true, passive: true }));
    addEventListener('load', () => {
      if (!touched && Math.abs(window.scrollY - saved.y) > 2) window.scrollTo(0, saved.y);
    }, { once: true });
  }

  document.addEventListener('submit', (event) => {
    if (!event.target.matches('form[data-keep-scroll]')) return;
    try {
      sessionStorage.setItem(KEY, JSON.stringify({
        path: location.pathname,
        y: Math.round(window.scrollY),
        time: Date.now(),
      }));
    } catch (error) {
      // хранилище недоступно (приватный режим) — страница просто откроется сверху
    }
  });
})();
