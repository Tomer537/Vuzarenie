# Карта кода для системы рекомендаций

*Этап 0 из «План-системы-рекомендаций.md» · 02.10.2026 · состояние `main` на коммите 0b5cc8a*

*Пометка 17.10.2026 (редизайн «бумага и озарение», ветка `design/paper-ozarenie`): витрина (`featured`, `showcase`), фигуры фона (`figure_areas`, `result_area_codes`), метки областей карточек (`attach_areas`, `university_card.html`, `_area_chips.html`) и заголовок ведущих типов (`lead_title`) удалены вместе с их выводом. Лента, страница вуза и профиль показывают строки (`includes/_university_line.html`, `components/_program_line.html`, `catalog/_program_row.html`); числа строк вуза — `catalog.views.university_lines`. Строки ниже, где это упомянуто, — история.*

Здесь записано, как то, о чём говорит план, называется в коде на самом деле, где сейчас считается каждая рекомендация и что может сломаться.

## 1. Настоящие имена

### 1.1. Модели и поля

| В плане | В коде | Важные поля |
|---|---|---|
| Пользователь | `accounts.User` (`settings.AUTH_USER_MODEL`) | вход по `email`, `bonus_points` (достижения, 0–10) |
| Вуз | `catalog.University` | `name`, `short_name`, `slug`, **`city`** (`CharField(100)`), `Meta.ordering = ["name"]` |
| Направление | `catalog.Direction` | **`code`** (`"09.03.01"`, `max_length=8`, unique), `name` |
| Программа | `catalog.Program` | `university` (FK, `related_name="programs"`), `direction` (FK, `related_name="programs"`), `name`, `tuition_fee`, `study_form` |
| Тип | `quiz.InterestType` | `code` (`realistic`, `investigative`, `artistic`, `social`, `enterprising`, `conventional`), `name` («Творец»…), `order` |
| Область | `quiz.InterestArea` | `code` (slug: `it`, `physics`…), `name`, `interest_types` (M2M, `related_name="areas"`), `main_type` (FK, цвет), `group_codes` («09, 10» или «38.03.01») |
| Результат теста | `quiz.QuizResult` | `user` (`related_name="quiz_results"`), `scores` (JSON `{"artistic": 88, …}`, проценты), `created_at`; `ordering = ["-created_at"]`, последний = `user.quiz_results.first()` |
| Лайк вуза | `accounts.Favorite` | `user` (`related_name="favorites"`), `university` (`related_name="favorites"`), `created_at` |
| Сохранённая программа («Мой список») | `podbor.SavedProgram` | `user` (`related_name="saved_programs"`), `program` (`related_name="saved_by"`), `created_at` |
| Баллы ЕГЭ | `podbor.ExamScore` | `user` (`related_name="exam_scores"`), `subject`, `score`, `is_estimate` |
| Проходные | `scores.PassingScore` | `program` (`related_name="scores"`), `year`, `place_type` (`budget`/`paid`), `score` (может быть пустым), `places` |
| Предметы программы | `scores.ProgramSubject` | `program` (`related_name="subjects"`), `subject`, `min_score`, `choice_group` |

### 1.2. Связь программа → направление → область → тип

- **Внешнего ключа «программа → область» нет.** Область находится по коду направления: `InterestArea.matches_code(direction_code)` (без запросов), `quiz_services.area_for_direction(code, areas)` — первая подходящая область.
- В текущих данных каждая программа попадает **ровно в одну** область (212 программ: в две области — 0, ни в одну — 1). Значит, «вес области программы» из плана 4.3 определён однозначно.
- **Область → тип — две разные связи:**
  - `main_type` — один тип, отвечает за цвет;
  - `interest_types` — один-два типа, сейчас по ним лента и «Результат теста» ищут подходящие области.
  - Они не всегда совпадают. Пример: `it` — `main_type = realistic`, а `interest_types = investigative, conventional`. Подробнее — риск Р3.

### 1.3. Адреса

| Страница | Имя url | View |
|---|---|---|
| Главная | `home` | `catalog.views.home` |
| Вузы (лента) | `feed` | `catalog.views.feed` |
| Страница вуза | `university_detail` (slug) | `catalog.views.university_detail` |
| Подбор | `podbor` | `podbor.views.podbor` |
| Баллы ЕГЭ | `exams` | `podbor.views.exams` |
| В «Мой список» / убрать | `toggle_saved` (pk) | `podbor.views.toggle_saved` |
| Лайк вуза | `toggle_favorite` (slug) | `accounts.views.toggle_favorite` |
| Тест / результат | `quiz` / `quiz_result` | `quiz.views.quiz` / `quiz.views.result` |
| Профиль | `profile` | `accounts.views.profile` |
| Вход / регистрация | `login` / `register` | `LoginView` / `accounts.views.register` |

### 1.4. Сессия гостя

| Что | Ключ | Константа | Формат |
|---|---|---|---|
| Тест | `"quiz_scores"` | `quiz.services.SESSION_KEY` | `{"artistic": 88, …}` |
| Баллы ЕГЭ | `"exam_scores"` | `podbor.services.EXAMS_SESSION_KEY` | `{"scores": {"math": 82}, "bonus": 0, "is_estimate": True}` |
| Интересы (новое) | `"recs_interests"` | — | по плану 3.2 |
| Предпочтения (новое) | `"recs_prefs"` | — | — |

### 1.5. Сервисы, которые переиспользуем

- **Шансы:** `podbor.services.evaluate(program, exams, wanted_areas, all_areas, place, max_fee)` → `item` (группа, `diff`, `over_budget`, `chart`, причины). Своего расчёта шансов в `recs` не пишем, берём `item["group"]` отсюда.
- **Загрузка программ без N+1:** `podbor.services.programs_queryset()` — `select_related("university", "direction")` + `prefetch_related("scores", "subjects__subject")`.
- **Баллы:** `podbor.services.get_exams(request)`.
- **Тест:** `quiz.services.get_scores(request)`, `ranked_types(scores)`.
- **Области:** `quiz.services.all_areas()` (один запрос), `area_for_direction()`, `top_areas()` (`attach_areas()` удалён 16.10 вместе с метками областей у вузов).

## 2. Где сейчас считается каждая рекомендация

| Страница / блок | Файл и функция | На чём строит | Что делать по плану |
|---|---|---|---|
| Подбор: чипы по умолчанию | `podbor/views.py: podbor()` → `services.default_area_codes()` → `quiz.result_area_codes()` | топ-2 типа теста, области с `main_type` из них | брать `profile.interests_on`; `areas` в GET — временная замена |
| Подбор: фильтры город / места / цена по умолчанию | `podbor/views.py: podbor()` (`place="any"`, остальное пусто) | ничего | брать из `UserPrefs` |
| Подбор: первый заход | `podbor/views.py`, коммит cbb364c: `only_areas=True` | — | см. риск Р1 |
| Подбор: порядок внутри групп | `podbor/services.py: podbor()` → `by_interest_then_margin` | область в выбранных, потом `diff` | `rank_items` |
| Подбор: «Шансы пока не посчитать», «Не подходят предметы» | там же, `by_interest_then_name` | область в выбранных, потом название | по `match` (`rank_items`) |
| `item.interest_match` | `podbor/services.py: evaluate()` | область в `wanted_areas` | `match ≥ 0.5`, тип bool |
| `item.reasons`, `item.notes` | `podbor/services.py: _reasons()` | «{область} — совпадает с интересами» | заменить строкой из `reasons_for`, остальное не трогать |
| Профиль: «Мой список» | `podbor/services.py: saved_items()` | свежие сверху; `wanted` из топ-2 теста (для `interest_match`) | группа шанса, потом `match` |
| Профиль: `saved_summary` | `podbor/services.py: list_summary()` | баланс групп, лимит 5 вузов | + подсказка «Нет программ по вашему главному интересу» |
| Лента: порядок вузов | `quiz/services.py: personalize_feed()` | топ-2 типа → области через `interest_types` → число подходящих программ | `rank_universities`; функцию удалить |
| Лента: `matched_directions` | там же | — | **в шаблонах не используется** (только в комментарии `feed.html`) — удалить вместе с функцией |
| Лента: витрина | `quiz/services.py: featured_program(universities[0], scores)` | программы первого вуза из областей топ-2; выше та, где больше лет с баллами | `featured`; см. риск Р5 — **[удалено редизайном 16.10: витрины нет]** |
| Лента: подпись | `feed.html`, `{% if personalized %}` | `personalized` = тест пройден | «Подобрано по вашим интересам и баллам»; см. риск Р6 |
| Главная, глава «Подбор»: «Ваш результат» (баллы введены) | `catalog/views.py: home()` → `_result_summary(evaluate_programs(profile))` | `score` | три числа «надёжно / реально / мечта» и три лучшие программы из разных вузов; вуза-витрины на главной больше нет |
| Главная, глава «Интересы»: плитки типов | `home()` → `_type_tiles(top_areas(...), InterestType, lead_types)` | число программ области | плитка типа «выбран вами», если тип в `lead_types` |
| Главная: лента новостей | `news/services.py: latest_mixed` | дата новости | до двух от вуза, вузы чередуются |
| Страница вуза: программы | `catalog/views.py: university_detail()` | `direction__code`, `name` | по `score` |
| Страница вуза: карточка «проходной» в шапке (`featured`) | `university_detail()` → `featured_program(university, scores)` | области топ-2 | **в плане нет**, см. риск Р7 — **[удалено редизайном 15.10: плиток шапки нет]** |
| Профиль: «Избранные вузы» | `accounts/views.py: profile()` | порядок лайков (`-favorites__created_at`) | `rank_universities` + `university_stats` |
| Профиль: «Перспективное направление» | `quiz/services.py: promising_direction(user, areas)` | области топ-2 по порядку → первое направление с программами в лайкнутых вузах | `perspective`; функцию удалить |

**Не рекомендации, оставляю как есть** [допущение]:
- ~~`figure_areas` (`quiz.result_area_codes`) — декоративные фигуры на фоне~~ — удалено редизайном 16.10 (фигур нет; «тест пройден» на главной — `has_quiz`).
- ~~`top` в `university_card.html` и `feed.html` — цвет меток областей~~ — удалено редизайном 16.10 (меток областей у вузов нет).
- «Результат теста» (`result_context`, `areas_for`) — по плану «без изменений».
- Ссылки `?areas=…&only_areas=on` из «Результата теста» и «Областей в базе» — по плану это временная замена через GET, ничего не сохраняет.

## 3. Как тест хранит результат

- **Подсчёт:** `quiz.services.calculate_scores(questions, answers)` → проценты по типам `{"artistic": 88, …}` (сумма ответов / максимум × 100, округление).
- **Сохранение:** `quiz.views.quiz`, POST:
  - всегда `request.session["quiz_scores"] = scores` («для гостя и на всякий случай»);
  - вошедший — ещё `QuizResult.objects.create(user=…, scores=…)`.
  - **Сюда встаёт `apply_quiz`** (и для гостя, и для вошедшего).
- **Чтение:** `quiz.services.get_scores(request)` — у вошедшего последний `QuizResult`, иначе сессия.
- **Перенос при входе:** сигнал `user_logged_in`:
  - `quiz/signals.py: save_guest_result` — `session.pop("quiz_scores")` → `QuizResult`;
  - `podbor/signals.py: save_guest_exams` — `session.pop("exam_scores")` → `ExamScore`.
  - Регистрация тоже проходит через сигнал: `register()` вызывает `login()`.
  - Обработчики срабатывают в порядке подключения, то есть в порядке `INSTALLED_APPS` (`quiz` раньше `podbor`). Если поставить `apps.recs` после них, `merge_session_into_user` получит уже перенесённый тест. Вызов делаю тоже сигналом в `apps/recs` — так не нужно править чужие `signals.py`.

**Что тест даст на текущих данных по правилу 4.1** (сильный тип → области с этим `main_type`):

| Пользователь | Проценты | Медиана | Сильные | Чипы по тесту |
|---|---|---|---|---|
| `preview@vuzorenie.local` | Творец 88, четыре по 62, Исследователь 50 | 62 | Творец | дизайн, медиа, филология (как в примере плана) |
| `575Thomas575@gmail.com` | Практик 100, Творец 88, Организатор 75, Предприниматель 75, Социальный 50, Исследователь 50 | 75 | только Практик (Творец 88 < 90) | IT, машиностроение, архитектура; Творец даёт только плавную добавку 0.5 × 0.52 |

## 4. Риски и расхождения с планом

**Решения Глеба (02.10.2026), подробно — в разделе 17 плана:**
- Р1 — вариант (б): в подборе чипы остаются фильтром, на остальных страницах «поднимают, но не прячут».
- Р2 — `only_areas` в `UserPrefs` не делаем.
- Р3 — `main_type`; «Результат теста» берёт области той же функцией, что `apply_quiz`.
- Р5, Р6, Р7 — согласен с допущениями.
- Порог сильного типа — 15.
- Р10 — Данилу Глеб пишет сам.

**Р1. Сегодняшний `main` противоречит главному правилу плана.** Коммиты b93c4f3 и cbb364c («интересы — простой фильтр», скрытое `only_areas=on`) сделали чипы **жёстким фильтром**: отмеченные области сужают список, остальное пропадает. План говорит «поднимают наверх, но ничего не прячут» и проверяет это тестом 13 и ручным шагом 12.2.3 («дизайн внизу, но виден»). Обе вещи одновременно сделать нельзя. **Нужно решение.**

**Р2. `only_areas` в `UserPrefs`.** Сейчас галочки нет, поле всегда `on` (скрытый input). Если чипы останутся фильтром — хранить `only_areas` бессмысленно. Если снова станут «поднимают» — значение всегда `off`. Зависит от Р1.

**Р3. Какие области относятся к типу.** В примере плана (Творец → дизайн, медиа, филология) взята связь `main_type`. Лента и «Результат теста» сейчас используют `interest_types`: по ней Творцу добавится ещё архитектура, Исследователю — 8 областей вместо 4 (IT, математика, физика, химия, биология, медицина, машиностроение, история). Странный случай: по `main_type` IT принадлежит Практику, а по `interest_types` — Исследователю и Организатору. Предлагаю `main_type`, как в примере плана: одна область — один тип, и он же цвет. **Нужно подтверждение.**

**Р4. Циклический импорт.** `rank_items` должен сортировать внутри `podbor.services.podbor()`, а `recs.scoring` сам импортирует `podbor.services` ради `evaluate`. Предлагаю: `podbor()` принимает готовый `profile` и импортирует `recs.scoring` внутри функции. Другой вариант — сортировать во view. Выберу на этапе 4, если не возражаешь.

**Р5. Витрина и первый вуз.** *[Закрыто редизайном 16.10: витрины нет.]* В шаблонах ленты и главной выделенная карточка — это `universities.0` + `featured.program`. Если `featured` — лучшая программа **по всей базе**, её вуз может оказаться не первым по `rank_universities`. Тогда карточка покажет вуз А с программой вуза Б. Предлагаю [допущение]: вуз витрины ставится первым, остальные идут по счёту без него. Для главной план так и говорит («без вуза из витрины»), для ленты делаю так же. Шаблоны не меняются.

**Р6. `personalized` в ленте отвечает за две вещи:** подпись (пункт 2 раздела 9) и карточку «Ваш результат» с полосами теста. Если человек отметил интересы, но тест не проходил, подпись должна быть новой, а полос нет. Значит, в `feed.html` условие подписи должно стать другой переменной (например `has_signals`), а `personalized` остаётся «тест пройден». Это та же строка, что пункт 2 раздела 9, — других мест не трогаю. То же касается подписи «Лучшая подходящая программа» у витрины: её условие тоже `personalized`.

**Р7. Страница вуза: карточка «Проходной» в шапке** *[Закрыто редизайном 15.10: плиток шапки нет.]* (`featured`, через `featured_program`) — в плане её нет. Это тоже старая логика по тесту. Предлагаю [допущение]: лучшая по `score` программа этого вуза среди программ с проходными. Иначе — `None`, и блок скрывается, как сейчас при пустом графике.

**Р8. Блок «Перспективное направление» в шаблоне показывает список программ** (`promising_programs`), а в плане 6.3 — одна программа. Оставляю те же переменные (`promising`, `promising_programs` — список из одной программы, `promising_type_code`), чтобы не трогать вёрстку сверх пункта 4. Сейчас блок завязан на `result` (тест пройден); пустой режим по плану — «нет сигналов».

**Р9. Данных мало.** Проходные есть у 26 программ из 212, предметы — у 23. Почти всё попадёт в «Нет данных» (× 0.5). Витрины будут выбирать из 26 программ — это ожидаемо (план, раздел 13).

**Р10. Код Данила.** По договорённости модели, view, urls, forms, settings и services — его зона. Этапы 2–7 правят:
- `apps/podbor/services.py`, `views.py`, `forms.py`;
- `apps/quiz/services.py` (удаление `personalize_feed`, `promising_direction`, `featured_program`), `views.py`;
- `apps/catalog/views.py`, `apps/accounts/views.py`;
- `config/settings.py`, `config/urls.py`.

Его надо предупредить до этапа 2. Шаблоны этапа 2: `apps/podbor/templates/podbor/podbor.html` (форма) — твоя зона.

**Р11. `quiz_scores` пишется в сессию и у вошедшего.** Сейчас вреда нет: `get_scores` у вошедшего берёт базу, при выходе сессия очищается. Для `merge_session_into_user` это значит, что тест в сессии — всегда тест этого гостя. Учту.

**Р12. Ссылка без `areas`.** По плану 3.4 `/podbor/?city=Москва` без `areas` берёт **мои** сохранённые интересы, а не интересы того, кто прислал ссылку. Это ожидаемо, просто запишу в `Подбор-контекст.md`.

**Р13. Незакоммиченный `templates/404.html`** на `main` — твоя правка. Ветка `feature/recs` её не трогает и не коммитит.
