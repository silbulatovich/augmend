"""Deterministic dev/test seed data.

Not meant to resemble a production onboarding flow — it exists so the app
has something to look at (pagination needs more than three patients to
mean anything) and so tests have fixed, reproducible fixtures. `seed()` is
idempotent: it only inserts if the clinicians table is empty, so it's safe
to call on every app startup.
"""

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Clinician, Patient, Report, SessionRecord
from app.pdf import generate_report_pdf
from app.security import hash_password

DEV_PASSWORD = "Password123!"

_FIRST_NAMES = [
    "Alex", "Jordan", "Casey", "Morgan", "Taylor", "Riley", "Jamie", "Avery",
    "Quinn", "Rowan", "Skyler", "Reese", "Dana", "Elliot", "Harper", "Kendall",
    "Logan", "Peyton", "Sam", "Drew", "Emerson", "Finley", "Hayden", "Marlowe",
    "Noor", "Parker", "Sage", "Val", "Wren", "Zion", "Amaya", "Bex", "Camden",
]
_LAST_NAMES = [
    "Rivera", "Lee", "Kim", "Nguyen", "Patel", "Garcia", "Cohen", "Silva",
    "Okafor", "Novak", "Tanaka", "Haddad", "Petrov", "Diallo", "Fischer",
    "Moreau", "Alvarez", "Kowalski", "Santos", "Osei",
]

_STATUSES = ["in_progress", "finished", "suspended"]
_STATUS_WEIGHTS = [0.55, 0.4, 0.05]

_SUSPENSION_REASONS = [
    "Connectivity issues on the patient's end",
    "Technical difficulties with the video platform",
    "Patient requested to reschedule",
    "Clinician had an unexpected scheduling conflict",
]

_DRAFT_TEMPLATE = (
    "Subjective: patient reports {mood} affect over the past week.\n"
    "Objective: session focused on {focus}.\n"
    "Assessment: progress is {progress}.\n"
    "Plan: {plan}."
)
_MOODS = ["stable", "improved", "variable", "low"]
_FOCI = ["coping strategies", "sleep hygiene", "medication adherence", "exposure exercises"]
_PROGRESSES = ["steady", "encouraging", "mixed", "slow but present"]
_PLANS = [
    "continue weekly sessions",
    "reassess in two weeks",
    "introduce a new coping technique next session",
    "coordinate with the prescribing physician",
]


async def _clinician_has_data(db: AsyncSession) -> bool:
    result = await db.execute(select(Clinician.id).limit(1))
    return result.scalar_one_or_none() is not None


async def seed(db: AsyncSession) -> None:
    if await _clinician_has_data(db):
        return

    rng = random.Random(42)

    clinicians = [
        Clinician(username="amara", name="Dr. Amara Chen", password_hash=hash_password(DEV_PASSWORD)),
        Clinician(username="singh", name="Dr. Priya Singh", password_hash=hash_password(DEV_PASSWORD)),
        Clinician(username="lopez", name="Dr. Mateo Lopez", password_hash=hash_password(DEV_PASSWORD)),
    ]
    db.add_all(clinicians)
    await db.flush()

    name_pool = [f"{f} {l}" for f in _FIRST_NAMES for l in _LAST_NAMES]
    rng.shuffle(name_pool)
    name_iter = iter(name_pool)

    patient_counts = {clinicians[0]: 34, clinicians[1]: 6, clinicians[2]: 2}

    for clinician, count in patient_counts.items():
        for _ in range(count):
            patient = Patient(name=next(name_iter), clinician_id=clinician.id)
            db.add(patient)
            await db.flush()

            status = rng.choices(_STATUSES, weights=_STATUS_WEIGHTS, k=1)[0]
            reason = rng.choice(_SUSPENSION_REASONS) if status == "suspended" else None
            session = SessionRecord(patient_id=patient.id, status=status, suspension_reason=reason)
            db.add(session)
            await db.flush()

            content = _DRAFT_TEMPLATE.format(
                mood=rng.choice(_MOODS),
                focus=rng.choice(_FOCI),
                progress=rng.choice(_PROGRESSES),
                plan=rng.choice(_PLANS),
            )
            report = Report(session_id=session.id, patient_id=patient.id, clinician_id=clinician.id, content=content)

            if rng.random() < 0.3:
                signed_at = datetime.now(timezone.utc) - timedelta(days=rng.randint(0, 30))
                report.status = "signed"
                report.signed_at = signed_at
                report.signed_by = clinician.id
                report.version = 2
                report.pdf_bytes = generate_report_pdf(
                    patient_name=patient.name,
                    patient_id=patient.id,
                    session_id=session.id,
                    clinician_name=clinician.name,
                    content=content,
                    signed_at=signed_at,
                )
            db.add(report)

    await db.commit()
