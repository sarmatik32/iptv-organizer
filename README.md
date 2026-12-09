# IPTV Organizer

Automatically downloads the source M3U and publishes a sorted playlist at `dist/iptv-sorted.m3u`.

## Sorting

The playlist uses a compact, consistent structure: **HD / SD → short content category**.

Categories:
- **ТБ** — general, regional and country-specific TV channels.
- **Кіно** — movies and cinema channels; movie genres are intentionally combined to avoid hundreds of tiny groups.
- **Серіали** — series and episodes.
- **Спорт** — sports channels.
- **Новини** — news and information.
- **Музика** — music and concert channels.
- **Діти** — children's channels, cartoons and anime.
- **Пізнавальні** — science, history, nature, documentary and travel.
- **Розваги** — shows, humor, reality and cooking.
- **Радіо** — radio stations.
- **18+** — adult channels.

Every category is prefixed with **HD** or **SD**. Unknown, regional, temporary and source-specific group names are collected under **ТБ**, so source naming changes do not create dozens of extra categories. Stream type and seekability are not included in group names; they no longer fragment the playlist.

## Permanent M3U URL

`https://raw.githubusercontent.com/sarmatik32/iptv-organizer/main/dist/iptv-sorted.m3u`

## Automatic updates

GitHub Actions runs every six hours (UTC) and can be started manually:

**Actions → Update sorted IPTV playlist → Run workflow**

The workflow validates that the generated file is a valid, non-empty M3U with at least 1,000 entries before publishing.

Required repository setting:

**Settings → Actions → General → Workflow permissions → Read and write permissions**

## Source

`https://raw.githubusercontent.com/slava-67/TV/IPTV/avto-full.m3u`

The branch name is `IPTV`, and the file path is `avto-full.m3u`.

Optional Actions variable: `SOURCE_URL`.

Optional probe settings:
- `PROBE_TIMEOUT` — per-stream probe timeout in seconds (default: `5`).
- `PROBE_WORKERS` — concurrent probes, clamped to 1–16 (default: `8`).
- `PROBE_LIMIT` — maximum number of unique streams actively checked per refresh (default: `300`).

## Local execution

Python 3.10+; no third-party dependencies:

```bash
python organize_playlist.py
```

Output: `dist/iptv-sorted.m3u`.
