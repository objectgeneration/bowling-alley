# The four apps

Every app is a view onto the domain (`domain/`) and a source of its inputs. No rule lives in an
app: an app calls an action, and the domain accepts it or refuses it with a message the app shows.
Who may do what is a precondition on the acting `User` (staff) or `Device` (tablet, screen,
pinsetter) — see `domain/alley/models.py`.

| # | App | Runs on | Actor | Does (domain action) | Shows (domain reads) |
|---|---|---|---|---|---|
| 1 | **Registration** | tablet at the entrance | `Device(kind=registration)` | check in a party (name, phone, size, shoes): `create(Party)` | — |
| 2 | **Desk** (coordination) | staff PC | `User` | book a lane for a period `Party.assign`, end the visit `Party.end`, take payment `Party.pay` | waiting parties, `Lane.is_free`, `Party.status`, `Party.amount_due` |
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
    D->>S: book a free Lane for an agreed period (bowling)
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

## Decided

| Question | Decision | Where |
|---|---|---|
| How is a visit priced? | the lane per hour, per started half hour of the **booked** period, plus rental shoes per pair | `Party.amount_due` |
| What goes on the bill besides bowling? | rental shoes only | `Party.shoe_charge` |
| What does check-in record? | name, phone, party size, pairs of shoes | `Party` |
| When does the party pay? | after: the desk ends the visit, then takes one payment | `Party.pay` |
| What lane time is charged? | the period agreed at the desk when it books the lane, however early the visit ends; staying past it adds the extra started half hours, up to when the desk ends the visit | `Party.assign`, `Party.end`, `Party.half_hours` |
| May the desk end a visit with a game unfinished? | no, refused | `Party.end` |
| Bookings ahead of time? | not for now: walk-ins only; the desk books a free lane for a party that has checked in | `Party.assign` |
| Change bowlers during a game? | no: only between games, when the next game's names are typed | `start_game` |
| Fouls, handicaps, bumpers? | none for now: plain ten-pin scoring | `domain/scoring` |
| Staff roles? | desk and manager; a manager also sets the prices and adds lanes | `User.role`, `Alley.edit`, `Alley.add_lane` |
| Card payments? | the desk records amount, method and when it was paid; the card terminal is separate | `Party.pay` |
| Earnings? | what was paid, per day and per month, by the day it was paid; card and cash together; for the manager | `Alley.earnings_by_day`, `Alley.earnings_by_month` |
| Live updates? | pushed: every screen holds one event stream, and refetches what it shows after any input that changed something | `/api/events`, `useLive` in `gui/src/api.ts` |
| Do devices and staff log in? | not yet: a screen names itself in a header (`X-Actor`), unchecked, so run it on a closed alley network only | `app/main.py` |

## Open questions

| # | Question | What the system does now |
|---|---|---|
| 1 | How does the real pinsetter talk to us (make/model, protocol, foul line, reset button)? | a tap screen at the lane reports the standing pins after each ball |
| 2 | May a manager take a lane out of service, or rename/renumber one? | no: a manager can only add a lane |
| 3 | How does an unfinished game end (the party leaves mid-game, or types names and never bowls)? | `Party.end` is refused while a game runs and a game cannot be abandoned, so the desk cannot end the visit |
| 4 | Can a waiting party that leaves before getting a lane be cancelled, and by whom? | no: it stays waiting |
| 5 | May a party start a game after its booking has ended? | yes |
| 6 | Must a booking start now (walk-ins only)? | no: a later start is accepted, and the lane is held and the party counts as bowling from booking |
| 7 | May a visit end before it started, or at a time in the future? | yes: `ended_at` is not checked |
| 8 | Are negative shoe counts and prices refused? | no: a bill can be negative |
| 9 | Should shoes ≤ size, or the number of names typed = size, be checked? | no: `size` is not used after check-in |
| 10 | Which price applies when prices change: the one when the lane was booked, when the visit ended, or when the party pays? | when the party pays |
| 11 | Who may correct a party's name, phone, size or shoes, and until when? | no one: no rule allows it |
| 12 | Must a party check in with a name? | no: a name is optional |
| 13 | Who may create or change each object directly, outside the actions? | only `Alley.edit` and `Party.create` are restricted; any actor, a pinsetter included, can create or change `Party`, `Lane`, `Device`, `User`, `Game`, `Bowler`, `Roll` or `Payment` |
| 14 | Is overtime part of the pricing rule? The Decided row "How is a visit priced?" says "booked period"; the row "What lane time is charged?" adds started half hours past it | overtime is charged (`Party.half_hours`) |
| 15 | Does the Desk show a card for every lane? The Screens table says 8 lane cards, but a manager can add lanes | the Screens table says 8 |
| 16 | May the alley have more than one registration tablet? | `config/alley.json` sets `registration_tablets`; no spec covers more than one |

## Screens

Sketches (design canvas, private until shared): https://claude.ai/artifact/L2ZEfp6HQ5Pm7pP5XXVAZF

| App | Screen | Shows |
|---|---|---|
| Registration | one form, tablet landscape | name to call out, phone, bowlers and shoe pairs as steppers, Check in |
| Manager | one page | prices (lane per hour, shoes per pair); add a lane; earnings per day and per month |
| Desk | one page: waiting · lanes · side panel | waiting parties; 8 lane cards (free / bowling / booking over, End visit only with no game running); book a lane for the selected party with a live price; ready-to-pay bill, Card / Cash |
| Scoring | start a game | names typed in bowling order |
| Scoring | game in play | whose turn, frame and ball; score sheet (marks + running totals per frame); pins standing |
| Pinsetter | controller screen | ball and frame, the rack to set, the last report, the rack after this ball |

## How it runs

| Part | Where | Notes |
|---|---|---|
| Domain | `domain/` | the rules; every write goes through an action there |
| API | `app/main.py` (FastAPI) | one route per action, refusals as 409 with the domain's message; reads in `app/views.py` |
| Storage | `app/store.py` | one in-memory World, rebuilt at start by replaying `data/log.jsonl`; each input appended as applied |
| Set-up | `config/alley.json` | the alley, prices, number of lanes, staff; seeded into an empty log |
| Apps | `gui/` (React + Vite) | one SPA: `/register`, `/desk`, `/manager`, `/lane/<n>`, `/lane/<n>/pinsetter`; served by FastAPI once built |

Each device opens its own URL full screen and finds its identity (the device of that kind at that
lane) from `/api/alley`. Screenshots of a visit driven through the real apps: [screens/](screens/).
