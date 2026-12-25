from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, owned, resolve_model
from app.api.schemas import (PromptCreate, PromptDetail, PromptImport, PromptOut, PromptTestIn, PromptUpdate,
                             PromptVersionOut)
from app.database.models import Connection, PromptConfig, PromptVersion
from app.services import nl2sql_service, prompt_service

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["Prompts"])


def _detail(db, prompt: PromptConfig) -> PromptDetail:
    content = prompt_service.get_version(db, prompt).content
    return PromptDetail(**PromptOut.model_validate(prompt).model_dump(), content=content)


@router.get("", response_model=list[PromptOut])
def list_prompts(project: CurrentProject, db: Db, connection_id: int | None = None):
    query = select(PromptConfig).where(PromptConfig.project_id == project.id)
    if connection_id:
        query = query.where(PromptConfig.connection_id == connection_id)
    return db.scalars(query.order_by(PromptConfig.name)).all()


@router.get("/starter")
def starter(project: CurrentProject):
    """Suggested content for a new prompt. Saved only if the user saves it."""
    return prompt_service.STARTER_CONTENT


@router.post("", response_model=PromptDetail, status_code=201)
def create_prompt(body: PromptCreate, project: CurrentProject, db: Db):
    conn = owned(db, Connection, body.connection_id, project, "Connection")
    return _detail(db, prompt_service.create_prompt(db, conn, body.name, body.content.model_dump(), body.note))


@router.post("/test")
def test_prompt(body: PromptTestIn, project: CurrentProject, db: Db):
    """Try unsaved content. With preview_only, return the assembled messages without calling a model."""
    conn = owned(db, Connection, body.connection_id, project, "Connection")
    content = body.content.model_dump()
    if body.preview_only:
        messages, context = prompt_service.build_messages(conn, content, body.question, 32_000, 1024)
        return {"messages": messages, "context": context}
    model = resolve_model(db, project, body.model_id)
    return {**nl2sql_service.generate_sql(conn, model, content, body.question), "model": model.name}


@router.post("/import", response_model=PromptDetail, status_code=201)
def import_prompt(connection_id: int, body: PromptImport, project: CurrentProject, db: Db):
    """Always creates a new prompt; existing prompts are never overwritten."""
    conn = owned(db, Connection, connection_id, project, "Connection")
    return _detail(db, prompt_service.create_prompt(db, conn, body.name, body.content.model_dump(), "Imported"))


@router.get("/{prompt_id}", response_model=PromptDetail)
def get_prompt(prompt_id: int, project: CurrentProject, db: Db):
    return _detail(db, owned(db, PromptConfig, prompt_id, project, "Prompt"))


@router.put("/{prompt_id}", response_model=PromptDetail)
def update_prompt(prompt_id: int, body: PromptUpdate, project: CurrentProject, db: Db):
    """Save as a new version."""
    prompt = owned(db, PromptConfig, prompt_id, project, "Prompt")
    prompt.name = body.name
    prompt_service.save_version(db, prompt, body.content.model_dump(), body.note)
    return _detail(db, prompt)


@router.delete("/{prompt_id}", status_code=204)
def delete_prompt(prompt_id: int, project: CurrentProject, db: Db):
    db.delete(owned(db, PromptConfig, prompt_id, project, "Prompt"))
    db.commit()


@router.post("/{prompt_id}/activate", response_model=PromptOut)
def activate(prompt_id: int, project: CurrentProject, db: Db):
    prompt = owned(db, PromptConfig, prompt_id, project, "Prompt")
    prompt_service.activate(db, prompt)
    return prompt


@router.get("/{prompt_id}/versions", response_model=list[PromptVersionOut])
def versions(prompt_id: int, project: CurrentProject, db: Db):
    prompt = owned(db, PromptConfig, prompt_id, project, "Prompt")
    return db.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt.id)
                      .order_by(PromptVersion.version.desc())).all()


@router.post("/{prompt_id}/versions/{version}/restore", response_model=PromptDetail)
def restore(prompt_id: int, version: int, project: CurrentProject, db: Db):
    """Copy an old version forward as the newest one, keeping the full history."""
    prompt = owned(db, PromptConfig, prompt_id, project, "Prompt")
    old = prompt_service.get_version(db, prompt, version)
    prompt_service.save_version(db, prompt, old.content, f"Restored from version {version}")
    return _detail(db, prompt)


@router.get("/{prompt_id}/export")
def export(prompt_id: int, project: CurrentProject, db: Db):
    prompt = owned(db, PromptConfig, prompt_id, project, "Prompt")
    return {"format": "querycraft-prompt-1", "name": prompt.name,
            "content": prompt_service.get_version(db, prompt).content}
