import { useEffect, useRef, useState } from "react";
import { ApiError, describeError, get, patch, post } from "../api/client";
import { ReportSchema, type PhaseEvent, type Report, type ReportEvent } from "../api/schemas";

const SUSPENSION_REASON_FALLBACK = "No reason was provided.";

interface ReportViewProps {
  reportId: string;
  latestReportEvent: ReportEvent | null;
  latestPhaseEvent: PhaseEvent | null;
  onError: (message: string) => void;
}

export function ReportView({ reportId, latestReportEvent, latestPhaseEvent, onError }: ReportViewProps) {
  const [report, setReport] = useState<Report | null>(null);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [signing, setSigning] = useState(false);
  const [addendumText, setAddendumText] = useState("");
  const [submittingAddendum, setSubmittingAddendum] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  // Belt-and-suspenders against a double-click firing two requests before
  // React re-renders with the disabled button. The actual safety guarantee
  // is server-side idempotency (see backend/app/repository.py's
  // signoff_report) — this ref only avoids a redundant network round trip,
  // it is not what makes signoff safe.
  const signingInFlight = useRef(false);

  // Report ids this tab itself just signed off or added a note to — both
  // actions publish a "report" SSE event, and the clinician's own stream
  // delivers their own action as a push event too, with no reliable
  // ordering against this tab's own POST response landing. Marking intent
  // here, before the request goes out, lets the SSE handler recognize
  // "this is the event I caused" regardless of which one wins the race.
  const ownReportActions = useRef<Set<string>>(new Set());

  // Tracks the current report's session id without making the phase-event
  // effect below depend on `report` itself (which it also writes to —
  // depending on it would mean re-running the effect every time it runs).
  const sessionIdRef = useRef<string | null>(null);
  useEffect(() => {
    sessionIdRef.current = report?.sessionId ?? null;
  }, [report]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setNotice(null);
    get(`/reports/${reportId}`, ReportSchema)
      .then((r) => {
        if (cancelled) return;
        setReport(r);
        setDraft(r.content);
      })
      .catch((err) => {
        if (cancelled) return;
        onError(describeError(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reportId, onError]);

  // A signoff/addendum that happened in another tab/session arrives here
  // over SSE. We don't trust the push payload as the source of truth for
  // report content — we refetch and let the server response (validated
  // again) win, discarding any local unsaved draft rather than silently
  // merging it into a report that is now immutable.
  useEffect(() => {
    if (!latestReportEvent || latestReportEvent.reportId !== reportId) return;
    if (ownReportActions.current.has(latestReportEvent.reportId)) {
      ownReportActions.current.delete(latestReportEvent.reportId);
      return;
    }
    get(`/reports/${reportId}`, ReportSchema)
      .then((r) => {
        setReport(r);
        setDraft(r.content);
        setNotice("This report changed in another session. Your view has been refreshed.");
      })
      .catch((err) => onError(describeError(err)));
  }, [latestReportEvent, reportId, onError]);

  // A session-status change (e.g. the M2M callback marking this session
  // suspended) never touches report content, so this only refreshes
  // `report` — not `draft` — leaving any in-progress unsaved edit alone.
  useEffect(() => {
    if (!latestPhaseEvent || latestPhaseEvent.sessionId !== sessionIdRef.current) return;
    get(`/reports/${reportId}`, ReportSchema)
      .then((r) => setReport(r))
      .catch((err) => onError(describeError(err)));
  }, [latestPhaseEvent, reportId, onError]);

  async function handleSave() {
    if (!report || report.status === "signed") return;
    setSaving(true);
    setNotice(null);
    try {
      const updated = await patch(`/reports/${report.id}`, ReportSchema, {
        content: draft,
        expectedVersion: report.version,
      });
      setReport(updated);
      setDraft(updated.content);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Either signed concurrently, or edited elsewhere — either way our
        // draft is stale. Refetch so the UI reflects reality instead of
        // silently pretending the save worked.
        try {
          const fresh = await get(`/reports/${report.id}`, ReportSchema);
          setReport(fresh);
          setDraft(fresh.content);
        } catch (refetchErr) {
          onError(describeError(refetchErr));
        }
      }
      onError(describeError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleSignoff() {
    if (!report || report.status === "signed" || signingInFlight.current) return;
    signingInFlight.current = true;
    ownReportActions.current.add(report.id);
    setSigning(true);
    setNotice(null);
    try {
      const result = await post(`/reports/${report.id}/signoff`, ReportSchema);
      setReport(result);
      setDraft(result.content);
      if (result.wasNoOp) {
        setNotice("This report was already signed off.");
      }
    } catch (err) {
      onError(describeError(err));
    } finally {
      setSigning(false);
      signingInFlight.current = false;
    }
  }

  async function handleAddAddendum(e: React.FormEvent) {
    e.preventDefault();
    if (!report || addendumText.trim() === "") return;
    ownReportActions.current.add(report.id);
    setSubmittingAddendum(true);
    try {
      const updated = await post(`/reports/${report.id}/addenda`, ReportSchema, { text: addendumText });
      setReport(updated);
      setAddendumText("");
    } catch (err) {
      onError(describeError(err));
    } finally {
      setSubmittingAddendum(false);
    }
  }

  if (loading) {
    return <p className="text-sm text-slate-500 dark:text-slate-400">Loading report…</p>;
  }
  if (!report) return null;

  const isSigned = report.status === "signed";
  const isDirty = draft !== report.content;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
      <div className="mb-3 flex items-center gap-2">
        <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">Report</h2>
        <span
          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
            isSigned
              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
              : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
          }`}
        >
          {isSigned ? "Signed" : "Draft"}
        </span>
      </div>

      {notice && (
        <p className="mb-3 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-800 dark:border-blue-900 dark:bg-blue-950 dark:text-blue-200">
          {notice}
        </p>
      )}

      {isSigned && (
        <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-slate-500 dark:text-slate-400">
          <span>
            Signed by {report.signedBy} at{" "}
            {report.signedAt ? new Date(report.signedAt).toLocaleString() : "unknown time"}. This report
            is immutable.
          </span>
          {report.hasPdf && (
            <a
              href={`/api/reports/${report.id}/pdf`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
            >
              View signed PDF
            </a>
          )}
        </div>
      )}

      {report.sessionStatus === "suspended" && (
        <p className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200">
          This session was suspended — {report.sessionSuspensionReason ?? SUSPENSION_REASON_FALLBACK}
        </p>
      )}

      <label className="mb-3 block">
        <span className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
          Clinical note
        </span>
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          disabled={isSigned || saving}
          rows={9}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 disabled:bg-slate-50 disabled:text-slate-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 dark:focus:ring-indigo-900 dark:disabled:bg-slate-900"
        />
      </label>

      <div className="flex gap-2">
        <button
          type="button"
          onClick={handleSave}
          disabled={isSigned || saving || !isDirty}
          className="rounded-lg border border-slate-300 px-3.5 py-1.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50 disabled:hover:bg-transparent dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          {saving ? "Saving…" : "Save changes"}
        </button>
        <button
          type="button"
          onClick={handleSignoff}
          disabled={isSigned || signing}
          className="rounded-lg bg-indigo-600 px-3.5 py-1.5 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-50"
        >
          {isSigned ? "Signed off" : signing ? "Signing off…" : "Sign off"}
        </button>
      </div>

      <div className="mt-6 border-t border-slate-200 pt-4 dark:border-slate-800">
        <h3 className="mb-2 text-sm font-semibold text-slate-900 dark:text-slate-50">
          Notes{report.addenda.length > 0 ? ` (${report.addenda.length})` : ""}
        </h3>

        {report.addenda.length > 0 && (
          <ul className="mb-3 flex flex-col gap-2">
            {report.addenda.map((a) => (
              <li
                key={a.id}
                className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-800/50"
              >
                <p className="text-slate-800 dark:text-slate-200">{a.text}</p>
                <p className="mt-1 text-xs text-slate-400 dark:text-slate-500">
                  {a.authorName} · {new Date(a.createdAt).toLocaleString()} · Added{" "}
                  {a.preSignoff ? "before" : "after"} sign-off
                </p>
              </li>
            ))}
          </ul>
        )}

        <form onSubmit={handleAddAddendum} className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={addendumText}
            onChange={(e) => setAddendumText(e.target.value)}
            placeholder="Add a note…"
            className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 dark:focus:ring-indigo-900"
          />
          <button
            type="submit"
            disabled={submittingAddendum || addendumText.trim() === ""}
            className="rounded-lg border border-slate-300 px-3.5 py-1.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            {submittingAddendum ? "Adding…" : "Add"}
          </button>
        </form>
      </div>
    </div>
  );
}
