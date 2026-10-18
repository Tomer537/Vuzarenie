// Адаптивный тест (план адаптивного теста, 9): клик по занятию — это и есть ответ.
// Без JS каждая кнопка просто отправляет форму, сервер отвечает redirect, страницу рисует сервер.
// С JS: перехватываем отправку, кнопки становятся disabled, ответ уходит через fetch сразу при клике —
// время ответа меряет сервер, поэтому анимации запрос не ждут (бюджет 250 мс до новых кнопок).
// Сервер присылает {html} — новый блок вопроса — или {redirect, lead_type} — адрес результата.
// Озарение (docs/redesign-v5/PROMPT.md, 6.3):
//   клик — выбранное занятие заливается цветом своего типа (.is-on у .fill) и держится ~600 мс,
//   затем блок уходит влево за 220 мс; «Не могу выбрать» — без заливки и без паузы;
//   {html} — новый блок приходит справа; мини-вспышка у счётчика берёт новые доли лучей (data-levels),
//   счётчик, «Начать заново» и текст для программ чтения с экрана обновляются; фокус — на первое занятие;
//   {redirect} — финал: луч типа-лидера загорается полностью, блок гаснет, через 600 мс переход.
// Клавиши ← и → выбирают левое и правое занятие. При «уменьшить движение» — всё сразу, без ожиданий.
// Ответ раньше --quiz-settle (150 мс) после вставки вопроса не принимается: так быстрое второе
// нажатие или клик не отвечают на вопрос, который человек ещё не видел. Кнопки при этом не отключаются.
(() => {
  const slot = document.querySelector('[data-quiz-slot]');
  if (!slot) return;

  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const css = getComputedStyle(document.documentElement);
  const ms = (name, fallback) => parseFloat(css.getPropertyValue(name)) || fallback;
  const wait = (time) => new Promise((resolve) => { setTimeout(resolve, time); });

  const HOLD = 600;  // столько держим залитый ответ перед сменой вопроса и перед переходом на результат
  const restart = document.querySelector('[data-quiz-restart]');
  const count = document.querySelector('[data-quiz-count]');
  const flashSvg = document.querySelector('.qtop svg[data-flash]');
  const flash = () => (flashSvg && window.vzFlash ? window.vzFlash(flashSvg) : null);
  const status = document.querySelector('[data-quiz-status]');
  let busy = false;  // ответ ушёл, новый блок ещё не вставлен: второй клик и стрелка ничего не отправят
  let shownAt = -Infinity;  // когда вставлен текущий вопрос (performance.now); первый — с загрузкой страницы
  const settling = () => performance.now() - shownAt < ms('--quiz-settle', 150);

  // Не удалось — отправляем форму обычным способом (без перехвата), чтобы ответ не потерялся
  function fallback(form, choice) {
    const input = document.createElement('input');
    input.type = 'hidden';
    input.name = 'choice';
    input.value = choice;
    form.append(input);
    HTMLFormElement.prototype.submit.call(form);
  }

  // Отклик выбора: выбранное занятие заливается цветом своего типа; «Не могу выбрать» ничего не заливает
  function pick(form, button, on) {
    form.querySelectorAll('.opt').forEach((opt) => opt.classList.remove('is-on'));
    if (on && button.classList.contains('opt')) button.classList.add('is-on');
  }

  // Мини-вспышка: доля каждого луча из data-levels нового блока ({"social": 0.5, …})
  function light(levels) {
    const set = flash();
    if (!set || !levels) return;
    try {
      const values = JSON.parse(levels);
      Object.keys(values).forEach((type) => set(type, values[type]));
    } catch (error) { /* сломанный JSON — вспышка остаётся как была */ }
  }

  // Новый блок вопроса: вставить, плавно привести справа, обновить всё, что живёт вне слота
  function show(html) {
    const still = reduce.matches;
    slot.classList.remove('is-leaving');
    if (!still) slot.classList.add('is-entering');
    slot.innerHTML = html;
    busy = false;  // новые кнопки кликабельны сразу после вставки
    shownAt = performance.now();

    // Ответили с клавиатуры (стрелки, Enter) — фокус на первом занятии нового вопроса; кликом — не двигаем (input-mode.js)
    const first = slot.querySelector('.opts .opt');
    if (first && window.navKeyboard?.()) first.focus({ preventScroll: true });
    if (!still) {
      slot.getBoundingClientRect();  // начальное положение (справа, прозрачный) применяется до перехода
      slot.classList.remove('is-entering');
    }

    const form = slot.querySelector('[data-quiz]');
    if (!form) return;
    if (restart && Number(form.dataset.number) > 1) restart.hidden = false;
    if (status && form.dataset.status) status.textContent = form.dataset.status;
    const countTemplate = slot.querySelector('template[data-quiz-count]');
    if (count && countTemplate) count.innerHTML = countTemplate.innerHTML;
    light(form.dataset.levels);
  }

  // Финал: луч типа-лидера загорается полностью, блок гаснет, затем переход
  function finish(answer) {
    const go = () => window.location.assign(answer.redirect);
    const set = flash();
    if (set && answer.lead_type) set(answer.lead_type, 1);
    if (reduce.matches) {
      go();
      return;
    }
    // Блок уже уходит (переход 220 мс начался при клике): останавливаем его там, где он сейчас,
    // и гасим на месте за --dur-slow — сменой длительности уже идущий переход не продлить
    const now = getComputedStyle(slot);
    slot.style.transition = 'none';
    slot.style.opacity = now.opacity;
    slot.style.transform = now.transform;
    slot.classList.remove('is-leaving');
    slot.getBoundingClientRect();
    slot.style.transition = 'opacity var(--dur-slow) var(--ease)';
    slot.style.opacity = '0';
    setTimeout(go, HOLD);
  }

  slot.addEventListener('submit', async (event) => {
    const form = event.target.closest('[data-quiz]');
    const button = event.submitter;
    if (!form || !button || button.name !== 'choice') return;
    event.preventDefault();
    if (busy || settling()) return;
    busy = true;

    const data = new FormData(form);
    data.set('choice', button.value);
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach((b) => { b.disabled = true; });  // второй клик ничего не отправит

    // Запрос уходит сразу; одновременно — отклик выбора и уход блока
    const request = fetch(form.action, {
      method: 'POST',
      body: data,
      headers: { Accept: 'application/json' },
      credentials: 'same-origin',
    }).then((response) => {
      if (!response.ok) throw new Error(response.status);
      return response.json();
    });
    pick(form, button, true);
    // Залитый ответ держим HOLD мс, потом блок уходит (220 мс); «Не могу выбрать» — уходит сразу
    const hold = reduce.matches || button.value === 'none' ? 0 : HOLD;
    const leave = reduce.matches ? Promise.resolve()
      : wait(hold).then(() => { slot.classList.add('is-leaving'); return wait(ms('--dur-step', 220)); });

    try {
      const answer = await request;
      if (answer.redirect) {
        finish(answer);
        return;
      }
      await leave;  // новый блок — когда старый ушёл (и ответ, и 220 мс)
      show(answer.html);
    } catch (error) {
      slot.classList.remove('is-leaving');
      pick(form, button, false);
      buttons.forEach((b) => { b.disabled = false; });
      fallback(form, button.value);
    }
  });

  // Второй клик двойного клика (detail > 1) не отвечает — ни по плиткам, ни по «Не могу выбрать»
  // (все три кнопки формы стоят на тех же местах в каждом блоке): новый блок приходит раньше,
  // чем кончается двойной клик, и второй клик попал бы в новый вопрос. Медленный двойной клик
  // (дольше --quiz-settle) правило выше не ловит, это ловит только detail.
  slot.addEventListener('click', (event) => {
    if (event.detail > 1 && event.target.closest('[data-quiz] button')) event.preventDefault();
  }, true);

  // ← и → — левое и правое занятие (план v2, 2.6). Для «Не могу выбрать» клавиши нет специально.
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    if (event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]')) return;
    if (busy || settling()) return;
    const form = slot.querySelector('[data-quiz]');
    const button = form && form.querySelectorAll('.opts .opt')[event.key === 'ArrowLeft' ? 0 : 1];
    if (!button || button.disabled) return;
    event.preventDefault();
    if (form.requestSubmit) form.requestSubmit(button);
    else button.click();
  });
})();
