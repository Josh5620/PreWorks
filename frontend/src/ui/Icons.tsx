import type { DisruptionKind } from '../api';

/** One SVG sprite for the whole app: line icons in one stroke weight, plus the disruption signs. */
export function IconSprite() {
  return (
    <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true">
      <symbol id="i-turn" viewBox="0 0 24 24"><path d="M7 20v-7a4 4 0 0 1 4-4h7M14 5l4 4-4 4" /></symbol>
      <symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></symbol>
      <symbol id="i-minus" viewBox="0 0 24 24"><path d="M6 12h12" /></symbol>
      <symbol id="i-open" viewBox="0 0 24 24"><path d="M5 12h12M13 6l6 6-6 6" /></symbol>
      <symbol id="i-edit" viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4" /></symbol>
      <symbol id="i-copy" viewBox="0 0 24 24"><rect x="8" y="8" width="11" height="11" rx="2" /><path d="M5 15V6a1 1 0 0 1 1-1h9" /></symbol>
      <symbol id="i-sort" viewBox="0 0 24 24"><path d="M8 10l4-4 4 4M8 14l4 4 4-4" /></symbol>
      <symbol id="i-down" viewBox="0 0 24 24"><path d="M8 10l4 4 4-4" /></symbol>
      <symbol id="i-up" viewBox="0 0 24 24"><path d="M8 14l4-4 4 4" /></symbol>
      <symbol id="i-check" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" /></symbol>
      <symbol id="i-slash" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5" /><path d="M6.5 17.5l11-11" /></symbol>
      <symbol id="i-alert" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" /><path d="M12 7.5v6M12 16.5v.01" /></symbol>
      <symbol id="i-info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" /><path d="M12 11v5.5M12 7.5v.01" /></symbol>
      <symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></symbol>
      <symbol id="i-plug" viewBox="0 0 24 24"><path d="M9 3v5M15 3v5M7 8h10v3a5 5 0 0 1-10 0V8zM12 16v5" /></symbol>
      <symbol id="i-back" viewBox="0 0 24 24"><path d="M17 6l-7 6 7 6M8 6v12" /></symbol>
      <symbol id="i-fwd" viewBox="0 0 24 24"><path d="M7 6l7 6-7 6M16 6v12" /></symbol>
      <symbol id="i-close" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18" /></symbol>
      <symbol id="i-download" viewBox="0 0 24 24"><path d="M12 4v11M7 11l5 5 5-5M5 20h14" /></symbol>
      <symbol id="i-pointer" viewBox="0 0 24 24"><path d="M6 4l12 7-5 1.5L10 18z" /></symbol>
      <symbol id="i-move" viewBox="0 0 24 24"><path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3" /></symbol>
      <symbol id="i-trash" viewBox="0 0 24 24"><path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12" /></symbol>
      <symbol id="i-compare" viewBox="0 0 24 24"><path d="M4 18l5-6 4 3 7-9" /><path d="M4 9l5 3" opacity=".55" /></symbol>
      <symbol id="i-report" viewBox="0 0 24 24"><path d="M7 3.5h7l4 4V20a.5.5 0 0 1-.5.5h-10A.5.5 0 0 1 7 20z" /><path d="M14 3.5v4h4M9.5 12h6M9.5 15.5h6" /></symbol>
      <symbol id="i-print" viewBox="0 0 24 24"><path d="M7 9V4h10v5M7 17H5a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-2" /><path d="M7 14h10v6H7z" /></symbol>
      <symbol id="i-play" viewBox="0 0 24 24"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.4-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z" /></symbol>
      <symbol id="i-pause" viewBox="0 0 24 24"><rect x="6.5" y="5" width="4" height="14" rx="1" /><rect x="13.5" y="5" width="4" height="14" rx="1" /></symbol>
      <symbol id="i-stop" viewBox="0 0 10 10"><rect width="10" height="10" rx="1.5" /></symbol>
      <symbol id="s-cn" viewBox="-1 -1 2 2"><rect x="-.6" y="-.6" width="1.2" height="1.2" rx=".1" transform="rotate(45)" fill="#F28C00" stroke="#1A1A1A" strokeWidth=".1" /></symbol>
      <symbol id="s-cl" viewBox="-1 -1 2 2"><circle r=".8" fill="#fff" stroke="#D3202F" strokeWidth=".28" /><rect x="-.45" y="-.12" width=".9" height=".24" fill="#D3202F" /></symbol>
      <symbol id="s-rb" viewBox="-1 -1 2 2"><rect x="-.9" y="-.45" width="1.8" height=".9" rx=".15" fill="#fff" stroke="#1A1A1A" strokeWidth=".1" /><path d="M-.5 .45L-.1 -.45M.1 .45L.5 -.45" stroke="#D3202F" strokeWidth=".25" /></symbol>
      <symbol id="s-worst" viewBox="-1 -1 2 2"><circle r=".72" fill="#fff" stroke="#102A4C" strokeWidth=".26" /><circle r=".3" fill="#102A4C" /></symbol>
    </svg>
  );
}

export type IconName =
  | 'turn' | 'plus' | 'minus' | 'open' | 'edit' | 'copy' | 'sort' | 'down' | 'up' | 'check' | 'slash' | 'alert'
  | 'info' | 'clock' | 'plug' | 'back' | 'fwd' | 'close' | 'download' | 'pointer' | 'move' | 'trash' | 'compare' | 'report' | 'print';

/** A line icon from the sprite. Decorative unless given a label. */
export function Icon({ name, small, label }: { name: IconName; small?: boolean; label?: string }) {
  return (
    <svg className={small ? 'i sm' : 'i'} aria-hidden={label ? undefined : true} role={label ? 'img' : undefined} aria-label={label}>
      <use href={`#i-${name}`} />
    </svg>
  );
}

export type SignName = 'cn' | 'cl' | 'rb' | 'worst';

/** Each disruption kind's sign. */
export const SIGN: Record<DisruptionKind, SignName> = { construction: 'cn', road_closure: 'cl', roadblock: 'rb' };

/** A small disruption sign (construction, closure, roadblock) or the worst-moment mark. */
export function SignIcon({ name }: { name: SignName }) {
  return (
    <svg className="sign-icon" aria-hidden="true">
      <use href={`#s-${name}`} />
    </svg>
  );
}
