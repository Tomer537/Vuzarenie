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
(() => {
  const root = getComputedStyle(document.documentElement);
  const token = (name, fallback) => parseFloat(root.getPropertyValue(name)) || fallback;
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const SELECTOR = 'details.faculty, details.program-row';

  const running = new WeakMap(); // <details> → { animation, opening }

  const contentOf = (details) => details.querySelector(
    details.matches('.faculty') ? ':scope > .faculty__programs' : ':scope > .program-row__body',
  );

  function settle(details, content) {
    content.style.overflow = '';
    running.delete(details);
  }

  // Мгновенно (без анимации), обрывая идущую
  function setOpen(details, open) {
    const state = running.get(details);
    if (state) {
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
    if (state) { state.animation.cancel(); }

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

    content.style.overflow = 'hidden';
    const animation = content.animate([from, to], {
      duration: token('--dur-slow', 400),
      easing: root.getPropertyValue('--ease').trim() || 'ease',
    });
    running.set(details, { animation, opening });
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
