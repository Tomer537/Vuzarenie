// «Нравится» у вуза и «В список» у программы без перезагрузки страницы. Форма с data-like-form работает и без JS
// (POST → редирект). С JS: кнопка меняется сразу, запрос уходит в фоне (X-Requested-With: fetch,
// ответ {"liked": bool}). Ключ data-like-key ("uni-<slug>", "program-<id>") есть у формы и у её кнопок;
// все кнопки с тем же ключом на странице обновляются вместе: aria-pressed и текст из data-on / data-off.
// Запрос несёт нужное состояние, а не «переключить»: on=1 — отметить, on=0 — снять (то, что человек видит на кнопке;
// без JS — скрытое поле on в форме). Так страница со старым состоянием не сделает обратного.
// Запросы одного ключа идут по очереди, после каждого состояние берём из ответа сервера. Не вышло (сеть,
// вышли из аккаунта) — обычная отправка формы.
// Возврат «назад» из bfcache: страница показывает состояние на момент ухода, а его могли поменять на другой странице
// (убрали программу в профиле) — перечитываем кнопки из свежей копии страницы.
(() => {
  if (!window.fetch) return;
  const queues = new Map(); // key → цепочка запросов

  const buttons = (key) => document.querySelectorAll(`button[data-like-key="${CSS.escape(key)}"]`);
  const forms = (key) => document.querySelectorAll(`form[data-like-form][data-like-key="${CSS.escape(key)}"]`);

  const paint = (key, liked) => {
    buttons(key).forEach((button) => {
      const text = liked ? button.dataset.on : button.dataset.off;
      button.setAttribute('aria-pressed', String(liked));
      if (text) button.textContent = text;
    });
    // Скрытое поле on — следующее нажатие (обычная отправка, если fetch не вышел)
    forms(key).forEach((form) => {
      const on = form.querySelector('input[name="on"]');
      if (on) on.value = liked ? '0' : '1';
    });
  };

  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!form.matches('form[data-like-form]')) return;
    const key = form.dataset.likeKey;
    const first = key && buttons(key)[0];
    if (!first) return;
    event.preventDefault();
    try { sessionStorage.removeItem('vuzorenie:scroll'); } catch (error) { /* keep-scroll.js: страница не перезагружается */ }
    const liked = first.getAttribute('aria-pressed') !== 'true'; // что человек хочет получить этим нажатием
    const body = new FormData(form);
    body.set('on', liked ? '1' : '0');
    paint(key, liked); // сразу, не дожидаясь сервера

    const send = async () => {
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body,
          headers: { 'X-Requested-With': 'fetch' },
          credentials: 'same-origin',
        });
        if (!response.ok || !(response.headers.get('content-type') || '').includes('json')) throw new Error('not json');
        paint(key, (await response.json()).liked);
      } catch (error) {
        const on = form.querySelector('input[name="on"]');
        if (on) on.value = liked ? '1' : '0';
        form.submit(); // как без JS: страница перезагрузится и покажет настоящее состояние
      }
    };
    queues.set(key, (queues.get(key) || Promise.resolve()).then(send));
  });

  window.addEventListener('pageshow', async (event) => {
    if (!event.persisted || !document.querySelector('button[data-like-key]')) return;
    try {
      const response = await fetch(location.href, { credentials: 'same-origin' });
      if (!response.ok) return;
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      const keys = new Set([...document.querySelectorAll('button[data-like-key]')].map((button) => button.dataset.likeKey));
      keys.forEach((key) => {
        const fresh = doc.querySelector(`button[data-like-key="${CSS.escape(key)}"]`);
        if (fresh) paint(key, fresh.getAttribute('aria-pressed') === 'true');
      });
    } catch (error) {
      /* не вышло — нажатие всё равно отправит нужное состояние */
    }
  });
})();
