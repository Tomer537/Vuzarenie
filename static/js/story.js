// Главная-экскурсия: шкала глав подсвечивает ту, что сейчас на экране (aria-current="step").
// Прогрессивное улучшение: без JS и без IntersectionObserver шкала просто набор ссылок на главы.
(() => {
  const story = document.querySelector('[data-story]');
  if (!story || !('IntersectionObserver' in window)) return;

  const links = new Map();
  story.querySelectorAll('.story-rail__link').forEach((a) => links.set(a.getAttribute('href').slice(1), a));
  const chapters = [...story.querySelectorAll('[data-chapter]')];
  const visible = new Set();

  const mark = () => {
    // Текущая — самая верхняя из видимых глав в средней полосе экрана
    const current = chapters.find((c) => visible.has(c));
    links.forEach((a, id) => {
      if (current && current.id === id) a.setAttribute('aria-current', 'step');
      else a.removeAttribute('aria-current');
    });
  };

  const observer = new IntersectionObserver((entries) => {
    entries.forEach((e) => (e.isIntersecting ? visible.add(e.target) : visible.delete(e.target)));
    mark();
  }, { rootMargin: '-40% 0px -40% 0px' }); // глава «в фокусе», когда пересекает среднюю пятую часть окна

  chapters.forEach((c) => observer.observe(c));
})();
