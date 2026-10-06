// Баллы ЕГЭ сохраняются сами: через ~1,2 с после последнего ввода (сразу — при уходе из поля, галочка — через 0,4 с).
// Прогрессивное улучшение: без JS работает обычная кнопка формы (POST → redirect).
//
// Форма уходит в фоне на тот же адрес с X-Requested-With: fetch и получает JSON:
//   {ok: true}                              — «Сохранено»;
//   {ok: false, errors: {поле: [текст]}, message} — подсвечиваем поля (aria-invalid), текст ошибки пишем в статус.
// Пока ничего не введено, сервер отвечает «Укажите балл хотя бы по одному предмету» — это не ошибка человека,
// статус остаётся тихим. Новый запрос отменяет предыдущий. Ошибка сети — «Не получилось сохранить».
(() => {
  const form = document.querySelector('form[data-autosave]');
  if (!form || !window.fetch || !window.AbortController) return;

  const status = form.querySelector('[data-autosave-status]');
  const TYPING_MS = 1200;
  const SOON_MS = 400;
  let timer = null;
  let controller = null;
  let saved = new URLSearchParams(new FormData(form)).toString(); // что уже на сервере: без изменений не отправляем

  const say = (text) => { if (status) status.textContent = text; };
  const serialize = () => new URLSearchParams(new FormData(form)).toString();

  const schedule = (ms) => {
    clearTimeout(timer);
    timer = setTimeout(save, ms);
  };

  function mark(errors) {
    form.querySelectorAll('input[aria-invalid]').forEach((input) => input.removeAttribute('aria-invalid'));
    form.querySelectorAll('.exam-field__error[data-autosave-error]').forEach((p) => p.remove());
    Object.entries(errors).forEach(([name, messages]) => {
      const input = form.elements[name];
      if (input) input.setAttribute('aria-invalid', 'true');
    });
  }

  async function save() {
    const body = serialize();
    if (body === saved) return;
    controller?.abort();
    controller = new AbortController();
    say('Сохраняем…');
    try {
      const response = await fetch(form.action || location.href, {
        method: 'POST',
        body: new FormData(form),
        headers: { 'X-Requested-With': 'fetch', Accept: 'application/json' },
        credentials: 'same-origin',
        signal: controller.signal,
      });
      const data = await response.json();
      if (data.ok) {
        saved = body;
        mark({});
        say('Сохранено');
      } else {
        mark(data.errors || {});
        const quiet = !Object.keys(data.errors || {}).length; // ничего не введено — не ругаемся
        say(quiet ? '' : data.message);
      }
    } catch (error) {
      if (error.name === 'AbortError') return;
      say('Не получилось сохранить. Нажмите кнопку внизу.');
    }
  }

  form.addEventListener('input', (event) => {
    const field = event.target;
    say('');
    schedule(field.type === 'checkbox' ? SOON_MS : TYPING_MS);
  });
  form.addEventListener('change', () => schedule(SOON_MS)); // ушли из поля — не ждём конца паузы
  // Кнопка «Готово» отправляет форму как обычно: незаконченное сохранение не нужно, сервер сохранит сам
  form.addEventListener('submit', () => { clearTimeout(timer); controller?.abort(); });
})();
