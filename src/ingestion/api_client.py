"""Ingestion via API : recuperation (GET) de donnees depuis une API.

Le client appelle un endpoint HTTP qui renvoie des commandes au format JSON,
puis depose le resultat en CSV dans la zone d'arrivee. Par defaut, il vise
l'endpoint de demonstration GET /api/v1/external/orders servi par
l'application ShopPulse elle-meme (simulation d'une API partenaire) ; une
URL externe peut etre fournie a la place.
"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List

import pandas as pd

from config.settings import settings
from src.orchestration.reliability import setup_logging

DEFAULT_API_URL = "http://127.0.0.1:8000/api/v1/external/orders"


def fetch_orders(url: str = DEFAULT_API_URL, timeout: float = 10.0) -> List[Dict[str, Any]]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("orders", [])
    return list(payload)


def ingest_from_api(url: str = DEFAULT_API_URL) -> Dict[str, Any]:
    log = setup_logging()
    orders = fetch_orders(url)
    if not orders:
        log.info("INGESTION API : aucune commande recue depuis %s", url)
        return {"received": 0, "file": None, "url": url}
    settings.incoming_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    target = settings.incoming_dir / f"orders_api_pull_{stamp}.csv"
    pd.DataFrame(orders).to_csv(target, index=False)
    log.info("INGESTION API : %d commandes recuperees depuis %s vers %s",
             len(orders), url, target.name)
    return {"received": len(orders), "file": target.name, "url": url}
