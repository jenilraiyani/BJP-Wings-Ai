import csv
import io
from typing import Literal

from fastapi import APIRouter, Query, Response, UploadFile
from sqlalchemy import func, or_, select

from app.api.deps import CurrentProject, Db, commit_unique, owned
from app.api.schemas import DatasetExampleIn, DatasetExampleOut, DatasetIn, DatasetOut, SplitIn
from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.database.models import Connection, Dataset, DatasetExample
from app.services import dataset_service
from app.services.schema_service import annotated_schema

router = APIRouter(prefix="/projects/{project_id}/datasets", tags=["Datasets"])


def _dataset(db, project, dataset_id: int) -> Dataset:
    return owned(db, Dataset, dataset_id, project, "Dataset")


def _example(db, dataset: Dataset, example_id: int) -> DatasetExample:
    row = db.get(DatasetExample, example_id)
    if row is None or row.dataset_id != dataset.id:
        raise NotFound("Example")
    return row


def _out(db, dataset: Dataset) -> DatasetOut:
    out = DatasetOut.model_validate(dataset)
    out.stats = dataset_service.statistics(dataset_service.examples_of(db, dataset))
    return out


@router.get("", response_model=list[DatasetOut])
def list_datasets(project: CurrentProject, db: Db):
    rows = db.scalars(select(Dataset).where(Dataset.project_id == project.id).order_by(Dataset.name)).all()
    return [_out(db, d) for d in rows]


@router.post("", response_model=DatasetOut, status_code=201)
def create_dataset(body: DatasetIn, project: CurrentProject, db: Db):
    dataset = Dataset(project_id=project.id, **body.model_dump())
    db.add(dataset)
    commit_unique(db, "This project already has a dataset with that name.")
    return _out(db, dataset)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, project: CurrentProject, db: Db):
    db.delete(_dataset(db, project, dataset_id))
    db.commit()


@router.post("/{dataset_id}/upload", response_model=DatasetOut)
def upload(dataset_id: int, file: UploadFile, project: CurrentProject, db: Db):
    """Append question and SQL pairs from a CSV or JSON file, then validate the dataset."""
    dataset = _dataset(db, project, dataset_id)
    limit = get_settings().max_upload_mb * 1024 * 1024
    raw = file.file.read(limit + 1)
    if len(raw) > limit:
        raise AppError(f"The file is larger than {get_settings().max_upload_mb} MB.", 413)
    db.add_all(DatasetExample(dataset_id=dataset.id, question=q, sql=s)
               for q, s in dataset_service.parse_upload(file.filename or "", raw))
    db.commit()
    dataset_service.validate_dataset(db, dataset)
    return _out(db, dataset)


@router.get("/{dataset_id}/examples")
def list_examples(dataset_id: int, project: CurrentProject, db: Db, search: str = "", only_issues: bool = False,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    query = select(DatasetExample).where(DatasetExample.dataset_id == _dataset(db, project, dataset_id).id)
    if search:
        query = query.where(or_(DatasetExample.question.icontains(search, autoescape=True),
                                DatasetExample.sql.icontains(search, autoescape=True)))
    if only_issues:
        query = query.where(DatasetExample.issue != "")
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(DatasetExample.id).limit(limit).offset(offset))
    return {"items": [DatasetExampleOut.model_validate(r) for r in rows], "total": total}


@router.post("/{dataset_id}/examples", response_model=DatasetExampleOut, status_code=201)
def add_example(dataset_id: int, body: DatasetExampleIn, project: CurrentProject, db: Db):
    dataset = _dataset(db, project, dataset_id)
    row = DatasetExample(dataset_id=dataset.id, **body.model_dump())
    db.add(row)
    db.commit()
    dataset_service.validate_dataset(db, dataset)
    return row


@router.put("/{dataset_id}/examples/{example_id}", response_model=DatasetExampleOut)
def edit_example(dataset_id: int, example_id: int, body: DatasetExampleIn, project: CurrentProject, db: Db):
    dataset = _dataset(db, project, dataset_id)
    row = _example(db, dataset, example_id)
    row.question, row.sql, row.split = body.question, body.sql, body.split
    db.commit()
    dataset_service.validate_dataset(db, dataset)
    return row


@router.delete("/{dataset_id}/examples/{example_id}", status_code=204)
def delete_example(dataset_id: int, example_id: int, project: CurrentProject, db: Db):
    dataset = _dataset(db, project, dataset_id)
    db.delete(_example(db, dataset, example_id))
    db.commit()
    dataset_service.validate_dataset(db, dataset)


@router.post("/{dataset_id}/validate", response_model=DatasetOut)
def validate(dataset_id: int, project: CurrentProject, db: Db, connection_id: int | None = None):
    """Check syntax and safety, and also table and column names when a connection is given."""
    dataset = _dataset(db, project, dataset_id)
    schema = None
    if connection_id:
        conn = owned(db, Connection, connection_id, project, "Connection")
        if conn.db_type != dataset.db_type:
            raise AppError(f"This dataset is for {dataset.db_type}, but the connection is {conn.db_type}.", 422)
        schema = annotated_schema(conn)
    dataset_service.validate_dataset(db, dataset, schema)
    return _out(db, dataset)


@router.post("/{dataset_id}/deduplicate")
def deduplicate(dataset_id: int, project: CurrentProject, db: Db):
    return {"removed": dataset_service.remove_duplicates(db, _dataset(db, project, dataset_id))}


@router.post("/{dataset_id}/split", response_model=DatasetOut)
def split(dataset_id: int, body: SplitIn, project: CurrentProject, db: Db):
    dataset = _dataset(db, project, dataset_id)
    dataset_service.assign_splits(db, dataset, body.train, body.validation, body.seed)
    return _out(db, dataset)


@router.get("/{dataset_id}/export")
def export(dataset_id: int, project: CurrentProject, db: Db, format: Literal["csv", "json"] = "json"):
    rows = [{"question": r.question, "sql": r.sql, "split": r.split}
            for r in dataset_service.examples_of(db, _dataset(db, project, dataset_id))]
    if format == "json":
        return rows
    out = io.StringIO()
    writer = csv.DictWriter(out, ["question", "sql", "split"])
    writer.writeheader()
    writer.writerows(rows)
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=dataset.csv"})
