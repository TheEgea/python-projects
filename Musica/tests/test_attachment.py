# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
from fastapi.responses import Response

from musica.gateway import webapi


def test_cabecera_de_descarga_admite_cualquier_titulo():
    header = webapi._attachment("Canción – Don’t 🎵.mp3")
    Response(b"", headers={"Content-Disposition": header})  # las cabeceras solo admiten latin-1
    assert "filename*=utf-8''Canci%C3%B3n%20%E2%80%93" in header
