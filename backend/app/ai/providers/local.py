"""In-process models: Hugging Face checkpoints and models trained in the Training Center.

torch and transformers are imported lazily so the app runs without them.
"""

import os
import threading
from pathlib import Path

from app.ai.providers.base import Provider
from app.core.config import get_settings
from app.core.errors import ProviderError

_lock = threading.Lock()
_loaded: dict = {}  # holds at most one model, to bound memory
_prefix_cache: dict = {}  # holds at most one static-prefix KV cache for the loaded causal LM
_threads_tuned = False


def require_ml():
    try:
        import torch
        import transformers
    except ImportError as exc:
        raise ProviderError("Local models need PyTorch. Install it with: pip install -r requirements-ml.txt") from exc
    transformers.utils.logging.disable_progress_bar()
    return torch, transformers


def _tune_cpu_threads(torch) -> None:
    """Use cpu_count - 2 threads (min 4) on CPU so PyTorch avoids default under-utilization."""
    global _threads_tuned
    if _threads_tuned:
        return
    cores = os.cpu_count() or 4
    if cores > 4:
        torch.set_num_threads(max(4, cores - 2))
    _threads_tuned = True


def _clone_cache(cache):
    """Clone a DynamicCache so each generation starts from the exact same prefix KV tensors."""
    from transformers.cache_utils import DynamicCache

    cloned = DynamicCache()
    for idx, layer in enumerate(cache.layers):
        cloned.update(layer.keys.clone(), layer.values.clone(), idx)
    return cloned


def use_local_hf_cache() -> None:
    """Keep large model downloads inside the data directory unless the user set HF_HOME."""
    os.environ.setdefault("HF_HOME", str(get_settings().resolved_data_dir / "huggingface"))


def pick_device(torch, wanted: str = "auto") -> str:
    if wanted == "cuda" and not torch.cuda.is_available():
        raise ProviderError("CUDA was requested but no CUDA GPU is available.")
    return "cuda" if wanted != "cpu" and torch.cuda.is_available() else "cpu"


def unload() -> None:
    with _lock:
        _loaded.clear()
        _prefix_cache.clear()


class HuggingFaceProvider(Provider):
    def _load(self):
        torch, tf = require_ml()
        name = self.spec.model_name
        device = pick_device(torch, self.spec.settings.get("device", "auto"))
        if device == "cpu":
            _tune_cpu_threads(torch)
        key = ("hf", name, device)
        if key not in _loaded:
            _loaded.clear()
            _prefix_cache.clear()
            try:
                config = tf.AutoConfig.from_pretrained(name)
                tokenizer = tf.AutoTokenizer.from_pretrained(name)
                loader = tf.AutoModelForSeq2SeqLM if config.is_encoder_decoder else tf.AutoModelForCausalLM
                model = loader.from_pretrained(name, dtype="auto").to(device).eval()
            except (OSError, ValueError, ImportError, RuntimeError) as exc:
                raise ProviderError(f"Could not load '{name}': {str(exc)[:300]}") from exc
            _loaded[key] = (tokenizer, model, config.is_encoder_decoder)
        return torch, device, *_loaded[key]

    def _prompt(self, tokenizer, messages) -> str:
        if tokenizer.chat_template:
            return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        return "\n\n".join(m["content"] for m in messages) + "\n\n"

    def _prefix_kv(self, torch, device, tokenizer, model, key, messages, input_ids):
        """Return a cloned KV cache for the unchanged system prefix, keeping logits identical."""
        if not tokenizer.chat_template or len(messages) < 2 or messages[0]["role"] != "system":
            return None
        from transformers.cache_utils import DynamicCache

        length = input_ids.shape[1]
        cached = _prefix_cache.get(key)
        if cached is not None:
            cached_ids, cached_kv = cached
            n = len(cached_ids)
            if 0 < n < length and input_ids[0, :n].tolist() == cached_ids:
                return _clone_cache(cached_kv)

        prefix_text = tokenizer.apply_chat_template([messages[0]], tokenize=False, add_generation_prompt=False)
        prefix_ids = tokenizer(prefix_text, return_tensors="pt", add_special_tokens=False)["input_ids"][0]
        full_ids = input_ids[0]
        limit = min(len(prefix_ids), length - 1)
        shared = 0
        while shared < limit and int(prefix_ids[shared]) == int(full_ids[shared]):
            shared += 1
        if shared < 200:
            return None

        with torch.inference_mode():
            out = model(input_ids=input_ids[:, :shared].to(device), use_cache=True)
        pkv = getattr(out, "past_key_values", None)
        if not isinstance(pkv, DynamicCache) or not hasattr(pkv, "layers"):
            return None
        _prefix_cache.clear()
        _prefix_cache[key] = (full_ids[:shared].tolist(), pkv)
        return _clone_cache(pkv)

    def generate(self, messages):
        spec = self.spec
        with _lock:
            torch, device, tokenizer, model, encoder_decoder = self._load()
            inputs = tokenizer(self._prompt(tokenizer, messages), return_tensors="pt",
                               add_special_tokens=not tokenizer.chat_template)
            length = inputs["input_ids"].shape[1]
            if length + (0 if encoder_decoder else spec.max_output_tokens) > spec.context_length:
                raise ProviderError(
                    f"The prompt is {length} tokens, too long for a context of {spec.context_length} with "
                    f"{spec.max_output_tokens} output tokens. Select fewer tables or raise the context length.")
            sampling = {"do_sample": True, "temperature": spec.temperature,
                        "top_p": spec.settings.get("top_p", 1.0)} if spec.temperature > 0 else {"do_sample": False}
            extra = {}
            if not encoder_decoder:
                key = ("hf", spec.model_name, device)
                cached = self._prefix_kv(torch, device, tokenizer, model, key, messages, inputs["input_ids"])
                if cached is not None:
                    extra["past_key_values"] = cached
            with torch.inference_mode():
                output = model.generate(**inputs.to(device), max_new_tokens=spec.max_output_tokens,
                                        pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
                                        **sampling, **extra)
            tokens = output[0] if encoder_decoder else output[0][length:]
            return tokenizer.decode(tokens, skip_special_tokens=True)

    def health(self):
        with _lock:
            _, device, _, model, _ = self._load()
            size = sum(p.numel() for p in model.parameters()) / 1e6
        return f"Loaded on {device} ({size:.0f}M parameters)"


class CustomTorchProvider(Provider):
    """Checkpoints produced by training_service: a GRU .pt file or a fine-tuned seq2seq folder."""

    question_only = True

    def _load(self):
        torch, tf = require_ml()
        path = Path(self.spec.model_name)
        if not path.exists():
            raise ProviderError(f"Checkpoint not found: {path}")
        device = pick_device(torch, self.spec.settings.get("device", "auto"))
        key = ("custom", str(path), device)
        if key not in _loaded:
            from app.ai.seq2seq import HFSeq2Seq, load_gru

            _loaded.clear()
            try:
                _loaded[key] = HFSeq2Seq.load(tf, path, device) if path.is_dir() else load_gru(torch, path, device)
            except ProviderError:
                raise
            except Exception as exc:  # torch raises many types for corrupt or foreign checkpoints
                raise ProviderError(f"Could not load checkpoint: {str(exc)[:300]}") from exc
        return _loaded[key], device

    def generate(self, messages):
        with _lock:
            runner, _ = self._load()
            return runner.predict(messages[-1]["content"], self.spec.max_output_tokens)

    def health(self):
        with _lock:
            _, device = self._load()
        return f"Checkpoint loaded on {device}"
