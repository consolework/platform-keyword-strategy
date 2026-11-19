"""소스 호출 (부수효과는 여기만). 각 함수는 Fetched 를 돌려주고 예외를 밖으로 내지 않는다.

키 값은 요청 헤더에만 쓰고, 오류 글에서도 지운다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from .config import Config
from .plan import SourcePlan

TIMEOUT = 50
SHOP_CATEGORIES = {
    "50000000": "패션의류", "50000001": "패션잡화", "50000002": "화장품/미용", "50000003": "디지털/가전",
    "50000004": "가구/인테리어", "50000005": "출산/육아", "50000006": "식품", "50000007": "스포츠/레저",
    "50000008": "생활/건강", "50000009": "여가/생활편의",
}


@dataclass
class Fetched:
    source: str
    ok: bool
    raw: dict[str, Any] = field(default_factory=dict)
    usd: float = 0.0
    error: str = ""
    secs: float = 0.0


class Http:
    """얇은 HTTP. 시험에서 바꿔 끼운다."""

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def _scrub(self, text: str) -> str:
        for s in self.cfg.secrets():
            text = text.replace(s, "***")
        return text[:300]

    def request(self, method: str, url: str, headers: dict | None = None, body: Any = None, timeout: int = TIMEOUT) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        h = {"User-Agent": "kw-strategy/0.1", **(headers or {})}
        if data is not None:
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode("utf-8", "replace")
                code = r.status
        except urllib.error.HTTPError as e:
            return e.code, {"_error": self._scrub(e.read().decode("utf-8", "replace"))}
        except Exception as e:  # noqa: BLE001 — 한 소스 실패는 그 줄만
            return 0, {"_error": self._scrub(str(e))}
        try:
            return code, json.loads(text)
        except json.JSONDecodeError:
            return code, {"_error": "JSON 아님"}


def _err(source: str, code: int, body: Any, t0: float) -> Fetched:
    msg = body.get("_error", "") if isinstance(body, dict) else ""
    return Fetched(source, False, error=f"HTTP {code} {msg}".strip(), secs=round(time.time() - t0, 1))


# ---------------------------------------------------------------- 네이버 검색광고


def _searchad(http: Http, cfg: Config, method: str, uri: str, query: str = "", body: Any = None) -> tuple[int, Any]:
    ts = str(int(time.time() * 1000))
    sig = base64.b64encode(hmac.new(cfg.key("NAVER_SEARCHAD_SECRET_KEY").encode(), f"{ts}.{method}.{uri}".encode(), hashlib.sha256).digest()).decode()
    headers = {"X-Timestamp": ts, "X-API-KEY": cfg.key("NAVER_SEARCHAD_API_KEY"), "X-Customer": cfg.key("NAVER_SEARCHAD_CUSTOMER_ID"), "X-Signature": sig}
    return http.request(method, "https://api.searchad.naver.com" + uri + query, headers, body)


def fetch_naver(http: Http, cfg: Config, kw: str, plan: SourcePlan) -> Fetched:
    t0 = time.time()
    from .plan import naver_hints

    hints = naver_hints(kw)
    hint = hints[0]
    code, tool = _searchad(http, cfg, "GET", "/keywordstool", "?" + urllib.parse.urlencode({"hintKeywords": ",".join(hints), "showDetail": "1"}))
    if code != 200:
        return _err("naver", code, tool, t0)
    bids: dict[str, Any] = {}
    for dev in ("MOBILE", "PC"):
        c, b = _searchad(http, cfg, "POST", "/estimate/average-position-bid/keyword", body={"device": dev, "items": [{"key": hint, "position": p} for p in (1, 3, 5)]})
        bids[dev] = b if c == 200 else {"_error": f"HTTP {c}"}
    return Fetched("naver", True, {"keywordstool": tool, "bids": bids}, secs=round(time.time() - t0, 1))


# ---------------------------------------------------------------- 네이버 데이터랩


def _openapi_headers(cfg: Config) -> dict:
    return {"X-Naver-Client-Id": cfg.key("NAVER_OPENAPI_CLIENT_ID"), "X-Naver-Client-Secret": cfg.key("NAVER_OPENAPI_CLIENT_SECRET")}


def fetch_datalab(http: Http, cfg: Config, kw: str, plan: SourcePlan, shop_category: str | None = None, today: date | None = None) -> Fetched:
    t0 = time.time()
    end = (today or date.today()) - timedelta(days=1)
    start = end - timedelta(weeks=16)
    period = {"startDate": start.isoformat(), "endDate": end.isoformat(), "timeUnit": "week"}
    h = _openapi_headers(cfg)
    code, search = http.request("POST", "https://openapi.naver.com/v1/datalab/search", h, {**period, "keywordGroups": [{"groupName": kw, "keywords": [kw, kw.replace(" ", "")]}]})
    if code != 200:
        return _err("datalab", code, search, t0)
    cats = [shop_category] if shop_category else list(SHOP_CATEGORIES)

    def shop(cid: str) -> tuple[str, Any]:
        c, b = http.request("POST", "https://openapi.naver.com/v1/datalab/shopping/category/keywords", h, {**period, "category": cid, "keyword": [{"name": kw, "param": [kw.replace(" ", "")]}]})
        return cid, (b if c == 200 else {"_error": f"HTTP {c}"})

    with ThreadPoolExecutor(5) as ex:
        shopping = dict(ex.map(shop, cats))
    return Fetched("datalab", True, {"search": search, "shopping": shopping}, secs=round(time.time() - t0, 1))


# ---------------------------------------------------------------- 다음 (카카오)


DAUM_KINDS = ("web", "vclip", "image", "blog", "book", "cafe")
PORTAL_SITES = {"nate": "nate.com", "zum": "zum.com"}


def _kakao(http: Http, cfg: Config, kind: str, params: dict) -> Any:
    ver = "v3" if kind == "book" else "v2"
    h = {"Authorization": f"KakaoAK {cfg.key('KAKAO_REST_API_KEY')}"}
    code, body = http.request("GET", f"https://dapi.kakao.com/{ver}/search/{kind}?" + urllib.parse.urlencode(params), h)
    return body if code == 200 else {"_error": f"HTTP {code}"}


def fetch_daum(http: Http, cfg: Config, kw: str, plan: SourcePlan) -> Fetched:
    """6종 각 5개 + 웹 최신순 5개. 일부만 실패하면 그 칸만 {"_error"}."""
    t0 = time.time()
    out: dict[str, Any] = {kind: _kakao(http, cfg, kind, {"query": kw, "size": 5}) for kind in DAUM_KINDS}
    out["web_recent"] = _kakao(http, cfg, "web", {"query": kw, "size": 5, "sort": "recency"})
    if all("_error" in v for v in out.values()):
        return Fetched("daum", False, error="다음 6종 모두 실패", secs=round(time.time() - t0, 1))
    return Fetched("daum", True, out, secs=round(time.time() - t0, 1))


def fetch_portal_site(http: Http, cfg: Config, kw: str, plan: SourcePlan) -> Fetched:
    """네이트 · 줌: 자체 API 가 없어 다음 웹 검색 site:도메인 으로 대신 찾는다. 도메인 거르기는 parse 에서."""
    t0 = time.time()
    domain = PORTAL_SITES[plan.source]
    body = _kakao(http, cfg, "web", {"query": f"site:{domain} {kw}", "size": 10})
    if "_error" in body:
        return Fetched(plan.source, False, error=f"다음 site:{domain} {body['_error']}", secs=round(time.time() - t0, 1))
    return Fetched(plan.source, True, body, secs=round(time.time() - t0, 1))


# ---------------------------------------------------------------- 유튜브


def fetch_youtube(http: Http, cfg: Config, kw: str, plan: SourcePlan, today: date | None = None) -> Fetched:
    t0 = time.time()
    key = cfg.key("YOUTUBE_API_KEY")
    after = ((today or date.today()) - timedelta(days=60)).isoformat() + "T00:00:00Z"
    q = {"part": "snippet", "q": kw, "type": "video", "maxResults": 10, "regionCode": "KR", "relevanceLanguage": "ko", "order": "relevance", "publishedAfter": after, "key": key}
    code, search = http.request("GET", "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode(q))
    if code != 200:
        return _err("youtube", code, search, t0)
    ids = [i.get("id", {}).get("videoId") for i in search.get("items", []) if i.get("id", {}).get("videoId")]
    videos: Any = {"items": []}
    if ids:
        c, videos = http.request("GET", "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({"part": "snippet,statistics,contentDetails", "id": ",".join(ids), "key": key}))
        if c != 200:
            videos = {"items": []}
    # 최신순은 recent_evidence 에만 쓴다 (기간 제한 없음, 조회수 통계는 따로 부르지 않음). 실패해도 소스는 ok.
    rq = {"part": "snippet", "q": kw, "type": "video", "maxResults": 5, "regionCode": "KR", "relevanceLanguage": "ko", "order": "date", "key": key}
    c, recent = http.request("GET", "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode(rq))
    if c != 200:
        recent = {"_error": f"HTTP {c}"}
    return Fetched("youtube", True, {"search": search, "videos": videos, "recent": recent}, secs=round(time.time() - t0, 1))


# ---------------------------------------------------------------- 구글 자동완성 (키 없음)


GOOGLE_SUGGEST = "https://suggestqueries.google.com/complete/search?"


def fetch_google(http: Http, cfg: Config, kw: str, plan: SourcePlan) -> Fetched:
    """구글 자동완성 (공개 주소, 키 없음). 키워드 + 뒤에 붙는 말 최대 5번. 검색량은 주지 않는다.
    raw = {"queries": [{"q", "suggestions"} 또는 {"q", "_error"}]}. 일부만 실패하면 그 줄만 _error."""
    from .plan import google_queries

    t0 = time.time()

    def one(q: str) -> dict:
        params = {"client": "firefox", "hl": "ko", "gl": "kr", "ie": "utf-8", "oe": "utf-8", "q": q}
        code, body = http.request("GET", GOOGLE_SUGGEST + urllib.parse.urlencode(params), timeout=15)
        # 모양: ["질문", ["추천어", ...], ...]
        if code != 200 or not isinstance(body, list) or len(body) < 2 or not isinstance(body[1], list):
            return {"q": q, "_error": f"HTTP {code}"}
        return {"q": q, "suggestions": [x for x in body[1] if isinstance(x, str)]}

    with ThreadPoolExecutor(5) as ex:
        rows = list(ex.map(one, google_queries(kw)))
    if all("_error" in r for r in rows):
        return Fetched("google", False, error="구글 자동완성 모두 실패 " + rows[0]["_error"], secs=round(time.time() - t0, 1))
    return Fetched("google", True, {"queries": rows}, secs=round(time.time() - t0, 1))


# ---------------------------------------------------------------- Apify (유료)


def actor_input(platform: str, kw: str, count: int) -> dict:
    from .plan import volume_keywords

    tag = kw.replace(" ", "")
    return {
        "instagram": {"hashtags": [tag], "resultsType": "posts", "resultsLimit": count},
        "tiktok": {"hashtags": [tag], "resultsPerPage": count},
        "threads": {"keywords": [kw], "maxItemsPerKeyword": count, "sortByRecent": True, "outputFormat": "json"},
        "coupang": {"keywords": [kw], "maxProductsPerKeyword": count, "includeDetail": False, "sortBy": "relevance"},
        # 구글 키워드 플래너 값 (광고 계정 없이). metrics = 넣은 말만 (ideas 는 줄 수만큼 요금이라 안 씀)
        "google_volume": {"keywords": volume_keywords(kw)[:count], "mode": "metrics", "geo": "kr", "language": "ko", "network": "GOOGLE_SEARCH", "aiVolume": False},
        # 구글 트렌드 상대 관심도 (0~100) + 함께 찾는 말. 지역별 · 시간표 원본은 안 받음
        "google_trend": {"mode": "keywords", "keywords": [kw], "geo": "KR", "timeRange": "today 12-m", "includeRelatedQueries": True,
                         "includeInterestOverTime": False, "includeInterestByRegion": False, "language": "ko"},
    }[platform]


def fetch_apify(http: Http, cfg: Config, kw: str, plan: SourcePlan, est_usd: float) -> Fetched:
    t0 = time.time()
    cap = min(cfg.run_cap_usd, max(0.01, round(est_usd * 1.5, 3)))
    url = f"https://api.apify.com/v2/acts/{cfg.actor(plan.source)}/run-sync-get-dataset-items?" + urllib.parse.urlencode({"maxTotalChargeUsd": cap, "timeout": 120})
    code, rows = http.request("POST", url, {"Authorization": f"Bearer {cfg.key('APIFY_TOKEN')}"}, actor_input(plan.source, kw, plan.count), timeout=140)
    if code not in (200, 201) or not isinstance(rows, list):
        return Fetched(plan.source, False, usd=0.0, error=f"HTTP {code}", secs=round(time.time() - t0, 1))
    # 수집기가 요청보다 많이 돌려줘도 쓰는 것은 요청 개수까지. 비용은 받은 개수 기준 추정(상한 cap).
    from .config import START_USD, UNIT_USD

    usd = min(cap, START_USD[plan.source] + UNIT_USD[plan.source] * len(rows))
    return Fetched(plan.source, True, {"items": rows[: plan.count * 2]}, usd=round(usd, 4), secs=round(time.time() - t0, 1))


def fetch_all(http: Http, cfg: Config, kw: str, plans: list[SourcePlan], shop_category: str | None = None) -> dict[str, Fetched]:
    from .plan import estimate_usd

    jobs: dict[str, Callable[[], Fetched]] = {}
    for p in plans:
        if not p.call:
            continue
        if p.source == "naver":
            jobs[p.source] = lambda p=p: fetch_naver(http, cfg, kw, p)
        elif p.source == "datalab":
            jobs[p.source] = lambda p=p: fetch_datalab(http, cfg, kw, p, shop_category)
        elif p.source == "daum":
            jobs[p.source] = lambda p=p: fetch_daum(http, cfg, kw, p)
        elif p.source == "youtube":
            jobs[p.source] = lambda p=p: fetch_youtube(http, cfg, kw, p)
        elif p.source in PORTAL_SITES:
            jobs[p.source] = lambda p=p: fetch_portal_site(http, cfg, kw, p)
        elif p.source == "google":
            jobs[p.source] = lambda p=p: fetch_google(http, cfg, kw, p)
        elif p.source == "bing":
            continue  # 2단계 — make_plan 이 not_implemented 로 막지만 혹시 call=True 여도 부르지 않는다
        else:
            jobs[p.source] = lambda p=p: fetch_apify(http, cfg, kw, p, estimate_usd(p.source, p.count))

    def run(item: tuple[str, Callable[[], Fetched]]) -> tuple[str, Fetched]:
        name, fn = item
        try:
            return name, fn()
        except Exception as e:  # noqa: BLE001
            return name, Fetched(name, False, error=type(e).__name__)

    with ThreadPoolExecutor(8) as ex:
        return dict(ex.map(run, jobs.items()))
