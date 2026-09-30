// Переключатель темы: меняет data-theme на <html> и запоминает выбор в cookie на год.
// Сервер читает cookie (apps/quiz/context_processors.py) и сразу отрисует нужную тему.
// Кнопок может быть несколько (шапка и меню телефона) — все с атрибутом data-theme-toggle.
document.addEventListener('DOMContentLoaded', () => {
  const buttons = document.querySelectorAll('[data-theme-toggle]');
  if (buttons.length === 0) return;
  const html = document.documentElement;

  const setLabels = (theme) => {
    const label = theme === 'dark' ? 'Включить светлую тему' : 'Включить тёмную тему';
    buttons.forEach((btn) => btn.setAttribute('aria-label', label));
  };

  buttons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = html.dataset.theme === 'dark' ? 'light' : 'dark';
      html.dataset.theme = next;
      document.cookie = `theme=${next}; path=/; max-age=31536000; SameSite=Lax`;
      setLabels(next);
    });
  });
});
