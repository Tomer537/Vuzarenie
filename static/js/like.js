// «Нравится» у вуза и «В список» у программы без перезагрузки страницы. Форма с data-like-form работает и без JS
// (POST → редирект). С JS: кнопка меняется сразу, запрос уходит в фоне (X-Requested-With: fetch,
// ответ {"liked": bool}). Ключ data-like-key ("uni-<slug>", "program-<id>") есть у формы и у её кнопок;
// все кнопки с тем же ключом на странице обновляются вместе: aria-pressed и текст из data-on / data-off.
// Запросы одного ключа идут по очереди, после каждого состояние берём из ответа сервера. Не вышло (сеть,
// вышли из аккаунта) — обычная отправка формы.
(() => {
  if (!window.fetch) return;
  const queues = new Map(); // key → цепочка запросов

  const buttons = (key) => document.querySelectorAll(`button[data-like-key="${CSS.escape(key)}"]`);

  const paint = (key, liked) => {
    buttons(key).forEach((button) => {
      const text = liked ? button.dataset.on : button.dataset.off;
      button.setAttribute('aria-pressed', String(liked));
      if (text) button.textContent = text;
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
    paint(key, first.getAttribute('aria-pressed') !== 'true'); // сразу, не дожидаясь сервера

    const send = async () => {
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body: new FormData(form),
          headers: { 'X-Requested-With': 'fetch' },
          credentials: 'same-origin',
        });
        if (!response.ok || !(response.headers.get('content-type') || '').includes('json')) throw new Error('not json');
        paint(key, (await response.json()).liked);
      } catch (error) {
        form.submit(); // как без JS: страница перезагрузится и покажет настоящее состояние
      }
    };
    queues.set(key, (queues.get(key) || Promise.resolve()).then(send));
  });
})();
