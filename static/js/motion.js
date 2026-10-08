// Движение (визуальный план v3, раздел 11): параллакс фигур, всплытие блоков,
// прорисовка графиков и рост полос при появлении, прорисовка гигантской фигуры результата теста,
// автоскрытие уведомлений.
// При «уменьшить движение» и без IntersectionObserver ничего не прячется и не двигается:
// класс has-motion не ставится, и CSS показывает всё в конечном виде.
// window.navMotion.refresh(root) — разметить блоки и графики, вставленные после загрузки
// (живой подбор, live-podbor.js); без движения ничего не делает — новое и так видно целиком.
(() => {
  window.navMotion = { refresh() {} };

  const html = document.documentElement;
  const css = getComputedStyle(html);
  const token = (name, fallback) => parseFloat(css.getPropertyValue(name)) || fallback;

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
  // TODO: удалить после проверки шапки в Safari: флаг ?diag=nopar (templates/includes/_diag.html) выключает параллакс
  const noParallax = (document.documentElement.getAttribute('data-diag') || '').split(' ').includes('nopar');
  if (figs.length > 0 && !noParallax) {
    let ticking = false;
    const update = () => {
      const y = window.scrollY;
      const lite = html.classList.contains('lite');  // дальние и средние фигуры скрыты (layers.css), двигать их незачем
      figs.forEach(({ el, k }) => {
        if (lite && (el.dataset.depth === 'far' || el.dataset.depth === 'mid')) return;
        el.style.transform = `translate3d(0, ${y * k}px, 0)`;
      });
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

  // ----- Пауза вне экрана -----
  // Фигуры, лента новостей и прочие вечные анимации не крутятся там, где их не видно (layers.css, .is-idle).
  // Запас 200 px: движение возобновляется до того, как блок въедет в экран. Параллакс не трогаем: позиция должна быть верной.
  const idleIO = new IntersectionObserver((entries) => {
    entries.forEach((entry) => entry.target.classList.toggle('is-idle', !entry.isIntersecting));
  }, { rootMargin: '200px 0px' });
  document.querySelectorAll('.fig, .qfig, .ticker, .reel, .scale, .keep, .story-route').forEach((el) => idleIO.observe(el));
  const storyEl = document.querySelector('[data-story]');
  if (storyEl) new MutationObserver((_, mo) => {
    const route = storyEl.querySelector('.story-route');
    if (route) { idleIO.observe(route); mo.disconnect(); }
  }).observe(storyEl, { childList: true, subtree: true });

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

  // ----- Прорисовка гигантской фигуры (план дизайна теста v2, 6.3): один раз, линией -----
  // Только слой .figures--draw (страница результата). У гигантской линии non-scaling-stroke, а с ним
  // штрих считается в пикселях экрана: длину берём в единицах холста и умножаем на масштаб SVG.
  // Начинается после всплытия первого экрана; после прорисовки штрих снимаем (смена ширины окна).
  // Что-то не так — CSS через --fig-draw-wait сам проявит фигуру (layers.css).
  const drawGiant = (fig) => {
    const svg = fig.querySelector('svg');
    const ctm = svg && svg.getScreenCTM();
    if (!ctm) return;
    const scale = Math.hypot(ctm.a, ctm.b);
    const pad = token('--fig-giant-stroke', 1.5) * 2;  // скруглённый конец линии не торчит в начале
    const parts = [...svg.querySelectorAll('path, circle, ellipse, rect, line, polyline, polygon')];
    parts.forEach((part) => {
      const len = Math.ceil(part.getTotalLength() * scale + pad);
      part.style.strokeDasharray = `${len}px`;
      part.style.strokeDashoffset = `${len}px`;
    });
    fig.classList.add('is-drawing');
    svg.getBoundingClientRect();
    const duration = token('--dur-draw', 800);
    parts.forEach((part) => {
      part.style.transition = `stroke-dashoffset ${duration}ms var(--ease)`;
      part.style.strokeDashoffset = '0px';
    });
    setTimeout(() => parts.forEach((part) => {
      part.style.transition = '';
      part.style.strokeDasharray = '';
      part.style.strokeDashoffset = '';
    }), duration + 100);
  };
  document.querySelectorAll('.figures--draw .fig--giant').forEach((fig) => {
    setTimeout(() => {
      try { drawGiant(fig); } catch (error) { /* фигура проявится сама (layers.css) */ }
    }, stagger * 4);
  });

  revealIn(document);
  measureIn(document);
  drawIn(document);
  // Новые узлы размечаются так же, как при загрузке (только после вставки в документ:
  // длину линии меряем по экранным точкам)
  // Графики в закрытом <details> (строка программы): пока блок скрыт, браузер не пересчитывает стили, и при
  // раскрытии линия, точка и числа «доезжали» бы переходом от устаревшего состояния (линия на ~70 мс видна целиком,
  // уезжает и только потом рисуется). Поэтому на время разметки .is-settling гасит переходы графика,
  // стили пересчитываются сразу, и прорисовка стартует с чистого листа
  const settle = (root, mark) => {
    const charts = [...root.querySelectorAll('.chart:not(.is-drawn)')];
    charts.forEach((chart) => chart.classList.add('is-settling'));
    mark();
    charts.forEach((chart) => getComputedStyle(chart).opacity);  // пересчёт стилей без переходов
    charts.forEach((chart) => chart.classList.remove('is-settling'));
  };
  window.navMotion.refresh = (root) => {
    revealIn(root);
    settle(root, () => measureIn(root));
    drawIn(root);
  };
})();
