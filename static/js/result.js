// Результат теста (docs/redesign-v5/PROMPT.md, 6.4): имена сильных типов в огромном заголовке заливаются цветом
// через 300 мс после того, как вспышка начала загораться (flash.js шлёт flash:play и ставит на svg data-played).
// Скрипт может загрузиться позже вспышки (defer, холодный кеш): тогда событие уже прошло, и смотрим на отметку —
// вспышка ещё идёт — ждём остаток 300 мс, прошли — заливаем сразу.
// Имена не ждут прокрутки: когда заголовок на экране, а вспышка ниже (телефон, одна колонка), заливаем сразу.
// Вместе со вспышкой — только там, где они видны вместе. После возврата «назад» (bfcache) — та же проверка.
// Без движения или без IntersectionObserver вспышка горит сразу и события нет — имена заливаются сразу.
// Без JS имена чернилами, проценты и залитые строки списка типов видны и так.
(() => {
  const names = document.querySelector('[data-result-names]');
  const svg = document.querySelector('.result__flash');
  if (!names || !svg) return;
  const light = () => names.querySelectorAll('.fill').forEach((name) => name.classList.add('is-on'));
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) {
    light();
    return;
  }

  const AFTER_FLASH_MS = 300;
  const FLASH_SHOWN = 0.35; // как порог IntersectionObserver во flash.js: с этой доли вспышка загорается
  let timer = null;
  const afterFlash = () => {
    if (timer !== null) return;
    const passed = performance.now() - Number(svg.dataset.played);
    timer = setTimeout(light, Math.max(0, AFTER_FLASH_MS - passed));
  };
  const shown = (el) => {
    const box = el.getBoundingClientRect();
    if (!box.height) return 0;
    return Math.max(0, Math.min(box.bottom, innerHeight) - Math.max(box.top, 0)) / box.height;
  };
  const check = () => {
    if (svg.dataset.played) afterFlash();
    else if (shown(svg) < FLASH_SHOWN) light(); // вспышка ниже экрана — без неё
    // иначе вспышка на экране и вот-вот загорится: имена зальёт flash:play
  };

  svg.addEventListener('flash:play', afterFlash);
  new IntersectionObserver((entries, observer) => {
    if (!entries[0].isIntersecting) return;
    observer.disconnect();
    check();
  }).observe(names);
  window.addEventListener('pageshow', (event) => { if (event.persisted) check(); });
})();
