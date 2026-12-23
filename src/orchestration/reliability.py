"""Fiabilite des taches : journalisation, retry, timeout, reprise.

- setup_logging : journal structure dans logs/pipeline.log (console + fichier)
- run_task      : execute une tache avec nouvelles tentatives (retry) et
                  delai maximal (timeout)
- Checkpoint    : memorise les etapes terminees pour reprendre apres une
                  panne sans tout recommencer (reprise)
"""
from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from config.settings import settings

logger = logging.getLogger("shoppulse.pipeline")
_configured = False
_configured_path = None


def setup_logging() -> logging.Logger:
    global _configured, _configured_path
    log_path = settings.logs_dir / "pipeline.log"
    if _configured and _configured_path == log_path:
        return logger
    if _configured:
        # Le dossier de logs a change (ex. sandbox de tests) : fermer les
        # anciens handlers, sinon Windows garde pipeline.log verrouille.
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()
        _configured = False
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False
    _configured = True
    _configured_path = log_path
    return logger


def close_logging() -> None:
    """Ferme les handlers de log (libere pipeline.log sous Windows)."""
    global _configured, _configured_path
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    _configured = False
    _configured_path = None


class TaskTimeoutError(TimeoutError):
    pass


def run_task(name: str, func: Callable[[], Any], retries: int = 0,
             timeout_seconds: Optional[float] = None, retry_delay: float = 0.5) -> Any:
    """Execute func avec retry et timeout, en journalisant chaque tentative."""
    log = setup_logging()
    attempt = 0
    while True:
        attempt += 1
        start = time.time()
        log.info("TACHE %s : debut (tentative %d/%d)", name, attempt, retries + 1)
        try:
            if timeout_seconds:
                # Tache en memoire : on cesse d'attendre a la limite (thread
                # daemon). Pour une coupure reelle de l'execution, les etapes
                # du pipeline tournent en processus separes via
                # run_command_task, qui termine le processus au timeout.
                box: Dict[str, Any] = {}
                def _target() -> None:
                    try:
                        box["result"] = func()
                    except BaseException as exc:  # remonte au thread principal
                        box["error"] = exc
                worker = threading.Thread(target=_target, daemon=True)
                worker.start()
                worker.join(timeout_seconds)
                if worker.is_alive():
                    raise TaskTimeoutError(
                        f"Tache {name} depasse le timeout de {timeout_seconds}s")
                if "error" in box:
                    raise box["error"]
                result = box.get("result")
            else:
                result = func()
            log.info("TACHE %s : succes en %.2fs", name, time.time() - start)
            return result
        except Exception as exc:
            log.warning("TACHE %s : echec tentative %d : %s", name, attempt, exc)
            if attempt > retries:
                log.error("TACHE %s : abandon apres %d tentative(s)", name, attempt)
                raise
            log.info("TACHE %s : nouvelle tentative dans %.1fs (retry)", name, retry_delay)
            time.sleep(retry_delay)


def run_command_task(name: str, command: List[str], retries: int = 0,
                     timeout_seconds: Optional[float] = None,
                     retry_delay: float = 0.5,
                     cwd: Optional[Path] = None) -> str:
    """Execute une tache en processus separe, avec retry et timeout reel.

    Au depassement du delai, le processus est termine (kill) : la tache ne
    continue pas en arriere-plan et l'appelant ne bloque pas jusqu'a sa fin
    naturelle. C'est ce mecanisme qui execute chaque etape du pipeline.
    Retourne la sortie standard du processus en cas de succes.
    """
    log = setup_logging()
    attempt = 0
    while True:
        attempt += 1
        start = time.time()
        log.info("TACHE %s : debut (tentative %d/%d, processus separe)",
                 name, attempt, retries + 1)
        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True,
                                    cwd=str(cwd) if cwd else None)
            try:
                stdout, stderr = proc.communicate(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                proc.kill()  # coupure reelle : le processus est termine
                proc.communicate()
                raise TaskTimeoutError(
                    f"Tache {name} depasse le timeout de {timeout_seconds}s "
                    f"(processus termine apres {time.time() - start:.2f}s)")
            if proc.returncode != 0:
                tail = (stderr or stdout or "").strip().splitlines()
                detail = tail[-1] if tail else f"code de sortie {proc.returncode}"
                raise RuntimeError(f"Tache {name} en echec : {detail}")
            log.info("TACHE %s : succes en %.2fs", name, time.time() - start)
            return stdout
        except Exception as exc:
            log.warning("TACHE %s : echec tentative %d : %s", name, attempt, exc)
            if attempt > retries:
                log.error("TACHE %s : abandon apres %d tentative(s)", name, attempt)
                raise
            log.info("TACHE %s : nouvelle tentative dans %.1fs (retry)", name, retry_delay)
            time.sleep(retry_delay)


class Checkpoint:
    """Point de controle : etapes terminees d'une execution, pour la reprise."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else settings.logs_dir / "checkpoint.json"
        self.state: Dict[str, Any] = {"completed_steps": [], "updated_at": None}

    def load(self) -> Dict[str, Any]:
        if self.path.exists():
            try:
                self.state = json.loads(self.path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                self.state = {"completed_steps": [], "updated_at": None}
        return self.state

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    def reset(self) -> None:
        self.state = {"completed_steps": [], "updated_at": None}
        self.save()

    def is_done(self, step: str) -> bool:
        return step in self.state.get("completed_steps", [])

    def mark_done(self, step: str, info: Optional[Dict[str, Any]] = None) -> None:
        steps: List[str] = self.state.setdefault("completed_steps", [])
        if step not in steps:
            steps.append(step)
        if info:
            self.state.setdefault("step_info", {})[step] = info
        self.save()
        setup_logging().info("CHECKPOINT : etape %s terminee et memorisee", step)
