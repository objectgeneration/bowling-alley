/** Øre as kroner the way the screens show them: "660 kr", "12,50 kr". */
export function kr(ore: number): string {
  const whole = Math.trunc(ore / 100)
  const rest = Math.abs(ore % 100)
  return `${whole.toLocaleString('nb-NO')}${rest ? ',' + String(rest).padStart(2, '0') : ''} kr`
}

/** "17:00" from an ISO date-time, as the desk agreed it. */
export function hhmm(iso: string | null): string {
  return iso ? iso.slice(11, 16) : ''
}
