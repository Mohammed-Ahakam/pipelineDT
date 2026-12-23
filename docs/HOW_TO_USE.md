# ShopPulse — How to Use Guide

**Audience:** Cybersecurity cohort & reviewers  
**Purpose:** Quick, practical instructions to install, run, inspect, test, and reset ShopPulse.  
**Architecture details:** See [`ARCHITECTURE_EXPLAINED.md`](./ARCHITECTURE_EXPLAINED.md).

---

## 1. Prerequisites

- **Python 3.11+** and `pip` (tested up to Python 3.14)
- **Port `8000`** available for FastAPI / Dashboard
- **Optional:** Docker Desktop (if running the containerized stack)

All commands below must be run from the **repository root** (`project_jamal/`).

---

## 2. Option A — Run Locally with Python (Recommended)

### Step 1: Create a virtual environment and install dependencies
```powershell
# Windows PowerShell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```
```bash
# macOS / Linux
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Step 2: Generate synthetic data
```bash
python -m src.orchestration.cli generate --orders 600 --events 1800
```
Creates `products.json`, `customers.json`, `orders_*.csv`, and `events_*.jsonl` inside `data/incoming/`.

### Step 3: Run the pipeline (Bronze → Silver → Quality Gate → Gold)
```bash
python -m src.orchestration.cli run
```
- Prints counts per stage and the **Dataset Quality** table.
- Because the generator injects ~8% order anomalies and ~5% bad emails, a normal run scores around **95–98%** and prints `Gate: PASSED` (exit code `0`).
- If the quality score drops below `80` or any dataset exceeds `35%` quarantine, the pipeline halts **before** updating Gold and exits with code `1`.

### Step 4: Start the API & Dashboard
```bash
python -m src.orchestration.cli serve --host 0.0.0.0 --port 8000
```
Open **`http://localhost:8000`** in your browser for the interactive dashboard, or **`http://localhost:8000/docs`** for Swagger UI.

> **Note:** On `Ctrl+C`, stop `serve` when done. Make sure you run `generate` and `run` before opening the dashboard, otherwise KPIs show `0`.

---

## 3. Option B — Run with Docker Compose

```bash
docker compose up --build -d    # Starts API (:8000) + 60s scheduler container
docker compose logs -f          # Watch logs (Ctrl+C to detach)
docker compose down             # Stop both containers
```
- `shoppulse-dataops-api` automatically seeds data, runs the pipeline once, and starts Uvicorn on port `8000`.
- `shoppulse-dataops-scheduler` runs `watch --interval 60` against the shared `./data` bind mount.

---

## 4. Inspecting the Outputs

After running `generate` + `run`, inspect each Medallion layer directly:

| Layer | Location | What to look for |
|---|---|---|
| **Incoming** | `data/incoming/` | Raw JSON, CSV, and JSONL source files |
| **Bronze** | `data/bronze/bronze_*.csv` | Exact raw rows + `_ingested_at`, `_source_file`, `_row_hash` |
| **Silver** | `data/silver/silver_*.csv` | Cleaned, deduplicated valid records |
| **Quarantine** | `data/silver/quarantine/quarantined_*.csv` | Rejected rows + `rejection_reason` column |
| **Gold** | `data/gold/ecommerce_dw.db` | SQLite star schema (`dim_*`, `fact_*`, `v_kpi_*`) |

Quick SQLite check from terminal:
```bash
python -c "import sqlite3; c=sqlite3.connect('data/gold/ecommerce_dw.db'); print(c.execute('SELECT * FROM v_kpi_category_sales').fetchall())"
```

---

## 5. Using the API & CLI

### CLI Commands
```bash
python -m src.orchestration.cli --help
python -m src.orchestration.cli generate --orders 600 --events 1800
python -m src.orchestration.cli run
python -m src.orchestration.cli watch --interval 30   # Continuous loop (Ctrl+C to stop)
python -m src.orchestration.cli serve --port 8000
python -m src.orchestration.cli clean                 # Deletes data/ and logs/
```
*(If `make` is installed: `make install`, `make generate`, `make run`, `make watch`, `make serve`, `make test`, `make clean`, `make docker-up`, `make docker-down`.)*

### API Endpoints (`http://localhost:8000`)

Read endpoints:
```bash
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/metrics/quality
curl http://localhost:8000/api/v1/analytics/daily-sales
curl http://localhost:8000/api/v1/analytics/category-performance
curl http://localhost:8000/api/v1/analytics/web-funnel
```

Ingest a batch of orders and trigger a pipeline run (Windows PowerShell users: use `curl.exe` instead of `curl`):
```bash
curl -X POST http://localhost:8000/api/v1/ingest/orders \
  -H "Content-Type: application/json" \
  -d '[{"order_id":"ORD-API-1","customer_id":"CUST-0001","product_id":"PROD-101","quantity":2,"unit_price":10.0,"total_amount":20.0}]'

curl -X POST http://localhost:8000/api/v1/pipeline/run
```
> By default `REQUIRE_INGEST_AUTH=false`. If set to `true`, pass `-H "X-API-Key: <key>"` on `POST` requests.

---

## 6. Testing, Linting & Resetting

### Run the 12 automated tests
```bash
python -m unittest discover -s tests -v
```
Expected: `Ran 12 tests ... OK`.

### Run the linter (if `ruff` is installed)
```bash
python -m ruff check src config tests
```

### Reset to a clean state
```bash
python -m src.orchestration.cli clean
python -m src.orchestration.cli generate --orders 600 --events 1800
python -m src.orchestration.cli run
```

---

## 7. Quick Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'src'` | Not in repo root | `cd` into `project_jamal` before running `python -m ...` |
| Dashboard shows `--` or `0` | Pipeline hasn't run yet | Run `generate` then `run`, then refresh the browser |
| `Address already in use` on port `8000` | Another server is running | Use `serve --port 8001` or stop the other process |
| `Pipeline halted by quality gate` | Score `< 80` or domain `> 35%` bad | Check `data/silver/quarantine/`, `clean`, and `generate` fresh data |
| `database is locked` in SQLite | Two pipeline runs overlapped | Stop `watch` or avoid concurrent `POST /api/v1/pipeline/run` calls |
| PowerShell `curl` syntax errors | `curl` aliases `Invoke-WebRequest` | Use `curl.exe` instead of `curl` |
