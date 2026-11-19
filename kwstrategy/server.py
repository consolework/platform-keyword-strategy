"""HTTP 서버 (표준 라이브러리). 기본은 이 컴퓨터에서만 (127.0.0.1).

GET  /health    → 살아 있음 · 소스별 키 있음/없음 (값은 안 냄)
POST /estimate  → 예상 비용만 (호출 0)          body: {"keyword", "only", "counts"}
POST /lookup    → 조회 + 보고서                  body: 위 + {"ai", "ai_again", "no_cache", "shop_category"}

유료 플랫폼은 only 에 넣은 것만 부른다. KW_SERVER_TOKEN 이 있으면 Authorization: Bearer 를 요구한다.
127.0.0.1 밖으로 열려면 토큰이 있어야 한다.
"""
from __future__ import annotations

import argparse
import hmac
import json
import socket
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from .config import PAID_PLATFORMS, Config
from .report import assert_no_secrets
from .service import Request, estimate, lookup, today_kst
from .sources import SHOP_CATEGORIES, Http
from .store import Store

MAX_BODY = 4096
LOOPBACK = {"127.0.0.1", "localhost", "::1"}  # "::" 는 모든 주소라 루프백이 아니다 — 토큰이 있어야 연다


class BadRequest(ValueError):
    pass


def parse_request(body: dict[str, Any]) -> Request:
    """JSON 몸통 → Request (순수). 틀리면 BadRequest."""
    if not isinstance(body, dict):
        raise BadRequest("JSON 객체로 보내 주세요")
    kw = body.get("keyword")
    if not isinstance(kw, str) or not kw.strip():
        raise BadRequest("keyword 가 필요해요")
    only = body.get("only")
    if isinstance(only, list):
        only = ",".join(str(x) for x in only)
    if only is not None and not isinstance(only, str):
        raise BadRequest("only 는 쉼표 글이나 목록이에요")
    counts_in = body.get("counts") or {}
    if not isinstance(counts_in, dict):
        raise BadRequest("counts 는 {플랫폼: 개수} 예요")
    counts: dict[str, int | None] = {}
    for k, v in counts_in.items():
        if k not in PAID_PLATFORMS:
            raise BadRequest(f"counts 에 모르는 플랫폼 {k}")
        if not isinstance(v, int) or isinstance(v, bool):
            raise BadRequest(f"counts.{k} 는 정수예요")
        counts[k] = v
    cat = body.get("shop_category")
    if cat is not None and cat not in SHOP_CATEGORIES:
        raise BadRequest("shop_category 가 틀려요")
    flags = {}
    for f in ("ai", "ai_again", "no_cache"):
        v = body.get(f, False)
        if not isinstance(v, bool):
            raise BadRequest(f"{f} 는 true/false 예요")
        flags[f] = v
    return Request(kw, only, counts, cat, **flags)


def make_handler(cfg: Config, http: Http, store: Store, today: Callable[[], date] = today_kst, ask=None, token: str | None = None):
    lock = threading.Lock()  # 장부 · 저장본 파일을 한 번에 하나만 쓴다

    class Handler(BaseHTTPRequestHandler):
        server_version = "kw-strategy"

        def log_message(self, fmt: str, *args: Any) -> None:  # 키가 들어갈 일은 없지만 경로만 남긴다
            sys.stderr.write(f"[서버] {self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}\n")

        def _send(self, code: int, data: dict[str, Any]) -> None:
            text = json.dumps(data, ensure_ascii=False)
            assert_no_secrets(text, cfg.secrets())
            raw = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _forged(self) -> str | None:
            """브라우저 페이지가 몰래 보내는 요청(CSRF · DNS 리바인딩)을 막는다. 이 서버는 브라우저용이 아니다."""
            if self.headers.get("Origin"):
                return "브라우저에서 온 요청은 받지 않아요"
            if not token:
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
                if host not in LOOPBACK:
                    return "이 컴퓨터 주소로만 불러 주세요"
            if self.command == "POST" and (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                return "Content-Type: application/json 으로 보내 주세요"
            return None

        def _authorized(self) -> bool:
            if not token:
                return True
            got = self.headers.get("Authorization", "")
            return hmac.compare_digest(got.encode(), f"Bearer {token}".encode())

        def _body(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise BadRequest("몸통이 너무 커요")
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                raise BadRequest("JSON 이 아니에요") from None

        def do_GET(self) -> None:  # noqa: N802
            bad = self._forged()
            if bad:
                return self._send(403, {"error": bad})
            if not self._authorized():
                return self._send(401, {"error": "토큰이 필요해요"})
            if self.path.split("?")[0] == "/health":
                return self._send(200, {"ok": True, "keys": {k: bool(v) for k, v in cfg.key_state().items()}})
            self._send(404, {"error": "없는 주소예요"})

        def do_POST(self) -> None:  # noqa: N802
            bad = self._forged()
            if bad:
                return self._send(403, {"error": bad})
            if not self._authorized():
                return self._send(401, {"error": "토큰이 필요해요"})
            path = self.path.split("?")[0]
            if path not in ("/estimate", "/lookup"):
                return self._send(404, {"error": "없는 주소예요"})
            try:
                req = parse_request(self._body())
                with lock:
                    day = today()
                    est = estimate(req, cfg, store, day)
                    if path == "/estimate":
                        return self._send(200, est.to_dict())
                    report = lookup(req, est, cfg, http, store, day, ask)
            except (BadRequest, ValueError) as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"error": f"처리 실패: {type(e).__name__}"})
            self._send(200, {"estimate": est.to_dict(), "report": report})

    return Handler


def make_server(cfg: Config, host: str = "127.0.0.1", port: int = 8765, http: Http | None = None, today=today_kst, ask=None) -> ThreadingHTTPServer:
    token = cfg.env.get("KW_SERVER_TOKEN") or None
    if host not in LOOPBACK and not token:
        raise SystemExit("127.0.0.1 밖으로 열려면 .env 에 KW_SERVER_TOKEN 을 넣어 주세요")
    handler = make_handler(cfg, http or Http(cfg), Store(cfg.data_dir), today, ask, token)
    if ":" in host:  # IPv6 (예: Fly 사설망 6PN 은 "::" 로 받아야 <앱>.internal 로 닿는다)
        return _Server6((host, port), handler)
    return ThreadingHTTPServer((host, port), handler)


class _Server6(ThreadingHTTPServer):
    address_family = socket.AF_INET6

    def server_bind(self) -> None:
        # "::" 하나로 IPv4 도 받는다 (막혀 있는 곳이면 IPv6 만)
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except (OSError, AttributeError):
            pass
        super().server_bind()


def main(argv: list[str] | None = None, cfg: Config | None = None) -> int:
    ap = argparse.ArgumentParser(prog="kw-strategy serve")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args(argv)
    srv = make_server(cfg or Config.load(), a.host, a.port)
    print(f"[서버] http://{a.host}:{srv.server_address[1]} (끄기: Ctrl+C)", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0
