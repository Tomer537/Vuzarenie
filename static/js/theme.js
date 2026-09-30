// Переключатель темы: меняет data-theme на <html> и запоминает выбор в cookie на год.
// Сервер читает cookie (apps/quiz/context_processors.py) и сразу отрисует нужную тему.
document.addEventListener('DOMContentLoaded', () => {
  const btn = document.querySelector('[data-theme-toggle]');
  if (!btn) return;
  const html = document.documentElement;

  const setLabel = (theme) => {
    btn.setAttribute('aria-label', theme === 'dark' ? 'Включить светлую тему' : 'Включить тёмную тему');
  };
  setLabel(html.dataset.theme);

  btn.addEventListener('click', () => {
    const next = html.dataset.theme === 'dark' ? 'light' : 'dark';
    html.dataset.theme = next;
    document.cookie = `theme=${next}; path=/; max-age=31536000; SameSite=Lax`;
    setLabel(next);
  });
});
