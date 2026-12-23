"""End-to-End DataOps Pipeline Tests."""

import shutil
import unittest
from pathlib import Path

import pandas as pd

from src.data_generator.generator import ECommerceDataGenerator
from src.ingestion.bronze import BronzeIngestionEngine
from src.processing.silver import SilverProcessor
from src.quality.quality import DataQualityEngine
from src.warehouse.gold import GoldWarehouseEngine


class TestDataOpsPipeline(unittest.TestCase):
    """Integration tests running the complete Medallion pipeline in a sandbox."""

    @classmethod
    def setUpClass(cls):
        cls.test_dir = Path("data_test")
        cls.incoming = cls.test_dir / "incoming"
        cls.bronze = cls.test_dir / "bronze"
        cls.silver = cls.test_dir / "silver"
        cls.gold = cls.test_dir / "gold"
        cls.db_path = cls.gold / "test_dw.db"

        # Repartir d'un sandbox vide : un run precedent interrompu (fichier
        # verrouille sous Windows) ne doit pas polluer les comptages.
        if cls.test_dir.exists():
            shutil.rmtree(cls.test_dir)
        for folder in (cls.incoming, cls.bronze, cls.silver, cls.gold):
            folder.mkdir(parents=True, exist_ok=True)

        # Generate a compact dataset once for all tests
        ECommerceDataGenerator(target_dir=cls.incoming).generate_all(
            order_count=120, event_count=250
        )

    @classmethod
    def tearDownClass(cls):
        if cls.test_dir.exists():
            shutil.rmtree(cls.test_dir)

    # ------------------------------------------------------------------
    def test_01_generator_outputs_expected_files(self):
        self.assertTrue((self.incoming / "products.json").exists())
        self.assertTrue((self.incoming / "customers.json").exists())
        self.assertEqual(len(list(self.incoming.glob("orders_*.csv"))), 1)
        self.assertEqual(len(list(self.incoming.glob("events_*.jsonl"))), 1)

    def test_02_bronze_ingestion(self):
        summary = BronzeIngestionEngine(
            incoming_dir=self.incoming, bronze_dir=self.bronze
        ).ingest_all()
        self.assertEqual(summary["products"], 20)  # 4 categories x 5 products
        self.assertEqual(summary["orders"], 120)
        self.assertEqual(summary["events"], 250)
        self.assertTrue((self.bronze / "bronze_orders.csv").exists())

    def test_03_silver_quarantine_and_validation(self):
        bronze = BronzeIngestionEngine(
            incoming_dir=self.incoming, bronze_dir=self.bronze
        )
        # Ensure bronze assets exist even if this test runs alone
        bronze.ingest_all()

        summary = SilverProcessor(
            bronze_dir=self.bronze, silver_dir=self.silver
        ).process_all()

        self.assertGreater(summary["valid_records"], 0)
        self.assertGreater(summary["quarantined_records"], 0)

        orders = pd.read_csv(self.silver / "silver_orders.csv")
        customers = pd.read_csv(self.silver / "silver_customers.csv")
        products = pd.read_csv(self.silver / "silver_products.csv")
        self.assertTrue((orders["total_amount"] > 0).all())
        self.assertTrue(orders["order_id"].is_unique)
        self.assertFalse(orders["customer_id"].isna().any())
        self.assertTrue(orders["customer_id"].isin(customers["customer_id"]).all())
        self.assertTrue(orders["product_id"].isin(products["product_id"]).all())

    def test_04_quality_gate(self):
        report = DataQualityEngine(silver_dir=self.silver).run_checks()
        self.assertIn("overall_quality_score", report)
        self.assertIn("dataset_metrics", report)
        self.assertTrue(report["pipeline_has_data"])

        # With controlled 8% anomaly injection, quality score must stay high
        self.assertGreater(report["overall_quality_score"], 80)
        self.assertEqual(report["pipeline_gate"], "PASSED")

    def test_05_gold_star_schema(self):
        counts = GoldWarehouseEngine(
            db_path=self.db_path, silver_dir=self.silver
        ).build_all()
        self.assertGreater(counts["fact_orders"], 0)
        self.assertGreater(counts["dim_products"], 0)
        self.assertGreater(counts["dim_customers"], 0)
        self.assertGreater(counts["fact_web_events"], 0)

    def test_06_gold_idempotency(self):
        engine = GoldWarehouseEngine(db_path=self.db_path, silver_dir=self.silver)
        first = engine.build_all()
        second = engine.build_all()
        self.assertEqual(first, second)

    def test_07_api_health(self):
        from fastapi.testclient import TestClient

        from src.api.app import app

        client = TestClient(app)
        response = client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "healthy")

    def test_08_api_dashboard_renders(self):
        from fastapi.testclient import TestClient

        from src.api.app import app

        client = TestClient(app)
        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("ShopPulse — Pipeline e-commerce", response.text)

    def test_09_api_order_ingestion_lands_file(self):
        from fastapi.testclient import TestClient

        from config.settings import settings as app_settings
        from src.api.app import app

        client = TestClient(app)
        original_dir = app_settings.incoming_dir
        app_settings.incoming_dir = self.incoming
        try:
            response = client.post(
                "/api/v1/ingest/orders",
                json=[
                    {
                        "order_id": "ORD-API-0001",
                        "customer_id": "CUST-0001",
                        "product_id": "PROD-101",
                        "quantity": 2,
                        "unit_price": 10.0,
                        "total_amount": 20.0,
                    }
                ],
            )
        finally:
            app_settings.incoming_dir = original_dir

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["records"], 1)
        self.assertTrue((self.incoming / payload["landing_file"]).exists())

    def test_10_quality_gate_blocks_empty_data(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            report = DataQualityEngine(silver_dir=Path(tmp)).run_checks()
        self.assertFalse(report["pipeline_has_data"])
        self.assertEqual(report["pipeline_gate"], "FAILED")

    def test_10b_quality_gate_enforces_per_dataset_threshold(self):
        """A single noisy domain must fail the gate even if the global score is high."""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            silver = Path(tmp)
            quarantine = silver / "quarantine"
            quarantine.mkdir()

            pd.DataFrame({"id": range(1)}).to_csv(
                silver / "silver_products.csv", index=False
            )
            pd.DataFrame({"id": range(1)}).to_csv(
                silver / "silver_customers.csv", index=False
            )
            pd.DataFrame({"id": range(1000)}).to_csv(
                silver / "silver_events.csv", index=False
            )
            pd.DataFrame({"id": range(100)}).to_csv(
                silver / "silver_orders.csv", index=False
            )
            pd.DataFrame({"id": range(60)}).to_csv(
                quarantine / "quarantined_orders.csv", index=False
            )

            report = DataQualityEngine(silver_dir=silver).run_checks()

        self.assertGreaterEqual(report["overall_quality_score"], 80)
        self.assertEqual(
            report["dataset_metrics"]["orders"]["status"],
            "FAIL",
        )
        self.assertFalse(report["datasets_within_threshold"])
        self.assertEqual(report["pipeline_gate"], "FAILED")

    def test_11_api_concurrent_analytics(self):
        """Dashboard fetches run in parallel; every endpoint must return data."""
        from concurrent.futures import ThreadPoolExecutor

        from fastapi.testclient import TestClient

        from config.settings import settings as app_settings
        from src.api.app import app

        client = TestClient(app)
        original_db = app_settings.gold_db_path
        app_settings.gold_db_path = self.db_path
        paths = [
            "/api/v1/analytics/daily-sales",
            "/api/v1/analytics/category-performance",
            "/api/v1/analytics/web-funnel",
        ]

        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(
                    pool.map(lambda path: client.get(path).json(), paths * 5)
                )
        finally:
            app_settings.gold_db_path = original_db

        for payload in results:
            self.assertIsInstance(payload, list)
            self.assertGreater(len(payload), 0)


if __name__ == "__main__":
    unittest.main()
