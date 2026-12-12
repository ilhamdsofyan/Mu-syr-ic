// Shared async-load state for views that fetch from the sidecar.
export type Load<T> = { state: "idle" } | { state: "loading" } | { state: "error"; message: string } | { state: "ok"; data: T };

export const errorText = (err: unknown): string => (err instanceof Error ? err.message : String(err));
