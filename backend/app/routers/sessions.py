from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_service_key
from app.db import get_db
from app.events import broker
from app.logging_utils import safe_log
from app.repository import get_session_owned_by_id
from app.schemas import PhaseUpdateAck, PhaseUpdateIn

router = APIRouter()


@router.post(
    "/api/sessions/{session_id}/phase",
    response_model=PhaseUpdateAck,
    dependencies=[Depends(require_service_key)],
)
async def update_session_phase(
    session_id: str, body: PhaseUpdateIn, db: AsyncSession = Depends(get_db)
) -> PhaseUpdateAck:
    """Machine-to-machine callback: a different service reports a session
    status change. Authenticated with a service shared secret, not a
    clinician cookie — no clinician session is accepted or trusted here,
    and holding this key does not grant access to any clinician-scoped
    endpoint (see tests/test_session_phase_m2m.py).

    We resolve session -> patient -> owning clinician ourselves and push
    the event only to that clinician's stream. The caller does not get to
    say who receives the event; it only gets to say what happened.
    """
    found = await get_session_owned_by_id(db, session_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Session not found")
    session, patient = found

    session.status = body.phase
    # Only meaningful while suspended — cleared on any other transition so
    # a later "in_progress" or "finished" never shows a stale reason from
    # an earlier suspension.
    session.suspension_reason = body.reason if body.phase == "suspended" else None
    await db.commit()
    safe_log("phase_update", session_id=session.id, status=body.phase)

    await broker.publish(
        patient.clinician_id,
        "phase",
        {
            "sessionId": session.id,
            "patientId": patient.id,
            "phase": session.status,
            "reason": session.suspension_reason,
        },
    )

    return PhaseUpdateAck(
        sessionId=session.id, patientId=patient.id, phase=session.status, reason=session.suspension_reason
    )
