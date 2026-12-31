# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from pathlib import Path

from musica.core import downloader, resolver, spotify, tagger
from musica.gateway import workers
from musica.gateway.jobs import JobStore

TR = [{"id": "t1", "title": "A", "artist": "M", "album_artist": "M", "album": "Al", "disc": 1, "track": 1,
       "year": "2003", "duration": 200, "image": "http://i"},
      {"id": "t2", "title": "B", "artist": "M", "album_artist": "M", "album": "Al", "disc": 1, "track": 2,
       "year": "2003", "duration": 200, "image": "http://i"}]


def _manager(tmp_path, monkeypatch, resolve=lambda *a, **k: "http://yt/x"):
    store = JobStore(":memory:")
    monkeypatch.setattr(resolver, "resolve_to_youtube", resolve)

    def fake_download(url, dest, filename=None, progress_cb=None, audio_format="mp3"):
        p = Path(dest) / f"{filename}.{audio_format}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"audio")
        return str(p)
    monkeypatch.setattr(downloader, "download_audio", fake_download)
    written = []
    monkeypatch.setattr(tagger, "write_tags", lambda path, meta, cover=None, cover_mime="image/jpeg": written.append((path, meta)))
    m = workers.DownloadManager(store, tmp_path, audio_format="opus", album_workers=2, track_threads=2,
                                fetch_cover=lambda url: b"img")
    return store, m, written


def test_album_job_descarga_etiqueta_y_salta_existentes(tmp_path, monkeypatch):
    store, m, written = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": TR)
    (tmp_path / "M" / "Al").mkdir(parents=True)
    (tmp_path / "M" / "Al" / "01-01 - A.opus").write_bytes(b"ya")  # de una descarga anterior
    job, _ = store.enqueue("album", "al1", "Al", "M", "u")
    m.run_job(store.next_queued())
    j = store.get(job.id)
    assert j.status == "done" and (j.done, j.errors, j.total) == (2, 0, 2)
    assert (tmp_path / "M" / "Al" / "02 - B.opus").exists()
    assert len(written) == 1 and written[0][1].title == "B" and written[0][1].track_total == 2


def test_track_no_resuelto_es_error_y_no_bloquea(tmp_path, monkeypatch):
    store, m, _ = _manager(tmp_path, monkeypatch, resolve=lambda t, a="", duration=None: None if t == "A" else "u")
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": TR)
    job, _ = store.enqueue("album", "al1", "Al", "M", "u")
    m.run_job(store.next_queued())
    j = store.get(job.id)
    assert j.status == "done" and (j.done, j.errors) == (1, 1)


def test_artist_job_crea_hijos_y_termina_cuando_acaban(tmp_path, monkeypatch):
    store, m, _ = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(spotify, "artist_albums", lambda i, appears_on=False: [{"id": "al1", "name": "Al", "artist": "M"},
                                                            {"id": "al2", "name": "Al2", "artist": "M"}])
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": TR if i == "al1" else [])
    a, _ = store.enqueue("artist", "ar1", "M", "M", "u")
    m.run_job(store.next_queued())
    kids = store.children(a.id)
    assert [k.kind for k in kids] == ["album", "album"] and store.get(a.id).status == "running"
    for _ in kids:
        m.run_job(store.next_queued())
    assert store.get(a.id).status == "done"
    assert store.artist_progress(a.id) == (2, 2, 0)


def test_track_job(tmp_path, monkeypatch):
    store, m, written = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(spotify, "track", lambda i: TR[0])
    job, _ = store.enqueue("track", "t1", "A", "M", "u")
    m.run_job(store.next_queued())
    assert store.get(job.id).status == "done" and (tmp_path / "M" / "Al" / "01 - A.opus").exists()


def test_spotify_caido_marca_failed(tmp_path, monkeypatch):
    store, m, _ = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": (_ for _ in ()).throw(RuntimeError("429")))
    job, _ = store.enqueue("album", "al1", "Al", "M", "u")
    m.run_job(store.next_queued())
    assert store.get(job.id).status == "failed" and "429" in store.get(job.id).error


def test_youtube_job_descarga_a_carpeta_youtube_y_salta_existentes(tmp_path, monkeypatch):
    from musica.core import youtube
    store, m, written = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(youtube, "get_info", lambda url: {"title": "Tema: X" if url.endswith("1") else "Otro",
                                                          "uploader": "Canal", "thumbnail": "http://t"})
    monkeypatch.setattr(youtube, "playlist_urls", lambda url: ["https://youtu.be/v1", "https://youtu.be/v2"])
    (tmp_path / "_YouTube").mkdir()
    (tmp_path / "_YouTube" / "Otro.opus").write_bytes(b"ya")
    job, _ = store.enqueue("youtube", "https://www.youtube.com/playlist?list=PL1", "PL", "Canal", "web")
    m.run_job(store.next_queued())
    j = store.get(job.id)
    assert j.status == "done" and (j.done, j.errors, j.total) == (2, 0, 2)
    assert (tmp_path / "_YouTube" / "Tema- X.opus").exists()
    assert len(written) == 1 and written[0][1].album_artist == "YouTube" and written[0][1].artist == "Canal"
    assert [t["status"] for t in store.tracks(job.id)] == ["done", "skipped"]


def test_youtube_video_suelto_es_una_pista(tmp_path, monkeypatch):
    from musica.core import youtube
    store, m, _ = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(youtube, "get_info", lambda url: {"title": "Solo", "uploader": "", "thumbnail": ""})
    job, _ = store.enqueue("youtube", "https://youtu.be/solo", "Solo", "YouTube", "web")
    m.run_job(store.next_queued())
    assert store.get(job.id).total == 1 and (tmp_path / "_YouTube" / "Solo.opus").exists()


def _albums(*items):
    """Lista de álbumes como la devuelve spotify.artist_albums (con group y total_tracks)."""
    out = []
    for id_, name, artist, total, group in items:
        out.append({"id": id_, "name": name, "artist": artist, "total_tracks": total, "group": group})
    return out


def test_artist_job_incluye_colaboraciones_solo_con_sus_pistas(tmp_path, monkeypatch):
    """Los discos `appears_on` se encolan con `only_artist` y sus pistas se piden filtradas."""
    store, m, _ = _manager(tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(spotify, "artist_albums",
                        lambda i, appears_on=False: _albums(("al1", "Al", "M", 2, "album"),
                                                           ("al9", "Otro", "Tejados", 3, "appears_on"))
                        if appears_on else _albums(("al1", "Al", "M", 2, "album")))
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": calls.append((i, only_artist)) or TR)
    a, _ = store.enqueue("artist", "ar1", "M", "M", "u")
    m.run_job(store.next_queued())
    kids = store.children(a.id)
    assert [(k.spotify_id, k.only_artist) for k in kids] == [("al1", ""), ("al9", "ar1")]
    for _ in kids:
        m.run_job(store.next_queued())
    assert calls == [("al1", ""), ("al9", "ar1")]


def test_artist_job_no_consulta_albumes_ya_completos(tmp_path, monkeypatch):
    """Un álbum cuya carpeta ya tiene tantos ficheros como pistas ni se encola (0 llamadas a Spotify)."""
    store, m, _ = _manager(tmp_path, monkeypatch)
    (tmp_path / "M" / "Al").mkdir(parents=True)
    (tmp_path / "M" / "Al" / "01 - A.opus").write_bytes(b"x")
    (tmp_path / "M" / "Al" / "02 - B.opus").write_bytes(b"x")
    monkeypatch.setattr(spotify, "artist_albums",
                        lambda i, appears_on=False: _albums(("al1", "Al", "M", 2, "album"),
                                                           ("al2", "Al2", "M", 5, "single")))
    a, _ = store.enqueue("artist", "ar1", "M", "M", "u")
    m.run_job(store.next_queued())
    assert [k.spotify_id for k in store.children(a.id)] == ["al2"]


def test_artist_job_sin_nada_que_bajar_termina_done(tmp_path, monkeypatch):
    store, m, _ = _manager(tmp_path, monkeypatch)
    (tmp_path / "M" / "Al").mkdir(parents=True)
    (tmp_path / "M" / "Al" / "01 - A.opus").write_bytes(b"x")
    monkeypatch.setattr(spotify, "artist_albums", lambda i, appears_on=False: _albums(("al1", "Al", "M", 1, "album")))
    a, _ = store.enqueue("artist", "ar1", "M", "M", "u")
    m.run_job(store.next_queued())
    assert store.get(a.id).status == "done" and store.children(a.id) == []


def test_artist_job_con_demasiados_albumes_falla_sin_encolar(tmp_path, monkeypatch):
    """Por encima de `max_albums` el job se marca failed con un mensaje claro (502 álbumes)."""
    store, m, _ = _manager(tmp_path, monkeypatch)
    m.max_albums = 3
    monkeypatch.setattr(spotify, "artist_albums",
                        lambda i, appears_on=False: _albums(*[(f"al{n}", f"Al{n}", "M", 1, "single") for n in range(5)]))
    a, _ = store.enqueue("artist", "ar1", "M", "M", "u")
    m.run_job(store.next_queued())
    j = store.get(a.id)
    assert j.status == "failed" and "5" in j.error and "3" in j.error and store.children(a.id) == []


def test_artist_job_usa_el_buscador_si_el_listado_esta_limitado(tmp_path, monkeypatch):
    """Con /artists/{id}/albums en 429, la lista de álbumes sale de artist_albums_by_search."""
    store, m, _ = _manager(tmp_path, monkeypatch)
    monkeypatch.setattr(spotify, "artist_albums",
                        lambda i, appears_on=False: (_ for _ in ()).throw(spotify.SpotifyRateLimited("429 albums")))
    monkeypatch.setattr(spotify, "artist_albums_by_search", lambda name: _albums(("al1", "Al", "M", 2, "album")))
    a, _ = store.enqueue("artist", "ar1", "M", "M", "u")
    m.run_job(store.next_queued())
    assert store.get(a.id).status == "running" and [k.spotify_id for k in store.children(a.id)] == ["al1"]


def test_no_baja_una_cancion_que_ya_esta_en_otro_album(tmp_path, monkeypatch):
    """La misma canción en un single y en el álbum: si ya está en cualquier carpeta del
    artista no se vuelve a bajar, y la pista queda `skipped` apuntando al fichero real."""
    store, m, _ = _manager(tmp_path, monkeypatch)
    (tmp_path / "M" / "Grandes Éxitos").mkdir(parents=True)
    ya = tmp_path / "M" / "Grandes Éxitos" / "07 - A (Remastered 2020).opus"
    ya.write_bytes(b"ya")
    resolved = []
    monkeypatch.setattr(resolver, "resolve_to_youtube",
                        lambda t, a="", duration=None: resolved.append(t) or "http://yt/x")
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": TR)
    job, _ = store.enqueue("album", "al1", "Al", "M", "u")
    m.run_job(store.next_queued())
    j = store.get(job.id)
    assert j.status == "done" and (j.done, j.errors) == (2, 0)
    assert resolved == ["B"]  # "A" no se ha resuelto ni descargado
    assert not (tmp_path / "M" / "Al" / "01 - A.opus").exists()
    tracks = {t["title"]: t for t in store.tracks(job.id)}
    assert tracks["A"]["status"] == "skipped" and tracks["A"]["path"] == str(ya)


def test_el_indice_del_artista_se_lee_una_vez_por_job(tmp_path, monkeypatch):
    from musica.core import songkey
    store, m, _ = _manager(tmp_path, monkeypatch)
    reads = []
    real = songkey.artist_index
    monkeypatch.setattr(songkey, "artist_index", lambda d, a: reads.append(a) or real(d, a))
    monkeypatch.setattr(spotify, "album_tracks", lambda i, only_artist="": TR)
    job, _ = store.enqueue("album", "al1", "Al", "M", "u")
    m.run_job(store.next_queued())
    assert reads == ["M"]
