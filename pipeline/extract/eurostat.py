"""Extract-Modul fuer Eurostat (offene REST-API, JSON-stat 2.0).

Ruft je konfigurierter Reihe die JSON-stat-Antwort ab und legt sie unveraendert
unter ``data/raw/eurostat/<indicator_id>/<asof>.json`` ab. Keine Transformation.

Doku der Quelle: ``sources/eurostat/README.md``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from pipeline.extract._common import http_get, raw_path

SOURCE = "eurostat"


def load_config(config_path: Path) -> dict:
    """Laedt die Eurostat-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``eurostat.yml``.
    :return: Konfiguration als Dictionary (``base_url`` + ``series``).
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Ruft alle konfigurierten Eurostat-Reihen ab und legt sie roh ab.

    :param config_path: Pfad zur ``eurostat.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    asof = asof or date.today()
    config = load_config(config_path)
    base_url = config["base_url"].rstrip("/") + "/"

    written: list[Path] = []
    for series in config["series"]:
        params = {"format": "JSON", "lang": "EN", "geo": series["geo"]}
        params.update(series.get("params", {}))

        response = http_get(base_url + series["dataset_code"], params=params)

        target = raw_path(SOURCE, series["indicator_id"], asof, "json")
        target.write_text(response.text, encoding="utf-8")
        written.append(target)

    return written
