# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import shutil
import subprocess
from pathlib import Path

import pytest

from musica.core.tagger import TrackMeta, read_tags, write_tags

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="requiere ffmpeg")

META = TrackMeta(title="Paseando por la playa", artist="Lumbreras", album_artist="Lumbreras",
                 album="Cartas desde el faro", track=3, track_total=12, disc=1,
                 year="2003", comment="https://youtube.com/watch?v=x")


def _silence(tmp_path: Path, ext: str) -> Path:
    out = tmp_path / f"s.{ext}"
    codec = "libopus" if ext == "opus" else "libmp3lame"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=mono", "-t", "0.2", "-c:a", codec, str(out)], check=True)
    return out


@pytest.mark.parametrize("ext", ["opus", "mp3"])
def test_escribe_y_lee_tags(tmp_path, ext):
    f = _silence(tmp_path, ext)
    write_tags(f, META, cover=b"\xff\xd8\xff\xe0fakejpeg", cover_mime="image/jpeg")
    tags = read_tags(f)
    assert tags["title"] == "Paseando por la playa"
    assert tags["artist"] == "Lumbreras"
    assert tags["albumartist"] == "Lumbreras"
    assert tags["album"] == "Cartas desde el faro"
    assert tags["tracknumber"].startswith("3")
    assert tags["date"] == "2003"
    assert tags["has_cover"] is True


def test_artist_multivalor(tmp_path):
    """`artist` "Nimbo, Vera Sol" se guarda como lista en opus; albumartist tal cual."""
    import subprocess, shutil
    from mutagen.oggopus import OggOpus
    if not shutil.which("ffmpeg"):
        pytest.skip("sin ffmpeg")
    p = tmp_path / "t.opus"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.3",
                    "-c:a", "libopus", str(p)], check=True)
    write_tags(p, TrackMeta(title="T", artist="Nimbo, Vera Sol", album_artist="Nimbo", album="A"))
    t = OggOpus(str(p)).tags
    assert t["artist"] == ["Nimbo", "Vera Sol"] and t["albumartist"] == ["Nimbo"]
