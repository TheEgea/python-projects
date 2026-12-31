# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from musica.gateway.jobs import SCHEMA, JobStore

T1 = {"id": "t1", "title": "A", "artist": "M", "album_artist": "M", "album": "Al", "disc": 1,
      "track": 1, "year": "2003", "duration": 200, "image": "http://i"}
T2 = dict(T1, id="t2", title="B", track=2)


def test_enqueue_idempotente():
    s = JobStore(":memory:")
    j1, created = s.enqueue("artist", "ar1", "Lumbreras", "Lumbreras", "user1")
    j2, created2 = s.enqueue("artist", "ar1", "Lumbreras", "Lumbreras", "user2")
    assert created and not created2 and j1.id == j2.id
    s.set_status(j1.id, "done")
    j3, created3 = s.enqueue("artist", "ar1", "Lumbreras", "Lumbreras", "user1")
    assert created3 and j3.id != j1.id


def test_prioridad_track_album_artist():
    s = JobStore(":memory:")
    s.enqueue("artist", "ar1", "M", "M", "u")
    s.enqueue("album", "al1", "Al", "M", "u")
    s.enqueue("track", "tr1", "T", "M", "u")
    assert [s.next_queued().kind for _ in range(3)] == ["track", "album", "artist"]
    assert s.next_queued() is None
    assert all(j.status == "running" for j in s.active())


def test_tracks_y_progreso():
    s = JobStore(":memory:")
    j, _ = s.enqueue("album", "al1", "Al", "M", "u")
    s.add_tracks(j.id, [T1, T2])
    assert s.get(j.id).total == 2 and len(s.pending_tracks(j.id)) == 2
    s.update_track(j.id, "t1", "done", path="/m/01 - A.opus", yt_url="u")
    s.update_track(j.id, "t2", "error", error="no encontrado")
    j = s.get(j.id)
    assert (j.done, j.errors) == (1, 1) and s.pending_tracks(j.id) == []


def test_hijos_y_progreso_artista():
    s = JobStore(":memory:")
    a, _ = s.enqueue("artist", "ar1", "M", "M", "u")
    c1, _ = s.enqueue("album", "al1", "Al1", "M", "u", parent_id=a.id)
    c2, _ = s.enqueue("album", "al2", "Al2", "M", "u", parent_id=a.id)
    s.set_status(c1.id, "done")
    s.add_tracks(c2.id, [T1]); s.update_track(c2.id, "t1", "error", error="x")
    assert [c.id for c in s.children(a.id)] == [c1.id, c2.id]
    assert s.artist_progress(a.id) == (1, 2, 1)


def test_recover():
    s = JobStore(":memory:")
    s.enqueue("track", "tr1", "T", "M", "u")
    s.next_queued()
    assert s.recover() == 1 and s.active()[0].status == "queued"


def test_only_artist_se_guarda_en_el_job():
    """Un álbum hijo de una colaboración recuerda el artista cuyas pistas hay que bajar."""
    store = JobStore(":memory:")
    parent, _ = store.enqueue("artist", "ar1", "Lumbreras", "Lumbreras", "user1")
    child, _ = store.enqueue("album", "al9", "Disco de otro", "Tejados", "user1", parent_id=parent.id, only_artist="ar1")
    assert store.get(child.id).only_artist == "ar1"
    assert store.get(parent.id).only_artist == ""


def test_esquema_antiguo_gana_la_columna(tmp_path):
    """Una BD creada antes de `only_artist` se migra al abrirla (ALTER TABLE)."""
    import sqlite3
    db = tmp_path / "jobs.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA.replace(", only_artist TEXT DEFAULT ''", ""))
    con.execute("INSERT INTO jobs (id,kind,spotify_id,status,created_at,updated_at) VALUES ('x','album','al1','done',0,0)")
    con.commit(); con.close()
    store = JobStore(db)
    assert store.get("x").only_artist == ""


def test_cooldown_de_auto_descarga():
    """El auto-encolado al buscar se permite una vez por artista y ventana."""
    s = JobStore(":memory:")
    assert s.auto_allowed("ar1", 3600) is True
    assert s.auto_allowed("ar1", 3600) is False      # ya se hizo hace un instante
    assert s.auto_allowed("ar2", 3600) is True       # otro artista, sí
    assert s.auto_allowed("ar1", 0) is True          # ventana vencida
