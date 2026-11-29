import { useEffect, useRef, type ReactNode } from 'react';

/** A small drop-down on a native <details>: closes on an outside click, Escape, or picking a link or a [data-close] button. */
export function Menu({ summary, label, className, children }: { summary: ReactNode; label: string; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = () => ref.current && (ref.current.open = false);
    const click = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && close();
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || !ref.current?.open) return;
      e.preventDefault(); // so a page's own Escape handler leaves it alone
      close();
      ref.current.querySelector('summary')?.focus();
    };
    document.addEventListener('mousedown', click);
    document.addEventListener('keydown', key, true);
    return () => {
      document.removeEventListener('mousedown', click);
      document.removeEventListener('keydown', key, true);
    };
  }, []);
  return (
    <details ref={ref} className={`menu ${className ?? ''}`}>
      <summary aria-label={label}>{summary}</summary>
      <div
        className="menulist"
        onClick={(e) => {
          if ((e.target as HTMLElement).closest('a, [data-close]') && ref.current) ref.current.open = false;
        }}
      >
        {children}
      </div>
    </details>
  );
}
