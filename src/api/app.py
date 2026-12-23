"""ShopPulse DataOps API & Interactive Dashboard."""

from __future__ import annotations

import logging
from contextlib import closing
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from config.settings import settings
from src.api.dashboard import DASHBOARD_HTML
from src.quality.quality import DataQualityEngine

logger = logging.getLogger("shoppulse.api")

app = FastAPI(
    title=settings.app_name,
    description="DataOps API exposing warehouse analytics and data quality metrics.",
    version="1.0.0",
)

settings.ensure_directories()


def get_db():
    # FastAPI may run the dependency and the sync endpoint in different
    # threadpool workers; each request owns its connection, so disabling the
    # same-thread check is safe and prevents intermittent "SQLite objects
    # created in a thread..." errors under concurrent dashboard requests.
    conn = sqlite3.connect(str(settings.gold_db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# ----------------------------------------------------------------------
# Intentional pre-hardening auth hook (see SECURITY_HANDOFF.md)
# ----------------------------------------------------------------------
def verify_api_key(x_api_key: str | None = Header(default=None)) -> str | None:
    """Weak dev-mode API key guard left intentionally for the SecOps handoff."""
    if settings.require_ingest_auth:
        if x_api_key != settings.ingest_api_key:
            raise HTTPException(status_code=403, detail="Invalid API key")
    return x_api_key


# ----------------------------------------------------------------------
# API endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/health", tags=["ops"])
def health_check() -> Dict[str, Any]:
    return {"status": "healthy", "environment": settings.app_env}


@app.get("/api/v1/metrics/quality", tags=["quality"])
def get_quality_metrics() -> Dict[str, Any]:
    try:
        return DataQualityEngine().run_checks()
    except Exception as exc:  # pragma: no cover - defensive
        return {"error": str(exc), "message": "No data processed yet."}


@app.get("/api/v1/analytics/daily-sales", tags=["analytics"])
def get_daily_sales(db: sqlite3.Connection = Depends(get_db)) -> List[Dict[str, Any]]:
    try:
        rows = db.execute("SELECT * FROM v_kpi_daily_sales").fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.warning("daily-sales query failed: %s", exc)
        return []


@app.get("/api/v1/analytics/category-performance", tags=["analytics"])
def get_category_performance(
    db: sqlite3.Connection = Depends(get_db),
) -> List[Dict[str, Any]]:
    try:
        rows = db.execute("SELECT * FROM v_kpi_category_sales").fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.warning("category-performance query failed: %s", exc)
        return []


@app.get("/api/v1/analytics/web-funnel", tags=["analytics"])
def get_web_funnel(db: sqlite3.Connection = Depends(get_db)) -> List[Dict[str, Any]]:
    try:
        rows = db.execute("SELECT * FROM v_kpi_web_funnel").fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.warning("web-funnel query failed: %s", exc)
        return []


# ----------------------------------------------------------------------
# Ingestion & orchestration endpoints (intentionally under-protected)
# ----------------------------------------------------------------------
class OrderPayload(BaseModel):
    """Minimal order contract accepted by the ingestion endpoint.

    NOTE (SecOps handoff): presence checks only. No length/type hardening,
    no schema versioning, no rate limiting, no authentication by default.
    """

    order_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    quantity: int = 1
    unit_price: float = 0.0
    total_amount: float = 0.0
    payment_method: str = "unknown"
    status: str = "processing"
    order_timestamp: str | None = None


@app.post("/api/v1/ingest/orders", tags=["ingestion"])
def ingest_orders(
    orders: List[OrderPayload],
    _api_key: str | None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """Land external orders into the incoming zone for the next pipeline run."""
    if not orders:
        raise HTTPException(status_code=400, detail="Empty order batch")

    stamp = datetime.now(timezone.utc)
    target = Path(settings.incoming_dir) / f"orders_api_{stamp.strftime('%Y%m%d_%H%M%S_%f')}.csv"

    rows = []
    for order in orders:
        record = order.model_dump()
        record["order_timestamp"] = record["order_timestamp"] or stamp.isoformat()
        rows.append(record)

    pd.DataFrame(rows).to_csv(target, index=False)
    return {
        "status": "accepted",
        "records": len(rows),
        "landing_file": target.name,
        "next_step": "Trigger POST /api/v1/pipeline/run or wait for the watcher.",
    }


@app.get("/api/v1/external/orders", tags=["ingestion"])
def external_orders():
    """Simulation d'une API partenaire : commandes a recuperer par GET.

    Utilise par la commande CLI `ingest-api` pour demontrer l'ingestion
    par recuperation depuis une API.
    """
    stamp = datetime.now(timezone.utc).isoformat()
    return {"orders": [
        {"order_id": f"ORD-API-PULL-{i:03d}", "customer_id": f"CUST-{i:04d}",
         "product_id": f"PROD-{100 + i}", "quantity": 1, "unit_price": 49.99,
         "total_amount": 49.99, "payment_method": "card", "status": "completed",
         "order_timestamp": stamp}
        for i in range(1, 6)
    ]}


@app.post("/api/v1/pipeline/run", tags=["orchestration"])
def trigger_pipeline(_api_key: str | None = Depends(verify_api_key)) -> Dict[str, Any]:
    """Run Bronze -> Silver -> Quality -> Gold on demand."""
    from src.orchestration.cli import run_pipeline

    return run_pipeline()



@app.get("/api/v1/pipeline/status", tags=["ops"])
def pipeline_status() -> Dict[str, Any]:
    """Etat complet du pipeline pour l'interface de supervision.

    Regroupe les volumes par couche, la decision de la porte qualite, le
    point de controle de reprise, l'etat ELT et streaming, les motifs de
    quarantaine les plus frequents et les dernieres lignes du journal.
    """
    import json
    from collections import Counter

    def count_rows(path: Path) -> int:
        try:
            with open(path, encoding="utf-8") as fh:
                return max(0, sum(1 for _ in fh) - 1)
        except OSError:
            return 0

    incoming = [p for p in Path(settings.incoming_dir).glob("*") if p.is_file()]
    by_type = Counter(p.suffix.lstrip(".").upper() or "AUTRE" for p in incoming)
    bronze = {name: count_rows(Path(settings.bronze_dir) / f"bronze_{name}.csv")
              for name in ("products", "customers", "orders", "events")}
    try:
        quality = DataQualityEngine().run_checks()
    except Exception as exc:  # pragma: no cover - defensive
        quality = {"error": str(exc), "dataset_metrics": {}}
    metrics = quality.get("dataset_metrics", {})
    silver = {
        "valid": sum(m.get("valid", 0) for m in metrics.values()),
        "quarantined": sum(m.get("quarantined", 0) for m in metrics.values()),
    }

    gold: Dict[str, Any] = {"dim_products": 0, "dim_customers": 0,
                            "fact_orders": 0, "fact_web_events": 0, "revenue": 0}
    elt: Dict[str, Any] = {"raw_loaded": None, "clean_orders": None}
    try:
        with closing(sqlite3.connect(str(settings.gold_db_path))) as conn:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("dim_products", "dim_customers", "fact_orders", "fact_web_events"):
                if table in tables:
                    gold[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if "fact_orders" in tables:
                gold["revenue"] = round(conn.execute(
                    "SELECT COALESCE(SUM(total_amount), 0) FROM fact_orders").fetchone()[0], 2)
            if "elt_raw_orders" in tables:
                elt["raw_loaded"] = conn.execute("SELECT COUNT(*) FROM elt_raw_orders").fetchone()[0]
            if "elt_fact_orders" in tables:
                elt["clean_orders"] = conn.execute("SELECT COUNT(*) FROM elt_fact_orders").fetchone()[0]
    except sqlite3.Error as exc:
        logger.warning("pipeline status gold query failed: %s", exc)

    checkpoint: Dict[str, Any] = {"completed_steps": [], "updated_at": None}
    cp_path = Path(settings.logs_dir) / "checkpoint.json"
    if cp_path.exists():
        try:
            checkpoint = json.loads(cp_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass

    stream_file = Path(settings.incoming_dir) / "stream" / "events_stream.jsonl"
    stream_events = 0
    if stream_file.exists():
        with open(stream_file, encoding="utf-8") as fh:
            stream_events = sum(1 for line in fh if line.strip())
    offset = 0
    offset_path = Path(settings.logs_dir) / "stream_offset.json"
    if offset_path.exists():
        try:
            offset = int(json.loads(offset_path.read_text(encoding="utf-8")).get("offset", 0))
        except (ValueError, OSError):
            pass

    reasons: Counter = Counter()
    quarantine_dir = Path(settings.silver_dir) / "quarantine"
    if quarantine_dir.exists():
        for path in quarantine_dir.glob("quarantined_*.csv"):
            try:
                df = pd.read_csv(path, usecols=["rejection_reason"])
                for reason in df["rejection_reason"].dropna():
                    reasons[str(reason).split(":")[0].strip()] += 1
            except Exception:
                continue

    logs: List[str] = []
    log_path = Path(settings.logs_dir) / "pipeline.log"
    if log_path.exists():
        logs = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]

    return {
        "incoming": {"files": len(incoming),
                     "by_type": [{"type": k, "count": v} for k, v in sorted(by_type.items())]},
        "bronze": {**bronze, "total": sum(bronze.values())},
        "silver": silver,
        "quality": quality,
        "gold": gold,
        "elt": elt,
        "checkpoint": {"completed_steps": checkpoint.get("completed_steps", []),
                       "updated_at": checkpoint.get("updated_at")},
        "streaming": {"events_in_file": stream_events, "offset": offset},
        "quarantine_reasons": [{"reason": r, "count": c} for r, c in reasons.most_common(5)],
        "logs": logs,
    }


# ----------------------------------------------------------------------
# Interactive dashboard
# ----------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard() -> str:
    return DASHBOARD_HTML


