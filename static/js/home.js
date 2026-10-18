// Главная (docs/redesign-v5/PROMPT.md, 6.2): клик по области пересчитывает «Выбрано N областей · M программ»,
// текст кнопки и зажигает или гасит лучи вспышки в заголовке — луч горит, если отмечена хоть одна область его типа.
// У каждой программы одна область, поэтому M — сумма programs_count отмеченных. Без JS числа и кнопка — с сервера,
// форма уходит обычной отправкой.
(() => {
  const form = document.querySelector('[data-home-pick]');
  if (!form) return;
  const boxes = [...form.querySelectorAll('input[name="areas"]')];
  const count = form.querySelector('[data-go-count]');
  const button = form.querySelector('[data-go-button]');
  const svg = document.querySelector('.display svg[data-flash]');
  const TYPES = ['realistic', 'investigative', 'artistic', 'social', 'enterprising', 'conventional'];

  // Как фильтр plural в apps/recs/templatetags/recs_tags.py: 1 область, 2 области, 5 областей
  const plural = (n, one, few, many) => {
    const n10 = n % 10;
    const n100 = n % 100;
    if (n10 === 1 && n100 !== 11) return one;
    if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) return few;
    return many;
  };

  // Текст — сразу и при возврате «Назад»: браузер восстанавливает галочки, а числа на странице — с прошлой отрисовки
  const update = ({ light = true } = {}) => {
    const checked = boxes.filter((b) => b.checked);
    const programs = checked.reduce((sum, b) => sum + Number(b.dataset.count || 0), 0);
    if (checked.length) {
      count.innerHTML = `Выбрано <b>${checked.length}</b> ${plural(checked.length, 'область', 'области', 'областей')}`
        + ` · <b>${programs}</b> ${plural(programs, 'программа', 'программы', 'программ')}`;
      button.textContent = `Показать ${programs} ${plural(programs, 'программу', 'программы', 'программ')}`;
    } else {
      count.textContent = 'Нажмите на то, что интересно';
      button.textContent = 'Показать все программы';
    }
    const set = light && svg && window.vzFlash ? window.vzFlash(svg) : null;
    if (!set) return;
    const lit = new Set(checked.map((b) => b.dataset.type));
    TYPES.forEach((type) => set(type, lit.has(type)));
  };

  form.addEventListener('change', (event) => {
    if (event.target.name === 'areas') update();
  });
  // Первая отрисовка: лучи зажигает сама вспышка (по очереди, data-play="load"), здесь только числа
  update({ light: false });
  window.addEventListener('pageshow', (event) => { if (event.persisted) update(); });
})();
