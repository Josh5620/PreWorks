import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react';
import { STATUS_LABELS, type RunStatus } from '../api';
import { Icon } from './Icons';

/** A labelled field with a hint or an ink error under it. */
/** An error message: what went wrong in bold, then how to fix it in plain text. */
export function ErrText({ what, fix, children }: { what: ReactNode; fix?: ReactNode; children?: ReactNode }) {
  return (
    <>
      {what}
      {fix && <span className="fix"> {fix}</span>}
      {children && <> {children}</>}
    </>
  );
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
  id,
}: {
  label: ReactNode;
  htmlFor?: string;
  hint?: ReactNode;
  error?: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  const msgId = `${htmlFor ?? id ?? 'f'}-msg`;
  return (
    <div className={error ? 'field error' : 'field'} id={id}>
      {htmlFor ? <label htmlFor={htmlFor}>{label}</label> : <span className="label">{label}</span>}
      {children}
      {error ? (
        <span className="err" id={msgId} role="alert">
          <Icon name="alert" small />
          <span>{error}</span>
        </span>
      ) : hint ? (
        <span className="hint" id={msgId}>
          {hint}
        </span>
      ) : null}
    </div>
  );
}

/** A number box with minus and plus buttons. The value stays a string so it can be cleared while typing. */
export function Stepper({
  id,
  value,
  onChange,
  step = 1,
  min,
  max,
  format,
  describedBy,
  labelLess,
  labelMore,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  step?: number;
  min?: number;
  max?: number;
  format?: (n: number) => string;
  describedBy?: string;
  labelLess: string;
  labelMore: string;
}) {
  const bump = (by: number) => {
    const n = Number(String(value).replace(/[^0-9.\-]/g, ''));
    let next = (Number.isFinite(n) ? n : 0) + by;
    if (min !== undefined) next = Math.max(min, next);
    if (max !== undefined) next = Math.min(max, next);
    onChange(format ? format(next) : String(Math.round(next * 100) / 100));
  };
  return (
    <div className="stepper">
      <button type="button" aria-label={labelLess} onClick={() => bump(-step)}>
        <Icon name="minus" small />
      </button>
      <input
        id={id}
        inputMode="decimal"
        value={value}
        aria-describedby={describedBy}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowUp') {
            e.preventDefault();
            bump(step);
          } else if (e.key === 'ArrowDown') {
            e.preventDefault();
            bump(-step);
          }
        }}
      />
      <button type="button" aria-label={labelMore} onClick={() => bump(step)}>
        <Icon name="plus" small />
      </button>
    </div>
  );
}

/** A row of mutually exclusive buttons. */
export function Segmented<T extends string | number>({
  value,
  options,
  onChange,
  label,
  mono,
}: {
  value: T;
  options: { value: T; label: ReactNode; small?: string; disabled?: boolean }[];
  onChange: (v: T) => void;
  label: string;
  mono?: boolean;
}) {
  return (
    <div className={mono ? 'seg mono' : 'seg'} role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          aria-pressed={o.value === value}
          disabled={o.disabled}
          onClick={() => onChange(o.value)}
        >
          {o.label}
          {o.small && <small>{o.small}</small>}
        </button>
      ))}
    </div>
  );
}

/** Radio cards: a title, a sentence and a cost line each. Arrow keys move between them. */
export function ChoiceCards<T extends string>({
  value,
  options,
  onChange,
  labelledBy,
}: {
  value: T;
  options: { value: T; title: string; text: ReactNode; cost?: string; disabled?: boolean; extra?: ReactNode }[];
  onChange: (v: T) => void;
  labelledBy: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const enabled = options.map((o, i) => (o.disabled ? -1 : i)).filter((i) => i >= 0);
  const onKey = (e: KeyboardEvent, i: number) => {
    const dir = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!dir) return;
    e.preventDefault();
    const at = enabled.indexOf(i);
    const next = enabled[(at + dir + enabled.length) % enabled.length];
    refs.current[next]?.focus();
    onChange(options[next].value);
  };
  return (
    <div className="choices" role="radiogroup" aria-labelledby={labelledBy}>
      {options.map((o, i) => (
        <button
          key={o.value}
          ref={(el) => (refs.current[i] = el)}
          type="button"
          role="radio"
          className="choice"
          aria-checked={o.value === value}
          aria-disabled={o.disabled || undefined}
          tabIndex={o.value === value ? 0 : -1}
          onClick={() => !o.disabled && onChange(o.value)}
          onKeyDown={(e) => onKey(e, i)}
        >
          <span className="ring" />
          <span>
            <b>{o.title}</b>
            <span className="d">{o.text}</span>
            {o.cost && <span className="cost">{o.cost}</span>}
            {o.extra}
          </span>
        </button>
      ))}
    </div>
  );
}

/** An on/off switch with a short explanation. */
export function Switch({
  on,
  onChange,
  label,
  help,
  disabled,
}: {
  on: boolean;
  onChange: (v: boolean) => void;
  label: string;
  help?: string;
  disabled?: boolean;
}) {
  return (
    <button type="button" className="switch" role="switch" aria-checked={on} disabled={disabled} onClick={() => onChange(!on)}>
      <span>
        {label}
        {help && <small>{help}</small>}
      </span>
      <span className="track" />
    </button>
  );
}

/** A 0 to 1 slider with its value and a word next to it. */
export function Range({
  id,
  value,
  onChange,
  word,
}: {
  id: string;
  value: number;
  onChange: (v: number) => void;
  word: (v: number) => string;
}) {
  return (
    <div className="range">
      <input
        id={id}
        type="range"
        min={0}
        max={1}
        step={0.05}
        value={value}
        style={{ ['--fill' as string]: `${value * 100}%` }}
        aria-valuetext={`${value.toFixed(2)}, ${word(value)}`}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <span className="rangeval">
        <span className="mono">{value.toFixed(2)}</span> <span>{word(value)}</span>
      </span>
    </div>
  );
}

export function Note({ warn, children }: { warn?: boolean; children: ReactNode }) {
  return (
    <div className={warn ? 'note warn' : 'note'} role={warn ? 'note' : undefined}>
      <Icon name={warn ? 'alert' : 'info'} />
      <div>{children}</div>
    </div>
  );
}

export function Progress({ done, total, small }: { done: number; total: number; small?: boolean }) {
  const p = total > 0 ? Math.min(100, (done / total) * 100) : 0;
  return (
    <span
      className={small ? 'progress small' : 'progress'}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={done}
      aria-label={`${done} of ${total} quarter-days done`}
    >
      <i style={{ ['--p' as string]: `${p.toFixed(1)}%` }} />
    </span>
  );
}

/** A run's status as a badge: green while running, ink when stopped or failed, hatched when waiting or invalid. */
export function StatusBadge({
  status,
  invalid,
  done,
  total,
}: {
  status: RunStatus;
  invalid?: boolean;
  done?: number;
  total?: number;
}) {
  if (status === 'complete' && invalid) {
    return (
      <span className="status invalid">
        <Icon name="alert" />
        Invalid
      </span>
    );
  }
  const icon = status === 'complete' ? 'check' : status === 'stopped' ? 'slash' : status === 'failed' ? 'alert' : 'clock';
  return (
    <span className={`status ${status}`}>
      <Icon name={icon} />
      {STATUS_LABELS[status]}
      {status === 'running' && done !== undefined && total !== undefined && (
        <span className="mono">
          {done} of {total}
        </span>
      )}
      {status === 'stopped' && done !== undefined && total !== undefined && (
        <span className="mono">
          after {done} of {total}
        </span>
      )}
    </span>
  );
}

/** "Change and clear / keep" in place, instead of a dialog. */
export function InlineConfirm({
  message,
  yes,
  no,
  onYes,
  onNo,
}: {
  message: ReactNode;
  yes: string;
  no: string;
  onYes: () => void;
  onNo: () => void;
}) {
  const id = useId();
  return (
    <div className="confirm" role="alertdialog" aria-labelledby={id}>
      <span id={id}>{message}</span>
      <div className="row">
        <button type="button" className="btn small" onClick={onYes} autoFocus>
          {yes}
        </button>
        <button type="button" className="btn small quiet" onClick={onNo}>
          {no}
        </button>
      </div>
    </div>
  );
}
