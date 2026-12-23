# ShopPulse — E-Commerce DataOps Platform

> **Contexte du projet (FR)** — Projet de *Pipeline Engineering & DataOps* : conception et
> automatisation d'un pipeline de données e-commerce (collecte, nettoyage, qualité, entrepôt
> décisionnel) avec tableaux de bord interactifs. Le projet est livré **fonctionnel mais
> volontairement non durci** : il sert de base de travail à une équipe cybersécurité qui devra
> l'auditer et le sécuriser. Voir [`SECURITY_HANDOFF.md`](./SECURITY_HANDOFF.md).

ShopPulse is a complete, runnable **Medallion Architecture** (Bronze → Silver → Gold) data
pipeline for a fictional e-commerce platform. It generates realistic multi-source data,
cleanses it with quarantine routing and quality gates, loads a star-schema warehouse, and
serves an interactive dashboard through a FastAPI backend.

This repository is the **Data Engineering handoff**: the pipeline is deliberately shipped in a
*pre-hardening* state. Security findings and a remediation backlog are documented in
[`SECURITY_HANDOFF.md`](./SECURITY_HANDOFF.md).

---

## 1. What this project demonstrates

| Capability | Implementation |
|---|---|
| Synthetic data engineering | Multi-source generator (orders CSV, web events JSONL, products/customers JSON) with controlled anomalies |
| Medallion architecture | Bronze ingestion → Silver cleansing/quarantine → Gold star schema |
| Data quality engineering | Rule-based validation, per-dataset quarantine, quality score and hard pipeline gate |
| Dimensional modeling | `dim_customers`, `dim_products`, `dim_date`, `fact_orders`, `fact_web_events` |
| Analytics engineering | SQL views for daily sales, category performance and web funnel |
| API & BI | FastAPI JSON endpoints + interactive supervision dashboard (embedded CSS/JS, no CDN) |
| Automation | Idempotent pipeline runs, scheduled watcher, Docker Compose stack |
| Testing & CI | 12 unit/integration tests, GitHub Actions pipeline smoke test |
| Security handoff | Intentional weak defaults + documented threat model and backlog |

---

## 2. Architecture

```
                       ┌──────────────────────────────────────────────┐
                       │              data/incoming (landing)         │
                       │  orders_*.csv   events_*.jsonl               │
                       │  products.json  customers.json               │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  BRONZE — raw ingestion + lineage metadata   │
                       │  _ingested_at · _source_file · _row_hash     │
                       │  data/bronze/*.csv                           │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  SILVER — cleanse · validate · deduplicate   │
                       │  referential integrity · ISO timestamps      │
                       │  data/silver/*.csv                           │
                       │  data/silver/quarantine/*.csv (+reason)      │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  QUALITY GATE — score + quarantine thresholds│
                       │  halt pipeline if score < 80 or rate > 35 %  │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  GOLD — SQLite star schema + KPI views       │
                       │  data/gold/ecommerce_dw.db                   │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  FastAPI  (/api/v1/*)  +  Dashboard  (/)     │
                       └──────────────────────────────────────────────┘
```

---

## 3. Repository structure

```
project_jamal/
├── config/
│   └── settings.py              # Central pydantic-settings configuration
├── src/
│   ├── data_generator/          # Synthetic multi-source data + anomaly injection
│   ├── ingestion/               # Bronze layer
│   ├── processing/              # Silver layer + quarantine routing
│   ├── quality/                 # Quality metrics and pipeline gates
│   ├── warehouse/               # Gold star schema + SQL views
│   ├── api/                     # FastAPI backend and embedded dashboard
│   └── orchestration/           # Typer CLI and pipeline runner
├── tests/                       # unittest integration suite (24 tests)
├── docs/GUIDE_SOUTENANCE.md     # French presentation & demo guide
├── docs/ARCHITECTURE_EXPLAINED.md # Architecture & how it works
├── docs/HOW_TO_USE.md           # Setup, run, API and troubleshooting guide
├── data/                        # Runtime artifacts (gitignored)
├── .github/workflows/           # CI pipeline + SecOps TODO block
├── Dockerfile                   # Pre-hardening image (see handoff)
├── docker-compose.yml           # API + scheduler stack
├── Makefile                     # Developer commands
└── SECURITY_HANDOFF.md          # Cybersecurity audit backlog
```

---

## 4. Quickstart

### Option A — Local Python

```bash
python -m pip install -r requirements.txt

# Windows: replace `make <target>` with the commands below
python -m src.orchestration.cli generate --orders 600 --events 1800
python -m src.orchestration.cli run
python -m src.orchestration.cli serve        # http://localhost:8000
```

### Option B — Docker Compose

```bash
docker compose up --build -d
# Dashboard: http://localhost:8000
# Scheduler: runs the pipeline every 60 s in a second container
docker compose down
```

### Make targets

| Command | Description |
|---|---|
| `make install` | Install Python dependencies |
| `make generate` | Generate synthetic orders + web events |
| `make run` | Run Bronze → Silver → Quality → Gold once |
| `make watch` | Run the pipeline every 30 s (Ctrl+C to stop) |
| `make serve` | Start FastAPI + dashboard on port 8000 |
| `make test` | Run the full test suite |
| `make clean` | Delete `data/` and `logs/` |
| `make docker-up` / `make docker-down` | Manage the container stack |

> The dashboard needs data to be meaningful: run `generate` then `run` first.

---

## 5. CLI reference

```bash
python -m src.orchestration.cli --help

generate  --orders INT --events INT   # synthetic data → data/incoming
run                                   # full pipeline (exit code 1 if gate halts)
watch     --interval INT              # continuous automation loop
serve     --host STR --port INT       # API + dashboard
clean                                 # wipe data/ and logs/
```

---

## 6. API reference

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Liveness probe |
| GET | `/api/v1/metrics/quality` | Quality score, per-dataset counts, gate status |
| GET | `/api/v1/analytics/daily-sales` | Revenue/orders per day |
| GET | `/api/v1/analytics/category-performance` | Revenue and units per category |
| GET | `/api/v1/analytics/web-funnel` | Event counts and unique sessions |
| POST | `/api/v1/ingest/orders` | Land an order batch into the incoming zone |
| POST | `/api/v1/pipeline/run` | Trigger a full pipeline run on demand |
| GET | `/` | Interactive BI dashboard |

Example:

```bash
curl -X POST http://localhost:8000/api/v1/ingest/orders \
  -H "Content-Type: application/json" \
  -d '[{"order_id":"ORD-API-1","customer_id":"CUST-0001","product_id":"PROD-101",
        "quantity":2,"unit_price":10.0,"total_amount":20.0}]'

curl -X POST http://localhost:8000/api/v1/pipeline/run
```

> **Security note:** these write/trigger endpoints are protected only by an optional static
> API key that is disabled by default. This is intentional and tracked as SEC-01/02/04 in the
> handoff document.

---

## 7. Warehouse model

**Star schema**

- `dim_products(product_id, title, category, price)`
- `dim_customers(customer_id, full_name, email, country, segment, created_at)`
- `dim_date(date_key, full_date, year, quarter, month, day, day_name)`
- `fact_orders(order_id, date_key, customer_id, product_id, quantity, unit_price,
  total_amount, payment_method, status, order_timestamp)`
- `fact_web_events(event_id, date_key, session_id, customer_id, event_type, product_id, url,
  device, timestamp)`

**Analytical views**

- `v_kpi_daily_sales` — daily revenue, orders, AOV, active customers
- `v_kpi_category_sales` — revenue/units by product category
- `v_kpi_web_funnel` — clickstream event counts and unique sessions

Inspect directly:

```bash
python -c "import sqlite3; c=sqlite3.connect('data/gold/ecommerce_dw.db'); print(c.execute('SELECT * FROM v_kpi_category_sales').fetchall())"
```

---

## 8. Data quality framework

Every Silver record passes deterministic rules; failures are written to
`data/silver/quarantine/quarantined_<domain>.csv` with a `rejection_reason` column.

| Domain | Rules |
|---|---|
| Products | `product_id` present · `price > 0` |
| Customers | `customer_id` present · RFC-like email regex · normalized name/email |
| Orders | `order_id` present and unique · known `customer_id` and `product_id` (referential integrity) · `total_amount > 0` · parseable ISO timestamp |
| Events | `event_id` present · parseable timestamp |

**Gate policy** (`config/settings.py`):

- Overall quality score = `100 − quarantine_rate` must be **≥ 80**
- Per-dataset quarantine rate must be **≤ 35 %**
- On failure, the run stops **before** the Gold refresh and exits with code `1`

Generation injects ~8 % malformed order records plus ~5 % invalid customer emails, so a
healthy run typically lands around 95–98 % quality. This makes the gate demonstrable without
being flaky.

> Trade-off: orders referencing quarantined customers are themselves quarantined to preserve
> star-schema integrity. A production design might instead keep the sale with an “unknown
> customer” dimension member — discussed as an extension.

---

## 9. Tests & CI

```bash
python -m unittest discover -s tests -v
```

The suite covers the generator, Bronze ingestion, Silver rules and quarantine, the quality
gate, star-schema loading, idempotency, API health, dashboard rendering, order ingestion and
the empty-data gate, the per-dataset quality threshold and concurrent analytics reads
(24 tests). The mandatory-features suite adds contracts, retry, a real
process-killing timeout, checkpoint/resume, streaming landing into the pipeline, SQL and
API ingestion, UPSERT, ELT, backfill and the supervision endpoint. CI (`.github/workflows/dataops-ci.yml`) runs the tests
plus a pipeline smoke run on every push/PR.

---

## 10. Automation

- `watch --interval N` re-runs the full pipeline on a fixed interval.
- The Compose stack runs the API and a separate scheduler container sharing `./data`.
- Runs are idempotent at the warehouse level: Gold is rebuilt from the current Silver
  snapshots, so repeated runs converge to the same state.
- Bronze re-reads every landing file each run (simple, deterministic; not incremental). See
  limitations.

---

## 11. Cybersecurity handoff (summary)

The platform is **functional but intentionally pre-hardening**. Documented findings include:

- Default/disabled authentication and a static shared API key
- Unauthenticated read, ingestion and pipeline-trigger endpoints (no rate limiting)
- Committed development secrets and unused admin/JWT configuration
- Plaintext PII in CSV/SQLite, no retention policy
- Root container, unpinned base image, no TLS, no CSP headers on the dashboard
- No SAST/dependency/container scanning in CI

Full evidence, impact, remediation guidance and acceptance criteria:
[**`SECURITY_HANDOFF.md`**](./SECURITY_HANDOFF.md).

**Reading path.** Start with [**`ARCHITECTURE_EXPLAINED.md`**](./docs/ARCHITECTURE_EXPLAINED.md)
for the architecture and data flow, then use [**`HOW_TO_USE.md`**](./docs/HOW_TO_USE.md) to run,
inspect and query every layer. The full vulnerability register is in
[**`SECURITY_HANDOFF.md`**](./SECURITY_HANDOFF.md).

> Do **not** deploy this stack on a public network as-is.

---

## 12. Design decisions & limitations

| Decision | Why | Limitation |
|---|---|---|
| CSV snapshots instead of Parquet | Zero native dependencies; runs anywhere | No columnar pushdown, no schema evolution |
| SQLite warehouse | Simple, portable, inspectable | Single writer; not concurrent at scale |
| In-process watcher + reliability layer | Keeps the deliverable self-contained | Retry, timeout, checkpoint/resume and backfill are implemented locally; no distributed DAG scheduler |
| Full re-ingestion each run | Deterministic and idempotent | Does not scale to large volumes |
| Embedded HTML dashboard | No Node build step, no CDN dependency | No CSP headers (documented risk) |
| Intentional weak security defaults | Required for the cyber handoff | Must not reach production |

Natural extensions: incremental watermarks, SCD Type 2 customers, Parquet/DuckDB storage,
orchestrator (Airflow/Dagster/Prefect) and Prometheus metrics.

---

## 13. Team

Data Engineering duo project — *Pipeline Engineering & DataOps*.
Cybersecurity cohort: your mission starts in [`SECURITY_HANDOFF.md`](./SECURITY_HANDOFF.md).


---

## 14. Cahier des charges — fonctionnalites obligatoires et demonstrations

Toutes les fonctionnalites demandees sont implementees et demontrables par
une commande.

**Fichiers fournis et donnees simulees.** Le pipeline travaille a partir des
fichiers deposes dans la zone d'arrivee `data/incoming` : un fichier CSV de
commandes (`orders_*.csv`) et un fichier plat d'evenements
(`events_*.jsonl`), au schema des contrats (`src/contracts.py`). Si
l'enseignant fournit ses propres fichiers, il suffit de les deposer dans
`data/incoming` sous ces noms : ils seront traites tels quels, sans passer
par le generateur. A defaut de fichiers fournis, la commande `generate`
simule ces memes fichiers (avec anomalies controlees : doublons, emails
invalides, montants negatifs, references inconnues) pour demontrer contrats,
quarantaine et porte qualite, comme le demande la simulation du cahier des
charges.

Sequence complete de demonstration :

```bash
python -m src.orchestration.cli clean
python -m src.orchestration.cli generate --orders 600 --events 1800
python -m src.orchestration.cli run --fail-at silver --retries 0   # panne simulee
python -m src.orchestration.cli run --resume                      # reprise checkpoint
python -m src.orchestration.cli demo-reliability                  # retry + timeout
python -m src.orchestration.cli stream --events 20 --interval 0.2 # streaming
python -m src.orchestration.cli contracts                         # contrats entre taches
python -m src.orchestration.cli demo-upsert                       # UPSERT sans doublon
python -m src.orchestration.cli ingest-sql --init                 # ingestion SQL source
python -m src.orchestration.cli serve --host 127.0.0.1 --port 8000  # terminal 1
python -m src.orchestration.cli ingest-api                        # terminal 2, GET API
python -m src.orchestration.cli run                               # integration finale
python -m src.orchestration.cli run-elt                           # chemin ELT (SQL), apres le run final
python -m src.orchestration.cli backfill --from 2026-12-20 --to 2026-12-22  # adapter aux 3 derniers jours generes
python -m unittest discover -s tests -v                           # 24 tests
```

| Fonctionnalite | Implementation | Demonstration |
|---|---|---|
| Batch | Lots de fichiers CSV/JSON/JSONL, pipeline complet | `generate` puis `run` |
| Streaming | Producteur evenement par evenement + consommateur incremental avec offset ; les evenements valides atterrissent dans `data/incoming/events_stream_*.jsonl` et rejoignent Bronze -> Silver -> Gold au run suivant | `stream` puis `run` (fact_web_events augmente) |
| Decouplage | Zone d'arrivee `data/incoming`, CSV commandes (`orders_*.csv`) + fichier plat JSONL evenements (`events_*.jsonl`) | depot de fichiers / `ingest-api` |
| Contrats entre taches | Schemas versionnes `src/contracts.py`, verifies avant Silver, quarantaine motivee | `contracts` + logs `CONTRAT ...` |
| Idempotence | Snapshots Silver reecrits, Gold reconstruit en transaction, UPSERT | relancer `run`, comptages inchanges |
| Reprise apres panne | Checkpoint JSON par etape, `--fail-at` + `--resume` | panne Silver puis reprise |
| ETL et ELT | ETL Python Silver->Gold ; ELT staging brut + transformation SQL | `run` puis `run-elt`, comptages egaux |
| Ingestion API | Reception `POST /ingest/orders` et recuperation `GET` par client | `ingest-api` |
| Ingestion SQL | Base source SQLite, `SELECT` incremental avec etat du dernier id | `ingest-sql --init`, puis `ingest-sql` (0 nouvelle ligne) |
| UPSERT | `INSERT ... ON CONFLICT DO UPDATE` dimensions et faits | `demo-upsert` (1 seule ligne) |
| Journalisation | `logs/pipeline.log` structure : etapes, tentatives, erreurs, reprise | consulter le fichier apres les demos |
| Planification | `watch` (30 s) et conteneur planificateur Docker (60 s) | `watch --interval 30` |
| Retry / Timeout / Backfill | Chaque etape tourne en processus separe (`step_runner`) : retry avec tentatives, timeout qui termine reellement le processus a la limite ; retraitement par dates | `demo-reliability` (tache de 5 s coupee a 0,5 s, temps mesure affiche), `backfill --from ... --to ...` |


### Interface de supervision

Le tableau de bord (`serve`, http://127.0.0.1:8000) presente sur un seul ecran le
parcours des donnees (incoming -> Bronze -> Silver -> Qualite -> Gold -> dashboard),
les indicateurs Gold, l'audit qualite avec les motifs de quarantaine, l'etat des
operations (checkpoint de reprise, ELT, streaming, fichiers en zone d'arrivee), les
dernieres lignes du journal `logs/pipeline.log` et la grille des fonctionnalites du
cahier des charges avec leur commande de demonstration. Il est alimente par
`GET /api/v1/pipeline/status` et ne depend d'aucun CDN : CSS et JavaScript sont
integres a la page.
