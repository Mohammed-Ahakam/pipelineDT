"""Approche ELT : charger d'abord, transformer ensuite, en SQL.

Contrairement a l'ETL du pipeline principal (transformation en Python dans
la couche Silver, puis chargement en Gold), le chemin ELT charge les
commandes brutes de la couche Bronze telles quelles dans une table de
staging SQL, puis effectue le nettoyage et l'agregation uniquement avec des
requetes SQL, dans la base Gold elle-meme.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Dict

import pandas as pd

from config.settings import settings
from src.orchestration.reliability import setup_logging


def run_elt() -> Dict[str, Any]:
    log = setup_logging()
    bronze_orders = settings.bronze_dir / "bronze_orders.csv"
    if not bronze_orders.exists():
        raise FileNotFoundError("bronze_orders.csv introuvable : lancer d'abord le pipeline (run)")
    df = pd.read_csv(bronze_orders, dtype=str).fillna("")
    settings.gold_dir.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(settings.gold_db_path)) as conn:
        # 1. LOAD : staging brut, aucune transformation
        df.to_sql("elt_raw_orders", conn, if_exists="replace", index=False)
        raw_count = conn.execute("SELECT COUNT(*) FROM elt_raw_orders").fetchone()[0]
        # 2. TRANSFORM : nettoyage et typage en SQL uniquement
        conn.execute("DROP TABLE IF EXISTS elt_fact_orders")
        conn.execute("""
            CREATE TABLE elt_fact_orders AS
            SELECT order_id,
                   customer_id,
                   product_id,
                   CAST(quantity AS INTEGER)    AS quantity,
                   CAST(unit_price AS REAL)     AS unit_price,
                   CAST(total_amount AS REAL)   AS total_amount,
                   substr(order_timestamp, 1, 10) AS order_date
            FROM elt_raw_orders
            WHERE order_id <> ''
              AND CAST(total_amount AS REAL) > 0
              AND CAST(quantity AS INTEGER) > 0
              AND order_timestamp GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
              AND customer_id IN (SELECT customer_id FROM dim_customers)
              AND product_id  IN (SELECT product_id  FROM dim_products)
            GROUP BY order_id
        """)
        conn.execute("DROP VIEW IF EXISTS elt_daily_sales")
        conn.execute("""
            CREATE VIEW elt_daily_sales AS
            SELECT order_date, COUNT(*) AS total_orders, SUM(total_amount) AS total_revenue
            FROM elt_fact_orders GROUP BY order_date
        """)
        clean_count = conn.execute("SELECT COUNT(*) FROM elt_fact_orders").fetchone()[0]
        revenue = conn.execute(
            "SELECT COALESCE(SUM(total_revenue), 0) FROM elt_daily_sales").fetchone()[0]
        conn.commit()
        etl_count = conn.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]
    log.info("ELT : %d lignes brutes chargees en staging, %d lignes propres apres "
             "transformation SQL (ETL Gold : %d)", raw_count, clean_count, etl_count)
    return {"raw_loaded": int(raw_count), "elt_clean_orders": int(clean_count),
            "etl_gold_orders": int(etl_count), "elt_revenue": round(float(revenue), 2)}
