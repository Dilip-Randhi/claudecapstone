import type { Api } from "../types/api";
import { httpApi } from "./http";
import { mockApi } from "./mock";

export const USE_MOCKS: boolean = import.meta.env.VITE_USE_MOCKS === "true";

/** The API used by the UI: the real HTTP client, or the deterministic mock when VITE_USE_MOCKS=true. */
export const api: Api = USE_MOCKS ? mockApi : httpApi;
