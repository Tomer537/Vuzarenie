// Карта вуза: MapLibre GL + стили OpenFreeMap (данные OpenStreetMap). Без ключа, лимитов и рекламы.
// Тёмная («dark») или светлая («positron») — как тема сайта (data-theme на <html>), меняется вместе с ней.
// Подпись © OpenMapTiles © OpenStreetMap справа внизу убирать нельзя — это условие использования.
(() => {
  const el = document.querySelector('[data-map]');
  if (!el || !window.maplibregl) return; // библиотека не загрузилась — остаётся плашка «Открыть карту»

  const point = [Number(el.dataset.lon), Number(el.dataset.lat)]; // у MapLibre сначала долгота
  const styleUrl = () =>
    `https://tiles.openfreemap.org/styles/${document.documentElement.dataset.theme === 'light' ? 'positron' : 'dark'}`;

  const map = new maplibregl.Map({
    container: el,
    style: styleUrl(),
    center: point,
    zoom: 15.5,
    attributionControl: { compact: false },
    scrollZoom: false,     // колёсико прокручивает страницу, а не карту; зум — кнопками и двойным кликом
    dragRotate: false,     // карту нельзя случайно повернуть
    pitchWithRotate: false,
  });
  // В стиле «dark» нет некоторых картинок (например, «wood-pattern» — штриховка лесов).
  // Подставляем пустую прозрачную картинку, чтобы не было предупреждений в консоли
  map.on('styleimagemissing', (event) => {
    if (!map.hasImage(event.id)) map.addImage(event.id, { width: 1, height: 1, data: new Uint8Array(4) });
  });
  map.touchZoomRotate.disableRotation(); // на телефоне щипок только приближает, без поворота
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');

  // Метка: div со стилями .uni-map__pin (pages.css); anchor: 'bottom' — кончик капли в точке вуза
  const pin = document.createElement('div');
  pin.className = 'uni-map__pin';
  new maplibregl.Marker({ element: pin, anchor: 'bottom' }).setLngLat(point).addTo(map);

  // Переключили тему сайта — меняем стиль карты (метка остаётся)
  new MutationObserver(() => map.setStyle(styleUrl()))
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
})();
