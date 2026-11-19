"""설정 · 키 · 가격표. 키 값은 이 모듈 밖으로 문자열로 내보내지 않는다(로그 · 결과 금지)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 무료 소스 / 유료(Apify) 플랫폼
FREE_SOURCES = ("naver", "datalab", "daum", "youtube")
PAID_PLATFORMS = ("threads", "instagram", "tiktok", "coupang")
ALL_SOURCES = FREE_SOURCES + PAID_PLATFORMS

# Apify 1개당 값 (2026-11-19 실측) + 실행 1번 시작 값
UNIT_USD = {"threads": 0.008, "instagram": 0.0023, "tiktok": 0.002, "coupang": 0.006}
START_USD = {"threads": 0.0, "instagram": 0.0, "tiktok": 0.0, "coupang": 0.005}
DEFAULT_COUNT = {"threads": 5, "instagram": 10, "tiktok": 10, "coupang": 5}
MAX_COUNT = {"threads": 30, "instagram": 50, "tiktok": 50, "coupang": 30}

DEFAULT_ACTORS = {
    "instagram": "apify~instagram-hashtag-scraper",
    "tiktok": "clockworks~tiktok-hashtag-scraper",
    "threads": "watcher.data~search-threads-by-keywords",
    "coupang": "zen-studio~coupang-search-scraper",
}

SECRET_NAMES = (
    "APIFY_TOKEN",
    "NAVER_SEARCHAD_API_KEY",
    "NAVER_SEARCHAD_SECRET_KEY",
    "NAVER_SEARCHAD_CUSTOMER_ID",
    "NAVER_OPENAPI_CLIENT_ID",
    "NAVER_OPENAPI_CLIENT_SECRET",
    "KAKAO_REST_API_KEY",
    "YOUTUBE_API_KEY",
    "GEMINI_API_KEY",
)


def load_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


@dataclass
class Config:
    env: dict[str, str] = field(default_factory=dict, repr=False)
    data_dir: Path = ROOT / "data"

    @classmethod
    def load(cls, env_file: Path | None = None) -> "Config":
        env = load_dotenv(env_file or ROOT / ".env")
        env.update({k: v for k, v in os.environ.items() if k in SECRET_NAMES or k.startswith(("ACTOR_", "APIFY_MAX", "DAILY_USD"))})
        return cls(env=env)

    def key(self, name: str) -> str:
        return self.env.get(name, "")

    def has(self, *names: str) -> bool:
        return all(self.env.get(n) for n in names)

    def actor(self, platform: str) -> str:
        return self.env.get(f"ACTOR_{'IG_HASHTAG' if platform == 'instagram' else platform.upper()}", DEFAULT_ACTORS[platform])

    @property
    def run_cap_usd(self) -> float:
        return float(self.env.get("APIFY_MAX_USD_PER_RUN", "0.10"))

    @property
    def daily_cap_usd(self) -> float:
        return float(self.env.get("DAILY_USD_CAP", "2.00"))

    def secrets(self) -> list[str]:
        """결과 · 로그에 섞여 들어가지 않았는지 검사할 값들."""
        return [v for k, v in self.env.items() if k in SECRET_NAMES and len(v) >= 6]

    def key_state(self) -> dict[str, bool]:
        return {
            "naver": self.has("NAVER_SEARCHAD_API_KEY", "NAVER_SEARCHAD_SECRET_KEY", "NAVER_SEARCHAD_CUSTOMER_ID"),
            "datalab": self.has("NAVER_OPENAPI_CLIENT_ID", "NAVER_OPENAPI_CLIENT_SECRET"),
            "daum": self.has("KAKAO_REST_API_KEY"),
            "youtube": self.has("YOUTUBE_API_KEY"),
            **{p: self.has("APIFY_TOKEN") for p in PAID_PLATFORMS},
        }
