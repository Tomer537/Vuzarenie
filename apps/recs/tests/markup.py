"""Разбор разметки страниц для тестов подсветки: что цветное, что выбрано («Мои области»), что скрыто для чтения с экрана."""
import re

HIDDEN = '<span class="visually-hidden">выбрана вами</span>'
_HID = r"( " + re.escape(HIDDEN) + r")?"


def _rows(pattern, html, flags=0):
    """[(классы цвета без .is-chosen, выбрана ли по классу, выбрана ли для скринридера, название)]."""
    out = []
    for cls, name, hidden in ((m[0], m[1], m[2]) for m in re.findall(pattern, html, flags)):
        out.append((cls.replace(" is-chosen", ""), " is-chosen" in cls, bool(hidden), name.strip()))
    return out


def program_rows(html):
    """Строки вкладки «Программы» (catalog/_program_row.html): цвет, выбрана, скрытый текст, название."""
    return _rows(r'<div class="prog uprog([^"]*)">.*?<span class="pname">([^<]*?)' + _HID + "</span>", html, re.S)


def exams_inline(html):
    """Встроенный блок баллов (components/_exams_inline.html, оба варианта — абзац и сетка):
    {"main": [(название, значение)], "extra": [...], "variant": "para" | "grid"} — пары, видные в строке
    (заполненные предметы, «Достижения» только если > 0), и пары за «ещё предметы» (.is-extra)."""
    start = html.index('<form method="post" action="/exams/" class="exams-inline')
    block = html[start:html.index("</form>", start)]
    variant = re.search(r'class="exams-inline exams-inline--(\w+)', block).group(1)
    main, extra = [], []
    for part in block.split('class="exams-inline__item')[1:]:
        name = re.search(r'<label for="[^"]+">([^<]+)</label>', part).group(1)
        value = re.search(r'<input type="number"[^>]*? value="([^"]*)"', part).group(1)
        (extra if part.startswith(" is-extra") else main).append((name, value))
    return {"main": main, "extra": extra, "variant": variant}
