# trixie 기반으로 고정: 백업용 pg_dump(postgresql-client 17)가 PostgreSQL 16 서버를 덤프할 수 있다
FROM python:3.12-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY . .
# 업로드 파일은 /data/uploads(docker 볼륨)에 암호화해 저장한다. 웹 루트(nginx) 밖이다
RUN useradd --system --uid 1000 app && chown -R app /app && mkdir -p /data/uploads /backups && chown app /data/uploads /backups && chmod 700 /data/uploads /backups
USER app

EXPOSE 8000
# 시작할 때마다 DB 마이그레이션을 적용한 뒤 API 서버를 띄운다
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
