import unittest
from datetime import date

from kwstrategy.intent import CUES, INTENTS, classify

TODAY = date(2026, 11, 19)


class IntentTest(unittest.TestCase):
    def test_purchase_from_related_volume(self):
        naver = {"related": [{"keyword": "파크골프채 가격", "pc": 1000, "mobile": 9000}, {"keyword": "파크골프 규칙", "pc": 10, "mobile": 50}]}
        r = classify("파크골프", naver, [], [], TODAY)
        self.assertEqual(r["primary"], "구매"); self.assertIn("기능", r["scores"])
        self.assertTrue(r["basis"].startswith("추론"))

    def test_recent_issue_needs_three_recent_and_news_word(self):
        recent = [{"title": f"파크골프장 개장 {i}", "url": f"https://a.kr/{i}", "published": "2026-11-1%d" % i} for i in range(3)]
        r = classify("파크골프", None, [], recent, TODAY)
        self.assertEqual(r["primary"], "최신이슈"); self.assertTrue(any("원인 미확인" in u for u in r["unconfirmed"]))

    def test_recent_issue_not_triggered_by_two_or_old_or_plain(self):
        two = [{"title": f"파크골프장 개장 {i}", "url": f"https://a.kr/{i}", "published": "2026-11-1%d" % i} for i in range(2)]
        old = [{"title": f"파크골프장 개장 {i}", "url": f"https://a.kr/{i}", "published": "2026-10-0%d" % (i + 1)} for i in range(3)]
        plain = [{"title": f"파크골프 이야기 {i}", "url": f"https://a.kr/{i}", "published": "2026-11-1%d" % i} for i in range(3)]
        for recent in (two, old, plain):
            r = classify("파크골프", None, [], recent, TODAY)
            self.assertEqual(r["scores"]["최신이슈"], 0.0)
            self.assertFalse(any("원인 미확인" in u for u in r["unconfirmed"]))

    def test_intent_no_signals(self):
        r = classify("zzqx", None, [], [], TODAY)
        self.assertIsNone(r["primary"]); self.assertTrue(any("단서 부족" in u for u in r["unconfirmed"]))
        self.assertEqual(r["secondary"], []); self.assertEqual(r["evidence"], [])
        self.assertEqual(set(r["scores"]), set(INTENTS))

    def test_comparison_titles_and_secondary_threshold(self):
        samples = [
            {"title": "파크골프채 비교 순위", "url": "https://a.kr/1", "published": "2026-11-01", "kind": "web"},
            {"title": "A vs B 파크골프", "url": "https://a.kr/2", "published": "2026-11-02", "kind": "blog"},
            {"title": "파크골프채 추천", "url": "", "published": "", "kind": "cafe"},
            {"title": "파크골프 하는법", "url": "https://a.kr/4", "published": "2026-11-03"},
            {"title": "파크골프 가격", "url": "https://a.kr/5", "published": "2026-11-04"},
        ]
        r = classify("파크골프", None, samples, [], TODAY)
        self.assertEqual(r["primary"], "비교")  # 3건
        self.assertEqual(r["secondary"], [])  # 기능 1 · 구매 1 은 3의 50% 미만
        samples.append({"title": "파크골프 규칙 배우기", "url": "https://a.kr/6", "published": ""})
        r = classify("파크골프", None, samples, [], TODAY)
        self.assertEqual(r["secondary"], ["기능"])  # 2 >= 1.5
        ev = r["evidence"]
        self.assertLessEqual(len(ev), 5)
        self.assertTrue(all(e["url"].startswith(("http://", "https://")) for e in ev))
        self.assertEqual(ev[0]["intent"], "비교"); self.assertEqual(ev[0]["source"], "web")
        self.assertEqual([e["url"] for e in ev], ["https://a.kr/1", "https://a.kr/2", "https://a.kr/4", "https://a.kr/6"])
        self.assertEqual([e["source"] for e in ev if e["url"] == "https://a.kr/4"], ["unknown"])
        self.assertEqual(set(ev[0]), {"title", "url", "published", "source", "intent"})

    def test_under10_volume_counts_as_five(self):
        naver = {"related": [{"keyword": "파크골프 오류", "pc": "< 10", "mobile": "< 10"}]}
        r = classify("파크골프", naver, [], [], TODAY)
        self.assertEqual(r["primary"], "문제해결")
        self.assertAlmostEqual(r["scores"]["문제해결"], 1.3, places=2)  # log10(5+5+10)
        self.assertEqual(r["evidence"], [])  # 연관어는 URL 없음 → 근거 문서 아님
        self.assertTrue(any(s["from"] == "related" for s in r["signals"]))

    def test_recent_evidence_wrapper_accepted(self):
        items = [{"title": f"신제품 출시 {i}", "url": f"https://y.kr/{i}", "published": "2026-11-1%dT00:00:00Z" % i} for i in range(3)]
        r = classify("파크골프", None, [], [{"source": "youtube", "order": "date_descending", "items": items}], TODAY)
        self.assertEqual(r["primary"], "최신이슈")
        self.assertEqual({e["source"] for e in r["evidence"]}, {"youtube"})

    def test_report_has_intent(self):
        from datetime import datetime

        from kwstrategy.plan import clamp_counts, make_plan, parse_only
        from kwstrategy.report import build_report
        from tests.test_offline import ALL_KEYS, KW, all_fetched

        plans = make_plan(parse_only("all"), ALL_KEYS, clamp_counts({}), 0, 2)
        r = build_report(KW, plans, all_fetched(), datetime(2026, 11, 19, 12, 0), clamp_counts({}))
        self.assertIn(r["intent"]["primary"], (None, "기능", "정보", "비교", "구매", "문제해결", "최신이슈"))
        self.assertTrue(all(e["url"].startswith(("http://", "https://")) for e in r["intent"]["evidence"]))
        self.assertTrue(r["intent"]["basis"].startswith("추론"))
        allowed = ("daum_", "youtube", "nate", "zum", "instagram", "threads", "tiktok", "coupang")
        self.assertTrue(all(e["source"].startswith(allowed) for e in r["intent"]["evidence"]), r["intent"]["evidence"])
        self.assertTrue(r["intent"]["evidence"], "fixture 제목에 단서가 있다")
        # today 를 주면 그날 기준으로 최신이슈를 센다 (먼 미래면 14일 창 밖)
        far = build_report(KW, plans, all_fetched(), datetime(2026, 11, 19, 12, 0), clamp_counts({}), today=date(2027, 6, 1))
        self.assertEqual(far["intent"]["scores"]["최신이슈"], 0.0)

    def test_cues_cover_all_intents(self):
        self.assertEqual(INTENTS, ("기능", "정보", "비교", "구매", "문제해결", "최신이슈"))
        for name in INTENTS:
            self.assertIn(name, CUES)


if __name__ == "__main__":
    unittest.main()
