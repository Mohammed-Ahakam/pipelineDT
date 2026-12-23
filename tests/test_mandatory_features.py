"""Tests des fonctionnalites obligatoires du cahier des charges.

Streaming, contrats, reprise/checkpoint, retry, timeout, ingestion SQL,
ingestion API, UPSERT, ELT et backfill.
"""
import shutil
from contextlib import closing
import sqlite3
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from config.settings import settings
from src.contracts import validate_contract
from src.orchestration.reliability import (Checkpoint, TaskTimeoutError,
                                          close_logging, run_command_task,
                                          run_task)


class TestMandatoryFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path("data_test_features")
        if cls.root.exists():
            shutil.rmtree(cls.root)
        cls.saved = {}
        for name in ("data_dir", "incoming_dir", "bronze_dir", "silver_dir",
                     "gold_dir", "gold_db_path", "logs_dir"):
            cls.saved[name] = getattr(settings, name)
        settings.data_dir = cls.root
        settings.incoming_dir = cls.root / "incoming"
        settings.bronze_dir = cls.root / "bronze"
        settings.silver_dir = cls.root / "silver"
        settings.gold_dir = cls.root / "gold"
        settings.gold_db_path = cls.root / "gold" / "test_dw.db"
        settings.logs_dir = cls.root / "logs"
        settings.ensure_directories()

    @classmethod
    def tearDownClass(cls):
        close_logging()
        for name, value in cls.saved.items():
            setattr(settings, name, value)
        if cls.root.exists():
            shutil.rmtree(cls.root)

    def test_contract_ok_and_violation(self):
        ok = pd.DataFrame([{"order_id": "O1", "customer_id": "C1", "product_id": "P1",
                            "quantity": 1, "unit_price": 10.0, "total_amount": 10.0,
                            "order_timestamp": "2026-12-01T10:00:00"}])
        self.assertEqual(validate_contract("orders", ok), [])
        bad = ok.drop(columns=["total_amount"])
        self.assertTrue(any("total_amount" in v for v in validate_contract("orders", bad)))

    def test_contract_missing_column_blocks_silver(self):
        from src.processing.silver import SilverProcessor
        bronze = self.root / "bronze_contract"
        bronze.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([{"order_id": "O1"}]).to_csv(bronze / "bronze_orders.csv", index=False)
        processor = SilverProcessor(bronze_dir=bronze, silver_dir=self.root / "silver_contract")
        with self.assertRaises(ValueError):
            processor.process_all()

    def test_retry_then_success(self):
        calls = {"n": 0}
        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("echec simule")
            return "ok"
        self.assertEqual(run_task("test-retry", flaky, retries=3, retry_delay=0.01), "ok")
        self.assertEqual(calls["n"], 3)

    def test_timeout(self):
        with self.assertRaises(TaskTimeoutError):
            run_task("test-timeout", lambda: time.sleep(1), retries=0, timeout_seconds=0.1)

    def test_timeout_kills_process(self):
        # Une tache de 5s avec un timeout de 0.5s doit etre coupee a la
        # limite, pas attendue jusqu'a sa fin naturelle.
        import sys
        start = time.time()
        with self.assertRaises(TaskTimeoutError):
            run_command_task("test-timeout-process",
                             [sys.executable, "-c", "import time; time.sleep(5)"],
                             retries=0, timeout_seconds=0.5)
        self.assertLess(time.time() - start, 2.0)

    def test_checkpoint_resume_state(self):
        cp = Checkpoint(self.root / "logs" / "cp.json")
        cp.reset(); cp.mark_done("bronze", {"orders": 10})
        cp2 = Checkpoint(self.root / "logs" / "cp.json"); cp2.load()
        self.assertTrue(cp2.is_done("bronze"))
        self.assertFalse(cp2.is_done("silver"))

    def test_streaming_incremental(self):
        from src.streaming.simulator import consume_new_events, produce_events
        produce_events(6, interval=0)
        first = consume_new_events()
        self.assertEqual(first["processed"], 6)
        second = consume_new_events()
        self.assertEqual(second["processed"], 0)  # offset : rien n'est relu
        produce_events(4, interval=0)
        third = consume_new_events()
        self.assertEqual(third["processed"], 4)
        # Integration : les evenements consommes atterrissent dans la zone
        # d'arrivee au format lu par Bronze (events_*.jsonl), donc ils
        # rejoignent Silver puis Gold au prochain run du pipeline.
        self.assertEqual(first["landed"], 6)
        self.assertEqual(third["landed"], 4)
        landed_files = list(settings.incoming_dir.glob("events_stream_*.jsonl"))
        self.assertTrue(landed_files)
        landed_lines = sum(len(p.read_text(encoding="utf-8").splitlines())
                           for p in landed_files)
        self.assertEqual(landed_lines, 10)

    def test_sql_ingestion_incremental(self):
        from src.ingestion.sql_source import ingest_from_sql, init_source_db
        init_source_db(rows=10)
        self.assertEqual(ingest_from_sql()["extracted"], 10)
        self.assertEqual(ingest_from_sql()["extracted"], 0)
        self.assertTrue(list(settings.incoming_dir.glob("orders_sql_*.csv")))

    def test_api_ingestion_pull(self):
        from src.ingestion import api_client
        payload = [{"order_id": "ORD-API-1", "customer_id": "CUST-0001",
                    "product_id": "PROD-101", "quantity": 1, "unit_price": 10.0,
                    "total_amount": 10.0, "payment_method": "card",
                    "status": "completed", "order_timestamp": "2026-12-01T10:00:00"}]
        with patch.object(api_client, "fetch_orders", return_value=payload):
            result = api_client.ingest_from_api("http://example.invalid/orders")
        self.assertEqual(result["received"], 1)
        self.assertTrue(list(settings.incoming_dir.glob("orders_api_pull_*.csv")))

    def test_upsert_no_duplicate(self):
        from src.warehouse.gold import GoldWarehouseEngine
        engine = GoldWarehouseEngine(db_path=settings.gold_db_path,
                                     silver_dir=settings.silver_dir)
        engine.upsert_customer({"customer_id": "CUST-9999", "full_name": "Test",
                                "email": "old@example.com", "segment": "regular"})
        result = engine.upsert_customer({"customer_id": "CUST-9999", "full_name": "Test",
                                         "email": "new@example.com", "segment": "premium"})
        self.assertEqual(result["rows_for_id"], 1)
        self.assertEqual(result["after"]["email"], "new@example.com")
        self.assertEqual(result["after"]["segment"], "premium")

    def test_elt_and_backfill(self):
        # Mini jeu Silver/Bronze/Gold coherent pour ELT + backfill
        settings.bronze_dir.mkdir(parents=True, exist_ok=True)
        settings.silver_dir.mkdir(parents=True, exist_ok=True)
        orders = pd.DataFrame([
            {"order_id": "O1", "customer_id": "CUST-9999", "product_id": "PROD-101",
             "quantity": 1, "unit_price": 10.0, "total_amount": 10.0,
             "payment_method": "card", "status": "completed",
             "order_timestamp": "2026-12-20T10:00:00"},
            {"order_id": "O2", "customer_id": "CUST-9999", "product_id": "PROD-101",
             "quantity": 2, "unit_price": 10.0, "total_amount": -5.0,
             "payment_method": "card", "status": "completed",
             "order_timestamp": "2026-12-20T11:00:00"},
        ])
        orders.to_csv(settings.bronze_dir / "bronze_orders.csv", index=False)
        orders.head(1).to_csv(settings.silver_dir / "silver_orders.csv", index=False)
        from src.warehouse.gold import GoldWarehouseEngine
        GoldWarehouseEngine(db_path=settings.gold_db_path, silver_dir=settings.silver_dir)
        with closing(sqlite3.connect(settings.gold_db_path)) as conn:
            conn.execute("INSERT OR IGNORE INTO dim_products VALUES ('PROD-101','P','Cat',10.0)")
            conn.execute("INSERT OR IGNORE INTO dim_customers VALUES "
                         "('CUST-9999','Test','t@example.com','Morocco','regular','')")
            conn.execute("DELETE FROM fact_orders")
            conn.commit()
        from src.warehouse.elt import run_elt
        elt = run_elt()
        self.assertEqual(elt["raw_loaded"], 2)
        self.assertEqual(elt["elt_clean_orders"], 1)
        from src.orchestration.backfill import backfill
        result = backfill(date(2026, 12, 20), date(2026, 12, 20))
        self.assertEqual(result["total_reprocessed"], 1)
        again = backfill(date(2026, 12, 20), date(2026, 12, 20))
        self.assertEqual(again["days"][0]["deleted"], 1)  # idempotent

    def test_dashboard_and_pipeline_status(self):
        from fastapi.testclient import TestClient
        from src.api.app import app
        client = TestClient(app)
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Parcours des données", page.text)
        self.assertIn("Fonctionnalités du cahier des charges", page.text)
        self.assertIn("Journal du pipeline", page.text)
        status = client.get("/api/v1/pipeline/status")
        self.assertEqual(status.status_code, 200)
        payload = status.json()
        for key in ("incoming", "bronze", "silver", "quality", "gold", "elt",
                    "checkpoint", "streaming", "quarantine_reasons", "logs"):
            self.assertIn(key, payload)


if __name__ == "__main__":
    unittest.main()
