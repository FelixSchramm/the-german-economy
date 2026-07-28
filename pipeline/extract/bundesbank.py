"""Extract-Modul fuer die Deutsche Bundesbank (SDMX-REST, keine Auth).

Duenne Huelle um den gemeinsamen SDMX-Helfer (``_sdmx.py``); die Reihen stehen in
``pipeline/config/bundesbank.yml``. Doku: ``sources/bundesbank-sdmx/README.md``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from pipeline.extract import _sdmx

SOURCE = "bundesbank"


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Ruft alle konfigurierten Bundesbank-Reihen ab und legt sie roh ab.

    :param config_path: Pfad zur ``bundesbank.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    return _sdmx.extract(config_path, SOURCE, asof=asof)
