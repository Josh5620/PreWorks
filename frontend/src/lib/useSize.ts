import { useEffect, useState } from 'react';

/** An element's client size, kept up to date; `fallback` stands in before the first measure and for a zero size. */
export function useSize(el: () => Element | null | undefined, fallback = 0): { w: number; h: number } {
  const [size, setSize] = useState({ w: fallback, h: fallback });
  useEffect(() => {
    const e = el();
    if (!e) return;
    const ro = new ResizeObserver(() => setSize({ w: e.clientWidth || fallback, h: e.clientHeight || fallback }));
    ro.observe(e);
    return () => ro.disconnect();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return size;
}
