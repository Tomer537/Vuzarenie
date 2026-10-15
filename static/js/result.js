// Результат теста (docs/redesign-v5/PROMPT.md, 6.4): имена сильных типов в огромном заголовке заливаются цветом
// через 300 мс после того, как вспышка начала загораться (flash.js шлёт flash:play, когда вспышка появилась на экране).
// Без движения или без IntersectionObserver вспышка горит сразу и события нет — имена заливаются сразу.
// Без JS имена чернилами, проценты и залитые строки списка типов видны и так.
(() => {
  const names = document.querySelector('[data-result-names]');
  const svg = document.querySelector('.result__flash');
  if (!names || !svg) return;
  const light = () => names.querySelectorAll('.fill').forEach((name) => name.classList.add('is-on'));
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) {
    light();
    return;
  }
  svg.addEventListener('flash:play', () => setTimeout(light, 300), { once: true });
})();
