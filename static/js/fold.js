// Раскрытие одним механизмом (docs/Визуальный-план-v4.md, раздел 10): панели фразы-фильтра, «Ещё условия», баллы
// в подборе, папки факультетов и строки программ, «Ответить» в отзывах, выпадающий список настроек, «ещё предметы».
// Обёртка .fold (components.css) — grid 0fr → 1fr, её единственный ребёнок обрезает содержимое и меняет прозрачность.
// Открытие: высота и прозрачность одним движением, --dur-ui, --ease-ui-open. Закрытие: высота --ease-ui-close (ровно),
// прозрачность --ease-ui-fade-out (текст гаснет вместе с последними пикселями), то же время.
// Повторное нажатие посреди хода разворачивает переход с текущего места (это делает сам CSS-переход).
// Закрытая после хода обёртка — hidden (нет в порядке Tab и у дикторов); перед открытием hidden снимается сразу.
// Без JS правил у .fold нет: всё раскрыто, как раньше. «Уменьшить движение» — переходы 0.01ms (layers.css).
//
// window.vzFold:
//   set(fold, open, { instant, done }) — открыть или закрыть обёртку. instant — без перехода (начальное состояние
//     страницы). done — после конца хода; тогда же на обёртке событие fold:end (exams-autosave.js докручивает к панели,
//     когда она в полной высоте).
//   swap(from, to) — замена на месте, как у вкладок (панель фразы сменяет панель, sentence.js): старые закрываются сразу,
//     новая открывается не с нуля, а с их высоты — высота идёт к своей за --dur-ui (--ease-ui-open), содержимое
//     проявляется 0 → 1. Обе панели не видны ни в один кадр, строка под ними движется в одну сторону. Такой ход идёт
//     по явной высоте обёртки (glide); повторное нажатие посреди него закрывает или открывает с текущего места.
//   resize(box, apply, { open, items }) — когда обернуть нельзя (пары «предмет число» стоят в абзаце через запятую):
//     анимируется высота самого блока. open — apply() сразу, items проявляются; закрытие — items гаснут, блок
//     сжимается до высоты без них, apply() — в конце.
//   appear(elements) — новые элементы длинного списка («Показать ещё»): встают сразу, только проявляются.
//
// <details> (папка факультета, строка программы, «Ответить»): клик по summary перехватывается, содержимое (всё, кроме
// summary) при первом нажатии оборачивается в .fold. Вне хода обёртка всегда открыта, поэтому d.open = true из кода
// (tabs.js — переход по ссылке на программу, поиск по странице, exams-autosave.js) раскрывает сразу, без анимации.
// Закрытие: на время хода у details .is-closing (стрелка поворачивается сразу), атрибут open снимается в конце.
// Кнопка и ссылка внутри summary («В список») строку не раскрывают — у них своё действие, как у обычного <details>.
(() => {
  const runs = new WeakMap(); // элемент → { stop } идущего хода
  const fading = new WeakMap(); // блок resize() → элементы, которые сейчас проявляются или гаснут

  const durationOf = (el) => Math.max(0, ...getComputedStyle(el).transitionDuration.split(',').map((s) => parseFloat(s) * 1000 || 0));

  // Конец хода: transitionend нужного свойства у самого элемента или запасной таймер (свойство могло не измениться)
  function track(el, property, end) {
    runs.get(el)?.stop();
    let timer = 0;
    const onEnd = (event) => { if (event.target === el && event.propertyName === property) finish(); };
    const stop = () => {
      clearTimeout(timer);
      el.removeEventListener('transitionend', onEnd);
      if (runs.get(el)?.stop === stop) runs.delete(el);
    };
    function finish() { stop(); end(); }
    el.addEventListener('transitionend', onEnd);
    timer = setTimeout(finish, durationOf(el) + 50);
    runs.set(el, { stop });
  }

  const end = (fold, done) => { done?.(); fold.dispatchEvent(new CustomEvent('fold:end')); };
  const unglide = (fold) => {
    const child = fold.firstElementChild;
    fold.style.height = '';
    fold.style.transition = '';
    if (child) { child.style.opacity = ''; child.style.transition = ''; }
  };

  // Ход по явной высоте обёртки: от высоты from (и прозрачности opacity) к своей высоте или к нулю
  function glide(fold, open, from, opacity, done) {
    const child = fold.firstElementChild;
    runs.get(fold)?.stop();
    fold.hidden = false;
    fold.style.transition = 'none';
    child.style.transition = 'none';
    fold.style.height = '';
    fold.classList.add('is-open', 'is-moving');
    const to = open ? fold.getBoundingClientRect().height : 0; // своя высота открытой
    fold.style.height = `${from}px`;
    child.style.opacity = opacity;
    fold.getBoundingClientRect();
    fold.style.transition = `height var(--dur-ui) ${open ? 'var(--ease-ui-open)' : 'var(--ease-ui-close)'}`;
    child.style.transition = `opacity var(--dur-ui) ${open ? 'var(--ease-ui-open)' : 'var(--ease-ui-fade-out)'}`;
    fold.style.height = `${to}px`;
    child.style.opacity = open ? '1' : '0';
    track(fold, 'height', () => {
      unglide(fold);
      if (open) fold.classList.remove('is-moving');
      else set(fold, false, { instant: true });
      end(fold, done);
    });
  }

  function swap(from, to) {
    const folds = [].concat(from).filter((fold) => fold !== to && !fold.hidden);
    const height = folds.reduce((sum, fold) => sum + fold.getBoundingClientRect().height, 0);
    folds.forEach((fold) => set(fold, false, { instant: true }));
    if (!height) { set(to, true); return; } // закрывать было нечего — обычное открытие с нуля
    glide(to, true, height, '0');
  }

  function set(fold, open, { instant = false, done } = {}) {
    const still = !runs.has(fold) && fold.classList.contains('is-open') === open && fold.hidden === !open;
    if (still && !instant) { done?.(); return; } // уже так: хода нет
    // Посреди замены на месте (ход по явной высоте) — дальше тем же ходом, с текущего места
    if (fold.style.height && !instant) {
      glide(fold, open, fold.getBoundingClientRect().height, getComputedStyle(fold.firstElementChild).opacity, done);
      return;
    }
    runs.get(fold)?.stop();
    if (instant) {
      unglide(fold);
      fold.classList.add('is-instant');
      fold.classList.toggle('is-open', open);
      fold.classList.remove('is-moving');
      fold.hidden = !open;
      fold.getBoundingClientRect();
      fold.classList.remove('is-instant');
      done?.();
      return;
    }
    if (open && fold.hidden) {
      fold.hidden = false;
      fold.getBoundingClientRect(); // закрытое состояние (0fr, прозрачно) применяется до перехода
    }
    fold.classList.add('is-moving');
    fold.classList.toggle('is-open', open);
    track(fold, 'grid-template-rows', () => {
      fold.classList.remove('is-moving');
      if (!open) fold.hidden = true;
      end(fold, done);
    });
  }

  function resize(box, apply, { open = true, items: given = [] } = {}) {
    const running = runs.has(box);
    // Повтор посреди хода: и прежние элементы возвращаются с текущей прозрачности
    const items = [...new Set([...given, ...(running ? fading.get(box) || [] : [])])];
    fading.set(box, items);
    const from = box.getBoundingClientRect().height;
    // С места: посреди хода — текущая прозрачность пары, иначе новые проявляются с 0, уходящие гаснут с 1
    const start = items.map((item) => (running ? getComputedStyle(item).opacity : open ? '0' : '1'));
    runs.get(box)?.stop(); // прежний ход не доводим: его apply() при закрытии не нужен, если раскрыли обратно
    const clear = () => {
      box.style.height = '';
      box.style.overflow = '';
      box.style.transition = '';
      items.forEach((item) => { item.style.opacity = ''; item.style.transition = ''; });
    };
    clear();
    if (open) apply();
    else items.forEach((item) => { item.style.display = 'none'; });
    const to = box.getBoundingClientRect().height; // высота после хода
    if (!open) items.forEach((item) => { item.style.display = ''; });

    box.style.transition = 'none';
    box.style.height = `${from}px`;
    box.style.overflow = 'clip';
    items.forEach((item, i) => { item.style.transition = 'none'; item.style.opacity = start[i]; });
    box.getBoundingClientRect();
    box.style.transition = `height var(--dur-ui) ${open ? 'var(--ease-ui-open)' : 'var(--ease-ui-close)'}`;
    box.style.height = `${to}px`;
    items.forEach((item) => {
      item.style.transition = `opacity var(--dur-ui) ${open ? 'var(--ease-ui-open)' : 'var(--ease-ui-fade-out)'}`;
      item.style.opacity = open ? '1' : '0';
    });
    track(box, 'height', () => {
      if (!open) apply();
      clear();
    });
  }

  function appear(elements) {
    elements.forEach((el) => { el.style.transition = 'none'; el.style.opacity = '0'; });
    elements[0]?.getBoundingClientRect();
    elements.forEach((el) => {
      el.style.transition = 'opacity var(--dur-ui) var(--ease-ui-open)';
      el.style.opacity = '';
      el.addEventListener('transitionend', () => { el.style.transition = ''; }, { once: true });
    });
  }

  // <details>: содержимое — в обёртку при первом нажатии
  const DETAILS = 'details.faculty, details.prow, details.comment__reply';
  const summaryOf = (details) => details.querySelector(':scope > summary');
  function foldOf(details) {
    const ready = details.querySelector(':scope > .fold');
    if (ready) return ready;
    const fold = document.createElement('div');
    fold.className = 'fold is-open';
    const inner = document.createElement('div');
    const summary = summaryOf(details);
    [...details.childNodes].forEach((node) => { if (node !== summary) inner.append(node); });
    fold.append(inner);
    details.append(fold);
    return fold;
  }

  function toggle(details) {
    const fold = foldOf(details);
    const closing = details.classList.contains('is-closing');
    if (!details.open || closing) {
      details.classList.remove('is-closing');
      if (!details.open) {
        set(fold, false, { instant: true });
        details.open = true;
      }
      set(fold, true);
      return;
    }
    details.classList.add('is-closing');
    set(fold, false, {
      done: () => {
        details.classList.remove('is-closing');
        details.open = false;
        set(fold, true, { instant: true });
      },
    });
  }

  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || !(event.target instanceof Element)) return;
    const summary = event.target.closest('summary');
    const details = summary?.parentElement;
    if (!details?.matches(DETAILS) || summaryOf(details) !== summary) return;
    const own = event.target.closest('a, button, input, select, textarea, label');
    if (own && summary.contains(own)) return;
    event.preventDefault();
    toggle(details);
  });

  window.vzFold = { set, swap, resize, appear };
})();
