"""계획 + 받은 응답 → 최종 결과 JSON (순수)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from . import parse as P
from .intent import classify
from .plan import SourcePlan, volume_keywords
from .strategy import ORDER, headline, platform_strategy, shopping_score, shortform_score

PARSERS = {
    "daum": P.parse_daum,
    "youtube": P.parse_youtube,
    "instagram": P.parse_instagram,
    "threads": P.parse_threads,
    "tiktok": P.parse_tiktok,
    "coupang": P.parse_coupang,
    "nate": lambda kw, raw: P.parse_portal_site("nate", kw, raw),
    "zum": lambda kw, raw: P.parse_portal_site("zum", kw, raw),
    "google": P.parse_google,
}
NO_STRATEGY = ("nate", "zum")  # 다음 인덱스 대체 연결 — 근거만 보여 주고 공략은 내지 않는다
RECENT_SOURCES = (("daum", "daum_web"), ("youtube", "youtube"))
# 의도 분류에 넣는 문서 제목의 출처. 네이버 오픈API(블로그 · 뉴스) 결과는 약관상 넣지 않는다 — 여기 없는 이름은 안 들어간다.
INTENT_SAMPLE_SOURCES = ("daum", "youtube", "nate", "zum", "instagram", "threads", "tiktok", "coupang")
# 검색량 표의 다른 포털 자리. 구글 숫자는 google_volume(키워드 플래너) · google_trend(상대 관심도)를 골랐을 때만.
# 빙은 한국 숫자가 없어 2단계 자리로 둔다.
STAGE2_VOLUMES = (("google", "KR", "ko"), ("bing", "US", "en"))


def _metric(ev: dict, label: str) -> Any:
    return next((m["value"] for m in ev.get("metrics") or [] if m["label"] == label), None)


def intent_samples(evs: dict[str, dict]) -> list[dict]:
    """근거 문서마다 source 를 붙인다 (다음은 종류까지: daum_web · daum_blog …)."""
    out = []
    for src in INTENT_SAMPLE_SOURCES:
        for smp in (evs.get(src) or {}).get("samples") or []:
            name = f"daum_{smp['kind']}" if src == "daum" and smp.get("kind") else src
            out.append({"title": smp.get("title") or "", "url": smp.get("url") or "", "published": smp.get("published") or "", "source": name})
    return out


def google_volume_row(row: dict, kws: list[dict] | None, trend: dict | None, vol_status: str) -> dict:
    """volumes 의 google 줄 채우기. vol_status: google_volume 의 상태 (ok · skipped · no_key · capped · error)."""
    row["status"] = vol_status
    if kws is not None:
        me = kws[0] if kws else {}
        row.update({"period": "최근 12개월 평균 (한 달)", "monthly_avg": me.get("monthly_avg"), "competition": me.get("competition"),
                    "cpc_usd": me.get("cpc_usd"), "keywords": kws, "basis": P.GOOGLE_VOLUME_BASIS,
                    "note": "띄어쓰기만 다른 말은 구글이 한 숫자로 묶어요 (google_keyword 칸) · 클릭 단가는 달러"})
        if me.get("monthly_avg") is None:
            row["status"] = "empty"
    elif vol_status == "skipped":
        row["note"] = P.GOOGLE_VOLUME_NOTE
    if trend is not None:
        row["trend"] = trend
    return row


def volumes(naver: dict, by_plan: dict[str, SourcePlan], data: dict[str, Any] | None = None, status: dict[str, str] | None = None) -> list[dict]:
    """포털별 검색량 표. 나라 · 언어 · 기간이 다르면 더하지 않는다 — 합계 칸 없음.
    data: {"google_volume": [줄...], "google_trend": {...}} (받은 것만), status: 유료 숫자 소스의 상태."""
    data, status = data or {}, status or {}
    rows = [{"portal": "naver", "country": "KR", "language": "ko", "period": "최근 한 달", "status": naver["status"],
             "pc": _metric(naver, "PC 월 검색"), "mobile": _metric(naver, "모바일 월 검색"), "competition": _metric(naver, "광고 경쟁")}]
    for portal, country, lang in STAGE2_VOLUMES:
        p = by_plan.get(portal)
        if portal == "google":
            row = {"portal": portal, "country": country, "language": lang}
            picked = any(by_plan.get(s) and by_plan[s].reason != "skipped" for s in ("google", "google_volume", "google_trend"))
            vol_status = status.get("google_volume", "skipped")
            if not picked:
                rows.append({**row, "status": "skipped"})
                continue
            rows.append(google_volume_row(row, data.get("google_volume"), data.get("google_trend"), vol_status))
            continue
        row = {"portal": portal, "country": country, "language": lang, "status": (p.reason or "not_implemented") if p else "skipped"}
        if row["status"] == "not_implemented":
            row["note"] = P.BING_VOLUME_NOTE
        rows.append(row)
    return rows


def build_report(keyword: str, plans: list[SourcePlan], fetched: dict[str, Any], fetched_at: datetime, counts: dict[str, int] | None = None,
                 today: date | None = None) -> dict[str, Any]:
    """fetched: source → Fetched (ok, raw, usd, error). plans 순서와 상관없이 ORDER 로 낸다.
    today: 의도의 '최근 14일' 기준일 (없으면 fetched_at 날짜)."""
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
    # 유료 숫자 소스 (플랫폼 카드 없음) → volumes 의 google 줄
    data: dict[str, Any] = {}
    data_status: dict[str, str] = {}
    for src in ("google_volume", "google_trend"):
        st = status_of(src)
        data_status[src] = st or "ok"
        if st is None:
            raw = fetched[src].raw
            data[src] = P.parse_google_volume(volume_keywords(keyword)[: by_plan[src].count or 1], raw) if src == "google_volume" else P.parse_google_trend(raw)
    if "google_volume" in data and evs.get("google", {}).get("status") in ("ok", "empty"):
        me = data["google_volume"][0] if data["google_volume"] else {}
        evs["google"]["volume"] = {"status": "ok" if me.get("monthly_avg") is not None else "empty", "monthly_avg": me.get("monthly_avg"),
                                   "period": "최근 12개월 평균 (한 달)", "basis": P.GOOGLE_VOLUME_BASIS}
    naver = evs.get("naver")
    shop, short = shopping_score(naver), shortform_score(evs)
    platforms = []
    for p in ORDER:
        ev = evs[p]
        strat = {} if p in NO_STRATEGY else platform_strategy(keyword, ev, naver)
        platforms.append({"platform": p, "status": ev["status"], "strategy": strat, "evidence": ev})
    recent_evidence = []
    for src, name in RECENT_SOURCES:
        p, f = by_plan.get(src), fetched.get(src)
        if p is None or not p.call or f is None or not f.ok:
            continue
        body = f.raw.get("web_recent" if src == "daum" else "recent")
        if not isinstance(body, dict) or "_error" in body:
            continue  # 부르지 않았거나 실패 → 항목 없음
        recent_evidence.append({"source": name, "order": "date_descending", "items": P.recent_items(src, f.raw)})
    cost = round(sum(getattr(f, "usd", 0.0) for f in fetched.values()), 4)
    return {
        "keyword": keyword,
        "fetched_at": fetched_at.isoformat(timespec="seconds"),
        "summary": {"headline": headline(keyword, shop, short), "shopping": shop, "shortform": short},
        "platforms": platforms,
        "intent": classify(keyword, naver, intent_samples(evs), recent_evidence, today or fetched_at.date()),
        "recent_evidence": recent_evidence,
        "volumes": volumes(evs["naver"], by_plan, data, data_status),
        "cost_usd": cost,
        "errors": errors,
        "rules": [
            "나라 · 기간이 다른 숫자는 더하지 않았어요",
            "월 검색량은 한 달 지표 — '급등' 근거가 아니에요",
            "문서 수 · 게시물 수는 검색 횟수가 아니에요",
            "외부 수집 서비스 값은 근거 칸에 그렇게 적었어요",
            "날짜는 글이 올라온 날(발행일)이에요",
            "네이트 · 줌은 다음 인덱스로 찾은 문서예요 — 자체 검색량이 아니에요",
            "구글은 자동완성 추천어예요 — 검색량이 아니에요",
            "구글 검색량(google_volume)은 키워드 플래너의 12개월 평균이고, 트렌드(google_trend)는 0~100 상대값이에요 — 네이버 숫자와 더하지 않아요",
        ],
    }


def assert_no_secrets(text: str, secrets: list[str]) -> None:
    for s in secrets:
        if s and s in text:
            raise RuntimeError("결과에 키 값이 섞였어요 — 저장하지 않아요")
