from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from app.config import load_settings
from app.logging import configure_logging
from app.models.task import MonthTaskReport
from app.services.analysis_service import AnalysisService
from app.services.download_service import DownloadService
from app.services.task_service import TaskService

app = typer.Typer(help="Tsingke Sanger downloader CLI.")
console = Console()


def _build_services(config_path: Path | None) -> tuple[TaskService, DownloadService]:
    settings = load_settings(config_path)
    configure_logging()
    task_service = TaskService.from_settings(settings)
    download_service = DownloadService.from_settings(settings)
    return task_service, download_service


def _build_analysis_service(config_path: Path | None) -> AnalysisService:
    settings = load_settings(config_path)
    configure_logging()
    return AnalysisService.from_settings(settings)


@app.command("list")
def list_tasks(
    page: int = typer.Option(1, min=1, help="Page number."),
    page_size: int = typer.Option(20, min=1, max=200, help="Page size."),
    month: str | None = typer.Option(None, help="Month filter in YYYY-MM."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    task_service, _ = _build_services(config)
    try:
        if month:
            _validate_month(month)
            tasks = task_service.list_tasks_for_month(month=month, page_size=page_size)
            title = f"Sanger Tasks month={month} size={page_size}"
        else:
            tasks = task_service.list_tasks(page=page, page_size=page_size)
            title = f"Sanger Tasks page={page} size={page_size}"
        table = Table(title=title)
        table.add_column("Task ID", style="cyan")
        table.add_column("Name")
        table.add_column("Status", style="green")
        table.add_column("Created At", style="dim")
        for task in tasks:
            table.add_row(task.task_id, task.name or "-", task.status or "-", task.created_at or "-")
        console.print(table)
    finally:
        task_service.close()


@app.command("detail")
def task_detail(
    task_id: str = typer.Argument(..., help="Task identifier."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    task_service, _ = _build_services(config)
    try:
        task = task_service.get_task_detail(task_id)
        summary = Table(title=f"Task Detail {task_id}")
        summary.add_column("Field", style="cyan")
        summary.add_column("Value")
        summary.add_row("Task ID", task.task_id)
        summary.add_row("Name", task.name or "-")
        summary.add_row("Status", task.status or "-")
        summary.add_row("Samples", str(len(task.samples)))
        summary.add_row("Page", str(task.page if task.page is not None else "-"))
        summary.add_row("Size", str(task.size if task.size is not None else "-"))
        console.print(summary)

        sample_table = Table(title="Reaction Preview")
        sample_table.add_column("ID", style="cyan")
        sample_table.add_column("No")
        sample_table.add_column("Status")
        sample_table.add_column("Row")
        sample_table.add_column("Serial")
        sample_table.add_column("Primer")
        for sample in task.samples[:10]:
            payload = sample.get("value", sample) if isinstance(sample, dict) else {}
            primer = payload.get("primer", {}) if isinstance(payload, dict) else {}
            sample_table.add_row(
                str(payload.get("id", "-")),
                str(payload.get("no", "-")),
                str(payload.get("status", "-")),
                str(payload.get("rowNo", "-")),
                str(payload.get("serialNo", "-")),
                str(primer.get("name", "-")) if isinstance(primer, dict) else "-",
            )
        console.print(sample_table)
        typer.echo(task.model_dump_json(indent=2, exclude_none=True))
    finally:
        task_service.close()


@app.command("download")
def download_task(
    task_id: str = typer.Argument(..., help="Task identifier."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    _, download_service = _build_services(config)
    try:
        result = download_service.download_task(task_id, force_download=force_download)
        summary = Table(title=f"Downloaded {task_id}")
        summary.add_column("Field", style="cyan")
        summary.add_column("Value")
        summary.add_row("Task ID", result.task_id)
        summary.add_row("Reaction IDs", str(len(result.reaction_ids)))
        summary.add_row("Primers", ", ".join(result.primer_names) if result.primer_names else "-")
        summary.add_row("Archive", result.archive_path)
        summary.add_row("Extracted", result.extracted_path)
        summary.add_row("AB1 Files", str(len(result.ab1_files)))
        console.print(summary)
        typer.echo(result.model_dump_json(indent=2, exclude_none=True))
    finally:
        download_service.close()


@app.command("download-batch")
def download_batch(
    task_ids: list[str] = typer.Argument(..., help="One or more task identifiers."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    _, download_service = _build_services(config)
    results = []
    try:
        for task_id in task_ids:
            result = download_service.download_task(task_id, force_download=force_download)
            results.append(result)
            console.print(
                f"[green]downloaded[/green] task={result.task_id} ab1={len(result.ab1_files)} archive={result.archive_path}"
            )
    finally:
        download_service.close()
    typer.echo(
        typer.style(
            "\n".join(result.model_dump_json(exclude_none=True) for result in results),
            fg=typer.colors.WHITE,
        )
    )


@app.command("download-month")
def download_month(
    month: str = typer.Argument(..., help="Month in YYYY-MM."),
    page_size: int = typer.Option(100, min=1, max=200, help="Page size for task discovery."),
    limit: int = typer.Option(0, min=0, help="Optional max number of tasks to process."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    _validate_month(month)
    task_service, download_service = _build_services(config)
    try:
        tasks = task_service.list_tasks_for_month(month=month, page_size=page_size)
        if limit:
            tasks = tasks[:limit]
        results = []
        for task in tasks:
            result = download_service.download_task(task.task_id, force_download=force_download)
            results.append(result)
            console.print(
                f"[green]downloaded[/green] task={result.task_id} ab1={len(result.ab1_files)} archive={result.archive_path}"
            )
        _print_month_task_table(f"Downloaded {month}", tasks)
        typer.echo("\n".join(result.model_dump_json(exclude_none=True) for result in results))
    finally:
        task_service.close()
        download_service.close()


@app.command("analyze")
def analyze_task(
    task_id: str = typer.Argument(..., help="Task identifier."),
    run: bool = typer.Option(False, "--run", help="Run EditR analysis after preparing the bundle."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    analysis_service = _build_analysis_service(config)
    result = analysis_service.prepare_editr_batch(task_id)
    run_summary = None
    if run:
        run_summary = analysis_service.run_editr_batch(result)
    summary = Table(title=f"EditR {'Executed' if run else 'Prepared'} {task_id}")
    summary.add_column("Field", style="cyan")
    summary.add_column("Value")
    summary.add_row("Task ID", result.task_id)
    summary.add_row("Bundle", result.bundle_dir)
    summary.add_row("Params CSV", result.params_csv)
    summary.add_row("Runner", result.runner_script)
    summary.add_row("Jobs", str(len(result.jobs)))
    if run and run_summary is not None:
        summary.add_row("Output", run_summary.output_dir)
        summary.add_row("PASS", str(run_summary.pass_count))
        summary.add_row("WARN", str(run_summary.warn_count))
        summary.add_row("FAIL", str(run_summary.fail_count))
    console.print(summary)
    if run and run_summary is not None:
        qc_table = Table(title=f"QC Summary {task_id}")
        qc_table.add_column("Sample", style="cyan")
        qc_table.add_column("Status")
        qc_table.add_column("Message")
        for row in run_summary.qc_rows[:10]:
            qc_table.add_row(row.get("sample_name", "-"), row.get("qc_status", "-"), row.get("qc_message", ""))
        console.print(qc_table)
    typer.echo(result.model_dump_json(indent=2, exclude_none=True))


@app.command("analyze-month")
def analyze_month(
    month: str = typer.Argument(..., help="Month in YYYY-MM."),
    run: bool = typer.Option(False, "--run", help="Run EditR analysis after preparing the bundle."),
    page_size: int = typer.Option(100, min=1, max=200, help="Page size for task discovery."),
    limit: int = typer.Option(0, min=0, help="Optional max number of tasks to process."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    _validate_month(month)
    task_service, download_service = _build_services(config)
    analysis_service = _build_analysis_service(config)
    try:
        tasks = task_service.list_tasks_for_month(month=month, page_size=page_size)
        if limit:
            tasks = tasks[:limit]
        _print_month_task_table(f"Analyze {month}", tasks)
        task_reports: list[MonthTaskReport] = []
        for task in tasks:
            task_id = task.task_id
            download_result = download_service.download_task(task_id, force_download=force_download)
            download_report_path = download_result.report_path or ""
            prepared = analysis_service.prepare_editr_batch(task_id)
            if run:
                run_summary = analysis_service.run_editr_batch(prepared)
                console.print(
                    f"[green]analyzed[/green] task={task_id} pass={run_summary.pass_count} warn={run_summary.warn_count} fail={run_summary.fail_count}"
                )
                task_reports.append(
                    MonthTaskReport(
                        task_id=task.task_id,
                        name=task.name,
                        status=task.status,
                        created_at=task.created_at,
                        download_report_path=download_report_path,
                        analysis_output_dir=run_summary.output_dir,
                        qc_path=run_summary.qc_path,
                        summary_path=run_summary.summary_path,
                        total_samples=run_summary.total_samples,
                        pass_count=run_summary.pass_count,
                        warn_count=run_summary.warn_count,
                        fail_count=run_summary.fail_count,
                    )
                )
            else:
                console.print(f"[cyan]prepared[/cyan] task={task_id} bundle={prepared.bundle_dir}")
                task_reports.append(
                    MonthTaskReport(
                        task_id=task.task_id,
                        name=task.name,
                        status=task.status,
                        created_at=task.created_at,
                        download_report_path=download_report_path,
                    )
                )
        month_report = analysis_service.write_month_report(month, task_reports)
        month_table = Table(title=f"Month Summary {month}")
        month_table.add_column("Field", style="cyan")
        month_table.add_column("Value")
        month_table.add_row("Report Dir", month_report.report_dir)
        month_table.add_row("JSON", month_report.json_path)
        month_table.add_row("CSV", month_report.csv_path)
        month_table.add_row("Manifest", month_report.manifest_path)
        month_table.add_row("Tasks", str(month_report.task_count))
        month_table.add_row("Samples", str(month_report.total_samples))
        month_table.add_row("PASS", str(month_report.pass_count))
        month_table.add_row("WARN", str(month_report.warn_count))
        month_table.add_row("FAIL", str(month_report.fail_count))
        console.print(month_table)
        console.print(f"[bold cyan]Next input:[/bold cyan] {month_report.manifest_path}")
    finally:
        task_service.close()
        download_service.close()


@app.command("run-month")
def run_month(
    month: str = typer.Argument(..., help="Month in YYYY-MM."),
    page_size: int = typer.Option(100, min=1, max=200, help="Page size for task discovery."),
    limit: int = typer.Option(0, min=0, help="Optional max number of tasks to process."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    _validate_month(month)
    task_service, download_service = _build_services(config)
    analysis_service = _build_analysis_service(config)
    try:
        tasks = task_service.list_tasks_for_month(month=month, page_size=page_size)
        if limit:
            tasks = tasks[:limit]
        _print_month_task_table(f"Run {month}", tasks)
        task_reports: list[MonthTaskReport] = []
        for task in tasks:
            download_result = download_service.download_task(task.task_id, force_download=force_download)
            run_summary = analysis_service.run_editr_batch(analysis_service.prepare_editr_batch(task.task_id))
            task_reports.append(
                MonthTaskReport(
                    task_id=task.task_id,
                    name=task.name,
                    status=task.status,
                    created_at=task.created_at,
                    download_report_path=download_result.report_path or "",
                    analysis_output_dir=run_summary.output_dir,
                    qc_path=run_summary.qc_path,
                    summary_path=run_summary.summary_path,
                    total_samples=run_summary.total_samples,
                    pass_count=run_summary.pass_count,
                    warn_count=run_summary.warn_count,
                    fail_count=run_summary.fail_count,
                )
            )
            console.print(
                f"[green]completed[/green] task={task.task_id} ab1={len(download_result.ab1_files)} pass={run_summary.pass_count} warn={run_summary.warn_count} fail={run_summary.fail_count}"
            )
        month_report = analysis_service.write_month_report(month, task_reports)
        month_table = Table(title=f"Run Summary {month}")
        month_table.add_column("Field", style="cyan")
        month_table.add_column("Value")
        month_table.add_row("Report Dir", month_report.report_dir)
        month_table.add_row("JSON", month_report.json_path)
        month_table.add_row("CSV", month_report.csv_path)
        month_table.add_row("Manifest", month_report.manifest_path)
        month_table.add_row("Tasks", str(month_report.task_count))
        month_table.add_row("Samples", str(month_report.total_samples))
        month_table.add_row("PASS", str(month_report.pass_count))
        month_table.add_row("WARN", str(month_report.warn_count))
        month_table.add_row("FAIL", str(month_report.fail_count))
        console.print(month_table)
        console.print(f"[bold cyan]Next input:[/bold cyan] {month_report.manifest_path}")
    finally:
        task_service.close()
        download_service.close()


@app.command("submit-month")
def submit_month(
    month: str = typer.Argument(..., help="Month in YYYY-MM."),
    page_size: int = typer.Option(100, min=1, max=200, help="Page size for task discovery."),
    limit: int = typer.Option(0, min=0, help="Optional max number of tasks to process."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    run_month(month=month, page_size=page_size, limit=limit, force_download=force_download, config=config)


@app.command("run-pipeline")
def run_pipeline(
    month: str = typer.Argument(..., help="Month in YYYY-MM."),
    page_size: int = typer.Option(100, min=1, max=200, help="Page size for task discovery."),
    limit: int = typer.Option(0, min=0, help="Optional max number of tasks to process."),
    force_download: bool = typer.Option(False, "--force-download", help="Ignore local cache and download again."),
    config: Path | None = typer.Option(None, exists=True, file_okay=True, dir_okay=False, help="Path to config YAML."),
) -> None:
    run_month(month=month, page_size=page_size, limit=limit, force_download=force_download, config=config)


def _validate_month(month: str) -> None:
    try:
        datetime.strptime(month, "%Y-%m")
    except ValueError as exc:
        raise typer.BadParameter("Month must be in YYYY-MM format.") from exc


def _print_month_task_table(title: str, tasks: list) -> None:
    table = Table(title=title)
    table.add_column("Task ID", style="cyan")
    table.add_column("Name")
    table.add_column("Status", style="green")
    table.add_column("Created At", style="dim")
    for task in tasks:
        table.add_row(task.task_id, task.name or "-", task.status or "-", task.created_at or "-")
    console.print(table)
