// Карта вуза: MapLibre GL + стиль positron OpenFreeMap (данные OpenStreetMap). Без ключа, лимитов и рекламы.
// Стиль один для обеих тем: после загрузки слои перекрашиваются цветами сайта из tokens.css,
// при смене темы (data-theme на <html>) — перекрашиваются заново, без перезагрузки стиля.
// Подпись © OpenStreetMap, © OpenMapTiles, OpenFreeMap справа внизу убирать нельзя — это условие лицензии.
(() => {
  const el = document.querySelector('[data-map]');
  if (!el || !window.maplibregl) return; // библиотека не загрузилась — остаётся плитка с плашкой-ссылкой

  const html = document.documentElement;
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const point = [Number(el.dataset.lon), Number(el.dataset.lat)]; // у MapLibre сначала долгота

  const map = new maplibregl.Map({
    container: el,
    style: 'https://tiles.openfreemap.org/styles/positron',
    center: point,
    zoom: 15.5,
    attributionControl: false,  // своя короткая подпись © ниже: стандартная добавляет длинный текст источника
    scrollZoom: false,          // колёсико прокручивает страницу; зум — кнопками и двойным кликом
    dragRotate: false,          // карту нельзя случайно повернуть или наклонить
    pitchWithRotate: false,
    cooperativeGestures: true,  // телефон: карта двигается двумя пальцами, одним — прокрутка страницы
    reduceMotion,               // «уменьшить движение»: зум и перемещение без анимации
    locale: {
      'Map.Title': 'Карта',
      'Marker.Title': 'Вуз на карте',
      'CooperativeGesturesHandler.WindowsHelpText': 'Чтобы приблизить карту, крутите колёсико с Ctrl',
      'CooperativeGesturesHandler.MacHelpText': 'Чтобы приблизить карту, крутите колёсико с ⌘',
      'CooperativeGesturesHandler.MobileHelpText': 'Двигайте карту двумя пальцами',
    },
  });
  map.touchZoomRotate.disableRotation(); // на телефоне щипок только приближает, без поворота

  // Подпись © в одну строку. Свой контрол вместо AttributionControl: тот всегда дописывает
  // attribution источника из стиля («OpenFreeMap © OpenMapTiles Data from OpenStreetMap»)
  map.addControl({
    onAdd() {
      const box = document.createElement('div');
      box.className = 'maplibregl-ctrl maplibregl-ctrl-attrib uni-map__attrib';
      box.innerHTML =
        '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>, ' +
        '<a href="https://openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a>, ' +
        '<a href="https://openfreemap.org/" target="_blank" rel="noopener">OpenFreeMap</a>';
      return box;
    },
    onRemove() {},
  }, 'bottom-right');

  // В стиле нет некоторых картинок — подставляем пустую прозрачную, чтобы не было предупреждений в консоли
  map.on('styleimagemissing', (event) => {
    if (!map.hasImage(event.id)) map.addImage(event.id, { width: 1, height: 1, data: new Uint8Array(4) });
  });

  // ----- Перекраска под палитру сайта: монохром, контрастна только метка -----
  const token = (css, name) => css.getPropertyValue(name).trim();
  // Середина между двумя цветами #RRGGBB: «почти фон» для парков и land use
  const mix = (a, b) => '#' + [1, 3, 5]
    .map((i) => Math.round((parseInt(a.slice(i, i + 2), 16) + parseInt(b.slice(i, i + 2), 16)) / 2)
      .toString(16).padStart(2, '0'))
    .join('');

  // Палитра бумаги: земля чуть темнее бумаги, здания — цвет линий, дороги светлее земли (в светлой — бумага, в тёмной — линии)
  const palette = () => {
    const css = getComputedStyle(html);
    const light = html.dataset.theme === 'light';
    const ground = token(css, '--surface-1');
    const line = token(css, '--line');
    const road = token(css, light ? '--bg' : '--line');
    return {
      ground,
      near: mix(ground, line),
      water: light ? line : token(css, '--bg'),
      building: line,
      road,
      roadMajor: road,
      rail: line,
      boundary: line,
      text: token(css, '--text-3'),
    };
  };

  // Слой → свойства paint (или null — скрыть). Порядок проверок важен: подписи воды — тоже symbol
  const HIDDEN_SYMBOLS = /poi|shop|shield|airport|aerodrome/;
  const ROADS = /transportation|highway|road|aeroway/;
  const paintFor = (layer, c) => {
    const id = layer.id;
    const group = `${id} ${layer['source-layer'] || ''}`;
    switch (layer.type) {
      case 'background':
        return { 'background-color': c.ground };
      case 'symbol':
        if (HIDDEN_SYMBOLS.test(group)) return null;
        return { 'text-color': c.text, 'text-halo-color': c.ground };
      case 'fill':
        if (group.includes('water')) return { 'fill-color': c.water };
        if (group.includes('building')) return { 'fill-color': c.building, 'fill-outline-color': c.building };
        if (/road|pier/.test(group)) return { 'fill-color': c.road };
        return { 'fill-color': c.near }; // парки, landuse, landcover, лес, трава, аэродромы
      case 'line':
        if (group.includes('water')) return { 'line-color': c.water };
        if (group.includes('boundary')) return { 'line-color': c.boundary };
        if (group.includes('rail')) return { 'line-color': c.rail };
        if (ROADS.test(group)) {
          if (id.includes('casing')) return { 'line-color': c.ground }; // обводка дорог сливается с фоном
          return { 'line-color': /major|motorway|trunk|primary/.test(id) ? c.roadMajor : c.road };
        }
        return { 'line-color': c.boundary };
      default:
        return null;
    }
  };

  let layers = [];
  const recolor = () => {
    const c = palette();
    layers.forEach((layer) => {
      const paint = paintFor(layer, c);
      if (!paint) {
        map.setLayoutProperty(layer.id, 'visibility', 'none');
        return;
      }
      Object.entries(paint).forEach(([prop, value]) => map.setPaintProperty(layer.id, prop, value));
    });
  };

  // style.load приходит до первой отрисовки: исходные цвета positron на экране не появляются
  map.on('style.load', () => {
    layers = map.getStyle().layers;
    recolor();
  });

  // Переключили тему сайта — перекрашиваем те же слои (стиль не перезагружается, метка остаётся)
  new MutationObserver(() => { if (layers.length) recolor(); })
    .observe(html, { attributes: true, attributeFilter: ['data-theme'] });

  // ----- Метка: div со стилями .uni-map__pin (pages.css); anchor: 'bottom' — кончик капли в точке вуза -----
  const pin = document.createElement('div');
  pin.className = 'uni-map__pin';
  new maplibregl.Marker({ element: pin, anchor: 'bottom' }).setLngLat(point).addTo(map);

  // ----- Кнопки +/−: наши .btn--icon над ссылкой «Открыть в OpenStreetMap» в одной группе -----
  const controls = document.querySelector('[data-map-controls]');
  const ICONS = {
    in: '<path d="M12 5v14"/><path d="M5 12h14"/>',
    out: '<path d="M5 12h14"/>',
  };
  const zoomButton = (dir, label) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn--icon';
    button.setAttribute('aria-label', label);
    button.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[dir]}</svg>`;
    button.addEventListener('click', () => {
      const options = { animate: !reduceMotion };
      if (dir === 'in') map.zoomIn(options); else map.zoomOut(options);
    });
    return button;
  };
  controls?.prepend(zoomButton('in', 'Приблизить'), zoomButton('out', 'Отдалить'));
})();
