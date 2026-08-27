import { useCallback, useEffect, useState } from "react";
import { ApiError, describeError, get, post } from "./api/client";
import {
  ClinicianSchema,
  PaginatedPatientsSchema,
  PhaseEventSchema,
  ReportEventSchema,
  StatusOkSchema,
  type Clinician,
  type Patient,
  type PhaseEvent,
  type ReportEvent,
} from "./api/schemas";
import { connectSse, type StreamStatus } from "./api/sse";
import { ConnectionStatus } from "./components/ConnectionStatus";
import { ErrorBanner } from "./components/ErrorBanner";
import { LoginPage } from "./components/LoginPage";
import { Pagination } from "./components/Pagination";
import { ReportView } from "./components/ReportView";
import { Roster } from "./components/Roster";

const PAGE_SIZE = 20;

export default function App() {
  const [clinician, setClinician] = useState<Clinician | null>(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [patients, setPatients] = useState<Patient[]>([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [selectedPatientId, setSelectedPatientId] = useState<string | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<StreamStatus>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [latestReportEvent, setLatestReportEvent] = useState<ReportEvent | null>(null);
  const [latestPhaseEvent, setLatestPhaseEvent] = useState<PhaseEvent | null>(null);

  const reportError = useCallback((message: string) => setError(message), []);

  // On first load, ask the server who (if anyone) the session cookie
  // belongs to, rather than assuming any client-side "logged out" state.
  useEffect(() => {
    get("/auth/me", ClinicianSchema)
      .then(setClinician)
      .catch((err) => {
        if (!(err instanceof ApiError && err.status === 401)) {
          reportError(describeError(err));
        }
      })
      .finally(() => setAuthChecked(true));
  }, [reportError]);

  useEffect(() => {
    if (!clinician) return;
    let cancelled = false;
    get(`/patients?page=${page}&pageSize=${PAGE_SIZE}`, PaginatedPatientsSchema)
      .then((result) => {
        if (cancelled) return;
        setPatients(result.items);
        setTotalPages(result.totalPages);
        setTotal(result.total);
      })
      .catch((err) => {
        if (!cancelled) reportError(describeError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [clinician, page, reportError]);

  useEffect(() => {
    if (!clinician) return;
    const disconnect = connectSse({
      url: "/api/stream",
      onStatusChange: setConnectionStatus,
      onFatalError: reportError,
      onEvent: (eventType, rawData) => {
        let data: unknown;
        try {
          data = JSON.parse(rawData);
        } catch {
          reportError("Received a malformed live update from the server.");
          return;
        }
        if (eventType === "phase") {
          const result = PhaseEventSchema.safeParse(data);
          if (!result.success) {
            reportError("Received a live phase update in an unexpected shape.");
            return;
          }
          const evt = result.data;
          setLatestPhaseEvent(evt);
          setPatients((prev) =>
            prev.map((p) => (p.sessionId === evt.sessionId ? { ...p, sessionStatus: evt.phase } : p)),
          );
        } else if (eventType === "report") {
          const result = ReportEventSchema.safeParse(data);
          if (!result.success) {
            reportError("Received a live report update in an unexpected shape.");
            return;
          }
          setLatestReportEvent(result.data);
          setPatients((prev) =>
            prev.map((p) =>
              p.reportId === result.data.reportId ? { ...p, reportStatus: result.data.status } : p,
            ),
          );
        }
      },
    });
    return disconnect;
  }, [clinician, reportError]);

  async function handleLogout() {
    try {
      await post("/auth/logout", StatusOkSchema);
    } catch {
      // Logging out is best-effort from the client's perspective: even if
      // the request fails, we still drop local state below so the UI
      // doesn't keep showing another clinician's data.
    }
    setClinician(null);
    setPatients([]);
    setSelectedPatientId(null);
    setPage(1);
  }

  if (!authChecked) {
    return null;
  }

  if (!clinician) {
    return <LoginPage onLoggedIn={setClinician} />;
  }

  const selectedPatient = patients.find((p) => p.id === selectedPatientId) ?? null;

  return (
    <div className="mx-auto max-w-5xl px-4 py-6">
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-slate-900 dark:text-slate-50">Clinician Portal</h1>
        <div className="flex items-center gap-4">
          <ConnectionStatus status={connectionStatus} />
          <div className="flex items-center gap-2 text-sm">
            <span className="text-slate-600 dark:text-slate-300">{clinician.name}</span>
            <button
              type="button"
              onClick={handleLogout}
              className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
            >
              Log out
            </button>
          </div>
        </div>
      </header>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <div className="grid grid-cols-1 gap-6 md:grid-cols-[320px_1fr]">
        <section>
          <Roster
            patients={patients}
            selectedPatientId={selectedPatientId}
            onSelect={(p) => setSelectedPatientId(p.id)}
          />
          <Pagination page={page} totalPages={totalPages} total={total} onPageChange={setPage} />
        </section>
        <section>
          {selectedPatient ? (
            <ReportView
              key={selectedPatient.reportId}
              reportId={selectedPatient.reportId}
              latestReportEvent={latestReportEvent}
              latestPhaseEvent={latestPhaseEvent}
              onError={reportError}
            />
          ) : (
            <p className="text-sm text-slate-500 dark:text-slate-400">Select a patient to view their report.</p>
          )}
        </section>
      </div>
    </div>
  );
}
