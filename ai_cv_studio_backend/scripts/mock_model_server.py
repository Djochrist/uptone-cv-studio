"""Serveur modèle factice (API compatible OpenAI) pour tester l'orchestrateur sans GPU.

Lancement depuis ``ai_cv_studio_backend`` :

    python scripts/mock_model_server.py
    # ou : uvicorn scripts.mock_model_server:app --host 127.0.0.1 --port 8001

Scénarios reconnus dans le dernier message utilisateur :
- « montre / cv / profil » -> appel ``get_candidate_profile`` ;
- « ajoute / stage / expérience » -> appel ``add_cv_experience`` (action sensible) ;
- « photo » -> appel ``request_profile_photo_upload`` ;
- sinon -> réponse texte simple.

Après une réponse d'outil (``<tool_response>``), le serveur renvoie une phrase finale.
"""
from __future__ import annotations

import json
import time

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Uptone Mock Model Server")


class ChatCompletionRequest(BaseModel):
    model: str = "uptone-tool-sft-v3"
    messages: list[dict] = Field(default_factory=list)
    temperature: float | None = None
    max_tokens: int | None = None


def _tool_call(name: str, arguments: dict) -> str:
    payload = json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False)
    return f"<tool_call>\n{payload}\n</tool_call>"


def _reply_for(messages: list[dict]) -> str:
    last = messages[-1] if messages else {}
    content = str(last.get("content") or "")

    if last.get("role") == "user" and "<tool_response>" in content:
        if "Expérience confirmée ajoutée" in content:
            return "J'ai ajouté votre expérience au CV."
        if "Brouillon chargé" in content:
            return "Voici l'état de votre CV."
        if "annulé" in content:
            return "Très bien, je n'ajoute pas cette expérience."
        if "Sélecteur de média demandé" in content:
            return "Choisissez une photo dans votre galerie."
        if "Erreur" in content:
            return "Je n'ai pas pu effectuer cette action. Pouvez-vous préciser ?"
        return "C'est fait."

    text = content.lower()
    if any(word in text for word in ("ajoute", "ajouter")) and any(
        word in text for word in ("stage", "expérience", "experience")
    ):
        return _tool_call(
            "add_cv_experience",
            {
                "type": "internship",
                "title": "Stage en développement web",
                "context": "Stage réalisé au sein d'une équipe produit",
                "period": "Juin à août 2025",
                "personal_contribution": [
                    "Développement d'interfaces et correction d'anomalies"
                ],
                "tools_confirmed": ["Python", "Git"],
                "outcomes_confirmed": ["Fonctionnalités livrées et testées"],
                "candidate_confirmed": True,
            },
        )

    if "photo" in text:
        return _tool_call(
            "request_profile_photo_upload",
            {"source": "gallery", "purpose": "cv_profile_photo"},
        )

    if any(word in text for word in ("cv", "profil", "montre")):
        return _tool_call("get_candidate_profile", {})

    return (
        "Bonjour ! Je suis l'agent Uptone (serveur modèle factice). "
        "Demandez-moi de montrer votre CV ou d'ajouter un stage."
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "mock-model-server"}


@app.post("/v1/chat/completions")
def chat_completions(req: ChatCompletionRequest):
    content = _reply_for(req.messages)
    return {
        "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": req.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": sum(len(str(m.get("content") or "")) for m in req.messages) // 4,
            "completion_tokens": len(content) // 4,
            "total_tokens": 0,
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001, log_level="info")
