import asyncio
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app import config
from app.auth import get_current_clinician
from app.events import broker
from app.models import Clinician

router = APIRouter()


@router.get("/api/stream")
async def stream(
    request: Request,
    clinician: Clinician = Depends(get_current_clinician),
) -> StreamingResponse:
    queue = await broker.subscribe(clinician.id)

    last_event_id_header = request.headers.get("last-event-id")
    replay: list = []
    if last_event_id_header is not None:
        try:
            last_id = int(last_event_id_header)
            replay = await broker.replay_since(clinician.id, last_id)
        except ValueError:
            replay = []

    async def generator() -> AsyncGenerator[str, None]:
        try:
            # Ask the browser's built-in reconnect logic to retry quickly;
            # combined with Last-Event-ID replay above, a drop of a few
            # seconds is invisible to the roster.
            yield "retry: 2000\n\n"
            for event in replay:
                yield event.format()
            while True:
                if await request.is_disconnected():
                    break
                try:
                    # Read dynamically (not a module-level constant) so tests
                    # can shrink the interval instead of waiting real seconds.
                    event = await asyncio.wait_for(queue.get(), timeout=config.SSE_HEARTBEAT_SECONDS)
                    yield event.format()
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            await broker.unsubscribe(clinician.id, queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
