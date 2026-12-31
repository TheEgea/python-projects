# Musica

Local web app to search for music, queue it and download it as MP3. It searches YouTube (or
Spotify, for metadata only), shows download progress live, and lists your local library with
likely duplicates. Built with a FastAPI backend and a plain JavaScript frontend with no build
step. The user interface and code comments are in Spanish.

> **Legal note.** Downloading must respect the terms of each service (YouTube, Spotify and
> others) and copyright law. Those terms may forbid downloading even when you own a copy.
> Only download content you have the right to download. You are responsible for how you use it.

## Run

Requirements: Python 3.10+ and [ffmpeg](https://ffmpeg.org/) on the `PATH`.

From the repository root:

```bash
cd Musica
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python run.py                    # opens http://127.0.0.1:8000
```

Other options: `./musica.sh` (Linux/macOS) or `Musica.bat` (Windows) create the environment and
start the app; `pip install -e .` adds a `musica` command; `python build_exe.py` builds a
standalone executable with PyInstaller (install it first; ffmpeg is still needed).
This release was checked on Linux only.

### Configuration

Set environment variables or put them in a `.env` file in `Musica/`.

| Variable | Description |
|---|---|
| `SPOTIPY_CLIENT_ID` / `SPOTIPY_CLIENT_SECRET` | Your own [Spotify Developer](https://developer.spotify.com/dashboard) credentials. Optional; without them only YouTube search works. |
| `MUSICA_DOWNLOAD_DIR` | Download folder (default `~/Music/Musica`). |

Spotify is used to read metadata only. Audio always comes from YouTube.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/config` | Whether Spotify is configured, and the download folder. |
| `POST` | `/api/search` | Search (`{query, source: "youtube"\|"spotify"}`). |
| `POST` | `/api/download` | Queue downloads; returns `job_id`. |
| `GET` | `/api/progress/{job_id}` | Live progress (server-sent events). |
| `GET` | `/api/library` | MP3 files and duplicate groups. |
| `POST` | `/api/library/dedup` | Move duplicates to `Duplicadas/`. |

Interactive docs at `http://127.0.0.1:8000/docs`.

## Navidrome gateway

An optional Subsonic proxy that sits in front of [Navidrome](https://www.navidrome.org/). When a
search from a Subsonic client finds nothing, it adds "download" entries; playing one downloads
the track, album or artist discography, tags the files and saves them where Navidrome indexes
them. It skips songs you already have. It also serves a download page at `/musica/`.

**Authentication.** Search extras, automatic downloads and `dl:*` entries require valid
Navidrome credentials. The `/musica/` page and its API ask for the same user and password
(HTTP Basic). Any Navidrome user can queue downloads and fetch the downloaded files.

> The gateway listens on all interfaces, serves plain HTTP and does not limit login attempts.
> Use it on a trusted network or VPN, or put it behind an HTTPS reverse proxy.
> `GW_AUTO_SEARCH=0` turns automatic downloading off.

```bash
python -m pip install -r requirements.txt -r requirements-gateway.txt
GW_UPSTREAM=http://navidrome:4533 MUSICA_DOWNLOAD_DIR=/path/to/music \
  GW_DB=./jobs.db GW_LOG_DIR=./logs python -m musica.gateway
# or with Docker:
docker build -t navidrome-gw . && docker run -p 4533:4533 -v /path/to/music:/music -v gwcfg:/config navidrome-gw
```

| Variable | Default | Purpose |
|---|---|---|
| `GW_UPSTREAM` | `http://navidrome:4533` | Navidrome address |
| `GW_LISTEN` | `0.0.0.0:4533` | Listen address |
| `GW_ALBUM_WORKERS` / `GW_TRACK_THREADS` | `4` / `3` | Parallel albums and tracks per album |
| `GW_FORMAT` | `opus` | `opus` or `mp3` |
| `GW_MIN_QUERY` / `GW_FUZZY` | `3` / `85` | Minimum query length and match threshold |
| `GW_AUTO_SEARCH` | `1` | Searching an artist name queues its download |
| `GW_AUTO_FUZZY` / `GW_AUTO_MIN_QUERY` / `GW_AUTO_WINDOW` | `90` / `4` / `86400` | Threshold, minimum length and seconds between automatic downloads of one artist |
| `GW_MAX_ALBUMS` | `150` | Album limit per artist job (0 = no limit) |
| `SPOTIFY_MIN_INTERVAL` | `0.4` | Minimum seconds between Spotify calls |
| `GW_DB` / `GW_LOG_DIR` | `/config/jobs.db` / `/config/logs` | Job queue and logs |

Duplicate report across albums (needs the gateway requirements):
`python -m musica.core.dedup /path/to/music`, with `--apply` to move extra copies to
`_Duplicadas/`. Nothing is deleted.

## Tests

```bash
python -m pip install -r requirements.txt -r requirements-gateway.txt -r requirements-dev.txt
python -m pytest
```

Tests that need `ffmpeg` are skipped if it is not installed.

## License

[GPL-3.0-only](../LICENSE).
