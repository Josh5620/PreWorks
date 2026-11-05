import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { fetchHealth, type Health } from '../api';

interface HealthState {
  /** The backend's health, or null until the first answer. */
  health: Health | null;
  /** The last check failed: the simulator is not reachable. */
  down: boolean;
  retry: () => Promise<boolean>;
}

const HealthContext = createContext<HealthState>({ health: null, down: false, retry: async () => false });

/** Checks the backend on start, every 30 s while it answers and every 5 s while it does not. */
export function HealthProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [down, setDown] = useState(false);
  const check = useCallback(async () => {
    try {
      const h = await fetchHealth();
      setHealth(h);
      setDown(false);
      return true;
    } catch {
      setDown(true);
      return false;
    }
  }, []);
  useEffect(() => {
    void check();
  }, [check]);
  useEffect(() => {
    const id = window.setInterval(() => void check(), down ? 5000 : 30000);
    return () => window.clearInterval(id);
  }, [check, down]);
  return <HealthContext.Provider value={{ health, down, retry: check }}>{children}</HealthContext.Provider>;
}

export function useHealth(): HealthState {
  return useContext(HealthContext);
}
