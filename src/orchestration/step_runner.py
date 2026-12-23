"""Execute une etape du pipeline dans un processus separe.

Usage : python -m src.orchestration.step_runner <bronze|silver|quality|gold>
        --result <fichier.json> [--fail]

L'isolation en processus permet un timeout reel : au depassement du delai,
l'orchestrateur termine le processus de l'etape (voir run_command_task).
Le resultat de l'etape est ecrit en JSON dans le fichier indique ; les
donnees elles-memes transitent par les zones Bronze/Silver/Gold sur disque,
ce qui est aussi le mecanisme de reprise apres panne.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _jsonable(value: Any) -> Any:
    if hasattr(value, "item"):  # scalaires numpy/pandas
        return value.item()
    return str(value)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["bronze", "silver", "quality", "gold"])
    parser.add_argument("--result", required=True)
    parser.add_argument("--fail", action="store_true",
                        help="Simuler une panne a cette etape.")
    args = parser.parse_args()

    if args.fail:
        raise RuntimeError(f"Panne simulee a l'etape {args.step}")

    if args.step == "bronze":
        from src.ingestion.bronze import BronzeIngestionEngine
        result = BronzeIngestionEngine().ingest_all()
    elif args.step == "silver":
        from src.processing.silver import SilverProcessor
        result = SilverProcessor().process_all()
    elif args.step == "quality":
        from src.quality.quality import DataQualityEngine
        result = DataQualityEngine().run_checks()
    else:
        from src.warehouse.gold import GoldWarehouseEngine
        result = GoldWarehouseEngine().build_all()

    Path(args.result).parent.mkdir(parents=True, exist_ok=True)
    Path(args.result).write_text(
        json.dumps(result, default=_jsonable), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
