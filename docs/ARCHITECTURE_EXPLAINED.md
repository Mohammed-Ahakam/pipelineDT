# ShopPulse — Architecture & How It Works

**Audience:** Cybersecurity cohort (and anyone onboarding to the codebase)  
**Purpose:** Explain every component of the ShopPulse E-Commerce DataOps platform, how data flows end-to-end, and where the security boundaries sit.  
**Related docs:** [`HOW_TO_USE.md`](./HOW_TO_USE.md) (commands & usage) · [`../SECURITY_HANDOFF.md`](../SECURITY_HANDOFF.md) (full vulnerability register `SEC-01`–`SEC-13`)

---

## 1. What ShopPulse Is

ShopPulse is an automated **Medallion Architecture** (`Bronze → Silver → Gold`) data pipeline for a fictional e-commerce platform, built as a Data Engineering deliverable. It is **fully functional** and **intentionally pre-hardening**: the cybersecurity team's job is to audit and secure it without breaking the pipeline behavior or its 12 tests.

At a high level, the system does five things:
1. **Collects** synthetic e-commerce batches (or API-submitted orders) in a landing zone.
2. **Ingests (Bronze)** raw files without altering business fields, adding lineage metadata.
3. **Cleans & Validates (Silver)** records, routing invalid rows to quarantine with a rejection reason.
4. **Gates & Models (Quality Gate → Gold)** clean data into a SQLite star schema with KPI views.
5. **Serves** analytics and quality metrics through a FastAPI backend and an interactive dashboard.

---

## 2. End-to-End Architecture

```
  [Synthetic Generator]        [POST /api/v1/ingest/orders]
            \                               /
             v                             v
      data/incoming/  (products.json, customers.json, orders_*.csv, events_*.jsonl)
             |
             v  1. Bronze (src/ingestion/bronze.py)
      data/bronze/    (raw CSVs + _ingested_at, _source_file, _row_hash)
             |
             v  2. Silver (src/processing/silver.py)
      data/silver/    (validated CSVs)  +  data/silver/quarantine/ (rejected + reason)
             |
             v  3. Quality Gate (src/quality/quality.py)
      Passes if: rows > 0 AND global score >= 80 AND every dataset quarantine <= 35%
             | (if FAILED -> halt with exit code 1, Gold is NOT updated)
             v  4. Gold (src/warehouse/gold.py)
      data/gold/ecommerce_dw.db  (SQLite Star Schema + 3 KPI views)
             |
             v  5. Serve (src/api/app.py)
      FastAPI JSON API (/api/v1/*)  +  Dashboard UI (GET /)
```

---

## 3. Repository Map

| Path | Role |
|---|---|
| `config/settings.py` | Central `pydantic-settings` config (paths, auth defaults, gate thresholds, watch interval) |
| `src/data_generator/generator.py` | Generates products, customers, orders (~8% anomalies), and web events |
| `src/ingestion/bronze.py` | Bronze layer: reads `data/incoming/`, appends lineage metadata, writes `data/bronze/*.csv` |
| `src/processing/silver.py` | Silver layer: cleans, deduplicates, checks referential integrity, routes bad rows to quarantine |
| `src/quality/quality.py` | Computes per-dataset & global quality metrics; enforces the blocking gate |
| `src/warehouse/gold.py` | Rebuilds SQLite star schema (`dim_*`, `fact_*`) and 3 analytical KPI views |
| `src/api/app.py` | FastAPI server: health, quality, analytics, order ingestion, pipeline trigger, HTML dashboard |
| `src/orchestration/cli.py` | Typer CLI (`generate`, `run`, `watch`, `serve`, `clean`) + `run_pipeline()` orchestrator |
| `tests/test_pipeline.py` | 12 end-to-end `unittest` checks covering all layers, gate edge cases, and API routes |
| `Dockerfile`, `docker-compose.yml` | Two-container stack (`shoppulse-app` API + `pipeline-scheduler` watcher) sharing `./data` |
| `.github/workflows/dataops-ci.yml` | CI workflow: runs unit tests, pipeline smoke test, and Gold table count check |

---

## 4. How Each Stage Works

### 4.1 Data Sources & Landing (`data/incoming/`)
`ECommerceDataGenerator` (`src/data_generator/generator.py`) creates four source files:
- **`products.json`** — 20 products (`PROD-101`..`PROD-120`) across 4 categories (*Electronics, Fashion, Home & Kitchen, Sports & Outdoors*).
- **`customers.json`** — 60 customers (`CUST-0001`..`CUST-0060`) with ~5% malformed emails injected intentionally.
- **`orders_<timestamp>.csv`** — transactional orders (default CLI: 500; `make generate`: 600) with ~8% controlled anomalies: negative `total_amount`, `null` `customer_id`, duplicate `order_id`, or unparseable `order_timestamp`.
- **`events_<timestamp>.jsonl`** — web clickstream events (`page_view`, `search`, `view_item`, `add_to_cart`, `checkout`, `purchase`), ~15% anonymous (`customer_id = null`).

External batches can also land as `orders_api_<timestamp>.csv` via `POST /api/v1/ingest/orders`.

### 4.2 Bronze Layer (`src/ingestion/bronze.py`)
`BronzeIngestionEngine` reads all matching files from `data/incoming/` (`products.json`, `customers.json`, `orders_*.csv`, `events_*.jsonl`) on every run:
- **No business mutation:** original values are kept intact as raw evidence.
- **Lineage columns added to every row:**
  - `_ingested_at`: UTC ISO-8601 timestamp
  - `_source_file`: source filename
  - `_row_hash`: first 16 hex characters of SHA-256 over the sorted JSON record
- **Output:** `data/bronze/bronze_{products,customers,orders,events}.csv` (overwritten each run).

### 4.3 Silver Layer & Quarantine (`src/processing/silver.py`)
`SilverProcessor` runs domains in dependency order (**Products → Customers → Orders → Events**) and enforces deterministic rules:

| Dataset | Validation & Cleansing Rules |
|---|---|
| **Products** | `product_id` non-empty; `price > 0`; trims `title` and `category` |
| **Customers** | `customer_id` non-empty; email matches `^[^@\s]+@[^@\s]+\.[^@\s]+$`; title-cases `full_name`, lowercases `email` |
| **Orders** | `order_id` non-empty & unique; `customer_id` exists in `silver_customers.csv`; `product_id` exists in `silver_products.csv`; `total_amount > 0`; parseable ISO `order_timestamp` |
| **Events** | `event_id` non-empty; `timestamp` present & parseable ISO format |

- **Valid rows** overwrite `data/silver/silver_<domain>.csv` (snapshot semantics).
- **Rejected rows** are written to `data/silver/quarantine/quarantined_<domain>.csv` with an extra `rejection_reason` column.
- *Design note:* Orders referencing a quarantined customer are also quarantined (`Unknown customer_id (referential integrity)`) so `fact_orders` never has orphan foreign keys.

### 4.4 Data Quality Gate (`src/quality/quality.py`)
`DataQualityEngine` counts rows in `silver_*.csv` and `quarantined_*.csv` across all 4 datasets:
- **Per-dataset quarantine rate:** `quarantined / (valid + quarantined) * 100` — dataset status is `PASS` if `<= 35%` (`MAX_QUARANTINE_RATE = 0.35`).
- **Overall quality score:** `100 - (total_quarantined / total_rows * 100)`.
- **Gate passes only if all three hold:**
  1. `total_rows > 0` (empty runs fail)
  2. `overall_quality_score >= 80.0` (`MIN_QUALITY_SCORE`)
  3. All 4 datasets have status `PASS` (`<= 35%` each)
- If the gate **FAILS**, `run_pipeline()` stops **before** touching Gold, and the CLI exits with code `1`.

### 4.5 Gold Data Warehouse (`src/warehouse/gold.py`)
`GoldWarehouseEngine` maintains a SQLite Star Schema at `data/gold/ecommerce_dw.db`. On each passing run, it clears tables inside a single transaction and reloads them from the current Silver snapshots (making reruns **idempotent**):

- **Dimension tables:**
  - `dim_products(product_id PK, title, category, price)`
  - `dim_customers(customer_id PK, full_name, email, country, segment, created_at)`
  - `dim_date(date_key PK, full_date, year, quarter, month, day, day_name)` — auto-populated from timestamps (`YYYYMMDD`)
- **Fact tables:**
  - `fact_orders(order_id PK, date_key FK, customer_id FK, product_id FK, quantity, unit_price, total_amount, payment_method, status, order_timestamp)`
  - `fact_web_events(event_id PK, date_key FK, session_id, customer_id, event_type, product_id, url, device, timestamp)`
- **Analytical SQL views:**
  - `v_kpi_daily_sales` — daily `total_orders`, `total_revenue`, `avg_order_value`, `active_customers`
  - `v_kpi_category_sales` — per-category `total_orders`, `total_units_sold`, `total_revenue`
  - `v_kpi_web_funnel` — per-`event_type` `event_count` and `unique_sessions`

### 4.6 API & Interactive Dashboard (`src/api/app.py`)
FastAPI exposes 8 endpoints on port `8000` (using per-request SQLite connections with `check_same_thread=False` for concurrent reads):

| Method | Route | Behavior |
|---|---|---|
| `GET` | `/api/v1/health` | Returns `{"status": "healthy", "environment": ...}` |
| `GET` | `/api/v1/metrics/quality` | Runs `DataQualityEngine().run_checks()` on current Silver files |
| `GET` | `/api/v1/analytics/daily-sales` | Queries `v_kpi_daily_sales` |
| `GET` | `/api/v1/analytics/category-performance` | Queries `v_kpi_category_sales` |
| `GET` | `/api/v1/analytics/web-funnel` | Queries `v_kpi_web_funnel` |
| `POST` | `/api/v1/ingest/orders` | Validates `List[OrderPayload]` and writes `orders_api_*.csv` into `data/incoming/` |
| `POST` | `/api/v1/pipeline/run` | Synchronously executes `run_pipeline()` (`Bronze → Silver → Gate → Gold`) |
| `GET` | `/` | Serves embedded HTML dashboard (Tailwind + Chart.js via CDN; fetches the 4 GET routes via `Promise.all`) |

### 4.7 Automation & Configuration
- **CLI (`src/orchestration/cli.py`):** `generate`, `run`, `watch --interval N`, `serve`, `clean`.
- **Docker Compose (`docker-compose.yml`):**
  - `shoppulse-app`: on startup, generates 600 orders + 1800 events, runs the pipeline, and starts Uvicorn on `0.0.0.0:8000`.
  - `pipeline-scheduler`: waits until `shoppulse-app` is healthy, then runs `watch --interval 60` against the shared `./data` volume.
- **Settings (`config/settings.py`):** loads overrides from `.env` or environment variables (`APP_*`, `*_DIR`, `GOLD_DB_PATH`, `MIN_QUALITY_SCORE`, `MAX_QUARANTINE_RATE`, `REQUIRE_INGEST_AUTH`, `INGEST_API_KEY`, `JWT_SECRET`, `ADMIN_USER`, `ADMIN_PASSWORD`).

---

## 5. Security Surface Summary (For the Cyber Team)

ShopPulse is **not** hardened. The intentional gaps documented in [`../SECURITY_HANDOFF.md`](../SECURITY_HANDOFF.md) fall into four areas:

1. **Identity & Secrets (`SEC-01`, `SEC-02`, `SEC-03`, `SEC-13`):** Read/analytics routes have no authentication; write routes use an optional static `X-API-Key` disabled by default (`REQUIRE_INGEST_AUTH=false`); dev secrets and unused `JWT_SECRET` / `ADMIN_*` settings are committed in `.env.example`, `docker-compose.yml`, and `config/settings.py`.
2. **Input, Integrity & DoS (`SEC-04`, `SEC-05`, `SEC-11`, `SEC-12`):** `POST /api/v1/pipeline/run` executes synchronously with no auth, lock, or rate limit (can collide with `watch`); `OrderPayload` lacks numeric bounds (`quantity <= 0`, `inf`/`nan`), enums, batch caps, idempotency, and CSV formula-injection neutralization; Bronze loads unbounded files from `data/incoming/`.
3. **Data & Platform (`SEC-06`, `SEC-07`, `SEC-08`):** Customer PII (`full_name`, `email`) is stored in plaintext across Silver CSVs, quarantine CSVs, and SQLite; Docker runs as `root` over plain HTTP with no resource limits; the dashboard loads Tailwind/Chart.js from public CDNs with no SRI or CSP headers.
4. **Detection & CI (`SEC-09`, `SEC-10`):** No structured audit logs or failed-auth alerts; SQLite read errors silently return `[]`; CI has no secret scanning, SAST, dependency audit, or container scan.

**Rule of engagement:** Keep `python -m unittest discover -s tests -v` green and preserve the Medallion/Quality Gate semantics while hardening the platform.
