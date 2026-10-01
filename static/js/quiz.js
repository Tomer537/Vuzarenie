// Тест по одному вопросу на экране (визуальный план v3, 12.12).
// Без JS форма всё равно работает: видны все вопросы сразу.
//
// Мышью или пальцем: выбрали ответ — через короткую паузу следующий вопрос.
// С клавиатуры стрелки только меняют ответ (иначе до третьего варианта не дойти),
// дальше — кнопка «Дальше» или Enter. Фокус переходит на новый вопрос.
(() => {
  const form = document.querySelector('[data-quiz]');
  if (!form) return;

  const questions = [...form.querySelectorAll('[data-question]')];
  const back = form.querySelector('[data-back]');
  const next = form.querySelector('[data-next]');
  const submit = form.querySelector('[data-submit]');
  const progress = form.querySelector('[data-progress]');
  const progressText = form.querySelector('[data-progress-text]');
  const progressFill = form.querySelector('[data-progress-fill]');
  const ADVANCE_MS = 200;

  const isAnswered = (q) => q.querySelector('input:checked') !== null;
  const allAnswered = () => questions.every(isAnswered);
  // Следующий без ответа после текущего, иначе первый пропущенный, иначе просто следующий
  const nextIndex = (from) => {
    let empty = questions.findIndex((q, i) => i > from && !isAnswered(q));
    if (empty === -1) empty = questions.findIndex((q) => !isAnswered(q));
    return empty !== -1 ? empty : Math.min(from + 1, questions.length - 1);
  };

  // Начинаем с первого вопроса без ответа (важно, если сервер вернул ошибку)
  let current = questions.findIndex((q) => !isAnswered(q));
  if (current === -1) current = questions.length - 1;
  let timer;

  function update() {
    const answered = questions.filter(isAnswered).length;
    progressText.textContent = `Вопрос ${current + 1} из ${questions.length}`;
    progressFill.style.width = `${(answered / questions.length) * 100}%`;
    back.hidden = current === 0;
    // Кнопка результата — когда отвечено на всё; «Дальше» — пока есть куда идти
    submit.hidden = !allAnswered();
    next.hidden = !submit.hidden || !isAnswered(questions[current]);
  }

  function show(index, focus) {
    current = index;
    questions.forEach((q, i) => { q.hidden = i !== index; });
    update();
    if (focus) {
      const q = questions[index];
      (q.querySelector('input:checked') || q.querySelector('input')).focus();
    }
  }

  form.addEventListener('click', (event) => {
    if (event.target.type !== 'radio' || event.detail === 0) return; // detail 0 — клавиатура
    const index = questions.indexOf(event.target.closest('[data-question]'));
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (!allAnswered() || index < questions.length - 1) show(nextIndex(index), true);
      else submit.focus();
    }, ADVANCE_MS);
  });
  form.addEventListener('change', update);

  next.addEventListener('click', () => show(nextIndex(current), true));
  back.addEventListener('click', () => show(Math.max(current - 1, 0), true));

  // Enter в вопросе отправляет форму: пока ответы не все, это шаг вперёд
  form.addEventListener('submit', (event) => {
    if (allAnswered()) return;
    event.preventDefault();
    if (isAnswered(questions[current])) show(nextIndex(current), true);
  });

  progress.hidden = false;
  form.classList.add('quiz--steps');
  show(current, false);
})();
