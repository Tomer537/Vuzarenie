// Адаптивный тест (план адаптивного теста, 9): клик по занятию — это и есть ответ.
// Без JS каждая кнопка просто отправляет форму, сервер отвечает redirect, страницу рисует сервер.
// С JS: перехватываем отправку, кнопки становятся disabled, ответ уходит через fetch сразу при клике —
// время ответа меряет сервер, поэтому анимации запрос не ждут (бюджет 250 мс до новых кнопок).
// Сервер присылает {html} — новый блок вопроса — или {redirect, lead_type} — адрес результата.
// Анимация описана в плане дизайна теста v2 (2.6, 3.3, 4.3, 5):
//   клик — выбранная плитка подсвечивается, вторая гаснет, блок уходит влево за 220 мс;
//   {html} — новый блок приходит справа, маршрут дорисовывается, фигуры пары переезжают
//   на места новой раскладки и перетекают в новые; «Начать заново» и текст для программ
//   чтения с экрана обновляются; фокус — на первую плитку;
//   {redirect} — финал: маршрут до ромба, цвет ведущего типа, блок гаснет, через 600 мс переход.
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

  const routes = [...document.querySelectorAll('[data-quiz-route]')];
  const layer = document.querySelector('[data-quiz-figs-layer]');
  const restart = document.querySelector('[data-quiz-restart]');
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

  // Отклик выбора: выбранная плитка подсвечивается, вторая гаснет; «Не могу выбрать» — обе наполовину
  function pick(form, button, on) {
    const choices = [...form.querySelectorAll('.question__choice')];
    choices.forEach((c) => c.classList.remove('is-picked', 'is-dimmed', 'is-half'));
    if (!on) return;
    if (button.value === 'none') {
      choices.forEach((c) => c.classList.add('is-half'));
    } else {
      button.classList.add('is-picked');
      choices.filter((c) => c !== button).forEach((c) => c.classList.add('is-dimmed'));
    }
  }

  // Маршрут: доля --progress (маски дорисовывают линию за --dur-route); остановка заливается,
  // когда линия её прошла — примерно, по доле пути между старым и новым прогрессом
  function moveRoute(route, progress) {
    const from = parseFloat(route.style.getPropertyValue('--progress')) || 0;
    route.style.setProperty('--progress', progress);
    const duration = reduce.matches ? 0 : ms('--dur-route', 600);
    route.querySelectorAll('.route__stop').forEach((stop) => {
      const at = Number(stop.dataset.at);
      if (at > progress) return;
      const delay = progress > from && at > from ? duration * (at - from) / (progress - from) : 0;
      setTimeout(() => stop.classList.add('is-passed'), delay);
    });
  }

  // Фигуры пары: в каждом месте новая фигура проявляется поверх старой, старая гаснет и удаляется;
  // слой получает класс новой раскладки — места переезжают (переход translate в pages.css)
  function swapFigures(template) {
    if (!template || !layer) return;
    layer.className = layer.className.replace(/\bqfigs--l\d+\b/, `qfigs--l${template.dataset.layout}`);
    const fade = reduce.matches ? 0 : ms('--dur-reveal', 500);
    layer.querySelectorAll('[data-place]').forEach((place) => {
      const float = place.querySelector('.qfig__float');
      float.querySelectorAll('.qfig__shape:not(.is-old)').forEach((old) => {
        old.classList.add('is-old');
        const remove = () => old.remove();
        old.addEventListener('transitionend', remove, { once: true });
        setTimeout(remove, fade + 100);  // страховка: transitionend может не прийти
      });
      const incoming = template.content.querySelector(`[data-place="${place.dataset.place}"] .qfig__shape`);
      if (!incoming) return;
      const shape = document.importNode(incoming, true);
      shape.classList.add('is-new');
      float.append(shape);
      shape.getBoundingClientRect();  // начальное состояние (прозрачная) применяется до перехода
      shape.classList.remove('is-new');
    });
  }

  // Новый блок вопроса: вставить, плавно привести справа, обновить всё, что живёт вне слота
  function show(html) {
    const still = reduce.matches;
    slot.classList.remove('is-leaving');
    if (!still) slot.classList.add('is-entering');
    slot.innerHTML = html;
    busy = false;  // новые кнопки кликабельны сразу после вставки
    shownAt = performance.now();

    const first = slot.querySelector('.question__choices button');
    if (first) first.focus({ preventScroll: true });
    if (!still) {
      slot.getBoundingClientRect();
      slot.classList.replace('is-entering', 'is-arriving');
      setTimeout(() => slot.classList.remove('is-arriving'), ms('--dur-step', 220) + ms('--stagger-pair', 50));
    }

    const form = slot.querySelector('[data-quiz]');
    if (!form) return;
    const progress = Number(form.dataset.progress);
    routes.forEach((route) => moveRoute(route, progress));
    if (restart && Number(form.dataset.number) > 1) restart.hidden = false;
    if (status && form.dataset.status) status.textContent = form.dataset.status;
    swapFigures(slot.querySelector('template[data-quiz-figs]'));
  }

  // Финал: маршрут до ромба, цвет ведущего типа (нет — цвет не меняется), блок гаснет, затем переход
  function finish(answer) {
    const go = () => window.location.assign(answer.redirect);
    if (reduce.matches) {
      go();
      return;
    }
    const lead = answer.lead_type || '';
    routes.forEach((route) => {
      moveRoute(route, 100);
      if (lead) route.classList.add(`c--${lead}`);
      route.classList.add('is-finished');
    });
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
    setTimeout(go, ms('--dur-route', 600));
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
    const leave = reduce.matches ? Promise.resolve() : wait(ms('--dur-step', 220));
    if (!reduce.matches) slot.classList.add('is-leaving');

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
    const button = form && form.querySelectorAll('.question__choices button')[event.key === 'ArrowLeft' ? 0 : 1];
    if (!button || button.disabled) return;
    event.preventDefault();
    if (form.requestSubmit) form.requestSubmit(button);
    else button.click();
  });
})();
