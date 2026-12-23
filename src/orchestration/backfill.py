"""Backfill : retraitement des donnees historiques par periode.

Pour chaque jour de la periode demandee, les commandes Silver de ce jour
sont rechargees dans la table de faits Gold : suppression des lignes du jour
puis reinsertion (idempotent). Cela permet de retraiter une periode
manquante ou corrigee sans toucher aux autres jours.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, timedelta
from typing import Any, Dict, List

import pandas as pd

from config.settings import settings
from src.orchestration.reliability import setup_logging
from src.warehouse.gold import GoldWarehouseEngine


def backfill(start: date, end: date) -> Dict[str, Any]:
    log = setup_logging()
    if end < start:
        raise ValueError("La date de fin doit etre posterieure a la date de debut")
    silver_orders = settings.silver_dir / "silver_orders.csv"
    if not silver_orders.exists():
        raise FileNotFoundError("silver_orders.csv introuvable : lancer d'abord le pipeline (run)")
    df = pd.read_csv(silver_orders)
    df["_day"] = pd.to_datetime(df["order_timestamp"], utc=True).dt.date
    engine = GoldWarehouseEngine()
    results: List[Dict[str, Any]] = []
    with closing(sqlite3.connect(settings.gold_db_path)) as conn:
        day = start
        while day <= end:
            day_df = df[df["_day"] == day]
            date_key = int(day.strftime("%Y%m%d"))
            deleted = conn.execute(
                "DELETE FROM fact_orders WHERE date_key = ?", (date_key,)).rowcount
            inserted = 0
            for row in day_df.to_dict(orient="records"):
                engine._ensure_date(conn, row["order_timestamp"])
                conn.execute(
                    """INSERT INTO fact_orders
                       (order_id, date_key, customer_id, product_id, quantity,
                        unit_price, total_amount, payment_method, status, order_timestamp)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(order_id) DO UPDATE SET
                           total_amount = excluded.total_amount,
                           quantity = excluded.quantity,
                           status = excluded.status""",
                    (row["order_id"], date_key, row["customer_id"], row["product_id"],
                     int(row["quantity"]), float(row["unit_price"]), float(row["total_amount"]),
                     row["payment_method"], row["status"], str(row["order_timestamp"])))
                inserted += 1
            log.info("BACKFILL %s : %d lignes supprimees, %d lignes retraitees",
                     day.isoformat(), deleted, inserted)
            results.append({"date": day.isoformat(), "deleted": int(deleted),
                            "reprocessed": int(inserted)})
            day += timedelta(days=1)
        conn.commit()
    return {"from": start.isoformat(), "to": end.isoformat(), "days": results,
            "total_reprocessed": sum(r["reprocessed"] for r in results)}
