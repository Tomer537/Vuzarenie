// Встроенный блок баллов ЕГЭ (components/_exams_inline.html, form[data-exams-inline]): один на сайт — панель «Баллы ЕГЭ»
// в подборе, страница вуза, профиль, настройки и страница /exams/.
// Прогрессивное улучшение: без JS работает кнопка формы (POST на exams → redirect по next), видны все предметы.
//
// Баллы сохраняются сами: через ~1,2 с после последнего ввода (сразу — при уходе из поля и по Enter). Форма уходит в фоне
// с X-Requested-With: fetch и получает JSON:
//   {ok: true}                                    — «Сохранено», на документе событие exams:saved;
//   {ok: false, errors: {поле: [текст]}, message} — текст ошибки под числом, aria-invalid, сообщение — в статус.
// Пока ничего не введено, сервер отвечает «Укажите балл хотя бы по одному предмету» — это не ошибка человека,
// статус остаётся тихим. Новый запрос отменяет предыдущий. Ошибка сети — «Не получилось сохранить».
//
// exams:saved слушает страница: подбор (live-filter.js) обновляет сумму во фразе и выдачу; на других страницах здесь же
// подменяются области [data-exams-refresh="…"] из свежей копии страницы — открытые папки и строки остаются открытыми.
// Ссылка на /exams/ с [data-exams-open] (страница вуза, гайд, «по предметам» в подборе) с JS не уводит, а показывает
// блок на месте; ссылки ловим на документе — и те, что пришли с живым обновлением (выдача подбора, абзац вуза).
(() => {
  const form = document.querySelector('form[data-exams-inline]');
  if (!form || !window.fetch || !window.AbortController) return;

  const status = form.querySelector('[data-autosave-status]');
  const TYPING_MS = 1200;
  const SOON_MS = 400;
  let timer = null;
  let controller = null;
  const serialize = () => new URLSearchParams(new FormData(form)).toString();
  let saved = serialize(); // что уже на сервере: без изменений не отправляем

  const say = (text) => { if (status) status.textContent = text; };
  const schedule = (ms) => {
    clearTimeout(timer);
    timer = setTimeout(save, ms);
  };

  // Ошибки — текстом под числом: <span class="exams-inline__error" id="<id>_error">, связан через aria-describedby
  function mark(errors) {
    form.querySelectorAll('.exams-inline__num').forEach((input) => {
      const messages = errors[input.name];
      const errorId = `${input.id}_error`;
      let note = document.getElementById(errorId);
      const describedBy = (input.getAttribute('aria-describedby') || '').split(' ').filter((id) => id && id !== errorId);
      if (messages?.length) {
        if (!note) {
          note = document.createElement('span');
          note.className = 'exams-inline__error';
          note.id = errorId;
          input.after(note);
        }
        note.textContent = messages[0];
        input.setAttribute('aria-invalid', 'true');
        describedBy.push(errorId);
      } else {
        note?.remove();
        input.removeAttribute('aria-invalid');
      }
      if (describedBy.length) input.setAttribute('aria-describedby', describedBy.join(' '));
      else input.removeAttribute('aria-describedby');
    });
  }

  async function save() {
    const body = serialize();
    if (body === saved) { // вернули то, что уже сохранено (например, 120 → 80): ошибок больше нет
      controller?.abort();
      mark({});
      return;
    }
    controller?.abort();
    controller = new AbortController();
    say('Сохраняем…');
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        body: new FormData(form),
        headers: { 'X-Requested-With': 'fetch', Accept: 'application/json' },
        credentials: 'same-origin',
        signal: controller.signal,
      });
      const data = await response.json();
      if (data.ok) {
        saved = body;
        mark({});
        say('Сохранено');
        document.dispatchEvent(new CustomEvent('exams:saved'));
      } else {
        mark(data.errors || {});
        const quiet = !Object.keys(data.errors || {}).length; // ничего не введено — не ругаемся
        say(quiet ? '' : data.message);
      }
    } catch (error) {
      if (error.name === 'AbortError') return;
      say('Не получилось сохранить баллы. Проверьте соединение и попробуйте ещё раз.');
    }
  }

  form.addEventListener('input', () => {
    say('');
    schedule(TYPING_MS);
  });
  form.addEventListener('change', () => schedule(SOON_MS)); // ушли из поля — не ждём конца паузы
  // Enter в поле — «сохранить сейчас», а не отправка формы: иначе браузер уносит на /exams/ или по next.
  // Человек остаётся на месте, фокус — в поле. Так и на /exams/: уйти — только кнопкой «Готово»
  form.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.isComposing || !event.target.matches('input')) return;
    event.preventDefault();
    clearTimeout(timer);
    // Баллы не менялись — запроса не будет, но нажатие не остаётся без ответа (пустой блок — сохранять нечего)
    const some = [...form.querySelectorAll('.exams-inline__num')].some((input) => input.value.trim() !== '');
    if (serialize() === saved && some) say('Сохранено');
    save();
  });
  // Кнопка («Готово» на /exams/) отправляет форму как обычно: незаконченное сохранение не нужно, сервер сохранит сам
  form.addEventListener('submit', () => { clearTimeout(timer); controller?.abort(); });

  // «ещё предметы» / «скрыть» (в сетке — «+ предмет» / «Скрыть»; подписи — data-more / data-less, aria-expanded):
  // раскрыть предметы без балла и (с клавиатуры) встать на первый из них; «скрыть» прячет предметы без балла — стёртый балл значит
  // «предмет убран». «Достижения» в строке только если > 0, подсказка про них — только когда они видны. Пока строка
  // раскрыта, ничего не исчезает. Кнопки нет, когда прятать или раскрывать нечего.
  // Раскрытие — общее (fold.js, resize): пары стоят в абзаце через запятую, поэтому плавно меняется высота блока,
  // новые пары проявляются, уходящие гаснут и прячутся в конце хода. Состояние — aria-expanded кнопки, сразу
  const more = form.querySelector('[data-exams-more]');
  const items = [...form.querySelectorAll('[data-subject]')];
  const hint = form.querySelector('[data-bonus-hint]');
  const filled = (item) => {
    const value = item.querySelector('input').value.trim();
    return value !== '' && !(item.hasAttribute('data-bonus') && Number(value) === 0);
  };
  const syncMore = () => {
    if (!more) return;
    const expanded = form.classList.contains('is-all');
    more.textContent = expanded ? more.dataset.less : more.dataset.more;
    more.setAttribute('aria-expanded', String(expanded));
    more.hidden = expanded ? !items.some(filled) : !items.some((item) => item.classList.contains('is-extra'));
    hint?.classList.toggle('is-extra', !!form.querySelector('[data-bonus].is-extra'));
    // Абзац: кнопки нет — у последней видимой пары запятая не нужна
    const visible = items.filter((item) => expanded || !item.classList.contains('is-extra'));
    items.forEach((item) => item.classList.toggle('is-last', more.hidden && item === visible[visible.length - 1]));
  };
  const withHint = (list) => (hint && list.some((item) => item.hasAttribute('data-bonus')) ? [...list, hint] : list);
  more?.addEventListener('click', () => {
    if (more.getAttribute('aria-expanded') === 'true') {
      more.setAttribute('aria-expanded', 'false');
      window.vzFold.resize(form, () => {
        items.forEach((item) => item.classList.toggle('is-extra', !filled(item)));
        form.classList.remove('is-all');
        syncMore();
        if (more.hidden && window.navKeyboard?.()) form.querySelector('.exams-inline__num')?.focus(); // кнопки больше нет
      }, { open: false, items: withHint(items.filter((item) => !filled(item))) });
      return;
    }
    const entering = form.classList.contains('is-all') ? [] : items.filter((item) => item.classList.contains('is-extra'));
    window.vzFold.resize(form, () => {
      form.classList.add('is-all');
      syncMore();
    }, { items: withHint(entering) });
    if (window.navKeyboard?.()) entering[0]?.querySelector('input').focus(); // фокус — только после клавиатуры (input-mode.js)
  });

  // Абзац: число шириной по содержимому («100», «—»), где браузер не умеет field-sizing: content
  const sizeByContent = form.classList.contains('exams-inline--para') && !CSS.supports?.('field-sizing', 'content');
  const fit = (input) => { input.style.width = input.value ? `${input.value.length + 0.15}ch` : '1.05em'; };
  if (sizeByContent) form.querySelectorAll('.exams-inline__num').forEach(fit);
  form.addEventListener('input', (event) => {
    if (sizeByContent && event.target.matches('.exams-inline__num')) fit(event.target);
    syncMore();
  });
  syncMore();

  // Ссылка на /exams/ с data-exams-open: с JS — к блоку на этой странице (с клавиатуры — и фокус на первое число). На странице вуза блок скрыт до клика
  // ([data-exams-host], над программами), в гайде виден всегда — ссылка просто ведёт к нему, в подборе блок в панели
  // «Баллы ЕГЭ» под фразой ([data-sentence-panel]) — открываем её тем же словом фразы, что и человек (sentence.js)
  const host = form.closest('[data-exams-host]');
  const sentencePanel = form.closest('[data-sentence-panel]');
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-exams-open]');
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (host) {
      // Блок стоит во вкладке «Программы»: если открыта другая — переключаемся на неё
      const panel = host.closest('[role="tabpanel"]');
      if (panel?.hidden) document.querySelector(`[aria-controls="${panel.id}"]`)?.click();
      host.hidden = false;
    }
    const opening = sentencePanel && !sentencePanel.classList.contains('is-open');
    if (opening) document.querySelector(`[aria-controls="${sentencePanel.id}"]`)?.click();
    const target = host || sentencePanel || form;
    const options = { block: target === form ? 'center' : 'nearest' };
    // Через шапку (header.js): отступ от видимой шапки, без полосы над целью
    const reveal = () => (window.navScrollTo ? window.navScrollTo(target, options) : target.scrollIntoView(options));
    // Панель только начала раскрываться (fold.js) — докручиваем, когда она в полной высоте
    if (opening) sentencePanel.addEventListener('fold:end', reveal, { once: true }); else reveal();
    if (window.navKeyboard?.()) form.querySelector('.exams-inline__num')?.focus({ preventScroll: true });
  });

  // Другие страницы: после сохранения подменить их области [data-exams-refresh] из свежей копии страницы.
  // Пока идёт запрос, области — aria-busy и бледнеют до 0.5 (pages.css); новые встают бледными и светлеют до 1
  const regions = () => [...document.querySelectorAll('[data-exams-refresh]')];
  if (!regions().length) return;
  const busy = (on) => regions().forEach((el) => { if (on) el.setAttribute('aria-busy', 'true'); else el.removeAttribute('aria-busy'); });
  let refreshing = null;
  window.addEventListener('pagehide', () => { refreshing?.abort(); busy(false); }); // «назад» из bfcache — не бледной
  document.addEventListener('exams:saved', async () => {
    refreshing?.abort();
    const mine = new AbortController();
    refreshing = mine;
    busy(true);
    try {
      const response = await fetch(location.href, { credentials: 'same-origin', signal: mine.signal });
      if (!response.ok) { busy(false); return; }
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      if (refreshing !== mine) return;
      // Какие папки и строки были открыты — те и останутся (строки по id, папки по заголовку)
      const keyOf = (d) => d.id || (d.matches('.faculty') ? `faculty:${d.querySelector('.fac h3')?.textContent.trim()}` : '');
      const openKeys = new Set([...document.querySelectorAll('details[open]')].map(keyOf).filter(Boolean));
      regions().forEach((old) => {
        const fresh = doc.querySelector(`[data-exams-refresh="${old.dataset.examsRefresh}"]`);
        if (!fresh) return;
        const node = document.importNode(fresh, true);
        node.querySelectorAll('details').forEach((d) => {
          const key = keyOf(d);
          if (key) d.open = openKeys.has(key);
        });
        node.setAttribute('aria-busy', 'true');
        old.replaceWith(node);
      });
      document.body.getBoundingClientRect(); // новые области отрисованы бледными — светлеют с 0.5
      busy(false);
      window.navLightup?.(); // проявление серого продолжения абзаца — для нового абзаца тоже
    } catch (error) {
      if (error.name !== 'AbortError') busy(false); /* не вышло — числа обновятся при следующем заходе */
    }
  });
})();
