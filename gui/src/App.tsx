// The four apps, a route each; a device opens its own URL full screen.
//   /register              the registration tablet
//   /desk                  the desk
//   /manager               prices and lanes
//   /lane/<n>              the scoring screen at lane n
//   /lane/<n>/pinsetter    the pinsetter controller at lane n
import { Desk } from './pages/Desk'
import { Manager } from './pages/Manager'
import { Pinsetter } from './pages/Pinsetter'
import { Registration } from './pages/Registration'
import { Scoring } from './pages/Scoring'
import { usePoll, type Desk as DeskData } from './api'

function Home() {
  const { data } = usePoll<DeskData>('/api/desk', 5000)
  return (
    <main className="home">
      <h1>Bowling alley</h1>
      <p className="muted">Open the app each screen runs, full screen.</p>
      <ul>
        <li><a href="/register">Registration tablet</a></li>
        <li><a href="/desk">Desk</a></li>
        <li><a href="/manager">Manager</a></li>
      </ul>
      <h2>Lanes</h2>
      <ul className="lane-links">
        {data?.lanes.map((l) => (
          <li key={l.id}>Lane {l.number}: <a href={`/lane/${l.number}`}>scoring screen</a> · <a href={`/lane/${l.number}/pinsetter`}>pinsetter</a></li>
        ))}
      </ul>
    </main>
  )
}

export function route(path: string): React.ReactElement {
  if (path === '/register') return <Registration />
  if (path === '/desk') return <Desk />
  if (path === '/manager') return <Manager />
  const lane = path.match(/^\/lane\/(\d+)(\/pinsetter)?\/?$/)
  if (lane) return lane[2] ? <Pinsetter number={Number(lane[1])} /> : <Scoring number={Number(lane[1])} />
  return <Home />
}

export function App() {
  return route(window.location.pathname)
}
