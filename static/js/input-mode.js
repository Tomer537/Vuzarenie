// Чем человек действовал последним: клавиатурой или указателем (мышь, палец, перо). Общее правило сайта: скрипт сам
// ставит фокус только после действия с клавиатуры — после клика или касания фокус остаётся там, куда нажали, и рамки
// фокуса нет. Скрипты спрашивают window.navKeyboard() перед element.focus(). После загрузки страницы — указатель:
// ничего не нажато, фокус никто не двигает.
(() => {
  let keyboard = false;
  document.addEventListener('keydown', (event) => {
    if (!event.metaKey && !event.ctrlKey && !event.altKey) keyboard = true;
  }, true);
  document.addEventListener('pointerdown', () => { keyboard = false; }, true);
  window.navKeyboard = () => keyboard;
})();
