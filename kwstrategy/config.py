"""설정 · 키 · 가격표. 키 값은 이 모듈 밖으로 문자열로 내보내지 않는다(로그 · 결과 금지)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 무료 소스 / 2단계 자리(계정 필요, 아직 안 부름) / 유료(Apify) 플랫폼
# google = 키 없는 공개 자동완성 (검색량 아님). 구글 검색량은 유료 google_volume (아래 PAID_DATA).
FREE_SOURCES = ("naver", "datalab", "daum", "youtube", "nate", "zum", "google")
STAGE2_SOURCES = ("bing",)
PAID_PLATFORMS = ("threads", "instagram", "tiktok", "coupang")
# 유료(Apify) 숫자 소스 — 플랫폼 카드가 아니라 volumes 표의 google 줄을 채운다.
# google_volume = 구글 광고 키워드 플래너 월 검색량 (광고 계정 없이 수집기 경유), google_trend = 구글 트렌드 0~100 상대 관심도
PAID_DATA = ("google_volume", "google_trend")
PAID_SOURCES = PAID_PLATFORMS + PAID_DATA
ALL_SOURCES = FREE_SOURCES + STAGE2_SOURCES + PAID_PLATFORMS + PAID_DATA

# 유튜브 하루 조회 상한 (조회 수 기준)
DEFAULT_YOUTUBE_CAP = 40

# 본 이름이 비면 보는 다른 이름 (portal-search-intent .env 와 같이 쓰려고)
KEY_ALIASES = {
    "NAVER_SEARCHAD_API_KEY": "NAVER_AD_API_KEY",
    "NAVER_SEARCHAD_SECRET_KEY": "NAVER_AD_SECRET_KEY",
    "NAVER_SEARCHAD_CUSTOMER_ID": "NAVER_AD_CUSTOMER_ID",
}

# Apify 1개당 값 (2026-11-19 실측) + 실행 1번 시작 값
# google_volume: 키워드 1줄 0.01067 (BRONZE 요금, 2줄 실측 0.02139) · google_trend: 키워드 1개 0.0015 (가격표)
UNIT_USD = {"threads": 0.008, "instagram": 0.0023, "tiktok": 0.002, "coupang": 0.006, "google_volume": 0.01067, "google_trend": 0.0015}
START_USD = {"threads": 0.0, "instagram": 0.0, "tiktok": 0.0, "coupang": 0.005, "google_volume": 0.00005, "google_trend": 0.00005}
DEFAULT_COUNT = {"threads": 5, "instagram": 10, "tiktok": 10, "coupang": 5}
MAX_COUNT = {"threads": 30, "instagram": 50, "tiktok": 50, "coupang": 30}

DEFAULT_ACTORS = {
    "instagram": "apify~instagram-hashtag-scraper",
    "tiktok": "clockworks~tiktok-hashtag-scraper",
    "threads": "watcher.data~search-threads-by-keywords",
    "coupang": "zen-studio~coupang-search-scraper",
    "google_volume": "aitorsm~keyword-volume",
    "google_trend": "kwerix~google-trends-api",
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
    # 별칭
    *KEY_ALIASES.values(),
    # 2단계 (구글 · 빙 광고 계정) — 아직 안 부르지만 값이 섞이지 않게 검사한다
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CLIENT_ID",
    "GOOGLE_ADS_CLIENT_SECRET",
    "GOOGLE_ADS_REFRESH_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "BING_ADS_DEVELOPER_TOKEN",
    "BING_ADS_CLIENT_ID",
    "BING_ADS_CLIENT_SECRET",
    "BING_ADS_REFRESH_TOKEN",
    "BING_ADS_CUSTOMER_ID",
    "BING_ADS_ACCOUNT_ID",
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
        # 프로세스 환경변수(Fly 비밀값 등)는 키 · 상한 · 수집기 이름 · 서버 토큰만 받는다
        env.update({k: v for k, v in os.environ.items()
                    if k in SECRET_NAMES or k == "KW_SERVER_TOKEN" or k.startswith(("ACTOR_", "APIFY_MAX", "DAILY_USD", "DAILY_YOUTUBE_CAP", "DAILY_AI_CAP"))})
        data_dir = os.environ.get("KW_DATA_DIR")
        return cls(env=env, data_dir=Path(data_dir)) if data_dir else cls(env=env)

    def key(self, name: str) -> str:
        """본 이름이 비면 별칭(KEY_ALIASES)을 본다."""
        return self.env.get(name) or self.env.get(KEY_ALIASES.get(name, ""), "")

    def has(self, *names: str) -> bool:
        return all(self.key(n) for n in names)

    def actor(self, platform: str) -> str:
        return self.env.get(f"ACTOR_{'IG_HASHTAG' if platform == 'instagram' else platform.upper()}", DEFAULT_ACTORS[platform])

    @property
    def run_cap_usd(self) -> float:
        return float(self.env.get("APIFY_MAX_USD_PER_RUN", "0.10"))

    @property
    def daily_cap_usd(self) -> float:
        return float(self.env.get("DAILY_USD_CAP", "2.00"))

    @property
    def youtube_cap(self) -> int:
        return int(self.env.get("DAILY_YOUTUBE_CAP") or DEFAULT_YOUTUBE_CAP)

    def secrets(self) -> list[str]:
        """결과 · 로그에 섞여 들어가지 않았는지 검사할 값들."""
        return [v for k, v in self.env.items() if (k in SECRET_NAMES or k == "KW_SERVER_TOKEN") and len(v) >= 6]

    def key_state(self) -> dict[str, bool]:
        return {
            "naver": self.has("NAVER_SEARCHAD_API_KEY", "NAVER_SEARCHAD_SECRET_KEY", "NAVER_SEARCHAD_CUSTOMER_ID"),
            "datalab": self.has("NAVER_OPENAPI_CLIENT_ID", "NAVER_OPENAPI_CLIENT_SECRET"),
            "daum": self.has("KAKAO_REST_API_KEY"),
            "youtube": self.has("YOUTUBE_API_KEY"),
            # 네이트 · 줌 = 카카오(다음 웹 검색 site:) 로 찾는다
            "nate": self.has("KAKAO_REST_API_KEY"),
            "zum": self.has("KAKAO_REST_API_KEY"),
            # 구글 자동완성은 키가 필요 없다. 구글 검색량은 google_volume(Apify). 광고 계정 직접 연결은 2단계 — 키 있음/없음만 보여 준다
            "google": True,
            "google_ads": self.has("GOOGLE_ADS_DEVELOPER_TOKEN"),
            # 2단계: 키가 있어도 아직 not_implemented (plan 에서 정함)
            "bing": self.has("BING_ADS_DEVELOPER_TOKEN"),
            **{p: self.has("APIFY_TOKEN") for p in PAID_SOURCES},
        }
