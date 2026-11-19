"""검색 의도 규칙 분류 — 순수 함수. 결과는 늘 추론이다 (검색량 · 원인을 말하지 않는다)."""
from __future__ import annotations

import math
from datetime import date
from typing import Any

BASIS = "추론 — 연관어 · 문서 제목 · 최신 자료로 나눔"
INTENTS = ("기능", "정보", "비교", "구매", "문제해결", "최신이슈")

# 단서 말 사전. 최신이슈는 말 하나로 정하지 않고 최신 자료 수 + 뉴스성 단어로 정한다.
CUES: dict[str, tuple[str, ...]] = {
    "기능": ("방법", "하는법", "하는 법", "사용법", "설정", "규칙", "배우기", "입문", "레슨"),
    "정보": ("뜻", "이란", "종류", "역사", "효과", "정리"),
    "비교": ("vs", "비교", "차이", "순위", "추천"),
    "구매": ("가격", "최저가", "구매", "구입", "할인", "쿠폰", "후기", "리뷰", "판매"),
    "문제해결": ("안됨", "안 됨", "오류", "고장", "해결", "수리", "통증", "부상"),
    "최신이슈": ("출시", "발표", "논란", "개장", "공개"),
}
NEWS_WORDS = CUES["최신이슈"]
RECENT_DAYS = 14
RECENT_MIN = 3
RECENT_SCORE = 3.0
MAX_EVIDENCE = 5

NOTE_RECENT = "최근 글이 많다는 것이지 검색이 늘었다는 근거는 아니에요 — 원인 미확인"
NOTE_NONE = "단서 부족 — 연관어 · 문서가 적어요"


def _vol(v: Any) -> int:
    if isinstance(v, bool):
        return 0
    if isinstance(v, int):
        return max(v, 0)
    return 5 if v == "< 10" else 0


def _hits(text: str) -> dict[str, str]:
    """의도 → 처음 걸린 단서 (최신이슈 제외, 의도마다 한 번만)."""
    low = (text or "").lower()
    out = {}
    for name, words in CUES.items():
        if name == "최신이슈":
            continue
        for w in words:
            if w in low:
                out[name] = w
                break
    return out


def _http(url: Any) -> bool:
    return isinstance(url, str) and url.lower().startswith(("http://", "https://"))


def _day(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _flat_recent(recent: list[dict]) -> list[dict]:
    """`recent_evidence` 모양({source, items})과 평평한 문서 목록을 모두 받는다."""
    out = []
    for r in recent or []:
        if not isinstance(r, dict):
            continue
        if isinstance(r.get("items"), list):
            src = r.get("source") or "unknown"
            out += [{**i, "source": i.get("source") or src} for i in r["items"] if isinstance(i, dict)]
        else:
            out.append(r)
    return out


def _doc(d: dict, intent: str) -> dict:
    return {"title": d.get("title") or "", "url": d.get("url"), "published": d.get("published") or "",
            "source": d.get("source") or d.get("kind") or d.get("platform") or "unknown", "intent": intent}


def classify(keyword: str, naver: dict | None, samples: list[dict], recent: list[dict], today: date) -> dict:
    scores = {name: 0.0 for name in INTENTS}
    signals: list[dict] = []
    docs_by_intent: dict[str, list[dict]] = {name: [] for name in INTENTS}

    for r in (naver or {}).get("related") or []:
        kw = r.get("keyword") or ""
        weight = math.log10(_vol(r.get("pc")) + _vol(r.get("mobile")) + 10)
        for name, cue in _hits(kw).items():
            scores[name] += weight
            signals.append({"intent": name, "cue": cue, "text": kw, "from": "related", "weight": round(weight, 2)})

    recent_docs = _flat_recent(recent)
    seen: set[str] = set()
    for frm, docs in (("title", samples or []), ("recent", recent_docs)):
        for d in docs:
            if not isinstance(d, dict):
                continue
            key = d.get("url") or d.get("title") or ""
            if key in seen:
                continue
            seen.add(key)
            for name, cue in _hits(d.get("title") or "").items():
                scores[name] += 1.0
                signals.append({"intent": name, "cue": cue, "text": d.get("title") or "", "from": frm, "weight": 1.0})
                docs_by_intent[name].append(d)

    unconfirmed: list[str] = []
    in_window = [d for d in recent_docs if (day := _day(d.get("published"))) and -1 <= (today - day).days <= RECENT_DAYS]
    news = [d for d in in_window if any(w in (d.get("title") or "") for w in NEWS_WORDS)]
    if len(in_window) >= RECENT_MIN and news:
        scores["최신이슈"] = RECENT_SCORE
        for d in news:
            cue = next(w for w in NEWS_WORDS if w in (d.get("title") or ""))
            signals.append({"intent": "최신이슈", "cue": cue, "text": d.get("title") or "", "from": "recent", "weight": 0.0})
        docs_by_intent["최신이슈"] = news
        unconfirmed.append(NOTE_RECENT)

    scores = {k: round(v, 2) for k, v in scores.items()}
    top = max(scores.values())
    primary = None
    secondary: list[str] = []
    if top > 0:
        primary = max(INTENTS, key=lambda n: scores[n])  # 같은 점수면 INTENTS 순서 앞쪽
        secondary = sorted((n for n in INTENTS if n != primary and scores[n] > 0 and scores[n] >= top * 0.5),
                           key=lambda n: (-scores[n], INTENTS.index(n)))
    else:
        unconfirmed.append(NOTE_NONE)

    evidence: list[dict] = []
    used: set[str] = set()
    for name in ([primary] if primary else []) + secondary:
        for d in docs_by_intent[name]:
            url = d.get("url")
            if len(evidence) >= MAX_EVIDENCE or not _http(url) or url in used:
                continue
            used.add(url)
            evidence.append(_doc(d, name))

    return {"basis": BASIS, "primary": primary, "secondary": secondary, "scores": scores,
            "signals": signals, "evidence": evidence, "unconfirmed": unconfirmed}
