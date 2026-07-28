"""Extract-Modul fuer das EZB Data Portal (SDMX-REST, keine Auth).

Duenne Huelle um den gemeinsamen SDMX-Helfer (``_sdmx.py``); die Reihen stehen in
``pipeline/config/ezb.yml``. Doku der Quelle: ``sources/ezb-data-portal/README.md``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from pipeline.extract import _sdmx

SOURCE = "ezb"


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Ruft alle konfigurierten EZB-Reihen ab und legt sie roh ab.

    :param config_path: Pfad zur ``ezb.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    return _sdmx.extract(config_path, SOURCE, asof=asof)
