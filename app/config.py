from __future__ import annotations

from pathlib import Path

import yaml

from app.models.config import Settings


def load_settings(config_path: Path | None = None) -> Settings:
    path = config_path or Path("config.yaml")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return Settings.model_validate(data)
