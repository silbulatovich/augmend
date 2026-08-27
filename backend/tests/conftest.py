import os

# Must happen before `app.db`/`app.main` are imported anywhere (including
# transitively) so the engine those modules build at import time points at
# the test database, never the dev one.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://portal:portal@localhost:5432/clinician_portal_test",
)
os.environ.setdefault("SERVICE_API_KEY", "dev-service-key-change-me")

import multiprocessing  # noqa: E402
import socket  # noqa: E402
import time  # noqa: E402
from io import BytesIO  # noqa: E402

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import AsyncSessionLocal, engine, init_db  # noqa: E402
from app.events import broker  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import DEV_PASSWORD, seed  # noqa: E402

_TABLES = ("report_addenda", "reports", "sessions", "patients", "clinicians")

# The async SQLAlchemy engine (app.db.engine) is a module-level singleton
# created once, at import time, and asyncpg connections are bound to the
# event loop that first used them. pytest-asyncio resolves each test's loop
# scope from its "asyncio" marker during collection (pytest_generate_tests),
# before a conftest hook like pytest_collection_modifyitems would get a
# chance to add one — too late to matter. So every test module sets this at
# import time instead: `pytestmark = SESSION_LOOP_SCOPE`. Left at the
# per-test default, a second test on a new loop reusing a pooled connection
# from the first corrupts the connection outright.
SESSION_LOOP_SCOPE = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(scope="session", autouse=True)
async def _schema():
    # Must run on the same session-scoped loop as everything else (see
    # pytest_collection_modifyitems above) — asyncpg connections are bound
    # to the loop that first used them, and app.db.engine is a
    # module-level singleton, so an `asyncio.run()`-created throwaway loop
    # here would poison the pool for every test that follows.
    await init_db()


@pytest.fixture(autouse=True)
async def reset_state():
    async with AsyncSessionLocal() as db:
        for table in _TABLES:
            await db.execute(text(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE"))
        await db.commit()
        await seed(db)
    broker.reset()
    yield


async def _login(ac: AsyncClient, username: str) -> None:
    resp = await ac.post("/api/auth/login", json={"username": username, "password": DEV_PASSWORD})
    assert resp.status_code == 200, resp.text


@pytest.fixture
async def client():
    """Unauthenticated client — for the login flow itself and for
    asserting that unauthenticated requests are rejected."""
    # raise_app_exceptions=False: a real HTTP client never raises a Python
    # exception because the server returned 5xx — it hands back a Response.
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test", timeout=5.0) as ac:
        yield ac


async def _authed_client(username: str):
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test", timeout=5.0) as ac:
        await _login(ac, username)
        yield ac


@pytest.fixture
async def amara_client():
    async for ac in _authed_client("amara"):
        yield ac


@pytest.fixture
async def singh_client():
    async for ac in _authed_client("singh"):
        yield ac


_LIVE_SERVER_PORT = 8811


def _run_live_server(port: int) -> None:
    # Imported inside the child process (spawn context: a fresh
    # interpreter, no inherited asyncio/SQLAlchemy state from the parent)
    # rather than at module scope, so importing this conftest doesn't
    # require uvicorn to already be configured for the parent's own loop.
    import uvicorn

    from app.main import app as live_app

    uvicorn.run(live_app, host="127.0.0.1", port=port, log_level="warning")


@pytest.fixture
def live_server(reset_state):
    """A real uvicorn server in a *separate OS process* on a real TCP
    socket — see the SSE tests for why a real socket is needed at all:
    httpx.ASGITransport buffers an entire response before returning
    control to the caller, so it can't exercise an endpoint that streams
    forever.

    Why a separate process rather than `asyncio.create_task` on the test's
    own loop (the more obvious approach, tried first): pytest-asyncio runs
    every fixture step and the test body as its own separate
    `loop.run_until_complete()` call, even when they all share one
    session-scoped loop object. A background server task's socket-accept
    callback, left registered while the loop is stopped between those
    calls, doesn't get serviced promptly on resume — reproducible as a
    login request taking 10+ seconds to complete against an in-process
    server, while the exact same request against a subprocess server
    (or the whole thing run outside pytest via plain `asyncio.run`) takes
    ~300ms. A subprocess sidesteps the shared-loop question entirely: the
    server runs its own independent loop, and the test only ever talks to
    it over a real socket.

    Depends explicitly on `reset_state` so seeded data exists before this
    process's own startup (which also calls `seed`, a no-op once data
    already exists) begins serving requests.
    """
    ctx = multiprocessing.get_context("spawn")
    proc = ctx.Process(target=_run_live_server, args=(_LIVE_SERVER_PORT,), daemon=True)
    proc.start()

    deadline = time.monotonic() + 10
    up = False
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", _LIVE_SERVER_PORT), timeout=0.2):
                up = True
                break
        except OSError:
            time.sleep(0.05)
    if not up:
        proc.terminate()
        raise RuntimeError("live_server did not start listening in time")

    try:
        yield f"http://127.0.0.1:{_LIVE_SERVER_PORT}"
    finally:
        proc.terminate()
        proc.join(timeout=5)


SERVICE_HEADERS = {"X-Service-Key": "dev-service-key-change-me"}


async def get_patients(ac: AsyncClient, page: int = 1, page_size: int = 100) -> list[dict]:
    resp = await ac.get(f"/api/patients?page={page}&pageSize={page_size}")
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


async def get_draft_patient(ac: AsyncClient) -> dict:
    """A patient whose report is still in draft. Seed data randomly
    pre-signs ~30% of reports (so the demo UI has something to look at
    besides an all-draft roster) — a test that just grabs items[0] would
    be at the mercy of that randomness. This picks deterministically for
    what the test actually needs instead."""
    patients = await get_patients(ac)
    return next(p for p in patients if p["reportStatus"] == "draft")


def pdf_text(pdf_bytes: bytes) -> str:
    """Extracts readable text from a generated PDF for assertions.

    Not a raw `b"..." in pdf_bytes` substring check: the PDF embeds a
    Unicode TTF font (app/pdf.py), and fpdf2 encodes text against an
    embedded font as glyph indices, not literal ASCII bytes — a
    byte-level substring check silently stops matching real text the
    moment the font pipeline changes at all, even though the PDF still
    renders correctly. Going through a real PDF text extractor is what
    actually verifies "is this text visibly in the document."
    """
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() for page in reader.pages)
