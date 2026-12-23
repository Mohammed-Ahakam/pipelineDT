"""Data Quality Monitoring and Pipeline Gates.

Calculates quality scores based on:
- Validity (successful record ratio)
- Quarantine Rate (percentage of failed records)

Provides a 'Gate' that halts the pipeline if scores fall below thresholds
configured in `config/settings.py`.
"""

from pathlib import Path
from typing import Any, Dict

import pandas as pd

from config.settings import settings


class DataQualityEngine:
    """Computes data quality metrics and enforces pipeline gates."""

    DATASETS = ["products", "customers", "orders", "events"]

    def __init__(self, silver_dir: Path = settings.silver_dir):
        self.silver_dir = Path(silver_dir)
        self.quarantine_dir = self.silver_dir / "quarantine"

    def _count(self, path: Path) -> int:
        if not path.exists():
            return 0
        try:
            return len(pd.read_csv(path))
        except Exception:  # pragma: no cover - defensive
            return 0

    def run_checks(self) -> Dict[str, Any]:
        """Assess quality of the current Silver datasets."""
        dataset_metrics: Dict[str, Dict[str, Any]] = {}
        total_valid = 0
        total_quarantined = 0

        for ds in self.DATASETS:
            v_count = self._count(self.silver_dir / f"silver_{ds}.csv")
            q_count = self._count(self.quarantine_dir / f"quarantined_{ds}.csv")

            total_valid += v_count
            total_quarantined += q_count

            total = v_count + q_count
            q_rate = (q_count / total * 100) if total else 0.0

            dataset_metrics[ds] = {
                "valid": v_count,
                "quarantined": q_count,
                "quarantine_rate_pct": round(q_rate, 2),
                "status": "PASS"
                if q_rate <= settings.max_quarantine_rate * 100
                else "FAIL",
            }

        overall_total = total_valid + total_quarantined
        overall_q_rate = (
            (total_quarantined / overall_total * 100) if overall_total else 0.0
        )
        has_data = overall_total > 0
        quality_score = 100 - overall_q_rate
        all_datasets_within_threshold = all(
            metrics["status"] == "PASS" for metrics in dataset_metrics.values()
        )

        return {
            "timestamp": pd.Timestamp.now().isoformat(),
            "overall_quality_score": round(quality_score, 2),
            "overall_quarantine_rate": round(overall_q_rate, 2),
            "dataset_metrics": dataset_metrics,
            "pipeline_gate": (
                "PASSED"
                if (
                    has_data
                    and quality_score >= settings.min_quality_score
                    and all_datasets_within_threshold
                )
                else "FAILED"
            ),
            "pipeline_has_data": has_data,
            "datasets_within_threshold": all_datasets_within_threshold,
        }

    def check_gate(self, report: Dict[str, Any]) -> bool:
        """Return True if the pipeline should continue."""
        return report["pipeline_gate"] == "PASSED"
