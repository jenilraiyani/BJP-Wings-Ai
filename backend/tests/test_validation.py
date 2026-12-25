import pytest

from app.services.validation_service import canonical, validate_sql


def make_schema(db_type="mssql", default="dbo", excluded=()):
    def table(name, columns, schema=default):
        return {"schema": schema, "name": name, "kind": "table",
                "columns": [{"name": c, "type": "TEXT", "selected": f"{name}.{c}" not in excluded} for c in columns]}

    return {"db_type": db_type, "database": "VoterDB", "default_schema": default, "tables": [
        table("tbl_voters", ["voter_id", "name", "father_name", "surname", "age", "booth_id", "dob"]),
        table("tbl_booths", ["booth_id", "booth_name", "parent_id"]),
        table("audit", ["id"], "log" if default else default),
    ]}


BRIEF_EXAMPLE = """
SELECT v.* FROM tbl_voters v
INNER JOIN (
    SELECT father_name FROM tbl_voters
    WHERE father_name IS NOT NULL AND LTRIM(RTRIM(father_name)) <> ''
    GROUP BY father_name HAVING COUNT(DISTINCT surname) > 1
) matched ON v.father_name = matched.father_name;
"""


@pytest.mark.parametrize("sql", [
    BRIEF_EXAMPLE,
    "SELECT TOP 10 name FROM dbo.tbl_voters WITH (NOLOCK) ORDER BY age DESC",
    "SELECT NAME FROM [TBL_VOTERS] WHERE [Surname] LIKE N'%પટેલ%'",
    "WITH c AS (SELECT booth_id, COUNT(*) AS n FROM tbl_voters GROUP BY booth_id) SELECT booth_id FROM c WHERE n > 5",
    "WITH c(b, n) AS (SELECT booth_id, COUNT(*) FROM tbl_voters GROUP BY booth_id) SELECT b FROM c WHERE n > 5",
    "SELECT name, ROW_NUMBER() OVER (PARTITION BY booth_id ORDER BY age) AS rn FROM tbl_voters",
    "SELECT surname, COUNT(*) AS total FROM tbl_voters GROUP BY surname ORDER BY total DESC",
    "SELECT name FROM tbl_voters v WHERE EXISTS (SELECT 1 FROM tbl_booths b WHERE b.booth_id = v.booth_id)",
    "SELECT name FROM tbl_voters v WHERE booth_id IN (SELECT booth_id FROM tbl_booths WHERE parent_id = age)",
    "SELECT name FROM tbl_voters UNION ALL SELECT booth_name FROM tbl_booths",
    "SELECT DATEDIFF(year, dob, GETDATE()) AS years, DATEPART(month, dob) AS m FROM tbl_voters",
    "SELECT b.booth_name, x.name FROM tbl_booths b CROSS APPLY "
    "(SELECT TOP 1 name FROM tbl_voters v WHERE v.booth_id = b.booth_id) x",
    "WITH t AS (SELECT booth_id, parent_id FROM tbl_booths WHERE parent_id IS NULL UNION ALL "
    "SELECT b.booth_id, b.parent_id FROM tbl_booths b JOIN t ON b.parent_id = t.booth_id) SELECT booth_id FROM t",
    "SELECT x.name FROM (SELECT * FROM tbl_voters) x",
    "SELECT id FROM log.audit",
])
def test_accepts_read_queries(sql):
    report = validate_sql(sql, make_schema())
    assert report["valid"], report["errors"]


@pytest.mark.parametrize("sql", [
    "INSERT INTO tbl_voters (name) VALUES ('x')",
    "UPDATE tbl_voters SET name = 'x'",
    "DELETE FROM tbl_voters",
    "DROP TABLE tbl_voters",
    "ALTER TABLE tbl_voters ADD x INT",
    "TRUNCATE TABLE tbl_voters",
    "MERGE tbl_voters AS t USING tbl_booths AS s ON t.booth_id = s.booth_id WHEN MATCHED THEN DELETE;",
    "SELECT * INTO backup_voters FROM tbl_voters",
    "SELECT name FROM tbl_voters; DROP TABLE tbl_voters",
    "EXEC xp_cmdshell 'dir'",
    "EXEC sp_who",
    "WITH c AS (SELECT 1 AS a) DELETE FROM tbl_voters",
    "SELECT * FROM OPENROWSET('SQLNCLI', 'Server=x;', 'SELECT 1')",
    "WAITFOR DELAY '00:00:10'",
    "USE master",
    "GRANT SELECT ON tbl_voters TO public",
    "not sql at all",
    "",
])
def test_rejects_unsafe_sql(sql):
    assert not validate_sql(sql, make_schema())["valid"]


@pytest.mark.parametrize("db_type,default,sql", [
    ("postgresql", "public", "WITH d AS (DELETE FROM tbl_voters RETURNING *) SELECT * FROM d"),
    ("postgresql", "public", "SELECT pg_sleep(100)"),
    ("postgresql", "public", "SELECT pg_read_file('/etc/passwd')"),
    ("postgresql", "public", "SELECT * FROM dblink('host=x', 'SELECT 1') AS t(a int)"),
    ("postgresql", "public", "SELECT name FROM tbl_voters FOR UPDATE"),
    ("postgresql", "public", "COPY tbl_voters TO '/tmp/x'"),
    ("postgresql", "public", "SELECT nextval('s')"),
    ("mysql", "voterdb", "SELECT LOAD_FILE('/etc/passwd')"),
    ("mysql", "voterdb", "SELECT SLEEP(100)"),
    ("mysql", "voterdb", "SELECT name FROM tbl_voters INTO OUTFILE '/tmp/x'"),
    ("sqlite", None, "SELECT load_extension('x')"),
    ("sqlite", None, "PRAGMA writable_schema = 1"),
    ("sqlite", None, "ATTACH DATABASE 'x.db' AS x"),
])
def test_rejects_dialect_specific_attacks(db_type, default, sql):
    assert not validate_sql(sql, make_schema(db_type, default))["valid"]


def test_mysql_executable_comment_is_removed_from_what_runs():
    report = validate_sql("SELECT name /*!50000 , SLEEP(9) */ FROM tbl_voters", make_schema("mysql", "voterdb"))
    assert not report["valid"] or "SLEEP" not in report["normalized_sql"].upper()


def test_reports_unknown_names():
    report = validate_sql("SELECT v.name, v.email FROM tbl_voters v JOIN members m ON m.id = v.voter_id", make_schema())
    assert report["unknown_tables"] == ["members"]
    assert report["unknown_columns"] == ["v.email"]


def test_unknown_column_through_cte_and_missing_alias():
    schema = make_schema()
    assert validate_sql("WITH c AS (SELECT name FROM tbl_voters) SELECT age FROM c", schema)["unknown_columns"] == ["age"]
    assert validate_sql("SELECT z.name FROM tbl_voters v", schema)["unknown_columns"] == ["z.name"]


def test_other_databases_and_schemas_are_refused():
    assert not validate_sql("SELECT name FROM OtherDb.dbo.tbl_voters", make_schema())["valid"]
    assert "log.audit" in validate_sql("SELECT id FROM audit", make_schema())["errors"][0]


def test_excluded_columns_cannot_be_read_even_with_star():
    schema = make_schema(excluded=("tbl_voters.dob",))
    assert not validate_sql("SELECT dob FROM tbl_voters", schema)["valid"]
    assert not validate_sql("SELECT * FROM tbl_voters", schema)["valid"]
    assert not validate_sql("SELECT x.name FROM (SELECT * FROM tbl_voters) x", schema)["valid"]
    assert validate_sql("SELECT COUNT(*) AS n FROM tbl_voters", schema)["valid"]


def test_canonical_ignores_formatting_but_not_values():
    assert canonical("select NAME from [t] where x='A'", "mssql") == canonical("SELECT name\nFROM t WHERE x = 'A'", "mssql")
    assert canonical("SELECT name FROM t WHERE x='A'", "mssql") != canonical("SELECT name FROM t WHERE x='a'", "mssql")


@pytest.mark.parametrize("sql", [
    "SELECT v.dob FROM (WITH tbl_voters AS (SELECT 1 AS a) SELECT a FROM tbl_voters) x CROSS JOIN tbl_voters v",
    "WITH tbl_voters AS (SELECT name FROM dbo.tbl_voters) SELECT dob FROM tbl_voters",
    "SELECT name FROM tbl_voters ORDER BY (SELECT MAX(dob) FROM tbl_voters)",
    "SELECT CASE WHEN EXISTS (SELECT 1 FROM secrets) THEN 1 ELSE 0 END AS a",
])
def test_cte_names_and_nesting_cannot_hide_real_tables(sql):
    assert not validate_sql(sql, make_schema(excluded=("tbl_voters.dob",)))["valid"]
