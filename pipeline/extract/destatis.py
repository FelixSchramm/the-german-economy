"""Extract-Modul fuer Destatis GENESIS-Online (REST, Login/Token noetig).

Ruft je konfigurierter Tabelle die ffcsv-Antwort ueber ``data/table`` ab und legt
sie unveraendert unter ``data/raw/destatis/<indicator_id>/<asof>.csv`` ab.

Zugangsdaten kommen aus Umgebungsvariablen (GitHub Actions Secrets):
``DESTATIS_USER`` + ``DESTATIS_PASS``. GENESIS erlaubt Login **oder** Token; bei
Token wird dieser als ``DESTATIS_USER`` gesetzt und ``DESTATIS_PASS`` leer
gelassen (siehe GENESIS-Doku).

Doku der Quelle: ``sources/destatis-genesis/README.md``.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import yaml

from pipeline.extract._common import http_post, raw_path

SOURCE = "destatis"


def load_config(config_path: Path) -> dict:
    """Laedt die Destatis-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``destatis.yml``.
    :return: Konfiguration als Dictionary (``base_url`` + ``series``).
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _credentials() -> tuple[str, str]:
    """Liest die GENESIS-Zugangsdaten aus der Umgebung.

    :return: Tupel ``(username, password)``.
    :raises RuntimeError: Wenn ``DESTATIS_USER`` nicht gesetzt ist.
    """
    user = os.environ.get("DESTATIS_USER")
    if not user:
        raise RuntimeError(
            "DESTATIS_USER (und ggf. DESTATIS_PASS) muss gesetzt sein "
            "(GitHub Actions Secret). GENESIS erlaubt Login oder Token."
        )
    return user, os.environ.get("DESTATIS_PASS", "")


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Ruft alle konfigurierten GENESIS-Tabellen ab und legt sie roh (ffcsv) ab.

    :param config_path: Pfad zur ``destatis.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    asof = asof or date.today()
    config = load_config(config_path)
    base_url = config["base_url"].rstrip("/") + "/"
    user, password = _credentials()

    written: list[Path] = []
    for series in config["series"]:
        body = {
            "username": user,
            "password": password,
            "name": series["table"],
            "area": series.get("area", "all"),
            "format": "ffcsv",
            "language": series.get("language", "de"),
        }
        response = http_post(base_url + "data/table", data=body)

        target = raw_path(SOURCE, series["indicator_id"], asof, "csv")
        target.write_text(response.text, encoding="utf-8")
        written.append(target)

    return written
