FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY . .
# 업로드 파일은 /data/uploads(docker 볼륨)에 암호화해 저장한다. 웹 루트(nginx) 밖이다
RUN useradd --system --uid 1000 app && chown -R app /app && mkdir -p /data/uploads && chown app /data/uploads && chmod 700 /data/uploads
USER app

EXPOSE 8000
# 시작할 때마다 DB 마이그레이션을 적용한 뒤 API 서버를 띄운다
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
