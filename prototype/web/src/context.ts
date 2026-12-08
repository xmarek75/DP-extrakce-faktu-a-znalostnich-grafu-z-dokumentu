import { createContext, useContext } from "react";
import type { Json } from "./api";
export type AppContext = {
  documents: Json[];
  runs: Json[];
  configs: Json[];
  health: Json;
  refresh: () => void;
  notify: (message: string, error?: boolean) => void;
  navigate: (page: string, runId?: string) => void;
  runId: string;
  setRunId: (id: string) => void;
  openStart: (ids?: string[]) => void;
};
export const Context = createContext<AppContext>(null!);
export const useApp = () => useContext(Context);
