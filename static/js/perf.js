// Автоматический «лёгкий» режим по замеру кадров: страхует там, где память и ядра не видны (Safari, Firefox).
// Включаем html.lite только при уверенности — ложное срабатывание на мощном ПК хуже пропуска:
//   — замер не в первые секунды, а через PAUSE мс после полной загрузки (загрузка сама даёт провалы);
//   — окна по WINDOW мс; «плохое» окно: медиана кадра не меньше SLOW_MS (то есть около 20 кадров/с и ниже);
//     50 мс — выше 33 мс экономичного режима экрана на 30 Гц, чтобы тот не принимался за слабое устройство;
//   — нужно NEED плохих окон подряд; любое хорошее окно, скрытая вкладка или прокрутка в окне сбрасывают счёт;
//   — замер не дольше LIMIT мс, дальше цикл кадров не крутится вовсе.
// Решение запоминается на сутки (vuzorenie:lite-until), чтобы не мерить на каждой странице; base.html читает его
// в inline-скрипте. Больше ничего здесь не делается: сам режим целиком в CSS (layers.css).
(() => {
  const html = document.documentElement;
  if (html.classList.contains('lite')) return;
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;  // движения нет, замерять нечего

  const PAUSE = 5000;
  const WINDOW = 3000;
  const SLOW_MS = 50;
  const NEED = 3;
  const LIMIT = 60000;
  const KEEP = 24 * 60 * 60 * 1000;

  let bad = 0;
  let frames = [];
  let last = 0;
  let start = 0;
  let windowStart = 0;
  let dirty = false;  // в окне была прокрутка или вкладка пряталась: окно не считаем

  const median = (a) => a.slice().sort((x, y) => x - y)[a.length >> 1];
  const resetWindow = (now) => { frames = []; windowStart = now; last = 0; dirty = false; };

  const decide = () => {
    html.classList.add('lite');
    try { localStorage.setItem('vuzorenie:lite-until', String(Date.now() + KEEP)); } catch (e) { /* без хранилища — на этой странице */ }
  };

  const tick = (now) => {
    if (document.hidden) { dirty = true; last = 0; }
    if (now - start > LIMIT) return;  // не определились — больше не мерим
    if (last && now - last < 1000) frames.push(now - last);  // скачок больше секунды — вкладка спала, не кадр
    last = now;
    if (now - windowStart >= WINDOW) {
      if (dirty || frames.length < 5) {
        bad = 0;  // мало данных или окно нечистое — не судим
      } else if (median(frames) >= SLOW_MS) {
        bad += 1;
        if (bad >= NEED) { decide(); return; }
      } else {
        bad = 0;
      }
      resetWindow(now);
    }
    requestAnimationFrame(tick);
  };

  const begin = () => setTimeout(() => requestAnimationFrame((now) => {
    start = now;
    resetWindow(now);
    addEventListener('scroll', () => { dirty = true; }, { passive: true });
    requestAnimationFrame(tick);
  }), PAUSE);

  if (document.readyState === 'complete') begin();
  else addEventListener('load', begin, { once: true });
})();
