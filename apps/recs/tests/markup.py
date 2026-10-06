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


def chips(html):
    """Чипы областей на карточке вуза (первый блок .card__tags): цвет, выбран, скрытый текст, название."""
    block = html[html.index('class="card__tags"'):]
    block = block[:block.index("</div>")]
    return _rows(r'<span class="tag([^"]*)"><span class="dot" aria-hidden="true"></span>([^<]*?)' + _HID + "</span>", block)


def tile_rows(html):
    """Строки плитки «Области» страницы вуза."""
    block = html[html.index("uni-tile uni-areas"):]
    block = block[:block.index("</article>")]
    return _rows(r'<li class="list__row([^"]*)">\s*<span class="dot" aria-hidden="true"></span>\s*'
                 r'<span class="list__name">([^<]*?)' + _HID + "</span>", block), block


def home_rows(html):
    """Строки «Областей в базе» на главной."""
    block = html[html.index("home-areas"):]
    block = block[:block.index("</article>")]
    return _rows(r'<li class="list__row list__row--link([^"]*)">\s*<span class="dot" aria-hidden="true"></span>\s*'
                 r'<a [^>]*class="list__name">([^<]*?)' + _HID + "</a>", block), block


def program_rows(html):
    """Строки вкладки «Программы»: цвет, выбрана, скрытый текст, название."""
    return _rows(r'<li class="program([^"]*)">.*?<span class="program-row__name">([^<]*?)' + _HID + "</span>", html, re.S)
