/** Changes made on the tuning page, relative to the run being tuned: settings by key, and rule weights by rule. */
export type Overrides = { params: Record<string, number>; weights: Record<string, number> };

export const NO_OVERRIDES: Overrides = { params: {}, weights: {} };

const STORAGE_KEY = "cs-tuning";

/** The changes left on the tuning page without starting a run with them. */
export function loadOverrides(): Overrides {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}") as Partial<Overrides>;
    return { params: saved.params ?? {}, weights: saved.weights ?? {} };
  } catch {
    return NO_OVERRIDES;
  }
}

export const saveOverrides = (o: Overrides) => localStorage.setItem(STORAGE_KEY, JSON.stringify(o));

export const countOverrides = (o: Overrides) => Object.keys(o.params).length + Object.keys(o.weights).length;
