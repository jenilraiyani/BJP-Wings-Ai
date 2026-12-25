from app.ai.providers.base import ModelSpec, Provider
from app.ai.providers.local import CustomTorchProvider, HuggingFaceProvider
from app.ai.providers.remote import GeminiProvider, OllamaProvider, OpenAICompatibleProvider
from app.core.security import decrypt
from app.database.models import ModelConfig

# To add a model type, implement Provider and register it here.
PROVIDERS: dict[str, type[Provider]] = {
    "gemini": GeminiProvider,
    "openai": OpenAICompatibleProvider,
    "ollama": OllamaProvider,
    "huggingface": HuggingFaceProvider,
    "custom_pytorch": CustomTorchProvider,
}


def spec_from_config(model: ModelConfig) -> ModelSpec:
    return ModelSpec(
        provider=model.provider, model_name=model.model_name, endpoint=model.endpoint,
        api_key=decrypt(model.api_key_enc), temperature=model.temperature,
        max_output_tokens=model.max_output_tokens, context_length=model.context_length,
        settings=dict(model.settings or {}),
    )


def get_provider(model: ModelConfig) -> Provider:
    return PROVIDERS[model.provider](spec_from_config(model))
