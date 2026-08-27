import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import CORS_ORIGINS
from app.db import AsyncSessionLocal, init_db
from app.routers import auth, patients, reports, sessions, stream
from app.seed import seed

logger = logging.getLogger("clinician_portal")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as db:
        await seed(db)
    yield


app = FastAPI(title="Clinician Portal API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    # Required for the httpOnly session cookie to be sent/received on
    # cross-origin requests from the Vite dev server (different port =
    # different origin even though it's the same site).
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["X-Service-Key", "Content-Type", "Last-Event-ID"],
)

app.include_router(auth.router)
app.include_router(patients.router)
app.include_router(reports.router)
app.include_router(sessions.router)
app.include_router(stream.router)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": str(exc.status_code), "message": exc.detail}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Boundary validation failures are client errors, and they must reach
    # the UI structured (not a raw 500), but the body/content that failed
    # validation is never echoed back or logged — it may contain PHI.
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "422",
                "message": "Request failed validation",
                "fields": [".".join(str(p) for p in e["loc"]) for e in exc.errors()],
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # No silent catches, and no stack trace or exception text — which could
    # embed request data — ever reaches the client or the log line itself.
    logger.exception("unhandled_error path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "500", "message": "Internal server error"}},
    )


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
