"""경로와 실행 설정."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RUNS = ROOT / "runs"

DEFAULT_MODEL = "google_genai:gemini-3.1-flash-lite"


def load_env() -> None:
    """프로젝트 루트의 .env를 읽는다. 이미 설정된 환경 변수는 덮어쓰지 않는다."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(ROOT / ".env", override=False)


def model_name() -> str:
    return os.getenv("GUARD_MODEL", DEFAULT_MODEL)


def temperature() -> float:
    return float(os.getenv("GUARD_TEMPERATURE", "0"))


def requests_per_minute() -> float:
    return float(os.getenv("GUARD_RPM", "8"))


def thinking_level() -> str | None:
    """Gemini 생각 수준 (minimal/low/medium/high). 비우면 모델 기본값."""
    return os.getenv("GUARD_THINKING", "low").strip() or None


def timeout_seconds() -> float:
    return float(os.getenv("GUARD_TIMEOUT", "60"))
