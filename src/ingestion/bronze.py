"""Bronze Layer Ingestion Engine.

Ingests raw multi-source files (JSON, CSV, JSONL) from the incoming landing zone
into the Bronze lakehouse storage without mutating business attributes.
Appends DataOps metadata line items:
- _ingested_at (ISO timestamp)
- _source_file (Source file name)
- _row_hash (SHA256 checksum for audit lineage)
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import pandas as pd

from config.settings import settings


class BronzeIngestionEngine:
    """Ingests raw multi-source files into Bronze storage with data lineage metadata."""

    def __init__(
        self,
        incoming_dir: Path = settings.incoming_dir,
        bronze_dir: Path = settings.bronze_dir,
    ):
        self.incoming_dir = Path(incoming_dir)
        self.bronze_dir = Path(bronze_dir)
        self.bronze_dir.mkdir(parents=True, exist_ok=True)

    def _compute_row_hash(self, row_dict: Dict[str, Any]) -> str:
        """Compute SHA256 checksum for record deduplication & lineage tracking."""
        serialized = json.dumps(row_dict, sort_keys=True, default=str)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]

    def _enrich(self, records: list, source_file: str, now_str: str) -> list:
        """Append DataOps lineage metadata to each raw record."""
        enriched = []
        for item in records:
            record = dict(item)
            record["_ingested_at"] = now_str
            record["_source_file"] = source_file
            record["_row_hash"] = self._compute_row_hash(item)
            enriched.append(record)
        return enriched

    def ingest_products(self) -> int:
        """Ingest product catalog JSON into Bronze."""
        products_file = self.incoming_dir / "products.json"
        if not products_file.exists():
            return 0

        with open(products_file, "r", encoding="utf-8") as f:
            raw = json.load(f)

        now_str = datetime.now(timezone.utc).isoformat()
        records = self._enrich(raw, products_file.name, now_str)
        pd.DataFrame(records).to_csv(self.bronze_dir / "bronze_products.csv", index=False)
        return len(records)

    def ingest_customers(self) -> int:
        """Ingest customer master JSON into Bronze."""
        customers_file = self.incoming_dir / "customers.json"
        if not customers_file.exists():
            return 0

        with open(customers_file, "r", encoding="utf-8") as f:
            raw = json.load(f)

        now_str = datetime.now(timezone.utc).isoformat()
        records = self._enrich(raw, customers_file.name, now_str)
        pd.DataFrame(records).to_csv(self.bronze_dir / "bronze_customers.csv", index=False)
        return len(records)

    def ingest_orders(self) -> int:
        """Ingest all pending transactional order CSVs into Bronze."""
        orders_files = sorted(self.incoming_dir.glob("orders_*.csv"))
        all_records = []
        now_str = datetime.now(timezone.utc).isoformat()

        for ord_file in orders_files:
            try:
                df = pd.read_csv(ord_file)
                all_records.extend(
                    self._enrich(df.to_dict(orient="records"), ord_file.name, now_str)
                )
            except Exception as exc:  # pragma: no cover - defensive
                print(f"[Bronze] Skipping unreadable file {ord_file.name}: {exc}")

        if all_records:
            pd.DataFrame(all_records).to_csv(
                self.bronze_dir / "bronze_orders.csv", index=False
            )
        return len(all_records)

    def ingest_events(self) -> int:
        """Ingest all pending web clickstream JSONL files into Bronze."""
        events_files = sorted(self.incoming_dir.glob("events_*.jsonl"))
        all_records = []
        now_str = datetime.now(timezone.utc).isoformat()

        for evt_file in events_files:
            try:
                with open(evt_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        all_records.extend(
                            self._enrich([json.loads(line)], evt_file.name, now_str)
                        )
            except Exception as exc:  # pragma: no cover - defensive
                print(f"[Bronze] Skipping unreadable file {evt_file.name}: {exc}")

        if all_records:
            pd.DataFrame(all_records).to_csv(
                self.bronze_dir / "bronze_events.csv", index=False
            )
        return len(all_records)

    def ingest_all(self) -> Dict[str, Any]:
        """Discover and ingest all pending raw files in incoming directory."""
        summary = {
            "products": self.ingest_products(),
            "customers": self.ingest_customers(),
            "orders": self.ingest_orders(),
            "events": self.ingest_events(),
        }
        summary["total_records"] = sum(
            summary[k] for k in ("products", "customers", "orders", "events")
        )
        return summary
