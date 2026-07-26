"""CLI-Einstieg der Pipeline.

Beispiel::

    python pipeline/run.py --source eurostat              # Extract + Build
    python pipeline/run.py --source eurostat --no-extract  # nur Build (aus vorhandenem raw)

Der Extract-Schritt benoetigt Netzzugriff auf die Quelle. In der lokalen
Entwicklung ohne Netzzugriff kann mit ``--no-extract`` gegen bereits abgelegte
Rohdateien gebaut werden.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# Direktaufruf (python pipeline/run.py) legt nur pipeline/ auf sys.path -> Root ergaenzen.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import build as build_module  # noqa: E402
from pipeline.extract import eurostat  # noqa: E402

CONFIG_DIR = REPO_ROOT / "pipeline" / "config"

SOURCES = {"eurostat"}


def run(source: str, *, do_extract: bool, do_build: bool, db_path: Path) -> None:
    """Fuehrt Extract und/oder Build fuer eine Quelle aus.

    :param source: Quellenkuerzel, aktuell nur ``eurostat``.
    :param do_extract: Wenn wahr, Rohdaten von der Quelle abrufen.
    :param do_build: Wenn wahr, das Warehouse aus den Rohdaten bauen.
    :param db_path: Zielpfad der ``warehouse.duckdb``.
    :raises ValueError: Bei unbekannter Quelle.
    """
    if source not in SOURCES:
        raise ValueError(f"Unbekannte Quelle '{source}'. Verfuegbar: {sorted(SOURCES)}")

    config_path = CONFIG_DIR / f"{source}.yml"
    asof = date.today()

    if do_extract:
        written = eurostat.extract(config_path, asof=asof)
        print(f"[extract] {len(written)} Rohdatei(en) fuer '{source}' abgelegt.")

    if do_build:
        config = eurostat.load_config(config_path)
        build_module.build(config, db_path, asof=asof)
        print(f"[build] Warehouse aktualisiert: {db_path}")


def main() -> None:
    """Parst die Kommandozeile und startet den Lauf."""
    parser = argparse.ArgumentParser(description="ETL-Pipeline fuer das Warehouse.")
    parser.add_argument("--source", required=True, help="Quellenkuerzel, z. B. eurostat")
    parser.add_argument(
        "--no-extract", action="store_true", help="Extract ueberspringen (nur bauen)"
    )
    parser.add_argument(
        "--no-build", action="store_true", help="Build ueberspringen (nur extrahieren)"
    )
    parser.add_argument(
        "--db",
        default=str(REPO_ROOT / "warehouse.duckdb"),
        help="Pfad zur DuckDB-Datei (Standard: warehouse.duckdb)",
    )
    args = parser.parse_args()

    run(
        args.source,
        do_extract=not args.no_extract,
        do_build=not args.no_build,
        db_path=Path(args.db),
    )


if __name__ == "__main__":
    main()
