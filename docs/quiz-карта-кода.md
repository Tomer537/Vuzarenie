# Карта кода для адаптивного теста

*Этап 0 из «План-адаптивного-теста.md» · 04.10.2026 · состояние `main` на коммите dfa1315*

*Это снимок кода до переделки. Как тест устроен теперь — «План адаптивного теста», разделы 5–10, и `apps/quiz/engine.py`, `config.py`.*

Здесь записано, как то, о чём говорит план, называется в коде на самом деле, кто читает результат теста и где план расходится с кодом.

## 1. Настоящие имена

### 1.1. Модели (`apps/quiz/models.py`)

| В плане | В коде | Важные поля |
|---|---|---|
| Тип | `InterestType` | `code` (6 кодов RIASEC), `name` («Практик»…), `description` (текст на странице результата), `order`. **Натурального ключа нет** — фикстуры ссылаются на `pk` |
| Область | `InterestArea` | `code` (slug), `name`, `main_type` (FK на тип, `null=True`), `interest_types` (M2M, для интересов не используется с 02.10), `group_codes`. Свойство `type_code` = `main_type.code`. **Натурального ключа нет** |
| Вопрос | `Question` | `text`, `interest_type` (FK, `PROTECT`), `order`, `is_active` |
| `Answer` | **такой модели нет** | ответы — шкала в коде: `services.CHOICES = [(2, "Нравится"), (1, "Всё равно"), (0, "Не нравится")]` |
| Результат | `QuizResult` | `user` (`related_name="quiz_results"`), `scores` (JSON `{"realistic": 100, …}`, проценты), `created_at`; `ordering = ["-created_at"]`, последний = `user.quiz_results.first()` |

Распределение областей по `main_type` в базе и в `quiz.json` совпадает с таблицей 4.4 плана: исследователь 4 области (physics, chemistry, biology, medicine), практик 3 (engineering, architecture, it), творец 3 (design, media, philology), социальный 2 (psychology, history), предприниматель 2 (management, law), организатор 2 (economics, math). `pk` типов 1–6 и областей 1–16 в рабочей базе и в фикстуре одинаковые.

В рабочей базе 24 `QuizResult` у 2 пользователей и 24 `Question`.

### 1.2. Миграции

`0001_initial` … `0005_fill_main_type`. В 0002/0003 схема и данные уже разнесены из-за `pending trigger events` (план, 8.4). База — PostgreSQL, тесты тоже на нём.

### 1.3. Адреса (`apps/quiz/urls.py`)

| Адрес | Имя | View | Что делает |
|---|---|---|---|
| `/test/` | `quiz` | `views.quiz` | GET: есть результат и нет `?again=1` → redirect на результат; иначе все 24 вопроса. POST: проверка, что отвечено всё, счёт, `QuizResult` (если вошёл), сессия, `take_quiz` → redirect на результат |
| `/test/result/` | `quiz_result` | `views.result` | нет результата → redirect на `/test/`; иначе `result_context` + `figure_areas` |
| `/dev/figures/` | — | `views.dev_figures` | только при DEBUG, к тесту не относится |

Новых адресов `/test/answer/` и `/test/restart/` пока нет. Имена `quiz` и `quiz_result` используются в шапке, ленте, главной, профиле, подборе — их сохраняем.

### 1.4. Шаблоны и JS

- `apps/quiz/templates/quiz/quiz.html` — одна форма со всеми вопросами (`<fieldset class="question">` с радиокнопками `.choice`), полоса прогресса (`data-progress`, скрыта без JS), кнопки «Назад» / «Дальше» / «Узнать результат» в `.quiz__nav`. В шапке «{{ questions|length }} утверждений, около 5 минут».
- `apps/quiz/templates/quiz/result.html` — заголовок по `top` (сильные типы) или «Явного типа нет», полосы шести типов (`types`), описания сильных типов, «Подходящие области» (`areas`, у каждой `.directions`), кнопки «Подобрать программы», «Пройти заново» (`?again=1`), «Смотреть подходящие вузы».
- `static/js/quiz.js` — показывает вопросы по одному, «Назад» / «Дальше», пауза `ADVANCE_MS = 200` перед переходом. **Анимации смены вопроса 220 + 220 мс нет** — по плану (9.3) новую не делаем.
- CSS теста — `static/css/pages.css`, строки 33–95: `.quiz-page`, `.quiz__progress`, `.quiz__bar(-fill)`, `.quiz__count`, `.question`, `.question__text`, `.question__choices`, `.choice` (стили рассчитаны на `<label><input type=radio><span>`), `.quiz--steps`, `.quiz__nav`.
- Версия статики — `asset_v` в `templates/base.html` (текущий номер — в самом файле). По правилу из комментария там же её надо поднять при правке `quiz.js`.

### 1.5. Остальное в `apps/quiz`

- `services.py` — старый счёт (`read_answers`, `calculate_scores`, `CHOICES`, `MAX_POINTS`), чтение результата (`get_scores(request)`, `has_result`, `SESSION_KEY = "quiz_scores"`), страница результата (`ranked_types`, `areas_for`, `result_context`, `result_area_codes`), плюс функции областей вузов (`all_areas`, `area_for_direction`, `top_areas`, `university_areas`, `attach_areas`) — их тест не касается, не трогаем.
- `signals.py` — `user_logged_in`: забирает `quiz_scores` из сессии и создаёт `QuizResult`. После него (порядок `INSTALLED_APPS`) срабатывает `recs.signals.move_guest_interests`.
- `admin.py` — `InterestTypeAdmin` с `QuestionInline`, `QuestionAdmin`, `QuizResultAdmin` (только чтение `scores`).
- `figures.py` + `templatetags/figures.py` — фигуры фона, берут коды областей снаружи; результат теста сами не читают.
- `tests.py` — 5 тестов редиректа `/test/` ↔ `/test/result/` и повторного прохождения (POST ответов по `Question`).
- `fixtures/quiz.json` — 6 типов, 16 областей, 24 вопроса.

## 2. Кто читает результат теста

Все читают одно из двух: `quiz_services.get_scores(request)` (база или сессия) или `user.quiz_results.first()`. Дальше почти всё идёт через `apps.recs.interests.strong_types(type_scores)` и `quiz_areas(type_scores)`.

| Где | Что берёт | Что меняется (этап 6) |
|---|---|---|
| `recs/interests.py` `strong_types(type_scores)` | сильные типы по `weights.STRONG_TYPE_GAP = 15`, `MAX_STRONG_TYPES = 3` | → `result.top_types` (при `unclear` пусто) |
| `recs/interests.py` `quiz_areas(type_scores)` | все области сильных типов по `main_type` | → `result.top_areas` (2–4 области), при `unclear` пусто |
| `recs/interests.py` `take_quiz`, `replace_with_quiz`, `reset_to_quiz`, `differs_from_quiz`, `apply_quiz` | области из `quiz_areas` | принимают результат вместо `type_scores` |
| `quiz/views.py` `quiz` | после теста `take_quiz(store, scores)` | → `take_quiz(store, result)` в `services.finish` |
| `quiz/services.py` `result_context`, `areas_for` | `strong_types`, `quiz_areas` | → `top_types`, `top_areas`, `confidence`, `reason` |
| `quiz/services.py` `result_area_codes` | области сильных типов — фигуры результата и фигуры без ведущих типов (`recs/scoring.figure_areas`) | → `top_areas` |
| `recs/profile.py` `get_profile`, `profile_for_user` | `get_scores` / `quiz_results.first().scores` → `context.type_scores`; `strong_types` для `recs_explain`; `has_interest_signals` | → последний результат версии 2 |
| `recs/views.py` `interests_reset` | `get_scores(request)` → `reset_to_quiz` | → текущий результат |
| `podbor/views.py` `podbor` | `get_scores(request)`: `has_quiz`, `differs_from_quiz` | → текущий результат |
| `catalog/views.py` `feed` | `profile.type_scores`: `personalized`, полосы `ranked_types` | версия 2, иначе «теста нет» |
| `catalog/views.py` `home` | `profile.type_scores` → `has_quiz`; `Question.objects…count()` → `questions_count` | версия 2; `questions_count = TYPICAL_LENGTH` (7.4) |
| `templates/home.html:70` | «Тест из N вопросов» | «Тест примерно из N вопросов» — одно слово (7.4; «из около» не по-русски) |
| `accounts/views.py` `profile` | `quiz_results.first()` → дата и полосы `ranked_types(result.scores)` | последний результат версии 2; «Тест обновился — пройдите заново», если есть только старый (7.3) |
| `recs/management/commands/recs_explain.py` | `quiz_results.first().scores`, `profile.strong_types` | версия 2 |
| `recs/management/commands/recs_backfill.py` | `apply_quiz(store, user.quiz_results.first().scores)` | версия 2 |
| `recs/management/commands/recs_personas.py` | создаёт `QuizResult(scores=…)` и `apply_quiz` | персонажам нужен результат версии 2 с `top_types` / `top_areas` |

Фигуры: `figures_for` результат не читает — коды областей ему передают `result_area_codes` и `recs/scoring.figure_areas`, поэтому достаточно поменять `result_area_codes`.

Ссылки «Пройти тест» / «Пройти заново» (`{% url 'quiz' %}` и `{% url 'quiz' %}?again=1`) есть в шапке, на главной, в ленте, в профиле и в подборе.

## 3. Расхождения плана с кодом и что предлагаю

**Р1. Модели `Answer` нет.** На этапе 8 удаляются `Question`, `QuestionInline` в `InterestTypeAdmin`, `QuestionAdmin`, вопросы из `quiz.json` и старый счёт в `services.py` (`CHOICES`, `MAX_POINTS`, `read_answers`, `calculate_scores`).

**Р2. Раздел 7.1 устарел.** После PR #36 (03.10.2026) сигнала типа нет (`CONTRIB_TYPE_SIGNAL` и формула 4.1 удалены, тест влияет только через чипы). Тест применяется не через `apply_quiz`, а через `take_quiz` → `replace_with_quiz`: все записи удаляются, области теста — `on / quiz`. `apply_quiz` остался только для `recs_backfill`. Предлагаю читать 7.1 так: всё, что сейчас берёт `quiz_areas(type_scores)`, берёт `result.top_areas`, а `strong_types` — `result.top_types`. Пункт про `type_signal` пропускаю. В «Плане системы рекомендаций» обновить 3.3, 4.1, 12.1 № 1–2 и добавить строку в его раздел 17.

**Р3. Два порога сильного типа.** В `recs/weights.py` — `STRONG_TYPE_GAP = 15` и `MAX_STRONG_TYPES = 3` (проценты), в новом `quiz/config.py` будут `TYPE_GAP = 0.15`, `STRONG_MIN = 0.55`, `MAX_STRONG = 3`. После этапа 6 константы в `weights.py` никто не читает. Предлагаю удалить их оттуда, чтобы порог жил в одном месте.

**Р4. Версия результата.** `scores` переиспользуем как `type_scores` (8.2): старый код, который рисует полосы, не сломается. Поле `version`: миграция ставит существующим 1, у модели по умолчанию 2. Читать результат будет одна функция (`services.latest_result(user)`, только `version = 2`) вместо `quiz_results.first()` в пяти местах.

**Р5. Результат гостя в сессии.** Сейчас `quiz_scores` хранит только проценты типов. Предлагаю новый ключ `quiz_result` с тем же словарём, что и поля `QuizResult`. Старый `quiz_scores` в сессии считается результатом версии 1, то есть «теста нет». Сигнал при входе переносит `quiz_result` целиком.

**Р6. Ссылки `?again=1` вне `apps/quiz`.** «Пройти заново» на главной и в профиле — это `GET /test/?again=1`, а шаблоны главной и профиля в разделе 7 не названы. Предлагаю не трогать их и сделать так, чтобы `GET /test/` работал по правилу:
1. есть незаконченное прохождение — показать текущий вопрос;
2. есть результат и нет `?again=1` — redirect на результат (как сейчас);
3. иначе — новое прохождение.

Кнопка «Пройти заново» на странице результата (шаблон теста) станет POST-формой на `/test/restart/`, как в 10.2.

**Р7. Кнопки ответа без новых стилей.** Стили `.choice` рассчитаны на `<label><input type="radio"><span>`, а по плану ответ — `<button type="submit">`. Попробую собрать блок из существующих классов (`.question`, `.question__choices`, `btn`, `btn--text`). Если длинный текст занятия в `btn` не переносится и ломает раскладку, добавлю минимальное правило и скажу об этом на этапе 7.

**Р8. Тесты, которые проходят старый тест.** От старой формы зависят `apps/quiz/tests.py` (повторное прохождение POST-ом ответов по `Question`) и `apps/recs/tests/test_views.py` (помощник `take_quiz` отправляет 24 ответа, на нём ~12 тестов). Ещё `test_interests.py`, `test_scoring.py`, `test_pages.py`, `test_commands.py` подают в `strong_types` / `quiz_areas` / `QuizResult` словари процентов. На этапах 5–6 их придётся переписать на новый результат (смысл проверок прежний). Это файлы `apps/recs` — считаю их частью раздела 7.1.

**Р9. `asset_v`.** Правка `quiz.js` по правилу проекта требует поднять `asset_v` в `templates/base.html` (одна цифра).

**Р10. Длина 20–31 сходится.** 9 + (3…8) + (6…12) + 2 = 20…31. Проверочная пара этапа 2 идёт после 2-го ответа, этап 2 — минимум 3 ответа; проверочная этапа 3 — после 5-го, этап 3 — минимум 6. Значит, обе проверочные всегда успевают показаться.

### Решения Глеба (04.10.2026)

- Р2 — да; `apply_quiz` (`recs_backfill`) тоже на `top_areas`, результаты `version 1` пропускает.
- Р3 — да и шире: `strong_types()` и `quiz_areas()` только читают `top_types` / `top_areas`, константы из `weights.py` удаляются.
- Р6 — логика `GET /test/` одобрена; «Пройти заново» и на странице результата — ссылка `?again=1`, `/test/restart/` — только посреди теста.
- Р8 — тесты `recs` переписываются на помощник `make_quiz_result(user, top_types, top_areas, confidence="clear")`; через настоящий проход — 1–2 сквозных теста; число тестов не уменьшается.
- Р9 — `asset_v` поднимаем. 7.4 — «Тест примерно из 24 вопросов».

Решения записаны в план: 7.1, 7.4, 10.2.

## 4. Что запускать

- `python manage.py test` — на `main` 224 теста, все зелёные (04.10.2026).
- После этапа 2 у всех: `python manage.py migrate` и `python manage.py loaddata quiz_items`.
- Выгрузка банка после правок в админке — без `--natural-foreign` (натуральных ключей у типов и областей нет):
  `python manage.py dumpdata quiz.QuizItem --indent 2 > apps/quiz/fixtures/quiz_items.json`
