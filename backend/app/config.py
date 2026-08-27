import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://portal:portal@localhost:5432/clinician_portal",
)

# Shared secret for the machine-to-machine callback (POST /api/sessions/{id}/phase).
# This is a *different* trust boundary from clinician auth: it authenticates a
# backend service, not a browser session, so it must never accept a clinician
# cookie as a substitute.
SERVICE_API_KEY = os.environ.get("SERVICE_API_KEY", "dev-service-key-change-me")

CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

# --- Clinician auth (JWT in an httpOnly cookie) ---
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-jwt-secret-change-me-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.environ.get("JWT_EXPIRE_MINUTES", "480"))  # 8h shift
SESSION_COOKIE_NAME = "portal_session"
# Secure=True requires HTTPS; local dev runs on plain http://localhost.
# A real deployment behind TLS must set COOKIE_SECURE=true.
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"

# How often to send an SSE heartbeat comment, in seconds. Keeps idle proxies/load
# balancers from killing the connection and gives the client a liveness signal.
SSE_HEARTBEAT_SECONDS = float(os.environ.get("SSE_HEARTBEAT_SECONDS", "15"))

# Bounded per-clinician replay buffer so a brief SSE drop doesn't lose events.
SSE_HISTORY_SIZE = int(os.environ.get("SSE_HISTORY_SIZE", "200"))
