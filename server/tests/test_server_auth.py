from __future__ import annotations

from datetime import datetime, timezone

from server.app.security import TokenSigner, hash_password, verify_password
from server.tests.conftest import PASSWORD, auth, signup


def test_password_hash_roundtrip_and_salted():
    h1, h2 = hash_password("pw-12345678"), hash_password("pw-12345678")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert verify_password("pw-12345678", h1)
    assert not verify_password("wrong-password", h1)
    assert not verify_password("x", "garbage")


def test_signup_login_me(client):
    r = signup(client, email="  Sam@Example.com ")
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "sam@example.com"
    assert body["user"]["plan"] == "free" and body["user"]["plan_source"] == "free"
    assert "password" not in str(body["user"]).lower()

    r = client.post("/api/v1/auth/login", json={"email": "SAM@example.com", "password": PASSWORD})
    assert r.status_code == 200
    token = r.json()["token"]
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["display_name"] == "Sam"


def test_login_bad_credentials(client):
    signup(client)
    r = client.post("/api/v1/auth/login", json={"email": "sam@example.com", "password": "nope-nope"})
    assert r.status_code == 401 and isinstance(r.json()["detail"], str)
    r = client.post("/api/v1/auth/login", json={"email": "who@example.com", "password": PASSWORD})
    assert r.status_code == 401


def test_duplicate_email_409(client):
    assert signup(client).status_code == 201
    assert signup(client, email="SAM@example.com").status_code == 409


def test_age_gate(client):
    year = datetime.now(timezone.utc).year
    r = signup(client, birth_year=year - 12)
    assert r.status_code == 422
    assert r.json()["detail"] == "You must be 13 or older to join the beta."
    assert signup(client, email="ok@example.com", birth_year=year - 13).status_code == 201


def test_consent_and_password_required(client):
    r = signup(client, consent_analysis=False)
    assert r.status_code == 422 and "consent" in r.json()["detail"].lower()
    r = client.post(
        "/api/v1/auth/signup",
        json={"email": "x@example.com", "password": "short", "display_name": "X",
              "birth_year": 2000, "consent_analysis": True},
    )
    assert r.status_code == 422 and "8" in r.json()["detail"]
    r = client.post("/api/v1/auth/signup", json={"email": "x@example.com"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_auth_required_and_bad_token(client):
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert client.get("/api/v1/sessions").status_code == 401
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/meta/plans").status_code == 200


def test_token_expiry_and_media_scope():
    signer = TokenSigner("k", auth_ttl_s=-1, media_ttl_s=60)
    assert signer.read_auth_token(signer.auth_token("u1")) is None  # expired
    t = signer.media_token("u1", "s1")
    assert signer.read_media_token(t, "s1") == "u1"
    assert signer.read_media_token(t, "s2") is None
    # An auth token is not a media token and vice versa.
    assert signer.read_media_token(signer.auth_token("u1"), "s1") is None
    assert TokenSigner("k", 60, 60).read_auth_token(t) is None


def test_patch_me(client):
    h = auth(client)
    r = client.patch("/api/v1/me", headers=h, json={"display_name": "Sammy", "consent_training": True})
    assert r.status_code == 200
    assert r.json()["display_name"] == "Sammy" and r.json()["consent_training"] is True


def test_events(client):
    h = auth(client)
    assert client.post("/api/v1/events", headers=h, json={"name": "app_open", "props": {"v": 1}}).status_code == 204
    assert client.post("/api/v1/events", headers=h, json={"name": "hack"}).status_code == 422
    assert client.post("/api/v1/events", json={"name": "app_open"}).status_code == 401
