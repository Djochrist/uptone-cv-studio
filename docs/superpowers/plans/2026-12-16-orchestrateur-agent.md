# Orchestrateur agent — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (méthode native choisie par l'utilisateur). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** Ajouter au backend FastAPI une boucle agent fiable (chat → outil validé → exécution → réponse) avec confirmations serveur et persistance des conversations.

**Architecture :** Le backend FastAPI héberge l'orchestrateur ; le modèle Qwen3-4B LoRA est appelé derrière une API compatible OpenAI (vLLM ou serveur factice). Format texte appris : `<tool_call>` dans `assistant`, `<tool_response>` dans `user`.

**Tech Stack :** Python 3.11+, FastAPI, SQLAlchemy, httpx, pytest, jsonschema.

**Spec :** `docs/superpowers/specs/2026-12-16-orchestrateur-agent-design.md`

## Global Constraints

- Ne jamais passer `tools=` au modèle ; reproduire le format texte d'entraînement.
- Prompt système principal du dataset (408 caractères).
- Toujours revalider les arguments avec `validate_tool_args` avant exécution.
- Outils à confirmation : `POLICY[tool]["requires_candidate_confirmation"]` ou `update_cv_experience`.
- `pending_actions` à usage unique, atomiques, TTL 10 min par défaut.
- Aucune régression sur les tests existants.

## Review Focus

- Message modèle contenant `<tool_call>` avec JSON malformé : ne pas planter, renvoyer une erreur au modèle.
- Double clic sur confirmation : une seule exécution (UPDATE conditionnel).
- Confirmation expirée ou appartenant à un autre utilisateur : 409/404, aucune exécution.
- Outil en erreur après confirmation (ex. photo changée) : l'erreur revient au modèle, pas de 500.
- Conversation longue : historique borné, ne commence pas par une réponse d'outil.

---

### Task 1 : Configuration + modèles de données

**Files:**
- Modify: `ai_cv_studio_backend/app/config.py`, `ai_cv_studio_backend/app/models.py`, `ai_cv_studio_backend/.env.example`

**Interfaces:**
- Produces: constantes `MODEL_API_BASE`, `MODEL_API_KEY`, `MODEL_NAME`, `MODEL_TIMEOUT_SECONDS`, `MODEL_MAX_TOKENS`, `AGENT_MAX_TOOL_ITERATIONS`, `AGENT_MAX_HISTORY_MESSAGES`, `AGENT_PENDING_TTL_MINUTES`.
- Produces: modèles ORM `Conversation`, `ChatMessage`, `PendingAction`.

- [ ] Ajouter les constantes dans `config.py` + `.env.example`.
- [ ] Ajouter les trois modèles dans `models.py` (`create_all` les crée au démarrage).
- [ ] Vérifier que l'import de `app.main` crée les tables.

### Task 2 : Prompt, parsing, formatage

**Files:**
- Create: `ai_cv_studio_backend/app/agent_prompt.py`
- Test: `ai_cv_studio_backend/tests/test_agent_prompt.py`

**Interfaces:**
- `AGENT_SYSTEM_PROMPT: str`
- `clean_model_text(text: str) -> str`
- `parse_tool_call(text: str) -> tuple[bool, dict | None]` : `(balise_présente, {name, arguments}|None)`
- `build_model_messages(history, max_messages: int) -> list[dict]`
- `format_tool_result(tool_name: str, result: dict) -> str`
- `summarize_pending_action(tool_name: str, arguments: dict) -> str`
- `format_tool_error(detail) -> str`

- [ ] Tests : prompt exact 408 chars ; parsing appel valide/illisible/absent ; conversion `tool` → `user` `<tool_response>` ; troncature historique ; phrases de résultat par outil.
- [ ] Implémenter le module, lancer les tests.

### Task 3 : Client modèle

**Files:**
- Create: `ai_cv_studio_backend/app/model_client.py`
- Test: via Task 4 (client factice) + test unitaire de payload éventuel.

**Interfaces:**
- `class ModelClientError(RuntimeError)`
- `class ModelClient` (Protocol) : `async def generate(self, messages: list[dict]) -> str`
- `class OpenAIModelClient(ModelClient)` : POST `{MODEL_API_BASE}/chat/completions`
- `get_model_client() -> ModelClient` (dépendance FastAPI remplaçable).

- [ ] Implémenter httpx.AsyncClient, timeout, erreurs → `ModelClientError`.
- [ ] Gérer Authorization si `MODEL_API_KEY`.

### Task 4 : Orchestrateur + API

**Files:**
- Create: `ai_cv_studio_backend/app/orchestrator.py`
- Modify: `ai_cv_studio_backend/app/main.py`
- Test: `ai_cv_studio_backend/tests/test_orchestrator.py`

**Interfaces:**
- `async def chat_turn(db, user_id, conversation_id: str | None, message: str, model_client: ModelClient) -> dict`
- `async def resolve_pending_action(db, user_id, conversation_id: str, pending_id: str, approve: bool, model_client: ModelClient) -> dict`
- `list_conversations(db, user_id) -> list[dict]`
- `get_conversation(db, user_id, conversation_id) -> dict`
- Routes : `POST /v1/chat`, `POST /v1/chat/{cid}/pending/{pid}/resolve`, `GET /v1/conversations`, `GET /v1/conversations/{cid}`.

- [ ] Écrire les tests (fake model client, dependency_overrides) : texte simple, outil non sensible, confirmation + approve/cancel, double resolve 409, args invalides, outil inconnu, JSON illisible, client_action, liste/détail conversations, auth requise.
- [ ] Implémenter la boucle et les routes.
- [ ] Lancer `pytest -q` (tous les tests, anciens inclus).

### Task 5 : Mock model server + docs

**Files:**
- Create: `ai_cv_studio_backend/scripts/mock_model_server.py`
- Modify: `ai_cv_studio_backend/README.md`

- [ ] Serveur FastAPI factice `/v1/chat/completions` (scénarios : texte, profil, ajout d'expérience).
- [ ] Documentation orchestrateur (env, endpoints, lancement mock).
- [ ] Test manuel rapide : lancer mock + backend, faire un POST /v1/chat.
- [ ] Commit + push.
