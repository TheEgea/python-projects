# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import gzip
import json
import warnings

import httpx
import pytest
from starlette.exceptions import StarletteDeprecationWarning

with warnings.catch_warnings():
    # starlette 1.6 avisa si el TestClient usa `httpx` en vez de `httpx2`; no es cosa del gateway.
    warnings.simplefilter("ignore", StarletteDeprecationWarning)
    from fastapi.testclient import TestClient

from musica.core import spotify
from musica.gateway import app as gw_app
from musica.gateway.catalog import Catalog
from musica.gateway.jobs import JobStore

EMPTY = {"subsonic-response": {"status": "ok", "version": "1.16.1", "type": "navidrome", "searchResult3": {}}}
FULL = {"subsonic-response": {"status": "ok", "version": "1.16.1", "type": "navidrome",
        "searchResult3": {"song": [{"id": "real1", "title": "x"}]}}}
LOCAL_ARTIST = {"subsonic-response": {"status": "ok", "version": "1.16.1", "type": "navidrome",
                "searchResult3": {"artist": [{"id": "a1", "name": "Lumbreras"}],
                                  "song": [{"id": "real1", "title": "x"}]}}}
SEARCH = {"artists": [{"id": "ar1", "name": "Lumbreras", "image": "http://i/ar1"}], "albums": [], "tracks": []}


def _upstream(calls):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        q = req.url.params
        if req.url.path.startswith("/rest/search3"):
            if q.get("u") != "user1" or q.get("p") != "pw":  # Subsonic rechaza con HTTP 200 + status failed
                return httpx.Response(200, json={"subsonic-response": {"status": "failed", "error": {"code": 40}}})
            if q.get("garbage"):
                return httpx.Response(200, content=b"garbage", headers={"content-type": "application/json"})
            payload = {"existe": FULL, "Lumbreras": LOCAL_ARTIST}.get(q.get("query"), EMPTY)
            if "gzip" in req.headers.get("accept-encoding", ""):
                return httpx.Response(200, content=gzip.compress(json.dumps(payload).encode()),
                                      headers={"x-upstream": "1", "content-type": "application/json",
                                               "content-encoding": "gzip"})
            return httpx.Response(200, json=payload, headers={"x-upstream": "1"})
        if req.url.path.startswith("/rest/ping"):
            ok = q.get("u") == "user1" and q.get("p") == "pw"
            body = {"subsonic-response": {"status": "ok" if ok else "failed"}}
            return httpx.Response(200, json=body)
        if req.url.path.startswith("/rest/stream"):
            return httpx.Response(200, content=b"OGGDATA", headers={"content-type": "audio/ogg"})
        return httpx.Response(200, content=b"<html>navidrome</html>",
                              headers={"content-type": "text/html", "x-method": req.method})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://up")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: SEARCH)
    monkeypatch.setattr(spotify, "artist_album_count", lambda i: 1)
    monkeypatch.setattr(spotify, "artist", lambda i: {"id": i, "name": "Lumbreras", "image": "http://i/ar1"})
    monkeypatch.setattr(spotify, "track", lambda i: {"title": "T", "artist": "M", "image": ""})
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", False)  # los tests del auto lo activan
    tone = tmp_path / "tone.opus"
    tone.write_bytes(b"OggS-tone")
    calls = []
    store = JobStore(":memory:")
    app = gw_app.create_app(upstream_client=_upstream(calls), store=store, catalog=Catalog(),
                            tone_path=tone, start_workers=False)
    c = TestClient(app)
    c.calls, c.store = calls, store
    return c


AUTH = {"u": "user1", "p": "pw", "v": "1.16.1", "c": "test", "f": "json"}


def test_proxy_transparente(client):
    r = client.get("/app/index.html")
    assert r.status_code == 200 and b"navidrome" in r.content
    r = client.get("/rest/stream", params=dict(AUTH, id="real1"))
    assert r.content == b"OGGDATA" and r.headers["content-type"] == "audio/ogg"
    assert r.headers["content-length"] == str(len(b"OGGDATA"))  # no es hop-by-hop: se conserva


def test_proxy_no_pide_gzip_si_el_cliente_no_lo_pidio(client):
    # Sin `accept-encoding` del cliente, httpx metería `gzip, deflate` y el cliente recibiría bytes
    # comprimidos que no sabe descomprimir.
    r = client.get("/rest/search3", params=dict(AUTH, query="existe"), headers={"accept-encoding": ""})
    assert "content-encoding" not in r.headers and r.json() == FULL
    assert client.calls[-1].headers["accept-encoding"] == "identity"
    client.get("/app/index.html", headers={"accept-encoding": "gzip"})
    assert client.calls[-1].headers["accept-encoding"] == "gzip"


def test_proxy_reenvia_put_y_delete(client):
    assert client.put("/api/playlist/x", content=b"{}").headers["x-method"] == "PUT"
    assert client.delete("/api/playlist/x").headers["x-method"] == "DELETE"


def test_search_upstream_gzip_no_se_corrompe(client):
    # El TestClient pide gzip; el gateway debe pedir `identity` al upstream y nunca reenviar
    # un `content-encoding` que ya no corresponde al cuerpo (httpx lo descomprime).
    r = client.get("/rest/search3", params=dict(AUTH, query="existe"), headers={"accept-encoding": "gzip"})
    assert r.json() == FULL and "content-encoding" not in r.headers
    r = client.get("/rest/search3", params=dict(AUTH, query="lumbreras"), headers={"accept-encoding": "gzip"})
    assert r.json()["subsonic-response"]["searchResult3"]["song"][0]["id"] == "dl:artist:ar1"
    assert "content-encoding" not in r.headers


def test_search_enriquecimiento_a_prueba_de_fallos(client):
    client.store.enqueue("artist", "ar1", "Lumbreras", "Lumbreras", "user1")  # hay estado que inyectar
    r = client.get("/rest/search3", params=dict(AUTH, query="lumbreras", garbage="1"))
    assert r.status_code == 200 and r.content == b"garbage"


def test_search_con_resultados_pasa_intacta(client):
    r = client.get("/rest/search3", params=dict(AUTH, query="existe"))
    assert r.json() == FULL and r.headers.get("x-upstream") == "1"


def test_search_vacia_ofrece_descarga(client):
    r = client.get("/rest/search3.view", params=dict(AUTH, query="lumbreras"))
    songs = r.json()["subsonic-response"]["searchResult3"]["song"]
    assert songs[0]["id"] == "dl:artist:ar1" and "Lumbreras" in songs[0]["title"]


def test_search_corta_no_consulta_spotify(client, monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(AssertionError("no")))
    r = client.get("/rest/search3", params=dict(AUTH, query="lu"))
    assert r.json() == EMPTY


def test_stream_dl_encola_y_devuelve_tono(client):
    r = client.get("/rest/stream", params=dict(AUTH, id="dl:artist:ar1"))
    assert r.status_code == 200 and r.content == b"OggS-tone" and r.headers["content-type"].startswith("audio/ogg")
    jobs = client.store.active()
    assert len(jobs) == 1 and jobs[0].kind == "artist" and jobs[0].requested_by == "user1"
    client.get("/rest/stream", params=dict(AUTH, id="dl:artist:ar1"))
    assert len(client.store.active()) == 1  # idempotente


def test_stream_dl_sin_auth_valida(client):
    r = client.get("/rest/stream", params=dict(AUTH, p="mal", id="dl:track:t1"))
    assert r.json()["subsonic-response"]["error"]["code"] == 40
    assert client.store.active() == []


def test_search_muestra_estado_de_jobs_activos(client):
    client.get("/rest/stream", params=dict(AUTH, id="dl:artist:ar1"))
    r = client.get("/rest/search3", params=dict(AUTH, query="lumbreras"))
    songs = r.json()["subsonic-response"]["searchResult3"]["song"]
    assert any(s["id"].startswith("dl:status:") and "⏳" in s["title"] for s in songs)


def test_getcoverart_y_otros_ids_dl(client, monkeypatch):
    monkeypatch.setattr(gw_app, "_fetch_bytes", lambda client, url: (b"JPEG", "image/jpeg"))
    r = client.get("/rest/getCoverArt", params=dict(AUTH, id="dl:artist:ar1", size=300))
    assert r.content == b"JPEG" and r.headers["content-type"] == "image/jpeg"
    r = client.get("/rest/scrobble", params=dict(AUTH, id="dl:artist:ar1"))
    assert r.json()["subsonic-response"]["status"] == "ok"
    r = client.get("/rest/getSong", params=dict(AUTH, id="dl:artist:ar1"))
    assert r.json()["subsonic-response"]["song"]["id"] == "dl:artist:ar1"


def test_search_ofertas_no_bloquean_el_event_loop(client, monkeypatch):
    """Las ofertas consultan Spotify (red): deben ejecutarse fuera del event loop,
    si no una llamada lenta congela el gateway entero (ping incluido)."""
    import asyncio

    seen = []

    def offers_fuera_del_loop(query):
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return []

    monkeypatch.setattr(client.app.state.catalog, "offers", offers_fuera_del_loop)
    r = client.get("/rest/search3", params=dict(AUTH, query="lumbreras"))
    assert r.status_code == 200 and seen == ["thread"]


def test_search_artista_local_ofrece_lo_que_falta(client):
    """Con resultados locales cuyo artista coincide con la consulta se añade la oferta
    "bajar lo que falta"; el resto de resultados llega intacto."""
    r = client.get("/rest/search3", params=dict(AUTH, query="Lumbreras"))
    res = r.json()["subsonic-response"]["searchResult3"]
    assert res["artist"][0]["name"] == "Lumbreras" and res["song"][0]["id"] == "real1"
    dl = [s for s in res["song"] if s["id"].startswith("dl:")]
    assert len(dl) == 1 and dl[0]["id"] == "dl:artist:ar1" and "falta" in dl[0]["title"]


def test_play_oferta_youtube_encola_job_youtube(client, monkeypatch):
    """`stream?id=dl:youtube:<video>` encola un job `youtube` con la URL del vídeo (mismo pipeline que la web)."""
    from musica.core import youtube
    monkeypatch.setattr(youtube, "get_info", lambda url: {"title": "Vídeo X", "uploader": "Canal", "thumbnail": ""})
    r = client.get("/rest/stream", params=dict(AUTH, id="dl:youtube:vid1"))
    assert r.status_code == 200 and r.headers["content-type"].startswith("audio/ogg")
    jobs = client.store.active()
    assert len(jobs) == 1 and jobs[0].kind == "youtube"
    assert jobs[0].spotify_id == "https://www.youtube.com/watch?v=vid1"
    assert (jobs[0].name, jobs[0].artist, jobs[0].requested_by) == ("Vídeo X", "Canal", "user1")


def test_busqueda_de_artista_local_encola_sola(client, monkeypatch):
    """Auto: buscar un artista que ya tienes lanza "lo que falta" sin tocar nada,
    y la respuesta sigue trayendo lo de Navidrome más el estado del job."""
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", True)
    r = client.get("/rest/search3", params=dict(AUTH, query="Lumbreras"))
    jobs = client.store.recent()
    assert [(j.kind, j.spotify_id, j.requested_by) for j in jobs] == [("artist", "ar1", "user1")]
    res = r.json()["subsonic-response"]["searchResult3"]
    assert res["song"][0]["id"] == "real1"


def test_busqueda_de_artista_nuevo_tambien_encola_sola(client, monkeypatch):
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", True)
    r = client.get("/rest/search3", params=dict(AUTH, query="lumbreras"))  # upstream vacío
    assert [(j.kind, j.spotify_id) for j in client.store.recent()] == [("artist", "ar1")]
    dl = [s for s in r.json()["subsonic-response"]["searchResult3"]["song"] if s["id"].startswith("dl:")]
    assert dl, "las ofertas manuales siguen apareciendo"


def test_no_encola_dos_veces_el_mismo_artista(client, monkeypatch):
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", True)
    client.get("/rest/search3", params=dict(AUTH, query="Lumbreras"))
    client.store.set_status(client.store.recent()[0].id, "done")
    client.get("/rest/search3", params=dict(AUTH, query="Lumbreras"))
    assert len(client.store.recent()) == 1


def test_consulta_corta_o_parcial_no_encola(client, monkeypatch):
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", True)
    client.get("/rest/search3", params=dict(AUTH, query="Lum"))       # < 4 caracteres
    client.get("/rest/search3", params=dict(AUTH, query="Lumbrero"))   # se parece, pero no es
    assert client.store.recent() == []


def test_auto_desactivable(client, monkeypatch):
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", False)
    client.get("/rest/search3", params=dict(AUTH, query="Lumbreras"))
    assert client.store.recent() == []


def test_no_ofrece_descarga_de_un_artista_que_ya_esta_en_cola(client, monkeypatch):
    """Con el job en curso basta el ⏳: la oferta ⬇ del mismo artista se omite."""
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", True)
    client.get("/rest/search3", params=dict(AUTH, query="Lumbreras"))  # el auto lo encola
    songs = client.get("/rest/search3", params=dict(AUTH, query="Lumbreras")
                       ).json()["subsonic-response"]["searchResult3"]["song"]
    ids = [s["id"] for s in songs if s["id"].startswith("dl:")]
    assert ids == [i for i in ids if i.startswith("dl:status:")] and ids


# --- credenciales -------------------------------------------------------------
BAD = [dict(AUTH, p="mal"), {"f": "json"}]


@pytest.mark.parametrize("creds", BAD)
def test_busqueda_sin_credenciales_validas_no_encola_ni_anade_nada(client, monkeypatch, creds):
    monkeypatch.setattr(gw_app.config, "AUTO_SEARCH", True)
    client.store.enqueue("album", "al9", "Lumbreras", "Lumbreras", "user1")  # hay estado que no debe filtrarse
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(AssertionError("no")))
    r = client.get("/rest/search3", params=dict(creds, query="Lumbreras"))
    assert r.json()["subsonic-response"] == {"status": "failed", "error": {"code": 40}}
    assert [j.kind for j in client.store.recent()] == ["album"]
    assert client.store.auto_allowed("ar1", 3600)  # tampoco gasta la ventana del auto


@pytest.mark.parametrize("method", ["getCoverArt", "getSong", "scrobble", "stream"])
@pytest.mark.parametrize("ident", ["dl:artist:ar1", "dl:status:x"])
def test_ids_dl_exigen_credenciales(client, monkeypatch, method, ident):
    monkeypatch.setattr(spotify, "artist", lambda i: (_ for _ in ()).throw(AssertionError("no")))
    monkeypatch.setattr(gw_app, "_fetch_bytes", lambda client, url: (b"JPEG", "image/jpeg"))
    r = client.get(f"/rest/{method}", params=dict(AUTH, p="mal", id=ident))
    assert r.json()["subsonic-response"]["error"]["code"] == 40
    assert client.store.recent() == []
