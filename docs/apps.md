# The four apps

Every app is a view onto the domain (`domain/`) and a source of its inputs. No rule lives in an
app: an app calls an action, and the domain accepts it or refuses it with a message the app shows.
Who may do what is a precondition on the acting `User` (staff) or `Device` (tablet, screen,
pinsetter) — see `domain/alley/models.py`.

| # | App | Runs on | Actor | Does (domain action) | Shows (domain reads) |
|---|---|---|---|---|---|
| 1 | **Registration** | tablet at the entrance | `Device(kind=registration)` | check in a party: `create(Party)` | — |
| 2 | **Desk** (coordination) | staff PC | `User` | assign a lane `Party.assign`, end the visit `Party.end`, take payment `Party.pay` | waiting parties, `Lane.is_free`, `Party.status`, `Party.amount_due` |
| 3 | **Pinsetter** | the machine (or a controller beside it) at each lane | `Device(kind=pinsetter, lane=…)` | report the pins standing after each ball: `Lane.bowl(standing=…)` | `Device.standing` (the rack to set), `Device.ball` (1st / 2nd / 3rd) |
| 4 | **Scoring** | screen at each lane | `Device(kind=scoring, lane=…)` | bowlers type their names: `Party.start_game(names=…)` | `Game.up`, `Game.frame`, `Game.ball`, each `Bowler.marks`, `totals`, `score` |

## The flow

```mermaid
sequenceDiagram
    participant R as Registration tablet
    participant D as Desk
    participant S as Scoring screen (lane)
    participant P as Pinsetter (lane)
    R->>D: Party checked in (waiting)
    D->>S: assign Party to a free Lane (bowling)
    S->>S: bowlers type names → Game, Bowlers
    loop every ball
        P->>S: pins standing → Roll
        S-->>P: next rack (standing) and ball number
    end
    D->>D: end visit (finished, lane free) → pay (paid)
```

The pinsetter reports *what is standing*; it does not decide the next rack. Which pins are set
next, and whether a ball is the 1st, 2nd or (in the tenth) 3rd, follow from the rules of the
game (`Bowler.rack`, `Game.ball`), so the pinsetter app reads them back from the domain.

## Open questions

Decisions the domain had to take to run; each is one place in the code. Confirm or correct.

| # | Question | What the domain does now | Where |
|---|---|---|---|
| 1 | How is a visit priced? | per bowler per game started × `Alley.price_per_game` | `Party.amount_due` |
| 2 | Is there per-hour lane hire, shoe rental, food? | no | — |
| 3 | What does check-in record? | name, phone, party size | `Party` |
| 4 | Must the party pay before or after bowling? | after: the desk ends the visit, then takes one payment | `Party.pay` |
| 5 | May the desk end a visit with a game unfinished? | yes, and the started game is charged | `Party.end` |
| 6 | Can bowlers be added/removed or reordered mid-game? | no: names are typed once, when the game starts | `start_game` |
| 7 | How does the real pinsetter talk to us (protocol, per-ball standing pins, foul line, reset button)? | it reports the standing pins after each ball | `Lane.bowl` |
| 8 | Fouls, splits, handicaps, bumpers? | not modelled | — |
| 9 | Do staff log in, and are there roles (manager vs desk)? | one kind of staff `User`, no login | `User` |
| 10 | Bookings / reservations ahead of time? | no: walk-ins only | — |

## Not built yet

The REST API and the four front-ends. The next stages ([process.md](process.md)): UX (a screen
sketch per app) → design → implementation, on the crm architecture (FastAPI over the domain, one
React GUI with a route per app).
