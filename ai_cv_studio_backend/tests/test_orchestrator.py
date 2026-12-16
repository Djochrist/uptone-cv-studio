import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.agent_prompt import AGENT_SYSTEM_PROMPT
from app.auth import get_current_user_id
from app.database import SessionLocal
from app.main import app
from app.model_client import ModelClientError, get_model_client
from app.models import PendingAction, utcnow

client = TestClient(app)
AUTH = {"Authorization": "Bearer local-dev-token"}


class FakeModelClient:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    async def generate(self, messages):
        self.calls.append(messages)
        if not self.outputs:
            raise AssertionError("FakeModelClient: aucune sortie scriptée restante")
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake_model():
    def _make(outputs):
        fake = FakeModelClient(outputs)
        app.dependency_overrides[get_model_client] = lambda: fake
        return fake

    yield _make
    app.dependency_overrides.pop(get_model_client, None)


def tool_call(name, arguments):
    payload = {"name": name, "arguments": arguments}
    return "<tool_call>\n" + json.dumps(payload, ensure_ascii=False) + "\n</tool_call>"


def experience_args(title):
    return {
        "type": "internship",
        "title": title,
        "context": "Stage réalisé au sein du service informatique d'une organisation",
        "period": "Juin à août 2025",
        "personal_contribution": ["Assistance de premier niveau aux utilisateurs"],
        "tools_confirmed": ["Windows"],
        "outcomes_confirmed": ["Support quotidien des utilisateurs"],
        "candidate_confirmed": True,
    }


def test_chat_requires_auth():
    response = client.post("/v1/chat", json={"message": "Bonjour"})
    assert response.status_code == 401


def test_chat_plain_reply_and_history_format(fake_model):
    fake = fake_model(["Bonjour ! Comment puis-je vous aider ?", "Toujours là."])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Bonjour"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["reply"] == "Bonjour ! Comment puis-je vous aider ?"
    assert data["pending_action"] is None
    cid = data["conversation_id"]

    first_prompt = fake.calls[0]
    assert first_prompt[0] == {"role": "system", "content": AGENT_SYSTEM_PROMPT}
    assert first_prompt[1] == {"role": "user", "content": "Bonjour"}

    second = client.post(
        "/v1/chat", headers=AUTH,
        json={"message": "Suite", "conversation_id": cid},
    )
    assert second.status_code == 200
    roles = [m["role"] for m in fake.calls[1]]
    assert roles == ["system", "user", "assistant", "user"]
    assert fake.calls[1][2]["content"] == "Bonjour ! Comment puis-je vous aider ?"
    assert fake.calls[1][3]["content"] == "Suite"

    detail = client.get(f"/v1/conversations/{cid}", headers=AUTH)
    assert detail.status_code == 200
    visible = detail.json()["messages"]
    assert [m["role"] for m in visible] == ["user", "assistant", "user", "assistant"]
    assert visible[-1]["content"] == "Toujours là."


def test_conversations_list_contains_conversation(fake_model):
    fake_model(["OK"])
    created = client.post("/v1/chat", headers=AUTH, json={"message": "Titre de test"}).json()
    listing = client.get("/v1/conversations", headers=AUTH)
    assert listing.status_code == 200
    ids = [c["id"] for c in listing.json()["conversations"]]
    assert created["conversation_id"] in ids


def test_chat_readonly_tool_executes_and_formats_response(fake_model):
    fake = fake_model([
        tool_call("get_candidate_profile", {}),
        "Voici l'état de votre CV.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Montre-moi mon CV"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["reply"] == "Voici l'état de votre CV."
    assert data["tool_results"][0]["tool_name"] == "get_candidate_profile"

    second_prompt = fake.calls[1]
    assert [m["role"] for m in second_prompt] == ["system", "user", "assistant", "user"]
    assert "<tool_call>" in second_prompt[2]["content"]
    tool_response = second_prompt[3]["content"]
    assert tool_response.startswith("<tool_response>\nBrouillon chargé.")
    assert tool_response.endswith("</tool_response>")

    detail = client.get(f"/v1/conversations/{data['conversation_id']}", headers=AUTH).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert "<tool_call>" not in detail["messages"][-1]["content"]


def test_chat_sensitive_tool_requires_confirmation_and_executes(fake_model):
    title = "Stage orchestrateur confirmation"
    args = experience_args(title)
    before_experiences = client.get("/v1/cv/draft", headers=AUTH).json()["cv"].get("experiences", [])
    before = len(before_experiences)

    fake = fake_model([tool_call("add_cv_experience", args), "J'ai ajouté votre stage."])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Ajoute mon stage"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "awaiting_confirmation"
    assert data["reply"] is None
    pending = data["pending_action"]
    assert pending["tool_name"] == "add_cv_experience"
    assert pending["arguments"] == args
    assert "Stage orchestrateur confirmation" in pending["summary"]
    assert len(fake.calls) == 1

    mid = client.get("/v1/cv/draft", headers=AUTH).json()["cv"].get("experiences", [])
    assert len(mid) == before
    assert mid == before_experiences

    resolved = client.post(
        f"/v1/chat/{data['conversation_id']}/pending/{pending['id']}/resolve",
        headers=AUTH, json={"approve": True},
    )
    assert resolved.status_code == 200
    result = resolved.json()
    assert result["status"] == "completed"
    assert result["reply"] == "J'ai ajouté votre stage."
    assert result["tool_results"][0]["result"]["experience_ref"].startswith("exp_")
    assert "<tool_response>" in fake.calls[1][-1]["content"]
    assert "Expérience confirmée ajoutée. Référence backend : exp_" in fake.calls[1][-1]["content"]

    after = client.get("/v1/cv/draft", headers=AUTH).json()["cv"].get("experiences", [])
    assert len(after) == before + 1
    assert any(e.get("title") == title for e in after)

    again = client.post(
        f"/v1/chat/{data['conversation_id']}/pending/{pending['id']}/resolve",
        headers=AUTH, json={"approve": True},
    )
    assert again.status_code == 409


def test_chat_sensitive_tool_cancelled(fake_model):
    title = "Stage annulé"
    before = len(client.get("/v1/cv/draft", headers=AUTH).json()["cv"].get("experiences", []))
    fake = fake_model([
        tool_call("add_cv_experience", experience_args(title)),
        "Très bien, je ne l'ajoute pas.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Ajoute ce stage"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "awaiting_confirmation"
    pending = data["pending_action"]

    resolved = client.post(
        f"/v1/chat/{data['conversation_id']}/pending/{pending['id']}/resolve",
        headers=AUTH, json={"approve": False},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "completed"
    assert resolved.json()["reply"] == "Très bien, je ne l'ajoute pas."
    assert "annulé" in fake.calls[1][-1]["content"]

    after = client.get("/v1/cv/draft", headers=AUTH).json()["cv"].get("experiences", [])
    assert len(after) == before
    assert all(e.get("title") != title for e in after)


def test_chat_unknown_tool_is_returned_to_model(fake_model):
    fake = fake_model([
        tool_call("outil_inexistant", {}),
        "Je me suis trompé, je corrige.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Fais un truc"})
    assert response.status_code == 200
    assert response.json()["reply"] == "Je me suis trompé, je corrige."
    error_response = fake.calls[1][-1]["content"]
    assert "Outil inconnu : outil_inexistant" in error_response
    assert response.json()["tool_results"] == []


def test_chat_invalid_arguments_are_returned_to_model(fake_model):
    invalid = {"type": "internship", "title": "", "candidate_confirmed": True}
    fake = fake_model([
        tool_call("add_cv_experience", invalid),
        "J'ai besoin de plus d'informations.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Ajoute"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["pending_action"] is None
    assert "Erreur" in fake.calls[1][-1]["content"]


def test_chat_malformed_tool_call_is_returned_to_model(fake_model):
    fake = fake_model([
        '<tool_call>{"name": "add_cv_experience", "arguments": {oops}</tool_call>',
        "Désolé, je recommence correctement.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Ajoute"})
    assert response.status_code == 200
    assert response.json()["reply"] == "Désolé, je recommence correctement."
    assert "illisible" in fake.calls[1][-1]["content"]


def test_chat_client_action_is_surfaced(fake_model):
    fake_model([
        tool_call("request_profile_photo_upload", {"source": "gallery", "purpose": "cv_profile_photo"}),
        "Choisissez une photo.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Ajoute une photo"})
    assert response.status_code == 200
    data = response.json()
    assert data["client_actions"] == [
        {"type": "open_media_picker", "source": "gallery", "purpose": "cv_profile_photo"}
    ]


def test_chat_tool_error_after_confirmation_returns_to_model(fake_model):
    args = {"template_id": "classique", "preview_ref": "preview_inexistant", "confirmed_by_user": True}
    fake = fake_model([
        tool_call("export_cv_pdf", args),
        "Je n'ai pas trouvé cet aperçu, veuillez en générer un nouveau.",
    ])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Exporte mon CV"})
    data = response.json()
    assert data["status"] == "awaiting_confirmation"
    pending = data["pending_action"]

    resolved = client.post(
        f"/v1/chat/{data['conversation_id']}/pending/{pending['id']}/resolve",
        headers=AUTH, json={"approve": True},
    )
    assert resolved.status_code == 200
    result = resolved.json()
    assert result["status"] == "completed"
    assert result["reply"].startswith("Je n'ai pas trouvé")
    assert "error" in result["tool_results"][0]
    assert "Erreur" in fake.calls[1][-1]["content"]


def test_chat_tool_iteration_limit(fake_model):
    fake = fake_model([tool_call("get_candidate_profile", {}) for _ in range(10)])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Boucle"})
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert len(fake.calls) == 5
    assert "Je n'ai pas pu terminer" in response.json()["reply"]


def test_chat_model_unavailable_returns_503_without_persisting(fake_model):
    fake_model([ModelClientError("down")])
    before = len(client.get("/v1/conversations", headers=AUTH).json()["conversations"])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Bonjour"})
    assert response.status_code == 503
    after = len(client.get("/v1/conversations", headers=AUTH).json()["conversations"])
    assert after == before


def test_resolve_unknown_pending_returns_404(fake_model):
    fake_model(["OK"])
    created = client.post("/v1/chat", headers=AUTH, json={"message": "Salut"}).json()
    response = client.post(
        f"/v1/chat/{created['conversation_id']}/pending/pending_inconnu/resolve",
        headers=AUTH, json={"approve": True},
    )
    assert response.status_code == 404


def test_resolve_expired_pending_returns_409(fake_model):
    fake_model([tool_call("add_cv_experience", experience_args("Stage expiré"))])
    response = client.post("/v1/chat", headers=AUTH, json={"message": "Ajoute"})
    data = response.json()
    assert data["status"] == "awaiting_confirmation"
    pending_id = data["pending_action"]["id"]
    cid = data["conversation_id"]

    db = SessionLocal()
    try:
        pending = db.get(PendingAction, pending_id)
        pending.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    resolved = client.post(
        f"/v1/chat/{cid}/pending/{pending_id}/resolve",
        headers=AUTH, json={"approve": True},
    )
    assert resolved.status_code == 409
    assert "expiré" in resolved.json()["detail"]


def test_conversation_is_isolated_by_user(fake_model):
    fake_model(["Bonjour"])
    created = client.post("/v1/chat", headers=AUTH, json={"message": "Bonjour"}).json()
    cid = created["conversation_id"]

    app.dependency_overrides[get_current_user_id] = lambda: "other-user"
    try:
        assert client.get(f"/v1/conversations/{cid}", headers=AUTH).status_code == 404
        assert client.post(
            "/v1/chat", headers=AUTH,
            json={"message": "Suite", "conversation_id": cid},
        ).status_code == 404
        listing = client.get("/v1/conversations", headers=AUTH).json()["conversations"]
        assert all(item["id"] != cid for item in listing)
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


def test_pending_action_cannot_be_resolved_by_another_user(fake_model):
    fake_model([tool_call("add_cv_experience", experience_args("Stage autre utilisateur"))])
    created = client.post(
        "/v1/chat", headers=AUTH, json={"message": "Ajoute ce stage"},
    ).json()
    assert created["status"] == "awaiting_confirmation"
    cid = created["conversation_id"]
    pid = created["pending_action"]["id"]

    app.dependency_overrides[get_current_user_id] = lambda: "other-user"
    try:
        response = client.post(
            f"/v1/chat/{cid}/pending/{pid}/resolve",
            headers=AUTH, json={"approve": True},
        )
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)

    db = SessionLocal()
    try:
        assert db.get(PendingAction, pid).status == "pending"
    finally:
        db.close()


def test_pending_action_with_tampered_arguments_is_rejected(fake_model):
    title = "Stage hash altéré"
    fake_model([tool_call("add_cv_experience", experience_args(title))])
    created = client.post(
        "/v1/chat", headers=AUTH, json={"message": "Ajoute ce stage"},
    ).json()
    assert created["status"] == "awaiting_confirmation"
    cid = created["conversation_id"]
    pid = created["pending_action"]["id"]

    db = SessionLocal()
    try:
        pending = db.get(PendingAction, pid)
        pending.arguments = {**pending.arguments, "title": "Titre modifié hors API"}
        db.commit()
    finally:
        db.close()

    response = client.post(
        f"/v1/chat/{cid}/pending/{pid}/resolve",
        headers=AUTH, json={"approve": True},
    )
    assert response.status_code == 409
    assert "arguments" in response.json()["detail"]

    draft = client.get("/v1/cv/draft", headers=AUTH).json()["cv"]
    titles = [e.get("title") for e in draft.get("experiences", [])]
    assert "Titre modifié hors API" not in titles
    assert title not in titles
    db = SessionLocal()
    try:
        assert db.get(PendingAction, pid).status == "cancelled"
    finally:
        db.close()
