// Живой фильтр: страница с формой [data-live-form] обновляется на месте, без перезагрузки. Подбор (POST на interests_save
// → redirect на /podbor/?…) и Вузы (GET /feed/?city=…&mine=…&sort=…) — одним механизмом.
// Прогрессивное улучшение: без JS форма работает как раньше — отправкой, кнопкой [data-live-submit].
//
// С JS форма уходит в фоне тем же запросом (метод и адрес формы, CSRF уже в форме), ответ — HTML той же страницы;
// из него заменяются только области с data-live="…" (тексты слов фразы, выдача, пустая выдача, «Сбросить фильтры»,
// ошибки полей, вкладки сортировки). Саму форму не трогаем: панели остаются открытыми, фокус — на том, что нажали.
// Область с data-live-patch (вкладки сортировки: в ней может стоять фокус) не заменяется, а сверяется: у ссылок
// обновляются href и aria-current. Адрес — history.replaceState: обновление страницы и ссылка показывают тот же выбор,
// а «Назад» ведёт на предыдущую страницу, не по шагам фильтра. Адрес берётся из [data-live-url] ответа (Вузы — без
// пустых параметров), иначе — адрес ответа после redirect (подбор).
//   переключатели (области, город, места, «Какие вузы показать») — через 400 мс после последнего изменения;
//   цена — через 900 мс после ввода, по Enter или при уходе из поля; только пусто или целое число;
//   ссылки [data-live-link] (вкладки сортировки Вузов) — сразу, тем же GET, что и переход по ним;
//   ссылка [data-live-choose] отмечает вариант в форме и применяет его, как выбор в панели.
// Статус [data-live-status]: пока идёт запрос — его data-busy, потом текст статуса из ответа («Найдено N …»).
// Пока идёт запрос, области data-live — aria-busy и бледнеют до 0.5 (pages.css, --dur-ui); новые встают на место
// бледными и светлеют до 1. Без провала в ноль; высота меняется сразу.
// Новый запрос отменяет предыдущий. Ошибка сети — обычная отправка формы или переход по ссылке.
// Ушли со страницы посреди запроса — он отменяется; вернулись «назад» (bfcache) — выбор применяется заново.
// После подмены и смены адреса на документе событие live:updated (поиск в ленте пересобирает свой список).
(() => {
  const form = document.querySelector('form[data-live-form]');
  if (!form || !window.fetch || !window.DOMParser || !window.AbortController) return;

  const SOON_MS = 400;   // области и списки: несколько быстрых кликов — одно обновление
  const TYPING_MS = 900; // цена: ждём, пока человек допечатает
  const fee = form.querySelector('input[name="max_fee"]');
  const status = document.querySelector('[data-live-status]');
  const isGet = form.method.toLowerCase() === 'get';
  let timer = null;
  let controller = null;
  let again = null; // запрос, оборванный уходом со страницы: повторить при возврате из bfcache

  const busy = (on) => document.querySelectorAll('[data-live]').forEach((el) => {
    if (on) el.setAttribute('aria-busy', 'true'); else el.removeAttribute('aria-busy');
  });

  // Подбор: поле цены нужно, только если есть платные места (места — радиокнопки фразой в «Ещё условиях»)
  const feeField = form.querySelector('[data-fee-field]');
  const syncFee = () => {
    const place = form.querySelector('input[name="place"]:checked');
    if (place && feeField) feeField.hidden = place.value === 'budget';
  };
  form.addEventListener('change', (event) => { if (event.target.name === 'place') syncFee(); });
  syncFee();
  form.classList.add('is-live'); // CSS прячет кнопку [data-live-submit]

  const feeIsValid = () => !fee || (!fee.validity.badInput && /^\d*$/.test(fee.value.trim()));
  const say = (text) => { if (status) status.textContent = text; };

  const schedule = (ms) => {
    clearTimeout(timer);
    timer = setTimeout(apply, ms);
  };

  // Ссылки области data-live-patch: сверить с новыми, не заменяя узлы (фокус остаётся на ссылке)
  const patch = (old, fresh) => {
    const before = [...old.querySelectorAll('a')];
    const after = [...fresh.querySelectorAll('a')];
    if (before.length !== after.length) return false;
    before.forEach((link, i) => {
      ['href', 'aria-current'].forEach((name) => {
        if (after[i].hasAttribute(name)) link.setAttribute(name, after[i].getAttribute(name));
        else link.removeAttribute(name);
      });
    });
    return true;
  };

  // Заменить области data-live из нового документа; поле цены — только его признаки ошибки
  const swap = (doc) => {
    // Выбранная вкладка группы (Надёжно, Реально…): после подмены результатов остаёмся на ней
    const selected = document.querySelector('[data-tabs="local"] [aria-selected="true"]')?.hash || '';
    document.querySelectorAll('[data-live]').forEach((old) => {
      const fresh = doc.querySelector(`[data-live="${old.dataset.live}"]`);
      if (!fresh) return;
      if (old.hasAttribute('data-live-patch') && patch(old, fresh)) return;
      const node = document.importNode(fresh, true);
      node.setAttribute('aria-busy', 'true'); // встаёт бледной, как старая, и светлеет вместе со всеми
      old.replaceWith(node);
      window.navPodborMore?.(node); // «Показать ещё»: лишние строки снова свёрнуты
      window.navTabs?.(node, selected); // вкладки групп заново, на прежней группе
    });
    const freshFee = doc.querySelector('input[name="max_fee"]');
    if (fee && freshFee) {
      ['aria-invalid', 'aria-describedby'].forEach((name) => {
        if (freshFee.hasAttribute(name)) fee.setAttribute(name, freshFee.getAttribute(name));
        else fee.removeAttribute(name);
      });
    }
    say(doc.querySelector('[data-live-status]')?.textContent.trim() || '');
    document.body.getBoundingClientRect(); // новые области сначала отрисованы бледными — переход к 1 идёт с 0.5
    busy(false);
  };

  // Один запрос за раз: url — куда, init — метод и тело; fallback — что делать, если сеть подвела
  async function load(url, init, fallback, { address = true } = {}) {
    controller?.abort();
    const mine = new AbortController();
    controller = mine;
    again = () => load(url, init, fallback, { address });
    say(status?.dataset.busy || '');
    busy(true);
    try {
      const response = await fetch(url, { ...init, credentials: 'same-origin', signal: mine.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      if (controller !== mine) return; // пока читали ответ, ушёл новый запрос
      again = null;
      swap(doc);
      if (address) history.replaceState(null, '', doc.querySelector('[data-live-url]')?.dataset.liveUrl || response.url);
      document.dispatchEvent(new CustomEvent('live:updated')); // после адреса: поиск в ленте допишет в него ?q=
    } catch (error) {
      if (error.name === 'AbortError') return;
      again = null;
      busy(false);
      fallback();
    }
  }

  // Уход со страницы посреди запроса: отменить, области не оставлять бледными; «назад» из bfcache — тот же запрос заново
  window.addEventListener('pagehide', () => {
    if (!again) return;
    controller?.abort();
    busy(false);
  });
  // Повтор — когда смена страниц закончилась (pagereveal, переход между страницами), иначе выдача бледнела бы
  // поверх перехода; браузеры без pagereveal — сразу
  let restored = false;
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted || !again) return;
    if ('onpagereveal' in window) restored = true; else again();
  });
  window.addEventListener('pagereveal', (event) => {
    if (!restored) return;
    restored = false;
    Promise.resolve(event.viewTransition?.finished).catch(() => {}).then(() => again?.());
  });

  function apply() {
    clearTimeout(timer);
    if (!feeIsValid()) return; // «12а» не отправляем: дождёмся числа
    const data = new FormData(form);
    if (isGet) {
      load(`${form.action}?${new URLSearchParams(data)}`, { method: 'GET' }, () => form.submit());
    } else {
      load(form.action, { method: 'POST', body: data }, () => form.submit());
    }
  }

  form.addEventListener('change', (event) => {
    if (event.target.closest('[data-unis-dialog]')) return; // вузы применяет кнопка «Применить»
    if (event.target === fee) {
      apply(); // цена: ушли из поля
    } else {
      schedule(SOON_MS);
    }
  });

  if (fee) {
    fee.addEventListener('input', () => {
      if (feeIsValid()) schedule(TYPING_MS);
      else clearTimeout(timer);
    });
    fee.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter') return;
      event.preventDefault(); // без обычной отправки формы
      apply();
    });
  }

  // Ссылка-выбор [data-live-choose="имя:значение"] («на платной основе» в подборе): отмечает этот вариант в форме и
  // применяет, как выбор в панели. Строка с ссылкой после этого исчезает — с клавиатуры фокус уходит на слово, которое
  // открывает этот выбор ([data-live-focus]). Без JS ссылка ведёт на те же фильтры обычным GET
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-live-choose]');
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const [name, value] = link.dataset.liveChoose.split(':');
    const input = [...form.elements].find((el) => el.name === name && el.value === value);
    if (!input) return;
    event.preventDefault();
    input.checked = true;
    input.dispatchEvent(new Event('change', { bubbles: true })); // sentence.js запомнит выбор, форма применится сама
    const target = link.dataset.liveFocus && document.querySelector(link.dataset.liveFocus);
    if (target && window.navKeyboard?.()) target.focus();
  });

  // Ссылки-переключатели (вкладки сортировки Вузов): тот же GET в фоне. Новая вкладка, Ctrl/Cmd/Shift — как обычно
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-live-link]');
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    clearTimeout(timer);
    load(link.href, { method: 'GET' }, () => { location.href = link.href; });
  });

  // Баллы сохранены (встроенный блок, exams-autosave.js): фильтры не менялись, поэтому заново открываем текущий адрес
  // (в нём фильтры — history.replaceState выше) и подменяем те же области: сумму во фразе и выдачу. Панель баллов вне
  // этих областей и остаётся открытой
  document.addEventListener('exams:saved', () => {
    load(location.href, { method: 'GET' }, () => say(''), { address: false });
  });

  // Отправка формы другим путём (не «Сбросить фильтры» — у неё свой formaction) — тоже в фоне
  form.addEventListener('submit', (event) => {
    if (event.submitter && event.submitter.hasAttribute('formaction')) return;
    event.preventDefault();
    apply();
  });
})();
