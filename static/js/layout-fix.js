// Поиск при не той раскладке: «vue» → «мгу», «VUE» ↔ «МГУ». Для каждого слова запроса отдаёт варианты:
// как набрано, как если бы была русская раскладка, и как если бы английская. Подходит любой из них.
// window.navQueryVariants(word) → ["vue", "мгу"]; слово уже в нижнем регистре.
(() => {
  const en = "qwertyuiop[]asdfghjkl;'zxcvbnm,.`";
  const ru = 'йцукенгшщзхъфывапролджэячсмитьбюё';
  const toRu = new Map([...en].map((ch, i) => [ch, ru[i]]));
  const toEn = new Map([...ru].map((ch, i) => [ch, en[i]]));
  const swap = (word, map) => [...word].map((ch) => map.get(ch) ?? ch).join('');
  window.navQueryVariants = (word) => [...new Set([word, swap(word, toRu), swap(word, toEn)])];
})();
