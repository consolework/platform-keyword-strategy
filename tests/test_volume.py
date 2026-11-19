"""구글 검색량(google_volume) · 구글 트렌드(google_trend) — 유료 숫자 소스. 실측 원본(2026-11-19)과 가짜 HTTP 로, 네트워크 없이."""
import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from kwstrategy import parse as P
from kwstrategy.config import Config
from kwstrategy.plan import clamp_counts, data_counts, estimate_usd, make_plan, parse_only, plan_cost, volume_keywords
from kwstrategy.report import build_report
from kwstrategy.service import Request, estimate
from kwstrategy.sources import Fetched, actor_input
from kwstrategy.store import Store
from tests.test_offline import ALL_KEYS, FAKE_SECRET, GT_ROWS, GV_ROWS, KW, FakeHttp, all_fetched, fake_cfg, run_cli


def report_with(only: str, fetched: dict | None = None, keys: dict | None = None, spent: float = 0.0) -> dict:
    counts = {**clamp_counts({}), **data_counts(KW)}
    plans = make_plan(parse_only(only), keys or ALL_KEYS, counts, spent, 2)
    fetched = {k: v for k, v in (fetched or all_fetched()).items() if any(p.source == k and p.call for p in plans)}  # 실제로 부른 것만
    return build_report(KW, plans, fetched, datetime(2026, 11, 19, 12, 0), counts)


class BodyHttp(FakeHttp):
    """보낸 몸통까지 적어 두는 가짜."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bodies: dict[str, object] = {}

    def request(self, method, url, headers=None, body=None, timeout=50):
        self.bodies[url] = body
        return super().request(method, url, headers, body, timeout)


class ParseTests(unittest.TestCase):
    def test_volume_real_rows(self):
        rows = P.parse_google_volume(["에어팟프로3", "에어팟프로"], {"items": GV_ROWS})
        self.assertEqual([r["monthly_avg"] for r in rows], [27100, 9900], "받은 숫자 그대로")
        me = rows[0]
        self.assertEqual(me["keyword"], "에어팟프로3")
        self.assertEqual(me["google_keyword"], "에어 팟 프로 3", "구글이 띄어쓰기를 바꿔 묶은 말")
        self.assertEqual((me["competition"], me["competition_index"]), ("높음", 71))
        self.assertAlmostEqual(me["cpc_usd"], 0.435)
        self.assertEqual(len(me["monthly"]), 12)
        self.assertEqual((me["monthly"][0]["month"], me["monthly"][-1]["month"]), ("2025-11", "2026-10"), "오래된 달부터")
        self.assertEqual(me["monthly"][-1]["searches"], 22200)

    def test_volume_missing_keyword_is_none_not_invented(self):
        rows = P.parse_google_volume(["에어팟프로3", "없는말"], {"items": GV_ROWS[:1]})
        self.assertEqual(rows[1]["monthly_avg"], None)
        self.assertIn("주지 않았", rows[1]["note"])
        self.assertEqual(P.parse_google_volume(["에어팟프로3"], {"items": []})[0]["monthly_avg"], None)
        self.assertEqual(P.parse_google_volume(["에어팟프로3"], {})[0]["monthly_avg"], None)

    def test_trend_real(self):
        t = P.parse_google_trend({"items": GT_ROWS})
        self.assertEqual(t["status"], "ok")
        self.assertEqual((t["average"], t["latest"], t["peak_date"]), (64.4, 50, "2026-02-22"))
        self.assertIn("검색 횟수가 아니에요", t["scale"])
        self.assertEqual(t["rising"][0], {"query": "에어 팟 프로 3 이어팁 교체", "change": "+250%", "breakout": False})
        self.assertTrue(t["url"].startswith("https://trends.google.com/"))
        self.assertEqual(P.parse_google_trend({"items": []})["status"], "empty")


class PlanTests(unittest.TestCase):
    def test_keywords_and_counts(self):
        self.assertEqual(volume_keywords("에어팟프로3"), ["에어팟프로3", "에어팟프로"])
        self.assertEqual(volume_keywords("캠핑의자"), ["캠핑의자"])
        self.assertEqual(data_counts("에어팟프로3"), {"google_volume": 2, "google_trend": 1})

    def test_opt_in_and_cost(self):
        self.assertNotIn("google_volume", parse_only("free"), "무료에 안 든다")
        self.assertNotIn("google_volume", parse_only(None))
        self.assertTrue({"google_volume", "google_trend"} <= parse_only("all"), "한 번 0.03달러 미만이라 all 에 든다")
        self.assertEqual(parse_only("volume,trend"), {"google_volume", "google_trend"})
        self.assertLess(estimate_usd("google_volume", 2), 0.03)
        self.assertLess(estimate_usd("google_trend", 1), 0.03)
        plans = make_plan(parse_only("google_volume"), ALL_KEYS, {**clamp_counts({}), **data_counts(KW)}, 0, 2)
        self.assertAlmostEqual(plan_cost(plans), 0.0214, places=4)

    def test_cap_and_no_key(self):
        counts = {**clamp_counts({}), **data_counts(KW)}
        by = {p.source: p for p in make_plan(parse_only("google_volume,google_trend"), ALL_KEYS, counts, 1.99, 2)}
        self.assertEqual((by["google_volume"].call, by["google_volume"].reason), (False, "capped"), "0.0214 > 남은 0.01")
        self.assertTrue(by["google_trend"].call, "0.00155 는 남은 돈 안")
        keys = Config(env={}).key_state()
        by = {p.source: p for p in make_plan(parse_only("google_volume"), keys, counts, 0, 2)}
        self.assertEqual(by["google_volume"].reason, "no_key")

    def test_actor_input(self):
        vi = actor_input("google_volume", KW, 2)
        self.assertEqual((vi["keywords"], vi["mode"], vi["geo"], vi["language"]), (["에어팟프로3", "에어팟프로"], "metrics", "kr", "ko"))
        self.assertEqual(actor_input("google_volume", KW, 1)["keywords"], ["에어팟프로3"], "개수만큼만 (줄마다 요금)")
        ti = actor_input("google_trend", KW, 1)
        self.assertEqual((ti["keywords"], ti["geo"], ti["timeRange"]), ([KW], "KR", "today 12-m"))
        self.assertEqual(Config(env={}).actor("google_volume"), "aitorsm~keyword-volume")
        self.assertEqual(Config(env={"ACTOR_GOOGLE_VOLUME": "x~y"}).actor("google_volume"), "x~y")


class ReportTests(unittest.TestCase):
    def test_google_row_real_numbers(self):
        r = report_with("free,google_volume,google_trend")
        g = r["volumes"][1]
        self.assertEqual((g["portal"], g["country"], g["language"], g["status"]), ("google", "KR", "ko", "ok"))
        self.assertEqual(g["monthly_avg"], 27100)
        self.assertEqual(g["period"], "최근 12개월 평균 (한 달)")
        self.assertEqual([k["keyword"] for k in g["keywords"]], ["에어팟프로3", "에어팟프로"])
        self.assertIn("aitorsm~keyword-volume", g["basis"])
        self.assertEqual(g["trend"]["average"], 64.4)
        self.assertFalse(any(k in v for v in r["volumes"] for k in ("total", "sum")), "네이버와 더하지 않는다")
        self.assertEqual(r["cost_usd"], round(0.0214 + 0.0016, 4))
        gp = next(p for p in r["platforms"] if p["platform"] == "google")
        self.assertEqual(gp["evidence"]["volume"]["monthly_avg"], 27100, "구글 카드에도 숫자")
        self.assertFalse(any(p["platform"] in ("google_volume", "google_trend") for p in r["platforms"]), "플랫폼 카드는 아님")

    def test_volume_without_trend_and_trend_only(self):
        g = report_with("google_volume")["volumes"][1]
        self.assertEqual(g["status"], "ok")
        self.assertNotIn("trend", g)
        g = report_with("google_trend")["volumes"][1]
        self.assertEqual(g["status"], "skipped", "검색량은 안 불렀다")
        self.assertNotIn("monthly_avg", g)
        self.assertEqual(g["trend"]["latest"], 50)

    def test_failure_and_cap_status(self):
        f = all_fetched()
        f["google_volume"] = Fetched("google_volume", False, error="HTTP 402")
        r = report_with("free,google_volume", f)
        self.assertEqual(r["volumes"][1]["status"], "error")
        self.assertIn("google_volume", [e["source"] for e in r["errors"]])
        self.assertEqual(r["volumes"][0]["status"], "ok", "네이버 줄은 그대로")
        self.assertEqual(report_with("free,google_volume", spent=1.99)["volumes"][1]["status"], "capped")
        f = all_fetched()
        f["google_volume"] = Fetched("google_volume", True, {"items": []})
        self.assertEqual(report_with("google_volume", f)["volumes"][1]["status"], "empty", "숫자 없음 — 지어내지 않음")


class CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.cfg = fake_cfg(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_run_shows_cost_and_calls_nothing(self):
        http = FakeHttp()
        code, _, err = run_cli([KW, "--only", "free,google_volume,google_trend", "--dry-run"], self.cfg, http)
        self.assertEqual(code, 0)
        self.assertEqual(http.calls, [])
        self.assertIn("google_volume: 부름 · 예상 0.021달러", err)
        self.assertIn("google_trend: 부름 · 예상 0.002달러", err)
        est = estimate(Request(KW, "google_volume"), self.cfg, Store(self.tmp), date(2026, 11, 19))
        row = next(s for s in est.to_dict()["sources"] if s["source"] == "google_volume")
        self.assertEqual((row["count"], row["estimate_usd"]), (2, 0.0214))

    def test_live_path_with_fake_http_then_cache(self):
        http = BodyHttp()
        _, out, err = run_cli([KW, "--only", "free,google_volume,google_trend"], self.cfg, http)
        r = json.loads(out)
        self.assertEqual(r["volumes"][1]["monthly_avg"], 27100)
        self.assertNotIn(FAKE_SECRET, out + err)
        url = next(u for u in http.bodies if "aitorsm~keyword-volume" in u)
        self.assertIn("maxTotalChargeUsd=0.032", url, "실행 상한 = 예상 x1.5 (0.05 이하)")
        self.assertEqual(http.bodies[url]["keywords"], ["에어팟프로3", "에어팟프로"])
        self.assertAlmostEqual(Store(self.tmp).spent(date(2026, 11, 19)), r["cost_usd"], places=4)
        n = len(http.calls)
        _, out, _ = run_cli([KW, "--only", "free,google_volume,google_trend"], self.cfg, http)
        self.assertEqual(len(http.calls), n, "같은 날 같은 조회 → 저장본, 호출 0")
        self.assertTrue(json.loads(out)["cached"])


if __name__ == "__main__":
    unittest.main()
