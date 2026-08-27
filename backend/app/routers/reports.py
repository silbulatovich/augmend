from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_clinician
from app.db import get_db
from app.events import broker
from app.logging_utils import safe_log
from app.models import Clinician, Report, ReportAddendum
from app.repository import add_addendum, edit_report, get_report_owned, signoff_report
from app.schemas import AddendumIn, AddendumOut, ReportEditIn, ReportOut

router = APIRouter()

_NOT_FOUND = HTTPException(status_code=404, detail="Report not found")


async def _addendum_out(db: AsyncSession, addendum: ReportAddendum, signed_at: datetime | None) -> AddendumOut:
    author = await db.get(Clinician, addendum.author_clinician_id)
    return AddendumOut(
        id=addendum.id,
        authorClinicianId=addendum.author_clinician_id,
        authorName=author.name if author else "Unknown",
        text=addendum.text,
        createdAt=addendum.created_at,
        preSignoff=signed_at is None or addendum.created_at < signed_at,
    )


async def _to_out(db: AsyncSession, report: Report, *, was_no_op: bool = False) -> ReportOut:
    addenda = [await _addendum_out(db, a, report.signed_at) for a in report.addenda]
    return ReportOut(
        id=report.id,
        sessionId=report.session_id,
        patientId=report.patient_id,
        content=report.content,
        status=report.status,
        version=report.version,
        signedAt=report.signed_at,
        signedBy=report.signed_by,
        hasPdf=report.pdf_bytes is not None,
        addenda=addenda,
        sessionStatus=report.session.status,
        sessionSuspensionReason=report.session.suspension_reason,
        wasNoOp=was_no_op,
    )


@router.get("/api/reports/{report_id}", response_model=ReportOut)
async def get_report(
    report_id: str,
    clinician: Clinician = Depends(get_current_clinician),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    report = await get_report_owned(db, report_id, clinician.id)
    if report is None:
        # Deliberately identical to "doesn't exist" — see
        # repository.get_report_owned.
        raise _NOT_FOUND
    return await _to_out(db, report)


@router.patch("/api/reports/{report_id}", response_model=ReportOut)
async def edit_report_route(
    report_id: str,
    body: ReportEditIn,
    clinician: Clinician = Depends(get_current_clinician),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    report, error = await edit_report(
        db,
        report_id=report_id,
        clinician_id=clinician.id,
        content=body.content,
        expected_version=body.expectedVersion,
    )
    if error == "not_found":
        raise _NOT_FOUND
    if error == "signed":
        raise HTTPException(status_code=409, detail="Report is signed and immutable")
    if error == "stale_version":
        raise HTTPException(
            status_code=409, detail="Report was modified since you loaded it; refresh and retry"
        )
    assert report is not None
    return await _to_out(db, report)


@router.post("/api/reports/{report_id}/signoff", response_model=ReportOut)
async def signoff_report_route(
    report_id: str,
    clinician: Clinician = Depends(get_current_clinician),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    report, was_no_op = await signoff_report(db, report_id=report_id, clinician=clinician)
    if report is None:
        raise _NOT_FOUND

    if was_no_op:
        # Idempotent by construction — see repository.signoff_report's
        # docstring. A retry, a double-click, or a network-level replay
        # observes the same already-signed state and gets the same
        # response: no duplicate event, no second signedAt.
        safe_log("signoff_noop", clinician_id=clinician.id, report_id=report.id)
        return await _to_out(db, report, was_no_op=True)

    safe_log("signoff", clinician_id=clinician.id, report_id=report.id, status="signed")
    await broker.publish(
        clinician.id,
        "report",
        {"reportId": report.id, "patientId": report.patient_id, "status": report.status},
    )
    return await _to_out(db, report)


@router.get("/api/reports/{report_id}/pdf")
async def get_report_pdf(
    report_id: str,
    clinician: Clinician = Depends(get_current_clinician),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await get_report_owned(db, report_id, clinician.id)
    if report is None:
        raise _NOT_FOUND
    if report.pdf_bytes is None:
        raise HTTPException(status_code=409, detail="Report has not been signed yet")
    return Response(
        content=report.pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{report.id}.pdf"'},
    )


@router.post("/api/reports/{report_id}/addenda", response_model=ReportOut)
async def add_addendum_route(
    report_id: str,
    body: AddendumIn,
    clinician: Clinician = Depends(get_current_clinician),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    report, addendum, error = await add_addendum(
        db, report_id=report_id, clinician=clinician, text=body.text
    )
    if error == "not_found":
        raise _NOT_FOUND
    assert report is not None and addendum is not None
    safe_log("addendum_added", clinician_id=clinician.id, report_id=report.id, addendum_id=addendum.id)

    await broker.publish(
        clinician.id,
        "report",
        {"reportId": report.id, "patientId": report.patient_id, "status": report.status},
    )
    return await _to_out(db, report)
