"""계획 + 받은 응답 → 최종 결과 JSON (순수)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from . import parse as P
from .plan import SourcePlan
from .strategy import ORDER, headline, platform_strategy, shopping_score, shortform_score

PARSERS = {
    "daum": P.parse_daum,
    "youtube": P.parse_youtube,
    "instagram": P.parse_instagram,
    "threads": P.parse_threads,
    "tiktok": P.parse_tiktok,
    "coupang": P.parse_coupang,
}


def build_report(keyword: str, plans: list[SourcePlan], fetched: dict[str, Any], fetched_at: datetime, counts: dict[str, int] | None = None) -> dict[str, Any]:
    """fetched: source → Fetched (ok, raw, usd, error). plans 순서와 상관없이 ORDER 로 낸다."""
    by_plan = {p.source: p for p in plans}
    evs: dict[str, dict] = {}
    errors = []

    def status_of(src: str) -> str | None:
        p = by_plan.get(src)
        if p is None or not p.call:
            return p.reason if p else "skipped"
        f = fetched.get(src)
        if f is None or not f.ok:
            errors.append({"source": src, "error": getattr(f, "error", "응답 없음")})
            return "error"
        return None

    # 네이버 = 검색광고 + 데이터랩
    st = status_of("naver")
    dl_fail = status_of("datalab")
    dl_raw = fetched["datalab"].raw if dl_fail is None else None
    if st is None:
        evs["naver"] = P.parse_naver(keyword, fetched["naver"].raw, dl_raw)
    else:
        evs["naver"] = P.evidence("naver", st, "네이버 검색광고")
        if dl_raw:
            evs["naver"]["trend"] = P.parse_datalab(dl_raw)
    for src, fn in PARSERS.items():
        st = status_of(src)
        if st is not None:
            evs[src] = P.evidence(src, st, "")
            continue
        raw = fetched[src].raw
        if counts and src in counts:
            evs[src] = fn(keyword, raw, counts[src])
        else:
            evs[src] = fn(keyword, raw)
    naver = evs.get("naver")
    shop, short = shopping_score(naver), shortform_score(evs)
    platforms = []
    for p in ORDER:
        ev = evs[p]
        platforms.append({"platform": p, "status": ev["status"], "strategy": platform_strategy(keyword, ev, naver), "evidence": ev})
    cost = round(sum(getattr(f, "usd", 0.0) for f in fetched.values()), 4)
    return {
        "keyword": keyword,
        "fetched_at": fetched_at.isoformat(timespec="seconds"),
        "summary": {"headline": headline(keyword, shop, short), "shopping": shop, "shortform": short},
        "platforms": platforms,
        "cost_usd": cost,
        "errors": errors,
        "rules": [
            "나라 · 기간이 다른 숫자는 더하지 않았어요",
            "월 검색량은 한 달 지표 — '급등' 근거가 아니에요",
            "문서 수 · 게시물 수는 검색 횟수가 아니에요",
            "외부 수집 서비스 값은 근거 칸에 그렇게 적었어요",
            "날짜는 글이 올라온 날(발행일)이에요",
        ],
    }


def assert_no_secrets(text: str, secrets: list[str]) -> None:
    for s in secrets:
        if s and s in text:
            raise RuntimeError("결과에 키 값이 섞였어요 — 저장하지 않아요")
