from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import PyJWKClient
from app.config import (
    AUTH_MODE, DEV_BEARER_TOKEN, SUPABASE_JWKS_URL,
    SUPABASE_JWT_SECRET, SUPABASE_JWT_AUDIENCE, SUPABASE_URL
)

bearer = HTTPBearer(auto_error=False)
_jwks_client = None

def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
) -> str:
    global _jwks_client
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentification Bearer requise.")

    token = credentials.credentials

    if AUTH_MODE == "demo":
        if DEV_BEARER_TOKEN and token == DEV_BEARER_TOKEN:
            return "local-demo-user"
        raise HTTPException(status_code=401, detail="Jeton de développement invalide.")

    if AUTH_MODE != "supabase":
        raise HTTPException(status_code=500, detail="AUTH_MODE doit être demo ou supabase.")

    try:
        if SUPABASE_JWKS_URL:
            if _jwks_client is None:
                _jwks_client = PyJWKClient(SUPABASE_JWKS_URL, cache_keys=True)
            signing_key = _jwks_client.get_signing_key_from_jwt(token).key
            algorithms = ["ES256", "RS256"]
            payload = jwt.decode(
                token, signing_key, algorithms=algorithms,
                audience=SUPABASE_JWT_AUDIENCE,
                issuer=f"{SUPABASE_URL}/auth/v1" if SUPABASE_URL else None,
            )
        elif SUPABASE_JWT_SECRET:
            payload = jwt.decode(
                token, SUPABASE_JWT_SECRET, algorithms=["HS256"],
                audience=SUPABASE_JWT_AUDIENCE,
                issuer=f"{SUPABASE_URL}/auth/v1" if SUPABASE_URL else None,
            )
        else:
            raise HTTPException(
                status_code=500,
                detail="Configurez SUPABASE_JWKS_URL ou SUPABASE_JWT_SECRET."
            )
        user_id = payload.get("sub")
        if not isinstance(user_id, str) or not user_id:
            raise ValueError("JWT sans sujet.")
        return user_id
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Jeton Supabase invalide ou expiré.")
