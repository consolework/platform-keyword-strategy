"""네트워크 없는 시험: 저장된 실측 응답(에어팟프로3, 2026-11-19)과 가짜 HTTP 로 확인한다.

실행: python3 -m unittest discover -s tests -v
"""
import io
import json
import sys
import tempfile
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kwstrategy import cli  # noqa: E402
from kwstrategy import parse as P  # noqa: E402
from kwstrategy.config import Config  # noqa: E402
from kwstrategy.plan import clamp_counts, make_plan, naver_hints, normalize_keyword, parse_only, plan_cost  # noqa: E402
from kwstrategy.report import build_report  # noqa: E402
from kwstrategy.plan import SourcePlan  # noqa: E402
from kwstrategy.sources import Fetched, fetch_daum, fetch_portal_site, fetch_youtube  # noqa: E402
from kwstrategy.strategy import detail_and_related  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "airpods"
EXTRA = json.loads((ROOT / "tests" / "fixtures" / "portal" / "daum_extra.json").read_text(encoding="utf-8"))
KW = "에어팟프로3"
ALL_KEYS = {s: True for s in ("naver", "datalab", "daum", "youtube", "nate", "zum", "google", "threads", "instagram", "tiktok", "coupang",
                              "google_volume", "google_trend")}
VOL = ROOT / "tests" / "fixtures" / "volume"  # 실측 원본 (2026-11-19, 에어팟프로3 · 에어팟프로, 한국 · 한국어)
GV_ROWS = json.loads((VOL / "google_volume_airpods.json").read_text(encoding="utf-8"))
GT_ROWS = json.loads((VOL / "google_trend_airpods.json").read_text(encoding="utf-8"))
FAKE_SECRET = "SECRETVALUE123456"


def fixture(src: str) -> Fetched:
    d = json.loads((FIX / f"{src}.json").read_text(encoding="utf-8"))
    return Fetched(src, d["ok"], d["raw"], d.get("usd", 0.0), d.get("error", ""))


def all_fetched() -> dict:
    """airpods 실측 + 실측에 없는 칸(다음 image · book · web_recent, 유튜브 recent, 네이트 · 줌)은 daum_extra.json 으로."""
    out = {s: fixture(s) for s in ALL_KEYS if s not in ("nate", "zum", "google_volume", "google_trend")}
    out["google_volume"] = Fetched("google_volume", True, {"items": GV_ROWS}, 0.0214)
    out["google_trend"] = Fetched("google_trend", True, {"items": GT_ROWS}, 0.0016)
    out["daum"].raw = {**out["daum"].raw, **{k: EXTRA[k] for k in ("image", "book", "web_recent")}}
    out["youtube"].raw = {**out["youtube"].raw, "recent": out["youtube"].raw["search"]}
    for site in ("nate", "zum"):
        out[site] = Fetched(site, True, EXTRA[site])
    return out


def full_report(fetched: dict | None = None, only: str = "all") -> dict:
    plans = make_plan(parse_only(only), ALL_KEYS, clamp_counts({}), 0, 2)
    return build_report(KW, plans, fetched or all_fetched(), datetime(2026, 11, 19, 12, 0), clamp_counts({}))


class FakeHttp:
    """URL 로 저장된 원본을 돌려주는 가짜. 부른 횟수를 센다."""

    def __init__(self, fail: set[str] = frozenset()):
        self.calls: list[str] = []
        self.fail = fail

    def request(self, method, url, headers=None, body=None, timeout=50):
        self.calls.append(url)
        if any(f in url for f in self.fail):
            return 500, {"_error": "boom"}
        if "keywordstool" in url:
            return 200, fixture("naver").raw["keywordstool"]
        if "average-position-bid" in url:
            return 200, fixture("naver").raw["bids"]["MOBILE" if body["device"] == "MOBILE" else "PC"]
        if "datalab/search" in url:
            return 200, fixture("datalab").raw["search"]
        if "datalab/shopping" in url:
            return 200, fixture("datalab").raw["shopping"].get(body["category"], {"results": [{"data": []}]})
        if "dapi.kakao.com" in url:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            query = q.get("query", [""])[0]
            for site in ("nate", "zum"):
                if query.startswith(f"site:{site}.com "):
                    return 200, EXTRA[site]
            if q.get("sort") == ["recency"]:
                return 200, EXTRA["web_recent"]
            kind = url.split("/search/")[1].split("?")[0]
            return 200, fixture("daum").raw.get(kind) or EXTRA[kind]
        if "youtube/v3/search" in url and "order=date" in url:
            return 200, fixture("youtube").raw["search"]
        if "youtube/v3/search" in url:
            return 200, fixture("youtube").raw["search"]
        if "youtube/v3/videos" in url:
            return 200, fixture("youtube").raw["videos"]
        if "suggestqueries.google.com" in url:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query, keep_blank_values=True).get("q", [""])[0]
            row = next((r for r in fixture("google").raw["queries"] if r["q"] == q), None)
            return (200, [q, row["suggestions"], [], {}]) if row else (200, [q, [], [], {}])
        if "api.apify.com" in url:
            if Config().actor("google_volume") in url:
                return 201, GV_ROWS
            if Config().actor("google_trend") in url:
                return 201, GT_ROWS
            for p in ("instagram", "tiktok", "threads", "coupang"):
                if Config().actor(p) in url:
                    return 201, fixture(p).raw["items"]
        return 404, {"_error": "unknown"}


def fake_cfg(tmp: Path) -> Config:
    env = {k: FAKE_SECRET for k in ("APIFY_TOKEN", "NAVER_SEARCHAD_API_KEY", "NAVER_SEARCHAD_SECRET_KEY", "NAVER_SEARCHAD_CUSTOMER_ID", "NAVER_OPENAPI_CLIENT_ID", "NAVER_OPENAPI_CLIENT_SECRET", "KAKAO_REST_API_KEY", "YOUTUBE_API_KEY")}
    return Config(env=env, data_dir=tmp)


def run_cli(args, cfg, http, today=date(2026, 11, 19)):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.run(args, cfg, http, today)
    return code, out.getvalue(), err.getvalue()


class PlanTests(unittest.TestCase):
    def test_keyword_rules(self):
        self.assertEqual(normalize_keyword("  에어팟  프로3 "), "에어팟 프로3")
        with self.assertRaises(ValueError):
            normalize_keyword("   ")
        with self.assertRaises(ValueError):
            normalize_keyword("가" * 41)

    def test_default_is_free_only(self):
        free = {"naver", "datalab", "daum", "youtube", "nate", "zum", "google"}
        self.assertEqual(parse_only(None), free)
        self.assertEqual(parse_only("free,threads,insta"), free | {"threads", "instagram"})
        with self.assertRaises(ValueError):
            parse_only("facebook")

    def test_stage2_sources_marked_not_implemented(self):
        keys = {**ALL_KEYS, "bing": True}
        plans = {p.source: p for p in make_plan(parse_only("free,google,bing"), keys, clamp_counts({}), 0, 2)}
        self.assertEqual((plans["bing"].call, plans["bing"].reason), (False, "not_implemented"))
        self.assertTrue(plans["google"].call, "구글 자동완성은 무료 · 키 없음")
        self.assertIn("google", parse_only("all"))
        self.assertNotIn("bing", parse_only("all"))

    def test_google_is_keyless_and_ads_key_separate(self):
        st = Config(env={}).key_state()
        self.assertTrue(st["google"], "자동완성은 키 없이")
        self.assertFalse(st["google_ads"], "검색량(광고)은 2단계 키")
        self.assertTrue(Config(env={"GOOGLE_ADS_DEVELOPER_TOKEN": "x" * 10}).key_state()["google_ads"])
        plans = {p.source: p for p in make_plan(parse_only("google"), Config(env={}).key_state(), clamp_counts({}), 0, 2)}
        self.assertTrue(plans["google"].call)
        self.assertEqual(plan_cost(list(plans.values())), 0.0)

    def test_google_queries_at_most_five(self):
        from kwstrategy.plan import google_queries

        qs = google_queries(KW)
        self.assertLessEqual(len(qs), 5)
        self.assertEqual(qs[0], KW)
        self.assertTrue(all(q.startswith(KW) for q in qs))
        self.assertEqual(len(set(qs)), len(qs))

    def test_youtube_daily_cap(self):
        keys = {**ALL_KEYS, "nate": True, "zum": True}
        plans = {p.source: p for p in make_plan(parse_only(None), keys, clamp_counts({}), 0, 2, youtube_left=0)}
        self.assertEqual(plans["youtube"].reason, "capped")
        self.assertTrue(plans["nate"].call)

    def test_naver_ad_alias_keys(self):
        cfg = Config(env={"NAVER_AD_API_KEY": "a" * 8, "NAVER_AD_SECRET_KEY": "b" * 8, "NAVER_AD_CUSTOMER_ID": "c" * 8})
        self.assertTrue(cfg.key_state()["naver"])
        self.assertEqual(cfg.key("NAVER_SEARCHAD_SECRET_KEY"), "b" * 8)
        self.assertIn("b" * 8, cfg.secrets())

    def test_youtube_cap_config_and_store_count(self):
        self.assertEqual(Config(env={}).youtube_cap, 40)
        self.assertEqual(Config(env={"DAILY_YOUTUBE_CAP": "3"}).youtube_cap, 3)
        with tempfile.TemporaryDirectory() as t:
            from kwstrategy.store import Store

            st = Store(Path(t))
            d = date(2026, 11, 19)
            self.assertEqual(st.youtube_calls(d), 0)
            self.assertEqual(st.add_youtube_call(d), 1)
            self.assertEqual(st.youtube_calls(d), 1)
            self.assertTrue((Path(t) / "youtube_calls.json").exists())

    def test_unpicked_paid_platforms_are_skipped_and_free(self):
        plans = make_plan(parse_only("free,threads"), ALL_KEYS, clamp_counts({}), 0.0, 2.0)
        by = {p.source: p for p in plans}
        self.assertTrue(by["threads"].call)
        for p in ("instagram", "tiktok", "coupang"):
            self.assertEqual((by[p].call, by[p].reason), (False, "skipped"))
        self.assertAlmostEqual(plan_cost(plans), 0.04)

    def test_daily_cap_blocks_paid_calls(self):
        plans = make_plan(parse_only("all"), ALL_KEYS, clamp_counts({}), 1.97, 2.0)
        by = {p.source: p for p in plans}
        self.assertTrue(by["naver"].call, "무료는 상한과 상관없음")
        self.assertLessEqual(plan_cost(plans), 0.03 + 1e-9, "남은 예산 0.03달러 안에서만 부른다")
        self.assertTrue(all(not by[p].call and by[p].reason == "capped" for p in ("threads", "coupang")))

    def test_missing_key(self):
        keys = dict(ALL_KEYS, youtube=False)
        by = {p.source: p for p in make_plan(parse_only(None), keys, clamp_counts({}), 0, 2)}
        self.assertEqual(by["youtube"].reason, "no_key")

    def test_counts_clamped(self):
        c = clamp_counts({"threads": 999, "instagram": 0})
        self.assertEqual(c["threads"], 30)
        self.assertEqual(c["instagram"], 10)

    def test_naver_hints_add_root_for_model_numbers(self):
        self.assertEqual(naver_hints("에어팟프로3"), ["에어팟프로3", "에어팟프로"])
        self.assertEqual(naver_hints("갤럭시 S25"), ["갤럭시S25", "갤럭시S"])
        self.assertEqual(naver_hints("파크골프"), ["파크골프"])


class ParseTests(unittest.TestCase):
    def test_under10_kept(self):
        raw = {"keywordstool": {"keywordList": [{"relKeyword": "가나", "monthlyPcQcCnt": "< 10", "monthlyMobileQcCnt": "< 10", "compIdx": "낮음"}]}}
        ev = P.parse_naver("가나", raw)
        self.assertEqual(ev["status"], "under10")
        self.assertEqual(ev["metrics"][0]["value"], "< 10")

    def test_naver_real(self):
        ev = P.parse_naver(KW, fixture("naver").raw, fixture("datalab").raw)
        self.assertEqual(ev["status"], "ok")
        vals = {m["label"]: m["value"] for m in ev["metrics"]}
        self.assertGreater(vals["모바일 월 검색"], 0)
        self.assertIn("1위", ev["bids"]["mobile"])
        self.assertTrue(ev["trend"]["shopping"], "쇼핑인사이트 추이")
        self.assertGreater(len(ev["related"]), 5)

    def test_empty_when_keyword_missing(self):
        self.assertEqual(P.parse_naver("없는말", {"keywordstool": {"keywordList": []}})["status"], "empty")

    def test_co_tags_exclude_keyword_and_generic(self):
        posts = [{"tags": ["에어팟프로3", "fyp", "무선이어폰"], "weight": 10}, {"tags": ["무선이어폰", "추천추천추천"], "weight": 5}]
        good, generic = P.count_tags(posts, KW)
        self.assertEqual([g["tag"] for g in good], ["무선이어폰"])
        self.assertEqual(good[0]["count"], 2)
        self.assertEqual({g["tag"] for g in generic}, {"fyp", "추천추천추천"})

    def test_sns_parsers_on_real_data(self):
        for src, fn in (("instagram", P.parse_instagram), ("tiktok", P.parse_tiktok), ("threads", P.parse_threads)):
            ev = fn(KW, fixture(src).raw)
            self.assertEqual(ev["status"], "ok", src)
            self.assertTrue(ev["co_tags"], src)
            self.assertTrue(all(s["url"].startswith("http") for s in ev["samples"] if s["url"]), src)

    def test_coupang_words(self):
        ev = P.parse_coupang(KW, fixture("coupang").raw)
        self.assertEqual(ev["status"], "ok")
        self.assertTrue(ev["words"])
        self.assertIn("sponsored", ev["samples"][0])

    def test_daum_and_youtube(self):
        d = P.parse_daum(KW, fixture("daum").raw)
        self.assertTrue(any(m["label"] == "웹문서 수" for m in d["metrics"]))
        y = P.parse_youtube(KW, fixture("youtube").raw)
        self.assertEqual(y["status"], "ok")
        self.assertTrue(all("youtube.com/watch?v=" in s["url"] for s in y["samples"]))

    def test_daum_six_kinds_metrics_and_samples(self):
        raw = all_fetched()["daum"].raw
        d = P.parse_daum(KW, raw)
        self.assertEqual([m["label"] for m in d["metrics"]], ["웹문서 수", "동영상 수", "이미지 수", "블로그 글 수", "책 수", "카페 글 수"])
        kinds = {s["kind"] for s in d["samples"]}
        self.assertEqual(kinds, {"web", "vclip", "image", "blog", "book", "cafe"})
        self.assertTrue(all(s["url"].startswith(("http://", "https://")) for s in d["samples"]))
        self.assertTrue(all(sum(1 for s in d["samples"] if s["kind"] == k) <= 5 for k in kinds))
        self.assertNotIn("web_recent", kinds)

    def test_daum_failed_kind_is_dropped(self):
        raw = {**all_fetched()["daum"].raw, "book": {"_error": "HTTP 500"}}
        d = P.parse_daum(KW, raw)
        labels = [m["label"] for m in d["metrics"]]
        self.assertNotIn("책 수", labels)
        self.assertIn("웹문서 수", labels)
        self.assertEqual(d["status"], "ok")

    def test_portal_site_filters_lookalike_domains(self):
        raw = {"documents": [{"url": "https://news.nate.com/a", "title": "a"}, {"url": "https://news.nate.com.evil.kr/b", "title": "b"},
                             {"url": "http://x.com/?u=nate.com", "title": "c"}, {"url": "javascript:alert(1)", "title": "d"}]}
        ev = P.parse_portal_site("nate", KW, raw)
        self.assertEqual([s["url"] for s in ev["samples"]], ["https://news.nate.com/a"])
        self.assertIn("검색량 아님", ev["basis"])
        self.assertFalse(ev["native_api"])
        self.assertEqual(ev["connection"], "alternative")
        self.assertEqual(ev["metrics"], [{"label": "이번에 가져온 문서", "value": 1}])

    def test_portal_site_bare_domain_and_empty(self):
        ev = P.parse_portal_site("zum", KW, {"documents": [{"url": "https://zum.com/x", "title": "x"}, {"url": "https://notzum.com/y", "title": "y"}]})
        self.assertEqual([s["url"] for s in ev["samples"]], ["https://zum.com/x"])
        self.assertEqual(ev["basis"], "줌 콘텐츠 · 다음 웹 검색 인덱스의 site:zum.com 결과 · 자체 검색 API · 검색량 아님")
        self.assertEqual(P.parse_portal_site("zum", KW, {"documents": []})["status"], "empty")

    def test_recent_evidence_sorted_missing_dates_last(self):
        raw = {"web_recent": {"documents": [{"url": "https://a.kr", "title": "a", "datetime": "2026-11-01T00:00:00+09:00"},
                                             {"url": "https://b.kr", "title": "b"},
                                             {"url": "https://c.kr", "title": "c", "datetime": "2026-11-15T00:00:00+09:00"}]}}
        self.assertEqual([i["url"] for i in P.recent_items("daum", raw)], ["https://c.kr", "https://a.kr", "https://b.kr"])

    def test_recent_items_odd_dates_and_youtube(self):
        raw = {"web_recent": {"documents": [{"url": "https://a.kr", "title": "a", "datetime": "어제"},
                                             {"url": "ftp://x.kr", "title": "x", "datetime": "2026-11-20T00:00:00+09:00"},
                                             {"url": "https://c.kr", "title": "c", "datetime": "2026-11-15T00:00:00+09:00"},
                                             {"url": "https://d.kr", "title": "d", "datetime": None}]}}
        self.assertEqual([i["url"] for i in P.recent_items("daum", raw)], ["https://c.kr", "https://a.kr", "https://d.kr"])
        self.assertEqual(P.recent_items("daum", {"web_recent": {"_error": "HTTP 500"}}), [])
        yt = P.recent_items("youtube", {"recent": fixture("youtube").raw["search"]})
        self.assertTrue(yt and all("youtube.com/watch?v=" in i["url"] for i in yt))
        self.assertEqual([i["published"] for i in yt], sorted((i["published"] for i in yt), reverse=True))
        self.assertEqual(set(yt[0]), {"title", "url", "published"})

    def test_derived_detail_keywords_from_root(self):
        ev = P.parse_naver(KW, fixture("naver").raw)
        detail, related = detail_and_related(KW, ev)
        self.assertTrue(detail, "뿌리말 연관어로 세부 후보")
        self.assertTrue(all(d.startswith(KW) for d in detail))

    def test_other_model_tail_is_not_borrowed(self):
        from kwstrategy.strategy import derive_suffix

        self.assertEqual(derive_suffix("에어팟프로3", "에어팟수리"), "수리")
        self.assertEqual(derive_suffix("에어팟프로3", "에어팟프로2본체"), "", "에어팟프로2 부품은 다른 모델")
        self.assertEqual(derive_suffix("에어팟프로3", "에어팟3세대본체"), "")
        self.assertEqual(derive_suffix("에어팟프로3", "에어팟프로"), "")
        self.assertEqual(derive_suffix("에어팟프로3", "삼성버즈3"), "")
        naver = {"related": [{"keyword": "에어팟프로2본체"}, {"keyword": "에어팟한쪽분실"}, {"keyword": "에어팟중고"}]}
        detail, _ = detail_and_related(KW, naver)
        self.assertEqual(detail, [f"{KW} 한쪽분실", f"{KW} 중고"])

    def test_no_borrowed_tails_for_plain_keyword(self):
        naver = {"related": [{"keyword": "캠핑카"}, {"keyword": "캠핑카렌트"}, {"keyword": "캠핑의자추천"}]}
        detail, related = detail_and_related("캠핑의자", naver)
        self.assertEqual(detail, ["캠핑의자추천"])
        self.assertIn("캠핑카", related)

    def test_is_model_name(self):
        from kwstrategy.plan import is_model_name

        self.assertTrue(is_model_name("에어팟프로3"))
        self.assertTrue(is_model_name("갤럭시 3세대"))
        self.assertFalse(is_model_name("캠핑의자"))
        self.assertFalse(is_model_name("파크골프"))


class SourceTests(unittest.TestCase):
    def test_daum_six_kinds_and_recent(self):
        http = FakeHttp()
        f = fetch_daum(http, fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("daum", True))
        self.assertTrue(f.ok)
        self.assertEqual(set(f.raw), {"web", "vclip", "image", "blog", "book", "cafe", "web_recent"})
        self.assertTrue(any("/v3/search/book" in u for u in http.calls))
        self.assertTrue(any("sort=recency" in u for u in http.calls))
        self.assertTrue(all("size=5" in u for u in http.calls))

    def test_daum_partial_failure_keeps_rest(self):
        f = fetch_daum(FakeHttp(fail={"/v3/search/book"}), fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("daum", True))
        self.assertTrue(f.ok)
        self.assertIn("_error", f.raw["book"])
        self.assertNotIn("_error", f.raw["web"])

    def test_daum_all_fail_is_error(self):
        f = fetch_daum(FakeHttp(fail={"dapi.kakao.com"}), fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("daum", True))
        self.assertFalse(f.ok)

    def test_youtube_recent_added(self):
        http = FakeHttp()
        f = fetch_youtube(http, fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("youtube", True))
        self.assertIn("recent", f.raw)
        recent_url = next(u for u in http.calls if "order=date" in u)
        self.assertIn("maxResults=5", recent_url)
        self.assertNotIn("publishedAfter", recent_url)

    def test_youtube_recent_failure_keeps_source_ok(self):
        f = fetch_youtube(FakeHttp(fail={"order=date"}), fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("youtube", True))
        self.assertTrue(f.ok)
        self.assertIn("_error", f.raw["recent"])

    def test_portal_site_query(self):
        http = FakeHttp()
        f = fetch_portal_site(http, fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("nate", True))
        self.assertTrue(f.ok)
        self.assertTrue(any("site%3Anate.com" in u and "size=10" in u for u in http.calls))
        self.assertEqual(f.source, "nate")

    def test_fetch_all_calls_nate_zum_google_not_bing(self):
        from kwstrategy.sources import fetch_all

        keys = {**ALL_KEYS, "bing": True}
        plans = make_plan(parse_only("free,google,bing"), keys, clamp_counts({}), 0, 2)
        http = FakeHttp()
        got = fetch_all(http, fake_cfg(Path(tempfile.mkdtemp())), KW, plans)
        self.assertTrue(got["nate"].ok and got["zum"].ok)
        self.assertTrue(got["google"].ok)
        self.assertNotIn("bing", got)
        self.assertTrue(any("site%3Azum.com" in u for u in http.calls))


class GoogleTests(unittest.TestCase):
    """구글 자동완성 (키 없음). 실측 응답(에어팟프로3, 2026-11-19) 사용."""

    def test_fetch_google_url_and_no_key(self):
        from kwstrategy.sources import fetch_google

        http = FakeHttp()
        f = fetch_google(http, Config(env={}), KW, SourcePlan("google", True))
        self.assertTrue(f.ok)
        self.assertEqual(len(http.calls), 5)
        for u in http.calls:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query, keep_blank_values=True)
            self.assertTrue(u.startswith("https://suggestqueries.google.com/complete/search?"))
            self.assertEqual((q["client"], q["hl"], q["gl"], q["oe"]), (["firefox"], ["ko"], ["kr"], ["utf-8"]))
            self.assertNotIn("key", q)
        self.assertEqual([r["q"] for r in f.raw["queries"]][0], KW)

    def test_fetch_google_partial_and_total_failure(self):
        from kwstrategy.sources import fetch_google

        f = fetch_google(FakeHttp(fail={"%E3%84%B1"}), Config(env={}), KW, SourcePlan("google", True))  # 'ㄱ' 줄만 실패
        self.assertTrue(f.ok)
        self.assertEqual(sum("_error" in r for r in f.raw["queries"]), 1)
        self.assertIn("실패한 말 수", [m["label"] for m in P.parse_google(KW, f.raw)["metrics"]])
        bad = fetch_google(FakeHttp(fail={"suggestqueries"}), Config(env={}), KW, SourcePlan("google", True))
        self.assertFalse(bad.ok)
        self.assertIn("구글 자동완성 모두 실패", bad.error)

    def test_fetch_google_odd_body_is_error_row(self):
        from kwstrategy.sources import fetch_google

        class Odd:
            def request(self, *a, **k):
                return 200, {"_error": "JSON 아님"}

        self.assertFalse(fetch_google(Odd(), Config(env={}), KW, SourcePlan("google", True)).ok)

    def test_parse_google_real(self):
        ev = P.parse_google(KW, fixture("google").raw)
        self.assertEqual(ev["status"], "ok")
        self.assertTrue(ev["suggestion_only"])
        self.assertIn("검색량 아님", ev["basis"])
        self.assertEqual(ev["volume"]["status"], "skipped", "검색량은 google_volume 을 골라야")
        kws = [r["keyword"] for r in ev["related"]]
        self.assertIn("에어팟프로3 페어링", kws)
        self.assertNotIn(KW, kws, "키워드 자신은 뺀다")
        self.assertNotIn("에어팟프로3 vs", kws, "넣은 말 그대로는 뺀다")
        self.assertEqual(len(kws), len({P.squash(k) for k in kws}), "겹친 말은 한 번")
        self.assertTrue(all(set(r) == {"keyword", "query", "rank"} for r in ev["related"]), "검색량 같은 숫자 칸 없음")
        self.assertEqual(ev["related"][0], {"keyword": "에어팟프로3 페어링", "query": KW, "rank": 2})

    def test_parse_google_empty(self):
        ev = P.parse_google(KW, {"queries": [{"q": KW, "suggestions": [KW]}]})
        self.assertEqual(ev["status"], "empty")
        self.assertEqual(P.parse_google(KW, {})["status"], "empty")

    def test_google_strategy(self):
        from kwstrategy.strategy import google_compare, platform_strategy

        ev = P.parse_google(KW, fixture("google").raw)
        s = platform_strategy(KW, ev, None)
        self.assertEqual(s["source"], "google_autocomplete")
        self.assertEqual(s["hashtags"], [])
        self.assertLessEqual(len(s["detail_keywords"]), 10)
        self.assertTrue(all(P.squash(KW) in P.squash(d) for d in s["detail_keywords"]))
        self.assertFalse(any(" vs " in d for d in s["detail_keywords"]))
        # 첫 말만 몰리지 않게: 'ㄱ' · 'ㅅ' 줄에서 온 말도 들어간다
        self.assertIn("에어팟프로3 기능", s["detail_keywords"])
        self.assertIn("에어팟프로3 심박수 측정", s["detail_keywords"])
        self.assertEqual(google_compare(KW, ev)[:3], ["에어팟5", "버즈4프로", "에어팟4"])
        self.assertIn("버즈4프로", s["related_keywords"])
        self.assertIn("검색량", s["detail_note"])
        self.assertTrue(any("검색량 숫자는 없어요" in h for h in s["how_to"]))

    def test_google_in_report(self):
        r = full_report()
        g = next(p for p in r["platforms"] if p["platform"] == "google")
        self.assertEqual(g["status"], "ok")
        self.assertEqual(g["strategy"]["source"], "google_autocomplete")
        self.assertIn("구글은 자동완성 추천어예요 — 검색량이 아니에요", r["rules"])
        nv = next(p for p in r["platforms"] if p["platform"] == "naver")
        self.assertNotEqual(nv["strategy"]["detail_keywords"], g["strategy"]["detail_keywords"], "네이버 칸에 구글을 섞지 않음")
        f = all_fetched()
        f["google"] = Fetched("google", False, error="HTTP 429")
        r2 = full_report(f)
        self.assertEqual(next(p for p in r2["platforms"] if p["platform"] == "google")["status"], "error")
        self.assertEqual([e["source"] for e in r2["errors"]], ["google"])
        self.assertEqual(next(p for p in r2["platforms"] if p["platform"] == "naver")["status"], "ok")

    def test_cli_google_only_without_env(self):
        with tempfile.TemporaryDirectory() as t:
            cfg = Config(env={}, data_dir=Path(t))
            http = FakeHttp()
            code, out, err = run_cli([KW, "--only", "google"], cfg, http)
            self.assertEqual(code, 0)
            self.assertIn("google: 부름 · 무료 (자동완성", err)
            self.assertTrue(all("suggestqueries.google.com" in u for u in http.calls))
            r = json.loads(out)
            self.assertEqual(r["cost_usd"], 0.0)
            self.assertEqual(next(p for p in r["platforms"] if p["platform"] == "google")["status"], "ok")


class ReportTests(unittest.TestCase):
    def test_full_report_shape_and_order(self):
        plans = make_plan(parse_only("all"), ALL_KEYS, clamp_counts({}), 0, 2)
        r = build_report(KW, plans, all_fetched(), datetime(2026, 11, 19, 12, 0), clamp_counts({}))
        self.assertEqual([p["platform"] for p in r["platforms"]], ["naver", "google", "youtube", "instagram", "threads", "tiktok", "coupang", "daum", "nate", "zum"])
        ig = next(p for p in r["platforms"] if p["platform"] == "instagram")
        self.assertEqual(ig["strategy"]["hashtags"][0], "#에어팟프로3")
        self.assertLessEqual(len(ig["strategy"]["hashtags"]), 5)
        th = next(p for p in r["platforms"] if p["platform"] == "threads")
        self.assertLessEqual(len(th["strategy"]["hashtags"]), 3)
        self.assertIsNotNone(r["summary"]["shopping"])
        self.assertIsNotNone(r["summary"]["shortform"])
        self.assertIn("(추론)", r["summary"]["headline"])

    def test_nate_zum_platforms_have_evidence_only(self):
        r = full_report()
        by = {p["platform"]: p for p in r["platforms"]}
        for site, url in (("nate", "https://news.nate.com/view/20261116n00001"), ("zum", "https://news.zum.com/articles/1000001")):
            self.assertEqual(by[site]["strategy"], {})
            self.assertEqual(by[site]["status"], "ok")
            self.assertIn(url, [s["url"] for s in by[site]["evidence"]["samples"]])
            self.assertFalse(any("evil" in s["url"] or "x.com" in s["url"] for s in by[site]["evidence"]["samples"]))
        self.assertIn("네이트 · 줌은 다음 인덱스로 찾은 문서예요 — 자체 검색량이 아니에요", r["rules"])

    def test_recent_evidence_in_report(self):
        r = full_report()
        self.assertEqual([e["source"] for e in r["recent_evidence"]], ["daum_web", "youtube"])
        self.assertTrue(all(e["order"] == "date_descending" for e in r["recent_evidence"]))
        daum = r["recent_evidence"][0]["items"]
        self.assertEqual(daum[-1]["url"], "https://blog.example.kr/airpods-pro3-review", "날짜 없는 것은 끝")
        f = all_fetched()
        f["youtube"] = Fetched("youtube", False, error="HTTP 403")
        self.assertEqual([e["source"] for e in full_report(f)["recent_evidence"]], ["daum_web"])

    def test_volumes_never_summed(self):
        r = full_report()
        self.assertEqual([v["portal"] for v in r["volumes"]], ["naver", "google", "bing"])
        self.assertFalse(any("total" in v or "sum" in v for v in r["volumes"]))
        self.assertEqual(r["volumes"][2]["country"], "US")
        nv = r["volumes"][0]
        self.assertEqual((nv["country"], nv["language"], nv["period"]), ("KR", "ko", "최근 한 달"))
        self.assertGreater(nv["mobile"], 0)
        self.assertEqual(r["volumes"][1]["status"], "ok", "all 에는 google_volume 이 든다")
        self.assertNotIn("pc", r["volumes"][1])
        g = full_report(only="free")["volumes"][1]
        self.assertEqual(g["status"], "skipped", "자동완성만 — 검색량은 google_volume 을 골라야")
        self.assertIn("google_volume", g["note"])
        self.assertIn("GOOGLE_ADS_DEVELOPER_TOKEN", g["note"], "광고 계정 길은 2단계로 적어 둔다")
        self.assertNotIn("monthly_avg", g)
        self.assertEqual(full_report(only="naver")["volumes"][1]["status"], "skipped", "고르지 않음")
        keys = {**ALL_KEYS, "bing": True}
        plans = make_plan(parse_only("free,bing"), keys, clamp_counts({}), 0, 2)
        r2 = build_report(KW, plans, all_fetched(), datetime(2026, 11, 19, 12, 0), clamp_counts({}))
        self.assertEqual([v["status"] for v in r2["volumes"][1:]], ["skipped", "not_implemented"])
        self.assertIn("한국", r2["volumes"][2]["note"], "빙은 한국 숫자가 없다고 적는다")

    def test_one_failure_keeps_others(self):
        f = all_fetched()
        f["tiktok"] = Fetched("tiktok", False, error="HTTP 500")
        plans = make_plan(parse_only("all"), ALL_KEYS, clamp_counts({}), 0, 2)
        r = build_report(KW, plans, f, datetime(2026, 11, 19))
        st = {p["platform"]: p["status"] for p in r["platforms"]}
        self.assertEqual(st["tiktok"], "error")
        self.assertEqual(st["instagram"], "ok")
        self.assertEqual(r["errors"][0]["source"], "tiktok")

    def test_skipped_platforms_have_no_strategy(self):
        plans = make_plan(parse_only(None), ALL_KEYS, clamp_counts({}), 0, 2)
        r = build_report(KW, plans, {s: v for s, v in all_fetched().items() if s in ("naver", "datalab", "daum", "youtube")}, datetime(2026, 11, 19))
        th = next(p for p in r["platforms"] if p["platform"] == "threads")
        self.assertEqual((th["status"], th["strategy"]), ("skipped", {}))
        self.assertEqual(r["cost_usd"], 0.0)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = fake_cfg(self.tmp)

    def test_dry_run_calls_nothing(self):
        http = FakeHttp()
        code, out, err = run_cli([KW, "--only", "all", "--dry-run"], self.cfg, http)
        self.assertEqual(code, 0)
        self.assertEqual(http.calls, [])
        self.assertIn("예상", err)

    def test_free_only_never_calls_apify(self):
        http = FakeHttp()
        code, out, _ = run_cli([KW], self.cfg, http)
        self.assertEqual(code, 0)
        self.assertFalse(any("apify" in u for u in http.calls))
        self.assertEqual(json.loads(out)["cost_usd"], 0.0)

    def test_second_same_lookup_uses_cache(self):
        http = FakeHttp()
        run_cli([KW, "--only", "free,threads"], self.cfg, http)
        n = len(http.calls)
        _, out, err = run_cli([KW, "--only", "free,threads"], self.cfg, http)
        self.assertEqual(len(http.calls), n, "두 번째는 호출 0")
        self.assertTrue(json.loads(out)["cached"])

    def test_youtube_calls_counted_and_capped(self):
        from kwstrategy.store import Store

        day = date(2026, 11, 19)
        self.cfg.env["DAILY_YOUTUBE_CAP"] = "1"
        http = FakeHttp()
        run_cli([KW], self.cfg, http, day)
        run_cli([KW], self.cfg, http, day)  # 저장본 → 세지 않음
        self.assertEqual(Store(self.tmp).youtube_calls(day), 1)
        http = FakeHttp()
        run_cli(["다른키워드", "--no-cache"], self.cfg, http, day)
        self.assertFalse(any("youtube" in u for u in http.calls), "하루 상한 다 씀 → 유튜브 안 부름")

    def test_spend_recorded_and_cap_respected(self):
        from kwstrategy.store import Store

        Store(self.tmp).add_spent(date(2026, 11, 19), 1.999)  # 남은 0.001 < 가장 싼 유료(트렌드 0.00155)
        http = FakeHttp()
        _, out, _ = run_cli([KW, "--only", "all"], self.cfg, http)
        r = json.loads(out)
        self.assertFalse(any("apify" in u for u in http.calls), "상한 넘으면 유료 호출 0")
        self.assertTrue(all(p["status"] == "capped" for p in r["platforms"] if p["platform"] in ("threads", "coupang")))

    def test_no_secret_values_in_output_or_raw(self):
        http = FakeHttp()
        raw_dir = self.tmp / "raw"
        _, out, err = run_cli([KW, "--only", "all", "--save-raw", str(raw_dir)], self.cfg, http)
        self.assertNotIn(FAKE_SECRET, out + err)
        for f in raw_dir.glob("*.json"):
            self.assertNotIn(FAKE_SECRET, f.read_text())

    def test_bad_keyword(self):
        code, _, err = run_cli(["   "], self.cfg, FakeHttp())
        self.assertEqual(code, 2)
        self.assertIn("키워드", err)

    def test_fixtures_have_no_real_secrets(self):
        real = Config.load().secrets()
        for f in FIX.glob("*.json"):
            text = f.read_text()
            for s in real:
                self.assertNotIn(s, text, f.name)


if __name__ == "__main__":
    unittest.main()
