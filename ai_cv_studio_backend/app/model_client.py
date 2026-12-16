"""Client HTTP vers le serveur du modèle (API compatible OpenAI, ex. vLLM + LoRA)."""
from __future__ import annotations

from functools import lru_cache

import httpx

from app.config import (
    MODEL_API_BASE,
    MODEL_API_KEY,
    MODEL_MAX_TOKENS,
    MODEL_NAME,
    MODEL_TIMEOUT_SECONDS,
)


class ModelClientError(RuntimeError):
    """Le serveur modèle est injoignable, en erreur ou répond mal."""


class ModelClient:
    async def generate(self, messages: list[dict[str, str]]) -> str:
        raise NotImplementedError


class OpenAIModelClient(ModelClient):
    def __init__(
        self,
        base_url: str = MODEL_API_BASE,
        api_key: str = MODEL_API_KEY,
        model: str = MODEL_NAME,
        timeout: float = MODEL_TIMEOUT_SECONDS,
        max_tokens: int = MODEL_MAX_TOKENS,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

    async def generate(self, messages: list[dict[str, str]]) -> str:
        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0,
            "max_tokens": self.max_tokens,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise ModelClientError(f"Serveur modèle injoignable : {exc}") from exc
        if response.status_code >= 400:
            raise ModelClientError(
                f"Serveur modèle HTTP {response.status_code} : {response.text[:300]}"
            )
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except Exception as exc:
            raise ModelClientError("Réponse du serveur modèle invalide.") from exc
        if not isinstance(content, str):
            raise ModelClientError("Réponse du serveur modèle vide.")
        return content


@lru_cache(maxsize=1)
def _default_model_client() -> ModelClient:
    return OpenAIModelClient()


def get_model_client() -> ModelClient:
    """Dépendance FastAPI remplaçable (tests, mocks)."""
    return _default_model_client()
