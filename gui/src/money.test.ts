import { describe, expect, it } from 'vitest'
import { hhmm, kr } from './money'

describe('kr', () => {
  it('shows whole kroner without decimals', () => expect(kr(66000)).toBe('660 kr'))
  it('shows øre when there are any', () => expect(kr(1250)).toBe('12,50 kr'))
})

describe('hhmm', () => {
  it('reads the time of day off an ISO date-time', () => expect(hhmm('2026-12-18T17:30:00')).toBe('17:30'))
})
