import math

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_clinician
from app.db import get_db
from app.models import Clinician
from app.repository import list_patients_page
from app.schemas import PaginatedPatients, PatientOut

router = APIRouter()


@router.get("/api/patients", response_model=PaginatedPatients)
async def list_patients(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
    clinician: Clinician = Depends(get_current_clinician),
    db: AsyncSession = Depends(get_db),
) -> PaginatedPatients:
    # Ownership filtering happens inside the repository, not here — see
    # repository.list_patients_page. This handler cannot leak another
    # clinician's roster even if it wanted to.
    rows, total = await list_patients_page(db, clinician.id, page, pageSize)
    items = [
        PatientOut(
            id=patient.id,
            name=patient.name,
            sessionId=session.id,
            sessionStatus=session.status,
            reportId=report.id,
            reportStatus=report.status,
        )
        for patient, session, report in rows
    ]
    total_pages = max(1, math.ceil(total / pageSize)) if total else 1
    return PaginatedPatients(items=items, page=page, pageSize=pageSize, total=total, totalPages=total_pages)
