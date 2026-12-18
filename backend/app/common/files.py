"""업로드 파일 저장소(spec 8장).

- 내용은 Fernet으로 암호화해 UPLOAD_DIR(웹 루트 밖)에 저장한다.
- 저장 파일명은 무작위 토큰이다. 원래 이름은 DB에만 둔다.
- 서버는 파일 내용을 읽거나 변환하지 않는다. 형식 확인은 확장자와 파일 앞부분 서명만 본다.
"""
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.common.crypto import _fernet
from app.config import get_settings

# 확장자 → (내려줄 때 Content-Type, 허용 서명 목록)
_ZIP = (b"PK\x03\x04",)
_OLE = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)  # HWP 5.x(복합 문서)
ALLOWED: dict[str, tuple[str, tuple[bytes, ...]]] = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", _ZIP),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _ZIP),
    ".hwp": ("application/x-hwp", _OLE),
    ".hwpx": ("application/hwp+zip", _ZIP),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
}
PREVIEWABLE = {"application/pdf", "image/jpeg", "image/png"}
ALLOWED_LABEL = "PDF, DOCX, XLSX, HWP·HWPX, JPG·PNG"


@dataclass
class StoredFile:
    original_name: str
    stored_name: str
    content_type: str
    size: int


def _dir() -> Path:
    d = Path(get_settings().upload_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _clean_name(name: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/")).strip()
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')
    return name[:200] or "file"


async def save_upload(upload: UploadFile) -> StoredFile:
    """형식·크기를 확인하고 암호화해 저장한다. 맞지 않으면 400."""
    s = get_settings()
    name = _clean_name(upload.filename or "")
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"올릴 수 있는 형식은 {ALLOWED_LABEL}입니다.")
    limit = s.max_upload_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"파일 1개당 최대 {s.max_upload_mb}MB까지 올릴 수 있습니다.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "빈 파일은 올릴 수 없습니다.")
    content_type, sigs = ALLOWED[ext]
    if not any(data.startswith(sig) for sig in sigs):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "파일 내용이 확장자와 맞지 않습니다.")
    stored = secrets.token_hex(24)
    path = _dir() / stored
    with open(path, "wb") as f:
        f.write(_fernet().encrypt(data))
    os.chmod(path, 0o600)
    return StoredFile(original_name=name, stored_name=stored, content_type=content_type, size=len(data))


def read_file(stored_name: str) -> bytes:
    with open(_dir() / stored_name, "rb") as f:
        return _fernet().decrypt(f.read())


def remove_file(stored_name: str) -> None:
    try:
        (_dir() / stored_name).unlink()
    except FileNotFoundError:
        pass
