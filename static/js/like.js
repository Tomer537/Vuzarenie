// Лайк вуза без перезагрузки страницы. Форма с data-like-form работает и без JS (POST → редирект).
// С JS: сердечко меняется сразу, запрос уходит в фоне (X-Requested-With: fetch, ответ {"liked": bool}).
// Кнопки одного вуза на странице (data-slug) обновляются вместе. Запросы одного вуза идут по очереди,
// после каждого состояние берём из ответа сервера. Не вышло (сеть, вышли из аккаунта) — обычная отправка формы.
// Анимация: у поставленного лайка сердечко «подпрыгивает» (.like--pop, components.css).
(() => {
  if (!window.fetch) return;
  const queues = new Map(); // slug → цепочка запросов

  const paint = (slug, liked, animate) => {
    document.querySelectorAll(`.like[data-slug="${CSS.escape(slug)}"]`).forEach((button) => {
      const text = liked ? 'Убрать из избранного' : 'Добавить в избранное';
      button.setAttribute('aria-pressed', String(liked));
      button.title = text;
      const label = button.querySelector('.like__label');
      if (label) label.textContent = text;
      if (animate) {
        button.classList.remove('like--pop', 'like--unpop');
        void button.offsetWidth; // перезапуск анимации при быстрых кликах
        button.classList.add(liked ? 'like--pop' : 'like--unpop');
      }
    });
  };

  document.addEventListener('animationend', (event) => {
    if (event.target.matches?.('.like__icon')) event.target.closest('.like')?.classList.remove('like--pop', 'like--unpop');
  });

  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!form.matches('form[data-like-form]')) return;
    const button = form.querySelector('.like[data-slug]');
    if (!button) return;
    event.preventDefault();
    const slug = button.dataset.slug;
    paint(slug, button.getAttribute('aria-pressed') !== 'true', true); // сразу, не дожидаясь сервера

    const send = async () => {
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body: new FormData(form),
          headers: { 'X-Requested-With': 'fetch' },
          credentials: 'same-origin',
        });
        if (!response.ok || !(response.headers.get('content-type') || '').includes('json')) throw new Error('not json');
        paint(slug, (await response.json()).liked, false);
      } catch (error) {
        form.submit(); // как без JS: страница перезагрузится и покажет настоящее состояние
      }
    };
    queues.set(slug, (queues.get(slug) || Promise.resolve()).then(send));
  });
})();
