import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ScoreSheet } from './ScoreSheet'
import type { Game } from '../api'

const game: Game = {
  id: 1, up: 2, frame: 2, ball: 1, standing: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], is_over: false,
  bowlers: [
    { id: 1, name: 'Kari', marks: ['X', '9/'], totals: [20, null], score: 20, is_done: false },
    { id: 2, name: 'Per', marks: ['81'], totals: [9], score: 9, is_done: false },
  ],
}

describe('ScoreSheet', () => {
  it('shows each frame’s marks ball by ball and leaves a total that waits for its bonus blank', () => {
    render(<ScoreSheet game={game} />)
    const kari = screen.getByRole('row', { name: /Kari/ })
    expect(kari.textContent).toContain('X20')
    expect(kari.textContent).toContain('9 /')
    expect(kari.textContent).not.toContain('null')
  })

  it('marks the bowler who is up', () => {
    render(<ScoreSheet game={game} />)
    expect(screen.getByRole('row', { name: /Per/ }).className).toBe('up')
  })
})
