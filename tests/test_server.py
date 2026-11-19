"""HTTP 서버 시험 (가짜 소스, 127.0.0.1 임의 포트)."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kwstrategy.server import BadRequest, make_server, parse_request  # noqa: E402
from tests.test_offline import FAKE_SECRET, KW, FakeHttp, fake_cfg  # noqa: E402

DAY = date(2026, 11, 19)


class ParseTests(unittest.TestCase):
    def test_defaults_free_only(self):
        r = parse_request({"keyword": KW})
        self.assertEqual((r.only, r.ai, r.counts), (None, False, {}))

    def test_list_only_and_counts(self):
        r = parse_request({"keyword": KW, "only": ["free", "threads"], "counts": {"threads": 3}})
        self.assertEqual((r.only, r.counts), ("free,threads", {"threads": 3}))

    def test_bad_inputs(self):
        for body in ({}, {"keyword": ""}, {"keyword": KW, "counts": {"x": 1}}, {"keyword": KW, "counts": {"threads": "5"}},
                     {"keyword": KW, "ai": "yes"}, {"keyword": KW, "shop_category": "999"}, []):
            with self.assertRaises(BadRequest, msg=body):
                parse_request(body)


class ServerTests(unittest.TestCase):
    def start(self, token=None):
        tmp = Path(tempfile.mkdtemp())
        cfg = fake_cfg(tmp)
        if token:
            cfg.env["KW_SERVER_TOKEN"] = token
        self.http = FakeHttp()
        srv = make_server(cfg, "127.0.0.1", 0, self.http, lambda: DAY)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data, {"Content-Type": "application/json", **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                text = r.read().decode()
                return r.status, json.loads(text), text
        except urllib.error.HTTPError as e:
            text = e.read().decode()
            return e.code, json.loads(text), text

    def test_health_shows_key_presence_not_values(self):
        self.start()
        code, d, text = self.call("GET", "/health")
        self.assertEqual(code, 200)
        self.assertTrue(d["keys"]["threads"])
        self.assertNotIn(FAKE_SECRET, text)

    def test_health_lists_new_sources(self):
        self.start()
        code, d, _ = self.call("GET", "/health")
        self.assertEqual(code, 200)
        for k in ("nate", "zum", "google", "bing"):
            self.assertIn(k, d["keys"])
        self.assertTrue(d["keys"]["nate"], "카카오 키로 네이트 · 줌")
        self.assertTrue(d["keys"]["google"], "구글 자동완성은 키 없이")
        self.assertFalse(d["keys"]["google_ads"], "2단계 키 없음")

    def test_estimate_calls_nothing(self):
        self.start()
        code, d, _ = self.call("POST", "/estimate", {"keyword": KW, "only": "free,threads", "counts": {"threads": 5}})
        self.assertEqual(code, 200)
        self.assertEqual(self.http.calls, [], "예상만, 호출 0")
        by = {s["source"]: s for s in d["sources"]}
        self.assertTrue(by["threads"]["call"])
        self.assertFalse(by["instagram"]["call"], "고르지 않은 유료는 안 부름")
        self.assertAlmostEqual(d["estimate_usd"], 0.04, places=3)

    def test_lookup_free_only_by_default_then_cache(self):
        self.start()
        code, d, text = self.call("POST", "/lookup", {"keyword": KW})
        self.assertEqual(code, 200)
        self.assertNotIn("api.apify.com", " ".join(self.http.calls), "기본은 무료만")
        self.assertEqual(d["report"]["cost_usd"], 0)
        self.assertNotIn(FAKE_SECRET, text)
        n = len(self.http.calls)
        code, d2, _ = self.call("POST", "/lookup", {"keyword": KW})
        self.assertTrue(d2["report"]["cached"])
        self.assertEqual(len(self.http.calls), n, "저장본이면 호출 0")

    def test_lookup_selected_paid_platform(self):
        self.start()
        code, d, _ = self.call("POST", "/lookup", {"keyword": KW, "only": ["free", "instagram"]})
        self.assertEqual(code, 200)
        st = {p["platform"]: p["status"] for p in d["report"]["platforms"]}
        self.assertEqual(st["instagram"], "ok")
        self.assertEqual(st["threads"], "skipped")

    def test_bad_request_and_unknown_path(self):
        self.start()
        self.assertEqual(self.call("POST", "/lookup", {"keyword": ""})[0], 400)
        self.assertEqual(self.call("POST", "/lookup", {"keyword": KW, "only": "nope"})[0], 400)
        self.assertEqual(self.call("GET", "/nope")[0], 404)

    def test_token_required_when_set(self):
        self.start(token="tok-123")
        self.assertEqual(self.call("GET", "/health")[0], 401)
        self.assertEqual(self.call("GET", "/health", headers={"Authorization": "Bearer tok-123"})[0], 200)

    def test_forged_browser_requests_rejected(self):
        self.start()
        self.assertEqual(self.call("POST", "/lookup", {"keyword": KW}, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.call("POST", "/lookup", {"keyword": KW}, {"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(self.call("GET", "/health", headers={"Host": "evil.example:8765"})[0], 403)
        self.assertEqual(self.http.calls, [], "거절된 요청은 소스 호출 0")

    def test_public_host_needs_token(self):
        cfg = fake_cfg(Path(tempfile.mkdtemp()))
        with self.assertRaises(SystemExit):
            make_server(cfg, "0.0.0.0", 0, FakeHttp())
        with self.assertRaises(SystemExit):
            make_server(cfg, "::", 0, FakeHttp())

    def test_ipv6_any_with_token(self):
        """Fly 사설망: "::" 로 열고 토큰으로만 받는다 (IPv6 주소로 부름)."""
        cfg = fake_cfg(Path(tempfile.mkdtemp()))
        cfg.env["KW_SERVER_TOKEN"] = "tok-" + "x" * 30
        srv = make_server(cfg, "::", 0, FakeHttp(), lambda: DAY)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base = f"http://[::1]:{srv.server_address[1]}"
        self.assertEqual(self.call("GET", "/health")[0], 401)
        code, body, text = self.call("GET", "/health", headers={"Authorization": "Bearer " + cfg.env["KW_SERVER_TOKEN"]})
        self.assertEqual((code, body["ok"]), (200, True))
        self.assertNotIn(cfg.env["KW_SERVER_TOKEN"], text)

    def test_env_token_and_data_dir_from_process_env(self):
        import os
        from kwstrategy.config import Config
        tmp = Path(tempfile.mkdtemp())
        old = {k: os.environ.get(k) for k in ("KW_SERVER_TOKEN", "KW_DATA_DIR")}
        os.environ["KW_SERVER_TOKEN"] = "tok-" + "y" * 30
        os.environ["KW_DATA_DIR"] = str(tmp)
        try:
            cfg = Config.load(tmp / "none.env")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(cfg.data_dir, tmp)
        self.assertIn("tok-" + "y" * 30, cfg.secrets())


if __name__ == "__main__":
    unittest.main()
