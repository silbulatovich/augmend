import asyncio

import pytest
from httpx import AsyncClient

from app.seed import DEV_PASSWORD
from tests.conftest import get_draft_patient

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.asyncio
async def test_signoff_is_idempotent_on_repeat_calls(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]

    first = await amara_client.post(f"/api/reports/{report_id}/signoff")
    assert first.status_code == 200
    assert first.json()["status"] == "signed"
    assert first.json()["wasNoOp"] is False
    signed_at = first.json()["signedAt"]

    second = await amara_client.post(f"/api/reports/{report_id}/signoff")
    assert second.status_code == 200
    assert second.json()["wasNoOp"] is True
    # Retrying (double-click / network retry) must not produce a new signoff fact.
    assert second.json()["signedAt"] == signed_at
    assert second.json()["signedBy"] == first.json()["signedBy"]


@pytest.mark.asyncio
async def test_concurrent_signoff_requests_produce_exactly_one_transition(amara_client):
    report_id = (await get_draft_patient(amara_client))["reportId"]

    results = await asyncio.gather(
        *[amara_client.post(f"/api/reports/{report_id}/signoff") for _ in range(10)]
    )
    assert all(r.status_code == 200 for r in results)
    real_signoffs = [r for r in results if not r.json()["wasNoOp"]]
    no_ops = [r for r in results if r.json()["wasNoOp"]]
    # The row lock (SELECT ... FOR UPDATE) serializes these ten concurrent
    # requests; exactly one performs the real transition.
    assert len(real_signoffs) == 1
    assert len(no_ops) == 9
    assert len({r.json()["signedAt"] for r in results}) == 1


@pytest.mark.asyncio
async def test_signoff_publishes_exactly_one_sse_event_under_concurrent_retries(live_server):
    # live_server runs in a separate OS process with its own in-memory SSE
    # broker (see conftest.live_server's docstring — the broker is
    # deliberately process-local). Every actor in this test — the stream
    # subscriber and the client firing the signoffs — has to talk to that
    # *same* process, or the mutating requests would land on a broker the
    # subscriber was never connected to and no event would ever arrive.
    async with AsyncClient(base_url=live_server, timeout=10.0) as stream_client:
        await stream_client.post("/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD})
        report_id = (await get_draft_patient(stream_client))["reportId"]

        async with stream_client.stream("GET", "/api/stream") as response:
            await asyncio.sleep(0.1)  # let the subscription register

            async with AsyncClient(base_url=live_server, timeout=10.0) as mutator:
                await mutator.post(
                    "/api/auth/login", json={"username": "amara", "password": DEV_PASSWORD}
                )
                await asyncio.gather(
                    *[mutator.post(f"/api/reports/{report_id}/signoff") for _ in range(5)]
                )

            report_events = 0
            async for line in response.aiter_lines():
                if line.startswith("event: report"):
                    report_events += 1
                    break

    assert report_events == 1
