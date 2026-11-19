# kw-strategy 설치

순서대로 한다. 10분쯤 걸린다.

## 1. Python 확인 (3.10 이상)

맥 (터미널):
```bash
python3 --version
```

Windows (PowerShell):
```powershell
py --version
```

- 3.10보다 낮거나 없으면 python.org에서 받아 설치한다.
- Windows 설치 화면에서 "Add python.exe to PATH"를 켠다.
- 따로 설치할 패키지는 없다.

## 2. 폴더 복사

ZIP을 풀면 `kw-strategy` 폴더가 나온다. 이 폴더를 통째로 옮긴다.

맥:
```bash
mkdir -p ~/.claude/skills
cp -R kw-strategy ~/.claude/skills/
# Codex를 쓰면
mkdir -p ~/.codex/skills
cp -R kw-strategy ~/.codex/skills/
```

Windows (PowerShell):
```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\skills"
Copy-Item -Recurse kw-strategy "$HOME\.claude\skills\"
# Codex를 쓰면
New-Item -ItemType Directory -Force "$HOME\.codex\skills"
Copy-Item -Recurse kw-strategy "$HOME\.codex\skills\"
```

## 3. `.env` 만들기

폴더 안의 `.env.example`을 `.env`로 복사한다. 그리고 `=` 뒤에 본인 키를 넣는다.

맥:
```bash
cd ~/.claude/skills/kw-strategy
cp .env.example .env
chmod 600 .env
```

Windows:
```powershell
cd "$HOME\.claude\skills\kw-strategy"
Copy-Item .env.example .env
notepad .env
```

키 발급처 (없는 키는 비워 둔다. 그 소스만 빠진다):

| 키 이름 | 어디서 | 쓰는 곳 |
|---|---|---|
| `NAVER_SEARCHAD_API_KEY` · `NAVER_SEARCHAD_SECRET_KEY` · `NAVER_SEARCHAD_CUSTOMER_ID` | 네이버 검색광고 searchad.naver.com → 도구 → API 사용 관리 | 네이버 검색량 · 광고 경쟁 · 연관어 |
| `NAVER_OPENAPI_CLIENT_ID` · `NAVER_OPENAPI_CLIENT_SECRET` | 네이버 개발자센터 developers.naver.com → 애플리케이션 등록 | 데이터랩 추이 |
| `KAKAO_REST_API_KEY` | 카카오 developers.kakao.com → 내 애플리케이션 → REST API 키 | 다음 6종 · 네이트 · 줌 |
| `YOUTUBE_API_KEY` | 구글 console.cloud.google.com → YouTube Data API v3 사용 → API 키 | 유튜브 |
| `GEMINI_API_KEY` | 구글 AI Studio aistudio.google.com → API 키 | `--ai` 문장 (선택) |
| `APIFY_TOKEN` | apify.com → Settings → API & Integrations | 스레드 · 인스타 · 틱톡 · 쿠팡 (유료, 선택) |

- 예전 이름 `NAVER_AD_API_KEY` · `NAVER_AD_SECRET_KEY` · `NAVER_AD_CUSTOMER_ID`도 받는다.
- 하루 상한: `DAILY_USD_CAP`(유료 달러, 기본 2) · `DAILY_AI_CAP`(AI 횟수, 기본 50) · `DAILY_YOUTUBE_CAP`(유튜브 조회 수, 기본 40).
- 키는 본인 것만 쓴다. `.env`는 남에게 보내거나 올리지 않는다.

## 4. 첫 시험

폴더 안에서 부른다. 맥은 `python3`, Windows는 `py`.

```bash
# 1) 예상 비용만 (호출 0)
python3 -m kwstrategy "파크골프" --dry-run

# 2) 실제 조회 (무료 소스). 결과 폴더 out 을 먼저 만든다
mkdir out
python3 -m kwstrategy "파크골프" --ai --out out/파크골프.json
```

- 1)에서 소스마다 키 있음 · 없음이 보인다. 키가 있는데 없음으로 나오면 `.env` 이름을 다시 본다.
- 2)가 끝나면 `out/파크골프.json`이 생긴다. Claude Code나 Codex에서 "파크골프 왜 검색해?"라고 물으면 이 스킬이 같은 명령을 부른다.
