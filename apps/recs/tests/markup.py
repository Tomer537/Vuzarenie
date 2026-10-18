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
    """Встроенный блок баллов (components/_exams_inline.html): {"main": [(название, значение)], "extra": [...]} —
    строка с заполненными предметами и достижениями и предметы за «+ предмет»."""
    start = html.index('<form method="post" action="/exams/" class="exams-inline')
    block = html[start:html.index("</form>", start)]
    item = r'<label for="[^"]+">([^<]+)</label> <span class="exams-inline__cell"><input type="number" name="[^"]+"[^>]*? value="([^"]*)"'
    extra_at = block.find('class="exams-inline__line exams-inline__extra"')
    main, extra = (block[:extra_at], block[extra_at:]) if extra_at != -1 else (block, "")
    return {"main": re.findall(item, main), "extra": re.findall(item, extra)}
