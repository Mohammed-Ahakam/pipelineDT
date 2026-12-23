"""Silver Layer Processing Engine.

Cleanses, normalizes, and validates raw Bronze datasets.
Routes non-conforming or corrupted records to the DataOps Quarantine directory
with structured diagnostic metadata (`rejection_reason`).

Valid datasets overwrite their Silver snapshot on each run (idempotent),
while Quarantine records are appended to preserve a cumulative audit trail.
"""

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Tuple

import pandas as pd

from config.settings import settings
from src.contracts import validate_contract
from src.orchestration.reliability import setup_logging

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SilverProcessor:
    """Processes Bronze datasets into clean Silver datasets and quarantines bad data."""

    def __init__(
        self,
        bronze_dir: Path = settings.bronze_dir,
        silver_dir: Path = settings.silver_dir,
    ):
        self.bronze_dir = Path(bronze_dir)
        self.silver_dir = Path(silver_dir)
        self.quarantine_dir = self.silver_dir / "quarantine"
        self.silver_dir.mkdir(parents=True, exist_ok=True)
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _read_bronze(self, name: str) -> pd.DataFrame:
        path = self.bronze_dir / f"bronze_{name}.csv"
        if not path.exists():
            return pd.DataFrame()
        return pd.read_csv(path)

    def _write_outputs(
        self, name: str, valid: list, quarantined: list
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Persist valid + quarantined records for a given domain.

        Files are replaced per run so metric counts reflect the current snapshot.
        Empty results remove stale files from a previous run.
        """
        df_valid = pd.DataFrame(valid)
        df_quarantine = pd.DataFrame(quarantined)

        valid_path = self.silver_dir / f"silver_{name}.csv"
        quar_path = self.quarantine_dir / f"quarantined_{name}.csv"

        if not df_valid.empty:
            df_valid.to_csv(valid_path, index=False)
        elif valid_path.exists():
            valid_path.unlink()

        if not df_quarantine.empty:
            df_quarantine.to_csv(quar_path, index=False)
        elif quar_path.exists():
            quar_path.unlink()

        return df_valid, df_quarantine

    def _valid_ids(self, name: str, id_column: str) -> set | None:
        """Return the set of clean IDs from a previously written Silver dataset."""
        path = self.silver_dir / f"silver_{name}.csv"
        if not path.exists():
            return None
        try:
            df = pd.read_csv(path)
            return set(df[id_column].astype(str))
        except Exception:  # pragma: no cover - defensive
            return None

    # ------------------------------------------------------------------
    # Domain processors
    # ------------------------------------------------------------------
    def process_products(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        df = self._read_bronze("products")
        if df.empty:
            return pd.DataFrame(), pd.DataFrame()

        valid, quarantined = [], []
        for row in df.to_dict(orient="records"):
            reason = None
            price = row.get("price")
            if pd.isna(row.get("product_id")) or not str(row.get("product_id")).strip():
                reason = "Missing or empty product_id"
            elif pd.isna(price) or float(price) <= 0:
                reason = f"Invalid product price: {price}"

            if reason:
                row["rejection_reason"] = reason
                quarantined.append(row)
            else:
                row["title"] = str(row["title"]).strip()
                row["category"] = str(row["category"]).strip()
                row["price"] = float(price)
                valid.append(row)

        return self._write_outputs("products", valid, quarantined)

    def process_customers(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        df = self._read_bronze("customers")
        if df.empty:
            return pd.DataFrame(), pd.DataFrame()

        valid, quarantined = [], []
        for row in df.to_dict(orient="records"):
            reason = None
            cust_id = row.get("customer_id")
            email = row.get("email")

            if pd.isna(cust_id) or not str(cust_id).strip():
                reason = "Missing customer_id"
            elif pd.isna(email) or not EMAIL_REGEX.match(str(email)):
                reason = f"Invalid email format: '{email}'"

            if reason:
                row["rejection_reason"] = reason
                quarantined.append(row)
            else:
                row["full_name"] = str(row.get("full_name", "")).title().strip()
                row["email"] = str(email).lower().strip()
                valid.append(row)

        return self._write_outputs("customers", valid, quarantined)

    def process_orders(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        df = self._read_bronze("orders")
        if df.empty:
            return pd.DataFrame(), pd.DataFrame()

        valid_customers = self._valid_ids("customers", "customer_id")
        valid_products = self._valid_ids("products", "product_id")

        seen_orders = set()
        valid, quarantined = [], []

        for row in df.to_dict(orient="records"):
            reason = None
            ord_id = row.get("order_id")
            cust_id = row.get("customer_id")
            prod_id = row.get("product_id")
            total = row.get("total_amount")
            ts = row.get("order_timestamp")

            if pd.isna(ord_id) or not str(ord_id).strip():
                reason = "Missing order_id"
            elif ord_id in seen_orders:
                reason = f"Duplicate order_id: {ord_id}"
            elif pd.isna(cust_id) or not str(cust_id).strip():
                reason = "Missing customer_id"
            elif valid_customers is not None and str(cust_id) not in valid_customers:
                reason = f"Unknown customer_id (referential integrity): {cust_id}"
            elif pd.isna(prod_id) or not str(prod_id).strip():
                reason = "Missing product_id"
            elif valid_products is not None and str(prod_id) not in valid_products:
                reason = f"Unknown product_id (referential integrity): {prod_id}"
            elif pd.isna(total) or float(total) <= 0:
                reason = f"Invalid order total_amount: {total}"
            else:
                try:
                    datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                except Exception:
                    reason = f"Unparseable ISO timestamp: '{ts}'"

            if reason:
                row["rejection_reason"] = reason
                quarantined.append(row)
            else:
                seen_orders.add(str(ord_id))
                row["quantity"] = int(row.get("quantity", 1))
                row["unit_price"] = float(row.get("unit_price", 0.0))
                row["total_amount"] = float(total)
                valid.append(row)

        return self._write_outputs("orders", valid, quarantined)

    def process_events(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        df = self._read_bronze("events")
        if df.empty:
            return pd.DataFrame(), pd.DataFrame()

        valid, quarantined = [], []
        for row in df.to_dict(orient="records"):
            reason = None
            evt_id = row.get("event_id")
            ts = row.get("timestamp")

            if pd.isna(evt_id) or not str(evt_id).strip():
                reason = "Missing event_id"
            elif pd.isna(ts):
                reason = "Missing event timestamp"
            else:
                try:
                    datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                except Exception:
                    reason = f"Unparseable event timestamp: '{ts}'"

            if reason:
                row["rejection_reason"] = reason
                quarantined.append(row)
            else:
                valid.append(row)

        return self._write_outputs("events", valid, quarantined)

    # ------------------------------------------------------------------
    # Full run
    # ------------------------------------------------------------------
    def process_all(self) -> Dict[str, Any]:
        # Verification des contrats entre taches avant le nettoyage
        log = setup_logging()
        for name in ("products", "customers", "orders", "events"):
            df = self._read_bronze(name)
            if df.empty:
                continue
            violations = validate_contract(name, df)
            blocking = [v for v in violations if "colonne obligatoire manquante" in v]
            if blocking:
                # Rupture de contrat : la tache suivante ne peut pas travailler
                # sur un schema incomplet, on arrete avec un message explicite
                # (retry puis echec journalise, reprise possible apres correction).
                for violation in blocking:
                    log.error("CONTRAT BLOQUANT %s", violation)
                raise ValueError("Rupture de contrat entre taches : " + "; ".join(blocking))
            if violations:
                for violation in violations:
                    log.warning("CONTRAT %s", violation)
            else:
                log.info("CONTRAT %s : schema conforme (version 1.0)", name)
        p_valid, p_quar = self.process_products()
        c_valid, c_quar = self.process_customers()
        o_valid, o_quar = self.process_orders()
        e_valid, e_quar = self.process_events()

        total_valid = len(p_valid) + len(c_valid) + len(o_valid) + len(e_valid)
        total_quarantine = len(p_quar) + len(c_quar) + len(o_quar) + len(e_quar)
        total = total_valid + total_quarantine

        return {
            "valid_records": total_valid,
            "quarantined_records": total_quarantine,
            "quarantine_rate_pct": round(
                (total_quarantine / total * 100) if total else 0.0, 2
            ),
            "details": {
                "products": {"valid": len(p_valid), "quarantine": len(p_quar)},
                "customers": {"valid": len(c_valid), "quarantine": len(c_quar)},
                "orders": {"valid": len(o_valid), "quarantine": len(o_quar)},
                "events": {"valid": len(e_valid), "quarantine": len(e_quar)},
            },
        }
