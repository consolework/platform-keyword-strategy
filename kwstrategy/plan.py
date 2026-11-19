"""조회 계획 · 예상 비용 (순수 함수)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import ALL_SOURCES, DEFAULT_COUNT, FREE_SOURCES, MAX_COUNT, PAID_PLATFORMS, PAID_SOURCES, STAGE2_SOURCES, START_USD, UNIT_USD


@dataclass(frozen=True)
class SourcePlan:
    source: str
    call: bool
    reason: str = ""  # call=False 일 때: skipped | no_key | capped | not_implemented
    count: int = 0


def normalize_keyword(raw: str) -> str:
    kw = " ".join((raw or "").split())
    if not kw:
        raise ValueError("키워드를 하나 넣어 주세요")
    if len(kw) > 40:
        raise ValueError("키워드는 40자 이내로 넣어 주세요")
    return kw


_MODEL_TAIL = re.compile(r"(\d+세대|\d+)$")


def is_model_name(kw: str) -> bool:
    """새 모델명인가 (끝이 숫자 · 세대). 예: 에어팟프로3, 갤럭시 3세대 → True / 캠핑의자 → False"""
    return bool(_MODEL_TAIL.search((kw or "").replace(" ", "")))


def naver_hints(kw: str) -> list[str]:
    """네이버 연관어 힌트. 새 모델명(끝이 숫자 · 세대)은 연관어를 거의 안 주므로 뿌리말도 같이 넣는다.
    예: 에어팟프로3 → [에어팟프로3, 에어팟프로]"""
    hint = kw.replace(" ", "")
    if not is_model_name(hint):
        return [hint]
    base = _MODEL_TAIL.sub("", hint)
    return [hint, base] if base and base != hint and len(base) >= 2 else [hint]


def parse_only(only: str | None) -> set[str]:
    """--only 값 → 부를 소스 집합. 비면 무료 소스만. 2단계(bing)는 free · all 에 안 들고 이름으로 고를 때만.
    유료 숫자 소스(google_volume · google_trend)는 free 에 안 들고 all 에 든다 (한 번 0.03달러 미만)."""
    if not only:
        return set(FREE_SOURCES)
    picked = {s.strip().lower() for s in only.split(",") if s.strip()}
    alias = {"insta": "instagram", "ig": "instagram", "thread": "threads", "tt": "tiktok", "volume": "google_volume", "trend": "google_trend", "free": "*free", "all": "*all"}
    out: set[str] = set()
    for s in picked:
        s = alias.get(s, s)
        if s == "*free":
            out |= set(FREE_SOURCES)
        elif s == "*all":
            out |= set(ALL_SOURCES) - set(STAGE2_SOURCES)
        elif s in ALL_SOURCES:
            out.add(s)
        else:
            raise ValueError(f"모르는 플랫폼: {s} (가능: {', '.join(ALL_SOURCES)}, free, all)")
    return out


# 구글 자동완성: 키워드 그대로 + 뒤에 붙는 말 몇 개. 한 번 조회에 5번까지.
GOOGLE_SUFFIXES = ("", " ", " vs", " ㄱ", " ㅅ")


def google_queries(kw: str) -> list[str]:
    """구글 자동완성에 넣을 말 (최대 5개). 예: 에어팟프로3 → [에어팟프로3, '에어팟프로3 ', 에어팟프로3 vs, 에어팟프로3 ㄱ, 에어팟프로3 ㅅ]"""
    return [kw + s for s in GOOGLE_SUFFIXES][:5]


def volume_keywords(kw: str) -> list[str]:
    """구글 검색량에 넣을 말 (1~2개 = 1~2줄 요금). 키워드 그대로 + 새 모델명이면 뿌리말.
    예: 에어팟프로3 → [에어팟프로3, 에어팟프로] / 캠핑의자 → [캠핑의자]"""
    return [kw] + naver_hints(kw)[1:]


def data_counts(kw: str) -> dict[str, int]:
    """유료 숫자 소스의 개수 (요금 단위): google_volume = 넣는 말 수, google_trend = 키워드 1개."""
    return {"google_volume": len(volume_keywords(kw)), "google_trend": 1}


def clamp_counts(counts: dict[str, int | None]) -> dict[str, int]:
    return {p: max(1, min(MAX_COUNT[p], int(counts.get(p) or DEFAULT_COUNT[p]))) for p in PAID_PLATFORMS}


def estimate_usd(source: str, count: int) -> float:
    if source not in UNIT_USD:
        return 0.0
    return round(START_USD[source] + UNIT_USD[source] * count, 4)


def make_plan(
    selected: set[str], keys: dict[str, bool], counts: dict[str, int], spent_today: float, daily_cap: float, youtube_left: int = 1_000_000
) -> list[SourcePlan]:
    """고른 것만 부른다. 유료는 오늘 쓴 돈 + 예상이 하루 상한을 넘으면 capped.
    bing 은 고르면 항상 not_implemented (2단계). youtube 는 오늘 남은 조회 수가 0 이하면 capped.
    유료 숫자 소스(google_volume · google_trend)의 개수는 counts 에 없으면 1."""
    plans: list[SourcePlan] = []
    budget = daily_cap - spent_today
    for s in ALL_SOURCES:
        if s not in selected:
            plans.append(SourcePlan(s, False, "skipped"))
            continue
        if s in STAGE2_SOURCES:
            plans.append(SourcePlan(s, False, "not_implemented"))
            continue
        if not keys.get(s):
            plans.append(SourcePlan(s, False, "no_key"))
            continue
        if s in PAID_SOURCES:
            n = counts[s] if s in PAID_PLATFORMS else int(counts.get(s) or 1)
            est = estimate_usd(s, n)
            if est > budget + 1e-9:
                plans.append(SourcePlan(s, False, "capped", n))
                continue
            budget -= est
            plans.append(SourcePlan(s, True, "", n))
        elif s == "youtube" and youtube_left <= 0:
            plans.append(SourcePlan(s, False, "capped"))
        else:
            plans.append(SourcePlan(s, True))
    return plans


def plan_cost(plans: list[SourcePlan]) -> float:
    return round(sum(estimate_usd(p.source, p.count) for p in plans if p.call), 4)
