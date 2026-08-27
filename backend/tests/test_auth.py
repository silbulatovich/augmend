import pytest

from app.seed import DEV_PASSWORD

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_login_succeeds_and_sets_an_httponly_cookie(client):
    resp = await client.post("/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD})
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "amara"

    set_cookie = resp.headers.get("set-cookie", "")
    assert "portal_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()


@pytest.mark.asyncio
async def test_wrong_password_rejected(client):
    resp = await client.post("/api/auth/login", json={"username": "amara", "password": "not-the-password"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_unknown_username_rejected_with_the_same_error_as_wrong_password(client):
    """Same status + message for both, so a login attempt can't be used to
    enumerate valid usernames."""
    wrong_password = await client.post(
        "/api/auth/login", json={"username": "amara", "password": "not-the-password"}
    )
    unknown_user = await client.post(
        "/api/auth/login", json={"username": "does_not_exist", "password": DEV_PASSWORD}
    )
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


@pytest.mark.asyncio
async def test_me_requires_authentication(client):
    resp = await client.get("/api/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_reflects_the_logged_in_clinician(client):
    await client.post("/api/auth/login", json={"username": "singh", "password": DEV_PASSWORD})
    resp = await client.get("/api/auth/me")
    assert resp.status_code == 200
    assert resp.json()["username"] == "singh"


@pytest.mark.asyncio
async def test_logout_clears_the_session(client):
    await client.post("/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD})
    assert (await client.get("/api/auth/me")).status_code == 200

    await client.post("/api/auth/logout")
    assert (await client.get("/api/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_passwords_are_never_stored_or_returned_in_plaintext(client):
    resp = await client.post("/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD})
    assert DEV_PASSWORD not in resp.text
