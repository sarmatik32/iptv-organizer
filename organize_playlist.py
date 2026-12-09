#!/usr/bin/env python3
"""Build a genre-sorted M3U playlist from the configured IPTV source."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import urllib.request
from collections import Counter
from pathlib import Path

SOURCE_URL = os.getenv("SOURCE_URL", "https://raw.githubusercontent.com/slava-67/TV/IPTV/avto-full.m3u")
OUTPUT_FILE = Path(os.getenv("OUTPUT_FILE", "dist/iptv-sorted.m3u"))
TIMEOUT = int(os.getenv("DOWNLOAD_TIMEOUT", "120"))
MAX_BYTES = 150 * 1024 * 1024

MOVIE_GROUP = re.compile(r"(фильм|фільм|кино\s*зал|kino\s*zal|кинозал|4k\s*kino)", re.I)
def contains(value: str, words: tuple[str, ...]) -> bool:
    return any(word in value for word in words)

def parse_entries(text: str) -> tuple[str, list[tuple[str, str]]]:
    lines = text.lstrip("\ufeff").splitlines()
    header = lines[0].strip() if lines and lines[0].startswith("#EXTM3U") else "#EXTM3U"
    entries: list[tuple[str, str]] = []
    pending: list[str] = []
    for raw in lines[1:] if lines and lines[0].startswith("#EXTM3U") else lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            pending = [line]
        elif line.startswith("#"):
            if pending:
                pending.append(line)
        elif pending:
            entries.append(("\n".join(pending), line))
            pending = []
    return header, entries

def metadata(extinf: str) -> tuple[str, str]:
    match = re.search(r'group-title="([^"]*)"', extinf, re.I)
    group = re.sub(r"\s+", " ", match.group(1).strip()) if match else ""
    name = extinf.split(",", 1)[1].strip() if "," in extinf else "Без назви"
    return group, name

def classify(group: str, name: str, url: str) -> str:
    """Map every source group to one short, stable category."""
    value = f"{group} {name}".casefold()

    # Adult content must be detected before all other categories.
    if contains(value, ("18+", "xxx", "для дорос", "для взрос", "adult")):
        return "18+"

    if re.match(r"^\s*(?:MM|CineMan)\b", name, re.I):
        return "MM" if re.match(r"^\s*MM\b", name, re.I) else "CineMan"

    if contains(value, ("аніме", "аниме", "anime", "manga")):
        return "Діти"
    if contains(value, ("мультф", "мультик", "cartoon", "animation", "анімац", "анимац",
                        "дитяч", "детск", "kids", "children", "baby", "junior")):
        return "Діти"

    is_movie = (
        bool(MOVIE_GROUP.search(group))
        or bool(re.search(r"/(films?|movies?|vod)/|/content/stream/(new|films)/", url, re.I))
        or contains(value, ("кіно", "кино", "movie", "film", "cinema", "кінозал", "кинозал"))
    )
    if is_movie:
        return "Кіно"

    if contains(value, ("серіал", "сериал", "series", "serial", "episode")):
        return "Серіали"
    if contains(value, ("радіо", "радио", "radio")):
        return "Радіо"
    if contains(value, ("спорт", "sport", "football", "футбол", "boxing", "бокс",
                        "hockey", "хокей", "tennis", "теніс")):
        return "Спорт"
    if contains(value, ("новин", "новост", "news", "інформац", "информац")):
        return "Новини"
    if contains(value, ("музик", "музык", "music", "mtv", "concert", "концерт")):
        return "Музика"
    if contains(value, ("пізнав", "познав", "наук", "science", "discovery", "history",
                        "істор", "истор", "nature", "природ", "animal", "тварин",
                        "документ", "relax", "релакс", "travel", "подорож")):
        return "Пізнавальні"
    if contains(value, ("кухня", "кулинар", "culinary", "food", "їжа", "розваж",
                        "развлек", "entertainment", "show", "шоу", "реаліті",
                        "реалити", "reality", "гумор", "юмор")):
        return "Розваги"

    # Country, regional, temporary and unrecognized source groups are kept together.
    # This prevents source-specific labels from creating dozens of one-channel groups.
    return "ТБ"

def rewrite_extinf(extinf: str, category: str) -> str:
    if re.search(r'group-title="[^"]*"', extinf, re.I):
        return re.sub(r'group-title="[^"]*"', lambda _: f'group-title="{category}"', extinf, count=1, flags=re.I)
    comma = extinf.find(",")
    return extinf if comma < 0 else extinf[:comma] + f' group-title="{category}"' + extinf[comma:]

def quality_for(extinf: str, group: str, name: str, url: str) -> str:
    """Use explicit source markers; unknown quality is conservatively labeled SD."""
    value = f"{extinf} {group} {name} {url}".casefold()
    hd_patterns = (
        r"\b(?:4k|8k|uhd|ultra[ ._-]?hd|fhd|full[ ._-]?hd)\b",
        r"\b(?:2160|1440|1080|720)[pi]?\b",
        r"(?:^|[\s._/?=&-])hd(?:$|[\s._/?&#=-])",
        r"high[ ._-]?definition",
    )
    return "HD" if any(re.search(pattern, value, re.I) for pattern in hd_patterns) else "SD"


def organize(source: str) -> tuple[str, Counter[str]]:
    header, entries = parse_entries(source)
    if not entries:
        raise ValueError("У вихідному M3U не знайдено жодного запису")

    grouped: dict[str, list[tuple[str, str, str]]] = {}
    for extinf, url in entries:
        group, name = metadata(extinf)
        category = classify(group, name, url)
        quality = quality_for(extinf, group, name, url)
        group_title = f"{quality} | {category}"
        rewritten = rewrite_extinf(extinf, group_title)
        grouped.setdefault(group_title, []).append((name.casefold(), rewritten, url))

    output = [header]
    counts: Counter[str] = Counter()
    quality_order = {"HD": 0, "SD": 1}
    category_order = {
        "ТБ": 0,
        "Кіно": 1,
        "MM": 2,
        "CineMan": 3,
        "Серіали": 4,
        "Спорт": 5,
        "Новини": 6,
        "Музика": 7,
        "Діти": 8,
        "Пізнавальні": 9,
        "Розваги": 10,
        "Радіо": 11,
        "18+": 12,
    }

    def sort_category(category: str) -> tuple[int, int, str]:
        quality, label = category.split(" | ", 1)
        return (
            quality_order.get(quality, 2),
            category_order.get(label, 99),
            label.casefold(),
        )

    for category in sorted(grouped, key=sort_category):
        output.append(f"\n# ===== {category} ({len(grouped[category])}) =====")
        for _, extinf, url in sorted(grouped[category], key=lambda item: item[0]):
            output.extend((extinf, url))
            counts[category] += 1

    return "\n".join(output) + "\n", counts

def download() -> str:
    request = urllib.request.Request(SOURCE_URL, headers={
        "User-Agent": "Mozilla/5.0 (compatible; IPTV-Organizer/3.1)",
        "Accept": "application/vnd.apple.mpegurl, audio/x-mpegurl, text/plain, */*",
    })
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Вихідний плейлист перевищує 150 МБ")
    decoded = raw.decode("utf-8-sig", errors="replace")
    if not decoded.lstrip().startswith("#EXTM3U"):
        raise ValueError("Джерело не повернуло коректний M3U-файл")
    return decoded

def main() -> int:
    temp_name: str | None = None
    try:
        result, counts = organize(download())
        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=OUTPUT_FILE.parent, delete=False) as temp:
            temp.write(result)
            temp_name = temp.name
        os.replace(temp_name, OUTPUT_FILE)
        print(f"Готово: {OUTPUT_FILE}; позицій: {sum(counts.values())}; категорій: {len(counts)}")
        for category, count in sorted(counts.items(), key=lambda item: item[0].casefold()):
            print(f"{category}: {count}")
        return 0
    except Exception as exc:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
        print(f"Помилка: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
