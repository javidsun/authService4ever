"""API contracts with a disposable SQLite database and ephemeral signing keys."""
import secrets

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jose import jwt


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    root = tmp_path_factory.mktemp("auth")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = root / "private.pem"
    public = root / "public.pem"
    private.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    with pytest.MonkeyPatch.context() as env:
        env.chdir(root)
        env.setenv("PRIVATE_KEY_PATH", str(private))
        env.setenv("PUBLIC_KEY_PATH", str(public))
        env.setenv("JWT_ALG", "RS256")
        env.setenv("DB_URL", "sqlite:///" + str(root / "test.db"))
        from app.main import app
        from app.db import engine
        from app.db_base import Base

        Base.metadata.create_all(engine)
        try:
            with TestClient(app) as session:
                yield session
        finally:
            engine.dispose()
            private.unlink()
            public.unlink()


@pytest.fixture
def account(client):
    data = {"email": secrets.token_hex(8) + "@example.com",
            "password": secrets.token_urlsafe(24)}
    response = client.post("/auth/register", json=data)
    assert response.status_code == 201
    assert response.json()["email"] == data["email"]
    return data


def login(client, account):
    response = client.post("/auth/login", json=account)
    assert response.status_code == 200
    return response.json()


def bearer(value):
    return {"Authorization": "Bearer " + value}


def refresh(client, pair):
    return client.post("/auth/refresh", headers=bearer(pair["refresh_token"]))


def test_register_and_login(client, account):
    pair = login(client, account)
    me = client.get("/auth/me", headers=bearer(pair["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == account["email"]
    assert client.post("/auth/register", json=account).status_code == 409


def test_refresh_rotates_and_rejects_reuse(client, account):
    original = login(client, account)
    rotated = refresh(client, original)
    assert rotated.status_code == 200
    assert refresh(client, original).status_code == 401
    assert refresh(client, rotated.json()).status_code == 200


def test_logout_all_devices(client, account):
    first, second = login(client, account), login(client, account)
    result = client.post("/auth/logout-all", headers=bearer(first["access_token"]))
    assert result.status_code == 204
    for pair in (first, second):
        assert refresh(client, pair).status_code == 401


def test_jwks_verifies_access_token(client, account):
    result = client.get("/auth/.well-known/jwks.json")
    assert result.status_code == 200
    key, = result.json()["keys"]
    assert (key["kty"], key["alg"], key["use"]) == ("RSA", "RS256", "sig")
    serialization.load_pem_public_key(key["pem"].encode())
    pair = login(client, account)
    claims = jwt.decode(pair["access_token"], key["pem"], algorithms=["RS256"])
    assert claims["type"] == "access"
