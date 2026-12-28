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
| `prune_releases.sh` | Prunes old `warehouse.<STAMP>.duckdb` releases after a switch |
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

### When a source fails

The ETL builds every source, even if one fails. It publishes the result and then
marks the run as failed, so GitHub reports it. The failed source keeps the values of
the active release: the ETL downloads that release and rebuilds the successful sources
on top of it. `/health` shows the older date for the failed source. Three cases differ:

- There is no release yet: the first one goes out without the failed source.
- Only R2 is configured, no VPS: the Parquet export lacks the failed source.
- Every source fails, or the active release cannot be fetched or rebuilt: nothing is
  published.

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

After a successful symlink switch, the ETL pipes `deploy/prune_releases.sh`
over SSH to remove older versioned files. It keeps the five newest
`warehouse.<STAMP>.duckdb` regular files (14-digit UTC stamp) and always keeps
the active release and the release immediately before it, so the rollback above
stays usable even when the active release is older than the five newest. Files
that do not match that pattern are never deleted, and nothing is deleted if the
switch fails or if `warehouse.duckdb` does not point to a recognized release
file.

## Noch zu erledigen (Betrieb, benoetigt Infrastruktur/Secrets)

- VPS provisionieren (Hetzner CX22), SSH haerten, Firewall, unbeaufsichtigte
  Sicherheitsupdates.
- GitHub-Secrets setzen: `DESTATIS_USER`/`DESTATIS_PASS`, `BA_API_KEY`,
  `R2_*`, `SSH_DEPLOY_KEY` (auf `DEPLOY_PATH` beschraenkt, rotiert),
  `DEPLOY_HOST`, `DEPLOY_PATH`.
- Externen Uptime-Monitor auf `/health` mit Freshness-Alarm einrichten
  (> 100 % Intervallueberschreitung je Quelle).
- Frontend (Next.js) auf Cloudflare Pages (separates Epic).
