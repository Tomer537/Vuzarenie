"""Генерирует static/img/grain.png — плитку серого шума 180x180.

Визуальный план v3, раздел 8.1. Запускается вручную, результат коммитится:
    python scripts/make_grain.py
"""
import random
import struct
import zlib
from pathlib import Path

SIZE = 180
random.seed(42)  # одинаковая плитка при каждом запуске

rows = b"".join(
    b"\x00" + bytes(random.randint(0, 255) for _ in range(SIZE))  # 0 = без фильтра, 1 байт на пиксель
    for _ in range(SIZE)
)


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


png = (
    b"\x89PNG\r\n\x1a\n"
    + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 0, 0, 0, 0))  # 8 бит, оттенки серого
    + chunk(b"IDAT", zlib.compress(rows, 9))
    + chunk(b"IEND", b"")
)

out = Path(__file__).resolve().parent.parent / "static" / "img" / "grain.png"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(png)
print(f"Сохранено: {out} ({len(png)} байт)")
