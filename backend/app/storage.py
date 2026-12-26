"""File storage.

Files are written under STORAGE_DIR. Paths in the DB are relative to it. With STORAGE_BACKEND=db every
registered file is also copied into the stored_files table, so a hosted API can serve files written by a
bot agent on another machine (the tester's PC). Reads prefer the local file and fall back to the DB."""

import hashlib
import mimetypes
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

from app.config import get_settings


def root() -> Path:
    r = get_settings().storage_dir.resolve()
    r.mkdir(parents=True, exist_ok=True)
    return r


def job_dir(job_id: str, sub: str = "") -> Path:
    d = root() / "jobs" / job_id / sub
    d.mkdir(parents=True, exist_ok=True)
    return d


def relative(path: Path) -> str:
    """Register a file that was just written and return its storage key (path relative to STORAGE_DIR)."""
    rel = path.resolve().relative_to(root()).as_posix()
    if get_settings().storage_backend == "db" and path.is_file():
        _put_db(rel, path.read_bytes())
    return rel


def _put_db(rel: str, data: bytes) -> None:
    from sqlalchemy.dialects.postgresql import insert

    from app.db import session_scope
    from app.models import StoredFile

    ctype = mimetypes.guess_type(rel)[0]
    stmt = insert(StoredFile).values(path=rel, data=data, content_type=ctype)
    stmt = stmt.on_conflict_do_update(index_elements=[StoredFile.path],
                                      set_={"data": data, "content_type": ctype})
    with session_scope() as db:
        db.execute(stmt)


def _local(rel: str) -> Path | None:
    p = (root() / rel).resolve()
    if root() not in p.parents:
        raise HTTPException(404, "file not found")
    return p if p.is_file() else None


def resolve(rel: str) -> Path:
    p = _local(rel)
    if p is None:
        raise HTTPException(404, "file not found")
    return p


def response(rel: str, media_type: str | None = None, filename: str | None = None) -> Response:
    """HTTP response for a stored file (local disk first, then the DB copy)."""
    p = _local(rel)
    if p is not None:
        return FileResponse(p, media_type=media_type, filename=filename, headers={"Cache-Control": "no-store"})
    from app.db import session_scope
    from app.models import StoredFile

    with session_scope() as db:
        f = db.get(StoredFile, rel)
        if f is None:
            raise HTTPException(404, "file not found")
        data, ctype = f.data, f.content_type
    headers = {"Cache-Control": "no-store"}
    if filename:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return Response(data, media_type=media_type or ctype or "application/octet-stream", headers=headers)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()
