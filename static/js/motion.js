// Движение (план 9.4–9.6): параллакс слоя фигур и всплытие блоков при прокрутке.
// При «уменьшить движение» ничего не запускается: фигуры стоят, блоки видны сразу.
(() => {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  // ----- Параллакс -----
  // Контент — самый ближний слой, фигуры за ним. Все фигуры сдвигаются вниз на долю
  // прокрутки, то есть отстают от контента; дальние отстают сильнее ближних.
  const lag = { far: 0.30, mid: 0.20, near: 0.10 };
  const figs = Array.from(document.querySelectorAll('.fig'), (el) => ({
    el,
    k: lag[el.dataset.depth] ?? lag.mid,
  }));

  if (figs.length > 0) {
    let ticking = false;
    const update = () => {
      const y = window.scrollY;
      figs.forEach(({ el, k }) => { el.style.transform = `translate3d(0, ${y * k}px, 0)`; });
      ticking = false;
    };
    addEventListener('scroll', () => {
      if (!ticking) {
        requestAnimationFrame(update);
        ticking = true;
      }
    }, { passive: true });
    update();
  }

  // ----- Всплытие блоков -----
  // Блоки, которые всплывают: заголовки разделов, карточки, таблицы, формы, комментарии.
  // Класс .reveal ставится здесь, а не в шаблонах, и только тем блокам, что ниже
  // первого экрана: видимое при загрузке показывается сразу, без мигания [допущение].
  const REVEAL = [
    '.section > h2',
    '.card',
    '.direction',
    '.table-wrap',
    '.auth',
    '.question',
    '.comment:not(.comment--reply)',
    '.reveal',
  ].join(', ');
  const MAX_QUEUE = 6;
  const stagger = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--stagger')) || 60;

  const below = [...document.querySelectorAll(REVEAL)].filter(
    (el) => el.getBoundingClientRect().top > window.innerHeight,
  );
  if (below.length === 0 || !('IntersectionObserver' in window)) return;

  // После всплытия класс снимаем: у карточек снова работают их собственные переходы
  const finish = (event) => {
    if (event.target !== event.currentTarget) return;
    const el = event.currentTarget;
    el.classList.remove('reveal', 'is-visible');
    el.style.transitionDelay = '';
    el.removeEventListener('transitionend', finish);
  };

  const io = new IntersectionObserver((entries) => {
    let i = 0;
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const el = entry.target;
      el.style.transitionDelay = `${Math.min(i, MAX_QUEUE - 1) * stagger}ms`;
      el.addEventListener('transitionend', finish);
      el.classList.add('is-visible');
      io.unobserve(el);
      i += 1;
    });
  }, { threshold: 0.15 });

  below.forEach((el) => {
    el.classList.add('reveal');
    io.observe(el);
  });
})();
