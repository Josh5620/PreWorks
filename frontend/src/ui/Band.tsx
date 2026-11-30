import { createContext, useContext, useEffect, type DependencyList, type ReactNode } from 'react';
import { href, lastRun, type Route } from '../router';
import { useHealth } from '../lib/health';

const BandSlot = createContext<(node: ReactNode) => void>(() => {});
export const BandSlotProvider = BandSlot.Provider;

/** Lets a page put its own pieces (the run plate, Export) on the right of the header band. */
export function useBandExtra(node: ReactNode, deps: DependencyList): void {
  const set = useContext(BandSlot);
  useEffect(() => {
    set(node);
    return () => set(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

/** The dark top bar: brand, the four places, then whatever the page adds. */
export function Band({ route, extra }: { route: Route; extra: ReactNode }) {
  const { health } = useHealth();
  const viewerId = route.name === 'run' || route.name === 'report' ? route.id : lastRun();
  return (
    <header className="band">
      <a className="brand" href={href({ name: 'dashboard' })}>
        {/* the roadworks diamond, the sign the app uses for disruptions */}
        <svg className="mark" viewBox="0 0 20 20" aria-hidden="true">
          <path d="M10 1.5 18.5 10 10 18.5 1.5 10Z" fill="var(--orange)" stroke="var(--sign-ink)" strokeWidth="1.2" strokeLinejoin="round" />
          <path d="M10 6v5M10 13.4v.1" stroke="var(--sign-ink)" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
        PreWorks
      </a>
      <nav aria-label="Main">
        <Tab to={{ name: 'dashboard' }} on={route.name === 'dashboard'} label="Dashboard" />
        <Tab to={{ name: 'runs' }} on={route.name === 'runs'} label="Runs" />
        <Tab to={{ name: 'new', from: null }} on={route.name === 'new'} label="New run" />
        {viewerId && <Tab to={{ name: 'run', id: viewerId }} on={route.name === 'run'} label="Viewer" />}
        <Tab to={{ name: 'compare', runs: [] }} on={route.name === 'compare' || route.name === 'compareReport'} label="Compare" />
      </nav>
      <span className="spacer" />
      {extra}
      {health?.respondents === 'synthetic' && (
        <span className="tag-mock" title="The residents are made up, not copied from the survey">
          Made-up residents
        </span>
      )}
    </header>
  );
}

/** One nav tab; the current one carries the marker, which slides between tabs on a page change. */
function Tab({ to, on, label }: { to: Route; on: boolean; label: string }) {
  return (
    <a href={href(to)} aria-current={on ? 'page' : undefined}>
      {label}
      {on && <span className="navmark" aria-hidden="true" />}
    </a>
  );
}
