// Движение (визуальный план v3, раздел 11): параллакс фигур, всплытие блоков,
// прорисовка графиков и рост полос при появлении, автоскрытие уведомлений.
// При «уменьшить движение» и без IntersectionObserver ничего не прячется и не двигается:
// класс has-motion не ставится, и CSS показывает всё в конечном виде.
// window.navMotion.refresh(root) — разметить блоки и графики, вставленные после загрузки
// (живой подбор, live-podbor.js); без движения ничего не делает — новое и так видно целиком.
(() => {
  window.navMotion = { refresh() {} };

  const html = document.documentElement;
  const css = getComputedStyle(html);
  const token = (name, fallback) => parseFloat(css.getPropertyValue(name)) || fallback;

  // ----- Уведомления (12.16): работают и при «уменьшить движение» -----
  const TOAST_MS = 4000;
  document.querySelectorAll('.toast').forEach((toast) => {
    const hide = () => {
      toast.classList.add('is-hiding');
      setTimeout(() => toast.remove(), token('--dur-base', 200));
    };
    toast.querySelector('[data-toast-close]')?.addEventListener('click', hide);
    setTimeout(hide, TOAST_MS);
  });

  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  if (!('IntersectionObserver' in window)) return;
  html.classList.add('has-motion');

  // ----- Параллакс (11.4) -----
  // Контент — ближний слой, фигуры за ним. Фигура сдвигается вниз на долю прокрутки,
  // то есть отстаёт от контента; доли — токены --parallax-<глубина>.
  const lag = {
    giant: token('--parallax-giant', 0.35),
    far: token('--parallax-far', 0.30),
    mid: token('--parallax-mid', 0.20),
    near: token('--parallax-near', 0.10),
  };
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

  // ----- Всплытие блоков (11.5) -----
  // Всплывают блоки, а не строки: явно помеченные .reveal и типовые блоки ниже.
  // Видимое при загрузке (первый экран) показывается сразу, без мигания [допущение].
  const REVEAL = [
    '.reveal',
    '.compose > *',
    '.section > h2',
    '.empty',
    '.auth',
    '.comment:not(.comment--reply)',
  ].join(', ');
  const MAX_QUEUE = 6;
  const stagger = token('--stagger', 60);

  // После всплытия класс снимаем: у карточек снова работают их собственные переходы
  const finish = (event) => {
    if (event.target !== event.currentTarget) return;
    const el = event.currentTarget;
    el.classList.remove('reveal', 'is-visible');
    el.style.transitionDelay = '';
    el.removeEventListener('transitionend', finish);
  };

  const revealIO = new IntersectionObserver((entries) => {
    let i = 0;
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const el = entry.target;
      el.style.transitionDelay = `${Math.min(i, MAX_QUEUE - 1) * stagger}ms`;
      el.addEventListener('transitionend', finish);
      el.classList.add('is-visible');
      revealIO.unobserve(el);
      i += 1;
    });
  }, { threshold: 0.15 });

  const revealIn = (root) => root.querySelectorAll(REVEAL).forEach((el) => {
    // Вложенный блок всплывает вместе с родителем, отдельно — нет
    if (el.parentElement.closest('.reveal')) return;
    if (el.getBoundingClientRect().top < window.innerHeight) {
      el.classList.remove('reveal');
      return;
    }
    el.classList.add('reveal');
    revealIO.observe(el);
  });

  // ----- Графики (10.3): линия прорисовывается, полосы растут — один раз -----
  // Холст тянется неравномерно (preserveAspectRatio="none", линия non-scaling-stroke),
  // поэтому штрих считается в пикселях экрана: длину ломаной меряем по экранным точкам.
  // Пунктир платного не прорисовываем: dasharray занят пунктиром, линия просто проявляется.
  const screenLength = (line) => {
    const ctm = line.getScreenCTM();
    if (!ctm || !line.points) return line.getTotalLength();
    let len = 0;
    let prev;
    for (const p of line.points) {
      const q = new DOMPoint(p.x, p.y).matrixTransform(ctm);
      if (prev) len += Math.hypot(q.x - prev.x, q.y - prev.y);
      prev = q;
    }
    return len;
  };
  const measureIn = (root) => root.querySelectorAll('.js-draw:not(.chart__line--paid)').forEach((line) => {
    line.style.setProperty('--len', Math.ceil(screenLength(line)));
    // После прорисовки снимаем штрих: при смене ширины окна в линии не появятся разрывы
    line.addEventListener('transitionend', () => line.classList.add('is-done'), { once: true });
  });
  const barStep = token('--stagger-bars', 90);
  const dataIO = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const box = entry.target;
      box.classList.add('is-drawn');
      box.querySelectorAll('.js-draw').forEach((line) => line.classList.add('is-drawn'));
      box.querySelectorAll('.bar__fill').forEach((bar, i) => {
        bar.style.transitionDelay = `${i * barStep}ms`;
        bar.classList.add('is-visible');
      });
      dataIO.unobserve(box);
    });
  }, { threshold: 0.15 });
  const drawIn = (root) => root.querySelectorAll('.chart, .bars').forEach((box) => dataIO.observe(box));

  revealIn(document);
  measureIn(document);
  drawIn(document);
  // Новые узлы размечаются так же, как при загрузке (только после вставки в документ:
  // длину линии меряем по экранным точкам)
  window.navMotion.refresh = (root) => {
    revealIn(root);
    measureIn(root);
    drawIn(root);
  };
})();
