"""근거 → 플랫폼별 공략 (순수 함수). AI 없이 숫자로만 고른다."""
from __future__ import annotations

from typing import Any

from .parse import log_score, squash
from .plan import is_model_name

ORDER = ("naver", "google", "youtube", "instagram", "threads", "tiktok", "coupang", "daum", "nate", "zum")
HASHTAG_COUNT = {"instagram": 5, "threads": 3, "tiktok": 5, "youtube": 3}


def _tag(s: str) -> str:
    return "#" + s.replace(" ", "").lstrip("#")


def derive_suffix(me: str, other: str) -> str:
    """새 모델명은 네이버에 세부어가 아직 없다. 같은 뿌리(숫자 앞까지 공통 앞글자) 연관어의 꼬리를 빌린다.
    예: 에어팟프로3 + 에어팟수리 → '수리'. 꼬리가 숫자로 시작하거나 앞쪽에 숫자가 있으면
    (에어팟프로2본체 → 2본체, 에어팟3세대본체) 다른 모델이라 버린다. 길이를 지키려고 squash 된 글자를 받는다."""
    n = 0
    while n < min(len(me), len(other)) and me[n] == other[n] and not me[n].isdigit():
        n += 1
    tail = other[n:]
    if n < 2 or not tail or any(c.isdigit() for c in tail[:3]):
        return ""
    return tail


def detail_and_related(keyword: str, naver: dict | None, n: int = 6) -> tuple[list[str], list[str]]:
    """네이버 연관어 → 세부(키워드를 품은 말, 새 모델명이면 같은 뿌리 연관어의 꼬리를 붙인 말도) / 연관(그 밖). 검색량 큰 순.
    꼬리 빌리기는 새 모델명일 때만 (캠핑의자 + 캠핑카 → '캠핑의자 카' 같은 엉뚱한 말 방지)."""
    me = squash(keyword)
    borrow = is_model_name(keyword)
    detail, related, derived = [], [], []
    for r in (naver or {}).get("related") or []:
        k = r.get("keyword") or ""
        sk = squash(k)
        if me in sk:
            detail.append(k)
        else:
            related.append(k)
            tail = derive_suffix(me, sk) if borrow else ""
            if tail and len(sk) == len(k.replace(" ", "")):
                derived.append(f"{keyword} {k.replace(' ', '')[-len(tail):]}")
    for d in derived:
        if len(detail) >= n:
            break
        if d not in detail:
            detail.append(d)
    return detail[:n], related[:n]


def google_compare(keyword: str, ev: dict, n: int = 6) -> list[str]:
    """'키워드 vs X' 추천어에서 X 의 첫 낱말 (비교 대상). 예: 에어팟프로3 vs 버즈4프로 → 버즈4프로"""
    me = squash(keyword)
    out: list[str] = []
    for r in ev.get("related") or []:
        k = r.get("keyword") or ""
        low = k.lower()
        i = low.find(" vs ")
        if i < 0 or squash(k[:i]) != me:
            continue
        rest = k[i + 4:].split()
        word = rest[0] if rest else ""
        if len(word) >= 2 and squash(word) != me and word not in out:
            out.append(word)
    return out[:n]


def google_detail_and_related(keyword: str, ev: dict, n: int = 10) -> tuple[list[str], list[str]]:
    """구글 자동완성 → 세부(키워드를 품은 말) / 연관(키워드를 안 품은 말 + 'vs' 비교 대상).
    세부는 부른 말마다 돌아가며 하나씩 (첫 말 추천어만 몰리지 않게). 그 안 순서는 구글이 보여 준 순서 — 검색량 순 아님."""
    me = squash(keyword)
    by_q: dict[str, list[str]] = {}
    related: list[str] = []
    for r in ev.get("related") or []:
        k = r.get("keyword") or ""
        if " vs " in k.lower():
            continue  # 비교 대상은 google_compare 로
        if me in squash(k):
            by_q.setdefault(r.get("query") or "", []).append(k)
        else:
            related.append(k)
    detail: list[str] = []
    lists = list(by_q.values())
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and x[i] not in detail:
                detail.append(x[i])
    for c in google_compare(keyword, ev):
        if c not in related:
            related.append(c)
    return detail[:n], related[:n]


def google_tails(keyword: str, detail: list[str], n: int = 6) -> list[str]:
    """세부 키워드에서 키워드 바로 뒤에 붙은 말만. 예: 에어팟프로3 노트북 연결 → 노트북 연결"""
    out = []
    for d in detail:
        tail = d[len(keyword):].strip() if d.lower().startswith(keyword.lower()) else ""
        if tail and tail not in out:
            out.append(tail)
    return out[:n]


def _top_tags(ev: dict, n: int) -> list[str]:
    """함께 쓰인 태그. 글이 5개 이상이면 2개 글 이상에 나온 태그만 (글 하나에만 몰린 태그는 잡음)."""
    rows = ev.get("co_tags") or []
    if rows and rows[0].get("of_posts", 0) >= 5:
        rows = [r for r in rows if r["count"] >= 2]
    return [r["tag"] for r in rows][:n]


def _hashtags(keyword: str, ev: dict, n: int, fallback: list[str]) -> list[str]:
    tags = [_tag(keyword)]
    for t in _top_tags(ev, n * 2) + [f.replace(" ", "") for f in fallback]:
        tt = _tag(t)
        if len(tags) >= n:
            break
        if squash(tt) not in {squash(x) for x in tags}:
            tags.append(tt)
    return tags


def _pct(ev: dict, tag: str) -> str:
    for r in ev.get("co_tags") or []:
        if r["tag"] == tag.lstrip("#").lower():
            return f"{r['count']}/{r['of_posts']}개 글"
    return ""


def platform_strategy(keyword: str, ev: dict, naver: dict | None) -> dict[str, Any]:
    p = ev["platform"]
    detail, related = detail_and_related(keyword, naver)
    if ev["status"] not in ("ok", "under10", "zero"):
        return {}
    s: dict[str, Any] = {"core_keywords": [keyword], "detail_keywords": detail, "related_keywords": related, "hashtags": [], "how_to": []}
    if p == "google":
        # 구글은 자동완성 추천어로만 고른다 (네이버 연관어를 섞지 않음). 해시태그는 웹 검색에 안 쓴다.
        g_detail, g_related = google_detail_and_related(keyword, ev)
        tails = google_tails(keyword, g_detail)
        s.update(detail_keywords=g_detail, related_keywords=g_related, compare_with=google_compare(keyword, ev), source="google_autocomplete",
                 detail_note="구글 자동완성 추천어예요 — 검색량 숫자가 아니고, 순서는 구글이 보여 준 순서예요")
        s["how_to"] = [
            "구글 · 블로그 글 제목은 '핵심 키워드 + 자동완성에 붙는 말' 한 줄",
            f"자동완성에 자주 붙는 말: {', '.join(tails[:5])} — 소제목이나 FAQ 질문으로 쓰세요" if tails else "자동완성 추천어가 적어요 — 기본 키워드로 먼저 쓰세요",
            "검색량 숫자는 없어요 — 많이 찾는지는 네이버 검색량 칸으로 확인하세요",
        ]
        if s["compare_with"]:
            s["how_to"].insert(2, f"'vs'로 함께 찾는 비교 대상: {', '.join(s['compare_with'][:4])} — 비교 글 · 영상 주제로")
        return s
    real = {r.get("keyword") for r in (naver or {}).get("related") or []}
    if any(d not in real for d in detail):
        s["detail_note"] = "일부 세부 키워드는 뿌리말 연관어를 키워드에 붙여 만든 후보예요 (검색량 확인 안 됨, 해시태그로는 안 씀)"
    # 해시태그 보충은 실제 검색되는 말만: 네이버에 있는 세부어 + 키워드의 윗말(에어팟프로 · 에어팟)
    me = squash(keyword)
    tag_fill = [d for d in detail if d in real] + [r for r in related if me.startswith(squash(r)) and len(squash(r)) >= 2]
    words = [w["word"] for w in ev.get("words") or []][:6]
    if p == "instagram":
        s["hashtags"] = _hashtags(keyword, ev, HASHTAG_COUNT[p], tag_fill)
        top = _top_tags(ev, 1)
        s["how_to"] = [
            "태그는 3~5개: 키워드 태그 1 + 함께 많이 쓰인 태그 2~3 + 세부 태그 1",
            f"가장 많이 함께 쓰인 태그: #{top[0]} ({_pct(ev, top[0])})" if top else "함께 쓰인 태그가 적어요 — 세부 키워드로 태그를 만드세요",
            "캡션 첫 줄에 핵심 키워드를 그대로 넣고, 비교·후기 말을 붙이세요",
        ]
    elif p == "threads":
        s["hashtags"] = _hashtags(keyword, ev, HASHTAG_COUNT[p], tag_fill)
        s["how_to"] = [
            "스레드는 본문 글이 검색에 걸려요 — 첫 줄에 핵심 키워드를 넣으세요",
            "태그는 1~3개만. 주제 태그 하나를 고른다면 키워드 태그",
            f"최근 글에 자주 나온 말: {', '.join(words[:4])}" if words else "최근 글이 적어요 — 질문형 첫 줄로 반응을 모으세요",
        ]
    elif p == "tiktok":
        s["hashtags"] = _hashtags(keyword, ev, HASHTAG_COUNT[p], tag_fill)
        gen = [g["tag"] for g in ev.get("generic_tags") or []][:3]
        s["how_to"] = [
            "재생수 높은 영상에 붙은 태그를 우선했어요",
            f"범용 태그({', '.join('#' + g for g in gen)})는 공략 태그가 아니라 덤이에요" if gen else "범용 태그(#fyp 등)는 넣어도 되지만 공략 태그는 아니에요",
            "첫 2초 자막에 핵심 키워드",
        ]
    elif p == "youtube":
        s["hashtags"] = _hashtags(keyword, ev, HASHTAG_COUNT[p], tag_fill)
        s["title_words"] = words
        s["how_to"] = [
            "제목 앞쪽에 핵심 키워드, 뒤에 세부 키워드 하나 (예: " + (f"{keyword} {detail[0].replace(keyword, '').strip() or '후기'}" if detail else f"{keyword} 후기") + ")",
            "설명란 끝에 해시태그 3개 — 첫 태그는 키워드",
            f"최근 잘 된 영상 제목에 자주 나온 말: {', '.join(words[:4])}" if words else "최근 영상이 적어요 — 선점 기회",
        ]
    elif p == "naver":
        s["how_to"] = [
            "블로그·쇼핑 제목은 '핵심 키워드 + 세부 키워드' 한 줄",
            "세부 키워드는 검색량 큰 순이에요 — 위에서부터 글 하나씩",
        ]
        if ev.get("bids"):
            mob = ev["bids"].get("mobile", {})
            s["how_to"].append(f"모바일 광고 1위 단가 약 {mob.get('1위', '?')}원 — 높을수록 사려는 사람이 많은 말")
    elif p == "coupang":
        s["product_title_words"] = words
        s["how_to"] = [
            "상품명에 상위 상품이 공통으로 쓰는 말을 넣으세요: " + ", ".join(words[:5]) if words else "상위 상품이 적어요",
            "광고 상품은 순위 근거에서 빼고 보세요",
        ]
    elif p == "daum":
        s["how_to"] = ["다음은 문서 수만 봐요 — 검색 횟수가 아니에요. 문서가 적으면 선점 기회"]
    return s


def shopping_score(naver: dict | None) -> dict[str, Any] | None:
    """쇼핑 관점 점수 (추정): 모바일 1위 입찰가(로그 70원~10,000원 → 0~60) + 광고 경쟁(높음 20 · 중간 10) + 쇼핑 클릭 추이 있으면 20."""
    if not naver or naver.get("status") not in ("ok", "under10", "zero"):
        return None
    bid = (naver.get("bids") or {}).get("mobile", {}).get("1위") or 0
    comp = next((m["value"] for m in naver["metrics"] if m["label"] == "광고 경쟁"), "")
    trend = (naver.get("trend") or {}).get("shopping")
    score = round(log_score(float(bid), 70, 10000) * 0.6) + {"높음": 20, "중간": 10}.get(comp, 0) + (20 if trend else 0)
    return {"score": min(100, score), "parts": {"mobile_bid_1st": bid, "competition": comp, "shopping_trend": bool(trend)}, "note": "추정 지표 — 광고 단가 · 경쟁 · 쇼핑 클릭 추이로 만든 점수"}


def shortform_score(evs: dict[str, dict]) -> dict[str, Any] | None:
    """숏폼 관점 점수 (추정): 유튜브 조회수 · 틱톡 재생수 · 인스타 재생/좋아요 가운데값의 로그 눈금 평균."""
    parts = {}
    for p, label, lo, hi in (("youtube", "조회수 가운데값", 100, 1_000_000), ("tiktok", "재생수 가운데값", 100, 1_000_000), ("instagram", "재생/좋아요 가운데값", 10, 100_000)):
        ev = evs.get(p)
        if not ev or ev.get("status") != "ok":
            continue
        v = next((m["value"] for m in ev["metrics"] if m["label"] == label), None)
        if v is not None:
            parts[p] = {"median": v, "score": log_score(float(v), lo, hi)}
    if not parts:
        return None
    return {"score": round(sum(x["score"] for x in parts.values()) / len(parts)), "parts": parts, "note": "추정 지표 — 플랫폼별 반응 가운데값을 로그 눈금으로"}


def headline(keyword: str, shop: dict | None, short: dict | None) -> str:
    s = shop["score"] if shop else None
    f = short["score"] if short else None
    if s is None and f is None:
        return f"{keyword}: 판단할 자료가 모자라요"
    if s is not None and (f is None or s >= f + 15):
        return f"{keyword}: 쇼핑(구매) 쪽 신호가 더 강해요 (추론)"
    if f is not None and (s is None or f >= s + 15):
        return f"{keyword}: 숏폼 반응 쪽 신호가 더 강해요 (추론)"
    return f"{keyword}: 쇼핑과 숏폼 신호가 비슷해요 (추론)"
