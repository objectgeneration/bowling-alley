// App 2: the desk. Waiting parties get a free lane for an agreed period; a party whose game is
// over is ended and pays. Every rule (which lane is free, what it costs, when a visit may end)
// is the domain's: this page shows what the API says and reports its refusals.
import { useEffect, useState } from 'react'
import { Refusal, get, post, useLive, useActor, type Desk as DeskData, type Lane, type Party, type Quote } from '../api'
import { hhmm, kr } from '../money'

function today(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function now(): string {
  const d = new Date()
  return `${today()}T${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function nextHalfHour(): string {
  const d = new Date()
  const m = d.getHours() * 60 + d.getMinutes()
  const at = Math.ceil(m / 30) * 30
  return `${String(Math.floor(at / 60) % 24).padStart(2, '0')}:${String(at % 60).padStart(2, '0')}`
}

function plusHour(t: string): string {
  const [h, m] = t.split(':').map(Number)
  return `${String((h + 1) % 24).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

function LaneCard({ lane, onEnd }: { lane: Lane; onEnd: (p: Party) => void }) {
  const p = lane.party
  if (!p) {
    return <div className="lane-card free"><div className="lane-head"><b>{lane.number}</b><span className="tag free">Free</span></div></div>
  }
  return (
    <div className="lane-card">
      <div className="lane-head"><b>{lane.number}</b><span className="tag bowling">Bowling</span></div>
      <span className="lane-party">{p.name} · {p.size}</span>
      <span className="muted">Booked {hhmm(p.starts_at)}–{hhmm(p.ends_at)}</span>
      <span className="muted">{lane.game ? `Game ${p.games} · frame ${lane.game.frame}` : 'No game running'}</span>
      {lane.game
        ? <span className="hint">End visit once the game is over</span>
        : <button type="button" className="outline" onClick={() => onEnd(p)}>End visit</button>}
    </div>
  )
}

function Booking({ party, lanes, actor, onDone, onError }: {
  party: Party; lanes: Lane[]; actor: `User ${number}`; onDone: () => void; onError: (m: string) => void
}) {
  const free = lanes.filter((l) => l.is_free)
  const [lane, setLane] = useState<number | null>(free[0]?.number ?? null)
  const [from, setFrom] = useState(nextHalfHour())
  const [to, setTo] = useState(plusHour(nextHalfHour()))
  const [quote, setQuote] = useState<Quote | null>(null)
  const starts = `${today()}T${from}`
  const ends = `${today()}T${to}`

  useEffect(() => { if (lane === null || !free.some((l) => l.number === lane)) setLane(free[0]?.number ?? null) }, [free.map((l) => l.number).join()])
  useEffect(() => {
    get<Quote>(`/api/parties/${party.id}/quote?starts_at=${starts}&ends_at=${ends}`).then(setQuote).catch(() => setQuote(null))
  }, [party.id, starts, ends])

  async function book() {
    if (lane === null) return
    try {
      await post(`/api/parties/${party.id}/assign`, actor, { lane, starts_at: starts, ends_at: ends })
      onDone()
    } catch (err) { onError(err instanceof Refusal ? err.message : 'Could not book the lane') }
  }

  return (
    <section className="panel" aria-labelledby="book">
      <h2 id="book">Book a lane for {party.name}</h2>
      <label>Lane
        <select value={lane ?? ''} onChange={(e) => setLane(Number(e.target.value))} disabled={!free.length}>
          {free.length ? free.map((l) => <option key={l.id} value={l.number}>Lane {l.number}</option>) : <option>No lane is free</option>}
        </select>
      </label>
      <div className="row">
        <label>From<input type="time" value={from} step={300} onChange={(e) => setFrom(e.target.value)} /></label>
        <label>To<input type="time" value={to} step={300} onChange={(e) => setTo(e.target.value)} /></label>
      </div>
      {quote && quote.half_hours > 0 && (
        <div className="bill">
          <div><span>{quote.half_hours} half hours</span><span>{kr(quote.lane_charge)}</span></div>
          <div><span>{party.shoes} pairs of shoes</span><span>{kr(quote.shoe_charge)}</span></div>
          <div className="total"><span>Due at the end</span><span>{kr(quote.amount_due)}</span></div>
        </div>
      )}
      <button type="button" className="primary" disabled={lane === null} onClick={book}>Book lane</button>
    </section>
  )
}

function ToPay({ party, actor, onDone, onError }: { party: Party; actor: `User ${number}`; onDone: () => void; onError: (m: string) => void }) {
  async function pay(method: 'card' | 'cash') {
    try { await post(`/api/parties/${party.id}/pay`, actor, { method, paid_at: now() }); onDone() }
    catch (err) { onError(err instanceof Refusal ? err.message : 'Could not take payment') }
  }
  return (
    <div className="to-pay">
      <div className="to-pay-head"><b>{party.name}</b><span className="muted">lane {party.lane} · booked {hhmm(party.starts_at)}–{hhmm(party.ends_at)} · ended {hhmm(party.ended_at)}</span></div>
      <div className="bill">
        <div><span>{party.half_hours} half hours</span><span>{kr(party.lane_charge)}</span></div>
        <div><span>{party.shoes} pairs of shoes</span><span>{kr(party.shoe_charge)}</span></div>
        <div className="total big"><span>Total</span><span>{kr(party.amount_due)}</span></div>
      </div>
      <div className="row">
        <button type="button" className="dark" onClick={() => pay('card')}>Card</button>
        <button type="button" className="outline dark-outline" onClick={() => pay('cash')}>Cash</button>
      </div>
    </div>
  )
}

export function Desk() {
  const actor = useActor('desk') as `User ${number}` | null
  const { data, reload } = useLive<DeskData>('/api/desk')
  const [picked, setPicked] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (!data || !actor) return <p className="loading">Loading…</p>

  const selected = data.waiting.find((p) => p.id === picked) ?? data.waiting[0] ?? null
  const done = () => { setError(null); reload() }
  async function end(p: Party) {
    try { await post(`/api/parties/${p.id}/end`, actor!, { ended_at: now() }); done() }
    catch (err) { setError(err instanceof Refusal ? err.message : 'Could not end the visit') }
  }

  return (
    <div className="desk">
      <header className="desk-header">
        <h1>Desk <span className="muted">{data.alley.name}</span></h1>
        <div className="chips">
          <span className="chip">Lane {kr(data.alley.price_per_hour)} / hour, per started half hour</span>
          <span className="chip">Shoes {kr(data.alley.shoe_price)} / pair</span>
        </div>
      </header>
      {error && <p className="refusal" role="alert">{error}</p>}
      <div className="desk-body">
        <section className="waiting" aria-labelledby="w">
          <h2 id="w">Waiting <span className="muted">· {data.waiting.length}</span></h2>
          {data.waiting.map((p) => (
            <button key={p.id} type="button" className={`party ${p.id === selected?.id ? 'picked' : ''}`} onClick={() => setPicked(p.id)}>
              <b>{p.name}</b>
              <span className="muted">{p.size} bowling · {p.shoes} pairs of shoes</span>
              {p.phone && <span className="muted">{p.phone}</span>}
            </button>
          ))}
          {!data.waiting.length && <p className="hint">No one is waiting. Parties check in at the registration tablet.</p>}
        </section>
        <section className="lanes" aria-labelledby="l">
          <h2 id="l">Lanes <span className="muted">· {data.lanes.filter((l) => l.is_free).length} free of {data.lanes.length}</span></h2>
          <div className="lane-grid">{data.lanes.map((l) => <LaneCard key={l.id} lane={l} onEnd={end} />)}</div>
        </section>
        <aside className="side">
          {selected && <Booking key={selected.id} party={selected} lanes={data.lanes} actor={actor} onDone={done} onError={setError} />}
          <section className="panel" aria-labelledby="p">
            <h2 id="p">Ready to pay</h2>
            {data.to_pay.map((p) => <ToPay key={p.id} party={p} actor={actor} onDone={done} onError={setError} />)}
            {!data.to_pay.length && <p className="hint">A party shows here once its visit has ended.</p>}
          </section>
        </aside>
      </div>
    </div>
  )
}
