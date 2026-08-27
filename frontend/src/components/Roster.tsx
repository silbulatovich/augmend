import type { Patient } from "../api/schemas";

const SESSION_STATUS_LABEL: Record<Patient["sessionStatus"], string> = {
  in_progress: "In progress",
  finished: "Finished",
  suspended: "Suspended",
};

const SESSION_STATUS_STYLE: Record<Patient["sessionStatus"], string> = {
  in_progress: "bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300",
  finished: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  suspended: "bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
};

const REPORT_STATUS_STYLE: Record<Patient["reportStatus"], string> = {
  draft: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
  signed: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
};

interface RosterProps {
  patients: Patient[];
  selectedPatientId: string | null;
  onSelect: (patient: Patient) => void;
}

export function Roster({ patients, selectedPatientId, onSelect }: RosterProps) {
  if (patients.length === 0) {
    return (
      <p className="px-1 py-6 text-sm text-slate-500 dark:text-slate-400">
        No patients assigned to this clinician.
      </p>
    );
  }

  return (
    <ul className="flex flex-col gap-1.5" aria-label="Patient roster">
      {patients.map((patient) => {
        const selected = patient.id === selectedPatientId;
        return (
          <li key={patient.id}>
            <button
              type="button"
              onClick={() => onSelect(patient)}
              aria-current={selected}
              className={`w-full rounded-lg border-y border-r border-l-4 px-3.5 py-2.5 text-left transition ${
                selected
                  ? "border-l-indigo-500 border-y-slate-200 border-r-slate-200 bg-slate-50 dark:border-l-indigo-400 dark:border-y-slate-800 dark:border-r-slate-800 dark:bg-slate-800/60"
                  : "border-l-transparent border-y-slate-200 border-r-slate-200 bg-white hover:bg-slate-50 dark:border-y-slate-800 dark:border-r-slate-800 dark:bg-slate-900 dark:hover:bg-slate-800"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-900 dark:text-slate-100">{patient.name}</span>
                <span
                  className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${SESSION_STATUS_STYLE[patient.sessionStatus]}`}
                >
                  {SESSION_STATUS_LABEL[patient.sessionStatus]}
                </span>
              </div>
              <div className="mt-1 flex items-center justify-between gap-2 text-xs text-slate-400 dark:text-slate-500">
                <span className="truncate font-mono">
                  {patient.id} · {patient.sessionId}
                </span>
                <span
                  className={`shrink-0 rounded px-1.5 py-0.5 font-medium ${REPORT_STATUS_STYLE[patient.reportStatus]}`}
                >
                  {patient.reportStatus === "signed" ? "Signed" : "Draft"}
                </span>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
