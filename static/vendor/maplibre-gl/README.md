# MapLibre GL JS 5.24.0

Карта на странице вуза (`static/js/uni-map.js`). Лежит у нас, а не на CDN: с `unpkg.com` из некоторых сетей и с VPN
файл не загружается, и страница вуза ждёт его таймаута.

- Пакет: `maplibre-gl@5.24.0` с npm, файлы из `dist/` (`maplibre-gl.js`, `maplibre-gl.css`), лицензия BSD-3-Clause (`LICENSE.txt`).
- Из файлов убрана последняя строка `sourceMappingURL`: карты исходников в репозитории нет, а сборка статики
  (`collectstatic`, ManifestStaticFilesStorage) падает на ссылке на отсутствующий файл.
- Обновить: `npm pack maplibre-gl@5`, распаковать, скопировать те же три файла, убрать `sourceMappingURL`.
