"""Runs against a real SQL Server only when QUERYCRAFT_TEST_MSSQL_HOST is set.

Uses Windows authentication and creates its own tables in tempdb, then drops them.
"""

import os
import uuid

import pytest

from app.core.errors import AppError
from app.database.models import Connection
from app.services import database_service, schema_service
from app.services.validation_service import validate_sql

HOST = os.environ.get("QUERYCRAFT_TEST_MSSQL_HOST")
pytestmark = pytest.mark.skipif(not HOST, reason="QUERYCRAFT_TEST_MSSQL_HOST is not set")
OPTIONS = {"windows_auth": True, "encrypt": True, "trust_server_certificate": True}


@pytest.fixture
def server():
    conn = Connection(name="t", db_type="mssql", host=HOST, database="tempdb", username="", options=OPTIONS)
    schema = f"qc_{uuid.uuid4().hex[:8]}"
    statements = [
        f"CREATE SCHEMA {schema}",
        f"CREATE TABLE {schema}.booths (booth_id INT PRIMARY KEY, code NVARCHAR(20), CONSTRAINT uq_{schema} UNIQUE (code))",
        f"CREATE TABLE {schema}.voters (voter_id INT PRIMARY KEY, name NVARCHAR(50), dob DATE, "
        f"booth_id INT REFERENCES {schema}.booths(booth_id))",
        f"INSERT INTO {schema}.booths VALUES (1, N'A'), (2, N'B')",
        f"INSERT INTO {schema}.voters VALUES (1, N'પટેલ', '1990-01-01', 1), (2, N'Shah', NULL, 1), (3, N'Desai', NULL, 2)",
        f"CREATE VIEW {schema}.names AS SELECT name FROM {schema}.voters",
    ]
    engine = database_service.build_engine(conn)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            for statement in statements:
                db.exec_driver_sql(statement)
        yield conn, schema
    finally:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.exec_driver_sql(f"DROP VIEW IF EXISTS {schema}.names")
            db.exec_driver_sql(f"DROP TABLE IF EXISTS {schema}.voters, {schema}.booths")
            db.exec_driver_sql(f"DROP SCHEMA IF EXISTS {schema}")
        engine.dispose()


def test_import_validate_and_run(server):
    conn, schema = server
    assert database_service.test_connection(conn)["ok"]
    conn.annotations = {}
    schema_service.refresh_schema(conn)
    tables = {t["name"]: t for t in conn.schema_data["tables"] if t["schema"] == schema}
    assert tables["names"]["kind"] == "view"
    assert tables["voters"]["primary_key"] == ["voter_id"]
    assert tables["voters"]["foreign_keys"][0]["ref_table"] == "booths"
    assert tables["booths"]["unique_constraints"][0]["columns"] == ["code"]

    sql = f"SELECT name, dob FROM {schema}.voters WHERE name LIKE N'%ટે%' ORDER BY name"
    report = validate_sql(sql, schema_service.annotated_schema(conn))
    assert report["valid"], report["errors"]
    conn.options = {**OPTIONS, "allow_write_capable_login": True}
    result = database_service.execute_read_only(conn, report["normalized_sql"])
    assert result["rows"] == [["પટેલ", "1990-01-01"]]
    limited = database_service.execute_read_only(conn, f"SELECT voter_id FROM {schema}.voters", max_rows=2)
    assert limited["row_count"] == 2 and limited["truncated"]


def test_login_that_can_write_is_blocked_by_default(server):
    with pytest.raises(AppError, match="can modify data"):
        database_service.execute_read_only(server[0], "SELECT 1 AS a")
