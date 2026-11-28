/** The first sentence of a Round-2 explanation, capped: the one-line reason for the status. */
export function whyLine(explanation: string): string {
  const text = explanation.trim()
  if (!text) return ''
  const first = text.split(/(?<=[.!?])\s+/)[0] ?? text
  return first.length > 220 ? `${first.slice(0, 217).trimEnd()}…` : first
}
