"""Logging helpers that make the PHI rule structural rather than a habit.

Rule: transcript/report text, and patientId + sessionId *together*, are PHI
and must never be logged. `safe_log` takes an explicit allowlist of fields
instead of a free-form message so a future call site can't accidentally
interpolate report content or an (patientId, sessionId) pair into a log
line. If you need to log both a patient and a session, log the patient's
*clinician* and a report/session id alone, not the pair.
"""

import logging

logger = logging.getLogger("clinician_portal")
logging.basicConfig(level=logging.INFO)

_ALLOWED_KEYS = {
    "event",
    "clinician_id",
    "report_id",
    "session_id",
    "addendum_id",
    "status",
    "no_op",
    "page",
    "path",
    "method",
    "http_status",
    "duration_ms",
}


def safe_log(event: str, **fields: object) -> None:
    unknown = set(fields) - _ALLOWED_KEYS
    if unknown:
        raise ValueError(f"refusing to log unallowlisted fields: {unknown}")
    if "patient_id" in fields and "session_id" in fields:
        raise ValueError("refusing to log patientId and sessionId together (PHI)")
    payload = " ".join(f"{k}={v!r}" for k, v in sorted(fields.items()))
    logger.info("%s %s", event, payload)
