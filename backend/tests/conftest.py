"""테스트 공통 설정.

TEST_DATABASE_URL 의 PostgreSQL DB를 사용한다(테스트마다 테이블을 새로 만든다).
docker compose 환경에서는: docker compose run --rm backend pytest
"""
import base64
import os
import re

os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://insacard:insacard@db:5432/insacard_test"),
)
if "TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.setdefault("ENCRYPTION_KEY", base64.urlsafe_b64encode(b"0" * 32).decode())
os.environ["PUBLIC_BASE_URL"] = "https://hr.test"
# 업로드 파일은 테스트 실행마다 임시 폴더에 저장한다
import tempfile  # noqa: E402

os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="insacard-test-")

import pyotp  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.admin.models import ROLE_ADMIN, ROLE_USER, STATUS_ACTIVE, User  # noqa: E402
from app.common import mailer  # noqa: E402
from app.common.crypto import encrypt  # noqa: E402
from app.common.security import hash_password  # noqa: E402
from app.db import SessionLocal, get_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402

PASSWORD = "Passw0rd!x"


@pytest.fixture(autouse=True)
def _db():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _sysconf_cache():
    from app.ops import sysconf

    sysconf.invalidate()
    yield
    sysconf.invalidate()


@pytest.fixture(autouse=True)
def outbox():
    mailer.outbox = []
    yield mailer.outbox
    mailer.outbox = None


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


class Client(TestClient):
    """CSRF 쿠키를 받아 헤더로 자동 첨부하는 테스트 클라이언트."""

    def request(self, method, url, **kw):
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            if "insacard_csrf" not in self.cookies:
                super().request("GET", "/api/public/config")
            headers = dict(kw.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", self.cookies.get("insacard_csrf"))
            kw["headers"] = headers
        return super().request(method, url, **kw)


@pytest.fixture
def client():
    return Client(create_app(), base_url="https://testserver", client=("192.168.1.50", 50000))


@pytest.fixture
def new_client():
    def make():
        return Client(create_app(), base_url="https://testserver", client=("192.168.1.50", 50000))

    return make


def make_user(db, email, role=ROLE_USER, name=None, totp_secret=None, status=STATUS_ACTIVE, password=PASSWORD):
    u = User(
        email=email,
        name=name or email.split("@")[0],
        role=role,
        status=status,
        password_hash=hash_password(password) if password else None,
        totp_enabled=bool(totp_secret),
        totp_secret_enc=encrypt(totp_secret) if totp_secret else None,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def login(client, email, password=PASSWORD, totp_secret=None):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    if r.json()["next"] == "totp":
        r = client.post("/api/auth/login/totp", json={"code": pyotp.TOTP(totp_secret).now()})
        assert r.status_code == 200, r.text
    return r


@pytest.fixture
def admin(db):
    secret = pyotp.random_base32()
    u = make_user(db, "admin@corp.test", role=ROLE_ADMIN, name="관리자1", totp_secret=secret)
    u.totp_plain = secret
    return u


@pytest.fixture
def admin_client(client, admin):
    login(client, admin.email, totp_secret=admin.totp_plain)
    return client


# ---------------------------------------------------------------- 카드 공통

# 테스트용 가상 직원 데이터(실제 인물 아님)
PDF = b"%PDF-1.4\n% sample\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


@pytest.fixture
def depts(admin_client):
    for name in ("개발팀", "영업팀", "경영지원팀"):
        assert admin_client.post("/api/departments", json={"name": name}).status_code == 201
    return admin_client


def make_card(client, name="김가상", hired_on="2024-03-02", department="개발팀", position="사원", **extra):
    body = {"name": name, "hired_on": hired_on, "department": department, "position": position, **extra}
    r = client.post("/api/cards", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def link_token(message, kind):
    body = message.get_content()
    m = re.search(rf"https://hr\.test/{kind}/(\S+)", body)
    assert m, body
    return m.group(1)
