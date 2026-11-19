# kw-strategy — 플랫폼별 키워드 · 해시태그 공략 백엔드

키워드 하나를 넣으면 플랫폼마다 쓸 해시태그와 키워드를 근거와 함께 JSON으로 돌려준다.
- 쓸 말: 해시태그 · 핵심 · 세부 · 연관 키워드 · 쓰는 법
- 근거: 숫자 · 원문 링크 · 발행일

처음이면 [docs/USAGE.md](docs/USAGE.md)(clone → 키 → 조회 → 서버)부터 본다.

쇼츠팩토리와 연동하지 않는 독립 백엔드다. 계획은 [WORK_PLAN.md](WORK_PLAN.md)에 있다.

## 실행

```bash
# 예상 비용만 보기 (호출 0)
python3 -m kwstrategy "에어팟프로3" --only all --dry-run

# 무료 소스만 부르기 (기본)
python3 -m kwstrategy "파크골프" --out out/parkgolf.json

# 유료 플랫폼은 고른 것만 부르기 · 가져올 개수 지정
python3 -m kwstrategy "에어팟프로3" --only free,threads,instagram --threads 5 --instagram 10 --out out/a.json
```

- 소스 이름: `naver` `datalab` `daum` `youtube` `nate` `zum` `google` (무료) · `threads` `instagram` `tiktok` `coupang` (유료 플랫폼) · `google_volume` `google_trend` (유료 숫자, 아래 「구글」) · `bing` (2단계, 아직 준비 중) · `free` · `all`
  - 다음: 6종(웹 · 동영상 · 이미지 · 블로그 · 책 · 카페) 문서 수와 실제 문서, 웹 최신순.
  - 유튜브: 관련도순 + 최신순. 하루 상한 `DAILY_YOUTUBE_CAP`(기본 40번).
  - 네이트 · 줌: 다음 웹 검색의 `site:nate.com` / `site:zum.com` 결과 중 그 도메인 문서만. 자체 검색 API · 검색량이 아니다.
  - 구글: 키 없는 자동완성 추천어. 아래 「구글」 칸을 본다.
- 결과 JSON에는 플랫폼별 공략 말고도 다음 칸이 있다.
  - `intent`: 검색 의도(기능 · 정보 · 비교 · 구매 · 문제해결 · 최신이슈). 규칙으로 나눈 **추론**이고 근거 URL · 날짜가 붙는다.
  - `recent_evidence`: 다음 · 유튜브 최신순 자료.
  - `volumes`: 포털별 검색량 표. 나라 · 언어가 다른 숫자는 더하지 않는다. 네이버는 늘, 구글은 `google_volume`을 골랐을 때만 실제 숫자다.
  - `--ai`를 켜면 `ai.intent`에 한줄 결론 · 시연 순서나 핵심 질문 · 콘텐츠 주제 3개가 들어간다. 근거에 없는 URL을 쓰면 의도 칸만 버린다.
- 같은 날 같은 조회는 저장본을 다시 쓴다. 이때 호출은 0번이다. 저장 위치는 `data/cache/`이고 30일 뒤 지운다.
- 하루 지출은 `data/ledger.json`에 쌓인다. 하루 상한(`DAILY_USD_CAP`, 기본 2달러)을 넘는 유료 호출은 부르지 않고 `capped`로 표시한다.
- `--ai`를 붙이면 플랫폼별 첫 줄 문장과 팁을 Gemini(`gemini-2.5-flash`)로 쓴다.
  - 해시태그와 숫자는 자료에 있는 것만 통과하고, 금지어(급등·실시간 등)와 첫 줄의 키워드 포함 여부도 검사한다.
  - 검사에서 어긋나면 고칠 점을 붙여 한 번 더 요청하고, 또 어긋나면 문장 없이 숫자만 낸다.
  - 오늘 저장본이 있으면 소스는 다시 부르지 않고 AI만 돌린다. 하루 상한은 `DAILY_AI_CAP`(기본 50번)이다.
- `--save-raw DIR`을 붙이면 원본 응답을 저장한다. 시험 자료를 만들 때 쓰고, 키 값은 들어가지 않는다.

## 구글

```bash
python3 -m kwstrategy "에어팟프로3" --only google      # .env 없이도 된다
```

- 키 없는 공개 자동완성 주소(`suggestqueries.google.com`, 한국 · 한국어)를 부른다. 조회 한 번에 5번이다.
  - 부르는 말: 키워드 그대로 · `키워드 ` (띄어쓰기) · `키워드 vs` · `키워드 ㄱ` · `키워드 ㅅ`.
- 결과는 `platforms`의 `google` 칸에 들어간다.
  - `evidence.related`: 추천어마다 `keyword` · 어느 말에서 나왔는지(`query`) · 그 말 안 순서(`rank`). 겹친 말은 한 번만 넣는다.
  - `strategy.detail_keywords`: 키워드를 품은 추천어. 부른 말마다 돌아가며 고른다.
  - `strategy.compare_with`: `키워드 vs X`에서 뽑은 비교 대상. `related_keywords`에도 들어간다.
  - 해시태그는 내지 않는다. 웹 검색에는 해시태그를 쓰지 않는다.
- **검색량이 아니다.** 순서는 구글이 보여 준 순서다. 숫자를 만들지 않는다.
- 공식 API가 아닌 공개 주소라 예고 없이 바뀌거나 막힐 수 있다. 그러면 구글 칸만 `error`가 되고 나머지 소스는 그대로 나온다.

### 구글 검색량 · 트렌드 (유료, 고를 때만)

```bash
python3 -m kwstrategy "에어팟프로3" --only free,google_volume,google_trend --out out/a.json
```

- `google_volume`: 구글 광고 키워드 플래너의 월 검색량 · 경쟁 · 클릭 단가. 광고 계정 없이 Apify 수집기 `aitorsm~keyword-volume`(`ACTOR_GOOGLE_VOLUME`)로 받는다.
  - 한국(`geo=kr`) · 한국어(`ko`) · 구글 검색만. 넣는 말: 키워드 그대로, 새 모델명이면 뿌리말도(예: `에어팟프로3` → `에어팟프로3`, `에어팟프로`).
  - 값: 말 1개당 0.01067달러 (2026-11-19 실측: 2개 0.0214달러). 실행 한 번 상한 = 예상 × 1.5.
  - `monthly_avg`는 **최근 12개월 평균**이다. 달마다 숫자는 `keywords[].monthly`에 있다.
  - 구글은 띄어쓰기만 다른 말을 한 숫자로 묶는다(`google_keyword`, 예: `에어 팟 프로 3`). 클릭 단가는 달러다.
- `google_trend`: 구글 트렌드 0~100 상대 관심도(최근 12개월 · 한국)와 함께 찾는 말(`rising` · `top`). 수집기 `kwerix~google-trends-api`(`ACTOR_GOOGLE_TREND`). 키워드 1개 0.0015달러.
  - **검색 횟수가 아니다.** 그 기간 가장 높은 때를 100으로 둔 상대값이라 검색량과 더하거나 비교하지 않는다.
- 둘 다 `volumes`의 구글 줄에 들어간다(`trend`는 그 안). `free`에는 안 들고, 한 번 0.03달러 미만이라 `all`에는 든다.
- 하루 상한 · 저장본은 다른 유료 소스와 같다. `APIFY_TOKEN`이 없으면 `no_key`.
- 다른 길: 구글 광고 API 직접 연결(`GOOGLE_ADS_DEVELOPER_TOKEN` 등)은 광고 계정이 있어야 해서 2단계로 남겨 두었다. `/health`의 `google_ads`는 키 있음/없음만 보여 준다.

### 빙

- `bing`은 2단계 자리(`not_implemented`)다. 마이크로소프트는 키워드 검색량을 미국 · 영국 · 캐나다 · 호주 · 독일 · 프랑스(영어 · 프랑스어 · 독일어)만 내준다. 한국 · 한국어 숫자는 없다.
- Apify 빙 수집기들도 같은 제한이고, 한 번에 0.25달러부터라 넣지 않았다.

## HTTP 서버

```bash
python3 -m kwstrategy serve --port 8765      # 기본 127.0.0.1 (이 컴퓨터에서만)

curl 127.0.0.1:8765/health                                   # 소스별 키 있음/없음 (값은 안 냄)
curl -X POST 127.0.0.1:8765/estimate -H 'Content-Type: application/json' -d '{"keyword":"에어팟프로3","only":["free","threads"],"counts":{"threads":5}}'
curl -X POST 127.0.0.1:8765/lookup   -H 'Content-Type: application/json' -d '{"keyword":"에어팟프로3","only":["free","instagram"],"ai":true}'
```

- `/estimate`는 예상 비용만 계산하고 소스는 부르지 않는다. `/lookup` 응답은 `{"estimate", "report"}`이고, `report`는 CLI 결과와 모양이 같다.
- 유료 플랫폼은 `only`에 넣은 것만 부른다. 기본은 무료만이다. 저장본 · 하루 상한 · AI 상한은 CLI와 같다.
- 브라우저에서 온 요청(Origin 있음), JSON이 아닌 POST, 이 컴퓨터 주소가 아닌 Host는 403으로 거절한다 (다른 사이트가 몰래 유료 조회를 부르지 못하게).
- 127.0.0.1이 아닌 주소로 열려면 `.env`에 `KW_SERVER_TOKEN`을 넣어야 한다. 그러면 요청마다 `Authorization: Bearer <토큰>`이 필요하다.

## 수강생용 스킬 ZIP

```bash
python3 -m kwstrategy pack                       # 기본 dist/kw-strategy.zip
python3 -m kwstrategy pack --out dist/kw-strategy.zip
```

- ZIP 안: `kw-strategy/kwstrategy/*.py` · `SKILL.md` · `setup.md` · `.env.example` · `README.md`.
- `.env` · `data/` · `out/` · `tests/` · `__pycache__`는 담지 않는다.
- 담는 파일마다 `.env`의 키 값이 섞였는지 검사한다. 하나라도 걸리면 ZIP을 만들지 않는다.
- 스킬 원본은 `skill/SKILL.md`(부르는 명령 · 답하는 순서 · 정직 규칙)와 `skill/setup.md`(설치)다.

설치 (수강생):
1. ZIP을 풀어 `kw-strategy` 폴더를 `~/.claude/skills/`(Claude Code) 또는 `~/.codex/skills/`(Codex)에 넣는다. Windows는 `%USERPROFILE%\.claude\skills\`.
2. 폴더 안에서 `.env.example`을 `.env`로 복사하고 본인 키를 넣는다.
3. `python3 -m kwstrategy "파크골프" --dry-run`으로 키 상태를 보고 실제 조회를 한다. 자세한 순서는 `setup.md`에 있다.

## 키

`.env.example`을 보고 `.env`를 만든다. 파일 권한은 600으로 두고 git에서 뺀다. 키 값은 출력 · 로그 · 결과 파일에 넣지 않으며, 시험으로 이를 확인한다.

## 시험

```bash
python3 -m unittest discover -s tests -v   # 네트워크 없음, 실측 응답(에어팟프로3) 사용
```

## 구조

| 파일 | 하는 일 |
|---|---|
| `kwstrategy/plan.py` | 키워드 정리 · 고른 소스 · 예상 비용 · 하루 상한 (순수) |
| `kwstrategy/sources.py` | 소스 호출, 부수효과는 여기만 (네이버 검색광고 · 데이터랩 · 카카오 · 유튜브 · 구글 자동완성 · Apify — 구글 검색량 · 트렌드 포함) |
| `kwstrategy/parse.py` | 원본 응답 → 플랫폼별 근거 (순수) |
| `kwstrategy/ai.py` | 공략 문장 AI (선택) · 지어낸 태그·숫자 검사 · 재시도 |
| `kwstrategy/strategy.py` | 근거 → 공략 · 쇼핑/숏폼 점수 (순수, AI 없음) |
| `kwstrategy/report.py` | 최종 JSON |
| `kwstrategy/store.py` | 하루 저장본 · 지출 장부 |
| `kwstrategy/service.py` | 조회 한 번 (예상 비용 · 저장본 · 소스 · AI) — CLI와 서버가 같이 씀 |
| `kwstrategy/server.py` | HTTP 서버 (`/health` `/estimate` `/lookup`) |
| `kwstrategy/cli.py` | 명령줄 (`serve`로 서버 · `pack`으로 ZIP) |
| `kwstrategy/pack.py` | 수강생용 스킬 ZIP · 담기 전 키 값 검사 |
