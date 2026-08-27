interface ErrorBannerProps {
  message: string;
  onDismiss: () => void;
}

// Every failure path in this app routes here or into a field-level message.
// There is no catch block anywhere that swallows an error without one of
// the two.
export function ErrorBanner({ message, onDismiss }: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className="mb-4 flex items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300"
    >
      <span>{message}</span>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss error"
        className="rounded p-0.5 leading-none text-red-500 hover:bg-red-100 dark:text-red-400 dark:hover:bg-red-900"
      >
        ×
      </button>
    </div>
  );
}
