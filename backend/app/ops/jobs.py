"""예약 작업(spec 9장): 매일 새벽 암호화 백업·감사 로그 정리, 매월 1일 파기 대상 알림.

docker compose의 scheduler 서비스가 `python -m app.cli scheduler`로 돌린다.
백업 파일 형식: 첫 줄 "INSACARD-BACKUP-1", 이후 4MB 단위 Fernet 암호문이 한 줄씩.
복호화하면 tar.gz(db.dump: pg_dump 사용자 지정 형식, uploads/: 업로드 파일 원본 그대로(이미 암호화됨)).
암호화 키는 .env의 ENCRYPTION_KEY와 같다. 키를 잃으면 백업도 복원할 수 없다.
"""
import logging
import os
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.common import timeutil
from app.common.crypto import _fernet
from app.config import get_settings
from app.db import SessionLocal
from app.ops import audit, sysconf

log = logging.getLogger("insacard.jobs")

MAGIC = b"INSACARD-BACKUP-1\n"
CHUNK = 4 * 1024 * 1024
SUFFIX = ".backup.enc"


def _pg_env() -> dict:
    url = make_url(get_settings().database_url)
    env = dict(os.environ)
    env.update(
        PGHOST=url.host or "localhost", PGPORT=str(url.port or 5432), PGUSER=url.username or "", PGDATABASE=url.database or ""
    )
    if url.password:
        env["PGPASSWORD"] = url.password
    return env


def _encrypt_file(src: Path, dst: Path) -> None:
    f = _fernet()
    with open(src, "rb") as i, open(dst, "wb") as o:
        o.write(MAGIC)
        while chunk := i.read(CHUNK):
            o.write(f.encrypt(chunk) + b"\n")


def decrypt_file(src: Path, dst: Path) -> None:
    f = _fernet()
    with open(src, "rb") as i, open(dst, "wb") as o:
        if i.readline() != MAGIC:
            raise ValueError("인사카드 백업 파일이 아닙니다.")
        for line in i:
            line = line.strip()
            if line:
                o.write(f.decrypt(line))


def run_backup(now: datetime | None = None) -> Path:
    """DB와 업로드 파일을 묶어 암호화해 저장하고, 보관 기간이 지난 백업을 지운다."""
    s = get_settings()
    now = now or datetime.now(timeutil.KST)
    out_dir = Path(s.backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    name = f"insacard-{now:%Y%m%d-%H%M%S}{SUFFIX}"
    with tempfile.TemporaryDirectory(dir=out_dir, prefix=".work-") as work:
        work_p = Path(work)
        dump = work_p / "db.dump"
        subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", str(dump)], env=_pg_env(), check=True, capture_output=True)
        tar_path = work_p / "backup.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tar:
            tar.add(dump, arcname="db.dump")
            uploads = Path(s.upload_dir)
            if uploads.is_dir():
                tar.add(uploads, arcname="uploads")
        tmp_out = out_dir / (name + ".part")
        _encrypt_file(tar_path, tmp_out)
        os.chmod(tmp_out, 0o600)
        tmp_out.rename(out_dir / name)
    prune_backups(out_dir, s.backup_keep_days)
    return out_dir / name


def prune_backups(out_dir: Path, keep: int) -> list[Path]:
    files = sorted(out_dir.glob(f"insacard-*{SUFFIX}"), reverse=True)
    removed = files[keep:]
    for p in removed:
        p.unlink(missing_ok=True)
    return removed


def restore_extract(backup: Path, out_dir: Path) -> None:
    """백업 파일을 풀어 out_dir/db.dump, out_dir/uploads/ 로 꺼낸다(DB 적용은 install.txt 참고)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tar_path = out_dir / "backup.tar.gz"
    decrypt_file(backup, tar_path)
    with tarfile.open(tar_path, "r:gz") as tar:
        tar.extractall(out_dir, filter="data")
    tar_path.unlink()


def daily(now: datetime | None = None) -> None:
    """매일 1회: 백업과 감사 로그 정리."""
    now = now or datetime.now(timeutil.KST)
    with SessionLocal() as db:
        try:
            path = run_backup(now)
            audit.record(audit.CAT_SYSTEM, "backup", f"백업 완료 ({path.name})")
        except Exception as e:
            log.exception("백업 실패")
            detail = e.stderr.decode(errors="replace")[:120] if isinstance(e, subprocess.CalledProcessError) and e.stderr else type(e).__name__
            audit.record(audit.CAT_SYSTEM, "backup_failed", f"백업 실패: {detail}")
        try:
            n = audit.purge(db, sysconf.current().audit_retention_years)
            if n:
                log.info("보관 기간이 지난 감사 로그 %d건 삭제", n)
        except Exception:
            log.exception("감사 로그 정리 실패")
            db.rollback()
        sysconf.set_job_state(db, "daily", now.date().isoformat())


def monthly(now: datetime | None = None) -> None:
    """매월 1일: 파기 대상 알림 메일(건수와 링크만)."""
    from app.ops.router import send_disposal_notice

    now = now or datetime.now(timeutil.KST)
    with SessionLocal() as db:
        n = send_disposal_notice(db)
        if n:
            audit.record(audit.CAT_SYSTEM, "disposal_notice", f"파기 대상 알림 메일 발송({n}건)")
        sysconf.set_job_state(db, "monthly", f"{now:%Y-%m}")


def tick(now: datetime | None = None) -> None:
    """1분마다 불려 할 일이 있으면 한다. 마지막 실행 날짜를 DB에 남겨 재시작해도 두 번 돌지 않는다."""
    now = now or datetime.now(timeutil.KST)
    with SessionLocal() as db:
        last_daily = sysconf.get_job_state(db, "daily")
        last_monthly = sysconf.get_job_state(db, "monthly")
    if now.hour >= get_settings().backup_hour and last_daily != now.date().isoformat():
        daily(now)
    if now.day == 1 and last_monthly != f"{now:%Y-%m}":
        monthly(now)


def run_forever() -> None:  # pragma: no cover - 무한 루프
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.info("예약 작업 시작: 매일 %02d시 백업, 매월 1일 파기 대상 알림", get_settings().backup_hour)
    while True:
        try:
            tick()
        except Exception:
            log.exception("예약 작업 오류")
        time.sleep(60)
