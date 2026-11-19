"""조회 한 번 (CLI · HTTP 서버 공용). 부수효과: 소스 호출 · 저장본 · 장부."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import PAID_DATA, PAID_PLATFORMS, PAID_SOURCES, Config
from .plan import SourcePlan, clamp_counts, data_counts, estimate_usd, make_plan, normalize_keyword, parse_only, plan_cost
from .report import assert_no_secrets, build_report
from .sources import Http, fetch_all
from .store import Store

KST = timezone(timedelta(hours=9))


@dataclass
class Request:
    keyword: str
    only: str | None = None
    counts: dict[str, int | None] = field(default_factory=dict)
    shop_category: str | None = None
    ai: bool = False
    ai_again: bool = False
    no_cache: bool = False
    save_raw: str | None = None


@dataclass
class Estimate:
    keyword: str
    selected: set[str]
    counts: dict[str, int]
    plans: list[SourcePlan]
    est_usd: float
    spent_today: float
    cap_usd: float

    def lines(self) -> list[str]:
        out = []
        for p in self.plans:
            if p.call and p.source == "google_volume":
                out.append(f"google_volume: 부름 · 예상 {estimate_usd(p.source, p.count):.3f}달러 (구글 월 검색량, 말 {p.count}개)")
            elif p.call and p.source == "google_trend":
                out.append(f"google_trend: 부름 · 예상 {estimate_usd(p.source, p.count):.3f}달러 (구글 트렌드 상대 관심도)")
            elif p.call and p.source in PAID_PLATFORMS:
                out.append(f"{p.source}: 부름 · 예상 {estimate_usd(p.source, p.count):.3f}달러 ({p.count}개)")
            elif p.call and p.source == "google":
                out.append("google: 부름 · 무료 (자동완성, 키 없음 · 검색량 아님 — 검색량은 google_volume)")
            elif p.call:
                out.append(f"{p.source}: 부름 · 무료")
            else:
                out.append(f"{p.source}: " + {"skipped": "건너뜀 (0원)", "no_key": "키 없음", "capped": "하루 상한 때문에 안 부름", "not_implemented": "아직 준비 중 (2단계, 계정 필요)"}[p.reason])
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "keyword": self.keyword,
            "estimate_usd": round(self.est_usd, 4),
            "spent_today_usd": round(self.spent_today, 4),
            "daily_cap_usd": self.cap_usd,
            "sources": [
                {"source": p.source, "call": p.call, "count": p.count, "reason": p.reason,
                 "estimate_usd": round(estimate_usd(p.source, p.count), 4) if p.call and p.source in PAID_SOURCES else 0.0}
                for p in self.plans
            ],
        }


def estimate(req: Request, cfg: Config, store: Store, today: date) -> Estimate:
    """ValueError: 키워드 · 소스 이름이 틀림."""
    kw = normalize_keyword(req.keyword)
    selected = parse_only(req.only)
    counts = clamp_counts({p: req.counts.get(p) for p in PAID_PLATFORMS})
    # 유료 숫자 소스는 개수를 고르지 않는다 — 키워드에서 정해진다. 고른 때만 넣어 예전 저장본 키를 흔들지 않는다.
    counts.update({s: n for s, n in data_counts(kw).items() if s in selected and s in PAID_DATA})
    spent = store.spent(today)
    youtube_left = cfg.youtube_cap - store.youtube_calls(today)
    plans = make_plan(selected, cfg.key_state(), counts, spent, cfg.daily_cap_usd, youtube_left=youtube_left)
    return Estimate(kw, selected, counts, plans, plan_cost(plans), spent, cfg.daily_cap_usd)


def add_ai(report: dict, cfg: Config, http: Http, store: Store, today: date, ask=None) -> dict:
    """report['ai'] 를 채운다. 키 없음 · 하루 상한이면 이유만 적는다."""
    from .ai import MODEL, gemini_ask, write_copy

    if not cfg.has("GEMINI_API_KEY") and ask is None:
        report["ai"] = {"status": "no_key", "model": MODEL}
        return report
    cap = int(cfg.env.get("DAILY_AI_CAP", "50"))
    if store.ai_calls(today) >= cap:
        report["ai"] = {"status": "capped", "reason": f"오늘 AI 호출 {cap}번을 다 썼어요", "model": MODEL}
        return report
    report["ai"] = write_copy(report, ask or gemini_ask(http, cfg))
    store.add_ai_calls(today, int(report["ai"].get("attempts", 1)))
    return report


def with_new_fields(report: dict[str, Any]) -> dict[str, Any]:
    """예전 모양 저장본에도 새 칸이 있게: 없으면 intent=None, recent_evidence=[], volumes=[]."""
    report.setdefault("intent", None)
    report.setdefault("recent_evidence", [])
    report.setdefault("volumes", [])
    return report


def lookup(req: Request, est: Estimate, cfg: Config, http: Http, store: Store, today: date, ask=None) -> dict[str, Any]:
    """조회 → 보고서. 같은 날 같은 조회는 저장본 (소스 호출 0)."""
    key = Store.cache_key(est.keyword, est.selected, est.counts)
    report = None if req.no_cache else store.load(today, key)
    if report:
        with_new_fields(report)
        report["cached"] = True
        if req.ai and (req.ai_again or (report.get("ai") or {}).get("status") != "ok"):
            add_ai(report, cfg, http, store, today, ask)
            assert_no_secrets(json.dumps(report, ensure_ascii=False), cfg.secrets())
            store.save(today, key, {**report, "cached": False})
        return report
    fetched = fetch_all(http, cfg, est.keyword, est.plans, req.shop_category)
    if "youtube" in fetched:  # 저장본이 아니고 유튜브를 실제로 부름 → 하루 조회 수 +1
        store.add_youtube_call(today)
    if req.save_raw:
        d = Path(req.save_raw)
        d.mkdir(parents=True, exist_ok=True)
        for src, f in fetched.items():
            text = json.dumps({"ok": f.ok, "raw": f.raw, "usd": f.usd, "error": f.error}, ensure_ascii=False)
            assert_no_secrets(text, cfg.secrets())
            (d / f"{src}.json").write_text(text, encoding="utf-8")
    report = with_new_fields(build_report(est.keyword, est.plans, fetched, datetime.now(KST), est.counts))
    report["cached"] = False
    if req.ai:
        add_ai(report, cfg, http, store, today, ask)
    if report["cost_usd"]:
        store.add_spent(today, report["cost_usd"])
    assert_no_secrets(json.dumps(report, ensure_ascii=False), cfg.secrets())
    if not report["errors"] or any(p["status"] == "ok" for p in report["platforms"]):
        store.save(today, key, report)
    return report


def today_kst() -> date:
    return datetime.now(KST).date()
