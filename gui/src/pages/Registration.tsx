// App 1: the tablet at the entrance. A party checks in; the desk sees it waiting.
import { useState } from 'react'
import { Refusal, post, useActor, type Party } from '../api'

function Stepper({ label, value, min, onChange }: { label: string; value: number; min: number; onChange: (n: number) => void }) {
  return (
    <div className="stepper">
      <span className="stepper-label">{label}</span>
      <div className="stepper-row">
        <button type="button" aria-label={`${label}: one fewer`} onClick={() => onChange(Math.max(min, value - 1))}>−</button>
        <output aria-label={label}>{value}</output>
        <button type="button" aria-label={`${label}: one more`} onClick={() => onChange(value + 1)}>+</button>
      </div>
    </div>
  )
}

export function Registration() {
  const actor = useActor('registration')
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [size, setSize] = useState(2)
  const [shoes, setShoes] = useState(2)
  const [done, setDone] = useState<Party | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function checkIn(e: React.FormEvent) {
    e.preventDefault()
    if (!actor) return
    try {
      setDone(await post<Party>('/api/parties', actor, { name: name.trim(), phone: phone.trim() || null, size, shoes }))
      setError(null)
      setName(''); setPhone(''); setSize(2); setShoes(2)
      setTimeout(() => setDone(null), 6000)
    } catch (err) {
      setError(err instanceof Refusal ? err.message : 'Could not check in')
    }
  }

  return (
    <div className="registration">
      <aside className="registration-intro">
        <span className="eyebrow">Strike AS</span>
        <h1>Welcome. Check in here.</h1>
        <p>Tell us who you are and how many will bowl. We call your name when your lane is ready, and you pay at the desk when you leave.</p>
      </aside>
      {done ? (
        <section className="registration-done" aria-live="polite">
          <h2>Thanks, {done.name}.</h2>
          <p>You're checked in. We'll call you when your lane is ready.</p>
          <button type="button" className="primary" onClick={() => setDone(null)}>Next party</button>
        </section>
      ) : (
        <form className="registration-form" onSubmit={checkIn}>
          <label>Name to call out<input value={name} onChange={(e) => setName(e.target.value)} required autoComplete="off" /></label>
          <label>Phone<input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" autoComplete="off" /></label>
          <div className="steppers">
            <Stepper label="How many will bowl?" value={size} min={1} onChange={setSize} />
            <Stepper label="Pairs of rental shoes" value={shoes} min={0} onChange={setShoes} />
          </div>
          {error && <p className="refusal" role="alert">{error}</p>}
          <button type="submit" className="primary big" disabled={!actor || !name.trim()}>Check in</button>
        </form>
      )}
    </div>
  )
}
