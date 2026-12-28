import os
from pathlib import Path

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, owned
from app.api.schemas import ModelIn, ModelOut
from app.core.config import get_settings
from app.core.errors import NotFound
from app.core.security import encrypt
from app.database.models import ModelConfig
from app.services import model_service

router = APIRouter(prefix="/projects/{project_id}/models", tags=["AI models"])

# Built-in local Hugging Face models shown on every fresh install / git pull.
PRESETS: list[dict] = [
    {
        "id": "qwen2.5-coder-0.5b",
        "name": "Qwen Coder 0.5B (local)",
        "provider": "huggingface",
        "model_name": "Qwen/Qwen2.5-Coder-0.5B-Instruct",
        "size": "~950 MB",
        "description": "Fastest local option (best for 8 GB RAM).",
        "temperature": 0.0,
        "max_output_tokens": 768,
        "context_length": 8192,
        "settings": {"json_mode": False, "device": "auto"},
    },
    {
        "id": "qwen2.5-coder-1.5b",
        "name": "Qwen Coder 1.5B (local)",
        "provider": "huggingface",
        "model_name": "Qwen/Qwen2.5-Coder-1.5B-Instruct",
        "size": "~3.0 GB",
        "description": "Balanced accuracy for SQL, Gujarati and Gujlish.",
        "temperature": 0.0,
        "max_output_tokens": 768,
        "context_length": 8192,
        "settings": {"json_mode": False, "device": "auto"},
    },
    {
        "id": "qwen2.5-coder-3b",
        "name": "Qwen Coder 3B (local)",
        "provider": "huggingface",
        "model_name": "Qwen/Qwen2.5-Coder-3B-Instruct",
        "size": "~5.9 GB",
        "description": "Strongest local accuracy (best on GPU or 16 GB+ RAM).",
        "temperature": 0.0,
        "max_output_tokens": 768,
        "context_length": 8192,
        "settings": {"json_mode": False, "device": "auto"},
    },
]


def _hf_downloaded(model_name: str) -> bool:
    hf_home = Path(os.environ.get("HF_HOME") or (get_settings().resolved_data_dir / "huggingface"))
    snapshots = hf_home / "hub" / f"models--{model_name.replace('/', '--')}" / "snapshots"
    return snapshots.is_dir() and any(snapshots.iterdir())


def model_out(model: ModelConfig) -> ModelOut:
    out = ModelOut.model_validate(model)
    out.has_api_key = bool(model.api_key_enc)
    return out


def _values(body: ModelIn) -> dict:
    return {**body.model_dump(exclude={"api_key", "settings"}),
            "settings": body.settings.model_dump(exclude_none=True)}


@router.get("/presets")
def list_presets(project: CurrentProject, db: Db):
    existing = set(db.scalars(select(ModelConfig.model_name).where(ModelConfig.project_id == project.id)).all())
    return [
        {**preset, "installed": preset["model_name"] in existing, "downloaded": _hf_downloaded(preset["model_name"])}
        for preset in PRESETS
    ]


@router.post("/presets/{preset_id}/download")
def download_preset(preset_id: str, project: CurrentProject, db: Db):
    """Add a preset model to the project (if missing), download it from Hugging Face, and verify it loads."""
    preset = next((p for p in PRESETS if p["id"] == preset_id), None)
    if preset is None:
        raise NotFound("Model preset")
    model = db.scalar(select(ModelConfig).where(
        ModelConfig.project_id == project.id, ModelConfig.model_name == preset["model_name"]))
    if model is None:
        model = ModelConfig(
            project_id=project.id, name=preset["name"], provider=preset["provider"],
            model_name=preset["model_name"], temperature=preset["temperature"],
            max_output_tokens=preset["max_output_tokens"], context_length=preset["context_length"],
            settings=dict(preset["settings"]),
        )
        db.add(model)
        db.commit()
    result = model_service.check_health(model)
    db.commit()
    return {**result, "model": model_out(model)}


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
