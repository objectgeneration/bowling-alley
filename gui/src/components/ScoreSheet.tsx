// A game's score sheet: a row per bowler, the marks and running total of each of ten frames,
// the bowler up and their frame highlighted. Marks and totals are the domain's (Bowler.marks,
// Bowler.totals); a total still waiting for its bonus balls is blank.
import type { Game } from '../api'

const FRAMES = Array.from({ length: 10 }, (_, i) => i + 1)

export function ScoreSheet({ game }: { game: Game }) {
  return (
    <table className="sheet">
      <thead>
        <tr>
          <th scope="col" style={{ width: '16%' }} className="name-col">Bowler</th>
          {FRAMES.map((f) => <th scope="col" key={f} style={{ width: '7.2%' }} className={f === game.frame ? 'now' : ''}>{f}</th>)}
          <th scope="col" style={{ width: '12%' }} className="total-col">Total</th>
        </tr>
      </thead>
      <tbody>
        {game.bowlers.map((b) => {
          const up = b.id === game.up
          return (
            <tr key={b.id} className={up ? 'up' : ''}>
              <th scope="row">{b.name}{up && <span className="up-tag">UP</span>}</th>
              {FRAMES.map((f) => (
                <td key={f} className={up && f === game.frame ? 'current' : ''}>
                  <span className="marks">{(b.marks[f - 1] ?? '').split('').join(' ')}</span>
                  <span className="running">{b.totals[f - 1] ?? ''}</span>
                </td>
              ))}
              <td className="total-col">{b.score}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
