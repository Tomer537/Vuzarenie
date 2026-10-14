// Плавное раскрытие папок факультетов и строк программ на странице вуза (визуальный план v3, 11.3, 12.19).
// <details> остаётся: без JS и при «уменьшить движение» всё раскрывается мгновенно, как обычный <details>.
// С JS клик (и Enter/Space — они тоже дают click) по summary перехватывается: содержимое — не сам <details>, а его
// блок (.faculty__programs, .program-row__body) — растёт по высоте от 0 и проявляется (opacity, лёгкий сдвиг как у
// .reveal) за --disclosure-dur (400 мс, --ease, как у меню телефона). Закрытие — обратно: на время анимации <details>
// остаётся open, но получает .is-closing — стили «открыто» (заливка, стрелка) снимаются сразу, а атрибут open
// снимается, когда содержимое свернулось.
//
// Высота анимируется вопреки 11.1 («никогда height»): иначе список не раскрыть плавно [допущение]. Только через
// Web Animations API на одном блоке, пока идёт анимация; в покое высота обычная (auto).
// Быстрые повторные клики: анимация разворачивается с текущей высоты, а не с начала.
// Программное раскрытие (tabs.js: переход по #program-<id>) — мгновенное, через window.navDisclosure.open():
// оно же обрывает идущую анимацию, чтобы закрытие не спрятало только что открытую строку.
// Кнопка «В мой список» и ссылки внутри summary строку не раскрывают — у них своё действие.
//
// Прокрутка страницы идёт синхронно с анимацией и по её же кривой: каждый кадр читаем eased-прогресс самой
// WAAPI-анимации (effect.getComputedTiming().progress) — ни своей длительности, ни своего easing нет.
// Верхняя граница видимой области — низ закреплённой шапки (--header-offset + --header-space) + SCROLL_GAP.
//   Открытие: блок помещается в окно — докручиваем на минимум, чтобы низ был виден (видно и так — не крутим);
//   не помещается — верх summary встаёт под шапку, дальше не крутим.
//   Закрытие: summary остаётся на месте окна, пока блок сворачивается; оказался бы под шапкой или ниже окна —
//   плавно возвращается в видимую зону. Упереться в конец страницы и «съехать» вниз можно только если страница
//   стала короче окна: дальше прокручивать нечего.
// Колесо, касание, клавиши прокрутки и нажатие мыши (полоса прокрутки) во время анимации отключают автопрокрутку.
(() => {
  const root = getComputedStyle(document.documentElement);
  const token = (name, fallback) => {
    const value = parseFloat(root.getPropertyValue(name));
    return Number.isFinite(value) ? value : fallback;
  };
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const SELECTOR = 'details.faculty, details.program-row, details.program-card__how';

  const running = new WeakMap(); // <details> → { animation, opening, stopScroll }
  const SCROLL_GAP = 16; // запас от шапки и от низа окна, px
  const SCROLL_KEYS = new Set(['PageUp', 'PageDown', 'Home', 'End', 'ArrowUp', 'ArrowDown', ' ']);
  const summaryOf = (details) => details.querySelector(':scope > summary');
  const topInset = () => token('--header-offset', 0) + token('--header-space', token('--header-h', 56)) + SCROLL_GAP;

  // Покадровый цикл: update(progress) каждый кадр, пока идёт animation; в конце — update(1).
  // Возвращает stop() — прекратить без финального кадра (cancel, прокрутка пользователем).
  function followScroll(animation, update) {
    let frame = 0;
    let stopped = false;
    const events = ['wheel', 'touchmove', 'mousedown', 'keydown'];
    const onUser = (event) => {
      if (event.type === 'keydown' && !SCROLL_KEYS.has(event.key)) return;
      stop();
    };
    function stop() {
      if (stopped) return;
      stopped = true;
      cancelAnimationFrame(frame);
      events.forEach((name) => window.removeEventListener(name, onUser));
    }
    function tick() {
      if (stopped) return;
      if (animation.playState === 'running') {
        update(animation.effect.getComputedTiming().progress ?? 0);
        frame = requestAnimationFrame(tick);
      } else {
        if (animation.playState === 'finished') update(1);
        stop();
      }
    }
    events.forEach((name) => window.addEventListener(name, onUser, { passive: true }));
    frame = requestAnimationFrame(tick);
    return stop;
  }

  // Открытие: details уже open, содержимое в конечной высоте (анимация ещё не запущена) — меряем конец заранее
  function planOpen(details) {
    const top = summaryOf(details).getBoundingClientRect().top;
    const bottom = details.getBoundingClientRect().bottom;
    const inset = topInset();
    const room = window.innerHeight - inset - SCROLL_GAP;
    const delta = bottom - top > room
      ? top - inset                                         // выше окна: верх строки под шапку
      : Math.max(0, bottom + SCROLL_GAP - window.innerHeight); // помещается: минимум, чтобы низ был виден
    if (Math.abs(delta) < 1) return null;
    const start = window.scrollY;
    return (progress) => window.scrollTo({ top: start + delta * progress, behavior: 'instant' });
  }

  // Закрытие: summary держим на месте окна (или плавно ведём в видимую зону)
  function planClose(details) {
    const summary = summaryOf(details);
    const rect = summary.getBoundingClientRect();
    const inset = topInset();
    const desired = Math.max(inset, Math.min(rect.top, window.innerHeight - rect.height - SCROLL_GAP));
    return (progress) => {
      const diff = summary.getBoundingClientRect().top - (rect.top + (desired - rect.top) * progress);
      if (Math.abs(diff) > 0.5) window.scrollBy({ top: diff, behavior: 'instant' });
    };
  }

  const contentOf = (details) => details.querySelector(
    details.matches('.faculty') ? ':scope > .faculty__programs'
      : details.matches('.program-card__how') ? ':scope > .program-card__how-body' : ':scope > .program-row__body',
  );

  function settle(details, content) {
    content.style.overflow = '';
    running.delete(details);
  }

  // Мгновенно (без анимации), обрывая идущую
  function setOpen(details, open) {
    const state = running.get(details);
    if (state) {
      state.stopScroll?.();
      state.animation.cancel();
      const content = contentOf(details);
      if (content) settle(details, content);
    }
    details.classList.remove('is-closing');
    details.open = open;
  }

  function animate(details, opening) {
    const content = contentOf(details);
    if (!content || !details.animate) { setOpen(details, opening); return; }

    // Откуда: с нуля (или с полной высоты при закрытии) или с текущего места, если анимация уже идёт
    const state = running.get(details);
    const cs = getComputedStyle(content);
    const current = state ? {
      height: content.getBoundingClientRect().height,
      opacity: cs.opacity,
      transform: cs.transform === 'none' ? 'translateY(0px)' : cs.transform,
      padding: parseFloat(cs.paddingBottom),
    } : null;
    if (state) { state.stopScroll?.(); state.animation.cancel(); }

    if (opening) {
      details.classList.remove('is-closing');
      details.open = true;
    } else {
      details.classList.add('is-closing');
    }

    // Естественная высота и нижний отступ блока (после cancel и открытия — без анимации)
    const natural = content.getBoundingClientRect().height;
    const naturalPadding = parseFloat(getComputedStyle(content).paddingBottom);
    const shift = `translateY(${-token('--reveal-shift', 16) / 2}px)`;
    const hidden = { height: '0px', paddingBottom: '0px', opacity: 0, transform: shift };
    const shown = { height: `${natural}px`, paddingBottom: `${naturalPadding}px`, opacity: 1, transform: 'translateY(0px)' };
    const from = current
      ? { height: `${current.height}px`, paddingBottom: `${current.padding}px`, opacity: current.opacity, transform: current.transform }
      : (opening ? hidden : shown);
    const to = opening ? shown : hidden;

    // План прокрутки — до animate(): пока анимация не запущена, блок в конечной высоте и конец можно измерить
    const update = opening ? planOpen(details) : planClose(details);
    content.style.overflow = 'hidden';
    const animation = content.animate([from, to], {
      duration: token('--dur-slow', 400),
      easing: root.getPropertyValue('--ease').trim() || 'ease',
    });
    running.set(details, { animation, opening, stopScroll: update && followScroll(animation, update) });
    animation.onfinish = () => {
      if (running.get(details)?.animation !== animation) return;
      if (!opening) {
        details.open = false;
        details.classList.remove('is-closing');
      }
      settle(details, content);
    };
    // cancel (быстрый повторный клик, программное раскрытие) состояние сам приводит в порядок вызвавший его код
  }

  document.addEventListener('click', (event) => {
    const summary = event.target.closest('summary');
    if (!summary || event.defaultPrevented) return;
    const details = summary.parentElement;
    if (!details.matches(SELECTOR)) return;
    // Кнопка «В мой список», ссылки и поля внутри summary — со своим действием
    const control = event.target.closest('a, button, input, select, textarea');
    if (control && summary.contains(control)) return;
    if (reduceMotion.matches) return; // нативное мгновенное раскрытие
    event.preventDefault();
    const state = running.get(details);
    // Идёт открытие — закрываем, идёт закрытие — открываем; в покое — по атрибуту
    const opening = state ? !state.opening : !details.open;
    animate(details, opening);
  });

  window.navDisclosure = { open: (details) => setOpen(details, true) };
})();
