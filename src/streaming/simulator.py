"""Simulation de traitement en continu (streaming).

Un producteur emet des evenements de navigation un par un (ou par micro-lots)
dans un fichier plat JSONL de la zone d'arrivee. Un consommateur lit
uniquement les nouvelles lignes depuis sa derniere position de lecture
(offset memorise dans un fichier d'etat), les valide, met a jour des
compteurs en continu et depose les evenements valides dans la zone
d'arrivee (data/incoming/events_stream_*.jsonl). Ils rejoignent ainsi le
meme pipeline que le batch : le prochain run les fait passer par Bronze,
Silver (contrats et quarantaine) puis Gold (fact_web_events).
Contrairement au batch, les donnees deja consommees ne sont jamais relues.
"""
from __future__ import annotations

import json
import random
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from config.settings import settings
from src.orchestration.reliability import setup_logging

EVENT_TYPES = ["page_view", "view_item", "search", "add_to_cart", "checkout", "purchase"]


def stream_file() -> Path:
    return settings.incoming_dir / "stream" / "events_stream.jsonl"


def _offset_path() -> Path:
    return settings.logs_dir / "stream_offset.json"


def produce_events(count: int = 20, interval: float = 0.2) -> int:
    """Producteur : emet `count` evenements, un par un, dans le flux JSONL."""
    log = setup_logging()
    path = stream_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random()
    with open(path, "a", encoding="utf-8") as fh:
        for i in range(count):
            event = {
                "event_id": f"EVT-STREAM-{uuid.uuid4().hex[:10]}",
                "session_id": f"SES-{rng.randint(1, 9999):04d}",
                "customer_id": f"CUST-{rng.randint(1, 60):04d}",
                "event_type": rng.choice(EVENT_TYPES),
                "product_id": f"PROD-{rng.randint(101, 120)}",
                "url": "/products",
                "device": rng.choice(["mobile", "desktop", "tablet"]),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            fh.write(json.dumps(event) + "\n")
            fh.flush()
            log.info("STREAM producteur : evenement %d/%d emis (%s)", i + 1, count, event["event_type"])
            if interval:
                time.sleep(interval)
    return count


def consume_new_events() -> Dict[str, Any]:
    """Consommateur : traite uniquement les lignes nouvelles depuis l'offset."""
    log = setup_logging()
    path = stream_file()
    offset = 0
    if _offset_path().exists():
        offset = int(json.loads(_offset_path().read_text(encoding="utf-8")).get("offset", 0))
    if not path.exists():
        return {"processed": 0, "by_type": {}, "offset": offset,
                "landed": 0, "landing_file": None}
    with open(path, "rb") as fh:
        fh.seek(offset)
        chunk = fh.read()
        new_offset = fh.tell()
    lines = [ln for ln in chunk.decode("utf-8").splitlines() if ln.strip()]
    counter: Counter = Counter()
    valid_events = []
    for line in lines:
        try:
            event = json.loads(line)
            assert event.get("event_id") and event.get("event_type") and event.get("timestamp")
            counter[event["event_type"]] += 1
            valid_events.append(event)
        except (ValueError, AssertionError):
            log.warning("STREAM consommateur : evenement invalide ignore : %s", line[:80])
    # Integration au pipeline : les evenements valides atterrissent dans la
    # zone d'arrivee, au meme format plat que les evenements batch. Bronze
    # les lira au prochain run (events_*.jsonl), puis Silver et Gold.
    landing_file = None
    if valid_events:
        settings.incoming_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        landing = settings.incoming_dir / f"events_stream_{stamp}_{uuid.uuid4().hex[:6]}.jsonl"
        with open(landing, "w", encoding="utf-8") as fh:
            for event in valid_events:
                fh.write(json.dumps(event) + "\n")
        landing_file = landing.name
        log.info("STREAM consommateur : %d evenements deposes dans data/incoming/%s "
                 "(Bronze -> Silver -> Gold au prochain run)",
                 len(valid_events), landing_file)
    _offset_path().parent.mkdir(parents=True, exist_ok=True)
    _offset_path().write_text(json.dumps({"offset": new_offset}), encoding="utf-8")
    log.info("STREAM consommateur : %d nouveaux evenements traites, offset %d -> %d",
             len(valid_events), offset, new_offset)
    return {"processed": len(valid_events), "by_type": dict(counter),
            "offset": new_offset, "landed": len(valid_events),
            "landing_file": landing_file}


def run_streaming_demo(events: int = 20, interval: float = 0.2, micro_batch: int = 5) -> Dict[str, Any]:
    """Demo complete : production et consommation entrelacees par micro-lots."""
    log = setup_logging()
    total = Counter()
    produced = 0
    landed = 0
    landing_files = []
    while produced < events:
        batch = min(micro_batch, events - produced)
        produce_events(batch, interval=interval)
        produced += batch
        result = consume_new_events()
        total.update(result["by_type"])
        landed += result["landed"]
        if result["landing_file"]:
            landing_files.append(result["landing_file"])
        log.info("STREAM micro-lot : %d produits, %d consommes, total consomme = %d",
                 batch, result["processed"], sum(total.values()))
    return {"produced": produced, "consumed": sum(total.values()),
            "by_type": dict(total), "landed": landed,
            "landing_files": landing_files}
