# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
def test_importa_gateway():
    import musica.gateway  # noqa: F401


def test_youtube_url_helpers():
    from musica.core import youtube
    assert youtube.is_youtube_url("https://www.youtube.com/watch?v=abc")
    assert youtube.is_youtube_url("https://youtu.be/abc")
    assert youtube.is_youtube_url("https://music.youtube.com/watch?v=abc")
    assert not youtube.is_youtube_url("https://example.com/watch?v=abc")
    assert youtube.is_playlist("https://www.youtube.com/playlist?list=PL1")
    assert not youtube.is_playlist("https://www.youtube.com/watch?v=abc&list=PL1")
