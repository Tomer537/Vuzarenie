// Выпадающий список в стиле сайта вместо браузерного: .select > select. Нужен только в настройках профиля
// (подключается там же): во фразах-фильтрах город — список вариантов в панели (components/_choices.html).
// Прогрессивное улучшение: без JS остаётся обычный <select> с нашей стрелкой, форма работает как раньше.
//
// Родной <select> остаётся в разметке (скрыт): он хранит значение, уходит в форму и получает событие change —
// поэтому живой подбор и любая другая форма ничего не замечают. Рядом строим кнопку (выглядит как поле .input) и
// список вариантов role="listbox". Клавиатура: Enter, Пробел и стрелка вниз открывают; стрелки, Home и End двигают
// выбор; Enter и Пробел подтверждают; Esc закрывает и возвращает фокус на кнопку; буква — к первому варианту на неё.
// Клик мимо закрывает. Не помещается снизу, а сверху места больше — список открывается вверх.
// Раскрытие — общее (fold.js): список в обёртке .select__drop.fold, за --dur-ui; aria-expanded меняется сразу.
(() => {
  let openedBox = null;
  let uid = 0;

  function build(box) {
    const native = box.querySelector('select');
    if (!native || box.classList.contains('select--custom')) return;
    uid += 1;
    const id = native.id || `select-${uid}`;
    const label = native.id ? document.querySelector(`label[for="${native.id}"]`) : null;

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'input select__button';
    button.setAttribute('aria-haspopup', 'listbox');
    button.setAttribute('aria-expanded', 'false');
    button.id = `${id}-button`;
    const text = document.createElement('span');
    text.className = 'select__value';
    button.append(text);

    const list = document.createElement('ul');
    list.className = 'select__list';
    list.setAttribute('role', 'listbox');
    list.tabIndex = -1;
    list.id = `${id}-list`;
    button.setAttribute('aria-controls', list.id);
    const drop = document.createElement('div');
    drop.className = 'select__drop fold';
    drop.append(document.createElement('div'));
    drop.firstChild.append(list);
    if (label) {
      if (!label.id) label.id = `${id}-label`;
      button.setAttribute('aria-labelledby', `${label.id} ${button.id}`);
      list.setAttribute('aria-labelledby', label.id);
      label.addEventListener('click', (event) => { event.preventDefault(); button.focus(); });
    }

    const items = [...native.options].map((option, index) => {
      const li = document.createElement('li');
      li.className = 'select__option';
      li.setAttribute('role', 'option');
      li.id = `${id}-option-${index}`;
      li.dataset.index = String(index);
      li.textContent = option.textContent; // выбранный — полужирным (CSS), без галочки
      if (option.disabled) li.setAttribute('aria-disabled', 'true');
      list.append(li);
      return li;
    });

    let active = native.selectedIndex;

    const show = () => {
      text.textContent = native.options[native.selectedIndex]?.textContent ?? '';
      items.forEach((li, i) => li.setAttribute('aria-selected', String(i === native.selectedIndex)));
    };
    const highlight = (index, scroll = true) => {
      active = index;
      items.forEach((li, i) => li.classList.toggle('is-active', i === index));
      const li = items[index];
      if (li) {
        button.setAttribute('aria-activedescendant', li.id);
        if (scroll) li.scrollIntoView({ block: 'nearest' });
      }
    };
    const close = (focus = false) => {
      if (!box.classList.contains('is-open')) return;
      box.classList.remove('is-open'); // .select--up остаётся до конца закрытия: список уходит туда же, откуда пришёл
      window.vzFold.set(drop, false);
      button.setAttribute('aria-expanded', 'false');
      button.removeAttribute('aria-activedescendant');
      if (openedBox === box) openedBox = null;
      if (focus) button.focus();
    };
    const open = () => {
      if (openedBox && openedBox !== box) openedBox.dispatchEvent(new Event('select:close'));
      openedBox = box;
      box.classList.add('is-open');
      window.vzFold.set(drop, true);
      button.setAttribute('aria-expanded', 'true');
      // Места снизу меньше высоты списка, а сверху больше — открываем вверх
      const rect = button.getBoundingClientRect();
      const need = Math.min(list.scrollHeight, 288) + 8;
      box.classList.toggle('select--up', window.innerHeight - rect.bottom < need && rect.top > window.innerHeight - rect.bottom);
      highlight(native.selectedIndex);
    };
    const choose = (index) => {
      if (index < 0 || native.options[index]?.disabled) return;
      const changed = native.selectedIndex !== index;
      native.selectedIndex = index;
      show();
      close(true);
      if (changed) native.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const step = (from, dir) => {
      let i = from;
      do { i += dir; } while (native.options[i]?.disabled);
      return native.options[i] ? i : from;
    };

    button.addEventListener('click', () => (box.classList.contains('is-open') ? close() : open()));
    list.addEventListener('click', (event) => {
      const li = event.target.closest('.select__option');
      if (li && li.getAttribute('aria-disabled') !== 'true') choose(Number(li.dataset.index));
    });
    list.addEventListener('mousemove', (event) => {
      const li = event.target.closest('.select__option');
      if (li && Number(li.dataset.index) !== active) highlight(Number(li.dataset.index), false);
    });
    list.addEventListener('mousedown', (event) => event.preventDefault()); // фокус остаётся на кнопке

    button.addEventListener('keydown', (event) => {
      const isOpen = box.classList.contains('is-open');
      const key = event.key;
      if (key === 'Escape' && isOpen) { event.preventDefault(); close(true); return; }
      if (key === 'Tab') { close(); return; }
      if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(key)) {
        event.preventDefault();
        if (!isOpen) { open(); return; }
        const next = key === 'Home' ? step(-1, 1) : key === 'End' ? step(items.length, -1)
          : step(active, key === 'ArrowDown' ? 1 : -1);
        highlight(next);
        return;
      }
      if (key === 'Enter' || key === ' ') {
        event.preventDefault();
        if (isOpen) choose(active); else open();
        return;
      }
      if (key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const hit = native.options.length && [...native.options].findIndex(
          (o, i) => i > (isOpen ? active : native.selectedIndex) && !o.disabled && o.textContent.trim().toLowerCase().startsWith(key.toLowerCase()),
        );
        const found = hit >= 0 ? hit : [...native.options].findIndex(
          (o) => !o.disabled && o.textContent.trim().toLowerCase().startsWith(key.toLowerCase()),
        );
        if (found >= 0) { if (isOpen) highlight(found); else choose(found); }
      }
    });
    box.addEventListener('select:close', () => close());
    native.addEventListener('change', show); // значение поменяли снаружи

    native.classList.add('select__native');
    native.tabIndex = -1;
    native.setAttribute('aria-hidden', 'true');
    box.classList.add('select--custom');
    box.append(button, drop);
    window.vzFold.set(drop, false, { instant: true });
    show();
  }


  document.addEventListener('click', (event) => {
    if (openedBox && !openedBox.contains(event.target)) openedBox.dispatchEvent(new Event('select:close'));
  });
  window.addEventListener('blur', () => openedBox?.dispatchEvent(new Event('select:close')));
  document.querySelectorAll('.select').forEach(build);
})();
