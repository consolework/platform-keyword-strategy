# 사용법 — clone 받아서 바로 쓰기

키워드 하나를 넣으면 플랫폼마다 쓸 해시태그와 키워드를 근거와 함께 JSON으로 받는다. 이 문서만 따라 하면 새 컴퓨터에서 10분 안에 첫 조회까지 할 수 있다.

예: `에어팟프로3` → 인스타 해시태그 `#에어팟프로3 #에어팟 #에어팟프로`, 세부 키워드 `에어팟프로3 수리 · 한쪽분실 …`, 네이버 월 검색량, 유튜브 조회수 가운데값, 원문 링크와 발행일.

---

## 1. 준비물

- **Python 3.10 이상**: `python3 --version`으로 확인한다. 설치할 패키지는 없다. 표준 라이브러리만 쓴다.
- **git**, 그리고 이 비공개 저장소를 읽을 수 있는 GitHub 계정.
- **API 키**: 2단계 표에서 필요한 것만 받는다. 키가 하나도 없어도 시험(6단계)은 돌아간다.

## 2. 받기

```bash
git clone https://github.com/consolework/platform-keyword-strategy.git
cd platform-keyword-strategy
python3 -m unittest discover -s tests -t .     # 네트워크 없이 시험 → 끝에 OK
```

시험이 OK면 설치는 끝났다.

## 3. 키 넣기

```bash
cp .env.example .env
chmod 600 .env          # 나만 읽게
```

`.env`를 열어 가진 키만 채운다. `.env`는 git에서 빠져 있어 커밋되지 않는다. 키 값은 화면, 로그, 결과 파일 어디에도 나오지 않으며, 시험이 이를 확인한다.

| 키 | 무엇에 쓰나 | 비용 | 받는 곳 |
|---|---|---|---|
| `NAVER_SEARCHAD_API_KEY` · `_SECRET_KEY` · `_CUSTOMER_ID` | 네이버 월 검색량, 연관 키워드, 클릭 단가 | 무료 | searchad.naver.com → 도구 → API 사용 관리 |
| `NAVER_OPENAPI_CLIENT_ID` · `_SECRET` | 네이버 데이터랩: 검색 추이, 쇼핑인사이트 분야 | 무료 | developers.naver.com → 애플리케이션 등록 → 데이터랩(검색어 트렌드 · 쇼핑인사이트) |
| `KAKAO_REST_API_KEY` | 다음 웹·영상·블로그·카페 문서 수와 최신 글 | 무료 | developers.kakao.com → 내 애플리케이션 → REST API 키 |
| `YOUTUBE_API_KEY` | 유튜브 영상 조회수, 태그, 제목 | 무료 (하루 할당량) | console.cloud.google.com → YouTube Data API v3 → 사용자 인증 정보 |
| `APIFY_TOKEN` | 인스타 · 스레드 · 틱톡 · 쿠팡 수집, 구글 검색량 · 트렌드 | **유료** (아래 4단계) | apify.com → Settings → API & Integrations |
| `GEMINI_API_KEY` | 플랫폼별 첫 줄 · 팁 문장 (`--ai`) | 1센트 미만 | aistudio.google.com → API 키 |

- 키가 없는 소스는 결과에 `no_key`로 표시되고 건너뛴다. 오류로 멈추지 않는다.
- **네이버 쇼핑 검색 API는 쓰지 않는다.** 네이버가 2026-07-31에 이 API를 끝냈고 대체 API도 없다. 부르면 `404 SE05`가 난다. 쇼핑 쪽 근거는 데이터랩 쇼핑인사이트와 쿠팡에서 가져온다.
- 요금 상한은 `.env`의 `APIFY_MAX_USD_PER_RUN`(수집기 한 번, 기본 0.10달러)과 `DAILY_USD_CAP`(하루, 기본 2달러)이다. 유튜브는 `DAILY_YOUTUBE_CAP`(하루 조회 수, 기본 40)으로 할당량을 지킨다.
- 네이버 검색광고 키는 `NAVER_AD_API_KEY` 같은 다른 이름으로 넣어도 읽는다.

## 4. 조회하기

```bash
# ① 무료 소스만 (기본: 네이버 · 데이터랩 · 다음 · 유튜브 · 네이트 · 줌 · 구글)
python3 -m kwstrategy "파크골프" --out out/parkgolf.json

# ② 예상 비용만 보기 — 아무것도 부르지 않는다
python3 -m kwstrategy "에어팟프로3" --only all --dry-run

# ③ 유료 플랫폼은 고른 것만, 개수까지 정해서
python3 -m kwstrategy "에어팟프로3" --only free,threads,instagram --threads 5 --instagram 10 --out out/a.json

# ④ 구글 월 검색량 · 트렌드 (유료, 약 0.023달러) — 광고 계정 없이
python3 -m kwstrategy "에어팟프로3" --only free,google_volume,google_trend --out out/a.json

# ⑤ 플랫폼별 첫 줄 · 팁 문장까지 (Gemini)
python3 -m kwstrategy "에어팟프로3" --only free,instagram --ai --out out/a.json
```

`--only`에 쓰는 이름:

| 이름 | 소스 | 한 번 비용 (기본 개수) |
|---|---|---|
| `naver` `datalab` `daum` `youtube` | 무료 소스 (키 필요) | 0원 |
| `nate` `zum` | 네이트 · 줌 글 (카카오 키로 찾음) | 0원 |
| `google` | 구글 자동완성 추천어 (키 없음, **검색량 아님**) | 0원 |
| `google_volume` | 구글 월 검색량 · 경쟁 · 클릭 단가 (키워드 플래너 값, 광고 계정 없이) | 말 1개 약 0.011달러 (새 모델명은 뿌리말까지 2개 → 약 0.021달러) |
| `google_trend` | 구글 트렌드 상대 관심도 0~100 · 함께 찾는 말 | 약 0.0016달러 |
| `bing` | 2단계 — 아직 안 부름 (한국 숫자 없음) | - |
| `threads` | 스레드 글 5개 | 약 0.04달러 |
| `instagram` | 인스타 해시태그 글 10개 | 약 0.023달러 |
| `tiktok` | 틱톡 영상 10개 | 약 0.02달러 |
| `coupang` | 쿠팡 상품 5개 | 약 0.035달러 |
| `free` / `all` | 무료 전부 / 전부 (bing 빼고, 구글 검색량 · 트렌드 포함) | `all`은 약 0.14달러 |

- 실행할 때마다 먼저 예상 비용을 화면에 보여 준다.
- **같은 날 같은 조회는 저장본을 다시 쓴다.** 이때 호출은 0번, 비용은 0원이다. 새로 받으려면 `--no-cache`를 붙인다.
- `--ai`만 다시 돌리려면 `--ai-again`을 붙인다. 이때도 소스는 다시 부르지 않는다.
- 저장본과 지출 장부는 `data/` 폴더에 쌓인다. git에서 빠져 있고, 저장본은 30일 뒤 지운다.

## 5. 결과 읽기

`--out`으로 저장한 JSON의 주요 칸은 아래와 같다.

| 칸 | 내용 |
|---|---|
| `platforms[]` | 플랫폼마다 하나: `naver` `google` `youtube` `instagram` `threads` `tiktok` `coupang` `daum` `nate` `zum` |
| `platforms[].status` | `ok` · `skipped`(고르지 않음) · `no_key` · `capped`(하루 상한) · `error` |
| `platforms[].strategy.hashtags` | 그 플랫폼에 쓸 해시태그. 개수는 인스타 5, 틱톡 5, 스레드 3, 유튜브 3 |
| `…strategy.detail_keywords` / `related_keywords` | 세부 키워드, 연관 키워드. `detail_note`가 있으면 일부는 추론으로 만든 후보다 |
| `…strategy.how_to` | 그 플랫폼 공략법 몇 줄 |
| `…strategy.product_title_words` | (쿠팡) 상품명에 자주 나오는 말 |
| `…strategy.compare_with` | (구글) `키워드 vs ○○`로 함께 찾는 비교 대상 — 비교 글 · 영상 주제 |
| `intent` | 검색 의도(기능 · 정보 · 비교 · 구매 · 문제해결 · 최신이슈). 규칙으로 나눈 **추론**이고 근거 URL · 날짜가 붙는다 |
| `volumes` | 검색량 표. 줄마다 나라 · 언어 · 기간이 달라 **더하지 않는다** (합계 칸 없음). 아래 표 |
| `platforms[].evidence` | 근거: 숫자(`metrics`), 원문 링크와 발행일(`samples`), 같이 쓰인 태그 |
| `summary` | 쇼핑 관점 · 숏폼 관점 점수와 한 줄 판단. **(추론)**으로 표시된다 |
| `ai` | (`--ai`일 때) 플랫폼별 `first_line`과 `tips`, `ai.intent`(한 줄 결론 · 콘텐츠 주제). 해시태그 · 숫자 · URL은 자료에 있는 것만 통과하고, 과장어와 영어 문장은 걸러진다 |
| `cost_usd` · `errors` · `cached` | 이번 비용, 실패한 소스, 저장본 여부 |

`volumes`의 줄:

| 줄 | 숫자 | 기간 | 언제 채워지나 |
|---|---|---|---|
| `naver` | `pc` · `mobile` 월 검색, `competition` | 최근 한 달 | `naver`를 부르면 늘 |
| `google` | `monthly_avg`(월 검색), `competition`, `cpc_usd`(달러), `keywords[]`(말마다 · 달마다 `monthly`) | 최근 12개월 평균 | `google_volume`을 골랐을 때만. 고르지 않으면 `skipped`와 안내(`note`) |
| `google.trend` | `average` · `latest` · `peak_date`(0~100 **상대값**, 검색 횟수 아님), `rising` · `top` 함께 찾는 말, `url` | 최근 12개월 | `google_trend`를 골랐을 때만 |
| `bing` | 없음 | - | 2단계(`not_implemented`). 마이크로소프트는 한국 · 한국어 검색량을 내주지 않는다 |

- 구글 숫자는 광고 키워드 플래너 값을 Apify 수집기(`aitorsm~keyword-volume`)로 받은 것이다. `basis` 칸에 그렇게 적힌다. 띄어쓰기만 다른 말은 구글이 한 숫자로 묶는다(`google_keyword`).
- 숫자가 없으면 `null`로 둔다. 만들어 넣지 않는다. 받은 숫자가 하나도 없으면 줄 상태가 `empty`다.
- 광고 계정을 직접 연결하는 길(`GOOGLE_ADS_*` · `BING_ADS_*`)은 계정이 생기면 쓰는 2단계로 남아 있다.

## 6. HTTP 서버로 쓰기

다른 프로그램이나 화면에서 부를 때 쓴다.

```bash
python3 -m kwstrategy serve --port 8765        # 이 컴퓨터(127.0.0.1)에서만 열림

curl 127.0.0.1:8765/health
curl -X POST 127.0.0.1:8765/estimate -H 'Content-Type: application/json' \
     -d '{"keyword":"에어팟프로3","only":["free","threads"],"counts":{"threads":5}}'
curl -X POST 127.0.0.1:8765/lookup -H 'Content-Type: application/json' \
     -d '{"keyword":"에어팟프로3","only":["free","instagram"],"ai":true}'
```

| 주소 | 하는 일 |
|---|---|
| `GET /health` | 살아 있는지, 소스별 키가 있는지 (값은 안 냄) |
| `POST /estimate` | 예상 비용만 계산 (호출 0) |
| `POST /lookup` | 조회. 응답은 `{"estimate", "report"}`이고, `report`는 CLI 결과와 모양이 같다 |

- 몸통에 넣는 칸: `keyword`(필수), `only`(글 또는 목록), `counts`(`{"threads":5}`), `ai`, `ai_again`, `no_cache`, `shop_category`.
- `Content-Type: application/json`이 없거나, 브라우저에서 온 요청(Origin 헤더)이면 403으로 거절한다. 다른 사이트가 몰래 유료 조회를 부르지 못하게 하려는 것이다.
- 다른 컴퓨터에서 부르게 하려면 `.env`에 `KW_SERVER_TOKEN=<긴 무작위 값>`을 넣고 `--host 0.0.0.0`으로 켠다. 이때 요청마다 `Authorization: Bearer <토큰>`이 필요하다. 토큰 없이 바깥으로 열려고 하면 서버가 켜지지 않는다.

## 7. 자주 막히는 곳

| 증상 | 원인 · 해결 |
|---|---|
| `python3: command not found` 또는 문법 오류 | Python 3.10 이상을 설치한다 |
| 플랫폼 `no_key` | `.env`에 그 키가 비어 있다. 3단계 표를 본다 |
| 유료 플랫폼 `capped` | 오늘 지출이 `DAILY_USD_CAP`에 닿았다. 내일 다시 하거나 상한을 올린다 |
| 네이버 `error` 401·403 | 검색광고 키 3개의 짝이 틀렸거나, 고객 ID가 다른 계정 것이다 |
| 데이터랩 `error` | 오픈 API 앱에 데이터랩 사용이 꺼져 있다 |
| 같은 결과만 나옴 | 오늘 저장본이다. `--no-cache`를 붙인다 |
| 서버 403 | `Content-Type: application/json`을 빠뜨렸거나 브라우저에서 불렀다 |

## 8. 파일 구조 · 고칠 때

- 구조와 설계는 [README.md](../README.md)와 [WORK_PLAN.md](../WORK_PLAN.md)에 있다.
- 원칙은 하나다. 계산은 순수 함수로 하고, 바깥 호출은 `kwstrategy/sources.py`에서만 한다.
- 고친 뒤에는 꼭 `python3 -m unittest discover -s tests -t .`를 돌린다. 시험은 실제로 받아 둔 응답(`tests/fixtures/`)으로 네트워크 없이 돈다.
- `tests/fixtures/`에는 남의 SNS 글이 들어 있다. **이 저장소를 공개로 바꾸지 않는다.**

## 수강생용 ZIP

```bash
python3 -m kwstrategy pack                 # dist/kw-strategy.zip — .env 는 담지 않고, 키 값이 섞였는지 검사한다
```

ZIP 안의 `skill/SKILL.md` · `skill/setup.md`가 받는 사람용 설명이다.
