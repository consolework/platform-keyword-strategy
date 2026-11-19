"""실측 자료(파크골프, 2026-11-19, 무료 소스) 시험. 네트워크 없음."""
import json
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kwstrategy.plan import clamp_counts, make_plan, parse_only  # noqa: E402
from kwstrategy.report import build_report  # noqa: E402
from kwstrategy.sources import Fetched  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "parkgolf"
SOURCES = ("naver", "datalab", "daum", "youtube", "nate", "zum")


def parkgolf_report() -> dict:
    fetched = {}
    for s in SOURCES:
        d = json.loads((FIX / f"{s}.json").read_text(encoding="utf-8"))
        fetched[s] = Fetched(s, d["ok"], d["raw"], d.get("usd", 0.0), d.get("error", ""))
    keys = {s: True for s in SOURCES}
    plans = make_plan(parse_only(None), keys, clamp_counts({}), 0, 2)
    return build_report("파크골프", plans, fetched, datetime(2026, 11, 19, 15, 0), clamp_counts({}), today=date(2026, 11, 19))


class ParkGolfFixtureTests(unittest.TestCase):
    def test_parkgolf_fixture_intent(self):
        r = parkgolf_report()
        self.assertEqual(r["errors"], [])
        self.assertIsNotNone(r["intent"]["primary"])
        self.assertTrue(r["intent"]["basis"].startswith("추론"))
        self.assertTrue(all(e["url"].startswith(("http://", "https://")) for e in r["intent"]["evidence"]))

    def test_nate_zum_samples_stay_on_domain(self):
        r = parkgolf_report()
        for name in ("nate", "zum"):
            ev = next(p for p in r["platforms"] if p["platform"] == name)["evidence"]
            self.assertEqual(ev["status"], "ok")
            self.assertIn("검색량 아님", ev["basis"])
            for s in ev["samples"]:
                host = urlparse(s["url"]).hostname or ""
                self.assertTrue(host == f"{name}.com" or host.endswith(f".{name}.com"), host)

    def test_daum_six_kinds_and_naver_volume_not_summed(self):
        r = parkgolf_report()
        daum = next(p for p in r["platforms"] if p["platform"] == "daum")["evidence"]
        self.assertEqual(len(daum["metrics"]), 6)
        naver = r["volumes"][0]
        self.assertEqual((naver["portal"], naver["country"]), ("naver", "KR"))
        self.assertIsInstance(naver["pc"], int)
        self.assertFalse(any(k in v for v in r["volumes"] for k in ("total", "sum")))


if __name__ == "__main__":
    unittest.main()
