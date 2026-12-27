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

### Release switch and rollback

The ETL (GitHub Actions, see the workflow) uploads each build with `rsync` as
`warehouse.<STAMP>.duckdb` (UTC timestamp) into the data directory
(`DEPLOY_PATH` in the workflow, `WAREHOUSE_DIR` for Compose). Set `DEPLOY_PATH` to
an absolute path; a leading `~` is not expanded and stops the deploy before the
switch. The ETL then points the `warehouse.duckdb` symlink at that file:

```bash
cd "$DEPLOY_PATH" && ln -sfn "warehouse.<STAMP>.duckdb" warehouse.duckdb
```

The link target is a bare file name on purpose: the directory is mounted at
`/data` inside the API container, where a host path would not exist. Because
the directory (not the individual file) is mounted and `deploy/app.py` opens
`WAREHOUSE_DB` read-only on each request, no API restart or `docker compose up`
is needed after a release switch or rollback.

Roll back to the versioned file before the active one (run on the VPS):

```bash
cd "${WAREHOUSE_DIR:-/srv/german-economy/data}" && ln -sfn "$(ls warehouse.*.duckdb | grep -B1 -Fx "$(readlink warehouse.duckdb)" | head -n 1)" warehouse.duckdb
```

Each further run steps back one more release; on the oldest one it changes
nothing. `readlink warehouse.duckdb` shows the active release. The next ETL run
switches to its new build again.

## Noch zu erledigen (Betrieb, benoetigt Infrastruktur/Secrets)

- VPS provisionieren (Hetzner CX22), SSH haerten, Firewall, unbeaufsichtigte
  Sicherheitsupdates.
- GitHub-Secrets setzen: `DESTATIS_USER`/`DESTATIS_PASS`, `BA_API_KEY`,
  `R2_*`, `SSH_DEPLOY_KEY` (auf `DEPLOY_PATH` beschraenkt, rotiert),
  `DEPLOY_HOST`, `DEPLOY_PATH`.
- Externen Uptime-Monitor auf `/health` mit Freshness-Alarm einrichten
  (> 100 % Intervallueberschreitung je Quelle).
- Frontend (Next.js) auf Cloudflare Pages (separates Epic).
