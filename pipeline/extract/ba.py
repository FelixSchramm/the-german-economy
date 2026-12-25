"""Extract-Modul fuer die Bundesagentur fuer Arbeit (API seit 12/2025).

Ruft je konfiguriertem Produkt den JSON-Endpunkt ab (Key-Auth) und legt die
Antwort unveraendert unter ``data/raw/ba/<indicator_id>/<asof>.json`` ab.

Zugang via Umgebungsvariable ``BA_API_KEY`` (GitHub Actions Secret); der
Header-Name ist in ``ba.yml`` konfigurierbar (API ist jung, Vorgaben je Produkt
verifizieren). Doku der Quelle: ``sources/bundesagentur-fuer-arbeit/README.md``.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import yaml

from pipeline.extract._common import http_get, raw_path

SOURCE = "ba"


def load_config(config_path: Path) -> dict:
    """Laedt die BA-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``ba.yml``.
    :return: Konfiguration als Dictionary (``api_key_header`` + ``series``).
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Ruft alle konfigurierten BA-Produkte ab und legt sie roh (JSON) ab.

    :param config_path: Pfad zur ``ba.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    :raises RuntimeError: Wenn ``BA_API_KEY`` nicht gesetzt ist.
    """
    asof = asof or date.today()
    config = load_config(config_path)

    api_key = os.environ.get("BA_API_KEY")
    if not api_key:
        raise RuntimeError("BA_API_KEY muss gesetzt sein (GitHub Actions Secret).")
    headers = {config.get("api_key_header", "X-API-Key"): api_key}

    written: list[Path] = []
    for series in config["series"]:
        response = http_get(series["url"], headers=headers)

        target = raw_path(SOURCE, series["indicator_id"], asof, "json")
        target.write_text(response.text, encoding="utf-8")
        written.append(target)

    return written
