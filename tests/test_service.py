"""서비스 · CLI 시험 (가짜 소스, 네트워크 없음): 저장본 호환, --out 폴더, 네이트 · 줌."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kwstrategy.service import Request, estimate  # noqa: E402
from kwstrategy.store import Store  # noqa: E402
from tests.test_offline import FAKE_SECRET, KW, FakeHttp, fake_cfg, run_cli  # noqa: E402

DAY = date(2026, 11, 19)


class ServiceCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = fake_cfg(self.tmp)

    def test_old_cache_without_intent_still_loads(self):
        store = Store(self.cfg.data_dir)
        est = estimate(Request(KW), self.cfg, store, DAY)
        key = Store.cache_key(est.keyword, est.selected, est.counts)
        old = {"keyword": KW, "generated_at": "2026-11-19T09:00:00+09:00", "platforms": [{"platform": "naver", "status": "ok"}],
               "errors": [], "cost_usd": 0.0, "cached": False}
        store.save(DAY, key, old)
        http = FakeHttp()
        code, out, _ = run_cli([KW], self.cfg, http, DAY)
        self.assertEqual(code, 0)
        self.assertEqual(http.calls, [], "저장본이면 소스 호출 0")
        report = json.loads(out)
        self.assertTrue(report["cached"])
        self.assertIn("intent", report)
        self.assertIsNone(report["intent"])
        self.assertEqual(report["recent_evidence"], [])
        self.assertEqual(report["volumes"], [])

    def test_fresh_report_has_new_keys(self):
        code, out, _ = run_cli([KW], self.cfg, FakeHttp(), DAY)
        self.assertEqual(code, 0)
        report = json.loads(out)
        for k in ("intent", "recent_evidence", "volumes"):
            self.assertIn(k, report)

    def test_out_creates_missing_parent_folder(self):
        path = self.tmp / "새폴더" / "안쪽" / "result.json"
        code, _, err = run_cli([KW, "--out", str(path)], self.cfg, FakeHttp(), DAY)
        self.assertEqual(code, 0, err)
        self.assertTrue(path.exists())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["keyword"], KW)

    @unittest.skip("Task 4/5 합친 뒤 켬")
    def test_cli_free_calls_nate_zum_and_no_secret(self):
        path = self.tmp / "out" / "result.json"
        code, out, err = run_cli([KW, "--out", str(path)], self.cfg, FakeHttp(), DAY)
        self.assertEqual(code, 0, err)
        text = path.read_text(encoding="utf-8")
        report = json.loads(text)
        st = {p["platform"]: p["status"] for p in report["platforms"]}
        self.assertEqual(st.get("nate"), "ok")
        self.assertEqual(st.get("zum"), "ok")
        self.assertEqual(len(report["recent_evidence"]), 2)
        for s in (text, out, err):
            self.assertNotIn(FAKE_SECRET, s)


if __name__ == "__main__":
    unittest.main()
