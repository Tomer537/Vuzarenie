// Главная-экскурсия: маршрут на фоне (визуальный план v3, 13), как маршрут теста: кривая вдоль глав,
// остановка у «Шаг N» каждой главы и ромб с кругом в конце; пройденная часть дорисовывается по прокрутке.
// Кривая строится по реальным позициям глав (пересчёт при изменении размера), от 1024 px. Без JS маршрута нет.
(() => {
  const story = document.querySelector('[data-story]');
  const chapters = story ? [...story.querySelectorAll('[data-chapter]')] : [];
  if (!story || chapters.length < 2) return;

  const NS = 'http://www.w3.org/2000/svg';
  const wide = matchMedia('(min-width: 1024px)');
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('class', 'story-route');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  story.prepend(svg);

  const el = (name, attrs, parent = svg) => {
    const node = document.createElementNS(NS, name);
    Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
    parent.appendChild(node);
    return node;
  };

  let ys = [];          // y точек маршрута: старт, остановки, финиш
  let pcts = [];        // доля длины кривой в каждой точке, 0–100
  let done = null;
  let stops = [];
  let rings = [];
  let finish = null;

  // Положение элемента внутри story: offsetTop не зависит от transform всплытия блоков
  const topIn = (node) => {
    let y = 0;
    for (let n = node; n && n !== story; n = n.offsetParent) y += n.offsetTop;
    return y;
  };

  function build() {
    svg.replaceChildren();
    if (!wide.matches) return;

    const w = story.offsetWidth;
    const h = story.offsetHeight;
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);

    const X = 24;
    const marks = chapters.map((c) => {
      const label = c.querySelector('.chapter__step');
      return { x: X, y: topIn(label) + label.offsetHeight / 2 };
    });
    const start = { x: X + 70, y: Math.max(marks[0].y - 150, 0) };
    const end = { x: X + 90, y: marks[marks.length - 1].y + 170 };

    // Кривая идёт по левой полосе, а в зазорах между главами выходит плавной петлёй вправо:
    // поля глав (padding) свободны от текста, поэтому текст кривая не пересекает
    const loops = [150, 230, 130, 200].map((k) => k * Math.min(w / 1200, 1));
    const parts = [`M${start.x} ${start.y}`];
    const stopAt = [];
    parts.push(`C${start.x} ${start.y + 40} ${X} ${marks[0].y - 80} ${X} ${marks[0].y}`);
    stopAt.push(parts.length - 1);
    for (let i = 0; i < chapters.length - 1; i++) {
      const c = chapters[i];
      const next = chapters[i + 1];
      const padEnd = parseFloat(getComputedStyle(c).paddingBottom) || 0;
      const padStart = parseFloat(getComputedStyle(next).paddingTop) || 0;
      const yA = topIn(c) + c.offsetHeight - padEnd + 12;
      const yB = topIn(next) + padStart - 12;
      const k = loops[i % loops.length] * 1.34;
      parts.push(`L${X} ${yA}`);
      parts.push(`C${X + k} ${yA} ${X + k} ${yB} ${X} ${yB}`);
      parts.push(`L${X} ${marks[i + 1].y}`);
      stopAt.push(parts.length - 1);
    }
    parts.push(`C${X} ${marks[marks.length - 1].y + 70} ${end.x} ${end.y - 80} ${end.x} ${end.y}`);
    const last = parts.length - 1;
    const d = parts.join(' ');
    ys = [start.y, ...marks.map((m) => m.y), end.y];

    el('path', { class: 'story-route__ahead', d });
    done = el('path', { class: 'story-route__done', d, pathLength: 100, 'stroke-dashoffset': 100 });

    // Длина кривой до каждой остановки — по частичным путям; pcts: старт, остановки, финиш
    const probe = el('path', { d, fill: 'none', stroke: 'none' });
    const total = probe.getTotalLength();
    const at = (index) => {
      probe.setAttribute('d', parts.slice(0, index + 1).join(' '));
      return (probe.getTotalLength() / total) * 100;
    };
    pcts = [0, ...stopAt.map(at), 100];
    probe.remove();

    stops = [];
    rings = [];
    marks.forEach((m) => {
      rings.push(el('circle', { class: 'story-route__ring', cx: m.x, cy: m.y, r: 11 }));
      stops.push(el('circle', { class: 'story-route__stop', cx: m.x, cy: m.y, r: 4.5 }));
    });
    // Ромб с кругом, как знак логотипа (_header.html): 24 × 24, центр в конце кривой
    finish = el('g', { class: 'story-route__finish', transform: `translate(${end.x - 12} ${end.y - 12})` });
    el('path', { d: 'M12 2.5 21.5 12 12 21.5 2.5 12z' }, finish);
    el('circle', { cx: 12, cy: 12, r: 3.5 }, finish);
    update();
  }

  function update() {
    if (!done) return;
    // «Фокус» — линия на 55% высоты окна; по ней находим положение на кривой между соседними точками
    const y = innerHeight * 0.55 - story.getBoundingClientRect().top;
    let p = 100;
    if (y <= ys[0]) p = 0;
    else {
      for (let i = 1; i < ys.length; i++) {
        if (y <= ys[i]) {
          p = pcts[i - 1] + ((y - ys[i - 1]) / (ys[i] - ys[i - 1])) * (pcts[i] - pcts[i - 1]);
          break;
        }
      }
    }
    done.setAttribute('stroke-dashoffset', 100 - p);
    let current = -1;
    stops.forEach((stop, i) => {
      const passed = p >= pcts[i + 1] - 0.01;
      stop.classList.toggle('is-passed', passed);
      if (passed) current = i;
    });
    rings.forEach((ring, i) => ring.classList.toggle('is-current', i === current));
    finish.classList.toggle('is-finished', p >= 99.5);
  }

  let ticking = false;
  addEventListener('scroll', () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { ticking = false; update(); });
  }, { passive: true });

  if ('ResizeObserver' in window) new ResizeObserver(build).observe(story);
  wide.addEventListener('change', build);
  addEventListener('load', build);
  build();
})();
