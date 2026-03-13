from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile


def extract_zip(archive_path: Path, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive_path) as archive:
        archive.extractall(target_dir)
    return target_dir
