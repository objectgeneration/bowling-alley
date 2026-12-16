// App 3: the pinsetter's controller at a lane. It shows the rack the domain says to set for the
// next ball; after the ball, the pins still standing are reported (tap the ones knocked down,
// then Report). The real machine would report the same thing through the same call; how it
// talks to us is an open question (docs/apps.md).
import { useEffect, useState } from 'react'
import { Refusal, post, usePoll, useActor, type Lane } from '../api'
import { PinRack } from '../components/PinRack'

export function Pinsetter({ number }: { number: number }) {
  const actor = useActor('pinsetter', number) as `Device ${number}` | null
  const { data: lane, reload } = usePoll<Lane>(`/api/lanes/${number}`, 700)
  const game = lane?.game ?? null
  const set = game?.standing ?? []
  const key = game ? `${game.id}.${game.up}.${game.frame}.${game.ball}` : 'none'
  const [standing, setStanding] = useState<number[]>(set)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { setStanding(set); setError(null) }, [key])

  if (!lane || !actor) return <div className="screen"><p className="loading">Loading…</p></div>
  const up = game?.bowlers.find((b) => b.id === game.up)
  const toggle = (pin: number) => setStanding(standing.includes(pin) ? standing.filter((p) => p !== pin) : [...standing, pin])

  async function report(pins: number[]) {
    try { await post(`/api/lanes/${number}/bowl`, actor!, { standing: pins }); reload() }
    catch (err) { setError(err instanceof Refusal ? err.message : 'Could not report the ball') }
  }

  return (
    <div className="screen pinsetter">
      <div className="pinsetter-info">
        <span className="eyebrow">Pinsetter · Lane {number}</span>
        {game ? <>
          <h1>Ball {game.ball} of frame {game.frame}</h1>
          <span className="sub">{up?.name}</span>
          <div className="facts">
            <div><span>Set for this ball</span><b>{set.join(' · ') || 'none'}</b></div>
            <div><span>Standing after the ball</span><b>{[...standing].sort((a, b) => a - b).join(' · ') || 'none'}</b></div>
          </div>
          {error && <p className="refusal" role="alert">{error}</p>}
          <div className="row">
            <button type="button" className="primary big" onClick={() => report(standing)}>Report ball</button>
            <button type="button" className="outline-light" onClick={() => report([])}>All down</button>
          </div>
        </> : <><h1>No game</h1><span className="sub">Waiting for a game to start on lane {number}.</span></>}
      </div>
      <div className="rack-panel big">
        <span>{game ? 'Tap the pins knocked down' : 'Rack'}</span>
        <PinRack standing={game ? standing : []} onToggle={game ? toggle : undefined} size={60} />
      </div>
    </div>
  )
}
