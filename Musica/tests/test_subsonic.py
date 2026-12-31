# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import json
import xml.etree.ElementTree as ET

from musica.gateway import subsonic as s

EMPTY_JSON = (b'{"subsonic-response":{"status":"ok","version":"1.16.1","type":"navidrome",'
              b'"serverVersion":"0.64.0","openSubsonic":true,"searchResult3":{}}}')
FULL_JSON = (b'{"subsonic-response":{"status":"ok","version":"1.16.1","type":"navidrome",'
             b'"searchResult3":{"song":[{"id":"1","title":"x"}]}}}')
EMPTY_XML = (b'<subsonic-response xmlns="http://subsonic.org/restapi" status="ok" version="1.16.1">'
             b'<searchResult3></searchResult3></subsonic-response>')
FULL_XML = (b'<subsonic-response xmlns="http://subsonic.org/restapi" status="ok" version="1.16.1">'
            b'<searchResult3><artist id="a" name="M"/></searchResult3></subsonic-response>')


def test_parse_dl_id():
    assert s.parse_dl_id("dl:artist:abc") == ("artist", "abc")
    assert s.parse_dl_id("dl:status:job-1") == ("status", "job-1")
    assert s.parse_dl_id("mf-123") is None
    assert s.parse_dl_id("dl:bogus:1") is None
    assert s.make_dl_id("album", "z") == "dl:album:z"


def test_is_empty_search():
    assert s.is_empty_search(EMPTY_JSON, "json") is True
    assert s.is_empty_search(FULL_JSON, "json") is False
    assert s.is_empty_search(EMPTY_XML, "xml") is True
    assert s.is_empty_search(FULL_XML, "xml") is False
    assert s.is_empty_search(b"garbage", "json") is False  # ante la duda, no interceptar


def test_synthetic_song_campos():
    song = s.synthetic_song("dl:artist:1", "⬇ Lumbreras · Discografía", "Lumbreras", year=2003)
    assert song["id"] == "dl:artist:1" and song["coverArt"] == "dl:artist:1"
    assert song["isDir"] is False and song["type"] == "music" and song["suffix"] == "opus"
    assert song["album"] == "Descargar" and song["year"] == 2003 and song["duration"] == 3


def test_inject_songs_json_y_xml():
    song = s.synthetic_song("dl:track:9", "⬇ X", "Y")
    out = json.loads(s.inject_songs(EMPTY_JSON, "json", [song]))
    assert out["subsonic-response"]["searchResult3"]["song"][0]["id"] == "dl:track:9"
    out = json.loads(s.inject_songs(FULL_JSON, "json", [song]))
    assert [x["id"] for x in out["subsonic-response"]["searchResult3"]["song"]] == ["1", "dl:track:9"]
    root = ET.fromstring(s.inject_songs(FULL_XML, "xml", [song]))
    ns = "{http://subsonic.org/restapi}"
    songs = root.find(f"{ns}searchResult3").findall(f"{ns}song")
    assert songs[0].get("id") == "dl:track:9" and songs[0].get("isDir") == "false"


def test_envelope():
    body, ct = s.envelope("json", {"song": {"id": "x"}})
    assert ct.startswith("application/json")
    assert json.loads(body)["subsonic-response"]["song"]["id"] == "x"
    body, ct = s.envelope("xml", error=(40, "Wrong username or password"))
    root = ET.fromstring(body)
    assert root.get("status") == "failed" and root[0].get("code") == "40"


def test_response_format():
    assert s.response_format({"f": "json"}) == "json"
    assert s.response_format({"f": "jsonp"}) == "json"
    assert s.response_format({}) == "xml"


def test_artist_names_json_y_xml():
    from musica.gateway import subsonic
    body = json.dumps({"subsonic-response": {"status": "ok", "searchResult3": {
        "artist": [{"id": "a1", "name": "Nimbo"}, {"id": "a2", "name": "Nimbus"}],
        "song": [{"id": "s1", "title": "x"}]}}}).encode()
    assert subsonic.artist_names(body, "json") == ["Nimbo", "Nimbus"]
    xml = (b'<subsonic-response xmlns="http://subsonic.org/restapi" status="ok" version="1.16.1">'
           b'<searchResult3><artist id="a1" name="Nimbo"/><song id="s1" title="x"/></searchResult3></subsonic-response>')
    assert subsonic.artist_names(xml, "xml") == ["Nimbo"]
    assert subsonic.artist_names(b"garbage", "json") == []


def test_parse_dl_id_youtube():
    from musica.gateway import subsonic
    assert subsonic.parse_dl_id("dl:youtube:abcDEF123") == ("youtube", "abcDEF123")
