# 인사카드 v0.2

100명 이하 회사에서 채용이 끝난 **내부 직원**의 인사 정보, 연도별 평가, 연봉·보너스, 상담 기록을 한 사람당 한 장의 카드로 관리하는 사내 웹 애플리케이션. 사내망·VPN 전용으로 운영합니다.

- 기획: [docs/spec.md](docs/spec.md) · 작업 규칙: [docs/proccess.md](docs/proccess.md) · 요청 기록: [requests/](requests/)
- 설치: [install.txt](install.txt)

## 구조

| 경로 | 내용 |
| --- | --- |
| `backend/` | FastAPI + SQLAlchemy + Alembic. `app/admin`(관리자 계정), `app/auth`(로그인·2단계 인증·초대·재설정), `app/card`(직원 카드·부서·평가·연봉·보너스·상담·히스토리·파일), `app/ops`(감사 로그·허용 IP·시스템 설정·백업·파기 알림), `app/common`(암호화·메일·파일 저장) |
| `frontend/` | React + TypeScript(Vite). 빌드 결과를 Nginx(HTTPS, /api 프록시)로 제공 |
| `docker-compose.yml` | db(PostgreSQL 16), backend, scheduler(매일 백업·매월 파기 알림), web(Nginx), 선택: certbot, mailpit |

## 진행 상황(v0.2, spec 10장)

- [x] A. 정리: 채용·AI 기능 제거, 내부 직원 카드 (SEA-9)
- [x] B. 연도별 평가 (SEA-10)
- [x] C. 연봉·보너스·권장 인상률 (SEA-11)
- [x] D. 상담·통합 히스토리·연도별 요약 (SEA-12)
- [x] E. 운영 보안: 감사 로그, 최근 접속 기록, 워터마크, 허용 IP, 암호화 백업, 파기 대상 알림 (SEA-13)

## 개발

```bash
cp .env.example .env   # 값 채우기
mkdir -p backups
docker compose --profile mailtest up -d --build
docker compose exec backend python -m app.cli create_admin --email you@example.com --name 이름
docker compose run --rm backend pytest
```
