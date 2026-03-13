from __future__ import annotations

import csv
import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from app.models.config import Settings
from app.models.task import EditrJob, EditrPreparationResult, EditrRunSummary, MonthReport, MonthTaskReport


class AnalysisService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @classmethod
    def from_settings(cls, settings: Settings) -> "AnalysisService":
        return cls(settings)

    def prepare_editr_batch(self, task_id: str) -> EditrPreparationResult:
        report_path = Path(self.settings.paths.report_root) / task_id / "summary.json"
        if not report_path.exists():
            raise FileNotFoundError(f"Download report not found: {report_path}")

        summary = yaml.safe_load(report_path.read_text(encoding="utf-8"))
        target_config = self._load_target_config()
        jobs = self._build_jobs(summary, target_config)

        bundle_dir = Path(self.settings.paths.report_root) / task_id / self.settings.editr.batch_output_dirname
        files_dir = bundle_dir / "files"
        output_dir = bundle_dir / "output"
        files_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)

        copied_jobs = [self._copy_job_files(job, files_dir) for job in jobs]
        self._write_jobs_csv(bundle_dir / "jobs.csv", copied_jobs)
        self._write_patched_global(bundle_dir / "global.R")
        self._write_qc_config(bundle_dir / "qc_config.json")

        return EditrPreparationResult(
            task_id=task_id,
            bundle_dir=str(bundle_dir),
            params_csv=str(bundle_dir / "jobs.csv"),
            runner_script=self.settings.editr.runner_script,
            jobs=copied_jobs,
        )

    def run_editr_batch(self, prepared: EditrPreparationResult) -> EditrRunSummary:
        subprocess.run(
            ["Rscript", self.settings.editr.runner_script, prepared.bundle_dir],
            check=True,
            cwd=Path.cwd(),
        )
        return self._collect_run_summary(prepared)

    def _load_target_config(self) -> dict[str, Any]:
        path = Path(self.settings.editr.target_config)
        if not path.exists():
            raise FileNotFoundError(f"EditR target config not found: {path}")
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        targets = payload.get("targets")
        if not isinstance(targets, dict):
            raise ValueError("editr_targets.yaml must contain a top-level 'targets' mapping.")
        normalized: dict[str, Any] = {}
        for key, value in targets.items():
            normalized[key] = value
            aliases = value.get("aliases", []) if isinstance(value, dict) else []
            if isinstance(aliases, list):
                for alias in aliases:
                    normalized[str(alias)] = value
        return normalized

    def _build_jobs(self, summary: dict[str, Any], target_config: dict[str, Any]) -> list[EditrJob]:
        jobs: list[EditrJob] = []
        for mapping in summary.get("ab1_mappings", []):
            if mapping.get("matched") != "true":
                continue
            primer_name = mapping.get("primer_name", "")
            target = target_config.get(primer_name)
            if not target:
                continue
            guide_sequence = str(target.get("guide_sequence", "")).strip()
            target_base = str(target.get("target_base", "")).strip().upper()
            edited_base = str(target.get("edited_base", "")).strip().upper()
            if not guide_sequence or not target_base or not edited_base:
                continue
            jobs.append(
                EditrJob(
                    sample_name=mapping.get("sample_name", ""),
                    sample_file=Path(mapping["ab1_path"]).name,
                    guide_sequence=guide_sequence,
                    target_base=target_base,
                    edited_base=edited_base,
                    p_value=float(target.get("p_value", 0.01)),
                    primer_name=primer_name,
                    reaction_id=mapping.get("reaction_id", ""),
                    reaction_no=mapping.get("reaction_no", ""),
                    ab1_path=mapping.get("ab1_path", ""),
                )
            )
        if not jobs:
            raise ValueError("No EditR jobs were built. Check editr_targets.yaml and ab1 mappings.")
        return jobs

    def _copy_job_files(self, job: EditrJob, files_dir: Path) -> EditrJob:
        sample_src = Path(job.ab1_path)
        shutil.copy2(sample_src, files_dir / sample_src.name)
        return job.model_copy(update={"sample_file": sample_src.name})

    def _write_jobs_csv(self, path: Path, jobs: list[EditrJob]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "sample_name",
                    "sample_file",
                    "guide_sequence",
                    "target_base",
                    "edited_base",
                    "p_value",
                    "primer_name",
                    "reaction_id",
                    "reaction_no",
                ]
            )
            for job in jobs:
                writer.writerow(
                    [
                        job.sample_name,
                        job.sample_file,
                        job.guide_sequence,
                        job.target_base,
                        job.edited_base,
                        job.p_value,
                        job.primer_name,
                        job.reaction_id,
                        job.reaction_no,
                    ]
                )

    def _write_patched_global(self, path: Path) -> None:
        source_path = Path(self.settings.editr.root_dir) / "global.R"
        content = source_path.read_text(encoding="utf-8")
        for library_call in [
            "library(shiny)\n",
            "library(cowplot)\n",
            "library(gridExtra)\n",
            "library(rmarkdown)\n",
            "library(plotly)\n",
            "library(yaml)\n",
            "library(foreach)\n",
            "library(plyr)\n",
            "library(optparse)\n",
            "library(readr)\n",
            "library(readxl)\n",
            "library(DT)\n",
        ]:
            content = content.replace(library_call, "")
        path.write_text(content, encoding="utf-8")

    def _write_qc_config(self, path: Path) -> None:
        path.write_text(json.dumps(self.settings.editr.qc, ensure_ascii=False, indent=2), encoding="utf-8")

    def _collect_run_summary(self, prepared: EditrPreparationResult) -> EditrRunSummary:
        output_dir = Path(prepared.bundle_dir) / "output"
        qc_path = output_dir / "qc_results.csv"
        summary_path = output_dir / "summary_results.csv"
        raw_path = output_dir / "raw_results.csv"
        qc_rows: list[dict[str, str]] = []
        if qc_path.exists():
            with qc_path.open("r", encoding="utf-8", newline="") as handle:
                qc_rows = list(csv.DictReader(handle))
        counter = Counter(row.get("qc_status", "UNKNOWN") for row in qc_rows)
        return EditrRunSummary(
            task_id=prepared.task_id,
            output_dir=str(output_dir),
            qc_path=str(qc_path),
            summary_path=str(summary_path),
            raw_path=str(raw_path),
            total_samples=len(qc_rows),
            pass_count=counter.get("PASS", 0),
            warn_count=counter.get("WARN", 0),
            fail_count=counter.get("FAIL", 0),
            qc_rows=qc_rows,
        )

    def write_month_report(self, month: str, task_reports: list[MonthTaskReport]) -> MonthReport:
        report_dir = Path(self.settings.paths.report_root) / "monthly" / month
        report_dir.mkdir(parents=True, exist_ok=True)
        json_path = report_dir / "month_summary.json"
        csv_path = report_dir / "month_summary.csv"
        manifest_path = report_dir / "pipeline_manifest.json"

        month_report = MonthReport(
            month=month,
            report_dir=str(report_dir),
            json_path=str(json_path),
            csv_path=str(csv_path),
            manifest_path=str(manifest_path),
            task_count=len(task_reports),
            total_samples=sum(item.total_samples for item in task_reports),
            pass_count=sum(item.pass_count for item in task_reports),
            warn_count=sum(item.warn_count for item in task_reports),
            fail_count=sum(item.fail_count for item in task_reports),
            tasks=task_reports,
        )

        json_path.write_text(month_report.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "task_id",
                    "name",
                    "status",
                    "created_at",
                    "download_report_path",
                    "analysis_output_dir",
                    "qc_path",
                    "summary_path",
                    "total_samples",
                    "pass_count",
                    "warn_count",
                    "fail_count",
                ],
            )
            writer.writeheader()
            for item in task_reports:
                writer.writerow(item.model_dump())
        manifest = self._build_pipeline_manifest(month, task_reports)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return month_report

    def _build_pipeline_manifest(self, month: str, task_reports: list[MonthTaskReport]) -> dict[str, Any]:
        tasks_payload: list[dict[str, Any]] = []
        samples_payload: list[dict[str, Any]] = []

        for task_report in task_reports:
            task_summary_path = Path(task_report.download_report_path) if task_report.download_report_path else None
            task_summary = {}
            if task_summary_path and task_summary_path.exists():
                task_summary = json.loads(task_summary_path.read_text(encoding="utf-8"))

            reaction_mappings = task_summary.get("ab1_mappings", []) if isinstance(task_summary, dict) else []
            reaction_index = {
                str(item.get("reaction_id", "")): item
                for item in reaction_mappings
                if isinstance(item, dict) and item.get("reaction_id")
            }

            jobs_path = Path(task_report.analysis_output_dir).parent / "jobs.csv" if task_report.analysis_output_dir else None
            jobs_index: dict[str, dict[str, str]] = {}
            if jobs_path and jobs_path.exists():
                with jobs_path.open("r", encoding="utf-8", newline="") as handle:
                    jobs_index = {
                        row.get("reaction_id", ""): row
                        for row in csv.DictReader(handle)
                        if row.get("reaction_id")
                    }

            qc_index: dict[str, dict[str, str]] = {}
            if task_report.qc_path and Path(task_report.qc_path).exists():
                with Path(task_report.qc_path).open("r", encoding="utf-8", newline="") as handle:
                    qc_index = {
                        row.get("reaction_id", ""): row
                        for row in csv.DictReader(handle)
                        if row.get("reaction_id")
                    }

            summary_index: dict[str, dict[str, str]] = {}
            if task_report.summary_path and Path(task_report.summary_path).exists():
                with Path(task_report.summary_path).open("r", encoding="utf-8", newline="") as handle:
                    summary_index = {
                        row.get("reaction_id", ""): row
                        for row in csv.DictReader(handle)
                        if row.get("reaction_id")
                    }

            task_payload = task_report.model_dump()
            task_payload["reaction_count"] = len(task_summary.get("reaction_ids", [])) if isinstance(task_summary, dict) else 0
            task_payload["matched_ab1_count"] = sum(
                1 for item in reaction_mappings if isinstance(item, dict) and item.get("matched") == "true"
            )
            tasks_payload.append(task_payload)

            for reaction_id, mapping in reaction_index.items():
                job = jobs_index.get(reaction_id, {})
                qc = qc_index.get(reaction_id, {})
                summary = summary_index.get(reaction_id, {})
                samples_payload.append(
                    {
                        "month": month,
                        "task_id": task_report.task_id,
                        "task_name": task_report.name,
                        "task_created_at": task_report.created_at,
                        "reaction_id": reaction_id,
                        "reaction_no": mapping.get("reaction_no", ""),
                        "sample_name": mapping.get("sample_name", ""),
                        "primer_name": mapping.get("primer_name", ""),
                        "ab1_path": mapping.get("ab1_path", ""),
                        "last_no": mapping.get("last_no", ""),
                        "matched": mapping.get("matched", ""),
                        "guide_sequence": job.get("guide_sequence", ""),
                        "target_base": job.get("target_base", ""),
                        "edited_base": job.get("edited_base", ""),
                        "qc_status": qc.get("qc_status", ""),
                        "qc_message": qc.get("qc_message", ""),
                        "guide_min_purity": qc.get("guide_min_purity", ""),
                        "guide_mean_purity": qc.get("guide_mean_purity", ""),
                        "max_edit_rate": summary.get("Max_Edit_Rate", ""),
                        "top_position": summary.get("Top_Position", ""),
                        "top_position_edit_rate": summary.get("Top_Position_Edit_Rate", ""),
                        "non_target_edit_rate_at_top_position": summary.get("Non_Target_Edit_Rate_at_Top_Position", ""),
                    }
                )

        return {
            "month": month,
            "task_count": len(tasks_payload),
            "sample_count": len(samples_payload),
            "tasks": tasks_payload,
            "samples": samples_payload,
        }
