"""Schema import. Reads catalogue metadata only, never table rows."""

from sqlalchemy import inspect, text
from sqlalchemy.engine.reflection import ObjectKind

from app.core.errors import AppError
from app.database.models import Connection, utcnow
from app.services.database_service import open_connection

SYSTEM_SCHEMAS = {"information_schema", "sys", "guest", "pg_catalog", "pg_toast"}


def _user_schemas(inspector, conn: Connection) -> list[str | None]:
    if conn.db_type == "sqlite":
        return [None]
    if conn.db_type == "mysql":
        return [conn.database]
    return [
        s for s in inspector.get_schema_names()
        if s.lower() not in SYSTEM_SCHEMAS and not s.lower().startswith(("db_", "pg_"))
    ]


def table_key(table: dict) -> str:
    return f"{table['schema']}.{table['name']}" if table.get("schema") else table["name"]


def extract_schema(conn: Connection) -> dict:
    tables = []
    with open_connection(conn) as db:
        inspector = inspect(db)
        default_schema = conn.database if conn.db_type == "mysql" else inspector.default_schema_name
        if conn.db_type == "sqlite":
            default_schema = None
        for schema in _user_schemas(inspector, conn):
            views = set(inspector.get_view_names(schema=schema))
            columns = inspector.get_multi_columns(schema=schema, kind=ObjectKind.ANY)
            pks = inspector.get_multi_pk_constraint(schema=schema)
            fks = inspector.get_multi_foreign_keys(schema=schema)
            uniques = (_mssql_unique_constraints(db, schema) if conn.db_type == "mssql"
                       else inspector.get_multi_unique_constraints(schema=schema))
            indexes = inspector.get_multi_indexes(schema=schema)
            for key in sorted(columns, key=lambda k: k[1].lower()):
                name = key[1]
                primary = (pks.get(key) or {}).get("constrained_columns") or []
                tables.append({
                    "schema": schema,
                    "name": name,
                    "kind": "view" if name in views else "table",
                    "columns": [
                        {
                            "name": c["name"],
                            "type": _type_name(c["type"]),
                            "nullable": bool(c.get("nullable", True)),
                            "primary_key": c["name"] in primary,
                        }
                        for c in columns[key]
                    ],
                    "primary_key": primary,
                    "foreign_keys": [
                        {
                            "columns": fk["constrained_columns"],
                            "ref_schema": fk.get("referred_schema") or schema,
                            "ref_table": fk["referred_table"],
                            "ref_columns": fk["referred_columns"],
                        }
                        for fk in fks.get(key) or []
                    ],
                    "unique_constraints": [
                        {"name": u.get("name"), "columns": u["column_names"]} for u in uniques.get(key) or []
                    ],
                    "indexes": [
                        {
                            "name": i.get("name"),
                            "columns": [c for c in i["column_names"] if c],
                            "unique": bool(i.get("unique")),
                        }
                        for i in indexes.get(key) or []
                    ],
                })
    return {"database": conn.database, "db_type": conn.db_type, "default_schema": default_schema,
            "tables": tables}


def _mssql_unique_constraints(db, schema: str) -> dict:
    """SQLAlchemy does not reflect these for SQL Server, so read the catalogue directly."""
    rows = db.execute(text("""
        SELECT t.name AS table_name, k.name AS constraint_name, c.name AS column_name
        FROM sys.key_constraints k
        JOIN sys.tables t ON t.object_id = k.parent_object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        JOIN sys.index_columns ic ON ic.object_id = t.object_id AND ic.index_id = k.unique_index_id
        JOIN sys.columns c ON c.object_id = t.object_id AND c.column_id = ic.column_id
        WHERE k.type = 'UQ' AND s.name = :schema
        ORDER BY t.name, k.name, ic.key_ordinal"""), {"schema": schema})
    found: dict = {}
    for table, name, column in rows:
        constraints = found.setdefault((schema, table), {})
        constraints.setdefault(name, {"name": name, "column_names": []})["column_names"].append(column)
    return {key: list(value.values()) for key, value in found.items()}


def _type_name(type_) -> str:
    try:
        return str(type_)
    except Exception:  # some dialect-specific types cannot be rendered without a dialect
        return type(type_).__name__.upper()


def refresh_schema(conn: Connection) -> None:
    """Replace the imported metadata. User descriptions and selections are kept."""
    conn.schema_data = extract_schema(conn)
    conn.schema_synced_at = conn.last_checked_at = utcnow()
    conn.status, conn.status_message = "connected", ""


def require_schema(conn: Connection) -> dict:
    if not conn.schema_data:
        raise AppError("Import the schema for this database first.", 409, "schema_missing")
    return conn.schema_data


def annotated_schema(conn: Connection) -> dict:
    """Full schema with user descriptions and selection flags merged in."""
    data = require_schema(conn)
    notes = conn.annotations or {}
    tables = []
    for table in data["tables"]:
        note = notes.get(table_key(table), {})
        column_notes = note.get("columns", {})
        tables.append({
            **table,
            "key": table_key(table),
            "description": note.get("description", ""),
            "selected": not note.get("excluded", False),
            "columns": [
                {
                    **column,
                    "description": column_notes.get(column["name"], {}).get("description", ""),
                    "selected": not column_notes.get(column["name"], {}).get("excluded", False),
                }
                for column in table["columns"]
            ],
        })
    return {**data, "tables": tables, "synced_at": conn.schema_synced_at}


def annotate(conn: Connection, changes: list[dict]) -> None:
    schema = {table_key(t): {c["name"] for c in t["columns"]} for t in require_schema(conn)["tables"]}
    notes = {k: {**v, "columns": dict(v.get("columns", {}))} for k, v in (conn.annotations or {}).items()}
    for change in changes:
        key, column = change["table"], change.get("column")
        if key not in schema or (column and column not in schema[key]):
            raise AppError(f"Unknown table or column: {key}{'.' + column if column else ''}", 422)
        entry = notes.setdefault(key, {"columns": {}})
        if column:
            entry["columns"][column] = target = dict(entry["columns"].get(column, {}))
        else:
            target = entry
        if change.get("description") is not None:
            target["description"] = change["description"].strip()
        if change.get("selected") is not None:
            target["excluded"] = not change["selected"]
    conn.annotations = notes


def import_schema(conn: Connection, payload: dict) -> None:
    """Load a schema exported from this app. Structure is rebuilt field by field."""
    if payload.get("db_type") != conn.db_type:
        raise AppError(f"This file describes a {payload.get('db_type')} database, not {conn.db_type}.", 422)
    try:
        tables, notes = [], {}
        for t in payload["tables"]:
            table = {
                "schema": t.get("schema"), "name": str(t["name"]),
                "kind": "view" if t.get("kind") == "view" else "table",
                "columns": [
                    {"name": str(c["name"]), "type": str(c.get("type", "")),
                     "nullable": bool(c.get("nullable", True)), "primary_key": bool(c.get("primary_key"))}
                    for c in t["columns"]
                ],
                "primary_key": list(t.get("primary_key", [])),
                "foreign_keys": [
                    {"columns": list(f["columns"]), "ref_schema": f.get("ref_schema"),
                     "ref_table": str(f["ref_table"]), "ref_columns": list(f["ref_columns"])}
                    for f in t.get("foreign_keys", [])
                ],
                "unique_constraints": [
                    {"name": u.get("name"), "columns": list(u["columns"])} for u in t.get("unique_constraints", [])
                ],
                "indexes": [
                    {"name": i.get("name"), "columns": list(i["columns"]), "unique": bool(i.get("unique"))}
                    for i in t.get("indexes", [])
                ],
            }
            tables.append(table)
            notes[table_key(table)] = {
                "description": str(t.get("description", "")), "excluded": not t.get("selected", True),
                "columns": {
                    str(c["name"]): {"description": str(c.get("description", "")),
                                     "excluded": not c.get("selected", True)}
                    for c in t["columns"]
                },
            }
    except (KeyError, TypeError, AttributeError) as exc:
        raise AppError("This is not a valid QueryCraft schema file.", 422) from exc
    if not tables:
        raise AppError("The schema file contains no tables.", 422)
    conn.schema_data = {"database": conn.database, "db_type": conn.db_type,
                        "default_schema": payload.get("default_schema"), "tables": tables}
    conn.annotations = notes
    conn.schema_synced_at = utcnow()
