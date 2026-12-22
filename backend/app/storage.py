"""Local file storage. Paths in the DB are relative to STORAGE_DIR so the directory can be moved
or mounted as a volume (or swapped for object storage) without rewriting rows."""

import hashlib
from pathlib import Path

from fastapi import HTTPException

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
    return path.resolve().relative_to(root()).as_posix()


def resolve(rel: str) -> Path:
    p = (root() / rel).resolve()
    if root() not in p.parents or not p.is_file():
        raise HTTPException(404, "file not found")
    return p


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()
