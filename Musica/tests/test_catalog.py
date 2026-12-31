# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from musica.gateway import catalog
from musica.core import spotify

SEARCH = {
    "artists": [{"id": "ar1", "name": "Lumbreras", "image": "http://i/ar1"},
                {"id": "ar2", "name": "Lumbreras Tribute Band", "image": ""}],
    "albums": [{"id": "al1", "name": "Cartas desde el faro", "artist": "Lumbreras", "year": "2003",
                "image": "http://i/al1", "total_tracks": 12}],
    "tracks": [{"id": "tr1", "title": "Paseando por la playa", "artist": "Lumbreras", "album": "Cartas",
                "year": "2003", "image": "http://i/tr1", "duration": 200}],
}


def test_normalize_y_similar():
    assert catalog.normalize("  Lumbréras  ") == "lumbreras"
    assert catalog.similar("lumbreras", "Lumbreras") == 100
    assert catalog.similar("asdf", "ASDF Movie Song") < 85
    assert catalog.similar("paseando por la playa", "Lumbreras Paseando por la playa") >= 85


def test_short_title_ignora_subtitulos():
    assert catalog.short_title("SOLAMENTE - Parte 1: Inicio") == "SOLAMENTE"
    assert catalog.short_title("Con Calma (feat. J Prieto)") == "Con Calma"
    assert catalog.short_title("La Feria [Remastered 2024]") == "La Feria"
    assert catalog.short_title("Cartas desde el faro") == "Cartas desde el faro"
    assert catalog.short_title(" - solo sufijo") == " - solo sufijo"
    # "artista + canción" con subtítulo largo: sin recortar queda por debajo del umbral
    assert catalog.similar("noelia solamente", "NOELIA SOLAMENTE - Parte 1: Inicio") < 85
    assert catalog.matches("noelia solamente", 85, "NOELIA " + catalog.short_title("SOLAMENTE - Parte 1: Inicio"))
    assert not catalog.matches("asdf", 85, "ASDF Movie Song", catalog.short_title("ASDF Movie Song"))


def test_offers_filtra_por_fuzzy(monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: SEARCH)
    monkeypatch.setattr(spotify, "artist_album_count", lambda i: 2)
    offers = catalog.Catalog().offers("lumbreras")
    ids = [o.id for o in offers]
    assert "dl:artist:ar1" in ids and "dl:artist:ar2" not in ids
    art = next(o for o in offers if o.kind == "artist")
    assert "Discografía completa (2 álbumes)" in art.title and art.artist == "Lumbreras"


def test_offers_cancion_y_album(monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: SEARCH)
    monkeypatch.setattr(spotify, "artist_album_count", lambda i: 0)
    offers = catalog.Catalog().offers("paseando por la playa")
    kinds = {o.kind for o in offers}
    assert "track" in kinds and "artist" not in kinds
    tr = next(o for o in offers if o.kind == "track")
    assert tr.title.startswith("⬇ Paseando por la playa · canción")


def test_offers_si_spotify_falla_y_youtube_no_tiene_nada_devuelve_vacio(monkeypatch):
    from musica.core import youtube
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(RuntimeError("429")))
    monkeypatch.setattr(youtube, "search", lambda q, max_results=10: [])
    assert catalog.Catalog().offers("lumbreras") == []


def test_songs_y_cover_url(monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: SEARCH)
    monkeypatch.setattr(spotify, "artist_album_count", lambda i: 0)
    c = catalog.Catalog()
    offers = c.offers("lumbreras")
    songs = c.songs(offers)
    assert songs[0]["id"] == offers[0].id and songs[0]["coverArt"] == offers[0].id
    assert c.cover_url("dl:artist:ar1") == "http://i/ar1"
    monkeypatch.setattr(spotify, "album", lambda i: {"image": "http://i/x"})
    assert c.cover_url("dl:album:desconocido") == "http://i/x"
    monkeypatch.setattr(spotify, "track", lambda i: (_ for _ in ()).throw(RuntimeError()))
    assert c.cover_url("dl:track:zz") is None


def test_missing_offers_para_artista_local(monkeypatch):
    """Si la consulta coincide con un artista que ya está en Navidrome, se ofrece
    "bajar lo que falta" de ese artista (una sola oferta, sin álbumes ni canciones)."""
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: SEARCH)
    c = catalog.Catalog()
    offers = c.missing_offers("lumbreras", ["Lumbreras", "Otro Artista"])
    assert len(offers) == 1 and offers[0].id == "dl:artist:ar1" and offers[0].kind == "artist"
    assert "Lumbreras" in offers[0].title and "falta" in offers[0].title
    assert c.missing_offers("lumbreras", ["Otro Artista"]) == []  # sin artista local parecido: nada
    assert c.missing_offers("paseando", ["Lumbreras"]) == []     # la consulta no es el artista


def test_missing_offers_no_llama_a_spotify_si_no_hay_artista_local(monkeypatch):
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(AssertionError("no")))
    assert catalog.Catalog().missing_offers("lumbreras", []) == []


def test_offers_cacheadas_por_consulta(monkeypatch):
    calls = []
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: calls.append(q) or SEARCH)
    monkeypatch.setattr(spotify, "artist_album_count", lambda i: 0)
    c = catalog.Catalog()
    a = c.offers("lumbreras"); b = c.offers("Lumbreras "); m = c.missing_offers("lumbreras", ["Lumbreras"])
    assert a and b == a and m and calls == ["lumbreras"]


YT = [{"id": "vid1", "title": "Paseando por la playa (Videoclip)", "url": "https://www.youtube.com/watch?v=vid1",
       "uploader": "Lumbreras", "thumbnail": "http://i.ytimg.com/vi/vid1/hqdefault.jpg", "duration": 210},
      {"id": "vid2", "title": "Lumbreras en directo", "url": "https://www.youtube.com/watch?v=vid2",
       "uploader": "Un canal", "thumbnail": "", "duration": 300}]


def test_offers_reserva_youtube_si_spotify_falla(monkeypatch):
    """Sin Spotify (429/caído) las ofertas salen de YouTube: solo canciones, id `dl:youtube:<video>`."""
    from musica.core import youtube
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(RuntimeError("429")))
    monkeypatch.setattr(youtube, "search", lambda q, max_results=10: YT)
    c = catalog.Catalog()
    offers = c.offers("lumbreras")
    assert [o.id for o in offers] == ["dl:youtube:vid1", "dl:youtube:vid2"]
    assert offers[0].kind == "youtube" and offers[0].title == "⬇ Paseando por la playa (Videoclip) · YouTube (Lumbreras)"
    assert offers[0].artist == "Lumbreras" and offers[0].name == "Paseando por la playa (Videoclip)"
    assert c.cover_url("dl:youtube:vid1") == "http://i.ytimg.com/vi/vid1/hqdefault.jpg"
    assert c.cover_url("dl:youtube:vid2") == "https://i.ytimg.com/vi/vid2/hqdefault.jpg"  # sin miniatura: la estándar


def test_offers_si_spotify_y_youtube_fallan_devuelve_vacio(monkeypatch):
    from musica.core import youtube
    monkeypatch.setattr(spotify, "search_all", lambda q, limit=5: (_ for _ in ()).throw(RuntimeError("429")))
    monkeypatch.setattr(youtube, "search", lambda q, max_results=10: (_ for _ in ()).throw(RuntimeError("yt")))
    assert catalog.Catalog().offers("lumbreras") == []
