import asyncio

import pytest
from httpx import AsyncClient

from app.seed import DEV_PASSWORD
from tests.conftest import SERVICE_HEADERS, get_patients

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_phase_update_requires_service_key(amara_client):
    session_id = (await get_patients(amara_client))[0]["sessionId"]
    resp = await amara_client.post(f"/api/sessions/{session_id}/phase", json={"phase": "finished"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_clinician_cookie_does_not_substitute_for_the_service_key(amara_client):
    session_id = (await get_patients(amara_client))[0]["sessionId"]
    # amara_client is a fully authenticated clinician session — that must
    # not be enough to call the M2M endpoint.
    resp = await amara_client.post(f"/api/sessions/{session_id}/phase", json={"phase": "finished"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_wrong_service_key_rejected(amara_client):
    session_id = (await get_patients(amara_client))[0]["sessionId"]
    resp = await amara_client.post(
        f"/api/sessions/{session_id}/phase",
        json={"phase": "finished"},
        headers={"X-Service-Key": "not-the-real-key"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_valid_phase_update_accepted_and_reflected_in_roster(amara_client):
    patient = (await get_patients(amara_client))[0]
    resp = await amara_client.post(
        f"/api/sessions/{patient['sessionId']}/phase", json={"phase": "finished"}, headers=SERVICE_HEADERS
    )
    assert resp.status_code == 200
    assert resp.json()["phase"] == "finished"

    roster = await get_patients(amara_client)
    updated = next(p for p in roster if p["id"] == patient["id"])
    assert updated["sessionStatus"] == "finished"


@pytest.mark.asyncio
async def test_phase_update_pushes_event_only_to_owning_clinician(live_server):
    # live_server is a separate OS process with its own in-memory SSE
    # broker (see conftest.live_server's docstring). Both the subscriber
    # and whoever triggers the mutation need to be talking to *this*
    # process — mixing in a parent-process client here would make the
    # event undeliverable regardless of ownership, which would make this
    # test pass for the wrong reason.
    #
    # SSE_HEARTBEAT_SECONDS can't be monkeypatched here either, for the
    # same cross-process reason, so this waits out a real (default, 15s)
    # heartbeat rather than a shrunk one — hence the generous timeout.
    async with AsyncClient(base_url=live_server, timeout=20.0) as amara_live:
        await amara_live.post("/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD})
        session_id = (await get_patients(amara_live))[0]["sessionId"]  # belongs to amara, not singh

        async with AsyncClient(base_url=live_server, timeout=20.0) as singh_live:
            await singh_live.post(
                "/api/auth/login", json={"username": "singh", "password": DEV_PASSWORD}
            )
            async with singh_live.stream("GET", "/api/stream") as singh_stream:
                await asyncio.sleep(0.1)
                await amara_live.post(
                    f"/api/sessions/{session_id}/phase",
                    json={"phase": "finished"},
                    headers=SERVICE_HEADERS,
                )

                got_phase_event = False
                async for line in singh_stream.aiter_lines():
                    if line.startswith("event: phase"):
                        got_phase_event = True
                        break
                    if line.startswith(": heartbeat"):
                        # Nothing arrived for singh before the heartbeat
                        # fired — this is the absence we're asserting on.
                        break
                assert got_phase_event is False


@pytest.mark.asyncio
async def test_invalid_phase_value_rejected_with_422(amara_client):
    session_id = (await get_patients(amara_client))[0]["sessionId"]
    resp = await amara_client.post(
        f"/api/sessions/{session_id}/phase",
        json={"phase": "not_a_real_status"},
        headers=SERVICE_HEADERS,
    )
    assert resp.status_code == 422
    assert "error" in resp.json()


@pytest.mark.asyncio
async def test_unknown_session_returns_404(amara_client):
    resp = await amara_client.post(
        "/api/sessions/sess_does_not_exist/phase", json={"phase": "finished"}, headers=SERVICE_HEADERS
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_suspension_reason_is_persisted_and_surfaced_on_the_report(amara_client):
    patient = (await get_patients(amara_client))[0]
    resp = await amara_client.post(
        f"/api/sessions/{patient['sessionId']}/phase",
        json={"phase": "suspended", "reason": "Connectivity issues on the patient's end"},
        headers=SERVICE_HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["reason"] == "Connectivity issues on the patient's end"

    report = await amara_client.get(f"/api/reports/{patient['reportId']}")
    assert report.json()["sessionStatus"] == "suspended"
    assert report.json()["sessionSuspensionReason"] == "Connectivity issues on the patient's end"


@pytest.mark.asyncio
async def test_suspension_reason_is_optional(amara_client):
    patient = (await get_patients(amara_client))[0]
    resp = await amara_client.post(
        f"/api/sessions/{patient['sessionId']}/phase", json={"phase": "suspended"}, headers=SERVICE_HEADERS
    )
    assert resp.status_code == 200
    assert resp.json()["reason"] is None


@pytest.mark.asyncio
async def test_suspension_reason_is_cleared_once_the_session_moves_on(amara_client):
    patient = (await get_patients(amara_client))[0]
    await amara_client.post(
        f"/api/sessions/{patient['sessionId']}/phase",
        json={"phase": "suspended", "reason": "Technical difficulties"},
        headers=SERVICE_HEADERS,
    )
    await amara_client.post(
        f"/api/sessions/{patient['sessionId']}/phase", json={"phase": "in_progress"}, headers=SERVICE_HEADERS
    )

    report = await amara_client.get(f"/api/reports/{patient['reportId']}")
    assert report.json()["sessionStatus"] == "in_progress"
    assert report.json()["sessionSuspensionReason"] is None
