"""Contrats de donnees entre les taches du pipeline.

Chaque contrat definit, pour un jeu de donnees, la version du schema, les
colonnes obligatoires et le type attendu. La couche Silver verifie le contrat
avant d'appliquer ses regles metier : un fichier qui ne respecte pas le contrat
est signale explicitement au lieu de provoquer une erreur plus loin.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd

CONTRACT_VERSION = "1.0"

CONTRACTS: Dict[str, Dict[str, Any]] = {
    "products": {
        "version": CONTRACT_VERSION,
        "required_columns": {"product_id": "str", "title": "str", "category": "str", "price": "float"},
    },
    "customers": {
        "version": CONTRACT_VERSION,
        "required_columns": {"customer_id": "str", "full_name": "str", "email": "str",
                             "country": "str", "segment": "str"},
    },
    "orders": {
        "version": CONTRACT_VERSION,
        "required_columns": {"order_id": "str", "customer_id": "str", "product_id": "str",
                             "quantity": "int", "unit_price": "float", "total_amount": "float",
                             "order_timestamp": "datetime"},
    },
    "events": {
        "version": CONTRACT_VERSION,
        "required_columns": {"event_id": "str", "session_id": "str", "event_type": "str",
                             "timestamp": "datetime"},
    },
}


def validate_contract(dataset: str, df: pd.DataFrame) -> List[str]:
    """Retourne la liste des violations du contrat (vide si conforme)."""
    contract = CONTRACTS.get(dataset)
    if contract is None:
        return [f"Contrat inconnu pour le jeu de donnees '{dataset}'"]
    violations: List[str] = []
    for column, expected in contract["required_columns"].items():
        if column not in df.columns:
            violations.append(
                f"[{dataset} v{contract['version']}] colonne obligatoire manquante : {column}")
            continue
        if df.empty:
            continue
        if expected in ("int", "float"):
            bad = pd.to_numeric(df[column], errors="coerce").isna() & df[column].notna()
            if bad.any():
                violations.append(
                    f"[{dataset}] colonne {column} : {int(bad.sum())} valeur(s) non numerique(s)")
        elif expected == "datetime":
            parsed = pd.to_datetime(df[column], errors="coerce", utc=True)
            bad = parsed.isna() & df[column].notna()
            if bad.any():
                violations.append(
                    f"[{dataset}] colonne {column} : {int(bad.sum())} date(s) illisible(s)")
    return violations


def contract_summary() -> Dict[str, Any]:
    return {name: {"version": c["version"], "columns": sorted(c["required_columns"])}
            for name, c in CONTRACTS.items()}
