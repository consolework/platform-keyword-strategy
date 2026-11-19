# kw-strategy × portal-search-intent 통합 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** kw-strategy 한 번 조회로 "왜 검색하나(의도 · 근거)"와 "무엇으로 올리나(공략)"를 함께 내고, 수강생용 스킬 ZIP으로 나눠 줄 수 있게 한다.

**Architecture:** ZIP의 호출을 기존 단계(sources → parse → strategy/intent → report → ai)에 맞춰 다시 쓴다. 새 순수 모듈 `intent.py`가 규칙으로 의도를 나누고, AI는 같은 Gemini 호출에서 의도 칸을 더 쓰되 따로 검사한다. 2단계 소스(google · bing)는 이름만 있고 `not_implemented`.

**Tech Stack:** Python 3.10+, 표준 라이브러리만, `unittest`.

**Spec:** `docs/superpowers/specs/2026-11-19-portal-intent-merge-design.md`

## Global Constraints

- Python 3.10 이상, 표준 라이브러리만. 새 의존성 금지.
- 시험 실행: `python3 -m unittest discover -s tests -v` (네트워크 없음). 매 작업 끝에 전부 통과.
- 기존 결과 JSON 칸 이름 · 모양 유지. 추가만 한다 (`intent` · `recent_evidence` · `volumes`, `platforms`에 nate · zum).
- 숫자 합산 금지: 나라 · 언어 · 기간 · 포털이 다른 숫자는 한 칸에 더하지 않는다. `volumes`에 합계 칸 없음.
- 문서 수 · 결과 수는 검색량이 아니다. 네이트 · 줌 근거 basis 문구: `"{이름} 콘텐츠 · 다음 웹 검색 인덱스의 site:{도메인} 결과 · 자체 검색 API · 검색량 아님"`.
- 의도는 항상 추론: `intent.basis`는 `"추론 — 연관어 · 문서 제목 · 최신 자료로 나눔"`.
- 네이버 오픈API(블로그 · 뉴스) 결과는 AI 입력에 넣지 않는다.
- 키 값은 출력 · 로그 · 결과 · 저장본 · 배포 ZIP에 없음 (`assert_no_secrets` 통과).
- 과장어: `BANNED`(급등 · 실시간 · 폭증 · 무조건 · 100% · 보장) 유지. `HYPE`는 `("최고의", "최강", "유일한", "압도적", "완벽", "반드시")` 6개만.
- 유튜브 하루 상한 `DAILY_YOUTUBE_CAP` 기본 40 (조회 수 기준).

## Review Focus

1. 카카오 6종 중 일부만 실패(예: book 500) → 나머지 숫자는 나오고 실패한 칸만 빠짐, 소스 전체가 error가 되지 않음. → Task 4 `test_daum_partial_failure_keeps_rest`.
2. `site:nate.com` 결과에 다른 도메인(예: `news.nate.com.evil.kr`, `http://x.com/?u=nate.com`)이 섞임 → 걸러짐. → Task 5 `test_portal_site_filters_lookalike_domains`.
3. 최신순 자료의 날짜가 비었거나 모양이 다름 → 정렬이 깨지지 않고 날짜 없는 것은 끝으로. → Task 5 `test_recent_evidence_sorted_missing_dates_last`.
4. 연관어 · 문서가 하나도 없는 키워드 → `intent.primary`는 `null`, `unconfirmed`에 "단서 부족", 오류 없음. → Task 6 `test_intent_no_signals`.
5. 오늘 저장본(의도 칸이 없는 예전 모양)을 다시 읽음 → 깨지지 않음. → Task 8 `test_old_cache_without_intent_still_loads`.

---

### Task 1: 과장어 범위 줄이기 + AI 입력 예시 글의 금지어 가리기

**Files:**
- Modify: `kwstrategy/ai.py:14-16` (`HYPE`), `kwstrategy/ai.py:62-89` (`build_prompt`)
- Test: `tests/test_ai.py:79-86` (기존 `test_hype_and_english_rejected` 수정), 새 시험 2개

**Interfaces:**
- Produces: `HYPE: tuple[str, ...]` (6개), `mask_banned(text: str) -> str` (in `ai.py`)

- [ ] **Step 1: 실패하는 시험 쓰기** (`tests/test_ai.py`)

```python
def test_hype_and_english_rejected(self):  # 기존 시험을 바꾼다: 역대급 → 최강
    r = report(); d = json.loads(good_reply(r))
    d["platforms"]["youtube"]["tips"] = ["최강 신기능을 설명하세요"]
    d["platforms"]["threads"]["tips"] = ["Are the newest AirPods worth it? 처럼 물어보세요"]
    _, problem = validate(json.dumps(d, ensure_ascii=False), r)
    self.assertIn("youtube 에 '최강'", problem)
    self.assertIn("threads 에 영어 문장", problem)

def test_casual_tone_words_allowed(self):
    r = report(); d = json.loads(good_reply(r))
    d["platforms"]["instagram"]["tips"] = ["캠핑 필수템처럼 소개하세요", "끝판왕 비교 컷을 넣으세요"]
    result, problem = validate(json.dumps(d, ensure_ascii=False), r)
    self.assertEqual(problem, ""); self.assertIsNotNone(result)

def test_banned_words_masked_in_prompt_samples(self):
    from kwstrategy.ai import mask_banned
    self.assertEqual(mask_banned("검색 급등 실시간 1위"), "검색 ○○ ○○○ 1위")
    self.assertEqual(mask_banned("내구성 끝판왕"), "내구성 끝판왕")
```

- [ ] **Step 2: 실행해 실패 확인**
Run: `python3 -m unittest tests.test_ai -v`
Expected: `test_casual_tone_words_allowed` FAIL ('필수템' 같은 말), `test_banned_words_masked_in_prompt_samples` ERROR (ImportError)

- [ ] **Step 3: 구현**
  - `HYPE = ("최고의", "최강", "유일한", "압도적", "완벽", "반드시")`.
  - `mask_banned(text)`: `BANNED + HYPE` 각 단어를 같은 글자 수의 `○`로 바꾼다.
  - `build_prompt`의 `예시 글:` 줄과 `자주 나온 말:` 줄에 `mask_banned` 적용.

- [ ] **Step 4: 전체 시험 통과 확인**
Run: `python3 -m unittest discover -s tests -v` → Expected: OK

- [ ] **Step 5: Commit** — `fix(ai): 말투성 과장어는 허용, 최상급 · 숫자 과장만 막기`

---

### Task 2: 세부 키워드 꼬리 빌리기는 새 모델명일 때만

**Files:**
- Modify: `kwstrategy/strategy.py:29-48` (`detail_and_related`), `kwstrategy/plan.py:26-33` (모델명 판별 함수 분리)
- Test: `tests/test_offline.py` (`StrategyTests` 쪽, 새 시험)

**Interfaces:**
- Produces: `is_model_name(kw: str) -> bool` in `kwstrategy/plan.py` (끝이 `\d+세대` 또는 `\d+`면 True). `naver_hints`가 이것을 쓴다.

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
def test_no_borrowed_tails_for_plain_keyword(self):
    naver = {"related": [{"keyword": "캠핑카"}, {"keyword": "캠핑카렌트"}, {"keyword": "캠핑의자추천"}]}
    detail, related = detail_and_related("캠핑의자", naver)
    self.assertEqual(detail, ["캠핑의자추천"])
    self.assertIn("캠핑카", related)

def test_is_model_name(self):
    from kwstrategy.plan import is_model_name
    self.assertTrue(is_model_name("에어팟프로3")); self.assertTrue(is_model_name("갤럭시 3세대"))
    self.assertFalse(is_model_name("캠핑의자")); self.assertFalse(is_model_name("파크골프"))
```

- [ ] **Step 2: 실패 확인** — Run: `python3 -m unittest tests.test_offline -v` → `test_no_borrowed_tails_for_plain_keyword` FAIL (`캠핑의자 카` 포함)

- [ ] **Step 3: 구현** — `detail_and_related`에서 `derived` 후보는 `is_model_name(keyword)`일 때만 만든다. 기존 에어팟 시험(`한쪽분실` · `중고`)은 그대로 통과해야 한다.

- [ ] **Step 4: 전체 시험 통과** — `python3 -m unittest discover -s tests -v` → OK

- [ ] **Step 5: Commit** — `fix(strategy): 세부 키워드 꼬리 빌리기는 새 모델명에만`

---

### Task 3: 소스 목록 · 키 별칭 · 2단계 자리 · 유튜브 하루 상한

**Files:**
- Modify: `kwstrategy/config.py` (소스 목록, `SECRET_NAMES`, `key_state`, 별칭), `kwstrategy/plan.py:36-90` (`parse_only`, `make_plan`), `kwstrategy/store.py` (유튜브 조회 수), `kwstrategy/service.py:44-53` (`Estimate.lines` 사유 문구), `kwstrategy/service.py:92-121` (`lookup`에서 유튜브 수 기록), `.env.example`
- Test: `tests/test_offline.py:94-95` (기존 `test_default_is_free_only` 수정), 새 시험

**Interfaces:**
- Produces (config):
  - `FREE_SOURCES = ("naver", "datalab", "daum", "youtube", "nate", "zum")`
  - `STAGE2_SOURCES = ("google", "bing")`
  - `ALL_SOURCES = FREE_SOURCES + STAGE2_SOURCES + PAID_PLATFORMS`
  - `KEY_ALIASES = {"NAVER_SEARCHAD_API_KEY": "NAVER_AD_API_KEY", "NAVER_SEARCHAD_SECRET_KEY": "NAVER_AD_SECRET_KEY", "NAVER_SEARCHAD_CUSTOMER_ID": "NAVER_AD_CUSTOMER_ID"}` — `Config.key(name)`은 본 이름이 비면 별칭을 본다. `SECRET_NAMES`에 별칭 · `GOOGLE_ADS_*` · `BING_ADS_*` 이름 추가 (`secrets()` 검사 대상).
  - `Config.youtube_cap -> int` (`DAILY_YOUTUBE_CAP`, 기본 40)
  - `key_state()`에 `"nate"`, `"zum"`(= 카카오 키), `"google"`, `"bing"`(항상 False 아님: 키 이름이 있어도 1단계는 아래 사유) 추가
- Produces (plan): `SourcePlan.reason`에 `"not_implemented"` 추가. `make_plan(selected, keys, counts, spent_today, daily_cap, youtube_left: int = 1_000_000)` — google · bing은 고르면 항상 `not_implemented`; youtube는 `youtube_left <= 0`이면 `capped`. `free`/`all` 묶음에 google · bing은 넣지 않는다 (명시해서 고를 때만, 결과는 `not_implemented`).
- Produces (store): `Store.youtube_calls(day) -> int`, `Store.add_youtube_call(day) -> int` (`data/youtube_calls.json`)
- `Estimate.lines` 문구: `not_implemented` → `"아직 준비 중 (2단계, 계정 필요)"`

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
def test_default_is_free_only(self):  # 기존 시험 수정
    free = {"naver", "datalab", "daum", "youtube", "nate", "zum"}
    self.assertEqual(parse_only(None), free)
    self.assertEqual(parse_only("free,threads,insta"), free | {"threads", "instagram"})
    with self.assertRaises(ValueError):
        parse_only("facebook")

def test_stage2_sources_marked_not_implemented(self):
    keys = {**ALL_KEYS, "nate": True, "zum": True, "google": True, "bing": True}
    plans = {p.source: p for p in make_plan(parse_only("free,google,bing"), keys, clamp_counts({}), 0, 2)}
    self.assertEqual((plans["google"].call, plans["google"].reason), (False, "not_implemented"))
    self.assertNotIn("google", parse_only("all"))

def test_youtube_daily_cap(self):
    keys = {**ALL_KEYS, "nate": True, "zum": True}
    plans = {p.source: p for p in make_plan(parse_only(None), keys, clamp_counts({}), 0, 2, youtube_left=0)}
    self.assertEqual(plans["youtube"].reason, "capped")

def test_naver_ad_alias_keys(self):
    cfg = Config(env={"NAVER_AD_API_KEY": "a" * 8, "NAVER_AD_SECRET_KEY": "b" * 8, "NAVER_AD_CUSTOMER_ID": "c" * 8})
    self.assertTrue(cfg.key_state()["naver"])
    self.assertIn("b" * 8, cfg.secrets())
```

- [ ] **Step 2: 실패 확인** — `python3 -m unittest tests.test_offline -v` → 위 4개 FAIL/ERROR

- [ ] **Step 3: 구현** — 위 Interfaces 그대로. `Config.load`가 별칭 · 새 키 이름도 환경변수에서 읽게 `SECRET_NAMES` 갱신, `DAILY_YOUTUBE_CAP` 접두어 허용. `service.estimate`가 `cfg.youtube_cap - store.youtube_calls(today)`를 `youtube_left`로 넘김. `service.lookup`은 저장본이 아니고 youtube를 실제로 불렀으면 `store.add_youtube_call(today)`. `fake_cfg`(tests)는 그대로 둔다(카카오 키로 nate · zum이 켜짐). `.env.example`에 `DAILY_YOUTUBE_CAP=40`, 2단계 키 이름 주석 추가.

- [ ] **Step 4: 전체 시험** — `build_report`는 `PARSERS`에 없는 소스(nate · zum · google · bing)를 무시하므로 기존 순서 시험도 그대로 통과해야 한다. Run: `python3 -m unittest discover -s tests -v` → OK

- [ ] **Step 5: Commit** — `feat(plan): nate·zum 무료 소스, google·bing 자리, 유튜브 하루 상한, 네이버 키 별칭`

---

### Task 4: 소스 호출 넓히기 (다음 6종 + 최신순, 유튜브 최신순, 네이트 · 줌)

**Files:**
- Modify: `kwstrategy/sources.py:133-165` (`fetch_daum`, `fetch_youtube`), `kwstrategy/sources.py:192-218` (`fetch_all`)
- Create: `tests/fixtures/portal/daum_extra.json` (image · book · web_recent · nate · zum 손으로 만든 작은 응답, 문서 2~3개씩, 하나는 가짜 도메인)
- Modify: `tests/test_offline.py:41-70` (`FakeHttp`: 카카오 `image` · `book`(v3) · `sort=recency` · `query=site:...` 분기, 유튜브 `order=date` 분기)
- Test: `tests/test_offline.py` 새 `SourceTests`

**Interfaces:**
- Produces (raw 모양, Task 5가 읽음):
  - `fetch_daum` raw: `{"web", "vclip", "image", "blog", "book", "cafe", "web_recent"}` 각 카카오 응답 또는 `{"_error": "HTTP n"}`. 크기: 각 5. book은 `https://dapi.kakao.com/v3/search/book`. web_recent는 `sort=recency`.
  - `fetch_youtube` raw: 기존 `{"search", "videos"}` + `"recent"`: 유튜브 search 응답(`order=date`, `maxResults=5`, `regionCode=KR`, `relevanceLanguage=ko`, publishedAfter 없음) 또는 `{"_error": ...}`. recent 실패해도 소스는 ok.
  - `fetch_portal_site(http, cfg, kw, plan) -> Fetched`: `plan.source in ("nate", "zum")`, 다음 web `query="site:{도메인} {kw}"`, size 10. raw = 카카오 응답 그대로 (도메인 거르기는 Task 5 parse에서).
  - `fetch_all`: nate · zum → `fetch_portal_site`.

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
class SourceTests(unittest.TestCase):
    def test_daum_six_kinds_and_recent(self):
        http = FakeHttp(); f = fetch_daum(http, fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("daum", True))
        self.assertTrue(f.ok)
        self.assertEqual(set(f.raw), {"web", "vclip", "image", "blog", "book", "cafe", "web_recent"})
        self.assertTrue(any("/v3/search/book" in u for u in http.calls))
        self.assertTrue(any("sort=recency" in u for u in http.calls))

    def test_daum_partial_failure_keeps_rest(self):
        f = fetch_daum(FakeHttp(fail={"/v3/search/book"}), fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("daum", True))
        self.assertTrue(f.ok); self.assertIn("_error", f.raw["book"]); self.assertNotIn("_error", f.raw["web"])

    def test_youtube_recent_added(self):
        http = FakeHttp(); f = fetch_youtube(http, fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("youtube", True))
        self.assertIn("recent", f.raw); self.assertTrue(any("order=date" in u for u in http.calls))

    def test_portal_site_query(self):
        http = FakeHttp(); f = fetch_portal_site(http, fake_cfg(Path(tempfile.mkdtemp())), KW, SourcePlan("nate", True))
        self.assertTrue(f.ok); self.assertTrue(any("site%3Anate.com" in u for u in http.calls))
```

- [ ] **Step 2: 실패 확인** — `python3 -m unittest tests.test_offline.SourceTests -v` → FAIL/ImportError

- [ ] **Step 3: 구현** — Interfaces 그대로. `FakeHttp`는 `daum_extra.json`에서 image · book · web_recent · nate · zum을, 유튜브 recent는 기존 youtube search 원본을 돌려준다.

- [ ] **Step 4: 전체 시험** → OK

- [ ] **Step 5: Commit** — `feat(sources): 다음 6종·최신순, 유튜브 최신순, 네이트·줌 대체 검색`

---

### Task 5: 해석 · 결과 JSON (다음 6종, 네이트 · 줌, `recent_evidence`, `volumes`)

**Files:**
- Modify: `kwstrategy/parse.py:179-199` (`parse_daum`), 새 `parse_portal_site`, 새 `recent_items`
- Modify: `kwstrategy/strategy.py:8` (`ORDER`)
- Modify: `kwstrategy/report.py` (`PARSERS`, `build_report`)
- Test: `tests/test_offline.py:196-199` (기존 순서 시험 수정), 새 시험

**Interfaces:**
- Consumes: Task 4 raw 모양.
- Produces:
  - `parse_daum`: metrics 라벨 `웹문서 수 · 동영상 수 · 이미지 수 · 블로그 글 수 · 책 수 · 카페 글 수` (실패 칸은 빠짐). samples: 6종 각 최대 5개 `{"title","url","published","kind"}` (url은 http/https만).
  - `parse_portal_site(platform: str, keyword: str, raw: dict) -> dict`: evidence(basis는 Global Constraints 문구), `ev["connection"] = "alternative"`, `ev["native_api"] = False`, samples = 호스트가 도메인이거나 `.도메인`으로 끝나는 문서만, metrics `[metric("이번에 가져온 문서", n)]`, 0개면 status `"empty"`.
  - `recent_items(source: str, raw: dict) -> list[dict]`: daum `web_recent` / youtube `recent` → `[{"title","url","published"}]`, 발행일 내림차순, 날짜 없는 것은 끝.
  - `ORDER = ("naver", "youtube", "instagram", "threads", "tiktok", "coupang", "daum", "nate", "zum")`. nate · zum의 `strategy`는 `{}`.
  - 결과 JSON 추가 칸:
    - `recent_evidence: [{"source": "daum_web", "order": "date_descending", "items": [...]}, {"source": "youtube", ...}]` (부르지 않았거나 실패면 그 항목 없음)
    - `volumes: list[dict]` — naver: `{"portal": "naver", "country": "KR", "language": "ko", "period": "최근 한 달", "pc", "mobile", "competition"}` (`"< 10"` 그대로), google: `{"portal": "google", "country": "KR", "language": "ko", "status": <plan reason or "not_implemented">}`, bing: `{"portal": "bing", "country": "US", "language": "en", "status": ...}`.
    - `rules`에 한 줄 추가: `"네이트 · 줌은 다음 인덱스로 찾은 문서예요 — 자체 검색량이 아니에요"`.

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
def test_full_report_shape_and_order(self):  # 기존 시험 수정 (순서 줄만)
    ...
    self.assertEqual([p["platform"] for p in r["platforms"]], ["naver", "youtube", "instagram", "threads", "tiktok", "coupang", "daum", "nate", "zum"])

def test_portal_site_filters_lookalike_domains(self):
    raw = {"documents": [{"url": "https://news.nate.com/a", "title": "a"}, {"url": "https://news.nate.com.evil.kr/b", "title": "b"},
                         {"url": "http://x.com/?u=nate.com", "title": "c"}, {"url": "javascript:alert(1)", "title": "d"}]}
    ev = P.parse_portal_site("nate", KW, raw)
    self.assertEqual([s["url"] for s in ev["samples"]], ["https://news.nate.com/a"])
    self.assertIn("검색량 아님", ev["basis"]); self.assertFalse(ev["native_api"])

def test_recent_evidence_sorted_missing_dates_last(self):
    raw = {"web_recent": {"documents": [{"url": "https://a.kr", "title": "a", "datetime": "2026-11-01T00:00:00+09:00"},
                                         {"url": "https://b.kr", "title": "b"},
                                         {"url": "https://c.kr", "title": "c", "datetime": "2026-11-15T00:00:00+09:00"}]}}
    self.assertEqual([i["url"] for i in P.recent_items("daum", raw)], ["https://c.kr", "https://a.kr", "https://b.kr"])

def test_volumes_never_summed(self):
    r = full_report()  # 기존 all_fetched 기반 헬퍼
    self.assertEqual([v["portal"] for v in r["volumes"]], ["naver", "google", "bing"])
    self.assertFalse(any("total" in v or "sum" in v for v in r["volumes"]))
    self.assertEqual(r["volumes"][2]["country"], "US")
```

(airpods fixture에 없는 nate · zum · web_recent는 `all_fetched()`에서 `daum_extra.json`으로 채운다.)

- [ ] **Step 2: 실패 확인** → FAIL

- [ ] **Step 3: 구현** — Interfaces 그대로.

- [ ] **Step 4: 전체 시험** → OK

- [ ] **Step 5: Commit** — `feat(report): 다음 6종 근거, 네이트·줌 항목, 최신 자료·검색량 표`

---

### Task 6: 검색 의도 규칙 분류 (`intent.py`)

**Files:**
- Create: `kwstrategy/intent.py`
- Modify: `kwstrategy/report.py` (`build_report`가 `report["intent"] = classify(...)`)
- Test: Create `tests/test_intent.py`

**Interfaces:**
- Consumes: `evs` (naver evidence의 `related`), 모든 evidence의 samples 제목, Task 5 `recent_evidence`.
- Produces: `classify(keyword: str, naver: dict | None, samples: list[dict], recent: list[dict], today: date) -> dict`
  - 반환: `{"basis", "primary": str | None, "secondary": list[str], "scores": dict[str, float], "signals": list[dict], "evidence": list[dict], "unconfirmed": list[str]}`
  - 의도 이름 (정확히): `"기능"`, `"정보"`, `"비교"`, `"구매"`, `"문제해결"`, `"최신이슈"`
  - 단서 사전 `CUES: dict[str, tuple[str, ...]]` — 설계서 5.3 목록으로 시작 (빌더가 다듬어도 됨).
  - 점수: 연관어는 `log10(pc+mobile+10)` 가중 (`"< 10"`은 5로), 제목은 건당 1. primary = 최고점(0이면 None), secondary = 최고점의 50% 이상인 나머지 (점수 내림차순).
  - 최신이슈: `recent` 안에서 `today`로부터 14일 안 발행 3건 이상 + 제목에 `출시 · 발표 · 논란 · 개장 · 공개` 중 하나 → 점수 3 + `unconfirmed`에 `"최근 글이 많다는 것이지 검색이 늘었다는 근거는 아니에요 — 원인 미확인"`.
  - `evidence`: 고른 의도의 단서를 담은 문서 최대 5개 `{"title","url","published","source","intent"}` (url 있는 것만).
  - 단서 0개 → primary None, `unconfirmed`에 `"단서 부족 — 연관어 · 문서가 적어요"`.
  - `build_report`에는 `today` 인자 추가: `build_report(..., today: date | None = None)` (없으면 `fetched_at.date()`).

- [ ] **Step 1: 실패하는 시험 쓰기** (`tests/test_intent.py`)

```python
def test_purchase_from_related_volume(self):
    naver = {"related": [{"keyword": "파크골프채 가격", "pc": 1000, "mobile": 9000}, {"keyword": "파크골프 규칙", "pc": 10, "mobile": 50}]}
    r = classify("파크골프", naver, [], [], date(2026, 11, 19))
    self.assertEqual(r["primary"], "구매"); self.assertIn("기능", r["scores"])
    self.assertTrue(r["basis"].startswith("추론"))

def test_recent_issue_needs_three_recent_and_news_word(self):
    recent = [{"title": f"파크골프장 개장 {i}", "url": f"https://a.kr/{i}", "published": "2026-11-1%d" % i} for i in range(3)]
    r = classify("파크골프", None, [], recent, date(2026, 11, 19))
    self.assertEqual(r["primary"], "최신이슈"); self.assertTrue(any("원인 미확인" in u for u in r["unconfirmed"]))

def test_intent_no_signals(self):
    r = classify("zzqx", None, [], [], date(2026, 11, 19))
    self.assertIsNone(r["primary"]); self.assertTrue(any("단서 부족" in u for u in r["unconfirmed"]))

def test_report_has_intent(self):
    from tests.test_offline import all_fetched, ALL_KEYS
    plans = make_plan(parse_only("all"), ALL_KEYS, clamp_counts({}), 0, 2)
    r = build_report(KW, plans, all_fetched(), datetime(2026, 11, 19, 12, 0), clamp_counts({}))
    self.assertIn(r["intent"]["primary"], (None, "기능", "정보", "비교", "구매", "문제해결", "최신이슈"))
    self.assertTrue(all(e["url"].startswith(("http://", "https://")) for e in r["intent"]["evidence"]))
```

- [ ] **Step 2: 실패 확인** — `python3 -m unittest tests.test_intent -v` → ImportError

- [ ] **Step 3: 구현** — Interfaces 그대로.

- [ ] **Step 4: 전체 시험** → OK

- [ ] **Step 5: Commit** — `feat(intent): 규칙 기반 검색 의도 분류 (추론 표시·근거 URL)`

---

### Task 7: AI 의도 문장 (같은 호출, 따로 검사)

**Files:**
- Modify: `kwstrategy/ai.py` (`SYSTEM`, `build_prompt`, 새 `validate_intent`, `write_copy`)
- Test: `tests/test_ai.py` 새 시험

**Interfaces:**
- Consumes: `report["intent"]`, `report["recent_evidence"]`.
- Produces:
  - 프롬프트 끝에 `[의도]` 블록: 규칙 분류 primary/secondary, 근거 문서 최대 8개 `- {날짜} {제목(mask_banned)} {url}`.
  - 답 JSON에 `"intent": {"conclusion": str(≤80자), "kind": "시연" | "질문", "steps": list[str](3~5, 각 ≤60자), "topics": list[str](정확히 3, 각 ≤40자), "evidence_urls": list[str](1~5)}`.
  - `validate_intent(d: dict, report: dict) -> tuple[dict | None, str]`: URL은 프롬프트에 넣은 근거 URL 집합에 있는 것만, 숫자는 `_allowed_numbers`, `BANNED + HYPE` 금지, 한국어(`has_english_sentence`), 길이 · 개수.
  - `write_copy`: 플랫폼 검사는 지금 그대로. 의도 칸은 따로 검사해서 통과하면 `ai["intent"]`, 실패하면 `ai["intent_status"] = "dropped"`, `ai["intent_reason"] = 문제`. 플랫폼 문장이 통과하면 의도 실패만으로 다시 묻지 않는다. 플랫폼이 실패해 다시 물을 때는 의도 문제도 피드백에 함께 넣는다.

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
def test_intent_bad_url_dropped_but_platforms_kept(self):
    r = report(); d = json.loads(good_reply(r))
    d["intent"] = {"conclusion": f"{KW}는 구매 비교로 찾는 말로 보여요", "kind": "질문", "steps": ["무엇이 달라졌나", "가격은", "누구에게 맞나"],
                   "topics": ["비교", "가격", "후기"], "evidence_urls": ["https://made-up.example/x"]}
    ai = write_copy(r, Ask(json.dumps(d, ensure_ascii=False)))
    self.assertEqual(ai["status"], "ok"); self.assertEqual(ai["intent_status"], "dropped")
    self.assertIn("made-up.example", ai["intent_reason"]); self.assertEqual(ai["attempts"], 1)

def test_intent_good_passes(self):
    r = report(); url = next(e["url"] for e in r["intent"]["evidence"] + [i for g in r["recent_evidence"] for i in g["items"]])
    d = json.loads(good_reply(r)); d["intent"] = {"conclusion": "구매 비교 의도로 보여요 (추론)", "kind": "질문",
        "steps": ["무엇이 달라졌나", "가격은 얼마인가", "누구에게 맞나"], "topics": ["비교 영상", "가격 정리", "실사용 후기"], "evidence_urls": [url]}
    ai = write_copy(r, Ask(json.dumps(d, ensure_ascii=False)))
    self.assertEqual(ai["intent"]["topics"], ["비교 영상", "가격 정리", "실사용 후기"])

def test_prompt_has_intent_block_without_naver_openapi(self):
    _, user = build_prompt(report()); self.assertIn("[의도]", user)
```

- [ ] **Step 2: 실패 확인** → FAIL

- [ ] **Step 3: 구현** — Interfaces 그대로. 근거 URL 집합은 `build_prompt`와 `validate_intent`가 같은 함수 `_intent_sources(report) -> list[dict]`로 만든다.

- [ ] **Step 4: 전체 시험** → OK

- [ ] **Step 5: Commit** — `feat(ai): 검색 의도 문장 — 근거 URL만 허용, 실패 시 의도 칸만 버림`

---

### Task 8: 서비스 · 서버 · CLI 연결 마무리

**Files:**
- Modify: `kwstrategy/service.py` (`lookup`: 저장본 읽을 때 빠진 칸 기본값), `kwstrategy/server.py:121-122` (`/health`에 새 소스), `kwstrategy/cli.py:20-32` (`--only` 도움말)
- Test: `tests/test_offline.py`, `tests/test_server.py`

**Interfaces:**
- `lookup`이 돌려주는 report는 저장본이 예전 모양이어도 `intent` · `recent_evidence` · `volumes` 키가 있다 (없으면 `None` · `[]` · `[]`).
- `/health` `keys`에 `nate`, `zum`, `google`, `bing` 포함.

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
def test_old_cache_without_intent_still_loads(self):
    # 오늘 저장본을 예전 모양(intent 등 없음)으로 직접 써 두고 run_cli → 코드 0, 출력 JSON에 "intent" 키 있음, 소스 호출 0
    ...

def test_cli_free_calls_nate_zum_and_no_secret(self):
    # run_cli([KW, "--out", path]) → platforms 에 nate · zum ok, recent_evidence 2개, FAKE_SECRET 없음
    ...
```
`tests/test_server.py`: `/health` 응답 `keys`에 `"nate"`, `"google"` 있음.

- [ ] **Step 2: 실패 확인** → FAIL

- [ ] **Step 3: 구현**

- [ ] **Step 4: 전체 시험** → OK

- [ ] **Step 5: Commit** — `feat(service): 새 칸 저장본 호환, health·CLI 도움말 갱신`

---

### Task 9: 수강생용 스킬 · 배포 ZIP

**Files:**
- Create: `skill/SKILL.md`, `skill/setup.md`
- Create: `kwstrategy/pack.py` (`build_zip(out: Path, cfg: Config) -> Path`)
- Modify: `kwstrategy/cli.py` (`pack` 명령: `python -m kwstrategy pack --out dist/kw-strategy.zip`), `README.md`, `.env.example`, `.gitignore` (`dist/`)
- Test: Create `tests/test_pack.py`

**Interfaces:**
- ZIP 안: `kw-strategy/kwstrategy/*.py`, `kw-strategy/SKILL.md`, `kw-strategy/setup.md`, `kw-strategy/.env.example`, `kw-strategy/README.md`. `.env` · `data/` · `out/` · `tests/` · `__pycache__` 없음.
- `build_zip`은 담는 모든 파일에 `assert_no_secrets(text, cfg.secrets())`를 돌리고, 걸리면 ZIP을 만들지 않는다.
- `SKILL.md` frontmatter: `name: kw-strategy`, description은 "키워드 하나로 7개 포털 검색량 · 광고 경쟁 · 검색 의도와 플랫폼별 해시태그 · 키워드 공략을 조회". 본문: 부르는 명령(`python -m kwstrategy "<키워드>" --ai --out out/<키워드>.json`, 유료는 `--only free,threads,...`), 답하는 순서(노션 7번 순서: 한줄 결론 → 포털별 상태 · 수치 · 기준 표 → 의도와 근거 URL → 최근 이슈 · 미확인점 → 시연 순서 또는 핵심 질문 → 콘텐츠 제안 3개 → 조회 시각 · 출처), 정직 규칙(Global Constraints 그대로), 키는 본인 것만 · 공개 금지.
- `setup.md`: 맥 · Windows 각각 Python 확인, 폴더 복사(`~/.claude/skills/` · `~/.codex/skills/`), `.env` 만들기(키 발급처: 네이버 검색광고 · 네이버 개발자센터 · 카카오 · 유튜브 · Gemini · Apify), 첫 시험 `파크골프 --dry-run` → 실제 조회.

- [ ] **Step 1: 실패하는 시험 쓰기** (`tests/test_pack.py`)

```python
def test_zip_contents_and_no_secrets(self):
    # build_zip(tmp/"k.zip", Config(env={})) → namelist 에 kw-strategy/SKILL.md, kw-strategy/kwstrategy/cli.py 있음,
    # ".env" 로 끝나는 이름 · "data/" · "tests/" 없음
    ...

def test_zip_refuses_when_secret_found(self):
    # cfg.secrets() 에 SKILL.md 안 문자열을 넣은 Config → RuntimeError, 파일 안 생김
    ...
```

- [ ] **Step 2: 실패 확인** → ImportError

- [ ] **Step 3: 구현**

- [ ] **Step 4: 전체 시험** → OK. 그리고 `python3 -m kwstrategy pack --out dist/kw-strategy.zip` → `unzip -l dist/kw-strategy.zip`에 위 목록만.

- [ ] **Step 5: Commit** — `feat(pack): 수강생용 스킬 ZIP (SKILL.md·setup.md, 키 검사)`

---

### Task 10: 실호출 검증 (파크골프) + 실측 시험 자료

**Files:**
- Create: `tests/fixtures/parkgolf/*.json` (`--save-raw`로 저장)
- Modify: `README.md` (검증 결과 · 새 소스 표)

- [ ] **Step 1: 실호출** — `python3 -m kwstrategy "파크골프" --ai --no-cache --save-raw tests/fixtures/parkgolf --out out/parkgolf.json`
Expected: naver · daum · youtube · nate · zum `ok`, google · bing `not_implemented`, `intent.primary` 있음, `recent_evidence` 2묶음, 오류 0.

- [ ] **Step 2: 노션 체크리스트 확인**
  - 네이버 PC · 모바일 · 경쟁 숫자 있음
  - 다음 6종 숫자 있음
  - 네이트 · 줌 samples 모두 해당 도메인
  - `python3 -m kwstrategy "   "` → 종료 코드 2, "키워드를 하나 넣어 주세요"
  - `grep -c` 로 `.env` 각 키 값이 `out/parkgolf.json` · fixtures에 0건

- [ ] **Step 2b: 저장한 fixtures로 오프라인 시험 1개 추가** — `tests/test_offline.py`에 `test_parkgolf_fixture_intent`: fixtures로 build_report → `intent.primary`가 None이 아니고 nate · zum samples 도메인 맞음.

- [ ] **Step 3: 전체 시험** → OK

- [ ] **Step 4: Commit** — `test: 파크골프 실측 자료와 검증 결과`
