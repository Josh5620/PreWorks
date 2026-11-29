import { useEffect, useState } from 'react';
import { flushSync } from 'react-dom';

/** The screens, addressed by the URL hash so reload, back and links all work. */
export type Route =
  | { name: 'dashboard' }
  | { name: 'runs' }
  | { name: 'new'; from: string | null }
  | { name: 'run'; id: string }
  | { name: 'report'; id: string }
  | { name: 'compare'; runs: string[] }
  | { name: 'compareReport'; runs: string[] };

export function parseRoute(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#/, '').split('?');
  const params = new URLSearchParams(query);
  const parts = path.split('/').filter(Boolean);
  if (parts[0] === 'runs' && !parts[1]) return { name: 'runs' };
  if (parts[0] === 'new') return { name: 'new', from: params.get('from') };
  if (parts[0] === 'runs' && parts[1] && parts[2] === 'report') return { name: 'report', id: decodeURIComponent(parts[1]) };
  if (parts[0] === 'runs' && parts[1]) return { name: 'run', id: decodeURIComponent(parts[1]) };
  if (parts[0] === 'compare') {
    const runs = (params.get('runs') ?? '').split(',').filter(Boolean);
    return parts[1] === 'report' ? { name: 'compareReport', runs } : { name: 'compare', runs };
  }
  return { name: 'dashboard' };
}

export function href(route: Route): string {
  switch (route.name) {
    case 'dashboard':
      return '#/';
    case 'runs':
      return '#/runs';
    case 'new':
      return route.from ? `#/new?from=${encodeURIComponent(route.from)}` : '#/new';
    case 'run':
      return `#/runs/${encodeURIComponent(route.id)}`;
    case 'report':
      return `#/runs/${encodeURIComponent(route.id)}/report`;
    case 'compare':
      return route.runs.length ? `#/compare?runs=${route.runs.map(encodeURIComponent).join(',')}` : '#/compare';
    case 'compareReport':
      return `#/compare/report?runs=${route.runs.map(encodeURIComponent).join(',')}`;
  }
}

export function go(route: Route): void {
  window.location.hash = href(route);
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const on = () => {
      const next = parseRoute(window.location.hash);
      // a short cross-fade between screens where the browser supports view transitions
      // a quick second click skips the first fade; that is expected, not an error
      if (document.startViewTransition) document.startViewTransition(() => flushSync(() => setRoute(next))).ready.catch(() => {});
      else setRoute(next);
    };
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}

const LAST_RUN = 'sandbox.lastRun';

/** The run last opened in the viewer, for the header's Viewer link. */
export function lastRun(): string | null {
  try {
    return window.localStorage.getItem(LAST_RUN);
  } catch {
    return null;
  }
}

export function rememberRun(id: string): void {
  try {
    window.localStorage.setItem(LAST_RUN, id);
  } catch {
    // Storage may be blocked; the link just stays hidden.
  }
}
