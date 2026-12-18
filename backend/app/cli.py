"""관리 명령.

    python -m app.cli create_admin --email a@b.com --name 홍길동
    python -m app.cli backup                      # 지금 바로 암호화 백업
    python -m app.cli restore_backup 파일 --out 폴더  # 백업 파일 복호화·풀기
    python -m app.cli disposal_notice             # 파기 대상 알림 메일 바로 보내기
    python -m app.cli scheduler                   # 예약 작업(매일 백업, 매월 1일 알림)

비밀번호는 화면에서 두 번 입력받는다(자동화 시 환경 변수 ADMIN_PASSWORD 사용 가능).
"""
import argparse
import getpass
import os
import sys

from sqlalchemy import select

from app.admin.models import ROLE_ADMIN, STATUS_ACTIVE, User
from app.admin.service import active_admins, normalize_email
from app.common.security import hash_password, password_policy_error
from app.db import SessionLocal


def create_admin(email: str, name: str, password: str | None, force: bool) -> int:
    email = normalize_email(email)
    with SessionLocal() as db:
        if active_admins(db) and not force:
            print("이미 관리자가 있습니다. 추가 관리자는 화면(설정 > 사용자)에서 초대하세요. 그래도 만들려면 --force", file=sys.stderr)
            return 1
        if db.scalar(select(User).where(User.email == email)) is not None:
            print(f"이미 등록된 이메일입니다: {email}", file=sys.stderr)
            return 1
        if password is None:
            password = getpass.getpass("비밀번호: ")
            if getpass.getpass("비밀번호 확인: ") != password:
                print("비밀번호가 일치하지 않습니다.", file=sys.stderr)
                return 1
        err = password_policy_error(password)
        if err:
            print(err, file=sys.stderr)
            return 1
        db.add(User(email=email, name=name, role=ROLE_ADMIN, status=STATUS_ACTIVE, password_hash=hash_password(password)))
        db.commit()
    print(f"관리자 계정을 만들었습니다: {email}")
    print("첫 로그인 때 OTP 앱(Google Authenticator 등) 등록 화면이 나옵니다.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create_admin", help="최초 관리자 생성")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--force", action="store_true", help="관리자가 이미 있어도 생성")
    sub.add_parser("backup", help="지금 바로 암호화 백업")
    r = sub.add_parser("restore_backup", help="백업 파일을 복호화해 폴더에 푼다")
    r.add_argument("file")
    r.add_argument("--out", required=True)
    sub.add_parser("disposal_notice", help="파기 대상 알림 메일 보내기")
    sub.add_parser("scheduler", help="예약 작업 실행(계속 동작)")
    args = parser.parse_args(argv)
    if args.cmd == "create_admin":
        return create_admin(args.email, args.name, os.environ.get("ADMIN_PASSWORD"), args.force)
    from app.ops import jobs

    if args.cmd == "backup":
        print(f"백업 완료: {jobs.run_backup()}")
        return 0
    if args.cmd == "restore_backup":
        from pathlib import Path

        jobs.restore_extract(Path(args.file), Path(args.out))
        print(f"풀었습니다: {args.out}/db.dump, {args.out}/uploads/ (DB 복원 방법은 install.txt 참고)")
        return 0
    if args.cmd == "disposal_notice":
        from app.ops.router import send_disposal_notice

        with SessionLocal() as db:
            print(f"파기 대상 {send_disposal_notice(db)}건")
        return 0
    if args.cmd == "scheduler":
        jobs.run_forever()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
