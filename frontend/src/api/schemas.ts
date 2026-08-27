import { z } from "zod";

// These schemas are the single source of truth for "what shape did the
// server actually send." Every response — REST or SSE — is parsed through
// one of these before the app touches it. We never `as` a fetch/JSON
// result into a domain type: a shape mismatch becomes a visible ApiError
// instead of a runtime crash three components downstream.

export const SessionStatusSchema = z.enum(["in_progress", "finished", "suspended"]);
export type SessionStatus = z.infer<typeof SessionStatusSchema>;

export const ReportStatusSchema = z.enum(["draft", "signed"]);
export type ReportStatus = z.infer<typeof ReportStatusSchema>;

export const ClinicianSchema = z.object({
  id: z.string(),
  username: z.string(),
  name: z.string(),
});
export type Clinician = z.infer<typeof ClinicianSchema>;

export const PatientSchema = z.object({
  id: z.string(),
  name: z.string(),
  sessionId: z.string(),
  sessionStatus: SessionStatusSchema,
  reportId: z.string(),
  reportStatus: ReportStatusSchema,
});
export type Patient = z.infer<typeof PatientSchema>;

export const PaginatedPatientsSchema = z.object({
  items: z.array(PatientSchema),
  page: z.number(),
  pageSize: z.number(),
  total: z.number(),
  totalPages: z.number(),
});
export type PaginatedPatients = z.infer<typeof PaginatedPatientsSchema>;

export const AddendumSchema = z.object({
  id: z.string(),
  authorClinicianId: z.string(),
  authorName: z.string(),
  text: z.string(),
  createdAt: z.string(),
  preSignoff: z.boolean(),
});
export type Addendum = z.infer<typeof AddendumSchema>;

export const ReportSchema = z.object({
  id: z.string(),
  sessionId: z.string(),
  patientId: z.string(),
  content: z.string(),
  status: ReportStatusSchema,
  version: z.number(),
  signedAt: z.string().nullable(),
  signedBy: z.string().nullable(),
  hasPdf: z.boolean(),
  addenda: z.array(AddendumSchema),
  sessionStatus: SessionStatusSchema,
  sessionSuspensionReason: z.string().nullable(),
  wasNoOp: z.boolean(),
});
export type Report = z.infer<typeof ReportSchema>;

export const StatusOkSchema = z.object({ status: z.string() });

export const ApiErrorBodySchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    fields: z.array(z.string()).optional(),
  }),
});

// SSE event payloads
export const PhaseEventSchema = z.object({
  sessionId: z.string(),
  patientId: z.string(),
  phase: SessionStatusSchema,
  reason: z.string().nullable(),
});
export type PhaseEvent = z.infer<typeof PhaseEventSchema>;

export const ReportEventSchema = z.object({
  reportId: z.string(),
  patientId: z.string(),
  status: ReportStatusSchema,
});
export type ReportEvent = z.infer<typeof ReportEventSchema>;
