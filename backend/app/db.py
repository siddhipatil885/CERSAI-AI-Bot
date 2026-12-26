from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _resolve_public(host: str) -> str | None:
    """IPv4 address of `host` from a public resolver (plain DNS to 1.1.1.1 / 8.8.8.8, then DoH)."""
    import json
    import random
    import socket
    import struct
    import urllib.request

    qid = random.randint(0, 65535)
    query = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    query += b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    for server in ("1.1.1.1", "8.8.8.8"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(5)
                s.sendto(query, (server, 53))
                data = s.recv(2048)
            if struct.unpack(">H", data[:2])[0] != qid:
                continue
            ancount = struct.unpack(">H", data[6:8])[0]
            i = 12
            while data[i]:  # skip the question name
                i += data[i] + 1
            i += 5
            for _ in range(ancount):
                if data[i] & 0xC0 == 0xC0:
                    i += 2
                else:
                    while data[i]:
                        i += data[i] + 1
                    i += 1
                rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", data[i:i + 10])
                i += 10
                if rtype == 1 and rdlen == 4:
                    return socket.inet_ntoa(data[i:i + 4])
                i += rdlen
        except (OSError, IndexError, struct.error):
            continue
    try:
        req = urllib.request.Request(f"https://cloudflare-dns.com/dns-query?name={host}&type=A",
                                     headers={"accept": "application/dns-json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            answers = [a["data"] for a in json.load(r).get("Answer", []) if a.get("type") == 1]
        return answers[0] if answers else None
    except Exception:
        return None


def _connect_args(url: str) -> dict:
    """Some ISP resolvers (seen on Reliance Jio home routers) refuse to resolve hosted-Postgres names such
    as *.neon.tech. If the system resolver fails, look the name up on a public resolver and pass the
    address as libpq `hostaddr` (the host name is still used for TLS/SNI)."""
    import socket

    from sqlalchemy.engine import make_url

    host = make_url(url).host
    if not host or host in ("localhost", "127.0.0.1") or "hostaddr" in url:
        return {}
    try:
        socket.getaddrinfo(host, 5432)
        return {}
    except OSError:
        pass
    addr = _resolve_public(host)
    return {"hostaddr": addr} if addr else {}


engine = create_engine(get_settings().database_url, pool_pre_ping=True,
                       connect_args=_connect_args(get_settings().database_url))
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    from app import models  # noqa: F401  (registers tables)

    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns() -> None:
    """Tiny forward-only migration: add nullable columns that exist in the models but not yet in the
    database (create_all only creates missing tables)."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    ddl = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}'))


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope for the worker."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
