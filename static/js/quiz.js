// Адаптивный тест (план адаптивного теста, 9): клик по занятию — это и есть ответ.
// Без JS каждая кнопка просто отправляет форму, сервер отвечает redirect.
// С JS: перехватываем отправку, кнопки становятся disabled, ответ уходит через fetch,
// сервер присылает {html} — новый блок вопроса — или {redirect} — адрес результата.
// Анимации смены вопроса в визуальном плане для этого блока нет, поэтому блок просто подменяется.
(() => {
  const slot = document.querySelector('[data-quiz-slot]');
  if (!slot) return;

  // Не удалось — отправляем форму обычным способом (без перехвата), чтобы ответ не потерялся
  function fallback(form, choice) {
    const input = document.createElement('input');
    input.type = 'hidden';
    input.name = 'choice';
    input.value = choice;
    form.append(input);
    HTMLFormElement.prototype.submit.call(form);
  }

  slot.addEventListener('submit', async (event) => {
    const form = event.target.closest('[data-quiz]');
    const button = event.submitter;
    if (!form || !button || button.name !== 'choice') return;
    event.preventDefault();

    const data = new FormData(form);
    data.set('choice', button.value);
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach((b) => { b.disabled = true; });  // второй клик ничего не отправит

    try {
      const response = await fetch(form.action, {
        method: 'POST',
        body: data,
        headers: { Accept: 'application/json' },
        credentials: 'same-origin',
      });
      if (!response.ok) throw new Error(response.status);
      const answer = await response.json();
      if (answer.redirect) {
        window.location.assign(answer.redirect);
        return;
      }
      slot.innerHTML = answer.html;
      const first = slot.querySelector('.question__choices button');
      if (first) first.focus({ preventScroll: true });
    } catch (error) {
      buttons.forEach((b) => { b.disabled = false; });
      fallback(form, button.value);
    }
  });
})();
