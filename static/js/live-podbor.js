// Живой подбор: фильтры применяются сами, без кнопки «Показать программы».
// Прогрессивное улучшение: без JS форма работает как раньше (POST → redirect на /podbor/?…).
//
// С JS форма отправляется в фоне на тот же адрес (interests_save, CSRF уже в форме), ответ —
// HTML подбора; из него заменяются только области с data-live="…" (результаты, «Шансы»,
// сводка фильтров, «Сбросить фильтры», ошибки полей, сумма баллов во фразе). Саму форму не трогаем — фокус,
// открытые фильтры и прокрутка остаются. Адрес обновляется, ссылкой можно поделиться.
//   области, город, места — через 400 мс после последнего изменения;
//   цена — через 900 мс после ввода, по Enter или при уходе из поля; только пусто или целое число.
// Новый запрос отменяет предыдущий. Ошибка сети — обычная отправка формы.
(() => {
  const form = document.querySelector('form[data-live-form]');
  if (!form || !window.fetch || !window.DOMParser || !window.AbortController) return;

  const SOON_MS = 400;   // области и списки: несколько быстрых кликов — одно обновление
  const TYPING_MS = 900; // цена: ждём, пока человек допечатает
  const fee = form.querySelector('input[name="max_fee"]');
  const status = document.querySelector('[data-live-status]');
  let timer = null;
  let controller = null;

  // Поле цены нужно, только если есть платные места (места — радиокнопки фразой в «Ещё условиях»)
  const feeField = form.querySelector('[data-fee-field]');
  const syncFee = () => {
    const place = form.querySelector('input[name="place"]:checked');
    if (place && feeField) feeField.hidden = place.value === 'budget';
  };
  form.addEventListener('change', (event) => { if (event.target.name === 'place') syncFee(); });
  syncFee();
  form.classList.add('is-live'); // CSS прячет кнопку «Показать программы»

  const feeIsValid = () => !fee || (!fee.validity.badInput && /^\d*$/.test(fee.value.trim()));

  const plural = (n, one, few, many) => {
    const n10 = n % 10;
    const n100 = n % 100;
    if (n10 === 1 && n100 !== 11) return one;
    if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) return few;
    return many;
  };

  const say = (text) => { if (status) status.textContent = text; };

  const schedule = (ms) => {
    clearTimeout(timer);
    timer = setTimeout(apply, ms);
  };

  // Заменить области data-live из нового документа; поле цены — только его признаки ошибки
  const swap = (doc) => {
    // Выбранная вкладка группы (Надёжно, Реально…): после подмены результатов остаёмся на ней
    const selected = document.querySelector('[data-tabs="local"] [aria-selected="true"]')?.hash || '';
    document.querySelectorAll('[data-live]').forEach((old) => {
      const fresh = doc.querySelector(`[data-live="${old.dataset.live}"]`);
      if (!fresh) return;
      const node = document.importNode(fresh, true);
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
  };

  async function apply() {
    clearTimeout(timer);
    if (!feeIsValid()) return; // «12а» не отправляем: дождёмся числа
    controller?.abort();
    const mine = new AbortController();
    controller = mine;
    say('Обновляем программы…');
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        body: new FormData(form),
        credentials: 'same-origin',
        signal: mine.signal,
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      if (controller !== mine) return; // пока читали ответ, ушёл новый запрос
      swap(doc);
      history.replaceState(null, '', response.url);
      const total = Number(doc.querySelector('[data-live="results"]')?.dataset.total ?? 0);
      say(`Найдено ${total} ${plural(total, 'программа', 'программы', 'программ')}`);
    } catch (error) {
      if (error.name === 'AbortError') return;
      form.submit(); // сеть подвела — обычная отправка, как без JS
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

  // Баллы сохранены (встроенный блок, exams-autosave.js): фильтры не менялись, поэтому заново открываем текущий адрес
  // (в нём фильтры — history.replaceState выше) и подменяем те же области: сумму во фразе и выдачу. Панель баллов вне
  // этих областей и остаётся открытой
  document.addEventListener('exams:saved', async () => {
    controller?.abort();
    const mine = new AbortController();
    controller = mine;
    say('Обновляем программы…');
    try {
      const response = await fetch(location.href, { credentials: 'same-origin', signal: mine.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      if (controller !== mine) return;
      swap(doc);
      const total = Number(doc.querySelector('[data-live="results"]')?.dataset.total ?? 0);
      say(`Найдено ${total} ${plural(total, 'программа', 'программы', 'программ')}`);
    } catch (error) {
      if (error.name !== 'AbortError') say('');
    }
  });

  // Отправка формы другим путём (не «Сбросить фильтры» — у неё свой formaction) — тоже в фоне
  form.addEventListener('submit', (event) => {
    if (event.submitter && event.submitter.hasAttribute('formaction')) return;
    event.preventDefault();
    apply();
  });
})();
