"""HTTP providers: Google Gemini, OpenAI-compatible servers and Ollama."""

from urllib.parse import quote

from app.ai.providers.base import Provider
from app.core.errors import ProviderError


class GeminiProvider(Provider):
    def generate(self, messages):
        spec = self.spec
        if not spec.api_key:
            raise ProviderError("Gemini needs an API key.")
        base = (spec.endpoint or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        config: dict = {"temperature": spec.temperature, "maxOutputTokens": spec.max_output_tokens}
        if "top_p" in spec.settings:
            config["topP"] = spec.settings["top_p"]
        if spec.settings.get("json_mode") and len(messages) > 0 and "JSON" in messages[0]["content"]:
            config["responseMimeType"] = "application/json"
        body = {
            "systemInstruction": {
                "parts": [{"text": "\n\n".join(m["content"] for m in messages if m["role"] == "system")}]},
            "contents": [
                {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"
            ],
            "generationConfig": config,
        }
        name = quote(spec.model_name.removeprefix("models/"), safe="")
        data = self._json(self._post(f"{base}/models/{name}:generateContent", body,
                                     {"x-goog-api-key": spec.api_key}))
        candidate = (data.get("candidates") or [{}])[0]
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text:
            reason = candidate.get("finishReason") or data.get("promptFeedback", {}).get("blockReason") or "unknown"
            hint = " Increase the maximum output tokens." if reason == "MAX_TOKENS" else ""
            raise ProviderError(f"Gemini returned no text (reason: {reason}).{hint}")
        return text


class OpenAICompatibleProvider(Provider):
    def generate(self, messages):
        spec = self.spec
        base = (spec.endpoint or "https://api.openai.com/v1").rstrip("/")
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        body: dict = {"model": spec.model_name, "messages": messages, "temperature": spec.temperature,
                      "max_tokens": spec.max_output_tokens}
        if "top_p" in spec.settings:
            body["top_p"] = spec.settings["top_p"]
        if spec.settings.get("json_mode") and "JSON" in messages[0]["content"]:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {spec.api_key}"} if spec.api_key else {}
        response = self._post(url, body, headers)
        # Newer hosted models renamed max_tokens and reject custom temperatures.
        for _ in range(2):
            if response.status_code != 400:
                break
            if "max_completion_tokens" in response.text and "max_tokens" in body:
                body["max_completion_tokens"] = body.pop("max_tokens")
            elif "temperature" in response.text and "temperature" in body:
                body.pop("temperature")
            else:
                break
            response = self._post(url, body, headers)
        choice = (self._json(response).get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content")
        if not text:
            raise ProviderError(f"The model returned no text (reason: {choice.get('finish_reason', 'unknown')}).")
        return text


class OllamaProvider(Provider):
    def generate(self, messages):
        spec = self.spec
        base = (spec.endpoint or "http://localhost:11434").rstrip("/")
        options: dict = {"temperature": spec.temperature, "num_predict": spec.max_output_tokens,
                         "num_ctx": spec.context_length}
        if "top_p" in spec.settings:
            options["top_p"] = spec.settings["top_p"]
        body: dict = {"model": spec.model_name, "messages": messages, "stream": False, "options": options}
        if spec.settings.get("json_mode") and "JSON" in messages[0]["content"]:
            body["format"] = "json"
        text = self._json(self._post(f"{base}/api/chat", body)).get("message", {}).get("content")
        if not text:
            raise ProviderError("Ollama returned no text.")
        return text
