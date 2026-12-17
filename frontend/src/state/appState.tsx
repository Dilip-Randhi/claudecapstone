import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

export interface AppState {
  /** Selected business date; null means "latest available" (the API picks it). */
  date: string | null;
  setDate: (d: string | null) => void;
  region: string;
  setRegion: (r: string) => void;
}

const Ctx = createContext<AppState | null>(null);

export function AppStateProvider({ children, initialDate = null }: { children: ReactNode; initialDate?: string | null }) {
  const [date, setDate] = useState<string | null>(initialDate);
  const [region, setRegion] = useState("");
  const value = useMemo(() => ({ date, setDate, region, setRegion }), [date, region]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAppState(): AppState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAppState must be used inside AppStateProvider");
  return ctx;
}
