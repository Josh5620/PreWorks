import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';

interface ToastAction {
  label: string;
  run: () => void;
}
type Say = (message: string, action?: ToastAction) => void;

const ToastContext = createContext<Say>(() => {});

/** One short message at a time, at the bottom of the screen, with an optional action such as Undo. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ message: string; action?: ToastAction } | null>(null);
  const [on, setOn] = useState(false);
  const timer = useRef<number>();
  const say = useCallback<Say>((message, action) => {
    setToast({ message, action });
    setOn(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setOn(false), action ? 5000 : 3000);
  }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  // A message belongs to the page it was said on: moving to another page hides it.
  useEffect(() => {
    const hide = () => setOn(false);
    window.addEventListener('hashchange', hide);
    return () => window.removeEventListener('hashchange', hide);
  }, []);
  return (
    <ToastContext.Provider value={say}>
      {children}
      <div className={on ? 'toast on' : 'toast'} role="status" aria-live="polite">
        {toast?.message}
        {toast?.action && on && (
          <button
            type="button"
            onClick={() => {
              toast.action?.run();
              setOn(false);
            }}
          >
            {toast.action.label}
          </button>
        )}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): Say {
  return useContext(ToastContext);
}
