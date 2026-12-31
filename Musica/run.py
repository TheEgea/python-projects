# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
"""Arranca la web app de Musica.

Uso:
    py -3 run.py            # http://localhost:8000 (abre el navegador solo)
"""

import multiprocessing

from musica.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
