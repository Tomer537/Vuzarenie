"""Всё, что можно достать о вузе без ИИ, — в одну папку. Ничего не пишет в базу.

    python manage.py vuz_scan bmstu.ru                   # сам обойдёт сайт и найдёт нужные страницы
    python manage.py vuz_scan bmstu.ru --limit 600       # обойти больше страниц (по умолчанию 300)
    python manage.py vuz_scan bmstu.ru --page https://bmstu.ru/bachelor/previous_points --doc https://…/pravila.pdf
    python manage.py vuz_scan bmstu.ru --file образование.html --file баллы.html --file правила.pdf   # без интернета

Как ищет страницы (apps/sources/crawler.py): начинает с главной, /sveden/education/ и sitemap.xml,
дальше идёт по ссылкам — сначала туда, где в адресе или тексте ссылки «приём», «проходные баллы»,
«программы», «кафедра», «партнёры»; новости, события, фото пропускает. Поддомены (priem.bmstu.ru) — тоже.
300 страниц с паузой 2 секунды — около 10–15 минут.

Что кладёт в data/parsed/<домен>/<дата>/:
  programs.csv    программы из /sveden/education/ (раздел есть у всех вузов и размечен одинаково)
  admission.csv   результаты приёма оттуда же: зачислено на бюджет и платное, средний балл
  documents.csv   ссылки на документы раздела (численность, трудоустройство, аккредитация…)
  pages.csv       все обойдённые страницы и что на каждой нашлось — с него удобно начинать
  pageN_tableM.csv  таблицы с кодами направлений (проходные баллы, конкурсы…); tables.csv — их список
  features.csv    гостайна и выезд, ВУЦ и военная кафедра, медосмотр, целевое, двойной диплом,
                  программы с зарубежными вузами — цитата и коды направлений рядом
  partners.csv    упоминания партнёров: базовые кафедры, Яндекс, Т-Банк, Сбер, AI360… — с цитатой
  *.html, *.pdf, sources.json — сами полезные страницы и откуда они: доказательство
"""
import csv
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.sources import crawler, exams, features, pdfresults, render, sveden, tables

DEFAULT_OUT = Path(settings.BASE_DIR) / "data" / "parsed"
FOUND_COLUMNS = ["feature", "codes", "location", "source", "quote"]
PARTNER_COLUMNS = ["feature", "count", "codes", "location", "source", "quote"]
DOC_MAX_SIZE = 30_000_000  # правила приёма бывают больше 5 МБ (у Бауманки — да)


def advice(error):
    """Что делать по тексту ошибки скачивания."""
    text = error.lower()
    if "eof" in text or "unexpected_eof" in text:
        # SSLEOFError: сайт молча обрывает соединение — так часто выглядит временная блокировка
        # после многих запросов подряд (МФТИ после обхода на 300 страниц), сертификат тут ни при чём
        return ("Сайт оборвал соединение. Обычно так он временно блокирует после многих запросов подряд. "
                "Подождите 30–60 минут и запустите медленнее: --delay 5 --limit 150. Не помогает — "
                "попробуйте --as-browser, другую сеть (VPN) или сохраните страницы в браузере и передайте --file")
    if "certificate" in text:
        return ("Python не доверяет сертификату сайта. Часто это сертификат российского удостоверяющего центра "
                "(Минцифры): его нужно добавить в доверенные — см. docs/Сбор-данных.md, раздел про сертификаты. "
                "Или сохраните страницы в браузере и передайте --file")
    if any(word in text for word in ("403", "forbidden", "reset", "remotedisconnected", "aborted", "429")):
        return "Сайт не пускает программу. Сохраните страницы в браузере («Исходный код страницы») и передайте --file"
    if any(word in text for word in ("timed out", "timeout", "name or service", "nodename", "resolve", "connection")):
        return "Сайт не отвечает: проверьте адрес и интернет, попробуйте позже или включите/выключите VPN"
    return "Сохраните страницы в браузере («Исходный код страницы») и передайте --file"


SCORE_PAGE = re.compile(r"проходн\w*\s+балл|pr-b-|prokhodn", re.IGNORECASE)


class Command(BaseCommand):
    help = "Собрать всё о вузе: сам обходит сайт, достаёт программы, результаты приёма, таблицы, особенности, партнёров"

    def add_arguments(self, parser):
        parser.add_argument("site", help="Домен или адрес сайта вуза: bmstu.ru")
        parser.add_argument("--limit", type=int, default=300, help="Сколько страниц обойти (по умолчанию 300)")
        parser.add_argument("--delay", type=float, default=2,
                            help="Пауза между запросами к сайту, секунд (по умолчанию 2; строгим сайтам — 5)")
        parser.add_argument("--no-crawl", action="store_true", help="Не обходить сайт: только /sveden/education/ и --page/--doc")
        # robots.txt по умолчанию не смотрим — решение команды (как и для новостей, 02.10.2026):
        # многие вузы (bmstu.ru) закрывают в нём весь сайт. Вежливость — пауза --delay между запросами
        parser.add_argument("--respect-robots", action="store_true", help="Соблюдать robots.txt сайта")
        parser.add_argument("--ignore-robots", action="store_true", help="Не смотреть robots.txt (так и так по умолчанию)")
        parser.add_argument("--page", action="append", default=[], help="Ещё страница (можно несколько)")
        parser.add_argument("--doc", action="append", default=[], help="Ещё документ: правила приёма и т. п.")
        parser.add_argument("--start", action="append", default=[],
                            help="Начать обход и с этой страницы (например, https://pk.mipt.ru/bachelor/): "
                                 "её и ссылки с неё обойдут первыми")
        parser.add_argument("--file", action="append", default=[],
                            help="Сохранённая страница или документ (тогда сайт не обходится)")
        parser.add_argument("--out", default=str(DEFAULT_OUT), help="Куда сохранить (папка)")
        parser.add_argument("--as-browser", action="store_true", help="Представиться браузером, если сайт не пускает бота")
        parser.add_argument("--no-browser", action="store_true",
                            help="Не открывать во встроенном браузере страницы, которые собирает JavaScript")

    def handle(self, *args, **options):
        site = options["site"] if "://" in options["site"] else f"https://{options['site']}"
        domain = urlsplit(site).netloc.removeprefix("www.")
        if not domain:
            raise CommandError(f"Не понял адрес сайта: {options['site']}")
        self.site = site
        self.out = Path(options["out"]) / domain / date.today().isoformat()
        self.as_browser = options["as_browser"]
        self.browser = None if options["no_browser"] else render.Browser(log=self.stdout.write)
        try:
            self.run(options)
        finally:
            if self.browser is not None:
                self.browser.close()

    def run(self, options):
        site, domain = self.site, urlsplit(self.site).netloc.removeprefix("www.")
        from apps.news import services
        services.DELAY = max(options["delay"], 0.5)  # вежливость: не чаще раза в полсекунды
        errors = []
        self.summary, self.page_rows, self.pages_saved = [], [], 0
        self.robots_blocked = []

        pages, docs = [], []  # {"url", "content", "explicit", "depth", "interest"}
        for path in options["file"]:
            content = Path(path).read_bytes()
            item = {"url": f"file:{Path(path).name}", "content": content, "explicit": True}
            (docs if self.is_document(content, path) else pages).append(item)

        if not options["file"] and not options["no_crawl"]:
            self.stdout.write(f"Обхожу {site}, не больше {options['limit']} страниц…")
            result = crawler.crawl(
                # Ссылки на документы часто без .pdf (/file/123/download) — обход узнаёт их только скачав,
                # поэтому и для страниц разрешаем размер документа
                site, self.fetch_doc, limit=options["limit"], respect_robots=options["respect_robots"],
                log=self.stdout.write, fetch_doc=self.fetch_doc, start=options["start"],
            )
            pages += [{**p, "explicit": False} for p in result["pages"]]
            self.robots_blocked = result["robots_blocked"]
            docs += [{**d, "explicit": False} for d in result["docs"]]
            self.summary.append(f"Обход: страниц {len(result['pages'])}, документов {len(result['docs'])}, "
                                f"пропущено адресов {result['skipped']}, запрещено robots.txt {len(result['robots_blocked'])}, "
                                f"ошибок {len(result['errors'])}")
            if not result["pages"] and result["robots_blocked"]:
                self.summary.append(
                    f"  ↳ robots.txt сайта запрещает роботам заходить на эти страницы "
                    f"(например, {result['robots_blocked'][0]}), поэтому обход их не открывал. Варианты: "
                    f"запустить без --respect-robots, указать нужные страницы "
                    f"самим (--no-crawl --page …) или сохранить их из браузера (--file …)"
                )
            errors = result["errors"]
            for url, error in result["errors"][:5]:
                self.summary.append(f"  ✗ {url}: {error}")
            if not result["pages"] and result["errors"]:
                self.summary.append("  ↳ " + advice(result["errors"][0][1]))
        elif not options["file"]:
            url = urljoin(site + "/", "sveden/education/")
            if (content := self.download(url)) is not None:
                pages.append({"url": url, "content": content, "explicit": True})
        pages += [{"url": u, "content": c, "explicit": True} for u in options["page"] if (c := self.download(u)) is not None]
        docs += [{"url": u, "content": c, "explicit": True} for u in options["doc"] if (c := self.download(u, doc=True)) is not None]

        if not pages and not docs:
            # Ничего не скачали — прошлый удачный результат за сегодня не трогаем
            self.stdout.write(self.style.ERROR("\nНичего не скачано. Прошлые результаты в папке не тронуты."))
            for line in self.summary:
                self.stdout.write(f"  {line}")
            return
        self.out.mkdir(parents=True, exist_ok=True)
        for old in self.out.glob("*.csv"):  # повторный запуск в тот же день — без дублей
            old.unlink()
        if errors:
            self.write_csv("errors.csv", [{"url": u, "error": e} for u, e in errors], ["url", "error"])

        education = self.pick_education(pages)
        if education is not None:
            self.education(education)
        else:
            blocked = [u for u in self.robots_blocked if "sveden" in u]
            if blocked:
                self.summary.append(f"«Образование» не скачано: robots.txt сайта закрывает раздел «Сведения» "
                                    f"({blocked[0]}). Запустите без --respect-robots или сохраните страницу и передайте --file")
            else:
                self.summary.append("«Образование» (раздел «Сведения» → «Образование») не найдено или сайт строит его "
                                    "скриптом — увеличьте --limit или сохраните страницу из браузера и передайте --file")
        for page in pages:
            if page is not education:
                self.page(page)
        self.write_csv("pages.csv", self.page_rows,
                       ["url", "depth", "interest", "tables_with_codes", "features", "partners", "saved_as"])
        self.summary.append(f"Страниц с находками сохранено: {self.pages_saved} из {len(pages)} — смотрите pages.csv")
        for n, doc in enumerate(docs, start=1):
            self.document(n, doc)

        self.stdout.write(self.style.SUCCESS(f"\nГотово: {self.out}"))
        for line in self.summary:
            self.stdout.write(f"  {line}")

    # ---------- скачивание ----------

    def fetch_doc(self, url):
        return self.fetch(url, max_size=DOC_MAX_SIZE)

    def fetch(self, url, max_size=None):
        """Скачать страницу; пустую заготовку, которую дорисовывает JavaScript, — открыть во встроенном браузере."""
        content = self.fetch_plain(url, max_size)
        if self.browser is not None and render.needs_browser(content):
            rendered = self.browser.render(url)
            if rendered is not None:
                self.stdout.write(f"  ↳ страница собирается скриптом — открыта во встроенном браузере")
                return rendered
        return content

    def fetch_plain(self, url, max_size=None):
        """Скачать страницу. Многие сайты вузов (bmstu.ru) обрывают соединение с незнакомым ботом:
        если запрос от бота не прошёл, а от «браузера» прошёл — дальше весь обход идёт как браузер."""
        from apps.news.services import FetchError, fetch  # вежливо: пауза 2 с между запросами к сайту, таймаут
        size = {"max_size": max_size} if max_size else {}
        try:
            return fetch(url, as_browser=self.as_browser, **size)
        except FetchError:
            if self.as_browser:
                raise
            content = fetch(url, as_browser=True, **size)  # не прошло и так — ошибка уйдёт наверх
            self.as_browser = True
            self.stdout.write(self.style.WARNING("Сайт не пускает бота — дальше представляюсь браузером"))
            return content

    def download(self, url, doc=False):
        from apps.news.services import FetchError
        try:
            content = self.fetch_doc(url) if doc else self.fetch(url)
        except FetchError as e:
            self.stdout.write(self.style.ERROR(f"✗ {url}: {e}\n  ↳ {advice(str(e))}"))
            return None
        self.stdout.write(f"✓ {url}")
        return content

    @staticmethod
    def is_document(content, path):
        return content[:5] == b"%PDF-" or path.lower().endswith(".pdf")

    @staticmethod
    def pick_education(pages):
        """Страница с таблицей программ /sveden/: по разметке eduOp, адрес с sveden/education — в приоритете."""
        candidates = [p for p in pages if b"eduOp" in p["content"]]
        candidates.sort(key=lambda p: "sveden/education" not in p["url"])
        return candidates[0] if candidates else None

    # ---------- разбор ----------

    def education(self, page):
        url, content = page["url"], page["content"]
        self.save_raw("education", url, content)
        base = url if url.startswith("http") else self.site + "/sveden/education/"
        programs = sveden.education_programs(content)
        for p in programs:
            p["plan_url"] = urljoin(base, p["plan_url"]) if p["plan_url"] else ""
        admission = sveden.admission_results(content)
        documents = sveden.documents(content, base)
        self.write_csv("programs.csv", programs, ["section", "direction", "direction_name", "code", "name",
                                                  "department", "form", "duration", "plan_url"])
        self.write_csv("admission.csv", admission, ["direction", "direction_name", "level", "form", "federal",
                                                    "regional", "local", "paid", "avg", "avg_budget", "avg_paid"])
        self.write_csv("documents.csv", documents, ["kind", "title", "url"])
        sections = {}
        for p in programs:
            sections[p["section"] or "без раздела"] = sections.get(p["section"] or "без раздела", 0) + 1
        self.summary.append(f"«Образование» ({url}): программ {len(programs)} "
                            f"({', '.join(f'{k} {v}' for k, v in sections.items())}), "
                            f"строк результатов приёма {len(admission)}, документов {len(documents)}")

    def page(self, page):
        url, content = page["url"], page["content"]
        found_tables = tables.find_tables(content)
        useful_tables = [t for t in found_tables if t["codes"]]
        try:
            text_pages = features.document_pages(content, url)
        except ValueError:
            text_pages = []
        # Страница проходных баллов без кодов направлений (МГУ: «Факультет | Направление | Балл») —
        # сохраняем все её таблицы, разберёт import_scan
        score_page = bool(SCORE_PAGE.search(f"{url} " + " ".join(t for _, t in text_pages)[:5000]))
        if not useful_tables and score_page:
            useful_tables = [t for t in found_tables if len(t["rows"]) >= 3]
        found_features = self.mark(features.find(text_pages), url)
        found_partners = self.mark(features.find_partners(text_pages), url)

        saved = ""
        # Страницу про проходные баллы сохраняем всегда, даже без таблиц: баллы бывают картинкой,
        # блоками на странице или ссылкой на файл — по сохранённой странице видно, как дописать разбор
        if page["explicit"] or useful_tables or found_features or found_partners or score_page:
            self.pages_saved += 1
            n = self.pages_saved
            saved = self.save_raw(f"page{n}", url, content)
            # Свою страницу — все таблицы; найденную обходом — только с кодами направлений
            index = []
            for i, table in enumerate(found_tables if page["explicit"] else useful_tables, start=1):
                name = f"page{n}_table{i}.csv"
                with open(self.out / name, "w", encoding="utf-8-sig", newline="") as f:
                    csv.writer(f).writerows(table["rows"])
                index.append({"file": name, "source": url, "title": table["title"], "rows": len(table["rows"]),
                              "rows_with_direction_code": table["codes"]})
            self.append_csv("tables.csv", index, ["file", "source", "title", "rows", "rows_with_direction_code"])
            self.append_csv("features.csv", found_features, FOUND_COLUMNS)
            self.append_csv("partners.csv", found_partners, PARTNER_COLUMNS)

        self.page_rows.append({
            "url": url, "depth": page.get("depth", ""), "interest": page.get("interest", ""),
            "tables_with_codes": len(useful_tables), "features": self.count(found_features),
            "partners": self.count(found_partners), "saved_as": saved,
        })

    def document(self, n, doc):
        url, content = doc["url"], doc["content"]
        self.save_raw(f"doc{n}", url, content)
        try:
            pages = features.document_pages(content, url)
        except ValueError as e:
            self.summary.append(f"Документ {n} ({url}): не прочитан — {e}")
            return
        found_features = self.mark(features.find(pages), url)
        found_partners = self.mark(features.find_partners(pages), url)
        self.append_csv("features.csv", found_features, FOUND_COLUMNS)
        self.append_csv("partners.csv", found_partners, PARTNER_COLUMNS)
        what = []
        results = pdfresults.results_table(pages)
        if results is not None:
            what.append(f"баллы по программам за {results['year'] or '? (нет года)'}: {len(results['rows'])} строк")
        admission = pdfresults.admission_table(pages)
        if admission is not None:
            what.append(f"результаты приёма за {admission['year'] or '? (нет года)'}: {len(admission['rows'])} строк")
        listed = exams.parse_list(pages)
        if listed:
            what.append(f"вступительные испытания: {len(listed)} программ")
        self.summary.append(f"Документ {n} ({url}): страниц {len(pages)}, {'; '.join(what) + '; ' if what else ''}"
                            f"особенностей: {self.count(found_features) or 'нет'}, "
                            f"партнёров: {self.count(found_partners) or 'нет'}")

    @staticmethod
    def mark(found, url):
        return [{**c, "codes": " ".join(c["codes"]), "source": url} for c in found]

    @staticmethod
    def count(found):
        counts = {}
        for c in found:
            counts[c["feature"]] = counts.get(c["feature"], 0) + 1
        return ", ".join(f"{k} {v}" for k, v in counts.items())

    # ---------- файлы ----------

    def save_raw(self, name, url, content):
        filename = f"{name}{'.pdf' if content[:5] == b'%PDF-' else '.html'}"
        (self.out / filename).write_bytes(content)
        sources = self.out / "sources.json"
        data = json.loads(sources.read_text(encoding="utf-8")) if sources.exists() else {}
        data[filename] = url
        sources.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return filename

    def write_csv(self, name, rows, columns):
        # utf-8-sig — чтобы Excel открыл кириллицу без вопросов
        with open(self.out / name, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def append_csv(self, name, rows, columns):
        if not rows:
            return
        path = self.out / name
        exists = path.exists()
        with open(path, "a", encoding="utf-8" if exists else "utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            if not exists:
                writer.writeheader()
            writer.writerows(rows)
