"""Encryption at rest for sensitive search inputs (PAN, date of birth, CKYC number)."""

import json

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

SENSITIVE_FIELDS = {"borrowerPan", "borrowerDOB", "ckycNumber"}


def _fernet() -> Fernet | None:
    key = get_settings().encryption_key
    return Fernet(key.encode()) if key else None


def mask(value: str) -> str:
    value = str(value)
    if len(value) <= 4:
        return "*" * len(value)
    return "*" * (len(value) - 4) + value[-4:]


def split_sensitive(params: dict) -> tuple[dict, str | None]:
    """Return (params with sensitive values masked, encrypted blob of the real values)."""
    sensitive = {k: v for k, v in params.items() if k in SENSITIVE_FIELDS and v}
    if not sensitive:
        return params, None
    f = _fernet()
    if f is None:
        raise RuntimeError("ENCRYPTION_KEY must be set to search with PAN / DOB / CKYC")
    masked = {**params, **{k: mask(v) for k, v in sensitive.items()}}
    return masked, f.encrypt(json.dumps(sensitive).encode()).decode()


def merge_sensitive(params: dict, blob: str | None) -> dict:
    """Inverse of split_sensitive, used only by the worker when filling the portal form."""
    if not blob:
        return dict(params)
    f = _fernet()
    if f is None:
        raise RuntimeError("ENCRYPTION_KEY is required to decrypt search inputs")
    try:
        return {**params, **json.loads(f.decrypt(blob.encode()))}
    except InvalidToken as e:
        raise RuntimeError("Could not decrypt search inputs; was ENCRYPTION_KEY changed?") from e
