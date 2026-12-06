"""Подготовить сайт: вставить карту в website/index.html и скопировать скриншоты.

Карта строится из тех же контуров и координат городов, что и в приложении.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from math import cos, radians
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db.seed import CITIES  # noqa: E402

SITE = ROOT / "website"
SCALE = 10.0
REFERENCE_LAT = 48.0
LON_MIN, LON_MAX, LAT_MIN, LAT_MAX = 45.5, 90.5, 40.2, 55.8
MARKER = re.compile(r"<!--MAP-->.*?<!--/MAP-->", re.S)
# Маршруты героя: откуда, куда, состояние (как легенда карты в приложении)
ROUTES = [
    ("Алматы", "Астана", "go"), ("Шымкент", "Алматы", "go"), ("Павлодар", "Семей", "go"),
    ("Атырау", "Ақтау", "load"), ("Астана", "Көкшетау", "load"), ("Ақтөбе", "Орал", "late"),
    ("Қарағанды", "Жезқазған", "plan"),
]
LABELS = {"Алматы", "Астана", "Шымкент", "Атырау", "Ақтау", "Павлодар", "Семей", "Орал", "Ақтөбе",
          "Қарағанды", "Көкшетау", "Жезқазған", "Қызылорда", "Өскемен"}
SCREENSHOTS = ["02_dashboard", "03_orders", "07_routes", "10_decision", "11_ai", "12b_ai_validation", "01_login"]


def xy(lon: float, lat: float) -> tuple[float, float]:
    """Та же равнопромежуточная проекция, что в MapWidget."""
    k = cos(radians(REFERENCE_LAT))
    return (lon - LON_MIN) * SCALE * k, (LAT_MAX - lat) * SCALE


def path(points: list[list[float]], close: bool = True) -> str:
    """Координаты [lon, lat] в атрибут d."""
    coords = [xy(lon, lat) for lon, lat in points]
    body = " L".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    return f"M{body}{' Z' if close else ''}"


def build_map() -> str:
    """Собрать SVG карты."""
    data = json.loads((ROOT / "app/ui/assets/kz_outline.json").read_text(encoding="utf-8"))
    width, height = xy(LON_MAX, LAT_MIN)
    cities = {name: xy(lon, lat) for name, lat, lon, _region in CITIES}
    parts = [f'<svg class="map" viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
             'aria-label="Қазақстан картасы, жеткізу маршруттарымен">',
             f'<path class="water" d="{path(data["caspian"])}"/>',
             f'<path class="land" d="{path(data["outline"])}"/>']
    parts += [f'<path class="water" d="{path(points)}"/>' for points in data["lakes"].values()]
    parts += [f'<path class="river" d="{path(points, close=False)}"/>' for points in data["rivers"]]
    for index, (start, end, state) in enumerate(ROUTES):
        (x1, y1), (x2, y2) = cities[start], cities[end]
        mx, my = (x1 + x2) / 2 - (y2 - y1) * 0.08, (y1 + y2) / 2 + (x2 - x1) * 0.08
        parts.append(f'<path class="route {state}" style="--i:{index}" pathLength="1" '
                     f'd="M{x1:.1f},{y1:.1f} Q{mx:.1f},{my:.1f} {x2:.1f},{y2:.1f}"/>')
    for name, (x, y) in cities.items():
        big = name in ("Алматы", "Астана")
        parts.append(f'<circle class="city{" big" if big else ""}" cx="{x:.1f}" cy="{y:.1f}" r="{3.4 if big else 2.4}"/>')
        if name in LABELS:
            parts.append(f'<text class="label{" big" if big else ""}" x="{x + 5:.1f}" y="{y - 4:.1f}">{name}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def main() -> None:
    """Обновить карту в index.html и скопировать изображения."""
    page = SITE / "index.html"
    html = page.read_text(encoding="utf-8")
    html = MARKER.sub(lambda _m: f"<!--MAP-->\n{build_map()}\n<!--/MAP-->", html)
    page.write_text(html, encoding="utf-8")
    images = SITE / "img"
    images.mkdir(exist_ok=True)
    for name in SCREENSHOTS:
        shutil.copy(ROOT / "screenshots" / f"{name}.png", images / f"{name}.png")
    shutil.copy(ROOT / "packaging/zhetkizpro.png", images / "icon.png")
    print("ok")


if __name__ == "__main__":
    main()
