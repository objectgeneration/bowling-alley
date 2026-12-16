// The manager's page: the prices every bill is worked out from, and the lanes. The domain
// refuses both to anyone but a manager (Alley.edit, Alley.add_lane).
import { useEffect, useState } from 'react'
import { Refusal, post, usePoll, useActor, type AlleySetup } from '../api'
import { kr } from '../money'

export function Manager() {
  const actor = useActor('manager') as `User ${number}` | null
  const { data, reload } = usePoll<AlleySetup>('/api/alley', 5000)
  const [hour, setHour] = useState('')
  const [shoes, setShoes] = useState('')
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (data && hour === '') { setHour(String(data.price_per_hour / 100)); setShoes(String(data.shoe_price / 100)) } }, [data])
  if (!data || !actor) return <p className="loading">Loading…</p>
  const lanes = new Set(data.devices.filter((d) => d.lane !== null).map((d) => d.lane)).size

  async function run(what: () => Promise<unknown>, done: string) {
    try { await what(); setMessage({ ok: true, text: done }); reload() }
    catch (err) { setMessage({ ok: false, text: err instanceof Refusal ? err.message : 'Could not save' }) }
  }

  return (
    <main className="manager">
      <h1>Manager <span className="muted">{data.name}</span></h1>
      {message && <p className={message.ok ? 'saved' : 'refusal'} role={message.ok ? 'status' : 'alert'}>{message.text}</p>}
      <form className="panel" onSubmit={(e) => { e.preventDefault(); run(() => post('/api/alley/prices', actor, {
        price_per_hour: Math.round(Number(hour) * 100), shoe_price: Math.round(Number(shoes) * 100) }), 'Prices saved') }}>
        <h2>Prices</h2>
        <p className="hint">Now: lane {kr(data.price_per_hour)} an hour, charged per started half hour; shoes {kr(data.shoe_price)} a pair. A change holds for every bill worked out from here on.</p>
        <div className="row">
          <label>Lane, kr per hour<input type="number" min="0" step="1" value={hour} onChange={(e) => setHour(e.target.value)} /></label>
          <label>Shoes, kr per pair<input type="number" min="0" step="1" value={shoes} onChange={(e) => setShoes(e.target.value)} /></label>
        </div>
        <button type="submit" className="primary">Save prices</button>
      </form>
      <section className="panel">
        <h2>Lanes <span className="muted">· {lanes}</span></h2>
        <p className="hint">A new lane takes the next number and comes with its scoring screen and pinsetter.</p>
        <button type="button" className="outline" onClick={() => run(() => post('/api/alley/lanes', actor), `Lane ${lanes + 1} added`)}>Add lane {lanes + 1}</button>
      </section>
    </main>
  )
}
