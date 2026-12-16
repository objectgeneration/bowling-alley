import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { PinRack } from './PinRack'

describe('PinRack', () => {
  it('names the standing pins for a screen reader', () => {
    render(<PinRack standing={[10, 4, 7]} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Pins standing: 4, 7, 10')
  })

  it('lets the pinsetter controller toggle a pin', () => {
    const toggle = vi.fn()
    render(<PinRack standing={[4]} onToggle={toggle} />)
    fireEvent.click(screen.getByRole('button', { name: 'Pin 4 standing' }))
    expect(toggle).toHaveBeenCalledWith(4)
  })
})
