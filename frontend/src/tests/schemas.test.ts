import { describe, expect, it } from "vitest";
import {
  ClinicianSchema,
  PaginatedPatientsSchema,
  PatientSchema,
  PhaseEventSchema,
  ReportEventSchema,
  ReportSchema,
} from "../api/schemas";

describe("PatientSchema / PaginatedPatientsSchema", () => {
  const validPatient = {
    id: "p1",
    name: "Alex Rivera",
    sessionId: "s1",
    sessionStatus: "in_progress",
    reportId: "r1",
    reportStatus: "draft",
  };

  it("accepts a well-formed patient", () => {
    expect(PatientSchema.safeParse(validPatient).success).toBe(true);
  });

  it("rejects an unknown session status value instead of passing it through", () => {
    const result = PatientSchema.safeParse({ ...validPatient, sessionStatus: "not_a_real_status" });
    expect(result.success).toBe(false);
  });

  it("rejects a patient missing a required field", () => {
    const { sessionId: _drop, ...missingSessionId } = validPatient;
    expect(PatientSchema.safeParse(missingSessionId).success).toBe(false);
  });

  it("accepts a well-formed paginated response", () => {
    const result = PaginatedPatientsSchema.safeParse({
      items: [validPatient],
      page: 1,
      pageSize: 20,
      total: 1,
      totalPages: 1,
    });
    expect(result.success).toBe(true);
  });

  it("rejects a paginated response with a malformed item", () => {
    const result = PaginatedPatientsSchema.safeParse({
      items: [{ ...validPatient, sessionStatus: "bogus" }],
      page: 1,
      pageSize: 20,
      total: 1,
      totalPages: 1,
    });
    expect(result.success).toBe(false);
  });
});

describe("ClinicianSchema", () => {
  it("accepts a well-formed clinician", () => {
    expect(
      ClinicianSchema.safeParse({ id: "clin_1", username: "amara", name: "Dr. Amara Chen" }).success,
    ).toBe(true);
  });
});

describe("ReportSchema", () => {
  const validReport = {
    id: "r1",
    sessionId: "s1",
    patientId: "p1",
    content: "note",
    status: "signed",
    version: 2,
    signedAt: "2026-01-01T00:00:00Z",
    signedBy: "clin_amara",
    hasPdf: true,
    addenda: [
      {
        id: "add_1",
        authorClinicianId: "clin_amara",
        authorName: "Dr. Amara Chen",
        text: "clarification",
        createdAt: "2026-01-01T00:05:00Z",
        preSignoff: false,
      },
    ],
    sessionStatus: "finished",
    sessionSuspensionReason: null,
    wasNoOp: false,
  };

  it("accepts a signed report with addenda", () => {
    expect(ReportSchema.safeParse(validReport).success).toBe(true);
  });

  it("rejects a status outside the known enum, guarding against server/client drift", () => {
    const result = ReportSchema.safeParse({ ...validReport, status: "archived" });
    expect(result.success).toBe(false);
  });

  it("rejects an addendum missing a required field", () => {
    const result = ReportSchema.safeParse({
      ...validReport,
      addenda: [{ id: "add_1", text: "clarification" }],
    });
    expect(result.success).toBe(false);
  });
});

describe("SSE event payload schemas", () => {
  it("validates a phase event using the session-status vocabulary", () => {
    expect(
      PhaseEventSchema.safeParse({ sessionId: "s1", patientId: "p1", phase: "finished", reason: null })
        .success,
    ).toBe(true);
  });

  it("accepts a suspension reason string", () => {
    expect(
      PhaseEventSchema.safeParse({
        sessionId: "s1",
        patientId: "p1",
        phase: "suspended",
        reason: "Connectivity issues",
      }).success,
    ).toBe(true);
  });

  it("rejects a phase event missing a required field rather than letting undefined propagate", () => {
    const result = PhaseEventSchema.safeParse({ sessionId: "s1", phase: "finished", reason: null });
    expect(result.success).toBe(false);
  });

  it("validates a report event", () => {
    expect(
      ReportEventSchema.safeParse({ reportId: "r1", patientId: "p1", status: "signed" }).success,
    ).toBe(true);
  });
});
