// Карта вуза (Яндекс Карты JS API v3). Подключается только при ключе YANDEX_MAPS_API_KEY.
// Карту можно двигать и приближать; тема — как у сайта (data-theme на <html>) и меняется вместе с ней.
// Без карточек организаций и рекламы: схема, наша метка и копирайт Яндекса (его убирать нельзя).
// Если API не загрузилось (ключ не активен, не тот тип ключа, сайт не разрешён в кабинете) —
// вместо пустого блока показываем неподвижный бесплатный виджет, а причину пишем в консоль.
function fallback(el, reason) {
  console.warn('[uni-map] Яндекс Карты JS API не загрузились, показываю простой виджет:', reason);
  const ll = el.dataset.ll;
  el.outerHTML =
    `<iframe src="https://yandex.ru/map-widget/v1/?ll=${ll}&z=15" title="Карта" loading="lazy" tabindex="-1"></iframe>` +
    '<span class="uni-map__pin" aria-hidden="true"></span>';
}

(async () => {
  const el = document.querySelector('[data-yandex-map]');
  if (!el) return;
  if (!window.ymaps3) return fallback(el, 'скрипт api-maps.yandex.ru не загрузился (проверь ключ)');
  try {
    // ready не должен висеть вечно: 10 секунд — и показываем виджет
    await Promise.race([
      ymaps3.ready,
      new Promise((_, reject) => setTimeout(() => reject(new Error('таймаут 10 с')), 10000)),
    ]);
    init(el);
  } catch (error) {
    fallback(el, error);
  }
})();

function init(el) {
  const { YMap, YMapDefaultSchemeLayer, YMapDefaultFeaturesLayer, YMapMarker } = ymaps3;
  const center = el.dataset.ll.split(',').map(Number); // [долгота, широта]
  const theme = () => (document.documentElement.dataset.theme === 'light' ? 'light' : 'dark');

  const map = new YMap(el, {
    location: { center, zoom: 15 },
    theme: theme(),
    // Колёсико не зумит: иначе страница перестаёт прокручиваться, когда курсор над картой.
    // Приблизить — двойной клик или щипок на телефоне.
    behaviors: ['drag', 'pinchZoom', 'dblClick'],
    showScaleInCopyrights: false,
  });

  map.addChild(new YMapDefaultSchemeLayer({
    customization: [
      { stylers: [{ saturation: -1 }] },                             // ч/б, как на макете
      { tags: { any: ['poi'] }, stylers: [{ visibility: 'off' }] },  // без значков кафе, магазинов и т. п.
    ],
  }));
  map.addChild(new YMapDefaultFeaturesLayer({}));

  const pin = document.createElement('div');
  pin.className = 'uni-map__pin';
  map.addChild(new YMapMarker({ coordinates: center }, pin));

  // Переключили тему сайта — перекрашиваем и карту
  new MutationObserver(() => map.update({ theme: theme() }))
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
}
