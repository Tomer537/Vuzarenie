// Фото вуза: битые картинки во вкладке «Фото».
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

  // ----- Вкладка «Фото»: числа во вкладке «Фото N» и [data-photo-count] (заголовок панели) -----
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
})();
