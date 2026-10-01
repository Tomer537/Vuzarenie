"""Проверяет фигуры static/figures/<область>/<имя>.svg по правилам раздела 9.1 визуального плана v3.

Запуск вручную, без зависимостей:
    python scripts/check_figures.py              # все области
    python scripts/check_figures.py chemistry it # только эти

Что проверяется автоматически:
  - корень: viewBox="0 0 64 64", атрибуты линии ровно как в шаблоне 9.1, нет width/height;
  - нет id, class, style, <text>, комментариев, заливок, градиентов, transform кроме rotate;
  - не больше 6 элементов (подпути path считаются отдельно: M…M… — два элемента);
    меньше 3 — только предупреждение: эталон «кардиограмма» из 9.1 — одна линия;
  - отступ геометрии от края холста не меньше 4 единиц;
  - набор файлов совпадает с таблицей 9.2.
Глазами (на странице предпросмотра): узнаваемость на 40 px, промежутки между линиями ~6 единиц.
"""
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "static" / "figures"
NS = "{http://www.w3.org/2000/svg}"
MARGIN = 4
CANVAS = 64
MIN_ELEMENTS, MAX_ELEMENTS = 3, 6

ROOT_ATTRS = {
    "viewBox": "0 0 64 64",
    "fill": "none",
    "stroke": "currentColor",
    "stroke-width": "3.25",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
}
SHAPES = {"path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
# width/height запрещены только у корня (это проверяют ROOT_ATTRS); у <rect> это геометрия
FORBIDDEN_ATTRS = {"id", "class", "style"}

# Таблица 9.2: область → имена файлов
AREAS = {
    "it": "code braces terminal monitor database cloud chip graph",
    "math": "pi sum integral infinity square scatter pie triangle",
    "physics": "emc2 atom wave magnet bolt prism pendulum battery",
    "chemistry": "flask benzene tube beaker molecule drop pipette crystal",
    "biology": "leaf dna cell sprout tree microscope fish water",
    "medicine": "ecg cross capsule syringe stethoscope thermometer plaster tooth",
    "engineering": "gear wrench bolt arm robot spring piston caliper",
    "architecture": "house arch bridge crane bricks square-ruler plan helmet",
    "economics": "growth bars percent ruble coins calculator piggy candle",
    "management": "briefcase target stairs summit rocket gears funnel calendar",
    "law": "scales paragraph gavel scroll shield stamp codex key",
    "media": "mic camera newspaper megaphone headphones frame rec antenna",
    "philology": "book quill quotes hard-sign letters bubble dictionary languages",
    "history": "column globe hourglass crown map flag amphora tribune",
    "psychology": "bulb dialog board puzzle head apple maze people",
    "design": "brush palette pencil compass shapes clef masks photo",
}
AREAS = {k: v.split() for k, v in AREAS.items()}


# ---------- геометрия: точки контура для проверки отступа ----------

def _numbers(s):
    return [float(n) for n in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", s)]


def _arc_points(x1, y1, rx, ry, phi, large, sweep, x2, y2, steps=24):
    """Точки дуги SVG (конечные точки → центр, спецификация SVG, приложение F.6)."""
    if rx == 0 or ry == 0:
        return [(x2, y2)]
    phi = math.radians(phi)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p = cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    rx, ry = abs(rx), abs(ry)
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp, cyp = coef * rx * y1p / ry, -coef * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2

    def angle(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    pts = []
    for i in range(1, steps + 1):
        t = t1 + dt * i / steps
        x = cx + rx * math.cos(t) * cos_p - ry * math.sin(t) * sin_p
        y = cy + rx * math.cos(t) * sin_p + ry * math.sin(t) * cos_p
        pts.append((x, y))
    return pts


def _bezier(p0, p1, p2, p3, steps=16):
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        out.append((
            u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1],
        ))
    return out


def path_geometry(d):
    """Возвращает (число подпутей, точки контура)."""
    x = y = sx = sy = 0.0
    last_ctrl = None
    pts, subpaths = [], 0
    for cmd, raw in re.findall(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)", d):
        args = _numbers(raw)
        rel = cmd.islower()
        c = cmd.upper()
        if c == "Z":
            x, y = sx, sy
            last_ctrl = None
            continue
        size = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}[c]
        for k in range(0, len(args), size):
            a = args[k:k + size]
            if len(a) < size:
                break
            ox, oy = (x, y) if rel else (0.0, 0.0)
            if c == "M":
                if k == 0:
                    subpaths += 1
                    x, y = ox + a[0], oy + a[1]
                    sx, sy = x, y
                else:  # продолжение M — это L
                    x, y = ox + a[0], oy + a[1]
                pts.append((x, y))
                last_ctrl = None
            elif c == "L" or c == "T":
                x, y = ox + a[0], oy + a[1]
                pts.append((x, y))
                last_ctrl = None
            elif c == "H":
                x = (x if rel else 0) + a[0]
                pts.append((x, y))
            elif c == "V":
                y = (y if rel else 0) + a[0]
                pts.append((x, y))
            elif c == "C":
                p1 = (ox + a[0], oy + a[1]); p2 = (ox + a[2], oy + a[3]); p3 = (ox + a[4], oy + a[5])
                pts += _bezier((x, y), p1, p2, p3)
                last_ctrl = p2
                x, y = p3
            elif c == "S":
                p1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_ctrl else (x, y)
                p2 = (ox + a[0], oy + a[1]); p3 = (ox + a[2], oy + a[3])
                pts += _bezier((x, y), p1, p2, p3)
                last_ctrl = p2
                x, y = p3
            elif c == "Q":
                q = (ox + a[0], oy + a[1]); p3 = (ox + a[2], oy + a[3])
                p1 = (x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y))
                p2 = (p3[0] + 2 / 3 * (q[0] - p3[0]), p3[1] + 2 / 3 * (q[1] - p3[1]))
                pts += _bezier((x, y), p1, p2, p3)
                last_ctrl = None
                x, y = p3
            elif c == "A":
                x2, y2 = ox + a[5], oy + a[6]
                pts += _arc_points(x, y, a[0], a[1], a[2], int(a[3]), int(a[4]), x2, y2)
                x, y = x2, y2
                last_ctrl = None
    return subpaths, pts


def _rotate(pts, transform):
    if not transform:
        return pts
    m = re.fullmatch(r"\s*rotate\(\s*([-\d.]+)(?:[\s,]+([-\d.]+)[\s,]+([-\d.]+))?\s*\)\s*", transform)
    if not m:
        raise ValueError(f"transform «{transform}»: разрешён только rotate(угол [cx cy])")
    a = math.radians(float(m.group(1)))
    cx, cy = float(m.group(2) or 0), float(m.group(3) or 0)
    return [
        (cx + (px - cx) * math.cos(a) - (py - cy) * math.sin(a),
         cy + (px - cx) * math.sin(a) + (py - cy) * math.cos(a))
        for px, py in pts
    ]


def shape_geometry(el):
    """(число элементов, точки) для одной фигуры SVG."""
    tag = el.tag.replace(NS, "")
    f = lambda n: float(el.get(n, 0))
    if tag == "path":
        n, pts = path_geometry(el.get("d", ""))
    elif tag in ("circle", "ellipse"):
        rx = f("r") if tag == "circle" else f("rx")
        ry = f("r") if tag == "circle" else f("ry")
        n = 1
        pts = [(f("cx") + rx * math.cos(t / 36 * 2 * math.pi), f("cy") + ry * math.sin(t / 36 * 2 * math.pi)) for t in range(36)]
    elif tag == "rect":
        n = 1
        pts = [(f("x"), f("y")), (f("x") + f("width"), f("y") + f("height"))]
    elif tag == "line":
        n = 1
        pts = [(f("x1"), f("y1")), (f("x2"), f("y2"))]
    else:  # polyline, polygon
        n = 1
        nums = _numbers(el.get("points", ""))
        pts = list(zip(nums[::2], nums[1::2]))
    return n, _rotate(pts, el.get("transform"))


# ---------- проверка файла ----------

def check_file(path):
    """Возвращает (замечания, предупреждения)."""
    problems, warnings = [], []
    text = path.read_text(encoding="utf-8")
    if "<!--" in text:
        problems.append("есть комментарий")
    if re.search(r"<\?xml|sodipodi|inkscape|<metadata", text):
        problems.append("метаданные редактора")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        return [f"не разбирается как XML: {e}"], []

    for name, value in ROOT_ATTRS.items():
        if root.get(name) != value:
            problems.append(f'корень: {name}="{root.get(name)}", нужно "{value}"')
    extra = set(root.attrib) - set(ROOT_ATTRS)
    if extra:
        problems.append(f"лишние атрибуты корня: {', '.join(sorted(extra))}")

    count, points = 0, []
    for el in root.iter():
        if el is root:
            continue
        tag = el.tag.replace(NS, "")
        if tag not in SHAPES and tag != "g":
            problems.append(f"элемент <{tag}> не разрешён")
            continue
        bad = FORBIDDEN_ATTRS & set(el.attrib)
        if bad:
            problems.append(f"<{tag}>: атрибуты {', '.join(sorted(bad))}")
        if el.get("fill") not in (None, "none"):
            problems.append(f"<{tag}>: заливка {el.get('fill')}")
        for a in ("stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "opacity"):
            if a in el.attrib:
                problems.append(f"<{tag}>: свой {a} (атрибуты линии — только на корне)")
        if tag == "g":
            continue
        try:
            n, pts = shape_geometry(el)
        except ValueError as e:
            problems.append(str(e))
            continue
        count += n
        points += pts

    if count > MAX_ELEMENTS:
        problems.append(f"элементов {count}, нужно не больше {MAX_ELEMENTS}")
    elif count < MIN_ELEMENTS:
        warnings.append(f"элементов {count}: проверить глазами, что фигура не слишком пустая")
    if points:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        lo, hi = min(min(xs), min(ys)), max(max(xs), max(ys))
        if lo < MARGIN - 0.01 or hi > CANVAS - MARGIN + 0.01:
            problems.append(
                f"выходит за поле 4…60: x {min(xs):.1f}…{max(xs):.1f}, y {min(ys):.1f}…{max(ys):.1f}"
            )
    return problems, warnings


def main(codes):
    total = bad = 0
    for code in codes:
        folder = ROOT / code
        expected = AREAS[code]
        have = sorted(p.stem for p in folder.glob("*.svg")) if folder.is_dir() else []
        missing = [n for n in expected if n not in have]
        unknown = [n for n in have if n not in expected]
        print(f"{code}: {len(have)} из {len(expected)}")
        if missing:
            print(f"  нет файлов: {', '.join(missing)}")
        if unknown:
            print(f"  не из таблицы 9.2: {', '.join(unknown)}")
        for name in have:
            total += 1
            problems, warnings = check_file(folder / f"{name}.svg")
            if problems:
                bad += 1
            if problems or warnings:
                print(f"  {name}.svg")
                for p in problems:
                    print(f"    - {p}")
                for w in warnings:
                    print(f"    ? {w}")
    print(f"\nПроверено {total}, с замечаниями {bad}.")
    return 1 if bad else 0


if __name__ == "__main__":
    args = sys.argv[1:] or list(AREAS)
    unknown = [a for a in args if a not in AREAS]
    if unknown:
        sys.exit(f"Нет таких областей: {', '.join(unknown)}")
    sys.exit(main(args))
