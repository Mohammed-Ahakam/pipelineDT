"""Gold Layer Data Warehouse Engine.

Transforms clean Silver datasets into a Star Schema relational Data Warehouse
in SQLite (`ecommerce_dw.db`) containing:
- Dimensions: dim_customers, dim_products, dim_date
- Fact Tables: fact_orders, fact_web_events
- Analytical Views: v_kpi_daily_sales, v_kpi_category_sales, v_kpi_web_funnel

The warehouse is rebuilt from the current Silver snapshots on every run so the
Gold layer always reflects the latest clean state (idempotent).
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from config.settings import settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dim_products (
    product_id TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    category   TEXT NOT NULL,
    price      REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_customers (
    customer_id TEXT PRIMARY KEY,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL,
    country     TEXT NOT NULL,
    segment     TEXT NOT NULL,
    created_at  TEXT
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key  INTEGER PRIMARY KEY,
    full_date TEXT UNIQUE NOT NULL,
    year      INTEGER NOT NULL,
    quarter   INTEGER NOT NULL,
    month     INTEGER NOT NULL,
    day       INTEGER NOT NULL,
    day_name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_orders (
    order_id       TEXT PRIMARY KEY,
    date_key       INTEGER NOT NULL,
    customer_id    TEXT NOT NULL,
    product_id     TEXT NOT NULL,
    quantity       INTEGER NOT NULL,
    unit_price     REAL NOT NULL,
    total_amount   REAL NOT NULL,
    payment_method TEXT NOT NULL,
    status         TEXT NOT NULL,
    order_timestamp TEXT NOT NULL,
    FOREIGN KEY (date_key)    REFERENCES dim_date(date_key),
    FOREIGN KEY (customer_id) REFERENCES dim_customers(customer_id),
    FOREIGN KEY (product_id)  REFERENCES dim_products(product_id)
);

CREATE TABLE IF NOT EXISTS fact_web_events (
    event_id    TEXT PRIMARY KEY,
    date_key    INTEGER NOT NULL,
    session_id  TEXT NOT NULL,
    customer_id TEXT,
    event_type  TEXT NOT NULL,
    product_id  TEXT,
    url         TEXT,
    device      TEXT,
    timestamp   TEXT NOT NULL,
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key)
);

DROP VIEW IF EXISTS v_kpi_daily_sales;
CREATE VIEW v_kpi_daily_sales AS
SELECT d.full_date,
       COUNT(f.order_id)                  AS total_orders,
       ROUND(SUM(f.total_amount), 2)      AS total_revenue,
       ROUND(AVG(f.total_amount), 2)      AS avg_order_value,
       COUNT(DISTINCT f.customer_id)      AS active_customers
FROM fact_orders f
JOIN dim_date d ON f.date_key = d.date_key
GROUP BY d.full_date
ORDER BY d.full_date ASC;

DROP VIEW IF EXISTS v_kpi_category_sales;
CREATE VIEW v_kpi_category_sales AS
SELECT p.category,
       COUNT(f.order_id)             AS total_orders,
       SUM(f.quantity)               AS total_units_sold,
       ROUND(SUM(f.total_amount), 2) AS total_revenue
FROM fact_orders f
JOIN dim_products p ON f.product_id = p.product_id
GROUP BY p.category
ORDER BY total_revenue DESC;

DROP VIEW IF EXISTS v_kpi_web_funnel;
CREATE VIEW v_kpi_web_funnel AS
SELECT event_type,
       COUNT(event_id)              AS event_count,
       COUNT(DISTINCT session_id)   AS unique_sessions
FROM fact_web_events
GROUP BY event_type
ORDER BY event_count DESC;
"""


class GoldWarehouseEngine:
    """Builds and refreshes the Star Schema Data Warehouse from Silver datasets."""

    def __init__(self, db_path: Path = settings.gold_db_path, silver_dir: Path | None = None):
        self.db_path = Path(db_path)
        self.silver_dir = Path(silver_dir) if silver_dir else Path(settings.silver_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connection(self):
        # Fermeture explicite : "with sqlite3.connect(...)" ne ferme pas la
        # connexion, et Windows refuse alors de supprimer le fichier .db.
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connection() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.commit()

    def _read_silver(self, name: str) -> pd.DataFrame:
        path = self.silver_dir / f"silver_{name}.csv"
        if not path.exists():
            return pd.DataFrame()
        return pd.read_csv(path)

    def _ensure_date(self, conn: sqlite3.Connection, iso_ts: Any) -> int:
        try:
            dt = datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
        except Exception:
            dt = datetime.now()

        date_key = int(dt.strftime("%Y%m%d"))
        conn.execute(
            """
            INSERT OR IGNORE INTO dim_date
                (date_key, full_date, year, quarter, month, day, day_name)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                date_key,
                dt.strftime("%Y-%m-%d"),
                dt.year,
                (dt.month - 1) // 3 + 1,
                dt.month,
                dt.day,
                dt.strftime("%A"),
            ),
        )
        return date_key

    def _clear_facts(self, conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM fact_orders")
        conn.execute("DELETE FROM fact_web_events")
        conn.execute("DELETE FROM dim_products")
        conn.execute("DELETE FROM dim_customers")
        conn.execute("DELETE FROM dim_date")

    def load_products(self, conn: sqlite3.Connection) -> int:
        df = self._read_silver("products")
        if df.empty:
            return 0
        rows = [
            (r["product_id"], r["title"], r["category"], float(r["price"]))
            for r in df.to_dict(orient="records")
        ]
        conn.executemany(
            """INSERT INTO dim_products (product_id, title, category, price) VALUES (?, ?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET
                title = excluded.title, category = excluded.category,
                price = excluded.price""",
            rows,
        )
        return len(rows)

    def load_customers(self, conn: sqlite3.Connection) -> int:
        df = self._read_silver("customers")
        if df.empty:
            return 0
        rows = [
            (
                r["customer_id"],
                r["full_name"],
                r["email"],
                r["country"],
                r["segment"],
                str(r.get("created_at", "")),
            )
            for r in df.to_dict(orient="records")
        ]
        conn.executemany(
            """
            INSERT INTO dim_customers
                (customer_id, full_name, email, country, segment, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(customer_id) DO UPDATE SET
                full_name = excluded.full_name, email = excluded.email,
                country = excluded.country, segment = excluded.segment
            """,
            rows,
        )
        return len(rows)

    def load_orders(self, conn: sqlite3.Connection) -> int:
        df = self._read_silver("orders")
        if df.empty:
            return 0
        rows: List[tuple] = []
        for r in df.to_dict(orient="records"):
            date_key = self._ensure_date(conn, r["order_timestamp"])
            rows.append(
                (
                    r["order_id"],
                    date_key,
                    r["customer_id"],
                    r["product_id"],
                    int(r["quantity"]),
                    float(r["unit_price"]),
                    float(r["total_amount"]),
                    r["payment_method"],
                    r["status"],
                    str(r["order_timestamp"]),
                )
            )
        conn.executemany(
            """
            INSERT INTO fact_orders
                (order_id, date_key, customer_id, product_id, quantity,
                 unit_price, total_amount, payment_method, status, order_timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET
                quantity = excluded.quantity, unit_price = excluded.unit_price,
                total_amount = excluded.total_amount, status = excluded.status
            """,
            rows,
        )
        return len(rows)

    def load_events(self, conn: sqlite3.Connection) -> int:
        df = self._read_silver("events")
        if df.empty:
            return 0
        rows: List[tuple] = []
        for r in df.to_dict(orient="records"):
            date_key = self._ensure_date(conn, r["timestamp"])
            rows.append(
                (
                    r["event_id"],
                    date_key,
                    r["session_id"],
                    r.get("customer_id"),
                    r["event_type"],
                    r.get("product_id"),
                    r.get("url"),
                    r.get("device"),
                    str(r["timestamp"]),
                )
            )
        conn.executemany(
            """
            INSERT OR IGNORE INTO fact_web_events
                (event_id, date_key, session_id, customer_id, event_type,
                 product_id, url, device, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        return len(rows)

    def build_all(self) -> Dict[str, int]:
        """Execute a full, idempotent Gold warehouse refresh."""
        with self._connection() as conn:
            self._clear_facts(conn)
            counts = {
                "dim_products": self.load_products(conn),
                "dim_customers": self.load_customers(conn),
                "fact_orders": self.load_orders(conn),
                "fact_web_events": self.load_events(conn),
            }
            conn.commit()
        return counts


    def upsert_customer(self, customer: Dict[str, Any]) -> Dict[str, Any]:
        """UPSERT d'un client : insertion si absent, mise a jour si present.

        Retourne l'etat avant/apres et le nombre de lignes pour cet identifiant,
        afin de demontrer qu'aucun doublon n'est cree.
        """
        with self._connection() as conn:
            before = conn.execute(
                "SELECT customer_id, full_name, email, segment FROM dim_customers "
                "WHERE customer_id = ?", (customer["customer_id"],)).fetchone()
            conn.execute(
                """INSERT INTO dim_customers
                       (customer_id, full_name, email, country, segment, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(customer_id) DO UPDATE SET
                       full_name = excluded.full_name, email = excluded.email,
                       country = excluded.country, segment = excluded.segment""",
                (customer["customer_id"], customer["full_name"], customer["email"],
                 customer.get("country", "Morocco"), customer.get("segment", "regular"),
                 str(customer.get("created_at", ""))))
            conn.commit()
            after = conn.execute(
                "SELECT customer_id, full_name, email, segment FROM dim_customers "
                "WHERE customer_id = ?", (customer["customer_id"],)).fetchone()
            count = conn.execute(
                "SELECT COUNT(*) FROM dim_customers WHERE customer_id = ?",
                (customer["customer_id"],)).fetchone()[0]
        return {"before": dict(before) if before else None,
                "after": dict(after) if after else None, "rows_for_id": int(count)}
