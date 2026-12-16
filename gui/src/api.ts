// The REST API (app/main.py). Every write names its actor; a refusal comes back as a 409 whose
// detail is the domain's message, which the apps show as it is.
import { useEffect, useState, useCallback } from 'react'

export type Party = {
  id: number; name: string; phone: string | null; size: number; shoes: number
  status: 'waiting' | 'bowling' | 'finished' | 'paid'; lane: number | null
  starts_at: string | null; ends_at: string | null; ended_at: string | null
  half_hours: number; lane_charge: number; shoe_charge: number; amount_due: number; games: number
}
export type Bowler = { id: number; name: string; marks: string[]; totals: (number | null)[]; score: number; is_done: boolean }
export type Game = { id: number; up: number | null; frame: number | null; ball: number | null; standing: number[] | null; is_over: boolean; bowlers: Bowler[] }
export type Lane = { id: number; number: number; is_free: boolean; party: Party | null; game: Game | null; last_game: Game | null }
export type Desk = { alley: Alley; lanes: Lane[]; waiting: Party[]; to_pay: Party[] }
export type Alley = { name: string; price_per_hour: number; shoe_price: number }
export type Device = { id: number; kind: 'registration' | 'scoring' | 'pinsetter'; lane: number | null }
export type AlleySetup = Alley & { devices: Device[]; staff: { id: number; name: string; role: 'desk' | 'manager' }[] }
export type Earnings = { by_day: Record<string, number>; by_month: Record<string, number> }
export type Quote = { half_hours: number; lane_charge: number; shoe_charge: number; amount_due: number }

export type Actor = `Device ${number}` | `User ${number}`

export class Refusal extends Error {}

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Refusal((await r.json()).detail ?? r.statusText)
  return r.json()
}

export async function post<T>(path: string, actor: Actor, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Actor': actor },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await r.json()
  if (!r.ok) throw new Refusal(typeof data.detail === 'string' ? data.detail : 'The request was not understood')
  return data
}

/** Every screen's one line to the server (/api/events): it says when an input has changed
 *  anything, and each live read then refetches. It reconnects by itself, and says so again
 *  on reconnecting, so nothing missed while away stays stale. */
const changes = new Set<() => void>()
let events: EventSource | null = null
function listen(onChange: () => void): () => void {
  changes.add(onChange)
  if (events === null) {
    events = new EventSource('/api/events')
    events.onmessage = () => changes.forEach((c) => c())
  }
  return () => {
    changes.delete(onChange)
    if (changes.size === 0) { events?.close(); events = null }
  }
}

/** A read kept fresh: fetched now, again whenever the server says something changed, and on
 *  `reload()` after a write. */
export function useLive<T>(path: string | null): { data: T | null; reload: () => void } {
  const [data, setData] = useState<T | null>(null)
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((t) => t + 1), [])
  useEffect(() => {
    if (path === null) return
    let live = true
    const load = () => get<T>(path).then((d) => live && setData(d)).catch(() => {})
    load()
    const stop = listen(load)
    return () => { live = false; stop() }
  }, [path, tick])
  return { data, reload }
}

/** Who this screen acts as: the device of that kind (at that lane), or the staff member with that
 *  role. There is no login yet (docs/apps.md): the screen names itself. */
export function useActor(kind: Device['kind'] | 'desk' | 'manager', lane: number | null = null): Actor | null {
  const [actor, setActor] = useState<Actor | null>(null)
  useEffect(() => {
    get<AlleySetup>('/api/alley').then((a) => {
      if (kind === 'desk' || kind === 'manager') {
        const s = a.staff.find((s) => s.role === kind)
        return s && setActor(`User ${s.id}`)
      }
      const d = a.devices.find((d) => d.kind === kind && d.lane === lane)
      if (d) setActor(`Device ${d.id}`)
    })
  }, [kind, lane])
  return actor
}
