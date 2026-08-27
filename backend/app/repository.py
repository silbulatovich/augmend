"""All data access goes through here — and, critically, so does all
cross-tenant filtering. A route handler that forgot a `WHERE clinician_id
= ...` is one of the most common ways an authorization bug ships; centralizing
every query that touches a patient/session/report in this module means
that check is written once, in one place, instead of trusted to be repeated
correctly in every handler that happens to need it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Clinician, Patient, Report, ReportAddendum, SessionRecord
from app.pdf import PdfNote, generate_report_pdf


def now() -> datetime:
    return datetime.now(timezone.utc)


async def _notes_for_pdf(db: AsyncSession, report: Report, signed_at: datetime) -> list[PdfNote]:
    """Builds the PDF's notes list from every addendum on the report so
    far, each labeled by whether it existed before or after the moment
    the report was (or is about to be) signed."""
    notes: list[PdfNote] = []
    for addendum in report.addenda:
        author = await db.get(Clinician, addendum.author_clinician_id)
        notes.append(
            PdfNote(
                author_name=author.name if author else "Unknown",
                text=addendum.text,
                created_at=addendum.created_at,
                pre_signoff=addendum.created_at < signed_at,
            )
        )
    return notes


async def get_clinician_by_username(db: AsyncSession, username: str) -> Clinician | None:
    result = await db.execute(select(Clinician).where(Clinician.username == username))
    return result.scalar_one_or_none()


async def list_patients_page(
    db: AsyncSession, clinician_id: str, page: int, page_size: int
) -> tuple[list[tuple[Patient, SessionRecord, Report]], int]:
    total = await db.scalar(
        select(func.count()).select_from(Patient).where(Patient.clinician_id == clinician_id)
    )
    stmt = (
        select(Patient, SessionRecord, Report)
        .join(SessionRecord, SessionRecord.patient_id == Patient.id)
        .join(Report, Report.session_id == SessionRecord.id)
        .where(Patient.clinician_id == clinician_id)
        .order_by(Patient.name)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(stmt)
    return list(result.all()), int(total or 0)


async def get_report_owned(db: AsyncSession, report_id: str, clinician_id: str) -> Report | None:
    """Returns the report only if it belongs to this clinician.

    None (-> 404 upstream) covers both "doesn't exist" and "exists, but
    isn't yours" — collapsed into the same response so a clinician probing
    report IDs can't learn anything about another clinician's roster from
    the status code alone. See tests/test_authorization.py.
    """
    report = await db.get(Report, report_id)
    if report is None or report.clinician_id != clinician_id:
        return None
    return report


async def get_report_owned_locked(db: AsyncSession, report_id: str, clinician_id: str) -> Report | None:
    """Same ownership contract as `get_report_owned`, but takes a
    row-level lock (`SELECT ... FOR UPDATE`) for the duration of the
    caller's transaction. Both signoff and edit use this, so concurrent
    attempts on the *same* report serialize at the database — the second
    request simply waits for the first transaction to commit, then sees
    up-to-date state. This is what a per-report `asyncio.Lock` would only
    approximate, and only within a single process; a row lock is correct
    across multiple app instances/workers, which is the whole point of
    moving off the in-memory store.
    """
    result = await db.execute(
        select(Report).where(Report.id == report_id).with_for_update()
    )
    report = result.scalar_one_or_none()
    if report is None or report.clinician_id != clinician_id:
        return None
    return report


async def edit_report(
    db: AsyncSession,
    *,
    report_id: str,
    clinician_id: str,
    content: str,
    expected_version: int | None,
) -> tuple[Report | None, str | None]:
    """Returns (report, error_code). error_code is one of
    None | "not_found" | "signed" | "stale_version"."""
    report = await get_report_owned_locked(db, report_id, clinician_id)
    if report is None:
        return None, "not_found"
    if report.status == "signed":
        # Immutability: an edit that arrives after sign-off is rejected,
        # never silently merged or dropped without a trace.
        return None, "signed"
    if expected_version is not None and expected_version != report.version:
        return None, "stale_version"
    report.content = content
    report.version += 1
    await db.commit()
    await db.refresh(report)
    return report, None


async def signoff_report(
    db: AsyncSession, *, report_id: str, clinician: Clinician
) -> tuple[Report | None, bool]:
    """Returns (report, was_no_op). report is None only for "not found /
    not yours" (-> 404 upstream).

    Idempotent by construction, not by client-supplied idempotency key:
    signing off is a fact about a report ("who signed it, when"), not a
    repeatable action with distinguishable side effects, so a retry just
    re-observes the already-signed state (was_no_op=True) instead of
    erroring or producing a second signature.
    """
    report = await get_report_owned_locked(db, report_id, clinician.id)
    if report is None:
        return None, False
    if report.status == "signed":
        return report, True

    patient = await db.get(Patient, report.patient_id)
    session = await db.get(SessionRecord, report.session_id)
    signed_at = now()
    notes = await _notes_for_pdf(db, report, signed_at)
    pdf_bytes = generate_report_pdf(
        patient_name=patient.name,
        patient_id=patient.id,
        session_id=session.id,
        clinician_name=clinician.name,
        content=report.content,
        signed_at=signed_at,
        notes=notes,
    )

    report.status = "signed"
    report.signed_at = signed_at
    report.signed_by = clinician.id
    report.version += 1
    report.pdf_bytes = pdf_bytes
    await db.commit()
    await db.refresh(report)
    return report, False


async def add_addendum(
    db: AsyncSession, *, report_id: str, clinician: Clinician, text: str
) -> tuple[Report | None, ReportAddendum | None, str | None]:
    """Returns (report, addendum, error_code). error_code is one of
    None | "not_found". Notes can be added whether the report is a draft
    or already signed — the constraint that matters isn't "only after
    signing," it's that a note never mutates `content` or `version` on the
    report. Those two stay exactly as they were at signoff; that's what
    "a signed report is immutable" actually means here.

    `pdf_bytes` is the one exception, and deliberately so: once the report
    is signed, adding a note regenerates the PDF so the exported document
    always includes every note added so far, labeled with whether each one
    predates or postdates signing. The clinical content inside that PDF is
    still the frozen `content` — only the notes section can grow.
    """
    report = await get_report_owned_locked(db, report_id, clinician.id)
    if report is None:
        return None, None, "not_found"
    addendum = ReportAddendum(report_id=report.id, author_clinician_id=clinician.id, text=text)
    db.add(addendum)
    await db.flush()
    await db.refresh(report, attribute_names=["addenda"])

    if report.status == "signed":
        patient = await db.get(Patient, report.patient_id)
        signer = await db.get(Clinician, report.signed_by) if report.signed_by else None
        notes = await _notes_for_pdf(db, report, report.signed_at)
        report.pdf_bytes = generate_report_pdf(
            patient_name=patient.name,
            patient_id=patient.id,
            session_id=report.session_id,
            clinician_name=signer.name if signer else "Unknown",
            content=report.content,
            signed_at=report.signed_at,
            notes=notes,
        )

    await db.commit()
    await db.refresh(report)
    await db.refresh(addendum)
    return report, addendum, None


async def get_session_owned_by_id(db: AsyncSession, session_id: str) -> tuple[SessionRecord, Patient] | None:
    session = await db.get(SessionRecord, session_id)
    if session is None:
        return None
    patient = await db.get(Patient, session.patient_id)
    if patient is None:
        return None
    return session, patient
