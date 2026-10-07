// Фильтр по вузам: кнопка открывает окно с поиском и списком вузов, можно отметить несколько.
// Поиск — по короткому и обычному названию и городу, без учёта регистра и «ё». Отметки скрытых
// поиском вузов сохраняются. «Применить» закрывает окно и отправляет форму (живой подбор подхватит);
// закрыли окно иначе (Esc, клик мимо) — отметки возвращаются к применённым. Ничего не отмечено — все вузы.
(() => {
  const dialog = document.querySelector('[data-unis-dialog]');
  const open = document.querySelector('[data-unis-open]');
  if (!dialog || !open || typeof dialog.showModal !== 'function') return;

  const form = open.closest('form');
  const search = dialog.querySelector('[data-unis-search]');
  const items = [...dialog.querySelectorAll('[data-unis-list] > li')];
  const empty = dialog.querySelector('[data-unis-empty]');
  const text = open.querySelector('[data-unis-text]');
  const boxes = () => dialog.querySelectorAll('input[type="checkbox"]');
  const norm = (s) => s.toLowerCase().replace(/ё/g, 'е').trim();
  // Слово как набрано и в другой раскладке (layout-fix.js)
  const variants = (w) => (window.navQueryVariants ? window.navQueryVariants(w) : [w]).map(norm);
  let applied = new Set();

  const snapshot = () => new Set([...boxes()].filter((b) => b.checked).map((b) => b.value));

  const filter = () => {
    const words = norm(search.value).split(/\s+/).filter(Boolean);
    let shown = 0;
    items.forEach((li) => {
      const hay = norm(li.dataset.search);
      const match = words.every((w) => variants(w).some((v) => hay.includes(v)));
      li.hidden = !match;
      if (match) shown += 1;
    });
    empty.hidden = shown > 0;
  };

  const label = () => {
    const n = snapshot().size;
    text.textContent = n ? `Выбрано: ${n}` : text.dataset.all;
  };

  open.hidden = false;
  applied = snapshot();

  open.addEventListener('click', () => {
    applied = snapshot();
    search.value = '';
    filter();
    dialog.showModal();
    search.focus();
  });

  search.addEventListener('input', filter);
  search.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') event.preventDefault(); // Enter не отправляет форму
  });

  dialog.querySelector('[data-unis-clear]').addEventListener('click', () => {
    boxes().forEach((b) => { b.checked = false; });
  });

  dialog.querySelector('[data-unis-apply]').addEventListener('click', () => {
    applied = snapshot();
    label();
    dialog.close('apply');
    form.requestSubmit();
  });

  // Esc или клик по подложке — отмена: возвращаем применённые отметки
  dialog.addEventListener('close', () => {
    if (dialog.returnValue === 'apply') { dialog.returnValue = ''; return; }
    boxes().forEach((b) => { b.checked = applied.has(b.value); });
    label();
  });
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
})();
