"""Extract-Modul fuer die ZEW-Konjunkturerwartungen (XLSX, kein API).

Es gibt kein stabiles URL-Muster: Der aktuelle Datei-Link wird von der
Themenseite gescrapt (leichtes HTML-Parsing), ueber den konfigurierten Dateinamen
ausgewaehlt und die XLSX heruntergeladen. Die Datei wird je konfigurierter Reihe
unter ``data/raw/zew/<indicator_id>/<asof>.xlsx`` abgelegt.

Doku der Quelle: ``sources/zew-konjunkturerwartungen/README.md``.
"""

from __future__ import annotations

import re
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zipfile import is_zipfile

import yaml

from pipeline.extract._common import http_get, raw_path

SOURCE = "zew"

#: Findet alle href-Attribute (einfaches HTML-Scraping; ohne data-href o. ae.).
_HREF = re.compile(r'(?<![\w:-])href=["\']([^"\']+)["\']', re.IGNORECASE)


def load_config(config_path: Path) -> dict:
    """Laedt die ZEW-Konfiguration aus einer YAML-Datei.

    :param config_path: Pfad zur ``zew.yml``.
    :return: Konfiguration als Dictionary.
    """
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def find_xlsx_link(html: str, base_url: str, file_name: str) -> str:
    """Findet den Link auf die erwartete XLSX-Datei im HTML der Themenseite.

    Verglichen wird der Dateiname im URL-Pfad; ein Query-String (``?v=...``)
    bleibt fuer den Download erhalten.

    :param html: HTML-Inhalt der Themenseite.
    :param base_url: Basis-URL zum Aufloesen relativer Links.
    :param file_name: Dateiname der erwarteten Arbeitsmappe.
    :return: Absolute URL der XLSX-Datei.
    :raises ValueError: Wenn kein oder mehr als ein Ziel passt (Layout geaendert).
    """
    urls = (urljoin(base_url, href) for href in _HREF.findall(html))
    matches = sorted({url for url in urls if urlsplit(url).path.rsplit("/", 1)[-1] == file_name})
    if len(matches) != 1:
        raise ValueError(
            f"Erwartet genau einen Link auf '{file_name}' auf der ZEW-Themenseite, "
            f"gefunden: {matches or 'keinen'} (Layout geaendert?). "
            "Manueller Weg: sources/zew-konjunkturerwartungen/README.md."
        )
    return matches[0]


def extract(config_path: Path, asof: date | None = None) -> list[Path]:
    """Scrapt den XLSX-Link, laedt die Datei und legt sie je Reihe roh ab.

    :param config_path: Pfad zur ``zew.yml``.
    :param asof: Abrufdatum (Versionsstand); Standard ist heute.
    :return: Liste der geschriebenen Rohdatei-Pfade.
    :raises ValueError: Wenn der Link fehlt oder mehrdeutig ist oder die Antwort
        keine XLSX-Datei ist.
    """
    asof = asof or date.today()
    config = load_config(config_path)

    page = http_get(config["topic_url"])
    # The configured address redirects, so relative links resolve against the final URL.
    link = find_xlsx_link(page.text, page.url, config["workbook_file"])
    content = http_get(link).content
    # A bot check can answer 200 with HTML; an XLSX file is always a ZIP archive.
    if not is_zipfile(BytesIO(content)):
        raise ValueError(f"Keine XLSX-Datei unter {link}")

    written: list[Path] = []
    for series in config["series"]:
        target = raw_path(SOURCE, series["indicator_id"], asof, "xlsx")
        target.write_bytes(content)
        written.append(target)
    return written
