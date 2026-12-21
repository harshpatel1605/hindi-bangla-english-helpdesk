"""Application settings loader (no secrets stored in config)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = BASE_DIR / "config" / "settings.json"


@dataclass(frozen=True)
class Settings:
    classifier_mode: str = "local_ml"
    triage_confidence_threshold: float = 0.60
    model_artifact_path: Path = BASE_DIR / "data" / "models" / "classifier_bundle.joblib"
    llm_endpoint: str = ""
    llm_model: str = ""
    llm_api_key: str = ""


def load_settings(path: Path | None = None) -> Settings:
    """Load settings from JSON file and environment variables."""
    cfg_path = path or Path(os.environ.get("HELPDESK_SETTINGS_PATH", DEFAULT_SETTINGS_PATH))
    data: dict[str, object] = {}
    if cfg_path.exists():
        data = json.loads(cfg_path.read_text(encoding="utf-8"))

    rel_model = str(data.get("model_artifact_path", "data/models/classifier_bundle.joblib"))
    model_path = Path(rel_model)
    if not model_path.is_absolute():
        model_path = BASE_DIR / model_path

    return Settings(
        classifier_mode=str(data.get("classifier_mode", "local_ml")),
        triage_confidence_threshold=float(data.get("triage_confidence_threshold", 0.60)),
        model_artifact_path=model_path,
        llm_endpoint=str(data.get("llm_endpoint", "")),
        llm_model=str(data.get("llm_model", "")),
        llm_api_key=os.environ.get("HELPDESK_LLM_API_KEY", ""),
    )
