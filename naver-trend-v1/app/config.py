"""Configuration only; never search parent directories for credentials."""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
WINDOW_DAYS = 90
WEIGHTS = {"change_7d": .40, "change_3d": .25,
           "shopping_momentum": .25, "persistence": .10}
# Compute in a per-keyword 0..100 scale within ONE collected window.
BASELINE_FLOOR = 5.0
CHANGE_CLIP = 300.0
FULL_SCORE_CHANGE = 100.0
CONFIDENCE_DAYS = 14
PERSISTENCE_STEP = 1.0
TIMEOUT = (5, 30)
MAX_ATTEMPTS = 3
REQUEST_INTERVAL = .25
MAX_CALLS_PER_RUN = 900


def yesterday():
    return datetime.now(timezone(timedelta(hours=9))).date() - timedelta(days=1)


def credentials():
    load_dotenv(ROOT / ".env", override=False)
    provider = os.getenv("NAVER_API_PROVIDER", "hub").strip()
    if provider not in {"hub", "legacy"}:
        raise ValueError("NAVER_API_PROVIDER는 hub 또는 legacy여야 합니다.")
    values = [os.getenv(k, "").strip() for k in
              ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET")]
    if any(not v or v.startswith("your_") for v in values):
        raise ValueError("프로젝트 .env에 NAVER_CLIENT_ID / NAVER_CLIENT_SECRET을 입력하세요.")
    if provider == "legacy" and yesterday().isoformat() >= "2027-06-30":
        raise ValueError("기존 API 지원 기간이 끝났습니다. HUB 키와 provider=hub를 사용하세요.")
    return *values, provider
