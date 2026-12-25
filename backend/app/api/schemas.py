"""Request and response bodies. No response model has a field for a password or an API key."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(max_length=20_000)]
SqlText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=4_000)]
DbType = Literal["mssql", "mysql", "postgresql", "sqlite"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class ProjectIn(Body):
    name: Name
    description: Annotated[str, StringConstraints(max_length=2000)] = ""


class ProjectOut(Out):
    id: int
    name: str
    description: str
    created_at: datetime


class ConnectionOptions(Body):
    driver: Annotated[str, StringConstraints(pattern=r"^[\w .\-]*$", max_length=80)] = ""
    encrypt: bool = True
    trust_server_certificate: bool = False
    windows_auth: bool = False
    allow_write_capable_login: bool = False
    ssl: bool = False
    ssl_ca: Annotated[str, StringConstraints(max_length=500)] = ""
    sslmode: Literal["", "disable", "prefer", "require", "verify-ca", "verify-full"] = ""


class ConnectionIn(Body):
    name: Name
    db_type: DbType
    host: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] = ""
    port: Annotated[int, Field(ge=1, le=65535)] | None = None
    database: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    username: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] = ""
    # None keeps the stored password when editing.
    password: Annotated[str, StringConstraints(max_length=1000)] | None = Field(default=None, repr=False)
    options: ConnectionOptions = ConnectionOptions()

    @model_validator(mode="after")
    def server_fields(self):
        if self.db_type != "sqlite":
            if not self.host:
                raise ValueError("Host is required")
            if not self.username and not (self.db_type == "mssql" and self.options.windows_auth):
                raise ValueError("Username is required")
        return self


class ConnectionTestIn(ConnectionIn):
    connection_id: int | None = None  # reuse its stored password when none is typed


class ConnectionOut(Out):
    id: int
    name: str
    db_type: str
    host: str
    port: int | None
    database: str
    username: str
    has_password: bool = False
    options: dict
    status: str
    status_message: str
    last_checked_at: datetime | None
    schema_synced_at: datetime | None
    table_count: int = 0


class AnnotationChange(Body):
    table: str
    column: str | None = None
    description: Annotated[str, StringConstraints(max_length=2000)] | None = None
    selected: bool | None = None


class AnnotationsIn(Body):
    changes: list[AnnotationChange]


class Example(Body):
    question: Question
    sql: SqlText


class PromptContent(Body):
    system_prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    database_instructions: Text = ""
    sql_rules: Text = ""
    table_descriptions: dict[str, str] = {}
    column_descriptions: dict[str, str] = {}
    relationship_instructions: Text = ""
    business_rules: Text = ""
    language_instructions: Text = ""
    examples: list[Example] = []


class PromptCreate(Body):
    connection_id: int
    name: Name
    content: PromptContent
    note: Annotated[str, StringConstraints(max_length=300)] = ""


class PromptUpdate(Body):
    name: Name
    content: PromptContent
    note: Annotated[str, StringConstraints(max_length=300)] = ""


class PromptImport(Body):
    format: Literal["querycraft-prompt-1"]
    name: Name
    content: PromptContent


class PromptOut(Out):
    id: int
    connection_id: int
    name: str
    is_active: bool
    current_version: int
    updated_at: datetime


class PromptDetail(PromptOut):
    content: dict


class PromptVersionOut(Out):
    version: int
    note: str
    created_at: datetime
    content: dict


class PromptTestIn(Body):
    connection_id: int
    content: PromptContent
    question: Question
    model_id: int | None = None
    preview_only: bool = False


class ModelSettings(Body):
    top_p: Annotated[float, Field(gt=0, le=1)] | None = None
    json_mode: bool = False
    device: Literal["auto", "cpu", "cuda"] = "auto"


class ModelIn(Body):
    name: Name
    provider: Literal["gemini", "openai", "ollama", "huggingface", "custom_pytorch"]
    model_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    endpoint: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500, pattern=r"^(https?://\S+)?$")] = ""
    api_key: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = Field(
        default=None, repr=False)
    temperature: Annotated[float, Field(ge=0, le=2)] = 0.0
    max_output_tokens: Annotated[int, Field(ge=16, le=65536)] = 1024
    context_length: Annotated[int, Field(ge=512, le=2_000_000)] = 8192
    settings: ModelSettings = ModelSettings()

    @model_validator(mode="after")
    def room_for_prompt(self):
        if self.max_output_tokens >= self.context_length:
            raise ValueError("Maximum output tokens must be smaller than the context length")
        return self


class ModelOut(Out):
    id: int
    name: str
    provider: str
    model_name: str
    endpoint: str
    has_api_key: bool = False
    temperature: float
    max_output_tokens: int
    context_length: int
    settings: dict
    is_active: bool
    health: str
    health_message: str
    last_checked_at: datetime | None


class GenerateIn(Body):
    connection_id: int
    question: Question
    model_id: int | None = None  # defaults to the active model
    previous_id: int | None = None  # single history entry this message follows up on (legacy)
    history_ids: Annotated[list[int], Field(max_length=10)] = []  # ordered prior turns (oldest to newest)


class ValidateIn(Body):
    connection_id: int
    sql: SqlText
    history_id: int | None = None


class ExecuteIn(ValidateIn):
    confirm: bool = False
    max_rows: Annotated[int, Field(ge=1, le=10_000)] | None = None


class HistoryOut(Out):
    id: int
    connection_id: int | None
    connection_name: str
    db_type: str
    model_id: int | None
    model_label: str
    prompt_name: str
    prompt_version: int | None
    question: str
    status: str
    understanding: str
    sql: str
    explanation: str
    clarification: str
    error: str
    validation: dict | None
    execution: dict | None
    generation_ms: int
    attempts: int
    edited: bool
    saved: bool
    created_at: datetime


class HistoryPatch(Body):
    saved: bool


class HistoryPage(BaseModel):
    items: list[HistoryOut]
    total: int


class DatasetIn(Body):
    name: Name
    db_type: DbType = "mssql"


class DatasetOut(Out):
    id: int
    name: str
    db_type: str
    created_at: datetime
    stats: dict = {}


class DatasetExampleIn(Example):
    split: Literal["unassigned", "train", "validation", "test"] = "unassigned"


class DatasetExampleOut(Out):
    id: int
    question: str
    sql: str
    split: str
    issue: str


class SplitIn(Body):
    train: Annotated[int, Field(ge=1, le=99)] = 80
    validation: Annotated[int, Field(ge=1, le=99)] = 10
    seed: int = 42

    @model_validator(mode="after")
    def at_most_100(self):
        if self.train + self.validation > 100:
            raise ValueError("Train and validation together cannot exceed 100%")
        return self


class TrainingParams(Body):
    epochs: Annotated[int, Field(ge=1, le=500)] = 30
    batch_size: Annotated[int, Field(ge=1, le=256)] = 16
    learning_rate: Annotated[float, Field(gt=0, le=1)] = 0.001
    seed: int = 42
    device: Literal["auto", "cpu", "cuda"] = "auto"
    embedding_size: Annotated[int, Field(ge=16, le=1024)] = 128
    hidden_size: Annotated[int, Field(ge=16, le=2048)] = 256
    dropout: Annotated[float, Field(ge=0, lt=1)] = 0.2
    base_model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] = "google-t5/t5-small"


class TrainingIn(Body):
    name: Name
    dataset_id: int
    architecture: Literal["gru_attention", "hf_seq2seq"]
    params: TrainingParams = TrainingParams()


class TrainingOut(Out):
    id: int
    name: str
    dataset_id: int | None
    architecture: str
    params: dict
    status: str
    error: str
    logs: list
    epochs: list
    metrics: dict | None
    checkpoint: str
    model_id: int | None
    created_at: datetime
    finished_at: datetime | None


class EvaluationIn(Body):
    name: Name
    connection_id: int
    dataset_id: int
    model_ids: Annotated[list[int], Field(min_length=1, max_length=10)]
    split: Literal["train", "validation", "test", "all"] = "test"
    limit: Annotated[int, Field(ge=1, le=1000)] = 50
    with_execution: bool = False


class EvaluationOut(Out):
    id: int
    name: str
    connection_id: int | None
    dataset_id: int | None
    split: str
    with_execution: bool
    status: str
    error: str
    total: int
    done: int
    summary: list
    created_at: datetime
    finished_at: datetime | None


class EvaluationDetail(EvaluationOut):
    results: list
