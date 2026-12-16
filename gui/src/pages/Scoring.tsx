// App 4: the screen at a lane. With no game running the bowlers type their names to start one;
// while a game runs it shows whose turn it is, the score sheet and the pins standing, kept
// fresh as the pinsetter reports each ball.
import { useState } from 'react'
import { Refusal, post, usePoll, useActor, type Lane } from '../api'
import { hhmm } from '../money'
import { PinRack } from '../components/PinRack'
import { ScoreSheet } from '../components/ScoreSheet'

function StartGame({ lane, actor, onDone, again }: { lane: Lane; actor: `Device ${number}`; onDone: () => void; again: string[] }) {
  const [names, setNames] = useState<string[]>(again.length ? again : [''])
  const [error, setError] = useState<string | null>(null)
  const set = (i: number, v: string) => setNames(names.map((n, j) => (j === i ? v : n)))

  async function start(e: React.FormEvent) {
    e.preventDefault()
    try { await post(`/api/lanes/${lane.number}/game`, actor, { names: names.map((n) => n.trim()).filter(Boolean) }); onDone() }
    catch (err) { setError(err instanceof Refusal ? err.message : 'Could not start the game') }
  }

  return (
    <div className="start">
      <div className="start-intro">
        <h1>Who's bowling?</h1>
        <p>Type your names in the order you will bowl. The first name bowls first.</p>
        <p className="hint">Names can't be changed once the game has started.</p>
      </div>
      <form className="start-form" onSubmit={start}>
        {names.map((n, i) => (
          <label key={i}><span className="order">{i + 1}</span>
            <input aria-label={`Bowler ${i + 1}`} value={n} onChange={(e) => set(i, e.target.value)} autoFocus={i === names.length - 1} />
          </label>
        ))}
        <button type="button" className="add" onClick={() => setNames([...names, ''])}>+ Add a bowler</button>
        {error && <p className="refusal" role="alert">{error}</p>}
        <button type="submit" className="primary big" disabled={!names.some((n) => n.trim())}>Start game</button>
      </form>
    </div>
  )
}

export function Scoring({ number }: { number: number }) {
  const actor = useActor('scoring', number) as `Device ${number}` | null
  const { data: lane, reload } = usePoll<Lane>(`/api/lanes/${number}`, 700)
  const [newGame, setNewGame] = useState(false)
  if (!lane || !actor) return <div className="screen"><p className="loading">Loading…</p></div>

  const p = lane.party
  const game = lane.game
  const header = (
    <header className="screen-header">
      <span className="lane-no">Lane {lane.number}{p && <span className="sub"> · {p.name}{game ? ` · Game ${p.games}` : ''}</span>}</span>
      {p && <span className="sub">Booked until {hhmm(p.ends_at)}</span>}
    </header>
  )

  if (!p) return <div className="screen">{header}<div className="idle"><h1>Lane {lane.number} is free</h1><p>The desk will give you this lane.</p></div></div>

  if (!game) {
    const last = lane.last_game
    if (last && !newGame) {
      return (
        <div className="screen">{header}
          <h1 className="headline">Game over</h1>
          <ScoreSheet game={last} />
          <button type="button" className="primary big narrow" onClick={() => setNewGame(true)}>New game</button>
        </div>
      )
    }
    return <div className="screen">{header}<StartGame lane={lane} actor={actor} again={last ? last.bowlers.map((b) => b.name) : []} onDone={() => { setNewGame(false); reload() }} /></div>
  }

  const up = game.bowlers.find((b) => b.id === game.up)
  return (
    <div className="screen">{header}
      <div className="play">
        <div className="play-main">
          <h1 className="headline">{up?.name} is up <span className="accent">· frame {game.frame}, ball {game.ball}</span></h1>
          <ScoreSheet game={game} />
          <p className="hint">X strike · / spare · - miss. A frame's total shows once its bonus balls are bowled.</p>
        </div>
        <aside className="rack-panel">
          <span>Standing for ball {game.ball}</span>
          <PinRack standing={game.standing ?? []} />
        </aside>
      </div>
    </div>
  )
}
