#!/usr/bin/env python3
"""Merge current IPTV sources, keep the freshest duplicate and build a categorized M3U."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

DEFAULT_SOURCES = (
    "https://raw.githubusercontent.com/slava-67/TV/IPTV/avto.m3u",
    "https://raw.githubusercontent.com/slava-67/TV/IPTV/avto-full.m3u",
    "https://raw.githubusercontent.com/slava-67/TV/IPTV/iptv.m3u",
)
OUTPUT_FILE = Path(os.getenv("OUTPUT_FILE", "dist/iptv-sorted.m3u"))
TIMEOUT = int(os.getenv("DOWNLOAD_TIMEOUT", "120"))
MAX_BYTES = 150 * 1024 * 1024
MOVIE_GROUP = re.compile(r"(фильм|фільм|кино\s*зал|kino\s*zal|кинозал|4k\s*kino)", re.I)
QUALITY_SUFFIX = re.compile(r"(?:[\s._-]*(?:4k|8k|uhd|fhd|full\s*hd|hd|sd|hevc|h265|h264))+$", re.I)
UPDATE_MARKER = re.compile(r"(?<!\d)(\d{2})\.(\d{2})\.(\d{4})\|(\d{2})[-:](\d{2})(?!\d)")

def configured_sources() -> list[str]:
    """SOURCE_URLS is a comma/newline-separated list; SOURCE_URL remains a legacy override."""
    raw = os.getenv("SOURCE_URLS")
    if raw is None:
        legacy = os.getenv("SOURCE_URL")
        return [legacy.strip()] if legacy and legacy.strip() else list(DEFAULT_SOURCES)
    sources = [item.strip() for item in re.split(r"[\n,]+", raw) if item.strip()]
    if not sources:
        raise ValueError("SOURCE_URLS задано, але список джерел порожній")
    return list(dict.fromkeys(sources))

def source_timestamp(text: str) -> datetime:
    """Read the provider's update marker, if present."""
    match = UPDATE_MARKER.search(text[:12000])
    if not match:
        return datetime.min
    day, month, year, hour, minute = map(int, match.groups())
    try:
        return datetime(year, month, day, hour, minute)
    except ValueError:
        return datetime.min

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
            if pending:
                pending = []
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

def normalize_name(name: str) -> str:
    value = name.casefold().replace("ё", "е")
    value = QUALITY_SUFFIX.sub("", value)
    return re.sub(r"[^\w]+", "", value, flags=re.UNICODE).strip("_")

def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.casefold(), parts.netloc.casefold(), parts.path.rstrip("/"), "", ""))

def dedupe_key(extinf: str, url: str) -> tuple[str, str]:
    group, name = metadata(extinf)
    quality = quality_for(extinf, group, name, url)
    return normalize_name(name), quality

def contains(value: str, words: tuple[str, ...]) -> bool:
    return any(word in value for word in words)

def classify(group: str, name: str, url: str) -> str:
    value = f"{group} {name}".casefold()
    if contains(value, ("18+", "xxx", "для дорос", "для взрос", "adult")):
        return "18+"
    if re.match(r"^\s*MM\b", name, re.I):
        return "MM"
    if re.match(r"^\s*CineMan\b", name, re.I):
        return "CineMan"
    if re.match(r"^\s*Kernel[\s_-]*TV\b", name, re.I):
        return "KernelTV"
    if contains(value, ("аніме", "аниме", "anime", "manga", "мультф", "мультик",
                        "cartoon", "animation", "анімац", "анимац", "дитяч",
                        "детск", "kids", "children", "baby", "junior")):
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
    return "ТБ"

def rewrite_extinf(extinf: str, category: str) -> str:
    if re.search(r'group-title="[^"]*"', extinf, re.I):
        return re.sub(r'group-title="[^"]*"', lambda _: f'group-title="{category}"',
                      extinf, count=1, flags=re.I)
    comma = extinf.find(",")
    return extinf if comma < 0 else extinf[:comma] + f' group-title="{category}"' + extinf[comma:]

def quality_for(extinf: str, group: str, name: str, url: str) -> str:
    value = f"{extinf} {group} {name} {url}".casefold()
    hd_patterns = (
        r"\b(?:4k|8k|uhd|ultra[ ._-]?hd|fhd|full[ ._-]?hd)\b",
        r"\b(?:2160|1440|1080|720)[pi]?\b",
        r"(?:^|[\s._/?=&-])hd(?:$|[\s._/?&#=-])",
        r"high[ ._-]?definition",
    )
    return "HD" if any(re.search(pattern, value, re.I) for pattern in hd_patterns) else "SD"

def download(url: str) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; IPTV-Organizer/4.0)",
        "Accept": "application/vnd.apple.mpegurl, audio/x-mpegurl, text/plain, */*",
    })
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"Джерело {url} перевищує 150 МБ")
    decoded = raw.decode("utf-8-sig", errors="replace")
    if not decoded.lstrip().startswith("#EXTM3U"):
        raise ValueError(f"Джерело {url} не повернуло коректний M3U")
    return decoded

def load_sources(urls: list[str]) -> list[tuple[str, datetime, list[tuple[str, str]]]]:
    loaded = []
    errors = []
    for priority, url in enumerate(urls):
        try:
            text = download(url)
            _, entries = parse_entries(text)
            if not entries:
                raise ValueError("плейлист не містить записів")
            loaded.append((url, source_timestamp(text), entries, priority))
            print(f"Завантажено: {url} — {len(entries)} записів")
        except (OSError, ValueError, urllib.error.URLError) as exc:
            errors.append(f"{url}: {type(exc).__name__}: {exc}")
            print(f"ПОПЕРЕДЖЕННЯ: {errors[-1]}", file=sys.stderr)
    if not loaded:
        raise RuntimeError("Не вдалося завантажити жодне джерело: " + "; ".join(errors))
    if errors:
        print(f"ПОПЕРЕДЖЕННЯ: недоступні джерела: {len(errors)} з {len(urls)}", file=sys.stderr)
    # Newest provider update wins. For equal timestamps, earlier URL in SOURCE_URLS wins.
    loaded.sort(key=lambda item: (item[1], -item[3]), reverse=True)
    return loaded

def organize(sources: list[tuple[str, datetime, list[tuple[str, str]], int]]) -> tuple[str, Counter[str], dict[str, int]]:
    header = "#EXTM3U"
    grouped: dict[str, list[tuple[str, str, str]]] = {}
    seen_names: set[tuple[str, str]] = set()
    seen_urls: set[str] = set()
    source_stats: dict[str, int] = {}
    duplicates = 0

    for url, _, entries, _ in sources:
        kept = 0
        for extinf, stream_url in entries:
            group, name = metadata(extinf)
            if not name or name == "Без назви":
                continue
            name_key = dedupe_key(extinf, stream_url)
            url_key = normalize_url(stream_url)
            if name_key in seen_names or (url_key and url_key in seen_urls):
                duplicates += 1
                continue
            seen_names.add(name_key)
            if url_key:
                seen_urls.add(url_key)
            category = classify(group, name, stream_url)
            quality = quality_for(extinf, group, name, stream_url)
            group_title = f"{quality} | {category}"
            rewritten = rewrite_extinf(extinf, group_title)
            grouped.setdefault(group_title, []).append((name.casefold(), rewritten, stream_url))
            kept += 1
        source_stats[url] = kept

    if not grouped:
        raise ValueError("Після об'єднання не залишилося жодного каналу")

    output = [header]
    counts: Counter[str] = Counter()
    quality_order = {"HD": 0, "SD": 1}
    category_order = {
        "ТБ": 0, "Кіно": 1, "MM": 2, "CineMan": 3, "KernelTV": 4,
        "Серіали": 5, "Спорт": 6, "Новини": 7, "Музика": 8, "Діти": 9,
        "Пізнавальні": 10, "Розваги": 11, "Радіо": 12, "18+": 13,
    }

    def sort_category(category: str) -> tuple[int, int, str]:
        quality, label = category.split(" | ", 1)
        return quality_order.get(quality, 2), category_order.get(label, 99), label.casefold()

    for category in sorted(grouped, key=sort_category):
        output.append(f"\n# ===== {category} ({len(grouped[category])}) =====")
        for _, extinf, stream_url in sorted(grouped[category], key=lambda item: item[0]):
            output.extend((extinf, stream_url))
            counts[category] += 1

    source_stats["__duplicates_removed__"] = duplicates
    return "\n".join(output) + "\n", counts, source_stats

def main() -> int:
    temp_name: str | None = None
    try:
        urls = configured_sources()
        loaded = load_sources(urls)
        result, counts, stats = organize(loaded)
        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=OUTPUT_FILE.parent, delete=False) as temp:
            temp.write(result)
            temp_name = temp.name
        os.replace(temp_name, OUTPUT_FILE)
        print(f"Готово: {OUTPUT_FILE}; каналів: {sum(counts.values())}; категорій: {len(counts)}")
        print(f"Видалено дублікатів: {stats['__duplicates_removed__']}")
        for url, count in stats.items():
            if url != "__duplicates_removed__":
                print(f"Унікальних записів з {url}: {count}")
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
