"""Gemeinsamer Extract-Helfer fuer SDMX-REST-Quellen (EZB, Bundesbank).

EZB und Bundesbank teilen dasselbe SDMX-REST-Muster
``{base}/data/{flowRef}/{key}?format=<csv>``. Dieses Modul buendelt Abruf und
unveraenderte Roh-Ablage; die quellenspezifischen Module (``ezb.py``,
``bundesbank.py``) liefern nur Konfigurationspfad und Quellenkuerzel.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from pipeline.extract._common import http_get, raw_path


def load_config(config_path: Path) -> dict:
    """Laedt eine SDMX-Quellen-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``<source>.yml``.
    :return: Konfiguration als Dictionary (``base_url``, ``format``, ``series``).
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def extract(config_path: Path, source: str, asof: date | None = None) -> list[Path]:
    """Ruft alle konfigurierten SDMX-Reihen ab und legt sie roh (CSV) ab.

    :param config_path: Pfad zur ``<source>.yml``.
    :param source: Quellenkuerzel fuer den Ablagepfad, z. B. ``ezb``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    asof = asof or date.today()
    config = load_config(config_path)
    base_url = config["base_url"].rstrip("/") + "/"
    fmt = config["format"]

    written: list[Path] = []
    for series in config["series"]:
        url = f"{base_url}data/{series['flow']}/{series['key']}"
        response = http_get(url, params={"format": fmt})

        target = raw_path(source, series["indicator_id"], asof, "csv")
        target.write_text(response.text, encoding="utf-8")
        written.append(target)

    return written
