// Просмотр фото вуза поверх страницы (вкладка «Фото»).
// Клик по превью открывает <dialog> с фото. Листать: кнопки ‹ ›, стрелки ←/→, свайп на телефоне.
// Закрыть: ×, Esc или клик по тёмному фону. Без JS превью — обычные ссылки на фото.
(() => {
  const dialog = document.querySelector('[data-photo-viewer]');
  const links = [...document.querySelectorAll('[data-photo]')];
  if (!dialog || !links.length || typeof dialog.showModal !== 'function') return;

  const img = dialog.querySelector('[data-viewer-img]');
  const count = dialog.querySelector('[data-viewer-count]');
  const prevBtn = dialog.querySelector('[data-viewer-prev]');
  const nextBtn = dialog.querySelector('[data-viewer-next]');
  const single = links.length === 1;
  let index = 0;
  let opener = null; // превью, с которого открыли: после закрытия фокус вернётся на него

  prevBtn.hidden = single;
  nextBtn.hidden = single;

  function show(i) {
    index = (i + links.length) % links.length; // с последнего — на первое и обратно
    const thumb = links[index].querySelector('img');
    img.src = links[index].href;
    img.alt = thumb ? thumb.alt : '';
    count.textContent = `${index + 1} / ${links.length}`;
    // Соседние фото грузим заранее — листание без задержки
    [index - 1, index + 1].forEach((j) => {
      const link = links[(j + links.length) % links.length];
      new Image().src = link.href;
    });
  }

  links.forEach((link, i) => {
    link.addEventListener('click', (event) => {
      event.preventDefault();
      opener = link;
      show(i);
      dialog.showModal();
      document.documentElement.classList.add('is-viewer-open'); // страница под фото не прокручивается
    });
  });

  dialog.addEventListener('close', () => {
    document.documentElement.classList.remove('is-viewer-open');
    if (opener) opener.focus({ preventScroll: true });
  });

  dialog.querySelector('[data-viewer-close]').addEventListener('click', () => dialog.close());
  prevBtn.addEventListener('click', () => show(index - 1));
  nextBtn.addEventListener('click', () => show(index + 1));

  // Клик мимо фото и кнопок (по тёмному фону) — закрыть
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });

  dialog.addEventListener('keydown', (event) => {
    if (single) return;
    if (event.key === 'ArrowLeft') { event.preventDefault(); show(index - 1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); show(index + 1); }
  });

  // Свайп: палец сдвинулся по горизонтали больше чем на 50 px — листаем
  let startX = null;
  dialog.addEventListener('touchstart', (event) => { startX = event.touches[0].clientX; }, { passive: true });
  dialog.addEventListener('touchend', (event) => {
    if (startX === null || single) return;
    const dx = event.changedTouches[0].clientX - startX;
    startX = null;
    if (Math.abs(dx) > 50) show(dx < 0 ? index + 1 : index - 1);
  });
})();
