import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportView } from "../components/ReportView";
import type { Report } from "../api/schemas";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const draftReport: Report = {
  id: "r1",
  sessionId: "s1",
  patientId: "p1",
  content: "Initial note.",
  status: "draft",
  version: 1,
  signedAt: null,
  signedBy: null,
  hasPdf: false,
  addenda: [],
  sessionStatus: "in_progress",
  sessionSuspensionReason: null,
  wasNoOp: false,
};

const signedReport: Report = {
  ...draftReport,
  status: "signed",
  version: 2,
  signedAt: "2026-01-01T00:00:00Z",
  signedBy: "clin_amara",
  hasPdf: true,
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

describe("ReportView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("locks the textarea and the sign-off button once a report is signed, and reveals the PDF link", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(draftReport));
    vi.stubGlobal("fetch", fetchMock);

    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);

    const textarea = await screen.findByLabelText("Clinical note");
    expect(textarea).not.toBeDisabled();
    expect(screen.queryByRole("link", { name: /view signed pdf/i })).not.toBeInTheDocument();

    fetchMock.mockResolvedValueOnce(jsonResponse(signedReport));
    fireEvent.click(screen.getByRole("button", { name: /sign off/i }));

    await waitFor(() => expect(screen.getByText("Signed")).toBeInTheDocument());
    expect(screen.getByLabelText("Clinical note")).toBeDisabled();
    expect(screen.getByRole("button", { name: /signed off/i })).toBeDisabled();
    expect(screen.getByRole("link", { name: /view signed pdf/i })).toHaveAttribute(
      "href",
      "/api/reports/r1/pdf",
    );
  });

  it("a double-click on sign-off reaches the server exactly once", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(draftReport));
    vi.stubGlobal("fetch", fetchMock);

    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);
    await screen.findByLabelText("Clinical note");

    const signoffCall = deferred<Response>();
    fetchMock.mockReturnValueOnce(signoffCall.promise);

    const button = screen.getByRole("button", { name: /sign off/i });
    fireEvent.click(button);
    fireEvent.click(button); // fired before the first request resolves

    signoffCall.resolve(jsonResponse(signedReport));
    await waitFor(() => expect(screen.getByText("Signed")).toBeInTheDocument());

    const signoffCalls = fetchMock.mock.calls.filter(([url]) => String(url).includes("/signoff"));
    expect(signoffCalls).toHaveLength(1);
  });

  it("surfaces a save failure through onError rather than failing silently", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(draftReport))
      .mockResolvedValueOnce(
        jsonResponse({ error: { code: "409", message: "Report is signed and immutable" } }, 409),
      )
      .mockResolvedValueOnce(jsonResponse(signedReport)); // the refetch after a 409
    vi.stubGlobal("fetch", fetchMock);

    const onError = vi.fn();
    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={onError} />);
    const textarea = await screen.findByLabelText("Clinical note");
    fireEvent.change(textarea, { target: { value: "edited text" } });
    fireEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => expect(onError).toHaveBeenCalledWith("Report is signed and immutable"));
  });

  it("refetches and discards the local draft when signed elsewhere", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(draftReport));
    vi.stubGlobal("fetch", fetchMock);
    // Stable reference: App.tsx passes a useCallback-memoized onError, so a
    // fresh inline function here would refire the load effect on rerender
    // for a reason that can't happen in the real app — that's a test bug,
    // not something ReportView needs to guard against.
    const onError = () => {};

    const { rerender } = render(
      <ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={onError} />,
    );
    const textarea = await screen.findByLabelText("Clinical note");
    fireEvent.change(textarea, { target: { value: "unsaved local edit" } });
    expect(screen.getByLabelText("Clinical note")).toHaveValue("unsaved local edit");

    fetchMock.mockResolvedValueOnce(jsonResponse(signedReport));
    rerender(
      <ReportView
        reportId="r1"
        latestReportEvent={{ reportId: "r1", patientId: "p1", status: "signed" }}
        latestPhaseEvent={null}
        onError={onError}
      />,
    );

    await waitFor(() => expect(screen.getByLabelText("Clinical note")).toHaveValue(signedReport.content));
    expect(screen.getByText(/changed in another session/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Clinical note")).toBeDisabled();
  });

  it("offers the notes form before signing too, not just afterward", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(jsonResponse(draftReport)));
    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);
    await screen.findByLabelText("Clinical note");
    expect(screen.getByPlaceholderText(/add a note/i)).toBeInTheDocument();
  });

  it("submits a note while still a draft, without requiring a signoff first", async () => {
    const withNote: Report = {
      ...draftReport,
      addenda: [
        {
          id: "add_1",
          authorClinicianId: "clin_amara",
          authorName: "Dr. Amara Chen",
          text: "Checked in on medication side effects.",
          createdAt: "2026-01-01T01:00:00Z",
          preSignoff: true,
        },
      ],
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(draftReport))
      .mockResolvedValueOnce(jsonResponse(withNote));
    vi.stubGlobal("fetch", fetchMock);

    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);
    const input = await screen.findByPlaceholderText(/add a note/i);
    fireEvent.change(input, { target: { value: "Checked in on medication side effects." } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));

    await waitFor(() =>
      expect(screen.getByText("Checked in on medication side effects.")).toBeInTheDocument(),
    );
    expect(screen.getByText(/Dr\. Amara Chen/)).toBeInTheDocument();
    expect(screen.getByText(/added before sign-off/i)).toBeInTheDocument();
    // Still a draft — the note didn't sign it off.
    expect(screen.getByText("Draft")).toBeInTheDocument();

    const addendaCalls = fetchMock.mock.calls.filter(([url]) => String(url).includes("/addenda"));
    expect(addendaCalls).toHaveLength(1);
    expect(JSON.parse((addendaCalls[0][1] as RequestInit).body as string)).toEqual({
      text: "Checked in on medication side effects.",
    });
  });

  it("does not show a 'changed elsewhere' notice for the echo of its own note", async () => {
    // Adding a note publishes a "report" SSE event that this same tab's
    // own open stream also receives — the notice is only meaningful when
    // the change genuinely came from elsewhere.
    const withNote: Report = {
      ...draftReport,
      addenda: [
        {
          id: "add_1",
          authorClinicianId: "clin_amara",
          authorName: "Dr. Amara Chen",
          text: "own note",
          createdAt: "2026-01-01T01:00:00Z",
          preSignoff: true,
        },
      ],
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(draftReport))
      .mockResolvedValueOnce(jsonResponse(withNote));
    vi.stubGlobal("fetch", fetchMock);
    const onError = () => {};

    const { rerender } = render(
      <ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={onError} />,
    );
    const input = await screen.findByPlaceholderText(/add a note/i);
    fireEvent.change(input, { target: { value: "own note" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await waitFor(() => expect(screen.getByText("own note")).toBeInTheDocument());

    // The echo of that same addendum arrives over SSE.
    rerender(
      <ReportView
        reportId="r1"
        latestReportEvent={{ reportId: "r1", patientId: "p1", status: "draft" }}
        latestPhaseEvent={null}
        onError={onError}
      />,
    );

    expect(screen.queryByText(/changed in another session/i)).not.toBeInTheDocument();
    // No extra refetch beyond the initial load + the addendum POST's own response.
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("labels a note added after signing as such", async () => {
    const withPostSignoffNote: Report = {
      ...signedReport,
      addenda: [
        {
          id: "add_2",
          authorClinicianId: "clin_amara",
          authorName: "Dr. Amara Chen",
          text: "Follow-up added post-signoff.",
          createdAt: "2026-01-02T00:00:00Z",
          preSignoff: false,
        },
      ],
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(jsonResponse(withPostSignoffNote)));
    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);
    await screen.findByText("Follow-up added post-signoff.");
    expect(screen.getByText(/added after sign-off/i)).toBeInTheDocument();
  });

  it("shows the suspension reason when the session is suspended", async () => {
    const suspended: Report = {
      ...draftReport,
      sessionStatus: "suspended",
      sessionSuspensionReason: "Connectivity issues on the patient's end",
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(jsonResponse(suspended)));
    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);
    await screen.findByText(/connectivity issues on the patient's end/i);
  });

  it("falls back to a generic message when a session was suspended with no reason given", async () => {
    const suspended: Report = { ...draftReport, sessionStatus: "suspended", sessionSuspensionReason: null };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(jsonResponse(suspended)));
    render(<ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={() => {}} />);
    await screen.findByText(/no reason was provided/i);
  });

  it("refetches on a phase event for its own session, without touching an unsaved draft", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(draftReport));
    vi.stubGlobal("fetch", fetchMock);
    const onError = () => {};

    const { rerender } = render(
      <ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={onError} />,
    );
    const textarea = await screen.findByLabelText("Clinical note");
    fireEvent.change(textarea, { target: { value: "still typing, not saved yet" } });

    const suspended: Report = {
      ...draftReport,
      sessionStatus: "suspended",
      sessionSuspensionReason: "Technical difficulties with the video platform",
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(suspended));
    rerender(
      <ReportView
        reportId="r1"
        latestReportEvent={null}
        latestPhaseEvent={{ sessionId: "s1", patientId: "p1", phase: "suspended", reason: "x" }}
        onError={onError}
      />,
    );

    await screen.findByText(/technical difficulties with the video platform/i);
    // The unsaved draft survives — a phase update isn't a content change.
    expect(screen.getByLabelText("Clinical note")).toHaveValue("still typing, not saved yet");
  });

  it("ignores a phase event for a different session", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(draftReport));
    vi.stubGlobal("fetch", fetchMock);
    const onError = () => {};

    const { rerender } = render(
      <ReportView reportId="r1" latestReportEvent={null} latestPhaseEvent={null} onError={onError} />,
    );
    await screen.findByLabelText("Clinical note");

    rerender(
      <ReportView
        reportId="r1"
        latestReportEvent={null}
        latestPhaseEvent={{ sessionId: "some-other-session", patientId: "p9", phase: "suspended", reason: null }}
        onError={onError}
      />,
    );

    // No second fetch — the event wasn't about this report's session.
    await new Promise((r) => setTimeout(r, 20));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
