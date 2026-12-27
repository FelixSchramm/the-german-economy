"""Extract-Modul fuer den ifo Geschaeftsklimaindex (XLSX-Download, kein API).

Laedt die aktuelle XLSX ueber das stabile Datums-Muster
``gsk-d-<YYYYMM>.xlsx``; bei 404 wird auf den Vormonat zurueckgefallen. Die Datei
wird je konfigurierter Reihe unter ``data/raw/ifo/<indicator_id>/<asof>.xlsx``
abgelegt (mehrere Reihen teilen sich dieselbe Datei, unterschiedliche Spalten).

Doku der Quelle: ``sources/ifo-geschaeftsklima/README.md``.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path
from zipfile import is_zipfile

import requests
import yaml

from pipeline.extract._common import http_get, raw_path

SOURCE = "ifo"


def load_config(config_path: Path) -> dict:
    """Laedt die ifo-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``ifo.yml``.
    :return: Konfiguration als Dictionary.
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _previous_month(year: int, month: int) -> tuple[int, int]:
    """Gibt (Jahr, Monat) des Vormonats zurueck.

    :param year: Ausgangsjahr.
    :param month: Ausgangsmonat (1-12).
    :return: Tupel ``(jahr, monat)`` des Vormonats.
    """
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _download_with_fallback(url_template: str, asof: date, fallback_months: int) -> bytes:
    """Laedt die XLSX fuer den Monat von ``asof``, sonst schrittweise rueckwaerts.

    :param url_template: URL mit Platzhalter ``{yyyymm}``.
    :param asof: Abrufdatum (bestimmt den Startmonat).
    :param fallback_months: Anzahl der Monate, die bei 404 zurueckgegangen wird.
    :return: XLSX-Inhalt als Bytes.
    :raises requests.HTTPError: Sofort bei jedem HTTP-Fehler ausser 404, sonst wenn auch
        nach dem Fallback keine Datei gefunden wird.
    :raises ValueError: Wenn die Antwort keine XLSX-Datei ist.
    """
    year, month = asof.year, asof.month
    last_error: requests.HTTPError | None = None
    for _ in range(fallback_months + 1):
        url = url_template.format(yyyymm=f"{year}{month:02d}")
        try:
            content = http_get(url).content
        except requests.HTTPError as error:
            # Only 404 means "not published"; other errors must not select an older file.
            if error.response is None or error.response.status_code != 404:
                raise
            last_error = error
            year, month = _previous_month(year, month)
        else:
            # A bot check can answer 200 with HTML; an XLSX file is always a ZIP archive.
            if not is_zipfile(BytesIO(content)):
                raise ValueError(f"Keine XLSX-Datei unter {url}")
            return content
    assert last_error is not None
    raise last_error


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Laedt die aktuelle ifo-XLSX und legt sie je Reihe roh ab.

    :param config_path: Pfad zur ``ifo.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    asof = asof or date.today()
    config = load_config(config_path)
    content = _download_with_fallback(
        config["url_template"], asof, config.get("fallback_months", 3)
    )

    written: list[Path] = []
    for series in config["series"]:
        target = raw_path(SOURCE, series["indicator_id"], asof, "xlsx")
        target.write_bytes(content)
        written.append(target)
    return written
