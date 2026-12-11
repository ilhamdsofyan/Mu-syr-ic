import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "./Button";
import { IconButton } from "./IconButton";

export type ToastTone = "info" | "success" | "error";

export type ToastInput = {
  message: string;
  tone?: ToastTone;
  /** One optional follow-up, such as Undo or View. Pressing it also closes the toast. */
  action?: { label: string; onClick: () => void };
  /** Toasts with the same key replace each other instead of stacking (repeated "Added to queue"). */
  key?: string;
};

type Toast = ToastInput & { id: number; tone: ToastTone };

const MAX_VISIBLE = 3;
// Long enough to read a sentence and reach the action button; errors stay longer.
const DURATION_MS: Record<ToastTone, number> = { info: 5000, success: 5000, error: 9000 };

const ToastContext = createContext<((toast: ToastInput) => void) | null>(null);

function ToastItem({ toast, closeLabel, onClose }: { toast: Toast; closeLabel: string; onClose: (id: number) => void }) {
  const [paused, setPaused] = useState(false);
  const remaining = useRef(DURATION_MS[toast.tone]);

  // The timer stops while the pointer or keyboard focus is on the toast, so it never vanishes mid-read.
  useEffect(() => {
    if (paused) return;
    const started = Date.now();
    const timer = window.setTimeout(() => onClose(toast.id), remaining.current);
    return () => {
      window.clearTimeout(timer);
      remaining.current = Math.max(remaining.current - (Date.now() - started), 1500);
    };
  }, [paused, toast.id, onClose]);

  return (
    <li className="ui-toast" data-tone={toast.tone} role={toast.tone === "error" ? "alert" : undefined}
      onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
      <p className="ui-toast__message">{toast.message}</p>
      {toast.action && (
        <Button variant="ghost" onClick={() => {
          toast.action?.onClick();
          onClose(toast.id);
        }}>{toast.action.label}</Button>
      )}
      <IconButton icon="close" label={closeLabel} onClick={() => onClose(toast.id)} />
    </li>
  );
}

/** Pop-up notifications. Labels arrive translated because this primitive knows no language. */
export function ToastProvider({ children, regionLabel, closeLabel }: { children: ReactNode; regionLabel: string; closeLabel: string }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);

  const close = useCallback((id: number) => setToasts((list) => list.filter((x) => x.id !== id)), []);

  const notify = useCallback((input: ToastInput) => {
    const toast: Toast = { ...input, tone: input.tone ?? "info", id: nextId.current++ };
    setToasts((list) => {
      const rest = input.key ? list.filter((x) => x.key !== input.key) : list;
      return [...rest, toast].slice(-MAX_VISIBLE);
    });
  }, []);

  return (
    <ToastContext.Provider value={notify}>
      {children}
      <section className="ui-toasts" aria-label={regionLabel}>
        {/* The list itself is the polite live region; an error item announces itself as an alert. */}
        <ol aria-live="polite" aria-relevant="additions">
          {toasts.map((x) => <ToastItem key={x.id} toast={x} closeLabel={closeLabel} onClose={close} />)}
        </ol>
      </section>
    </ToastContext.Provider>
  );
}

export function useToast(): (toast: ToastInput) => void {
  const notify = useContext(ToastContext);
  if (!notify) throw new Error("useToast must be used inside <ToastProvider>");
  return notify;
}
