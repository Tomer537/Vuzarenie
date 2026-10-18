"""Проходные баллы, которые сайт держит в JSON страницы (ИТМО: abit.itmo.ru/bachelor, Next.js).

В __NEXT_DATA__ лежит список записей вида
    {"title": "01.03.02 «Прикладная математика и информатика»" или "Физика", "direction_codes": ["03.03.02"],
     "year": 2025, "study_form": "internal", "degree": "bachelor", "pass_score": 282, "average_score": 95.9,
     "disciplines": [{"priority": 1, "min_score": 0, "type": "common", "discipline": {"title": "Математика"}}, …]}
Ищем любой список словарей с ключами pass_score и year — не завязываемся на путь внутри JSON.
На выходе — то же, что groups.parse: таблицы по годам со строками конкурсов (конкурс у ИТМО — направление).

Здесь нет Django.
"""
import json
import re

from bs4 import BeautifulSoup

from .exams import SUBJECT
from .scoretables import DIRECTION

FORMS = {"internal": "очная", "part_time": "очно-заочная", "mixed": "очно-заочная", "external": "заочная"}


def records(html):
    """HTML страницы → записи с проходными баллами из JSON (или [])."""
    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")
    if script is None or not script.string:
        return []
    try:
        data = json.loads(script.string)
    except ValueError:
        return []
    found = []
    _walk(data, found)
    return found


def _walk(obj, found):
    if isinstance(obj, list):
        if obj and all(isinstance(o, dict) and "pass_score" in o and "year" in o for o in obj):
            found.extend(obj)
            return
        for value in obj:
            _walk(value, found)
    elif isinstance(obj, dict):
        for value in obj.values():
            _walk(value, found)


def tables(html):
    """→ [{"year", "rows": [строки как у groups.parse], "problems": []}] — по таблице на год."""
    by_year = {}
    for r in records(html):
        if r.get("degree") not in (None, "bachelor", "specialist") or not r.get("year"):
            continue
        codes = r.get("direction_codes") or DIRECTION.findall(r.get("title") or "")
        name = re.sub(r"^\s*\d{2}\.\d{2}\.\d{2}\s*", "", r.get("title") or "").strip(" «»\"")
        values = {}
        if isinstance(r.get("pass_score"), int) and 0 < r["pass_score"] <= 500:
            values[("score", "budget")] = r["pass_score"]
        # Общий конкурс на два направления («Фотоника и оптоинформатика и Лазерная техника…»: 12.03.03 и
        # 12.03.05) — конкурс в базе у каждого направления, балл у них один
        for code in codes:
            by_year.setdefault(int(r["year"]), []).append({
                "direction": code, "faculty": "", "faculty_name": "", "group": name, "program": "",
                "exams": "", "min_score": None, "subjects": _subjects(r.get("disciplines") or []),
                "form": FORMS.get(r.get("study_form"), "очная"), "values": values,
            })
    return [{"year": year, "rows": rows, "problems": []} for year, rows in sorted(by_year.items())]


def _subjects(disciplines):
    """Общие испытания (type common): одинаковый приоритет у нескольких предметов — один на выбор."""
    common = [d for d in disciplines if d.get("type") in (None, "common")]
    taken = []
    for d in common:
        match = SUBJECT.fullmatch(((d.get("discipline") or {}).get("title") or "").strip())
        if match:
            score = d.get("min_score") or None
            taken.append((match.lastgroup, score, d.get("priority")))
    counts = {}
    for _, _, priority in taken:
        counts[priority] = counts.get(priority, 0) + 1
    groups, result, seen = {}, [], set()
    for code, score, priority in taken:
        if code in seen:
            continue
        seen.add(code)
        group = groups.setdefault(priority, len(groups) + 1) if counts[priority] > 1 else None
        result.append((code, score, group))
    return result
