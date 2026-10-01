// Свёрнутые на телефоне блоки (<details data-collapse-phone open>): фильтры подбора.
// В разметке блок открыт, поэтому без JS всё видно; на узком экране сворачиваем при загрузке,
// чтобы результаты были сразу под заголовком.
(() => {
  if (!matchMedia('(max-width: 599.98px)').matches) return;
  document.querySelectorAll('details[data-collapse-phone]').forEach((el) => { el.open = false; });
})();
