from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import zipfile

from loguru import logger
from app.clients.tsingke_client import TsingkeClient
from app.models.config import Settings
from app.models.task import DownloadPayload
from app.parsers.ab1 import build_ab1_mappings, find_ab1_files
from app.utils.archives import extract_zip


class DownloadService:
    def __init__(self, client: TsingkeClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    @classmethod
    def from_settings(cls, settings: Settings) -> "DownloadService":
        return cls(TsingkeClient(settings), settings)

    def close(self) -> None:
        self.client.close()

    def download_task(self, task_id: str, *, force_download: bool = False) -> DownloadPayload:
        if not force_download:
            cached = self._load_cached_download(task_id)
            if cached is not None:
                logger.info("Using cached download for task {}", task_id)
                return cached

        detail = self.client.get_task_detail(task_id)
        reaction_ids = self.client.extract_reaction_ids(detail.samples)
        reaction_primers = self.client.extract_reaction_primers(detail.samples)
        prepared = self.client.prepare_download(task_id)
        download_root = Path(self.settings.paths.download_root) / datetime.now().strftime("%Y-%m-%d")
        archive_path = download_root / (prepared.filename or f"{task_id}.zip")
        self.client.download_to_path(prepared, archive_path)
        extracted_path = Path(self.settings.paths.extracted_root) / task_id / "raw"
        extract_zip(archive_path, extracted_path)
        ab1_paths = find_ab1_files(extracted_path)
        ab1_files = [str(path) for path in ab1_paths]
        ab1_mappings = build_ab1_mappings(ab1_paths, reaction_primers)
        report_path = self._write_report(task_id, archive_path, extracted_path, reaction_ids, reaction_primers, ab1_mappings)
        return DownloadPayload(
            task_id=task_id,
            reaction_ids=[str(item) for item in reaction_ids],
            primer_names=sorted({item["primer_name"] for item in reaction_primers if item.get("primer_name")}),
            reaction_primers=reaction_primers,
            ab1_mappings=ab1_mappings,
            archive_path=str(archive_path),
            extracted_path=str(extracted_path),
            report_path=str(report_path),
            ab1_files=ab1_files,
        )

    def _load_cached_download(self, task_id: str) -> DownloadPayload | None:
        report_path = Path(self.settings.paths.report_root) / task_id / "summary.json"
        if not report_path.exists():
            return None
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("Cached report unreadable for task {}", task_id)
            return None

        archive_path = Path(payload.get("archive_path", ""))
        extracted_path = Path(payload.get("extracted_path", ""))
        if not self._is_valid_archive(archive_path):
            logger.warning("Cached archive invalid for task {}", task_id)
            return None
        if not extracted_path.exists():
            logger.warning("Cached extracted directory missing for task {}", task_id)
            return None

        ab1_mappings = payload.get("ab1_mappings", [])
        if not isinstance(ab1_mappings, list):
            return None
        ab1_files = []
        for item in ab1_mappings:
            if not isinstance(item, dict):
                continue
            ab1_path = item.get("ab1_path", "")
            if item.get("matched") == "true" and (not ab1_path or not Path(ab1_path).exists()):
                logger.warning("Cached ab1 file missing for task {}: {}", task_id, ab1_path)
                return None
            if ab1_path and Path(ab1_path).exists():
                ab1_files.append(ab1_path)

        reaction_primers = payload.get("reaction_primers", [])
        reaction_ids = payload.get("reaction_ids", [])
        return DownloadPayload(
            task_id=task_id,
            reaction_ids=[str(item) for item in reaction_ids],
            primer_names=sorted({item.get("primer_name", "") for item in reaction_primers if isinstance(item, dict) and item.get("primer_name")}),
            reaction_primers=[item for item in reaction_primers if isinstance(item, dict)],
            ab1_mappings=[item for item in ab1_mappings if isinstance(item, dict)],
            archive_path=str(archive_path),
            extracted_path=str(extracted_path),
            report_path=str(report_path),
            ab1_files=ab1_files,
        )

    @staticmethod
    def _is_valid_archive(archive_path: Path) -> bool:
        if not archive_path.exists() or not zipfile.is_zipfile(archive_path):
            return False
        try:
            with zipfile.ZipFile(archive_path, "r") as handle:
                return handle.testzip() is None
        except (OSError, zipfile.BadZipFile):
            return False

    def _write_report(
        self,
        task_id: str,
        archive_path: Path,
        extracted_path: Path,
        reaction_ids: list[int],
        reaction_primers: list[dict[str, str]],
        ab1_mappings: list[dict[str, str]],
    ) -> Path:
        report_dir = Path(self.settings.paths.report_root) / task_id
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / "summary.json"
        summary = {
            "task_id": task_id,
            "archive_path": str(archive_path),
            "extracted_path": str(extracted_path),
            "reaction_ids": [str(item) for item in reaction_ids],
            "reaction_primers": reaction_primers,
            "ab1_mappings": ab1_mappings,
        }
        report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return report_path
