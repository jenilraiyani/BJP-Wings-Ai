"""Compares models on the same question set using the same pipeline as Query Studio."""

import threading
from collections import Counter

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.database.models import Connection, DatasetExample, EvaluationRun, ModelConfig, utcnow
from app.database.session import SessionLocal
from app.services.database_service import execute_read_only
from app.services.nl2sql_service import generate_sql
from app.services.schema_service import annotated_schema
from app.services.validation_service import canonical, validate_sql

_slot = threading.Lock()
_cancel: dict[int, threading.Event] = {}


def mark_interrupted(session: Session) -> None:
    session.execute(update(EvaluationRun).where(EvaluationRun.status.in_(["queued", "running"])).values(
        status="interrupted", error="The server stopped before the evaluation finished.", finished_at=utcnow()))
    session.commit()


def start(session: Session, run: EvaluationRun, model_ids: list[int], content: dict, limit: int) -> None:
    query = select(DatasetExample.id).where(DatasetExample.dataset_id == run.dataset_id, DatasetExample.issue == "")
    if run.split != "all":
        query = query.where(DatasetExample.split == run.split)
    example_ids = list(session.scalars(query.order_by(DatasetExample.id).limit(limit)))
    if not example_ids:
        raise AppError("There are no usable examples in this split.", 409)
    run.total = len(example_ids) * len(model_ids)
    session.add(run)
    session.commit()
    _cancel[run.id] = threading.Event()
    threading.Thread(target=_run, args=(run.id, model_ids, example_ids, content), daemon=True).start()


def cancel(run_id: int) -> bool:
    event = _cancel.get(run_id)
    if event:
        event.set()
    return bool(event)


def _same_rows(left: dict, right: dict, ordered: bool) -> bool:
    """Compare values by position. Column names may differ; row order counts only with ORDER BY."""
    a, b = ([tuple(map(str, r)) for r in x["rows"]] for x in (left, right))
    return a == b if ordered else Counter(a) == Counter(b)


def _execution_match(conn: Connection, predicted: str, expected: str) -> tuple[bool | None, str]:
    """None when the expected query itself cannot be compared."""
    try:
        gold = execute_read_only(conn, expected)
    except AppError as exc:
        return None, f"Expected SQL failed: {exc.message}"
    if gold["truncated"]:
        return None, "Expected result is over the row limit, so it was not compared."
    try:
        actual = execute_read_only(conn, predicted)
    except AppError as exc:
        return False, exc.message
    same = not actual["truncated"] and _same_rows(actual, gold, "ORDER BY" in expected.upper())
    return same, "" if same else "Results differ"


def _rate(values: list) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def _run(run_id: int, model_ids: list[int], example_ids: list[int], content: dict) -> None:
    with _slot, SessionLocal() as session:
        run = session.get(EvaluationRun, run_id)
        if run is None:
            return
        stop = _cancel[run_id]
        try:
            run.status = "running"
            session.commit()
            conn = session.get(Connection, run.connection_id)
            schema = annotated_schema(conn)
            examples = [session.get(DatasetExample, i) for i in example_ids]
            for model_id in model_ids:
                model = session.get(ModelConfig, model_id)
                rows = []
                for example in examples:
                    if stop.is_set():
                        break
                    rows.append(_score(conn, schema, model, content, example, run.with_execution))
                    run.done += 1
                    run.results = [*run.results, rows[-1]]
                    session.commit()
                if rows:
                    run.summary = [*run.summary, _summarize(model, rows)]
                    session.commit()
            run.status = "cancelled" if stop.is_set() else "completed"
        except Exception as exc:  # the thread must always record why it ended
            session.rollback()
            run.status, run.error = "failed", f"{type(exc).__name__}: {str(exc)[:500]}"
        run.finished_at = utcnow()
        session.commit()
        _cancel.pop(run_id, None)


def _score(conn, schema, model, content, example, with_execution: bool) -> dict:
    answer = generate_sql(conn, model, content, example.question, exclude_question=True)
    report = answer["validation"]
    form = canonical(answer["sql"], conn.db_type) if answer["sql"] else None
    matched, note = None, answer["error"] or answer["clarification"]
    if with_execution:
        if report and report["valid"]:
            gold = validate_sql(example.sql, schema)
            if gold["valid"]:
                matched, note = _execution_match(conn, report["normalized_sql"], gold["normalized_sql"])
            else:
                note = "Expected SQL does not pass validation for this database."
        else:
            matched = False
    # Names can only be checked in SQL that parses; otherwise the rate is unknown, not zero.
    parsed = bool(report and report["checks"]["syntax"])
    return {
        "model_id": model.id, "model": model.name, "question": example.question, "expected": example.sql,
        "generated": answer["sql"], "status": answer["status"],
        "exact": form is not None and form == canonical(example.sql, conn.db_type),
        "execution": matched,
        "syntax": parsed,
        "schema": bool(report and report["checks"]["schema"]),
        "unknown_tables": bool(report["unknown_tables"]) if parsed else None,
        "unknown_columns": bool(report["unknown_columns"]) if parsed else None,
        "ms": answer["generation_ms"], "note": note,
    }


def _summarize(model: ModelConfig, rows: list[dict]) -> dict:
    return {
        "model_id": model.id, "model": model.name, "examples": len(rows),
        "exact_match": _rate([r["exact"] for r in rows]),
        "execution_accuracy": _rate([r["execution"] for r in rows]),
        "syntax_validity": _rate([r["syntax"] for r in rows]),
        "schema_validity": _rate([r["schema"] for r in rows]),
        "unknown_table_rate": _rate([r["unknown_tables"] for r in rows]),
        "unknown_column_rate": _rate([r["unknown_columns"] for r in rows]),
        "avg_ms": round(sum(r["ms"] for r in rows) / len(rows)),
    }
