"""Extract-Modul fuer die ZEW-Konjunkturerwartungen (XLSX, kein API).

Es gibt kein stabiles URL-Muster: Der aktuelle Datei-Link wird von der
Themenseite gescrapt (leichtes HTML-Parsing) und die XLSX heruntergeladen. Die
Datei wird je konfigurierter Reihe unter ``data/raw/zew/<indicator_id>/<asof>.xlsx``
abgelegt.

Doku der Quelle: ``sources/zew-konjunkturerwartungen/README.md``.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

import yaml

from pipeline.extract._common import http_get, raw_path

SOURCE = "zew"

#: Findet href-Ziele, die auf .xlsx zeigen (einfaches, robustes HTML-Scraping).
_XLSX_HREF = re.compile(r'href=["\']([^"\']+\.xlsx)["\']', re.IGNORECASE)


def load_config(config_path: Path) -> dict:
    """Laedt die ZEW-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``zew.yml``.
    :return: Konfiguration als Dictionary.
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def find_xlsx_link(html: str, base_url: str) -> str:
    """Extrahiert den ersten XLSX-Link aus dem HTML der Themenseite.

    :param html: HTML-Inhalt der Themenseite.
    :param base_url: Basis-URL zum Aufloesen relativer Links.
    :return: Absolute URL der XLSX-Datei.
    :raises ValueError: Wenn kein XLSX-Link gefunden wird (Layout geaendert).
    """
    match = _XLSX_HREF.search(html)
    if match is None:
        raise ValueError(
            "Kein XLSX-Link auf der ZEW-Themenseite gefunden (Layout geaendert?). "
            "Ggf. IWH-Spiegel als sekundaere Quelle nutzen."
        )
    return urljoin(base_url, match.group(1))


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Scrapt den XLSX-Link, laedt die Datei und legt sie je Reihe roh ab.

    :param config_path: Pfad zur ``zew.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    """
    asof = asof or date.today()
    config = load_config(config_path)

    page = http_get(config["topic_url"]).text
    link = find_xlsx_link(page, config["topic_url"])
    content = http_get(link).content

    written: list[Path] = []
    for series in config["series"]:
        target = raw_path(SOURCE, series["indicator_id"], asof, "xlsx")
        target.write_bytes(content)
        written.append(target)
    return written
