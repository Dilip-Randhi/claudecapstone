import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { Grain } from "../types/api";

export interface AppState {
  /** Selected business date; null means "latest available" (the API picks it). */
  date: string | null;
  setDate: (d: string | null) => void;
  region: string;
  setRegion: (r: string) => void;
  /** Dataset = one store ("" means all stores). Shared by the quality and finance pages. */
  dataset: string;
  setDataset: (s: string) => void;
  /** Date range limited to dates that have data; null means "all available". */
  from: string | null;
  to: string | null;
  setRange: (from: string | null, to: string | null) => void;
  grain: Grain;
  setGrain: (g: Grain) => void;
}

const Ctx = createContext<AppState | null>(null);

export function AppStateProvider({ children, initialDate = null }: { children: ReactNode; initialDate?: string | null }) {
  const [date, setDate] = useState<string | null>(initialDate);
  const [region, setRegion] = useState("");
  const [dataset, setDataset] = useState("");
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [grain, setGrain] = useState<Grain>("day");
  const value = useMemo(
    () => ({
      date, setDate, region, setRegion, dataset, setDataset, from, to, grain, setGrain,
      setRange: (f: string | null, t: string | null) => {
        setFrom(f);
        setTo(t);
      },
    }),
    [date, region, dataset, from, to, grain],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAppState(): AppState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAppState must be used inside AppStateProvider");
  return ctx;
}
