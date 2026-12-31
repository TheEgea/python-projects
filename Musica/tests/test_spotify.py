# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from musica.core import spotify

IMG = [{"url": "http://img/1"}]


def _artist(i, n): return {"id": i, "name": n, "images": IMG}
def _album(i, n, artist="Lumbreras", year="2003", total=12):
    return {"id": i, "name": n, "images": IMG, "release_date": f"{year}-01-01",
            "total_tracks": total, "artists": [{"name": artist}], "album_group": "album"}
def _track(i, n, no=1, disc=1, dur=200000):
    return {"id": i, "name": n, "track_number": no, "disc_number": disc, "duration_ms": dur,
            "artists": [{"name": "Lumbreras"}], "album": _album("al1", "Cartas", total=12)}


class FakeClient:
    def search(self, q, type, limit):
        return {"artists": {"items": [_artist("ar1", "Lumbreras")]},
                "albums": {"items": [_album("al1", "Cartas desde el faro")]},
                "tracks": {"items": [_track("tr1", "Paseando por la playa")]}}
    def artist_albums(self, artist_id, include_groups, limit, offset=0):
        assert limit <= 10, "Spotify responde 400 'Invalid limit' con limit > 10 en /artists/{id}/albums"
        self.groups = include_groups
        items = [_album("al1", "Cartas desde el faro"),
                 _album("al1b", "Cartas Desde El Faro"),  # duplicado (reedición)
                 _album("al2", "Segunda parte", year="2005")]
        if "appears_on" in include_groups:
            colab = _album("al9", "Disco de otro", artist="Tejados", total=3)
            colab["album_group"] = "appears_on"
            items.append(colab)
        return {"items": items[offset:offset + 2]}  # páginas de 2 para ejercitar _paged
    def album(self, album_id):
        return _album(album_id, "Cartas desde el faro")
    def album_tracks(self, album_id, limit, offset=0):
        if offset:
            return {"items": []}
        if album_id == "al9":  # colaboración: solo la pista 2 lleva a Lumbreras (ar1)
            t1, t2 = _track("tr8", "Tema de Tejados", 1), _track("tr9", "Dueto", 2)
            t1["artists"] = [{"id": "ar2", "name": "Tejados"}]
            t2["artists"] = [{"id": "ar2", "name": "Tejados"}, {"id": "ar1", "name": "Lumbreras"}]
            return {"items": [t1, t2]}
        return {"items": [_track("tr1", "Paseando por la playa", 1), _track("tr2", "Vuelvo a empezar", 2)]}
    def artist(self, artist_id):
        return _artist(artist_id, "Lumbreras")
    def track(self, track_id):
        return _track(track_id, "Paseando por la playa", 3)


def test_search_all(monkeypatch):
    monkeypatch.setattr(spotify, "_get_client", lambda: FakeClient())
    r = spotify.search_all("lumbreras")
    assert r["artists"][0] == {"id": "ar1", "name": "Lumbreras", "image": "http://img/1"}
    assert r["albums"][0]["year"] == "2003" and r["albums"][0]["total_tracks"] == 12
    assert r["tracks"][0]["duration"] == 200 and r["tracks"][0]["artist"] == "Lumbreras"


def test_artist_albums_sin_duplicados(monkeypatch):
    monkeypatch.setattr(spotify, "_get_client", lambda: FakeClient())
    albums = spotify.artist_albums("ar1")
    assert [a["id"] for a in albums] == ["al1", "al2"]
    assert all(a["group"] in ("album", "single") for a in albums)


def test_artist_albums_con_colaboraciones(monkeypatch):
    """Con `appears_on=True` incluye los discos de otros donde el artista participa,
    marcados con `group == "appears_on"` para que el worker filtre sus pistas."""
    fake = FakeClient()
    monkeypatch.setattr(spotify, "_get_client", lambda: fake)
    albums = spotify.artist_albums("ar1", appears_on=True)
    assert "appears_on" in fake.groups
    assert [(a["id"], a["group"]) for a in albums] == [("al1", "album"), ("al2", "album"), ("al9", "appears_on")]


def test_album_tracks_solo_del_artista(monkeypatch):
    """`only_artist` deja solo las pistas en las que participa ese artista (colaboraciones)."""
    monkeypatch.setattr(spotify, "_get_client", lambda: FakeClient())
    assert [t["id"] for t in spotify.album_tracks("al9")] == ["tr8", "tr9"]
    assert [t["id"] for t in spotify.album_tracks("al9", only_artist="ar1")] == ["tr9"]


def test_album_tracks_completa_metadatos(monkeypatch):
    monkeypatch.setattr(spotify, "_get_client", lambda: FakeClient())
    tracks = spotify.album_tracks("al1")
    assert tracks[1]["track"] == 2 and tracks[1]["track_total"] == 12
    assert tracks[1]["album"] == "Cartas desde el faro" and tracks[1]["album_artist"] == "Lumbreras"
    assert tracks[1]["year"] == "2003" and tracks[1]["image"] == "http://img/1"


def test_track(monkeypatch):
    monkeypatch.setattr(spotify, "_get_client", lambda: FakeClient())
    t = spotify.track("tr9")
    assert t["track"] == 3 and t["album_id"] == "al1" and t["album_artist"] == "Lumbreras"


# --- rate limit (429): nunca dormir, nunca reintentar -------------------------
import time

import pytest
from spotipy.exceptions import SpotifyException


def test_cliente_sin_reintentos_en_429(monkeypatch):
    """spotipy reintenta los 429 durmiendo el Retry-After entero (horas): el cliente
    debe construirse sin reintentos para que el 429 sea una excepción inmediata."""
    monkeypatch.setattr(spotify.config, "spotify_enabled", lambda: True)
    monkeypatch.setattr(spotify.config, "SPOTIPY_CLIENT_ID", "id")
    monkeypatch.setattr(spotify.config, "SPOTIPY_CLIENT_SECRET", "secret")
    monkeypatch.setattr(spotify, "_client", None)
    client = spotify._get_client()
    retry = client._session.get_adapter("https://api.spotify.com").max_retries
    assert retry.total == 0 and retry.status == 0
    assert 429 not in (retry.status_forcelist or ())
    assert client.requests_timeout <= 15


def _cliente_real(monkeypatch):
    monkeypatch.setattr(spotify.config, "spotify_enabled", lambda: True)
    monkeypatch.setattr(spotify.config, "SPOTIPY_CLIENT_ID", "id")
    monkeypatch.setattr(spotify.config, "SPOTIPY_CLIENT_SECRET", "secret")
    monkeypatch.setattr(spotify, "_client", None)
    monkeypatch.setattr(spotify, "_blocked_until", {})
    monkeypatch.setattr(spotify, "MIN_INTERVAL", 0.0)
    return spotify._get_client()


def test_429_abre_el_cortacircuitos(monkeypatch):
    """Tras un 429 con Retry-After, las siguientes llamadas fallan al instante sin red
    hasta que pase el plazo; después se vuelve a intentar."""
    _cliente_real(monkeypatch)
    calls = []

    def http_429(self, method, url, payload, params):
        calls.append(url)
        raise SpotifyException(429, -1, "limit", headers={"Retry-After": "3600"})

    monkeypatch.setattr(spotify.Spotify, "_internal_call", http_429)
    with pytest.raises(spotify.SpotifyRateLimited) as e:
        spotify.search_all("lumbreras")
    assert "60 min" in str(e.value)
    with pytest.raises(spotify.SpotifyRateLimited):
        spotify.search_all("otra")  # mismo endpoint: sin tocar la red
    assert len(calls) == 1
    assert spotify.rate_limited_for() > 3500
    monkeypatch.setattr(spotify, "_blocked_until", {"search": time.time() - 1})  # plazo vencido
    with pytest.raises(spotify.SpotifyRateLimited):
        spotify.search_all("lumbreras")
    assert len(calls) == 2


def test_otros_errores_no_bloquean(monkeypatch):
    _cliente_real(monkeypatch)

    def http_404(self, method, url, payload, params):
        raise SpotifyException(404, -1, "no existe")

    monkeypatch.setattr(spotify.Spotify, "_internal_call", http_404)
    with pytest.raises(SpotifyException):
        spotify.artist("ar1")
    assert spotify.rate_limited_for() == 0


def test_llamadas_espaciadas(monkeypatch):
    """Entre dos llamadas seguidas a Spotify pasa al menos `MIN_INTERVAL` (protege el rate limit)."""
    _cliente_real(monkeypatch)
    monkeypatch.setattr(spotify, "MIN_INTERVAL", 0.05)
    monkeypatch.setattr(spotify, "_last_call", 0.0)
    stamps = []

    def ok(self, method, url, payload, params):
        stamps.append(time.monotonic())
        return {"id": "ar1", "name": "Lumbreras", "images": []}

    monkeypatch.setattr(spotify.Spotify, "_internal_call", ok)
    spotify.artist("ar1"); spotify.artist("ar1"); spotify.artist("ar1")
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert len(gaps) == 2 and all(g >= 0.045 for g in gaps), gaps


def test_cortacircuitos_por_endpoint(monkeypatch):
    """Un 429 en /artists/{id}/albums no bloquea /search (Spotify limita por endpoint)."""
    _cliente_real(monkeypatch)
    monkeypatch.setattr(spotify, "_blocked_until", {})

    def por_url(self, method, url, payload, params):
        if "/albums" in url:
            raise SpotifyException(429, -1, "limit", headers={"Retry-After": "3600"})
        return {"artists": {"items": []}, "albums": {"items": []}, "tracks": {"items": []}}

    monkeypatch.setattr(spotify.Spotify, "_internal_call", por_url)
    with pytest.raises(spotify.SpotifyRateLimited):
        spotify.artist_albums("ar1")
    with pytest.raises(spotify.SpotifyRateLimited):
        spotify.artist_albums("ar2")  # mismo endpoint, otro id: bloqueado sin red
    assert spotify.search_all("lumbreras")["artists"] == []  # otro endpoint: pasa
    assert spotify.rate_limited_for("artists/{id}/albums") > 3500 and spotify.rate_limited_for("search") == 0


def test_artist_album_count_una_sola_llamada(monkeypatch):
    """El nº de álbumes sale del `total` de la primera página: 1 llamada, no 50."""
    calls = []

    class Counting(FakeClient):
        def artist_albums(self, artist_id, include_groups, limit, offset=0):
            calls.append(offset)
            return {"items": [_album("al1", "x")], "total": 502}

    monkeypatch.setattr(spotify, "_get_client", lambda: Counting())
    assert spotify.artist_album_count("ar1") == 502 and calls == [0]


def test_artist_albums_por_busqueda(monkeypatch):
    """Reserva cuando /artists/{id}/albums está limitado: los álbumes salen del buscador
    (`artist:"Nombre"`, type=album), solo los del artista, sin duplicados, con group."""
    calls = []

    class Searcher(FakeClient):
        def search(self, q, type, limit, offset=0):
            calls.append((q, type, limit, offset))
            if offset:
                return {"albums": {"items": []}}
            a1 = _album("al1", "Cartas desde el faro"); a1["album_type"] = "album"
            a2 = _album("al2", "Cartas Desde El Faro"); a2["album_type"] = "album"      # reedición
            a3 = _album("al3", "Single X"); a3["album_type"] = "single"
            a4 = _album("al4", "Otro grupo", artist="Tejados"); a4["album_type"] = "album"  # no es suyo
            for a in (a1, a2, a3, a4):
                del a["album_group"]  # el buscador no lo trae; solo album_type
            return {"albums": {"items": [a1, a2, a3, a4]}}

    monkeypatch.setattr(spotify, "_get_client", lambda: Searcher())
    albums = spotify.artist_albums_by_search("Lumbreras")
    assert [(a["id"], a["group"]) for a in albums] == [("al1", "album"), ("al3", "single")]
    assert calls[0][:3] == ('artist:"Lumbreras"', "album", 10)  # >10 → 400 "Invalid limit" (2026-09)


def test_artist_albums_por_busqueda_para_pronto(monkeypatch):
    """El buscador puede devolver 1000 resultados de otros 'Nimbo': se para tras 3 páginas
    seguidas sin álbumes del artista y nunca supera el tope de offset de Spotify."""
    calls = []

    class Noisy(FakeClient):
        def search(self, q, type, limit, offset=0):
            calls.append(offset)
            items = []
            for k in range(limit):
                a = _album(f"x{offset + k}", f"Ruido {offset + k}", artist="Otro Nimbo"); del a["album_group"]
                items.append(a)
            if offset == 0:
                a = _album("mine", "Mío", artist="Nimbo"); del a["album_group"]; items[0] = a
            return {"albums": {"items": items, "total": 1000}}

    monkeypatch.setattr(spotify, "_get_client", lambda: Noisy())
    albums = spotify.artist_albums_by_search("Nimbo")
    assert [a["id"] for a in albums] == ["mine"]
    assert calls == [0, 10, 20, 30]  # la 1ª tiene uno suyo; luego 3 páginas vacías y para


def test_album_artist_es_el_primero(monkeypatch):
    """Carpeta y albumartist = primer artista del álbum (una carpeta por artista principal);
    `artist` sigue llevando a todos para mostrar."""
    class Multi(FakeClient):
        def album(self, album_id):
            al = _album(album_id, "CALLE ABIERTA", artist="Nimbo")
            al["artists"] = [{"name": "Nimbo"}, {"name": "Vera Sol"}]
            return al
        def artist_albums(self, artist_id, include_groups, limit, offset=0):
            if offset:
                return {"items": []}
            al = _album("al7", "CALLE ABIERTA"); al["artists"] = [{"name": "Nimbo"}, {"name": "Vera Sol"}]
            return {"items": [al]}

    monkeypatch.setattr(spotify, "_get_client", lambda: Multi())
    t = spotify.album_tracks("al7")[0]
    assert t["album_artist"] == "Nimbo" and t["album"] == "CALLE ABIERTA"
    al = spotify.artist_albums("ar1")[0]
    assert al["artist"] == "Nimbo, Vera Sol" and al["album_artist"] == "Nimbo"
