// Страница «Как пользоваться»: маршрут на фоне (визуальный план v3, 13), как маршрут теста: кривая вдоль глав,
// остановка у «Шаг N» каждой главы и логотип в конце; пройденная часть дорисовывается по прокрутке.
// Кривая — змейка вдоль левой полосы глав, строится по реальным позициям глав (пересчёт при изменении размера),
// на конце пройденной части светится точка-путник. От 1024 px. Без JS маршрута нет.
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

  let ticks = [];
  let keys = [];        // опорные точки прокрутки → доля пути: {y, p}; у остановки две точки с одной долей (площадка)
  let pcts = [];        // доля длины кривой в каждой точке, 0–100
  let done = null;
  let ahead = null;
  let head = null;
  let pulse = null;
  let length = 0;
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
    const start = { x: X, y: Math.max(marks[0].y - 170, 0) };
    const end = { x: X, y: marks[marks.length - 1].y + 140 };

    // Змейка вдоль левой полосы глав: плавные S-образные полуволны (вертикальные касательные), на остановках
    // и на концах кривая ровно в центре полосы. Полоса свободна от текста, поэтому текст кривая не задевает
    const AMP = 20;
    const STEP = 150;
    const parts = [`M${X} ${start.y}`];
    const stopAt = [];
    let sign = 1;
    const lane = (y0, y1) => {
      const n = Math.max(3, Math.round((y1 - y0) / STEP));
      const step = (y1 - y0) / n;
      let px = X;
      let py = y0;
      for (let i = 1; i <= n; i++) {
        const x = i === n ? X : X + sign * AMP;
        sign = -sign;
        const y = y0 + step * i;
        parts.push(`C${px} ${py + step / 2} ${x} ${y - step / 2} ${x} ${y}`);
        px = x;
        py = y;
      }
    };
    lane(start.y, marks[0].y);
    stopAt.push(parts.length - 1);
    for (let i = 1; i < marks.length; i++) {
      lane(marks[i - 1].y, marks[i].y);
      stopAt.push(parts.length - 1);
    }
    lane(marks[marks.length - 1].y, end.y);
    const d = parts.join(' ');
    ahead = el('path', { class: 'story-route__ahead', d });
    done = el('path', { class: 'story-route__done', d, pathLength: 100, 'stroke-dashoffset': 100 });

    // Длина кривой до каждой остановки — по частичным путям; pcts: старт, остановки, финиш
    const probe = el('path', { d, fill: 'none', stroke: 'none' });
    const total = probe.getTotalLength();
    length = total;
    const at = (index) => {
      probe.setAttribute('d', parts.slice(0, index + 1).join(' '));
      return (probe.getTotalLength() / total) * 100;
    };
    pcts = [0, ...stopAt.map(at), 100];
    probe.remove();

    // Остановки: большие у «Шаг N» и малые засечки на третях пути между ними. У каждой короткая площадка
    // (±D по прокрутке), между ними точка едет с разгоном и торможением (smoothstep) — путь распределён по всей
    // прокрутке, без рывков. Малая засечка стоит на кривой там, где точка оказывается на трети расстояния
    const BIG = 55;
    const SMALL = 14;
    const lastMark = marks.length - 1;
    keys = [{ y: start.y, p: 0 }];
    ticks = [];
    marks.forEach((m, i) => {
      keys.push({ y: m.y - BIG, p: pcts[i + 1] });
      keys.push({ y: m.y + BIG, p: pcts[i + 1] });
      if (i === lastMark) return;
      [1 / 3, 2 / 3].forEach((k) => {
        const y = m.y + (marks[i + 1].y - m.y) * k;
        const pct = pcts[i + 1] + (pcts[i + 2] - pcts[i + 1]) * k;
        keys.push({ y: y - SMALL, p: pct });
        keys.push({ y: y + SMALL, p: pct });
        const point = ahead.getPointAtLength((total * pct) / 100);
        ticks.push({ pct, el: el('circle', { class: 'story-route__tick', cx: point.x, cy: point.y, r: 3 }) });
      });
    });
    keys.push({ y: Math.max(end.y, marks[lastMark].y + BIG + 80), p: 100 });
    keys.forEach((k, i) => { if (i && k.y <= keys[i - 1].y) k.y = keys[i - 1].y + 1; });

    stops = [];
    rings = [];
    marks.forEach((m) => {
      rings.push(el('circle', { class: 'story-route__ring', cx: m.x, cy: m.y, r: 11 }));
      stops.push(el('circle', { class: 'story-route__stop', cx: m.x, cy: m.y, r: 4.5 }));
    });
    pulse = el('circle', { class: 'story-route__pulse', r: 6 });
    head = el('circle', { class: 'story-route__head', r: 5 });
    // Тот же SVG, что в шапке; размер из токена маршрута, центр в конце кривой.
    const markSize = parseFloat(getComputedStyle(story).getPropertyValue('--route-mark'));
    finish = el('g', { class: 'story-route__finish', transform: `translate(${end.x - markSize / 2} ${end.y - markSize / 2})` });
    const logo = document.querySelector('.site-header__mark');
    if (logo) {
      const mark = logo.cloneNode(true);
      mark.removeAttribute('class');
      mark.setAttribute('width', markSize);
      mark.setAttribute('height', markSize);
      finish.appendChild(mark);
    }
    update(true);  // после построения сразу на месте, без «доезда»
  }

  // Целевое положение по прокрутке: «фокус» — линия на 55% высоты окна; по опорным точкам keys находим положение
  // на кривой (0–100), на остановках — площадка
  function targetFromScroll() {
    const y = innerHeight * 0.55 - story.getBoundingClientRect().top;
    if (y <= keys[0].y) return 0;
    for (let i = 1; i < keys.length; i++) {
      if (y <= keys[i].y) {
        const t = (y - keys[i - 1].y) / (keys[i].y - keys[i - 1].y);
        return keys[i - 1].p + (keys[i].p - keys[i - 1].p) * t * t * (3 - 2 * t);  // разгон и торможение
      }
    }
    return 100;
  }

  function render(p) {
    done.setAttribute('stroke-dashoffset', 100 - p);
    // Путник: светящаяся точка на конце пройденной части (в начале и в самом конце скрыта)
    const point = ahead.getPointAtLength((length * p) / 100);
    [head, pulse].forEach((node) => {
      node.setAttribute('cx', point.x);
      node.setAttribute('cy', point.y);
      node.classList.toggle('is-hidden', p <= 0.3 || p >= 99.5);
    });
    let current = -1;
    stops.forEach((stop, i) => {
      const passed = p >= pcts[i + 1] - 0.01;
      stop.classList.toggle('is-passed', passed);
      if (passed) current = i;
    });
    rings.forEach((ring, i) => ring.classList.toggle('is-current', i === current));
    ticks.forEach((tick) => tick.el.classList.toggle('is-passed', p >= tick.pct - 0.01));
    finish.classList.toggle('is-finished', p >= 99.5);
  }

  // Плавность: линия и точка не прыгают за прокруткой, а догоняют целевое положение (постоянная времени TAU мс, небольшая: отзывчиво, но без рывков;
  // не зависит от частоты кадров). При «уменьшить движение» — сразу на месте
  const TAU = 80;
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  let target = 0;
  let shown = 0;
  let last = 0;
  let running = false;

  function tick(now) {
    const dt = Math.min(now - last, 64);
    last = now;
    shown += (target - shown) * (1 - Math.exp(-dt / TAU));
    if (Math.abs(target - shown) < 0.02) shown = target;
    render(shown);
    if (shown !== target) requestAnimationFrame(tick);
    else running = false;
  }

  function update(jump = false) {
    if (!done) return;
    target = targetFromScroll();
    if (jump || calm.matches) {
      shown = target;
      render(shown);
    } else if (!running) {
      running = true;
      last = performance.now();
      requestAnimationFrame(tick);
    }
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
