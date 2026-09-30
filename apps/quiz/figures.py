"""Фигуры для фона: static/figures/<код области>/<имя>.svg (визуальный план, раздел 8).

SVG вставляется в разметку целиком (а не через <img>), иначе не работает currentColor.
"""
from pathlib import Path

from django.conf import settings
from django.utils.safestring import mark_safe

FIGURES_DIR = Path(settings.BASE_DIR) / "static" / "figures"


def read_svg(path):
    """Содержимое SVG-файла, готовое для вставки в шаблон."""
    return mark_safe(path.read_text(encoding="utf-8"))


def area_figures(code):
    """Все фигуры одной области: [{"name", "path", "svg"}, …]."""
    folder = FIGURES_DIR / code
    if not folder.is_dir():
        return []
    return [
        {
            "name": f.stem,
            "path": f"figures/{code}/{f.name}",  # путь для {% static %}
            "svg": read_svg(f),
        }
        for f in sorted(folder.glob("*.svg"))
    ]
