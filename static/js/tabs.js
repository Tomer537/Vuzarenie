// Вкладки на странице вуза: показываем одну секцию, остальные прячем.
const tabLinks = document.querySelectorAll('.tabs a');
const tabIds = Array.from(tabLinks, (link) => link.hash.slice(1));

function showTab(id) {
  tabLinks.forEach((link, i) => {
    const isActive = tabIds[i] === id;
    document.getElementById(tabIds[i]).hidden = !isActive;
    if (isActive) {
      link.setAttribute('aria-current', 'true');
    } else {
      link.removeAttribute('aria-current');
    }
  });
}

tabLinks.forEach((link) => {
  link.addEventListener('click', (event) => {
    event.preventDefault();
    const id = link.hash.slice(1);
    history.replaceState(null, '', '#' + id);
    showTab(id);
  });
});

if (tabLinks.length > 0) {
  const fromUrl = location.hash.slice(1);
  showTab(tabIds.includes(fromUrl) ? fromUrl : tabIds[0]);
}
