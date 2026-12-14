import os
from pathlib import Path

from dotenv import dotenv_values


# Resolve from this file so local runs work regardless of the current directory.
# Docker receives the same variables through Compose's env_file.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def environment_value(name: str, default: str = "") -> str:
    values = dotenv_values(ENV_FILE) if ENV_FILE.is_file() else {}
    return os.environ.get(name, values.get(name) or default).strip()


def gemini_settings() -> tuple[str, str]:
    # Read on each explicit check, allowing local .env edits without a restart.
    # Environment variables (including Docker's) take precedence over the file.
    values = dotenv_values(ENV_FILE) if ENV_FILE.is_file() else {}
    key = os.environ.get("GEMINI_API_KEY", values.get("GEMINI_API_KEY") or "").strip()
    model = os.environ.get("GEMINI_MODEL", values.get("GEMINI_MODEL") or "").strip()
    return key, model or "gemini-flash-lite-latest"
