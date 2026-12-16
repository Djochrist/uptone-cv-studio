import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development").lower()
if APP_ENV == "prod":
    APP_ENV = "production"
AUTH_MODE = os.getenv("AUTH_MODE", "demo").lower()
if AUTH_MODE not in {"demo", "supabase"}:
    raise RuntimeError("AUTH_MODE doit être 'demo' ou 'supabase'.")
if APP_ENV == "production" and AUTH_MODE == "demo":
    raise RuntimeError(
        "AUTH_MODE=demo est interdit en production (APP_ENV=production) : "
        "configurez AUTH_MODE=supabase."
    )
DEV_BEARER_TOKEN = os.getenv("DEV_BEARER_TOKEN", "local-dev-token")
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_JWKS_URL = os.getenv("SUPABASE_JWKS_URL", "") or (
    f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json" if SUPABASE_URL else ""
)
SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")
SUPABASE_JWT_AUDIENCE = os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./storage/ai_cv_studio.db")
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", "./storage")).resolve()
ASSET_DIR = STORAGE_DIR / "assets"
PREVIEW_DIR = STORAGE_DIR / "previews"
EXPORT_DIR = STORAGE_DIR / "exports"
MAX_PHOTO_MB = int(os.getenv("MAX_PHOTO_MB", "8"))
MAX_OFFER_CHARS = int(os.getenv("MAX_OFFER_CHARS", "30000"))
PREVIEW_TTL_HOURS = int(os.getenv("PREVIEW_TTL_HOURS", "24"))

CORS_ORIGINS = [
    x.strip() for x in os.getenv(
        "CORS_ORIGINS", "http://localhost:8081,http://localhost:19006"
    ).split(",") if x.strip()
]

# Orchestrateur agent (modèle derrière une API compatible OpenAI, ex. vLLM + LoRA).
MODEL_API_BASE = os.getenv("MODEL_API_BASE", "http://localhost:8001/v1").rstrip("/")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_NAME = os.getenv("MODEL_NAME", "uptone-tool-sft-v3")
MODEL_TIMEOUT_SECONDS = float(os.getenv("MODEL_TIMEOUT_SECONDS", "90"))
MODEL_MAX_TOKENS = int(os.getenv("MODEL_MAX_TOKENS", "512"))
AGENT_MAX_TOOL_ITERATIONS = int(os.getenv("AGENT_MAX_TOOL_ITERATIONS", "5"))
AGENT_MAX_HISTORY_MESSAGES = int(os.getenv("AGENT_MAX_HISTORY_MESSAGES", "24"))
AGENT_PENDING_TTL_MINUTES = int(os.getenv("AGENT_PENDING_TTL_MINUTES", "10"))

for directory in (STORAGE_DIR, ASSET_DIR, PREVIEW_DIR, EXPORT_DIR):
    directory.mkdir(parents=True, exist_ok=True)
