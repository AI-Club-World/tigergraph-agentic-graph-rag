import type { R2Mechanisms } from './types'

/** The switches' defaults, the submitted configuration. Must match the backend's R2_MECHANISM_DEFAULTS. */
export const R2_MECHANISM_DEFAULTS: R2Mechanisms = { probe_hygiene: true, graph_off: false, vector_search: false }

export function isDefaultMechanisms(m: R2Mechanisms): boolean {
  return (Object.keys(R2_MECHANISM_DEFAULTS) as (keyof R2Mechanisms)[]).every((k) => (m[k] ?? R2_MECHANISM_DEFAULTS[k]) === R2_MECHANISM_DEFAULTS[k])
}
