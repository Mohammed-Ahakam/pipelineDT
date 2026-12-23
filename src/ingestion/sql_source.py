"""Ingestion depuis une base de donnees SQL source.

Une base SQLite 'source' simule le systeme transactionnel d'origine (table
source_orders). L'ingestion extrait les nouvelles lignes par SELECT
incremental (identifiant superieur au dernier extrait, memorise dans un
fichier d'etat), puis les depose en CSV dans la zone d'arrivee : le reste du
pipeline les traite comme n'importe quel fichier entrant.
"""
from __future__ import annotations

import json
from contextlib import closing
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

from config.settings import settings
from src.orchestration.reliability import setup_logging


def source_db_path() -> Path:
    return settings.data_dir / "source" / "source_orders.db"


def _state_path() -> Path:
    return settings.logs_dir / "sql_ingestion_state.json"


def init_source_db(rows: int = 30) -> Path:
    """Cree (ou recree) la base source de demonstration."""
    path = source_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    now = datetime.now(timezone.utc)
    records = []
    for i in range(1, rows + 1):
        qty = (i % 3) + 1
        price = 20.0 + (i % 7) * 5
        records.append((
            i, f"ORD-SQL-{i:04d}", f"CUST-{(i % 60) + 1:04d}", f"PROD-{100 + (i % 20) + 1}",
            qty, price, round(qty * price, 2), "card", "completed",
            (now - timedelta(days=i % 10)).isoformat(),
        ))
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("""CREATE TABLE source_orders (
            id INTEGER PRIMARY KEY, order_id TEXT, customer_id TEXT, product_id TEXT,
            quantity INTEGER, unit_price REAL, total_amount REAL,
            payment_method TEXT, status TEXT, order_timestamp TEXT)""")
        conn.executemany("INSERT INTO source_orders VALUES (?,?,?,?,?,?,?,?,?,?)", records)
        conn.commit()
    if _state_path().exists():
        _state_path().unlink()
    setup_logging().info("SQL SOURCE : base de demonstration creee (%d lignes) : %s", rows, path)
    return path


def ingest_from_sql(limit: Optional[int] = None) -> Dict[str, Any]:
    """Extrait les nouvelles lignes de la base source vers data/incoming."""
    log = setup_logging()
    path = source_db_path()
    if not path.exists():
        init_source_db()
    last_id = 0
    if _state_path().exists():
        last_id = int(json.loads(_state_path().read_text(encoding="utf-8")).get("last_id", 0))
    query = "SELECT * FROM source_orders WHERE id > ? ORDER BY id"
    params: tuple = (last_id,)
    if limit:
        query += " LIMIT ?"
        params = (last_id, limit)
    with closing(sqlite3.connect(path)) as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if df.empty:
        log.info("INGESTION SQL : aucune nouvelle ligne (dernier id extrait = %d)", last_id)
        return {"extracted": 0, "last_id": last_id, "file": None}
    new_last = int(df["id"].max())
    out = df.drop(columns=["id"])
    settings.incoming_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    target = settings.incoming_dir / f"orders_sql_{stamp}.csv"
    out.to_csv(target, index=False)
    _state_path().parent.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps({"last_id": new_last}), encoding="utf-8")
    log.info("INGESTION SQL : %d lignes extraites (id %d -> %d) vers %s",
             len(df), last_id, new_last, target.name)
    return {"extracted": int(len(df)), "last_id": new_last, "file": target.name}
