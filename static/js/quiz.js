// Тест по одному вопросу на экране.
// Без JS форма всё равно работает: видны все вопросы сразу.
(function () {
  const form = document.querySelector("[data-quiz]");
  if (!form) return;

  const questions = [...form.querySelectorAll("[data-question]")];
  const back = form.querySelector("[data-back]");
  const submit = form.querySelector("[data-submit]");
  const progress = form.querySelector("[data-progress]");
  const progressText = form.querySelector("[data-progress-text]");
  const progressFill = form.querySelector("[data-progress-fill]");

  const isAnswered = (q) => q.querySelector("input:checked") !== null;

  // Начинаем с первого вопроса без ответа (важно, если сервер вернул ошибку)
  let current = questions.findIndex((q) => !isAnswered(q));
  if (current === -1) current = questions.length - 1;

  function show(index) {
    current = index;
    questions.forEach((q, i) => (q.hidden = i !== index));
    back.hidden = index === 0;

    const answered = questions.filter(isAnswered).length;
    progressText.textContent = `Вопрос ${index + 1} из ${questions.length}`;
    progressFill.style.width = `${(answered / questions.length) * 100}%`;

    // Кнопка результата появляется, когда отвечено на всё
    submit.hidden = answered < questions.length;
  }

  // Выбрали ответ: через короткую паузу переходим к следующему вопросу
  form.addEventListener("change", (event) => {
    if (event.target.type !== "radio") return;
    const index = questions.indexOf(event.target.closest("[data-question]"));
    setTimeout(() => {
      const nextEmpty = questions.findIndex((q, i) => i > index && !isAnswered(q));
      show(nextEmpty !== -1 ? nextEmpty : Math.min(index + 1, questions.length - 1));
    }, 200);
  });

  back.addEventListener("click", () => show(Math.max(current - 1, 0)));

  progress.hidden = false;
  form.classList.add("quiz--steps");
  show(current);
})();
