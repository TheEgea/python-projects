# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from musica.core import resolver


def _fake_search(results):
    def search(query, max_results=10):
        return results[:max_results]
    return search


def test_sin_duracion_devuelve_primero(monkeypatch):
    monkeypatch.setattr(resolver.youtube, "search",
                        _fake_search([{"url": "u1", "duration": 500}, {"url": "u2", "duration": 200}]))
    assert resolver.resolve_to_youtube("t", "a") == "u1"


def test_con_duracion_elige_mas_cercano(monkeypatch):
    monkeypatch.setattr(resolver.youtube, "search",
                        _fake_search([{"url": "full-album", "duration": 3000},
                                      {"url": "ok", "duration": 205},
                                      {"url": "live", "duration": 260}]))
    assert resolver.resolve_to_youtube("t", "a", duration=200) == "ok"


def test_con_duracion_descarta_si_todo_lejano(monkeypatch):
    monkeypatch.setattr(resolver.youtube, "search",
                        _fake_search([{"url": "full-album", "duration": 3000}]))
    assert resolver.resolve_to_youtube("t", "a", duration=200) is None


def test_sin_resultados(monkeypatch):
    monkeypatch.setattr(resolver.youtube, "search", _fake_search([]))
    assert resolver.resolve_to_youtube("t", "a", duration=200) is None


def test_prueba_primero_con_el_artista_principal(monkeypatch):
    """YouTube no devuelve nada para "Nimbo, Vera Sol, Lia Mar CANCIÓN NUEVA"; con solo el
    primer artista sí. El resolver empieza por "<primero> <título>" y solo si no hay
    coincidencia prueba con todos."""
    queries = []

    def search(query, max_results=10):
        queries.append(query)
        if "," in query:
            return []
        return [{"url": "ok", "duration": 135}]

    monkeypatch.setattr(resolver.youtube, "search", search)
    assert resolver.resolve_to_youtube("CANCIÓN NUEVA", "Nimbo, Vera Sol, Lia Mar", duration=134) == "ok"
    assert queries == ["Nimbo CANCIÓN NUEVA"]


def test_si_el_principal_no_da_intenta_con_todos(monkeypatch):
    queries = []

    def search(query, max_results=10):
        queries.append(query)
        return [{"url": "ok", "duration": 200}] if query.startswith("A, B") else [{"url": "lejos", "duration": 900}]

    monkeypatch.setattr(resolver.youtube, "search", search)
    assert resolver.resolve_to_youtube("t", "A, B", duration=200) == "ok"
    assert queries == ["A t", "A t audio", "A, B t"]
