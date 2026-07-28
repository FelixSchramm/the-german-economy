# deploy/ — Serving & Betrieb (ADR-0004)

Serving-Schicht des Projekts: eine FastAPI-App liest die ausgelieferte
`warehouse.duckdb` **read-only** vom VPS-Volume; Caddy terminiert TLS. Aufbau und
Betrieb sind in [`../docs/adr/0004-vps-deployment-und-github-actions-etl.md`](../docs/adr/0004-vps-deployment-und-github-actions-etl.md)
festgelegt. Der Build/Deploy laeuft ueber [`../.github/workflows/etl.yml`](../.github/workflows/etl.yml).

## Bestandteile

| Datei | Zweck |
|-------|-------|
| `health.py` | Freshness-/Health-Berechnung (ohne Web-Framework testbar) |
| `app.py` | FastAPI-App: `/health`, `/indicators`, `/series/{id}` |
| `Dockerfile` | Image der Serving-API (uvicorn) |
| `docker-compose.yml` | Stack aus API + Caddy fuer den VPS |
| `Caddyfile` | TLS + Reverse Proxy (Domain via `DOMAIN`) |
| `requirements.txt` | Laufzeit-Abhaengigkeiten der API |

## Endpunkte

- `GET /health` — `data_version`, letzter Stand **je Quelle** und DB-Status
  (Grundlage fuer den externen Freshness-Alarm, ADR-0004).
- `GET /indicators` — Liste der Indikatoren mit Metadaten (`dim_indicator`).
- `GET /series/{indicator_id}` — Zeitreihe (letzter Stand je Periode).

## Lokal starten

```bash
# Warehouse zuvor bauen (siehe pipeline/README.md), dann:
WAREHOUSE_DB=./warehouse.duckdb \
  uv run --with fastapi --with 'uvicorn[standard]' \
  uvicorn deploy.app:app --reload
```

## Auf dem VPS (Skizze, ADR-0004)

```bash
export DOMAIN=api.example.org
export WAREHOUSE_DIR=/srv/german-economy/data
docker compose -f deploy/docker-compose.yml up -d
```

Die ETL (GitHub Actions) laedt die neue `warehouse.duckdb` per `rsync` unter
versioniertem Namen hoch, legt den Symlink atomar um und laedt die API neu
(Symlink-Swap). Details im Workflow.

## Noch zu erledigen (Betrieb, benoetigt Infrastruktur/Secrets)

- VPS provisionieren (Hetzner CX22), SSH haerten, Firewall, unbeaufsichtigte
  Sicherheitsupdates.
- GitHub-Secrets setzen: `DESTATIS_USER`/`DESTATIS_PASS`, `BA_API_KEY`,
  `R2_*`, `SSH_DEPLOY_KEY` (auf `DEPLOY_PATH` beschraenkt, rotiert),
  `DEPLOY_HOST`, `DEPLOY_PATH`.
- Externen Uptime-Monitor auf `/health` mit Freshness-Alarm einrichten
  (> 100 % Intervallueberschreitung je Quelle).
- Frontend (Next.js) auf Cloudflare Pages (separates Epic).
