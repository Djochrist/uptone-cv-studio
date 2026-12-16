from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

import app.auth as auth

SUPABASE_URL = "https://example.supabase.co"
PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())


class FakeJwksClient:
    def __init__(self, key):
        self.key = key

    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=self.key)


def make_credentials(token):
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def make_token(private_key=PRIVATE_KEY, **overrides):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": "user-123",
        "aud": "authenticated",
        "iss": f"{SUPABASE_URL}/auth/v1",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    payload.update(overrides)
    return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": "test-key"})


@pytest.fixture
def supabase_auth(monkeypatch):
    monkeypatch.setattr(auth, "AUTH_MODE", "supabase")
    monkeypatch.setattr(auth, "SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setattr(auth, "SUPABASE_JWKS_URL", f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json")
    monkeypatch.setattr(auth, "SUPABASE_JWT_AUDIENCE", "authenticated")
    monkeypatch.setattr(auth, "_jwks_client", FakeJwksClient(PRIVATE_KEY.public_key()))


def test_supabase_jwt_via_jwks_returns_subject(supabase_auth):
    assert auth.get_current_user_id(make_credentials(make_token())) == "user-123"


def test_supabase_jwt_requires_bearer_credentials(supabase_auth):
    with pytest.raises(HTTPException) as exc:
        auth.get_current_user_id(None)
    assert exc.value.status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "anon"},
        {"iss": "https://evil.example/auth/v1"},
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        {"sub": ""},
    ],
)
def test_supabase_jwt_rejects_invalid_claims(supabase_auth, overrides):
    token = make_token(**overrides)
    with pytest.raises(HTTPException) as exc:
        auth.get_current_user_id(make_credentials(token))
    assert exc.value.status_code == 401


def test_supabase_jwt_rejects_wrong_key(supabase_auth):
    other_key = ec.generate_private_key(ec.SECP256R1())
    with pytest.raises(HTTPException) as exc:
        auth.get_current_user_id(make_credentials(make_token(private_key=other_key)))
    assert exc.value.status_code == 401


def test_supabase_jwt_rejects_hs256_token(supabase_auth):
    token = jwt.encode(
        {
            "sub": "user-123",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        "a" * 32,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        auth.get_current_user_id(make_credentials(token))
    assert exc.value.status_code == 401
