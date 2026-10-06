// Главная: живая строка под быстрым вводом баллов («Надёжно 12, реально 30, мечта 8»).
// Прогрессивное улучшение: без JS форма просто отправляется на «Баллы ЕГЭ» (сохраняет и ведёт в подбор).
// Запрос ничего не сохраняет: GET exams_preview с теми же именами полей (subject_<код>); новый запрос отменяет прежний.
(() => {
  const form = document.querySelector('form[data-home-try]');
  const live = form && form.querySelector('[data-home-live]');
  if (!live || !window.fetch || !window.AbortController) return;

  const DELAY_MS = 350;
  const idle = live.textContent;
  let timer = null;
  let controller = null;

  const chance = (kind, word, n) =>
    `<span class="chance-label"><span class="chance chance--${kind}" aria-hidden="true"></span><span>${word} <span class="num">${n}</span></span></span>`;

  const reset = () => {
    live.classList.remove('is-result');
    live.textContent = idle;
  };

  async function update() {
    const params = new URLSearchParams();
    form.querySelectorAll('input[type="number"]').forEach((input) => {
      if (input.value.trim() !== '') params.set(input.name, input.value.trim());
    });
    if (![...params.keys()].length) return reset();

    controller?.abort();
    controller = new AbortController();
    try {
      const response = await fetch(`${form.dataset.previewUrl}?${params}`, {
        signal: controller.signal,
        headers: { 'X-Requested-With': 'fetch' },
      });
      const data = await response.json();
      if (!data.ok) {
        live.classList.remove('is-result');
        live.textContent = 'Проверьте баллы: от 0 до 100.';
      } else if (!data.total) {
        live.classList.remove('is-result');
        live.textContent = 'С такими баллами пока ничего не нашлось. Добавьте другие предметы на следующей странице.';
      } else {
        live.classList.add('is-result');
        live.innerHTML = chance('safe', 'Надёжно', data.safe) + chance('real', 'Реально', data.real) + chance('dream', 'Мечта', data.dream);
      }
    } catch (e) {
      if (e.name !== 'AbortError') reset(); // ошибка сети: строка возвращается к подсказке, форма отправится как обычно
    }
  }

  form.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(update, DELAY_MS);
  });
})();
