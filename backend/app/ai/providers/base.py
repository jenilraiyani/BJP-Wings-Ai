from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError
from app.core.security import redact


@dataclass(frozen=True)
class ModelSpec:
    """Decrypted, detached model configuration handed to a provider."""

    provider: str
    model_name: str
    endpoint: str = ""
    api_key: str = field(default="", repr=False)
    temperature: float = 0.0
    max_output_tokens: int = 1024
    context_length: int = 8192
    settings: dict = field(default_factory=dict)


class Provider:
    # True when the model maps a bare question straight to SQL and cannot follow instructions.
    question_only = False

    def __init__(self, spec: ModelSpec):
        self.spec = spec

    def generate(self, messages: list[dict]) -> str:
        """messages: [{"role": "system"|"user"|"assistant", "content": str}]"""
        raise NotImplementedError

    def health(self) -> str:
        reply = self.generate([
            {"role": "system", "content": "You are a connection test."},
            {"role": "user", "content": "Reply with the single word OK."},
        ])
        return f"Model replied: {reply.strip()[:80]}"

    def _post(self, url: str, body: dict, headers: dict | None = None) -> httpx.Response:
        try:
            return httpx.post(url, json=body, headers=headers or {},
                              timeout=httpx.Timeout(get_settings().model_timeout_seconds, connect=10))
        except httpx.TimeoutException as exc:
            raise ProviderError(f"The model at {self.spec.endpoint or url} did not respond in time.") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise ProviderError(f"Could not reach {self.spec.endpoint or url}. Is the service running?") from exc

    def _json(self, response: httpx.Response) -> dict:
        if response.status_code >= 400:
            try:
                error = response.json().get("error", response.text)
                detail = error.get("message", str(error)) if isinstance(error, dict) else str(error)
            except (ValueError, AttributeError):
                detail = response.text
            raise ProviderError(redact(f"Model API error {response.status_code}: {detail[:400]}", self.spec.api_key))
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError("The model endpoint did not return JSON. Check the endpoint URL.") from exc
