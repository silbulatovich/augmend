import asyncio

import pytest
from httpx import AsyncClient

from app.seed import DEV_PASSWORD
from tests.conftest import SERVICE_HEADERS, get_patients

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_reconnect_with_last_event_id_replays_missed_events(live_server):
    # Everything here — the session lookup, both M2M phase calls, and the
    # SSE stream — goes through the same live_server client. live_server
    # runs in its own OS process with its own in-memory SSE broker (see
    # conftest.live_server's docstring); a phase update fired from the
    # parent process's client would publish to a broker this stream was
    # never connected to.
    async with AsyncClient(base_url=live_server, timeout=10.0) as stream_client:
        await stream_client.post("/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD})
        session_id = (await get_patients(stream_client))[0]["sessionId"]

        event_id = None
        async with stream_client.stream("GET", "/api/stream") as first:
            await asyncio.sleep(0.1)
            await stream_client.post(
                f"/api/sessions/{session_id}/phase", json={"phase": "finished"}, headers=SERVICE_HEADERS
            )
            async for line in first.aiter_lines():
                if line.startswith("id: "):
                    event_id = line.removeprefix("id: ").strip()
                if line.startswith("event: phase"):
                    break

        assert event_id is not None

        # A second phase change happens while the client is disconnected
        # (the `async with` above already closed the first connection).
        await stream_client.post(
            f"/api/sessions/{session_id}/phase", json={"phase": "suspended"}, headers=SERVICE_HEADERS
        )

        reconnect_headers = {"Last-Event-ID": event_id}
        async with stream_client.stream("GET", "/api/stream", headers=reconnect_headers) as second:
            found_suspended = False
            async for line in second.aiter_lines():
                if "suspended" in line:
                    found_suspended = True
                    break
        assert found_suspended


@pytest.mark.asyncio
async def test_stream_requires_authentication(client):
    resp = await client.get("/api/stream")
    assert resp.status_code == 401
