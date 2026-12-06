import type { R2Mechanisms } from './types'

/** The switches' defaults, the reference configuration. Must match the backend (`MECHANISM_DEFAULTS` in
 *  r2/features.py, served as `mechanism_defaults` by GET /r2/status); a backend test compares the two. */
export const R2_MECHANISM_DEFAULTS: R2Mechanisms = { probe_hygiene: true, graph_off: false, vector_search: false }

export function isDefaultMechanisms(m: R2Mechanisms): boolean {
  return (Object.keys(R2_MECHANISM_DEFAULTS) as (keyof R2Mechanisms)[]).every((k) => (m[k] ?? R2_MECHANISM_DEFAULTS[k]) === R2_MECHANISM_DEFAULTS[k])
}

/** Only the switches that differ from the defaults: what a request sends, so a request that leaves everything
 *  at the reference configuration names no switch at all (and the backend adds no trace step for it). */
export function nonDefaultMechanisms(m: R2Mechanisms): Partial<R2Mechanisms> {
  const out: Partial<R2Mechanisms> = {}
  for (const k of Object.keys(R2_MECHANISM_DEFAULTS) as (keyof R2Mechanisms)[]) {
    if ((m[k] ?? R2_MECHANISM_DEFAULTS[k]) !== R2_MECHANISM_DEFAULTS[k]) out[k] = m[k]
  }
  return out
}
