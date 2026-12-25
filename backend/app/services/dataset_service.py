import csv
import io
import json
import random
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.database.models import Dataset, DatasetExample
from app.services.validation_service import validate_sql

QUESTION_FIELDS = ("question", "nl", "text", "prompt", "input")
SQL_FIELDS = ("sql", "query", "expected_sql", "output")


def parse_upload(filename: str, raw: bytes) -> list[tuple[str, str]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError("The file must be UTF-8. In Excel choose 'CSV UTF-8'.", 422) from exc
    if filename.lower().endswith(".json"):
        try:
            rows = json.loads(text)
        except ValueError as exc:
            raise AppError(f"Invalid JSON: {exc}", 422) from exc
        if isinstance(rows, dict):
            rows = rows.get("examples") or rows.get("data")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise AppError("JSON must be a list of objects with 'question' and 'sql'.", 422)
    elif filename.lower().endswith(".csv"):
        rows = list(csv.DictReader(io.StringIO(text)))
    else:
        raise AppError("Upload a .csv or .json file.", 422)

    pairs = []
    for row in rows:
        lowered = {str(k).strip().lower(): v for k, v in row.items() if k}
        question = next((lowered[f] for f in QUESTION_FIELDS if lowered.get(f)), "")
        sql = next((lowered[f] for f in SQL_FIELDS if lowered.get(f)), "")
        pairs.append((str(question).strip(), str(sql).strip()))
    if not pairs or not any(q and s for q, s in pairs):
        raise AppError("No rows with both a 'question' and an 'sql' column were found.", 422)
    return pairs


def normalized(question: str) -> str:
    return " ".join(question.lower().split()).rstrip("?.! ")


def examples_of(session: Session, dataset: Dataset) -> list[DatasetExample]:
    return list(session.scalars(
        select(DatasetExample).where(DatasetExample.dataset_id == dataset.id).order_by(DatasetExample.id)))


def validate_dataset(session: Session, dataset: Dataset, schema: dict | None = None) -> None:
    """Record a problem on each example. Schema names are checked only when a schema is given."""
    seen: dict[str, int] = {}
    for row in examples_of(session, dataset):
        issues = []
        if not row.question.strip():
            issues.append("Question is empty")
        if not row.sql.strip():
            issues.append("SQL is empty")
        else:
            target = schema or {"db_type": dataset.db_type, "database": "", "tables": []}
            report = validate_sql(row.sql, target)
            if schema or not report["checks"]["read_only"]:
                issues.extend(report["errors"])
        key = normalized(row.question)
        if key and key in seen:
            issues.append(f"Duplicate of example #{seen[key]}")
        seen.setdefault(key, row.id)
        row.issue = "; ".join(issues)
    session.commit()


def remove_duplicates(session: Session, dataset: Dataset) -> int:
    seen, removed = set(), 0
    for row in examples_of(session, dataset):
        key = normalized(row.question)
        if key in seen:
            session.delete(row)
            removed += 1
        seen.add(key)
    session.commit()
    validate_dataset(session, dataset)
    return removed


def assign_splits(session: Session, dataset: Dataset, train: int, validation: int, seed: int) -> None:
    """Split usable rows. Repeated questions stay in one split so test scores are not inflated."""
    groups: dict[str, list[DatasetExample]] = {}
    for row in examples_of(session, dataset):
        if row.issue and not row.issue.startswith("Duplicate of"):
            row.split = "unassigned"
        else:
            groups.setdefault(normalized(row.question), []).append(row)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    train_end = round(len(keys) * train / 100)
    validation_end = train_end + round(len(keys) * validation / 100)
    for index, key in enumerate(keys):
        split = "train" if index < train_end else "validation" if index < validation_end else "test"
        for row in groups[key]:
            row.split = split
    session.commit()


def statistics(rows: list[DatasetExample]) -> dict:
    keywords = Counter()
    for row in rows:
        upper = f" {' '.join(row.sql.upper().split())} "
        for word in ("JOIN", "GROUP BY", "HAVING", "ORDER BY", "DISTINCT", "WITH", "OVER"):
            keywords[word] += f" {word} " in upper or f" {word}(" in upper
        keywords["Subquery"] += upper.count("SELECT ") > 1
    return {
        "total": len(rows),
        "splits": dict(Counter(r.split for r in rows)),
        "duplicates": sum("Duplicate of" in r.issue for r in rows),
        "issues": sum(bool(r.issue) for r in rows),
        "avg_question_length": round(sum(len(r.question) for r in rows) / len(rows)) if rows else 0,
        "avg_sql_length": round(sum(len(r.sql) for r in rows) / len(rows)) if rows else 0,
        "gujarati": sum(any("\u0a80" <= c <= "\u0aff" for c in r.question) for r in rows),
        "sql_features": {k: v for k, v in keywords.items() if v},
    }
