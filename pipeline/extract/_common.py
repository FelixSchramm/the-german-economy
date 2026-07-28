"""Gemeinsame Helfer fuer die Extract-Schicht (Abruf + Roh-Ablage).

Die Extract-Module (ein Modul je Quelle unter ``pipeline/extract/``) sind
ausschliesslich fuer den Abruf und die **unveraenderte** Ablage der Rohantwort
zustaendig. Jegliche Transformation passiert spaeter in DuckDB/SQL (Trennung von
Extract und Transform, siehe ``ARCHITECTURE.md``).
"""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path

import requests

#: Standard-User-Agent, damit Anfragen bei den Statistikaemtern zuordenbar sind.
USER_AGENT = "the-german-economy-pipeline/0.1 (+https://github.com/FelixSchramm/the-german-economy)"


def _request(
    method: str,
    url: str,
    *,
    params: dict | None = None,
    data: dict | None = None,
    headers: dict | None = None,
    timeout: float,
    retries: int,
    backoff: float,
    rate_limit: float,
) -> requests.Response:
    """Fuehrt einen HTTP-Request mit Retry/Backoff und Ratenbegrenzung aus.

    Wiederholt bei Netzwerk-/5xx-Fehlern mit exponentiellem Backoff. 4xx-Fehler
    (ausser 429) werden nicht wiederholt, da sie in der Regel auf einen falschen
    Request hindeuten.

    :param method: HTTP-Methode, ``GET`` oder ``POST``.
    :param url: Ziel-URL ohne Query-Parameter.
    :param params: Query-Parameter als Dictionary.
    :param data: Formular-Body (``application/x-www-form-urlencoded``) bei POST.
    :param headers: Zusaetzliche Header (werden mit dem User-Agent gemischt).
    :param timeout: Timeout je Versuch in Sekunden.
    :param retries: Anzahl der Wiederholungen bei transienten Fehlern.
    :param backoff: Basiswert fuer den exponentiellen Backoff in Sekunden.
    :param rate_limit: Mindestpause vor dem Request in Sekunden (Ratenlimit).
    :return: Die erfolgreiche ``requests.Response``.
    :raises requests.HTTPError: Bei dauerhaftem oder nicht wiederholbarem Fehler.
    """
    merged_headers = {"User-Agent": USER_AGENT, **(headers or {})}
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        if rate_limit > 0:
            time.sleep(rate_limit)
        try:
            response = requests.request(
                method,
                url,
                params=params,
                data=data,
                headers=merged_headers,
                timeout=timeout,
            )
        except requests.RequestException as error:
            last_error = error
        else:
            # 4xx (ausser 429) sind nicht transient und werden sofort gemeldet.
            if 400 <= response.status_code < 500 and response.status_code != 429:
                response.raise_for_status()
            if response.status_code < 400:
                return response
            last_error = requests.HTTPError(f"HTTP {response.status_code} fuer {url}")

        if attempt < retries:
            time.sleep(backoff * (2**attempt))

    assert last_error is not None
    raise last_error


def http_get(
    url: str,
    params: dict | None = None,
    *,
    headers: dict | None = None,
    timeout: float = 30.0,
    retries: int = 4,
    backoff: float = 2.0,
    rate_limit: float = 1.0,
) -> requests.Response:
    """HTTP-GET mit Retry/Backoff und einfacher Ratenbegrenzung.

    :param url: Ziel-URL ohne Query-Parameter.
    :param params: Query-Parameter als Dictionary.
    :param headers: Zusaetzliche Header (z. B. API-Key).
    :param timeout: Timeout je Versuch in Sekunden.
    :param retries: Anzahl der Wiederholungen bei transienten Fehlern.
    :param backoff: Basiswert fuer den exponentiellen Backoff in Sekunden.
    :param rate_limit: Mindestpause vor dem Request in Sekunden (Ratenlimit).
    :return: Die erfolgreiche ``requests.Response``.
    :raises requests.HTTPError: Bei dauerhaftem oder nicht wiederholbarem Fehler.
    """
    return _request(
        "GET",
        url,
        params=params,
        headers=headers,
        timeout=timeout,
        retries=retries,
        backoff=backoff,
        rate_limit=rate_limit,
    )


def http_post(
    url: str,
    data: dict | None = None,
    *,
    headers: dict | None = None,
    timeout: float = 60.0,
    retries: int = 4,
    backoff: float = 2.0,
    rate_limit: float = 1.0,
) -> requests.Response:
    """HTTP-POST (Formular-Body) mit Retry/Backoff und Ratenbegrenzung.

    :param url: Ziel-URL.
    :param data: Formular-Body (``application/x-www-form-urlencoded``).
    :param headers: Zusaetzliche Header (z. B. Auth-Token).
    :param timeout: Timeout je Versuch in Sekunden.
    :param retries: Anzahl der Wiederholungen bei transienten Fehlern.
    :param backoff: Basiswert fuer den exponentiellen Backoff in Sekunden.
    :param rate_limit: Mindestpause vor dem Request in Sekunden (Ratenlimit).
    :return: Die erfolgreiche ``requests.Response``.
    :raises requests.HTTPError: Bei dauerhaftem oder nicht wiederholbarem Fehler.
    """
    return _request(
        "POST",
        url,
        data=data,
        headers=headers,
        timeout=timeout,
        retries=retries,
        backoff=backoff,
        rate_limit=rate_limit,
    )


def raw_path(source: str, series_key: str, asof: date, suffix: str) -> Path:
    """Berechnet den ``asof``-versionierten Ablagepfad einer Rohdatei.

    Legt ``data/raw/<source>/<series_key>/<asof>.<suffix>`` an und stellt sicher,
    dass das Elternverzeichnis existiert.

    :param source: Quellenkuerzel, z. B. ``eurostat``.
    :param series_key: Stabiler Reihen-/Serien-Schluessel (Ordnername).
    :param asof: Abrufdatum (Versionsstand der Rohdatei).
    :param suffix: Dateiendung ohne Punkt, z. B. ``json`` oder ``csv``.
    :return: Vollstaendiger Pfad zur Rohdatei.
    """
    directory = Path("data") / "raw" / source / series_key
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{asof.isoformat()}.{suffix}"


def latest_raw_file(source: str, series_key: str, suffix: str) -> Path | None:
    """Ermittelt die neueste (juengste ``asof``) Rohdatei einer Reihe.

    :param source: Quellenkuerzel, z. B. ``eurostat``.
    :param series_key: Stabiler Reihen-/Serien-Schluessel (Ordnername).
    :param suffix: Dateiendung ohne Punkt, z. B. ``json``.
    :return: Pfad zur juengsten Datei oder ``None``, wenn keine existiert.
    """
    directory = Path("data") / "raw" / source / series_key
    if not directory.exists():
        return None
    files = sorted(directory.glob(f"*.{suffix}"))
    return files[-1] if files else None
