# 인사카드 v0.1

100명 이하 회사의 지원자·재직자·퇴사자 이력을 한 사람당 한 장의 카드로 관리하는 사내 웹 애플리케이션.

- 기획: [docs/spec.md](docs/spec.md) · 작업 규칙: [docs/proccess.md](docs/proccess.md) · 요청 기록: [requests/](requests/)
- 설치: [install.txt](install.txt)

## 구조

| 경로 | 내용 |
| --- | --- |
| `backend/` | FastAPI + SQLAlchemy + Alembic. `app/admin`(사용자·세션), `app/auth`(로그인·2단계 인증·초대·재설정), `app/card`(인사카드·폴더·상태 전환·타임라인·평가), `app/common`(암호화·메일·보안) |
| `frontend/` | React + TypeScript(Vite). 빌드 결과를 Nginx(HTTPS, /api 프록시)로 제공 |
| `docker-compose.yml` | db(PostgreSQL 16), backend, web(Nginx), 선택: certbot, mailpit |

## 진행 상황

- [x] 1단계 기반과 계정 (SEA-6)
- [x] 2단계 인사카드 기본 (SEA-8)
- [ ] 3단계 AI 추출
- [ ] 4단계 권한, 보관, 감사

## 개발

```bash
cp .env.example .env   # 값 채우기
docker compose --profile mailtest up -d --build
docker compose exec backend python -m app.cli create_admin --email you@example.com --name 이름
docker compose run --rm backend pytest
```
