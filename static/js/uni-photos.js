// Фото вуза: плитка-лента в верхней композиции и битые картинки во вкладке «Фото».
// Фото могут удалить с Яндекса, тогда картинка не загрузится. Такое фото убираем целиком,
// без пустого прямоугольника, и пересчитываем числа.
(() => {
  // Ловим ошибку загрузки. Она могла случиться до запуска скрипта, но удалять сразу нельзя:
  // у ленивой картинки, которая ещё не грузилась, некоторые браузеры тоже отдают complete.
  // Повторная запись src запускает загрузку заново (ленивая остаётся ленивой), для битой снова придёт error
  function onBroken(img, callback) {
    img.addEventListener('error', () => callback(img), { once: true });
    if (img.complete && img.naturalWidth === 0) img.src = img.src;
  }

  // ----- Вкладка «Фото»: числа во вкладке «Фото N» и [data-photo-count] (заголовок панели, метка «Все фото · N») -----
  const grid = document.querySelector('[data-photo-grid]');
  if (grid) {
    const counters = document.querySelectorAll('[data-photo-count], [data-tabs] a[href="#photos"] .tabs__count');
    const empty = document.querySelector('[data-photo-empty]');

    const update = () => {
      const left = grid.children.length;
      counters.forEach((el) => { el.textContent = left; });
      grid.classList.toggle('uni-photos--few', left <= 2);
      grid.hidden = left === 0;
      if (empty) empty.hidden = left !== 0;
    };

    grid.querySelectorAll('img').forEach((img) => onBroken(img, () => {
      const item = img.closest('li');
      if (!item || !item.isConnected) return;
      item.remove();
      update();
    }));
  }

  // ----- Плитка «Фото»: лента со scroll-snap, кнопки ‹ › по кругу, счётчик «n / 5» -----
  const tile = document.querySelector('[data-photo-tile]');
  const track = tile && tile.querySelector('[data-photo-track]');
  if (!track) return;

  const prev = tile.querySelector('[data-photo-prev]');
  const next = tile.querySelector('[data-photo-next]');
  const counter = tile.querySelector('[data-photo-counter]');
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const slides = () => [...track.children];

  // Целевое фото, пока лента едет после нажатия кнопки. Следующее нажатие считается от него, а не от
  // scrollLeft посреди анимации; счётчик тоже показывает его (иначе при 5 → 1 мелькнули бы 4, 3, 2)
  let target = null;
  let settleTimer = 0;

  // Текущее фото по прокрутке: все слайды шириной в ленту
  const fromScroll = () => Math.round(track.scrollLeft / Math.max(track.clientWidth, 1));
  const current = () => Math.min(target ?? fromScroll(), slides().length - 1);

  function update() {
    if (counter) counter.textContent = `${current() + 1} / ${slides().length}`;
  }

  function go(step) {
    const count = slides().length;
    if (count < 2) return;
    target = (current() + step + count) % count; // с последнего — на первое и обратно
    update();
    track.scrollTo({ left: target * track.clientWidth, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
  }

  if (prev) prev.addEventListener('click', () => go(-1));
  if (next) next.addEventListener('click', () => go(1));

  // Прокрутка закончилась — цель достигнута (scrollend; где его нет — пауза в прокрутке 150 мс).
  // Свайп пальцем: цели нет, счётчик идёт за scrollLeft
  function settle() {
    clearTimeout(settleTimer);
    target = null;
    update();
  }
  let frame = 0;
  track.addEventListener('scroll', () => {
    clearTimeout(settleTimer);
    settleTimer = setTimeout(settle, 150);
    if (target !== null || frame) return;
    frame = requestAnimationFrame(() => { frame = 0; update(); });
  }, { passive: true });
  track.addEventListener('scrollend', settle);

  // Битое фото убираем из ленты. Осталось одно — без кнопок и счётчика.
  // Не осталось ни одного — плитки нет, правая колонка перестраивается (классы .uni-side)
  function remove(img) {
    const slide = img.closest('.uni-photo-tile__slide');
    if (!slide || !slide.isConnected) return;
    slide.remove();
    target = null;
    const count = slides().length;
    if (count === 0) {
      const side = tile.closest('[data-uni-side]');
      tile.remove();
      if (side) {
        side.classList.remove('uni-side--photo');
        if (!side.children.length) side.remove();
      }
      return;
    }
    if (count === 1) [prev, next, counter].forEach((el) => el && el.remove());
    update();
  }

  slides().forEach((slide) => {
    const img = slide.querySelector('img');
    if (img) onBroken(img, remove);
  });
  update();
})();
