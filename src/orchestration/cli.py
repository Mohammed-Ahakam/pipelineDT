"""DataOps Orchestration CLI and pipeline runner.

En plus de l'enchainement Medallion (Bronze -> Silver -> Qualite -> Gold),
le runner integre la journalisation structuree, les nouvelles tentatives
(retry), le delai maximal par tache (timeout), la simulation de panne et la
reprise depuis un point de controle (checkpoint). Des commandes dediees
demontrent le streaming, l'ingestion SQL, l'ingestion par API (GET), le
chemin ELT, l'UPSERT et le backfill par periode.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import typer
from rich.console import Console
from rich.table import Table

from config.settings import settings
from src.data_generator.generator import ECommerceDataGenerator
from src.ingestion.bronze import BronzeIngestionEngine
from src.orchestration.reliability import (Checkpoint, run_command_task,
                                          run_task, setup_logging)
from src.processing.silver import SilverProcessor
from src.quality.quality import DataQualityEngine
from src.warehouse.gold import GoldWarehouseEngine

app = typer.Typer(
    help="ShopPulse DataOps CLI - E-Commerce pipeline engineering & automation.",
    no_args_is_help=True,
)
console = Console()


# ----------------------------------------------------------------------
# Reusable pipeline entrypoint (used by CLI and API)
# ----------------------------------------------------------------------
def run_pipeline(retries: int = 2, timeout_seconds: Optional[float] = 120,
                 fail_at: Optional[str] = None, resume: bool = False) -> Dict[str, Any]:
    """Execute the full Medallion pipeline: Bronze -> Silver -> Quality -> Gold.

    fail_at simule une panne a l'etape nommee (bronze, silver, quality, gold).
    resume=True repart du point de controle : les etapes deja terminees sont
    sautees et seule la suite est reexecutee.
    """
    log = setup_logging()
    checkpoint = Checkpoint()
    if resume:
        checkpoint.load()
        log.info("REPRISE : etapes deja terminees = %s", checkpoint.state["completed_steps"])
        console.print(f"[bold yellow]Reprise depuis le checkpoint : "
                      f"{checkpoint.state['completed_steps']}[/bold yellow]")
    else:
        checkpoint.reset()
    start_time = time.time()
    log.info("PIPELINE : debut (retries=%d, timeout=%ss, resume=%s)", retries, timeout_seconds, resume)
    console.print("[bold magenta]Starting ShopPulse DataOps pipeline...[/bold magenta]\n")

    project_root = Path(__file__).resolve().parents[2]

    def step(name: str) -> Any:
        if resume and checkpoint.is_done(name):
            log.info("REPRISE : etape %s deja terminee, sautee", name)
            console.print(f"    [dim]{name} deja terminee (checkpoint), etape sautee[/dim]")
            return checkpoint.state.get("step_info", {}).get(name, {})

        # Chaque etape tourne en processus separe : le timeout la termine
        # reellement au lieu d'attendre sa fin naturelle.
        result_path = settings.logs_dir / f"step_{name}_result.json"
        command = [sys.executable, "-m", "src.orchestration.step_runner", name,
                   "--result", str(result_path)]
        if fail_at == name:
            command.append("--fail")
        run_command_task(name, command, retries=retries,
                         timeout_seconds=timeout_seconds, cwd=project_root)
        result = json.loads(result_path.read_text(encoding="utf-8"))
        checkpoint.mark_done(name, result if isinstance(result, dict) else None)
        return result

    try:
        # 1. Bronze
        console.print("[cyan]1/4 Bronze ingestion[/cyan]")
        bronze = step("bronze")
        if bronze:
            console.print(
                f"    products={bronze.get('products')}  customers={bronze.get('customers')}  "
                f"orders={bronze.get('orders')}  events={bronze.get('events')}")

        # 2. Silver (verification des contrats + nettoyage + quarantaine)
        console.print("\n[cyan]2/4 Silver transformation & quarantine[/cyan]")
        silver = step("silver")
        if silver:
            console.print(
                f"    valid={silver.get('valid_records')}  "
                f"quarantined={silver.get('quarantined_records')}  "
                f"quarantine_rate={silver.get('quarantine_rate_pct')}%")

        # 3. Quality gate
        console.print("\n[cyan]3/4 Data Quality gate[/cyan]")
        dq = DataQualityEngine()
        report = step("quality")
        if not report or "dataset_metrics" not in report:
            report = dq.run_checks()
        table = Table(title="Dataset Quality")
        table.add_column("Dataset", style="bold")
        table.add_column("Valid", justify="right")
        table.add_column("Quarantined", justify="right")
        table.add_column("Quarantine %", justify="right")
        table.add_column("Status")
        for ds, m in report["dataset_metrics"].items():
            style = "green" if m["status"] == "PASS" else "red"
            table.add_row(ds.title(), str(m["valid"]), str(m["quarantined"]),
                          f"{m['quarantine_rate_pct']}%", f"[{style}]{m['status']}[/{style}]")
        console.print(table)
        console.print(f"    Quality score: [bold]{report['overall_quality_score']}[/bold]  "
                      f"Gate: [bold]{report['pipeline_gate']}[/bold]")
        log.info("QUALITE : score=%s porte=%s", report["overall_quality_score"], report["pipeline_gate"])

        if not dq.check_gate(report):
            log.warning("PIPELINE : arret par la porte qualite, Gold non mis a jour")
            console.print("\n[bold red]Pipeline halted by quality gate. "
                          "No Gold refresh performed.[/bold red]")
            return {"status": "halted", "bronze": bronze, "silver": silver, "quality": report}

        # 4. Gold
        console.print("\n[cyan]4/4 Gold warehouse refresh[/cyan]")
        gold = step("gold")
        if gold:
            console.print(
                f"    dim_products={gold.get('dim_products')}  "
                f"dim_customers={gold.get('dim_customers')}  "
                f"fact_orders={gold.get('fact_orders')}  "
                f"fact_web_events={gold.get('fact_web_events')}")
    except Exception as exc:
        log.error("PIPELINE : echec (%s). Relancer avec --resume pour reprendre "
                  "depuis le checkpoint.", exc)
        console.print(f"\n[bold red]Pipeline en echec : {exc}[/bold red]")
        console.print("[yellow]Reprise possible : python -m src.orchestration.cli run --resume[/yellow]")
        raise

    duration = round(time.time() - start_time, 2)
    log.info("PIPELINE : succes en %.2fs", duration)
    console.print(f"\n[bold green]Pipeline finished successfully in {duration}s.[/bold green]")
    return {"status": "success", "duration_seconds": duration, "bronze": bronze,
            "silver": silver, "quality": report, "gold": gold}


# ----------------------------------------------------------------------
# CLI commands
# ----------------------------------------------------------------------
@app.command()
def generate(
    orders: int = typer.Option(500, help="Number of synthetic orders to generate."),
    events: int = typer.Option(1500, help="Number of synthetic web events to generate."),
) -> None:
    """Generate synthetic multi-source e-commerce data into data/incoming."""
    console.print(f"[bold blue]Generating {orders} orders and {events} web events...[/bold blue]")
    files = ECommerceDataGenerator().generate_all(order_count=orders, event_count=events)
    for name, path in files.items():
        console.print(f"  - {name:<10} -> {path}")
    console.print("[bold green]Synthetic data generated.[/bold green]")


@app.command()
def run(
    retries: int = typer.Option(2, help="Nouvelles tentatives par etape en cas d'echec."),
    timeout: float = typer.Option(120, help="Delai maximal par etape, en secondes."),
    fail_at: Optional[str] = typer.Option(None, help="Simuler une panne : bronze, silver, quality ou gold."),
    resume: bool = typer.Option(False, help="Reprendre depuis le checkpoint apres une panne."),
) -> None:
    """Run the full Medallion pipeline once (retry, timeout, panne, reprise)."""
    try:
        result = run_pipeline(retries=retries, timeout_seconds=timeout,
                              fail_at=fail_at, resume=resume)
    except Exception:
        raise typer.Exit(code=1)
    if result["status"] == "halted":
        raise typer.Exit(code=1)


@app.command()
def watch(
    interval: int = typer.Option(settings.watch_interval_seconds,
                                 help="Seconds between pipeline runs."),
) -> None:
    """Continuously run the pipeline on a fixed interval (background scheduling)."""
    console.print(f"[bold yellow]Watcher started (every {interval}s). Press Ctrl+C to stop.[/bold yellow]")
    try:
        while True:
            try:
                run_pipeline()
            except Exception as exc:  # le planificateur survit a un echec de cycle
                setup_logging().error("WATCH : cycle en echec (%s), prochain cycle dans %ds", exc, interval)
            console.print(f"\n[dim]Sleeping {interval}s before next run...[/dim]\n")
            time.sleep(interval)
    except KeyboardInterrupt:
        console.print("\n[bold red]Watcher stopped.[/bold red]")


@app.command()
def stream(
    events: int = typer.Option(20, help="Nombre d'evenements a emettre."),
    interval: float = typer.Option(0.2, help="Delai entre evenements, en secondes."),
) -> None:
    """Streaming simule : producteur evenement par evenement + consommateur incremental."""
    from src.streaming.simulator import run_streaming_demo
    result = run_streaming_demo(events=events, interval=interval)
    console.print(f"[bold green]Streaming termine : {result['produced']} evenements produits, "
                  f"{result['consumed']} consommes, {result['landed']} deposes dans "
                  f"data/incoming[/bold green]")
    console.print(json.dumps(result["by_type"], indent=2))
    console.print("Les evenements consommes sont dans data/incoming/events_stream_*.jsonl : "
                  "le prochain run les fera passer par Bronze, Silver puis Gold.")


@app.command("ingest-sql")
def ingest_sql(
    init: bool = typer.Option(False, help="Recreer la base SQL source de demonstration."),
) -> None:
    """Ingestion depuis une base SQL source (SELECT incremental vers data/incoming)."""
    from src.ingestion.sql_source import ingest_from_sql, init_source_db
    if init:
        init_source_db()
    result = ingest_from_sql()
    console.print(f"[bold green]Ingestion SQL : {result['extracted']} nouvelles lignes[/bold green] "
                  f"(dernier id = {result['last_id']}, fichier = {result['file']})")
    console.print("Lancer ensuite : python -m src.orchestration.cli run")


@app.command("ingest-api")
def ingest_api(
    url: str = typer.Option("http://127.0.0.1:8000/api/v1/external/orders",
                            help="URL de l'API a interroger en GET."),
) -> None:
    """Ingestion via API : recuperation GET de commandes vers data/incoming."""
    from src.ingestion.api_client import ingest_from_api
    result = ingest_from_api(url)
    console.print(f"[bold green]Ingestion API : {result['received']} commandes recuperees[/bold green] "
                  f"depuis {url} (fichier = {result['file']})")
    console.print("Lancer ensuite : python -m src.orchestration.cli run")


@app.command("run-elt")
def run_elt_cmd() -> None:
    """Chemin ELT : chargement brut en staging SQL puis transformation en SQL."""
    from src.warehouse.elt import run_elt
    result = run_elt()
    console.print("[bold green]ELT termine[/bold green]")
    console.print(json.dumps(result, indent=2))


@app.command("demo-upsert")
def demo_upsert() -> None:
    """Demo UPSERT : insertion puis mise a jour du meme client, sans doublon."""
    engine = GoldWarehouseEngine()
    first = engine.upsert_customer({
        "customer_id": "CUST-0001", "full_name": "Client Demo",
        "email": "ancien.email@example.com", "country": "Morocco", "segment": "regular"})
    console.print(f"1er UPSERT (insertion ou etat initial) : {first['after']}")
    second = engine.upsert_customer({
        "customer_id": "CUST-0001", "full_name": "Client Demo",
        "email": "nouvel.email@example.com", "country": "Morocco", "segment": "premium"})
    console.print(f"2e UPSERT (mise a jour du meme identifiant) : {second['after']}")
    console.print(f"[bold green]Lignes pour CUST-0001 dans dim_customers : "
                  f"{second['rows_for_id']} (aucun doublon)[/bold green]")


@app.command("backfill")
def backfill_cmd(
    from_date: str = typer.Option(..., "--from", help="Date de debut AAAA-MM-JJ."),
    to_date: str = typer.Option(..., "--to", help="Date de fin AAAA-MM-JJ."),
) -> None:
    """Backfill : retraitement des commandes Gold pour une periode de dates."""
    from src.orchestration.backfill import backfill
    result = backfill(date.fromisoformat(from_date), date.fromisoformat(to_date))
    for day in result["days"]:
        console.print(f"  {day['date']} : {day['deleted']} supprimees, "
                      f"{day['reprocessed']} retraitees")
    console.print(f"[bold green]Backfill termine : {result['total_reprocessed']} "
                  f"commandes retraitees du {from_date} au {to_date}[/bold green]")


@app.command("demo-reliability")
def demo_reliability() -> None:
    """Demo retry + timeout sur des taches simulees."""
    from src.orchestration.reliability import TaskTimeoutError
    attempts = {"n": 0}

    def flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError(f"echec simule numero {attempts['n']}")
        return "succes a la 3e tentative"

    console.print("[cyan]Demo retry : tache qui echoue 2 fois puis reussit[/cyan]")
    console.print(f"  Resultat : {run_task('demo-retry', flaky, retries=3, retry_delay=0.2)}")

    console.print("[cyan]Demo timeout : tache de 5s avec timeout de 0.5s "
                  "(processus separe, termine a la limite)[/cyan]")
    start = time.time()
    try:
        run_command_task("demo-timeout",
                         [sys.executable, "-c", "import time; time.sleep(5)"],
                         retries=0, timeout_seconds=0.5)
    except TaskTimeoutError as exc:
        elapsed = time.time() - start
        console.print(f"  [yellow]Timeout : {exc}[/yellow]")
        console.print(f"  Temps ecoule mesure : {elapsed:.2f}s "
                      f"(la tache de 5s a ete coupee, pas attendue)")
    console.print("[bold green]Voir logs/pipeline.log pour la trace complete.[/bold green]")


@app.command()
def contracts() -> None:
    """Afficher les contrats de donnees entre taches (version et colonnes)."""
    from src.contracts import contract_summary
    console.print(json.dumps(contract_summary(), indent=2))


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", help="Bind address."),
    port: int = typer.Option(8000, help="Bind port."),
) -> None:
    """Start the FastAPI backend and interactive dashboard."""
    import uvicorn
    console.print(f"[bold green]ShopPulse dashboard: http://{host}:{port}  (Ctrl+C to stop)[/bold green]")
    uvicorn.run("src.api.app:app", host=host, port=port)


@app.command()
def clean() -> None:
    """Delete all generated data and logs, then recreate empty directories."""
    console.print("[bold red]Cleaning data and logs...[/bold red]")
    for folder in (settings.data_dir, settings.logs_dir):
        path = Path(folder)
        if path.exists():
            shutil.rmtree(path)
    settings.ensure_directories()
    console.print("[bold green]Workspace cleaned.[/bold green]")


if __name__ == "__main__":
    app()
