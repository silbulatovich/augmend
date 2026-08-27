from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# Three values, matching the clinical vocabulary the product asked for.
# Pushed over SSE as event type "phase" and via POST .../phase to keep the
# brief's exact endpoint/event contract; see models.py's SessionRecord.
SessionStatus = Literal["in_progress", "finished", "suspended"]
ReportStatus = Literal["draft", "signed"]


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class ClinicianOut(BaseModel):
    id: str
    username: str
    name: str


class PatientOut(BaseModel):
    id: str
    name: str
    sessionId: str
    sessionStatus: SessionStatus
    reportId: str
    reportStatus: ReportStatus


class PaginatedPatients(BaseModel):
    items: list[PatientOut]
    page: int
    pageSize: int
    total: int
    totalPages: int


class AddendumOut(BaseModel):
    id: str
    authorClinicianId: str
    authorName: str
    text: str
    createdAt: datetime
    preSignoff: bool


class ReportOut(BaseModel):
    id: str
    sessionId: str
    patientId: str
    content: str
    status: ReportStatus
    version: int
    signedAt: datetime | None = None
    signedBy: str | None = None
    hasPdf: bool
    addenda: list[AddendumOut] = []
    sessionStatus: SessionStatus
    sessionSuspensionReason: str | None = None
    wasNoOp: bool = False


class ReportEditIn(BaseModel):
    content: str = Field(min_length=1, max_length=10_000)
    expectedVersion: int | None = Field(default=None, ge=0)


class AddendumIn(BaseModel):
    text: str = Field(min_length=1, max_length=4_000)


class PhaseUpdateIn(BaseModel):
    phase: SessionStatus
    # Optional context for a suspension — e.g. "connectivity issues". Only
    # meaningful (and only persisted) when phase == "suspended"; see
    # routers/sessions.py.
    reason: str | None = Field(default=None, max_length=300)


class PhaseUpdateAck(BaseModel):
    sessionId: str
    patientId: str
    phase: SessionStatus
    reason: str | None = None
    status: Literal["accepted"] = "accepted"


class ApiError(BaseModel):
    code: str
    message: str
