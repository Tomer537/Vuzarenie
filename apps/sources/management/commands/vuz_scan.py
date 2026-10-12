"""Всё, что можно достать о вузе без ИИ, — в одну папку. Ничего не пишет в базу.

    python manage.py vuz_scan bmstu.ru
    python manage.py vuz_scan bmstu.ru --page https://bmstu.ru/bachelor/previous_points \\
                                       --doc https://…/pravila_priema_2026.pdf
    python manage.py vuz_scan bmstu.ru --file образование.html --file баллы.html --file правила.pdf

Что собирает:
  1. /sveden/education/ — раздел, который по закону есть у каждого вуза и размечен одинаково:
       programs.csv   программы: код, профиль, кафедра, форма, срок, учебный план
       admission.csv  результаты приёма: сколько зачислено на бюджет и платное, средний балл
       documents.csv  ссылки на документы раздела (численность, трудоустройство, аккредитация…)
  2. --page — любые страницы (проходные баллы, конкурсы, кафедры): каждая таблица — свой CSV
     page1_table1.csv… В tables.csv видно, в каких таблицах есть коды направлений (такие обычно и нужны).
  3. --doc — документы (правила приёма, PDF или HTML). В них и во всех страницах ищутся
     особенности: features.csv — места про гостайну и выезд, ВУЦ, медосмотр, целевое обучение,
     с цитатой и кодами направлений рядом.
Сохраняет и сами страницы — это доказательство, откуда взялись данные.

Сайт не пускает сервер — сохраните страницы в браузере («Исходный код страницы») и передайте --file:
команда сама поймёт, где «Образование», где документ, а где обычная страница.
"""
import csv
import json
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.sources import features, sveden, tables

DEFAULT_OUT = Path(settings.BASE_DIR) / "data" / "parsed"


class Command(BaseCommand):
    help = "Собрать всё о вузе (программы, результаты приёма, таблицы страниц, особенности из документов) в CSV"

    def add_arguments(self, parser):
        parser.add_argument("site", help="Домен или адрес сайта вуза: bmstu.ru")
        parser.add_argument("--page", action="append", default=[], help="Страница с таблицами (можно несколько)")
        parser.add_argument("--doc", action="append", default=[], help="Документ: правила приёма и т. п. (можно несколько)")
        parser.add_argument("--file", action="append", default=[], help="Сохранённая страница или документ вместо скачивания")
        parser.add_argument("--no-sveden", action="store_true", help="Не скачивать /sveden/education/")
        parser.add_argument("--out", default=str(DEFAULT_OUT), help="Куда сохранить (папка)")
        parser.add_argument("--as-browser", action="store_true", help="Представиться браузером, если сайт не пускает бота")

    def handle(self, *args, **options):
        site = options["site"] if "://" in options["site"] else f"https://{options['site']}"
        domain = urlsplit(site).netloc.removeprefix("www.")
        if not domain:
            raise CommandError(f"Не понял адрес сайта: {options['site']}")
        self.out = Path(options["out"]) / domain / date.today().isoformat()
        self.out.mkdir(parents=True, exist_ok=True)
        self.as_browser = options["as_browser"]
        self.summary = []

        sources = []  # (тип, адрес-источник, байты)
        for path in options["file"]:
            content = Path(path).read_bytes()
            sources.append((self.kind_of(content, path), f"file:{Path(path).name}", content))
        if not options["no_sveden"] and not any(kind == "education" for kind, _, _ in sources):
            url = urljoin(site + "/", "sveden/education/")
            content = self.download(url)
            if content is not None:
                sources.append(("education", url, content))
        sources += [("page", url, c) for url in options["page"] if (c := self.download(url)) is not None]
        sources += [("doc", url, c) for url in options["doc"] if (c := self.download(url)) is not None]

        pages = docs = 0
        for kind, url, content in sources:
            if kind == "education":
                self.education(url, content, site)
            elif kind == "doc":
                docs += 1
                self.document(docs, url, content)
            else:
                pages += 1
                self.page(pages, url, content)

        self.stdout.write(self.style.SUCCESS(f"\nГотово: {self.out}"))
        for line in self.summary:
            self.stdout.write(f"  {line}")

    # ---------- источники ----------

    def kind_of(self, content, path):
        if content[:5] == b"%PDF-" or path.lower().endswith(".pdf"):
            return "doc"
        return "education" if b"eduOp" in content else "page"

    def download(self, url):
        from apps.news.services import FetchError, fetch
        try:
            content = fetch(url, as_browser=self.as_browser)
        except FetchError as e:
            self.stdout.write(self.style.ERROR(f"✗ {url}: {e} — сохраните в браузере и передайте --file"))
            return None
        self.stdout.write(f"✓ {url}")
        return content

    # ---------- разбор ----------

    def education(self, url, content, site):
        self.save_raw("education", url, content)
        base = url if url.startswith("http") else site + "/sveden/education/"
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
        if not programs:
            self.summary.append("  ↳ программ нет: возможно, сайт строит страницу скриптом — сохраните её из браузера")

    def page(self, n, url, content):
        self.save_raw(f"page{n}", url, content)
        found = tables.find_tables(content)
        index = []
        for i, table in enumerate(found, start=1):
            name = f"page{n}_table{i}.csv"
            with open(self.out / name, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows(table["rows"])
            index.append({"file": name, "source": url, "title": table["title"], "rows": len(table["rows"]),
                          "rows_with_direction_code": table["codes"]})
        self.append_csv("tables.csv", index, ["file", "source", "title", "rows", "rows_with_direction_code"])
        useful = [t for t in index if t["rows_with_direction_code"]]
        found_features = self.find_features(url, features.document_pages(content, url))
        self.summary.append(f"Страница {n} ({url}): таблиц {len(found)}, с кодами направлений {len(useful)}"
                            + (f" — {', '.join(t['file'] for t in useful)}" if useful else "")
                            + (f"; особенностей {found_features}" if found_features else ""))

    def document(self, n, url, content):
        self.save_raw(f"doc{n}", url, content)
        try:
            pages = features.document_pages(content, url)
        except ValueError as e:
            self.summary.append(f"Документ {n} ({url}): не прочитан — {e}")
            return
        self.summary.append(f"Документ {n} ({url}): страниц {len(pages)}, находок {self.find_features(url, pages)}")

    def find_features(self, url, pages):
        """Гостайна и выезд, ВУЦ, медосмотр, целевое → features.csv. → описание находок для итога."""
        found = [{**c, "codes": " ".join(c["codes"]), "source": url} for c in features.find(pages)]
        if not found:
            return ""
        self.append_csv("features.csv", found, ["feature", "codes", "location", "source", "quote"])
        counts = {}
        for c in found:
            counts[c["feature"]] = counts.get(c["feature"], 0) + 1
        return f"{len(found)} ({', '.join(f'{k} {v}' for k, v in counts.items())})"

    # ---------- файлы ----------

    def save_raw(self, name, url, content):
        extension = ".pdf" if content[:5] == b"%PDF-" else ".html"
        (self.out / f"{name}{extension}").write_bytes(content)
        sources = self.out / "sources.json"
        data = json.loads(sources.read_text(encoding="utf-8")) if sources.exists() else {}
        data[f"{name}{extension}"] = url
        sources.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def write_csv(self, name, rows, columns):
        # utf-8-sig — чтобы Excel открыл кириллицу без вопросов
        with open(self.out / name, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def append_csv(self, name, rows, columns):
        path = self.out / name
        exists = path.exists()
        with open(path, "a", encoding="utf-8-sig" if not exists else "utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            if not exists:
                writer.writeheader()
            writer.writerows(rows)
