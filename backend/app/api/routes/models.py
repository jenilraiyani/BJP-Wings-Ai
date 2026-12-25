from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, owned
from app.api.schemas import ModelIn, ModelOut
from app.core.security import encrypt
from app.database.models import ModelConfig
from app.services import model_service

router = APIRouter(prefix="/projects/{project_id}/models", tags=["AI models"])


def model_out(model: ModelConfig) -> ModelOut:
    out = ModelOut.model_validate(model)
    out.has_api_key = bool(model.api_key_enc)
    return out


def _values(body: ModelIn) -> dict:
    return {**body.model_dump(exclude={"api_key", "settings"}),
            "settings": body.settings.model_dump(exclude_none=True)}


@router.get("", response_model=list[ModelOut])
def list_models(project: CurrentProject, db: Db):
    rows = db.scalars(select(ModelConfig).where(ModelConfig.project_id == project.id).order_by(ModelConfig.name))
    return [model_out(m) for m in rows]


@router.post("", response_model=ModelOut, status_code=201)
def create_model(body: ModelIn, project: CurrentProject, db: Db):
    model = ModelConfig(project_id=project.id, api_key_enc=encrypt(body.api_key), **_values(body))
    db.add(model)
    db.commit()
    return model_out(model)


@router.put("/{model_id}", response_model=ModelOut)
def update_model(model_id: int, body: ModelIn, project: CurrentProject, db: Db):
    model = owned(db, ModelConfig, model_id, project, "Model")
    target_before = (model.provider, model.endpoint)
    for field, value in _values(body).items():
        setattr(model, field, value)
    if body.api_key is not None:
        model.api_key_enc = encrypt(body.api_key)
    elif target_before != (model.provider, model.endpoint):
        model.api_key_enc = None  # never send a stored key to a different endpoint
    model.health, model.health_message = "untested", ""
    db.commit()
    return model_out(model)


@router.delete("/{model_id}", status_code=204)
def delete_model(model_id: int, project: CurrentProject, db: Db):
    db.delete(owned(db, ModelConfig, model_id, project, "Model"))
    db.commit()


@router.post("/{model_id}/test")
def test_model(model_id: int, project: CurrentProject, db: Db):
    """Call the model. A local Hugging Face model may download on first use."""
    model = owned(db, ModelConfig, model_id, project, "Model")
    result = model_service.check_health(model)
    db.commit()
    return result


@router.post("/{model_id}/activate", response_model=ModelOut)
def activate(model_id: int, project: CurrentProject, db: Db):
    model = owned(db, ModelConfig, model_id, project, "Model")
    model_service.activate(db, model)
    return model_out(model)


@router.post("/{model_id}/deactivate", response_model=ModelOut)
def deactivate(model_id: int, project: CurrentProject, db: Db):
    model = owned(db, ModelConfig, model_id, project, "Model")
    model.is_active = False
    db.commit()
    return model_out(model)
