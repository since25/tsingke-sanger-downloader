from __future__ import annotations

from pathlib import Path
from typing import Any


def find_ab1_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() == ".ab1")


def build_ab1_mappings(ab1_files: list[Path], reaction_primers: list[dict[str, str]]) -> list[dict[str, str]]:
    mappings: list[dict[str, str]] = []
    remaining = list(reaction_primers)
    for ab1_file in ab1_files:
        match = _match_ab1(ab1_file, remaining)
        record: dict[str, str] = {"ab1_path": str(ab1_file)}
        if match is None:
            record["matched"] = "false"
            mappings.append(record)
            continue
        record.update(match)
        record["matched"] = "true"
        mappings.append(record)
        if match in remaining:
            remaining.remove(match)
    return mappings


def _match_ab1(ab1_file: Path, reaction_primers: list[dict[str, str]]) -> dict[str, str] | None:
    stem = ab1_file.stem
    suffix = stem.rsplit("_", 1)[-1] if "_" in stem else stem

    for candidate in reaction_primers:
        last_no = candidate.get("last_no", "")
        if last_no and (last_no.endswith(suffix) or last_no in stem):
            return candidate

    parts = stem.split("_")
    prefix = parts[0] if parts else ""
    primer_name = parts[1] if len(parts) > 1 else ""
    for candidate in reaction_primers:
        if candidate.get("sample_name") == prefix and candidate.get("primer_name") == primer_name:
            return candidate
    return None
