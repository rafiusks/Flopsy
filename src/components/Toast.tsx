/**
 * Toast — actionable notification, LM Studio style.
 *
 * Shows download progress, completion, errors, etc.
 * The key insight from LM Studio: the toast itself has action buttons
 * ("Load Model") so you can act immediately without navigating.
 */

import { useEffect } from "react";

export interface ToastData {
  id: string;
  type: "info" | "success" | "error" | "progress";
  title: string;
  message: string;
  progress?: number; // 0-100 for progress type
  action?: {
    label: string;
    onClick: () => void;
  };
  autoDismiss?: number; // ms, 0 = manual dismiss only
}

interface Props {
  toasts: ToastData[];
  onDismiss: (id: string) => void;
}

function ToastItem({
  toast,
  onDismiss,
}: {
  toast: ToastData;
  onDismiss: () => void;
}) {
  useEffect(() => {
    if (toast.autoDismiss && toast.autoDismiss > 0) {
      const timer = setTimeout(onDismiss, toast.autoDismiss);
      return () => clearTimeout(timer);
    }
  }, [onDismiss, toast.autoDismiss]);

  const iconMap: Record<string, string> = {
    info: "ℹ️",
    success: "✅",
    error: "❌",
    progress: "⏳",
  };

  return (
    <div
      className={`toast toast--${toast.type}`}
      role={toast.type === "error" ? "alert" : "status"}
      aria-live={toast.type === "error" ? "assertive" : "polite"}
      aria-atomic="true"
    >
      <div className="toast__content">
        <div className="toast__header">
          <span className="toast__icon" aria-hidden="true">{iconMap[toast.type]}</span>
          <strong className="toast__title">{toast.title}</strong>
          <button
            className="toast__close"
            onClick={onDismiss}
            type="button"
            aria-label={`Dismiss ${toast.title}`}
          >
            ×
          </button>
        </div>
        <p className="toast__message">{toast.message}</p>

        {toast.type === "progress" && toast.progress !== undefined && (
          <div className="toast__progress-bar">
            <div
              className="toast__progress-fill"
              style={{ width: `${toast.progress}%` }}
            />
          </div>
        )}

        {toast.action && (
          <button className="toast__action" onClick={toast.action.onClick}>
            {toast.action.label}
          </button>
        )}
      </div>
    </div>
  );
}

export default function ToastContainer({ toasts, onDismiss }: Props) {
  if (toasts.length === 0) return null;

  return (
    <div className="toast-container">
      {toasts.map((toast) => (
        <ToastItem
          key={toast.id}
          toast={toast}
          onDismiss={() => onDismiss(toast.id)}
        />
      ))}
    </div>
  );
}
