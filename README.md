# IPTV Organizer

Automatically merges the configured M3U sources, removes duplicate channels, keeps the newest available version of each duplicate, and publishes one categorized playlist at `dist/iptv-sorted.m3u`.

## Sources and duplicate handling

The default source list is:

1. `https://raw.githubusercontent.com/slava-67/TV/IPTV/avto.m3u`
2. `https://raw.githubusercontent.com/slava-67/TV/IPTV/avto-full.m3u`
3. `https://raw.githubusercontent.com/slava-67/TV/IPTV/iptv.m3u`

The organizer reads the provider's update marker (`DD.MM.YYYY|HH-MM`) from each playlist. When the same channel appears in several files, the copy from the playlist with the newest marker is retained. If update markers are equal or absent, source order above is the tie-breaker: `avto.m3u` wins, followed by `avto-full.m3u`, then `iptv.m3u`.

Duplicates are detected using a normalized channel name plus HD/SD quality, and also by normalized stream URL (query parameters are ignored for URL comparison). HD and SD versions with the same name remain separate. The original stream URL and M3U metadata of the selected entry are preserved, except for the normalized category.

If one source is temporarily unavailable, the other available sources are still processed and the failed source is reported in the Actions log. The job fails only when none of the sources can be downloaded.

### Optional source configuration

- `SOURCE_URLS`: comma- or newline-separated list of source URLs. When set, it replaces the default list.
- `SOURCE_URL`: legacy single-source override. Used only when `SOURCE_URLS` is not set.
- `OUTPUT_FILE`: output path (default: `dist/iptv-sorted.m3u`).
- `DOWNLOAD_TIMEOUT`: download timeout in seconds (default: `120`).

## Sorting

The playlist uses a compact structure: **HD / SD → short content category**.

Categories:
- **ТБ** — general, regional and country-specific TV channels.
- **Кіно** — movies and cinema channels.
- **MM** — channels whose names start with MM.
- **CineMan** — channels whose names start with CineMan.
- **KernelTV** — Kernel TV, KernelTV, Kernel-TV and Kernel_TV channels.
- **Серіали** — series and episodes.
- **Спорт** — sports channels.
- **Новини** — news and information.
- **Музика** — music and concert channels.
- **Діти** — children's channels, cartoons and anime.
- **Пізнавальні** — science, history, nature, documentary and travel.
- **Розваги** — shows, humor, reality and cooking.
- **Радіо** — radio stations.
- **18+** — adult channels.

Unknown, regional, temporary and source-specific groups are collected under **ТБ**. Source group names do not create additional categories.

## Permanent M3U URL

`https://raw.githubusercontent.com/sarmatik32/iptv-organizer/main/dist/iptv-sorted.m3u`

## Automatic updates

GitHub Actions runs every six hours (UTC) and can also be started manually:

**Actions → Update sorted IPTV playlist → Run workflow**

The workflow validates the generated M3U before publishing it. Required repository setting:

**Settings → Actions → General → Workflow permissions → Read and write permissions**

## Local execution

Python 3.10+; no third-party dependencies:

```bash
python organize_playlist.py
``

Output: `dist/iptv-sorted.m3u`.
