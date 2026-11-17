// Shared chart helpers. The charts themselves are in dashboardCharts.tsx.

/** A round number at or above `value`, so the top gridline has a clean label. */
export function niceMax(value: number): number {
  if (value <= 0) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 2.5, 5, 10].find((candidate) => candidate * magnitude >= value) ?? 10
  return step * magnitude
}
