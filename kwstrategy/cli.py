"""명령줄: python -m kwstrategy "에어팟프로3" --only free,threads,instagram --dry-run
서버: python -m kwstrategy serve [--port 8765]
ZIP: python -m kwstrategy pack [--out dist/kw-strategy.zip]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .config import ALL_SOURCES, FREE_SOURCES, PAID_PLATFORMS, STAGE2_SOURCES, Config
from .report import assert_no_secrets
from .service import Request, add_ai, estimate, lookup, today_kst  # noqa: F401  (add_ai: 예전 경로 호환)
from .sources import SHOP_CATEGORIES, Http
from .store import Store


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kw-strategy", description="키워드 하나 → 플랫폼별 해시태그 · 키워드 공략과 근거 (JSON)")
    ap.add_argument("keyword")
    ap.add_argument("--only", help=(f"부를 소스 (쉼표). 기본 free(무료만: {', '.join(FREE_SOURCES)} — 네이트 · 줌은 카카오 키로, 구글은 키 없는 자동완성). "
                                    f"가능: {', '.join(ALL_SOURCES)}, free, all. {' · '.join(STAGE2_SOURCES)}는 2단계(아직 준비 중, all에 안 들어감). "
                                    "google_volume(구글 월 검색량) · google_trend(구글 트렌드)는 유료 — free에 안 들고 all에 듦"))
    for p in PAID_PLATFORMS:
        ap.add_argument(f"--{p}", type=int, metavar="N", help=f"{p} 가져올 개수")
    ap.add_argument("--shop-category", help="쇼핑인사이트 분야 코드 (기본: 10개 분야 중 자동)", choices=sorted(SHOP_CATEGORIES))
    ap.add_argument("--dry-run", action="store_true", help="예상 비용만 보여 주고 호출하지 않음")
    ap.add_argument("--no-cache", action="store_true", help="오늘 저장본을 쓰지 않음")
    ap.add_argument("--out", help="결과 JSON 파일 경로 (없으면 표준 출력)")
    ap.add_argument("--save-raw", help="원본 응답을 이 폴더에 저장 (시험 자료용, 키 값 없음)")
    ap.add_argument("--ai", action="store_true", help="플랫폼별 첫 줄 · 팁 문장을 AI로 (Gemini 1~2번, 저장본에도 AI만 다시)")
    ap.add_argument("--ai-again", action="store_true", help="저장본에 AI 문장이 있어도 AI만 새로 (소스 호출 0)")
    return ap


def run(argv: list[str] | None = None, cfg: Config | None = None, http: Http | None = None, today: date | None = None, ask=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["serve"]:
        from .server import main as serve_main

        return serve_main(argv[1:], cfg)
    if argv[:1] == ["pack"]:
        from .pack import build_zip

        pa = argparse.ArgumentParser(prog="kw-strategy pack", description="수강생용 스킬 ZIP 만들기 (.env 는 담지 않음, 키 값 검사)")
        pa.add_argument("--out", default="dist/kw-strategy.zip", help="ZIP 경로 (기본 dist/kw-strategy.zip)")
        pa_args = pa.parse_args(argv[1:])
        try:
            path = build_zip(Path(pa_args.out), cfg or Config.load())
        except (RuntimeError, FileNotFoundError) as e:
            print(f"오류: {e}", file=sys.stderr)
            return 1
        print(f"[ZIP] {path}", file=sys.stderr)
        return 0
    a = build_parser().parse_args(argv)
    cfg = cfg or Config.load()
    http = http or Http(cfg)
    today = today or today_kst()
    store = Store(cfg.data_dir)
    req = Request(a.keyword, a.only, {p: getattr(a, p) for p in PAID_PLATFORMS}, a.shop_category, a.ai, a.ai_again, a.no_cache, a.save_raw)
    try:
        est = estimate(req, cfg, store, today)
    except ValueError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    print(f"[예상] {est.keyword} · 이번 예상 {est.est_usd:.3f}달러 · 오늘 쓴 돈 {est.spent_today:.3f} / 상한 {cfg.daily_cap_usd:.2f}달러" + (" · AI 문장 1~2번 (Gemini, 1센트 미만)" if a.ai else ""), file=sys.stderr)
    for line in est.lines():
        print("  " + line, file=sys.stderr)
    if a.dry_run:
        return 0
    report = lookup(req, est, cfg, http, store, today, ask)
    if report.get("cached"):
        print("[저장본] 오늘 같은 조회가 있어 소스 호출 0번", file=sys.stderr)
    out = json.dumps(report, ensure_ascii=False, indent=1)
    assert_no_secrets(out, cfg.secrets())
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(out, encoding="utf-8")
        spent_now = 0.0 if report.get("cached") else report["cost_usd"]
        print(f"[저장] {a.out} · 이번 비용 {spent_now:.3f}달러" + (" (저장본)" if report.get("cached") else ""), file=sys.stderr)
    else:
        print(out)
    return 0


def main() -> None:
    sys.exit(run())
