"""Connections to the user's databases: URLs, health checks and guarded read-only execution."""

import base64
import datetime as dt
import decimal
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decrypt, redact
from app.database.models import Connection, utcnow

DEFAULT_PORTS = {"mysql": 3306, "postgresql": 5432}


def _mssql_driver() -> str:
    import pyodbc

    drivers = [d for d in pyodbc.drivers() if d.startswith("ODBC Driver") and "SQL Server" in d]
    if not drivers:
        raise AppError("No SQL Server ODBC driver found. Install 'ODBC Driver 18 for SQL Server'.")
    return max(drivers, key=lambda name: int("".join(c for c in name if c.isdigit()) or 0))


def build_engine(conn: Connection) -> Engine:
    settings = get_settings()
    options = conn.options or {}
    password = decrypt(conn.password_enc) or None
    timeout = settings.connect_timeout_seconds

    if conn.db_type == "sqlite":
        path = Path(conn.database)
        if not path.is_file():
            raise AppError(f"SQLite file not found: {conn.database}")
        uri = path.resolve().as_uri() + "?mode=ro"

        def connect():
            import sqlite3

            return sqlite3.connect(uri, uri=True, timeout=timeout, check_same_thread=False)

        return create_engine("sqlite://", creator=connect, poolclass=NullPool)

    if conn.db_type == "mssql":
        query = {
            "driver": options.get("driver") or _mssql_driver(),
            "Encrypt": "yes" if options.get("encrypt", True) else "no",
            "TrustServerCertificate": "yes" if options.get("trust_server_certificate") else "no",
            "ApplicationIntent": "ReadOnly",
        }
        windows_auth = bool(options.get("windows_auth"))
        if windows_auth:
            query["Trusted_Connection"] = "yes"
        url = URL.create(
            "mssql+pyodbc",
            None if windows_auth else conn.username,
            None if windows_auth else password,
            # Without a port the driver finds named instances and can use shared memory, which matters
            # because TCP is off by default on local SQL Server installs.
            conn.host, conn.port, conn.database, query,
        )
        return create_engine(url, poolclass=NullPool, connect_args={"timeout": timeout})

    port = conn.port or DEFAULT_PORTS[conn.db_type]
    if conn.db_type == "mysql":
        args: dict = {"connect_timeout": timeout, "read_timeout": settings.query_timeout_seconds + 5}
        if options.get("ssl"):
            args["ssl"] = {"ca": options["ssl_ca"]} if options.get("ssl_ca") else {"check_hostname": False}
        url = URL.create("mysql+pymysql", conn.username, password, conn.host, port, conn.database,
                         {"charset": "utf8mb4"})
        return create_engine(url, poolclass=NullPool, connect_args=args)

    url = URL.create("postgresql+psycopg", conn.username, password, conn.host, port, conn.database)
    return create_engine(url, poolclass=NullPool, connect_args={
        "connect_timeout": timeout,
        "sslmode": options.get("sslmode") or "prefer",
        "options": "-c default_transaction_read_only=on",
    })


def describe_error(exc: Exception, conn: Connection) -> str:
    original = getattr(exc, "orig", None) or exc
    args = getattr(original, "args", ())
    message = str(args[1]) if len(args) > 1 else str(original)
    return redact(message, decrypt(conn.password_enc)).strip()[:600]


@contextmanager
def open_connection(conn: Connection):
    engine = build_engine(conn)
    try:
        with engine.connect() as db:
            yield db
    except SQLAlchemyError as exc:
        raise AppError(describe_error(exc, conn), 502, "database_error") from exc
    finally:
        engine.dispose()


def _can_write(db, db_type: str) -> bool | None:
    """True when the SQL Server login holds database-wide write permission. None if not applicable."""
    if db_type != "mssql":
        return None
    checks = " + ".join(
        f"ISNULL(HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', '{p}'), 0)"
        for p in ("INSERT", "UPDATE", "DELETE", "ALTER", "EXECUTE")
    )
    return bool(db.execute(text(f"SELECT {checks}")).scalar())


def test_connection(conn: Connection) -> dict:
    """Open a real connection and run a trivial statement. Updates the status fields on conn."""
    started = time.perf_counter()
    conn.last_checked_at = utcnow()
    try:
        with open_connection(conn) as db:
            if conn.db_type == "sqlite":
                # SELECT 1 succeeds on any file; reading the catalogue proves it is a database.
                db.execute(text("SELECT count(*) FROM sqlite_master"))
            else:
                db.execute(text("SELECT 1"))
            version = ".".join(str(p) for p in (db.dialect.server_version_info or ()))
            writable = _can_write(db, conn.db_type)
    except AppError as exc:
        conn.status, conn.status_message = "failed", exc.message
        return {"ok": False, "message": exc.message}
    latency = round((time.perf_counter() - started) * 1000)
    message = f"Connected in {latency} ms" + (f" (server {version})" if version else "")
    warning = None
    if writable:
        warning = ("This SQL Server login can modify data. Use a login that only has db_datareader. "
                   "Execution is blocked until you do, or until you allow it in the connection options.")
    conn.status, conn.status_message = "connected", message
    return {"ok": True, "message": message, "latency_ms": latency, "warning": warning}


def _json_value(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (dt.timedelta, uuid.UUID)):
        return str(value)
    if isinstance(value, (bytes, memoryview)):
        raw = bytes(value)
        return "base64:" + base64.b64encode(raw[:60]).decode() + ("…" if len(raw) > 60 else "")
    return str(value)


def _apply_limits(db, conn: Connection, seconds: int, max_rows: int) -> None:
    """Session-level read-only mode, timeout and row cap, set before the query runs."""
    raw = db.connection.driver_connection
    if conn.db_type == "sqlite":
        deadline = time.monotonic() + seconds
        raw.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        db.exec_driver_sql("PRAGMA query_only=ON")
    elif conn.db_type == "postgresql":
        db.exec_driver_sql("SET TRANSACTION READ ONLY")
        db.exec_driver_sql(f"SET LOCAL statement_timeout = {seconds * 1000}")
    elif conn.db_type == "mysql":
        try:
            db.exec_driver_sql(f"SET SESSION max_execution_time = {seconds * 1000}")
        except SQLAlchemyError:  # MariaDB uses a different name, in seconds
            db.exec_driver_sql(f"SET SESSION max_statement_time = {seconds}")
        db.exec_driver_sql(f"SET SESSION sql_select_limit = {max_rows + 1}")
        db.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
        db.rollback()  # the read-only mode applies from the next transaction
    elif conn.db_type == "mssql":
        if _can_write(db, "mssql") and not (conn.options or {}).get("allow_write_capable_login"):
            raise AppError(
                "Execution blocked: this SQL Server login can modify data. Connect with a login that only "
                "has db_datareader, or explicitly allow this login in the connection options.",
                403, "not_read_only",
            )
        raw.timeout = seconds
        db.exec_driver_sql(f"SET ROWCOUNT {max_rows + 1}")


def execute_read_only(conn: Connection, sql: str, max_rows: int | None = None) -> dict:
    """Run one already validated SELECT. Callers must validate first."""
    settings = get_settings()
    limit = min(max_rows or settings.query_max_rows, settings.query_max_rows)
    with open_connection(conn) as db:
        _apply_limits(db, conn, settings.query_timeout_seconds, limit)
        started = time.perf_counter()
        # no_parameters stops the driver from treating % in LIKE patterns as placeholders.
        result = db.execution_options(stream_results=True, no_parameters=True).exec_driver_sql(sql)
        columns = list(result.keys())
        rows = result.fetchmany(limit + 1)
        elapsed = round((time.perf_counter() - started) * 1000)
        result.close()
        db.rollback()
    return {
        "columns": columns,
        "rows": [[_json_value(v) for v in row] for row in rows[:limit]],
        "row_count": min(len(rows), limit),
        "truncated": len(rows) > limit,
        "elapsed_ms": elapsed,
    }
