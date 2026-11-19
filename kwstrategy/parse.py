"""원본 응답 → 플랫폼별 근거(evidence). 모두 순수 함수 (네트워크 · 시계 · 파일 없음)."""
from __future__ import annotations

import math
import re
import urllib.parse
from collections import Counter
from typing import Any

TAG_RE = re.compile(r"#([0-9A-Za-z가-힣_]+)")
WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")
HTML_RE = re.compile(r"<[^>]+>")
# 어디에나 붙는 태그 — 공략 태그에서는 빼고 따로 보여 준다
GENERIC_TAGS = {
    "fyp", "foryou", "foryoupage", "viral", "추천", "추천추천", "일상", "데일리", "맞팔", "선팔", "좋아요", "좋반", "소통",
    "reels", "reel", "instagood", "instadaily", "daily", "릴스", "인스타그램", "instagram", "tiktok", "틱톡", "shorts",
    "쇼츠", "유튜브", "youtube", "fypシ", "fy", "xyzbca", "trending", "광고", "협찬",
}


def squash(s: str) -> str:
    return re.sub(r"\s+", "", (s or "")).lower()


def strip_html(s: str) -> str:
    return (HTML_RE.sub("", s or "").replace("&quot;", '"').replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")).strip()


def tags_in(text: str) -> list[str]:
    return [t.lower() for t in TAG_RE.findall(text or "")]


def is_generic(tag: str) -> bool:
    t = tag.lower().lstrip("#")
    return t in GENERIC_TAGS or bool(re.fullmatch(r"(.)\1{3,}", t)) or bool(re.fullmatch(r"(추천)+", t))


def evidence(platform: str, status: str, basis: str, **kw: Any) -> dict[str, Any]:
    out = {"platform": platform, "status": status, "basis": basis, "metrics": [], "co_tags": [], "generic_tags": [], "words": [], "related": [], "samples": []}
    out.update(kw)
    return out


def metric(label: str, value: Any, note: str = "") -> dict[str, Any]:
    d = {"label": label, "value": value}
    if note:
        d["note"] = note
    return d


def count_tags(posts: list[dict[str, Any]], keyword: str) -> tuple[list[dict], list[dict]]:
    """posts: [{tags:[...], weight: 재생수 등}] → (공략 후보 태그, 범용 태그). 키워드 자신은 뺀다."""
    me = squash(keyword)
    cnt: Counter[str] = Counter()
    weight: Counter[str] = Counter()
    for p in posts:
        seen = set()
        for t in p.get("tags") or []:
            t = t.lower().lstrip("#")
            if not t or t in seen or squash(t) == me:
                continue
            seen.add(t)
            cnt[t] += 1
            weight[t] += int(p.get("weight") or 0)
    n = len(posts)
    rows = [{"tag": t, "count": c, "of_posts": n, "weight": weight[t]} for t, c in cnt.items()]
    rows.sort(key=lambda r: (-r["count"], -r["weight"], r["tag"]))
    good = [r for r in rows if not is_generic(r["tag"])]
    generic = [r for r in rows if is_generic(r["tag"])]
    return good[:20], generic[:10]


def count_words(texts: list[str], keyword: str, min_len: int = 2) -> list[dict]:
    me = {squash(w) for w in WORD_RE.findall(keyword)} | {squash(keyword)}
    c: Counter[str] = Counter()
    for t in texts:
        for w in set(WORD_RE.findall(strip_html(t))):
            lw = w.lower()
            if len(lw) >= min_len and lw not in me and not lw.isdigit():
                c[lw] += 1
    return [{"word": w, "count": n, "of": len(texts)} for w, n in c.most_common(20)]


def _date(v: Any) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)):  # 초 단위 시각
        import datetime as _dt

        return _dt.datetime.utcfromtimestamp(v if v < 1e12 else v / 1000).date().isoformat()
    return str(v)[:10]


def _num(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- 네이버


def naver_count(v: Any) -> int | str | None:
    """'< 10' 은 0 으로 바꾸지 않고 그대로 둔다."""
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str):
        if "<" in v:
            return "< 10"
        try:
            return int(v.replace(",", "").strip())
        except ValueError:
            return None
    return None


def _vol(v: int | str | None) -> int:
    return v if isinstance(v, int) else (5 if v == "< 10" else 0)


def parse_naver(keyword: str, raw: dict, datalab: dict | None = None) -> dict:
    rows = (raw.get("keywordstool") or {}).get("keywordList") or []
    me = squash(keyword)
    hit = next((r for r in rows if squash(r.get("relKeyword", "")) == me), None)
    basis = "대한민국 · 최근 한 달 · PC와 모바일 따로 · 네이버 검색광고 공식"
    if not hit:
        ev = evidence("naver", "empty", basis)
    else:
        pc, mo = naver_count(hit.get("monthlyPcQcCnt")), naver_count(hit.get("monthlyMobileQcCnt"))
        status = "under10" if pc == "< 10" and mo == "< 10" else ("zero" if pc == 0 and mo == 0 else "ok")
        ev = evidence("naver", status, basis)
        ev["metrics"] += [metric("PC 월 검색", pc), metric("모바일 월 검색", mo), metric("광고 경쟁", hit.get("compIdx") or "")]
        for k, label in (("monthlyAvePcClkCnt", "PC 월 평균 클릭"), ("monthlyAveMobileClkCnt", "모바일 월 평균 클릭"), ("plAvgDepth", "평균 광고 노출 수")):
            if hit.get(k) not in (None, ""):
                ev["metrics"].append(metric(label, hit.get(k)))
    related = []
    for r in rows:
        if squash(r.get("relKeyword", "")) == me:
            continue
        pc, mo = naver_count(r.get("monthlyPcQcCnt")), naver_count(r.get("monthlyMobileQcCnt"))
        related.append({"keyword": r.get("relKeyword"), "pc": pc, "mobile": mo, "total": _vol(pc) + _vol(mo), "competition": r.get("compIdx")})
    related.sort(key=lambda r: -r["total"])
    ev["related"] = related[:30]
    bids = {}
    for dev, b in (raw.get("bids") or {}).items():
        est = b.get("estimate") if isinstance(b, dict) else None
        if est:
            bids[dev.lower()] = {f"{e.get('position')}위": e.get("bid") for e in est}
    if bids:
        ev["metrics"].append(metric("입찰가 추정 (원, 클릭 1번)", bids, "광고 노출 순위별 평균 입찰가 추정 — 키워드 단가. 실제 낙찰가와 다를 수 있음"))
    ev["bids"] = bids
    if datalab:
        ev["trend"] = parse_datalab(datalab)
    return ev


def parse_datalab(raw: dict) -> dict:
    out: dict[str, Any] = {"basis": "상대값 0–100 (기간 안 최고점=100) · 검색 횟수 아님 · 네이버 데이터랩 공식"}
    res = ((raw.get("search") or {}).get("results") or [{}])[0].get("data") or []
    out["search"] = [{"period": d.get("period"), "ratio": round(float(d.get("ratio", 0)), 1)} for d in res]
    best, best_sum = None, 0.0
    for cid, body in (raw.get("shopping") or {}).items():
        data = ((body or {}).get("results") or [{}])[0].get("data") if isinstance(body, dict) else None
        s = sum(float(d.get("ratio", 0)) for d in (data or []))
        if data and s > best_sum:
            best, best_sum = (cid, data), s
    if best:
        from .sources import SHOP_CATEGORIES

        out["shopping_category"] = SHOP_CATEGORIES.get(best[0], best[0])
        out["shopping"] = [{"period": d.get("period"), "ratio": round(float(d.get("ratio", 0)), 1)} for d in best[1]]
        out["shopping_basis"] = "네이버쇼핑 그 분야 안에서 이 키워드 클릭 추이 · 상대값 · 쇼핑인사이트 공식"
    return out


# ---------------------------------------------------------------- 다음


DAUM_LABELS = {"web": "웹문서 수", "vclip": "동영상 수", "image": "이미지 수", "blog": "블로그 글 수", "book": "책 수", "cafe": "카페 글 수"}
ISO_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _http_url(url: Any) -> bool:
    return isinstance(url, str) and url.lower().startswith(("http://", "https://"))


def _daum_title(d: dict, url: str) -> str:
    return strip_html(d.get("title") or d.get("display_sitename") or "")[:80] or url


def parse_daum(keyword: str, raw: dict) -> dict:
    """6종 문서 수 + 종류마다 문서 최대 5개. 실패한 칸({"_error"})은 숫자 · 문서 모두 빠진다. web_recent 는 recent_items 몫."""
    ev = evidence("daum", "ok", "다음 문서 수 · 검색 횟수 아님 · 카카오 공식")
    total_any = False
    for kind, label in DAUM_LABELS.items():
        body = raw.get(kind) or {}
        if not isinstance(body, dict) or "_error" in body:
            continue
        n = (body.get("meta") or {}).get("total_count")
        if n is not None:
            total_any = True
            ev["metrics"].append(metric(label, n))
        for d in (body.get("documents") or [])[:5]:
            url = d.get("url") or d.get("doc_url") or ""  # 이미지는 doc_url (그림이 실린 문서)
            if _http_url(url):
                ev["samples"].append({"title": _daum_title(d, url), "url": url, "published": _date(d.get("datetime")), "kind": kind})
    if not total_any:
        ev["status"] = "empty"
    return ev


# ---------------------------------------------------------------- 네이트 · 줌 (다음 인덱스 대체 연결)

PORTAL_NAMES = {"nate": ("네이트", "nate.com"), "zum": ("줌", "zum.com")}


def _host_in(url: str, domain: str) -> bool:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host == domain or host.endswith("." + domain)


def parse_portal_site(platform: str, keyword: str, raw: dict) -> dict:
    """다음 웹 site:도메인 결과 중 호스트가 그 도메인(또는 하위 도메인)인 문서만. 자체 API · 검색량이 아니다."""
    name, domain = PORTAL_NAMES[platform]
    ev = evidence(platform, "ok", f"{name} 콘텐츠 · 다음 웹 검색 인덱스의 site:{domain} 결과 · 자체 검색 API · 검색량 아님",
                  connection="alternative", native_api=False)
    for d in (raw.get("documents") or []) if isinstance(raw, dict) else []:
        url = d.get("url") or ""
        if _http_url(url) and _host_in(url, domain):
            ev["samples"].append({"title": strip_html(d.get("title", ""))[:80] or url, "url": url, "published": _date(d.get("datetime"))})
    ev["metrics"].append(metric("이번에 가져온 문서", len(ev["samples"])))
    if not ev["samples"]:
        ev["status"] = "empty"
    return ev


# ---------------------------------------------------------------- 구글 자동완성

GOOGLE_VOLUME_NOTE = ("구글 검색량은 --only google_volume(유료, 말 1개 약 0.011달러 · 키워드 플래너 값을 Apify 수집기로)으로 불러요. "
                      "광고 계정 직접 연결(GOOGLE_ADS_DEVELOPER_TOKEN 등)은 2단계 — 아직 안 해요")
BING_VOLUME_NOTE = ("빙 검색량은 마이크로소프트가 미국 · 영국 · 캐나다 · 호주 · 독일 · 프랑스(영어 · 프랑스어 · 독일어)만 내줘요 — "
                    "한국 · 한국어 숫자는 없어요. 광고 계정 직접 연결(BING_ADS_*)도 2단계 — 아직 안 해요")
GOOGLE_VOLUME_BASIS = "구글 광고 키워드 플래너 값 · 한국 · 한국어 · 구글 검색만 · Apify 수집기 aitorsm~keyword-volume 경유 (광고 계정 없이)"
GOOGLE_TREND_BASIS = "구글 트렌드 · 한국 · 최근 12개월 · Apify 수집기 kwerix~google-trends-api 경유"
COMPETITION_KO = {"LOW": "낮음", "MEDIUM": "중간", "HIGH": "높음"}
MONTHS = {m: i for i, m in enumerate(("JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
                                       "OCTOBER", "NOVEMBER", "DECEMBER"), 1)}


def _num(v: Any) -> float | int | None:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_google_volume(asked: list[str], raw: dict) -> list[dict]:
    """키워드 플래너 줄 → [{keyword(넣은 말), google_keyword(구글이 묶은 말), monthly_avg, competition, competition_index,
    cpc_usd, top_bid_usd, monthly[{month, searches}]}]. 넣은 말 순서대로, 구글이 안 준 말은 monthly_avg=None.
    숫자는 받은 그대로 — 없으면 None (지어내지 않음). 띄어쓰기만 다른 말은 구글이 한 줄로 묶는다."""
    items = [r for r in ((raw or {}).get("items") or []) if isinstance(r, dict)]
    by_squash = {}
    for r in items:
        by_squash.setdefault(squash(r.get("keyword", "")), r)
    out = []
    for kw in asked:
        r = by_squash.get(squash(kw))
        if r is None:
            out.append({"keyword": kw, "google_keyword": None, "monthly_avg": None, "note": "구글이 숫자를 주지 않았어요"})
            continue
        monthly = []
        for m in r.get("monthly_searches") or []:
            mi, y, n = MONTHS.get(str(m.get("month", "")).upper()), m.get("year"), _num(m.get("monthly_searches"))
            if mi and isinstance(y, int):
                monthly.append({"month": f"{y:04d}-{mi:02d}", "searches": n})
        monthly.sort(key=lambda x: x["month"])
        lo, hi = _num(r.get("low_top_of_page_bid")), _num(r.get("high_top_of_page_bid"))
        out.append({
            "keyword": kw,
            "google_keyword": r.get("keyword"),
            "monthly_avg": _num(r.get("search_volume")),
            "competition": COMPETITION_KO.get(str(r.get("competition") or "").upper()),
            "competition_index": _num(r.get("competition_index")),
            "cpc_usd": round(r["cpc"], 3) if _num(r.get("cpc")) is not None else None,
            "top_bid_usd": [round(lo, 3), round(hi, 3)] if lo is not None and hi is not None else None,
            "monthly": monthly,
        })
    return out


def parse_google_trend(raw: dict) -> dict:
    """구글 트렌드 한 줄 → 상대 관심도 요약. 0~100 은 '그 기간 가장 높은 때 = 100' 인 상대값 — 검색 횟수가 아니다."""
    items = [r for r in ((raw or {}).get("items") or []) if isinstance(r, dict) and r.get("type", "keyword") == "keyword"]
    if not items:
        return {"status": "empty", "basis": GOOGLE_TREND_BASIS}
    r = items[0]
    url = r.get("trendsUrl") or ""
    return {
        "status": "ok",
        "basis": GOOGLE_TREND_BASIS,
        "scale": "0~100 상대 관심도 (그 기간 가장 높은 때 = 100) — 검색 횟수가 아니에요",
        "period": "최근 12개월",
        "average": _num(r.get("averageInterest")),
        "latest": _num(r.get("latestInterest")),
        "peak_date": r.get("peakDate") or None,
        "slope_pct_per_year": _num(r.get("trendSlopePctPerYear")),
        "rising": [{"query": " ".join(str(q.get("query", "")).split()), "change": q.get("formattedValue"), "breakout": bool(q.get("isBreakout"))}
                   for q in (r.get("risingQueries") or [])[:10] if isinstance(q, dict) and q.get("query")],
        "top": [{"query": " ".join(str(q.get("query", "")).split()), "value": _num(q.get("value"))}
                for q in (r.get("topQueries") or [])[:10] if isinstance(q, dict) and q.get("query")],
        "url": url if _http_url(url) else "",
    }


def parse_google(keyword: str, raw: dict) -> dict:
    """구글 자동완성 추천어 → related (처음 나온 순서 · 겹치면 한 번). 검색량 숫자는 없다 — 지어내지 않는다.
    related 한 줄: {keyword, query(어느 말에서 나왔나), rank(그 말 안 순서, 1부터)}. 키워드 자신 · 넣은 말 그대로는 뺀다."""
    ev = evidence("google", "ok", "구글 자동완성 추천어 · 한국 · 한국어 · 검색량 아님 (순서는 구글이 보여 준 순서) · 키 없는 공개 주소",
                  suggestion_only=True, volume={"status": "skipped", "note": GOOGLE_VOLUME_NOTE})
    me = squash(keyword)
    seen: set[str] = set()
    asked, failed = 0, 0
    for row in (raw.get("queries") or []) if isinstance(raw, dict) else []:
        if not isinstance(row, dict) or "_error" in row:
            failed += 1
            continue
        asked += 1
        q = squash(row.get("q", ""))
        for i, s in enumerate(row.get("suggestions") or []):
            k = " ".join(str(s).split())
            sk = squash(k)
            if not sk or sk == me or sk == q or sk in seen:  # 넣은 말을 그대로 돌려준 것은 뺀다
                continue
            seen.add(sk)
            ev["related"].append({"keyword": k, "query": row.get("q", ""), "rank": i + 1})
    ev["related"] = ev["related"][:40]
    ev["metrics"] += [metric("추천어 수", len(ev["related"]), "겹친 말은 한 번만 · 검색 횟수 아님"), metric("부른 말 수", asked)]
    if failed:
        ev["metrics"].append(metric("실패한 말 수", failed))
    if not ev["related"]:
        ev["status"] = "empty"
    return ev


# ---------------------------------------------------------------- 최신순 자료


def _sort_recent(items: list[dict]) -> list[dict]:
    """발행일 내림차순. 날짜가 없거나 YYYY-MM-DD 모양이 아니면 끝으로 (그 안에서는 받은 순서)."""
    dated = [i for i in items if ISO_DAY_RE.fullmatch(i["published"] or "")]
    undated = [i for i in items if not ISO_DAY_RE.fullmatch(i["published"] or "")]
    return sorted(dated, key=lambda i: i["published"], reverse=True) + undated


def recent_items(source: str, raw: dict) -> list[dict]:
    """daum web_recent / youtube recent → [{title, url, published}] (http/https 만, 발행일 내림차순)."""
    out: list[dict] = []
    if source == "daum":
        body = raw.get("web_recent")
        if not isinstance(body, dict) or "_error" in body:
            return []
        for d in body.get("documents") or []:
            url = d.get("url") or ""
            if _http_url(url):
                out.append({"title": strip_html(d.get("title", ""))[:80] or url, "url": url, "published": _date(d.get("datetime"))})
    elif source == "youtube":
        body = raw.get("recent")
        if not isinstance(body, dict) or "_error" in body:
            return []
        for it in body.get("items") or []:
            vid = (it.get("id") or {}).get("videoId") if isinstance(it.get("id"), dict) else None
            if not vid:
                continue
            sn = it.get("snippet") or {}
            out.append({"title": strip_html(sn.get("title", ""))[:80], "url": f"https://www.youtube.com/watch?v={vid}", "published": _date(sn.get("publishedAt"))})
    return _sort_recent(out)


# ---------------------------------------------------------------- 유튜브


def parse_youtube(keyword: str, raw: dict) -> dict:
    vids = (raw.get("videos") or {}).get("items") or []
    if not vids:  # 통계 호출이 실패하면 검색 결과만
        vids = [{"id": (i.get("id") or {}).get("videoId"), "snippet": i.get("snippet") or {}, "statistics": {}} for i in (raw.get("search") or {}).get("items") or []]
    ev = evidence("youtube", "ok" if vids else "empty", "최근 60일 · 한국 · 관련도순 영상 · 조회수는 영상별 누적 · 유튜브 공식")
    posts, titles = [], []
    for v in vids:
        sn, st = v.get("snippet") or {}, v.get("statistics") or {}
        vid = v.get("id") if isinstance(v.get("id"), str) else (v.get("id") or {}).get("videoId")
        tags = [t.replace(" ", "").lower() for t in (sn.get("tags") or [])] + tags_in(sn.get("title", "")) + tags_in(sn.get("description", ""))
        views = _num(st.get("viewCount"))
        posts.append({"tags": tags, "weight": views or 0})
        titles.append(sn.get("title", ""))
        ev["samples"].append({"title": strip_html(sn.get("title", ""))[:80], "url": f"https://www.youtube.com/watch?v={vid}" if vid else "", "published": _date(sn.get("publishedAt")), "channel": sn.get("channelTitle", ""), "views": views, "likes": _num(st.get("likeCount"))})
    ev["co_tags"], ev["generic_tags"] = count_tags(posts, keyword)
    ev["words"] = count_words(titles, keyword)
    views = sorted(s["views"] for s in ev["samples"] if s["views"] is not None)
    if views:
        ev["metrics"] += [metric("영상 수", len(views)), metric("조회수 가운데값", views[len(views) // 2]), metric("조회수 최고", views[-1])]
    return ev


# ---------------------------------------------------------------- Apify 플랫폼


def _sns(platform: str, keyword: str, items: list[dict], basis: str, get: dict[str, Any], limit: int) -> dict:
    items = items[:limit]
    ev = evidence(platform, "ok" if items else "empty", basis)
    posts, texts, plays = [], [], []
    for it in items:
        tags = get["tags"](it)
        w = get["weight"](it)
        posts.append({"tags": tags, "weight": w or 0})
        texts.append(get["text"](it))
        if w is not None:
            plays.append(w)
        ev["samples"].append({"title": " ".join((get["text"](it) or "").split())[:80], "url": get["url"](it) or "", "published": _date(get["date"](it)), **get["extra"](it)})
    ev["co_tags"], ev["generic_tags"] = count_tags(posts, keyword)
    ev["words"] = count_words(texts, keyword)
    ev["metrics"].append(metric("모은 글 수", len(items)))
    if plays:
        plays.sort()
        ev["metrics"] += [metric(get["weight_label"] + " 가운데값", plays[len(plays) // 2]), metric(get["weight_label"] + " 최고", plays[-1])]
    return ev


def parse_instagram(keyword: str, raw: dict, limit: int = 50) -> dict:
    def tags(it):
        return [t.lower() for t in (it.get("hashtags") or [])] or tags_in(it.get("caption", ""))

    return _sns("instagram", keyword, raw.get("items") or [], "해시태그 최근·인기 게시물에서 함께 쓰인 태그 수 · 게시물 수는 제공 안 됨 · 외부 수집 서비스 경유", {
        "tags": tags,
        "weight": lambda it: _num(it.get("videoPlayCount") or it.get("igPlayCount") or it.get("likesCount")),
        "weight_label": "재생/좋아요",
        "text": lambda it: it.get("caption", ""),
        "url": lambda it: it.get("url"),
        "date": lambda it: it.get("timestamp"),
        "extra": lambda it: {"likes": _num(it.get("likesCount")), "comments": _num(it.get("commentsCount")), "plays": _num(it.get("videoPlayCount") or it.get("igPlayCount"))},
    }, limit)


def parse_tiktok(keyword: str, raw: dict, limit: int = 50) -> dict:
    def tags(it):
        hs = it.get("hashtags") or []
        return [(h.get("name") if isinstance(h, dict) else str(h)).lower() for h in hs if h] or tags_in(it.get("text", ""))

    return _sns("tiktok", keyword, raw.get("items") or [], "해시태그 영상에서 함께 쓰인 태그 수 · 재생수는 영상별 · 외부 수집 서비스 경유", {
        "tags": tags,
        "weight": lambda it: _num(it.get("playCount")),
        "weight_label": "재생수",
        "text": lambda it: it.get("text", ""),
        "url": lambda it: it.get("webVideoUrl"),
        "date": lambda it: it.get("createTimeISO") or it.get("createTime"),
        "extra": lambda it: {"plays": _num(it.get("playCount")), "likes": _num(it.get("diggCount")), "shares": _num(it.get("shareCount"))},
    }, limit)


def parse_threads(keyword: str, raw: dict, limit: int = 30) -> dict:
    def tags(it):
        hs = it.get("hashtags") or []
        return [str(h.get("name") if isinstance(h, dict) else h).lower().lstrip("#") for h in hs if h] or tags_in(it.get("text", ""))

    return _sns("threads", keyword, raw.get("items") or [], "키워드 최신 글 · 글마다 조회 · 좋아요 · 외부 수집 서비스 경유", {
        "tags": tags,
        "weight": lambda it: _num(it.get("view_count") or it.get("like_count")),
        "weight_label": "조회",
        "text": lambda it: it.get("text", ""),
        "url": lambda it: it.get("url"),
        "date": lambda it: it.get("created_at"),
        "extra": lambda it: {"views": _num(it.get("view_count")), "likes": _num(it.get("like_count")), "replies": _num(it.get("reply_count"))},
    }, limit)


def parse_coupang(keyword: str, raw: dict, limit: int = 30) -> dict:
    items = (raw.get("items") or [])[:limit]
    ev = evidence("coupang", "ok" if items else "empty", "쿠팡 검색 상위 상품 · 광고 상품 표시 · 외부 수집 서비스 경유")
    names = []
    for it in items:
        name = it.get("name") or it.get("title") or ""
        names.append(name)
        ev["samples"].append({"title": name[:80], "url": it.get("url", ""), "price": _num(it.get("price")), "rating": it.get("ratingAverage"), "reviews": _num(it.get("ratingCount")), "sponsored": bool(it.get("sponsored")), "rank": _num(it.get("searchRank")), "rocket": bool(it.get("rocketDelivery"))})
    ev["words"] = count_words(names, keyword)
    prices = sorted(s["price"] for s in ev["samples"] if s["price"])
    if prices:
        ev["metrics"] += [metric("상품 수", len(items)), metric("가격 가운데값 (원)", prices[len(prices) // 2]), metric("광고 상품", sum(1 for s in ev["samples"] if s["sponsored"]))]
    return ev


def log_score(v: float, lo: float, hi: float) -> int:
    """v 를 로그 눈금 lo..hi → 0..100."""
    if v <= lo:
        return 0
    return int(min(100, round((math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * 100)))
