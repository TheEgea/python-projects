# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import base64
import warnings

import httpx
import pytest
from starlette.exceptions import StarletteDeprecationWarning

with warnings.catch_warnings():
    warnings.simplefilter("ignore", StarletteDeprecationWarning)
    from fastapi.testclient import TestClient

from musica.core import spotify, youtube
from musica.gateway import app as gw_app
from musica.gateway.catalog import Catalog
from musica.gateway.jobs import JobStore

SEARCH = {"artists": [{"id": "ar1", "name": "Lumbreras", "image": "http://i/ar1"}],
          "albums": [{"id": "al1", "name": "Cartas", "artist": "Lumbreras", "year": "2003", "image": "", "total_tracks": 12}],
          "tracks": [{"id": "tr1", "title": "Paseando", "artist": "Lumbreras", "album": "Cartas", "year": "2003",
                      "duration": 200000, "image": ""}]}


def _basic(user, password):
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: SEARCH)
    monkeypatch.setattr(spotify, "artist", lambda i: {"id": i, "name": "Lumbreras", "image": ""})
    monkeypatch.setattr(spotify, "album", lambda i: {"id": i, "name": "Cartas", "artist": "Lumbreras"})
    monkeypatch.setattr(spotify, "track", lambda i: {"title": "Paseando", "artist": "Lumbreras", "image": ""})
    monkeypatch.setattr(youtube, "get_info", lambda url: {"title": "Vídeo X", "uploader": "Canal", "thumbnail": "", "duration": 100})
    def navidrome(req: httpx.Request) -> httpx.Response:
        if req.url.path != "/rest/ping":
            return httpx.Response(200, content=b"nd")
        q = req.url.params
        ok = q.get("u") == "user1" and q.get("p") == "enc:" + "pw:ñ".encode().hex()
        return httpx.Response(200, json={"subsonic-response": {"status": "ok" if ok else "failed"}})

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(navidrome), base_url="http://up")
    store = JobStore(":memory:")
    app = gw_app.create_app(upstream_client=upstream, store=store, catalog=Catalog(),
                            tone_path=tmp_path / "t.opus", start_workers=False, music_dir=tmp_path / "music")
    c = TestClient(app)
    c.store = store
    c.headers["authorization"] = _basic("user1", "pw:ñ")
    return c


def test_web_estatica_y_api_no_van_a_navidrome(client):
    r = client.get("/musica/")
    assert r.status_code == 200 and b"Musica" in r.content
    assert client.get("/musica/app.js").status_code == 200
    assert client.get("/app/").content == b"nd"  # el resto sigue siendo proxy


def test_search_devuelve_los_tres_tipos(client):
    r = client.get("/musica/api/search", params={"q": "lumbreras"})
    assert r.status_code == 200
    assert r.json()["artists"][0]["id"] == "ar1" and r.json()["tracks"][0]["title"] == "Paseando"
    assert client.get("/musica/api/search", params={"q": "m"}).status_code == 422




def test_download_encola_y_es_idempotente(client):
    r = client.post("/musica/api/download", json={"kind": "album", "id": "al1"})
    assert r.status_code == 200 and r.json()["created"] is True
    job = r.json()["job"]
    assert (job["kind"], job["name"], job["artist"], job["status"], job["requested_by"]) == \
        ("album", "Cartas", "Lumbreras", "queued", "web")
    r2 = client.post("/musica/api/download", json={"kind": "album", "id": "al1"})
    assert r2.json()["created"] is False and r2.json()["job"]["id"] == job["id"]
    assert client.post("/musica/api/download", json={"kind": "playlist", "id": "x"}).status_code == 400


def test_download_youtube_valida_y_encola(client):
    assert client.post("/musica/api/download/youtube", json={"url": "https://example.com/x"}).status_code == 400
    r = client.post("/musica/api/download/youtube", json={"url": "https://youtu.be/abc123"})
    assert r.status_code == 200
    job = r.json()["job"]
    assert (job["kind"], job["name"], job["artist"]) == ("youtube", "Vídeo X", "Canal")
    assert client.store.get(job["id"]).spotify_id == "https://youtu.be/abc123"


def test_jobs_lista_y_detalle_con_progreso_de_artista(client):
    a, _ = client.store.enqueue("artist", "ar1", "Lumbreras", "Lumbreras", "web")
    k, _ = client.store.enqueue("album", "al1", "Cartas", "Lumbreras", "web", parent_id=a.id)
    client.store.add_tracks(k.id, [{"id": "t1", "title": "A", "artist": "M"}, {"id": "t2", "title": "B", "artist": "M"}])
    client.store.update_track(k.id, "t1", "done", path="/m/a.opus")
    client.store.update_track(k.id, "t2", "error", error="no está")
    client.store.set_status(k.id, "done")
    jobs = client.get("/musica/api/jobs").json()["jobs"]
    assert [j["kind"] for j in jobs] == ["artist"]  # los hijos no se listan
    assert (jobs[0]["done"], jobs[0]["total"], jobs[0]["errors"]) == (1, 1, 1)
    d = client.get(f"/musica/api/jobs/{a.id}").json()
    assert d["albums"][0]["id"] == k.id
    d2 = client.get(f"/musica/api/jobs/{k.id}").json()
    assert [(t["status"], t["error"]) for t in d2["tracks"]] == [("done", ""), ("error", "no está")]
    assert client.get("/musica/api/jobs/nope").status_code == 404


YT = [{"id": "vid1", "title": "Paseando (Videoclip)", "url": "https://www.youtube.com/watch?v=vid1",
       "uploader": "Lumbreras", "thumbnail": "http://i/vid1", "duration": 210}]


def test_search_reserva_youtube_si_spotify_falla(client, monkeypatch):
    """Sin Spotify la búsqueda web devuelve canciones de YouTube (source=youtube) en vez de un 502."""
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(RuntimeError("Spotify limitado (429)")))
    monkeypatch.setattr(youtube, "search", lambda q, max_results=10: YT)
    r = client.get("/musica/api/search", params={"q": "lumbreras"})
    assert r.status_code == 200
    d = r.json()
    assert d["source"] == "youtube" and "429" in d["warning"]
    assert d["artists"] == [] and d["albums"] == []
    t = d["tracks"][0]
    assert (t["title"], t["artist"], t["album"], t["url"], t["image"], t["duration"]) == \
           ("Paseando (Videoclip)", "Lumbreras", "YouTube", "https://www.youtube.com/watch?v=vid1", "http://i/vid1", 210)


def test_search_con_spotify_indica_source_spotify(client):
    d = client.get("/musica/api/search", params={"q": "lumbreras"}).json()
    assert d["source"] == "spotify"


def test_search_sin_spotify_ni_youtube_es_502(client, monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(RuntimeError("429")))
    monkeypatch.setattr(youtube, "search", lambda q, max_results=10: (_ for _ in ()).throw(RuntimeError("yt caído")))
    r = client.get("/musica/api/search", params={"q": "lumbreras"})
    assert r.status_code == 502 and "YouTube" in r.json()["detail"]


# --- bajar al PC ------------------------------------------------------------
def _job_con_fichero(client, tmp_path, name="01 - Paseando.opus", status="done"):
    music = tmp_path / "music"
    (music / "Lumbreras" / "Cartas").mkdir(parents=True, exist_ok=True)
    f = music / "Lumbreras" / "Cartas" / name
    f.write_bytes(b"OggS-fake-opus")
    job, _ = client.store.enqueue("album", "al1", "Cartas", "Lumbreras", "web")
    client.store.add_tracks(job.id, [{"id": "tr1", "title": "Paseando", "artist": "Lumbreras", "album_artist": "Lumbreras",
                                      "album": "Cartas", "disc": 1, "track": 1, "year": "2003", "duration": 200, "image": ""},
                                     {"id": "tr2", "title": "Otra", "artist": "Lumbreras", "album_artist": "Lumbreras",
                                      "album": "Cartas", "disc": 1, "track": 2, "year": "2003", "duration": 200, "image": ""}])
    client.store.update_track(job.id, "tr1", status, path=str(f))
    return job, f


def test_detalle_marca_pistas_descargables(client, tmp_path):
    job, _ = _job_con_fichero(client, tmp_path)
    d = client.get(f"/musica/api/jobs/{job.id}").json()
    assert [(t["n"], t["file"]) for t in d["tracks"]] == [(0, True), (1, False)]


def test_bajar_pista_al_pc(client, tmp_path):
    job, f = _job_con_fichero(client, tmp_path)
    r = client.get(f"/musica/api/jobs/{job.id}/tracks/0/file")
    assert r.status_code == 200 and r.content == b"OggS-fake-opus"
    assert r.headers["content-type"].startswith("audio/ogg")
    from urllib.parse import unquote
    assert "Lumbreras - Paseando.opus" in unquote(r.headers["content-disposition"])
    assert client.get(f"/musica/api/jobs/{job.id}/tracks/1/file").status_code == 404  # sin fichero aún
    assert client.get(f"/musica/api/jobs/{job.id}/tracks/9/file").status_code == 404


def test_bajar_pista_saltada_tambien_vale(client, tmp_path):
    job, _ = _job_con_fichero(client, tmp_path, status="skipped")
    assert client.get(f"/musica/api/jobs/{job.id}/tracks/0/file").status_code == 200


def test_no_sirve_rutas_fuera_de_la_musica(client, tmp_path):
    job, _ = _job_con_fichero(client, tmp_path)
    fuera = tmp_path / "secreto.txt"; fuera.write_text("x")
    client.store.update_track(job.id, "tr1", "done", path=str(fuera))
    assert client.get(f"/musica/api/jobs/{job.id}/tracks/0/file").status_code == 404


def test_bajar_pista_como_mp3(client, tmp_path, monkeypatch):
    from musica.gateway import webapi
    job, f = _job_con_fichero(client, tmp_path)
    monkeypatch.setattr(webapi, "convert_mp3", lambda path: b"ID3-fake-mp3")
    r = client.get(f"/musica/api/jobs/{job.id}/tracks/0/file", params={"format": "mp3"})
    assert r.status_code == 200 and r.content == b"ID3-fake-mp3"
    assert r.headers["content-type"] == "audio/mpeg" and "Lumbreras - Paseando.mp3" in r.headers["content-disposition"]


def test_bajar_job_en_zip(client, tmp_path):
    import io, zipfile
    job, _ = _job_con_fichero(client, tmp_path)
    r = client.get(f"/musica/api/jobs/{job.id}/zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "Lumbreras - Cartas.zip" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.namelist() == ["01 - Paseando.opus"] and z.read("01 - Paseando.opus") == b"OggS-fake-opus"


def test_convert_mp3_real(tmp_path):
    """Con ffmpeg real: un opus sintético se convierte a MP3 (cabecera ID3 o frame MPEG)."""
    import shutil, subprocess
    from musica.gateway import webapi
    if not shutil.which("ffmpeg"):
        pytest.skip("sin ffmpeg")
    src = tmp_path / "tono.opus"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
                    "-c:a", "libopus", str(src)], check=True)
    out = webapi.convert_mp3(src)
    assert out[:3] == b"ID3" or out[:2] == b"\xff\xfb" or out[:2] == b"\xff\xf3"


# --- credenciales -------------------------------------------------------------
RUTAS = [("GET", "/musica"), ("GET", "/musica/"), ("GET", "/musica/app.js"), ("GET", "/musica/api/jobs"),
         ("GET", "/musica/api/jobs/x"), ("GET", "/musica/api/jobs/x/zip"), ("GET", "/musica/api/jobs/x/tracks/0/file"),
         ("GET", "/musica/api/search?q=lumbreras"), ("POST", "/musica/api/download"),
         ("POST", "/musica/api/download/youtube")]
MALAS = ["", _basic("user1", "mal"), _basic("", ""), "Basic %%%", "Bearer x"]


@pytest.mark.parametrize("header", MALAS)
@pytest.mark.parametrize("method,path", RUTAS)
def test_musica_exige_credenciales_de_navidrome(client, method, path, header):
    r = client.request(method, path, headers={"authorization": header},
                       json={"kind": "album", "id": "al1", "url": "https://youtu.be/abc"})
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic ")
    assert client.store.recent() == []


def test_musica_no_acepta_post_de_formulario_cruzado(client):
    """El navegador reenvía Basic solo: un POST `text/plain` desde otra web no debe encolar."""
    r = client.post("/musica/api/download", content=b'{"kind":"album","id":"al1"}',
                    headers={"content-type": "text/plain"})
    assert r.status_code == 422 and client.store.recent() == []
