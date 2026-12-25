"""SQL safety and schema validation. Independent of whichever model wrote the SQL."""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import Scope, traverse_scope

DIALECTS = {"mssql": "tsql", "mysql": "mysql", "postgresql": "postgres", "sqlite": "sqlite"}

_FORBIDDEN_NAMES = (
    "Insert", "Update", "Delete", "Drop", "Alter", "TruncateTable", "Create", "Merge", "Command", "Into",
    "Set", "Use", "Copy", "LoadData", "Grant", "Revoke", "Transaction", "Commit", "Rollback", "Pragma",
    "Attach", "Detach", "Kill", "Analyze", "Lock", "Execute", "Declare",
)
FORBIDDEN_NODES = tuple(getattr(exp, name) for name in _FORBIDDEN_NAMES if hasattr(exp, name))

# Functions that read files, reach other servers, stall the server or change state.
FORBIDDEN_FUNCTIONS = {
    "openrowset", "opendatasource", "openquery", "openxml", "load_file", "load_extension", "readfile",
    "writefile", "edit", "sleep", "benchmark", "get_lock", "release_lock", "nextval", "setval", "set_config",
    "lo_import", "lo_export", "lo_unlink", "query_to_xml", "table_to_xml", "database_to_xml",
    "schema_to_xml", "cursor_to_xml", "txid_current",
}
FORBIDDEN_PREFIXES = ("xp_", "sp_", "dblink", "pg_", "fts3_tokenizer")

PSEUDO_COLUMNS = {"sqlite": {"rowid", "oid", "_rowid_"}, "postgresql": {"ctid"}}


class _Catalog:
    """Case-insensitive view of the tables and columns the user has selected."""

    def __init__(self, schema: dict):
        self.default = (schema.get("default_schema") or "").lower()
        self.database = schema["database"].lower()
        self.db_type = schema["db_type"]
        self.tables: dict[tuple[str, str], dict] = {}
        for table in schema["tables"]:
            self.tables[((table.get("schema") or "").lower(), table["name"].lower())] = table

    def find(self, node: exp.Table) -> tuple[dict | None, str]:
        name, schema, catalog = node.name.lower(), node.db.lower(), node.catalog.lower()
        if catalog and catalog != self.database:
            return None, f"'{node.catalog}' is a different database"
        if self.db_type == "sqlite" and schema == "main":
            schema = ""
        table = self.tables.get((schema or self.default, name))
        if table is None:
            elsewhere = [t for (_, n), t in self.tables.items() if n == name]
            if elsewhere and not schema:
                return None, f"use the full name {elsewhere[0]['schema']}.{elsewhere[0]['name']}"
            return None, "it is not in the imported schema"
        if not table.get("selected", True):
            return None, "it is excluded in Schema Explorer"
        return table, ""


def _is_self_reference(node: exp.Table) -> bool:
    """True for a recursive CTE reading itself. Only counts inside that CTE's own body."""
    if node.db:
        return False
    cte = node.find_ancestor(exp.CTE)
    while cte:
        if cte.alias.lower() == node.name.lower():
            return True
        cte = cte.find_ancestor(exp.CTE)
    return False


def _columns_of(table: dict) -> set[str]:
    return {c["name"].lower() for c in table["columns"] if c.get("selected", True)}


def _output_columns(scope: Scope, catalog: _Catalog) -> set[str] | None:
    """Names a CTE or subquery exposes. None means they cannot be determined."""
    # Explicit alias list: WITH t(a, b) AS (...) or (...) AS t(a, b)
    holder = scope.expression.parent
    if isinstance(holder, (exp.CTE, exp.Subquery)) and holder.alias_column_names:
        return {n.lower() for n in holder.alias_column_names}
    query = scope.expression
    while isinstance(query, (exp.SetOperation, exp.Subquery)):
        query = query.this
    if not isinstance(query, exp.Select):
        return None
    inner = scope
    while inner.set_operation_scopes:
        inner = inner.set_operation_scopes[0]
    names: set[str] = set()
    for item in query.selects:
        if item.is_star:
            wanted = item.table.lower() if isinstance(item, exp.Column) else None
            for alias, source in inner.sources.items():
                if wanted and alias.lower() != wanted:
                    continue
                columns = _source_columns(source, catalog)
                if columns is None:
                    return None
                names |= columns
        elif item.alias_or_name:
            names.add(item.alias_or_name.lower())
    return names


def _source_columns(source, catalog: _Catalog) -> set[str] | None:
    if isinstance(source, exp.Table):
        if not isinstance(source.this, exp.Identifier):
            return None  # table-valued function
        if _is_self_reference(source):
            return None
        table, _ = catalog.find(source)
        return _columns_of(table) if table else None
    if isinstance(source, Scope):
        return _output_columns(source, catalog)
    return None


def _check_scope(scope: Scope, catalog: _Catalog, report: dict) -> None:
    sources = {alias.lower(): source for alias, source in scope.sources.items()}
    # Table nodes that sqlglot resolved to a CTE rather than to a real table.
    report["cte_refs"].update(id(t) for t in scope.tables if not t.db and isinstance(
        scope.sources.get(t.alias_or_name), Scope))
    for source in sources.values():
        if isinstance(source, exp.Table) and isinstance(source.this, exp.Identifier):
            report["seen"].add(id(source))
            if _is_self_reference(source):
                continue
            table, reason = catalog.find(source)
            shown = ".".join(p for p in (source.db, source.name) if p)
            if table is None:
                report["unknown_tables"].setdefault(shown, reason)
            else:
                full = f"{table['schema']}.{table['name']}" if table.get("schema") else table["name"]
                report["tables"].add(full)

    select = scope.expression
    aliases = {s.alias.lower() for s in getattr(select, "selects", []) if s.alias}

    if isinstance(select, exp.Select):
        for item in select.selects:
            if not item.is_star:
                continue
            wanted = item.table.lower() if isinstance(item, exp.Column) else None
            for alias, source in sources.items():
                if isinstance(source, exp.Table) and wanted in (None, alias):
                    table, _ = catalog.find(source)
                    hidden = [c["name"] for c in (table or {}).get("columns", []) if not c.get("selected", True)]
                    if hidden:
                        report["errors"].append(
                            f"SELECT * would return excluded columns from {source.name}: {', '.join(hidden)}. "
                            "List the columns explicitly.")
                    elif table:
                        report["columns"].add(f"{table['name']}.*")

    # find_all stays inside this scope; nested queries are checked in their own scope, where
    # names resolve outwards through the parents.
    for column in scope.find_all(exp.Column):
        report["seen"].add(id(column))
        if isinstance(column.this, exp.Star):
            continue
        name, qualifier = column.name.lower(), column.table.lower()
        if name in PSEUDO_COLUMNS.get(catalog.db_type, ()):
            continue
        found, uncertain, owner = False, False, None
        level: Scope | None = scope
        while level and not found:
            local = {a.lower(): s for a, s in level.sources.items()}
            if qualifier and qualifier not in local:
                level = level.parent
                continue
            for source in ([local[qualifier]] if qualifier else local.values()):
                columns = _source_columns(source, catalog)
                if columns is None:
                    uncertain = True
                elif name in columns:
                    found, owner = True, source
                    break
            if qualifier:
                break
            level = level.parent
        if found:
            if isinstance(owner, exp.Table):
                report["columns"].add(f"{catalog.find(owner)[0]['name']}.{column.name}")
        elif not (uncertain or (not qualifier and name in aliases)):
            report["unknown_columns"].add(f"{column.table}.{column.name}" if qualifier else column.name)


def _check_leftovers(tree: exp.Expression, catalog: _Catalog, report: dict) -> None:
    """Safety net: anything the scope walk did not visit must still be a known name."""
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier) or _is_self_reference(table):
            continue
        if id(table) in report["seen"] or id(table) in report["cte_refs"]:
            continue
        found, reason = catalog.find(table)
        if found is None:
            report["unknown_tables"].setdefault(".".join(p for p in (table.db, table.name) if p), reason)
    known = set().union(*(_columns_of(t) for t in catalog.tables.values() if t.get("selected", True)))
    known |= {a.alias.lower() for a in tree.find_all(exp.Alias)}
    for column in tree.find_all(exp.Column):
        if id(column) not in report["seen"] and not isinstance(column.this, exp.Star) \
                and column.name.lower() not in known:
            report["unknown_columns"].add(column.name)


def validate_sql(sql: str, schema: dict) -> dict:
    """Return a full report. `normalized_sql` is the only text that may be executed."""
    db_type = schema["db_type"]
    dialect = DIALECTS[db_type]
    report: dict = {"tables": set(), "columns": set(), "unknown_tables": {}, "unknown_columns": set(),
                    "errors": [], "seen": set(), "cte_refs": set()}
    checks = {"syntax": False, "single_statement": False, "read_only": False, "schema": False}
    normalized = None

    def finish() -> dict:
        errors = list(dict.fromkeys(report["errors"]))
        return {
            "valid": all(checks.values()) and not errors,
            "checks": checks,
            "errors": errors,
            "unknown_tables": sorted(report["unknown_tables"]),
            "unknown_columns": sorted(report["unknown_columns"]),
            "tables": sorted(report["tables"]),
            "columns": sorted(report["columns"]),
            "dialect": dialect,
            "normalized_sql": normalized,
        }

    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except (SqlglotError, RecursionError) as exc:
        detail = exc.errors[0] if getattr(exc, "errors", None) else {}
        where = f" (line {detail['line']}, column {detail['col']})" if detail.get("line") else ""
        reason = detail.get("description") or "it could not be parsed"
        if "<class" in reason:  # sqlglot internals mean nothing to the reader
            reason = "something is missing or misplaced"
        report["errors"].append(f"Syntax error for {dialect}: {reason}{where}")
        return finish()
    if not statements:
        report["errors"].append("There is no SQL to validate.")
        return finish()
    checks["syntax"] = True

    if len(statements) > 1:
        report["errors"].append("Only one SQL statement is allowed.")
        return finish()
    checks["single_statement"] = True

    tree = statements[0]
    problems = []
    if not isinstance(tree, exp.Query):
        problems.append(f"Only SELECT queries are allowed, not {tree.key.upper()}.")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            problems.append(f"{node.key.upper()} is not allowed in a read-only query.")
        elif isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in FORBIDDEN_FUNCTIONS or name.startswith(FORBIDDEN_PREFIXES):
                problems.append(f"Function {name} is not allowed.")
    if problems:
        report["errors"].extend(problems)
        return finish()
    checks["read_only"] = True

    # Re-rendering drops comments, including MySQL /*! executable */ comments, so what was
    # checked is exactly what runs.
    normalized = tree.sql(dialect=dialect, pretty=True, comments=False)

    try:
        catalog = _Catalog(schema)
        for scope in traverse_scope(tree):
            _check_scope(scope, catalog, report)
        _check_leftovers(tree, catalog, report)
    except (SqlglotError, RecursionError) as exc:
        report["errors"].append(f"The query structure could not be checked: {exc}")
        return finish()
    for name, reason in report["unknown_tables"].items():
        report["errors"].append(f"Table '{name}' cannot be used: {reason}.")
    for name in sorted(report["unknown_columns"]):
        report["errors"].append(f"Column '{name}' is not available in the tables used.")
    checks["schema"] = not (report["unknown_tables"] or report["unknown_columns"])
    return finish()


def canonical(sql: str, db_type: str) -> str | None:
    """Formatting-insensitive form for exact-match comparison."""
    try:
        tree = sqlglot.parse_one(sql, read=DIALECTS[db_type])
        for identifier in tree.find_all(exp.Identifier):
            identifier.set("this", identifier.this.lower())
            identifier.set("quoted", False)
        return tree.sql(dialect=DIALECTS[db_type], comments=False, normalize_functions="upper")
    except (SqlglotError, RecursionError):
        return None
