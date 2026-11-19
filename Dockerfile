# 플랫폼별 키워드 공략 백엔드 — Fly 앱 sf5-kwstrategy (쇼츠팩토리 v5 「플랫폼별 공략」 탭이 사설망으로 부른다)
# 표준 라이브러리만 쓴다 (설치할 패키지 없음). 키는 이미지에 넣지 않는다 — Fly 비밀값(환경변수)으로만.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 KW_DATA_DIR=/tmp/kwstrategy-data
WORKDIR /app
COPY kwstrategy ./kwstrategy
RUN useradd --system --no-create-home kw && mkdir -p /tmp/kwstrategy-data && chown kw /tmp/kwstrategy-data
USER kw
EXPOSE 8765
# "::" = Fly 사설망(6PN)에서 sf5-kwstrategy.internal:8765 로 닿게. KW_SERVER_TOKEN 이 없으면 서버가 켜지지 않는다.
CMD ["python", "-m", "kwstrategy", "serve", "--host", "::", "--port", "8765"]
