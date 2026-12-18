"""환경 변수 기반 설정. 값은 .env(docker compose)에서 주입된다."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "인사카드"
    app_version: str = "0.2"

    database_url: str = "postgresql+psycopg://insacard:insacard@db:5432/insacard"
    # Fernet 키(URL-safe base64, 32바이트). OTP 비밀값 등 민감 필드 암호화에 사용
    encryption_key: str
    # 외부에서 접속하는 주소. 초대·재설정 메일의 링크에 쓰인다. 예: https://hr.example.com
    public_base_url: str = "https://localhost"

    # 업로드 파일 저장 위치(웹 루트 밖, 암호화 저장). docker compose에서는 uploads 볼륨
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 20
    max_onboarding_files: int = 15  # 카드당 입사 서류 최대 개수(spec 3장 기본값)

    # 보관 정책(spec 2·8장). 설정 화면에서 바꾸면 그 값이 우선한다(app.ops.sysconf)
    retention_years_after_leave: int = 3
    audit_retention_years: int = 3

    # 접속 허용 IP(spec 8장). 기본 켜짐. 쉼표로 구분한 IP 또는 대역(CIDR). 설정 화면에서 바꿀 수 있다
    ip_allowlist_enabled: bool = True
    allowed_ips: str = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,127.0.0.1/32,::1/128"

    # 백업(spec 8장): 매일 새벽 DB와 업로드 파일을 암호화해 저장하고 7일치 보관
    backup_dir: str = "/backups"
    backup_keep_days: int = 7
    backup_hour: int = 3  # 한국 시간 기준 실행 시각

    # 메일(SMTP). 설정 화면에서 바꾸면 그 값이 우선한다(app.ops.sysconf)
    smtp_host: str = "localhost"
    smtp_port: int = 25
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "insacard@localhost"
    smtp_starttls: bool = False
    smtp_ssl: bool = False

    # 보안 정책(spec 7·8장)
    session_idle_minutes: int = 30
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    invite_valid_hours: int = 72
    reset_valid_hours: int = 24
    cookie_secure: bool = True

    login_warning: str = (
        "본 사이트의 모든 정보는 개인정보와 임금 정보를 포함한 회사 비밀 정보입니다. "
        "권한이 없는 사람의 접속을 금지합니다. "
        "화면 내용을 촬영·복사·외부 공유하지 마십시오."
    )
    footer_notice: str = "인사 정보 보안에 유의하십시오. 화면 촬영·외부 공유 금지."


@lru_cache
def get_settings() -> Settings:
    return Settings()
