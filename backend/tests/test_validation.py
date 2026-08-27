import pytest

from tests.conftest import get_draft_patient

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_empty_content_rejected(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    resp = await amara_client.patch(f"/api/reports/{report_id}", json={"content": ""})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "422"


@pytest.mark.asyncio
async def test_oversized_content_rejected(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    resp = await amara_client.patch(f"/api/reports/{report_id}", json={"content": "x" * 10_001})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_missing_content_field_rejected(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]
    resp = await amara_client.patch(f"/api/reports/{report_id}", json={})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_body_is_validated(client):
    resp = await client.post("/api/auth/login", json={"username": ""})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_unhandled_error_never_leaks_stack_trace(amara_client, monkeypatch):
    from app.routers import patients as patients_router

    async def boom(*_args, **_kwargs):
        raise RuntimeError("something with a patient name in it")

    monkeypatch.setattr(patients_router, "list_patients_page", boom)

    resp = await amara_client.get("/api/patients")
    assert resp.status_code == 500
    assert resp.json() == {"error": {"code": "500", "message": "Internal server error"}}
