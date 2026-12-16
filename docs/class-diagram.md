# Domain class diagram

Generated from `python -m object_cases json domain/<package>/models.py`; the models are the source of truth.
`/name` is a derived value or lifecycle state; `*--` composition (parent → parts); `-->` reference.

```mermaid
classDiagram
direction LR
  namespace alley {
    class DeviceKind {
      <<enumeration>>
      registration
      scoring
      pinsetter
    }
    class StaffRole {
      <<enumeration>>
      desk
      manager
    }
    class Alley {
      name : str?
      price_per_hour : int
      shoe_price : int
      /payments
      /earnings_by_day
      /earnings_by_month
      add_lane()
    }
    class Lane {
      number : int?
      /party
      /is_free : bool
      /game
    }
    class User {
      name : str?
      role : StaffRole
    }
    class Device {
      kind : DeviceKind
      /standing : str
      /ball : int
    }
  }
  namespace scoring {
    class Game {
      /up : Bowler
      /frame : int
      /ball : int
      /standing : str
      /is_over : bool
    }
    class Bowler {
      name : str?
      /frames : list~list~int~~
      /rack : int
      /is_done : bool
      /frames_done : int
      /next_ball : int
      /totals : list~int?~
      /score : int
      /marks : str
    }
    class Roll {
      standing : str
    }
  }
  namespace visits {
    class PartyStatus {
      <<enumeration>>
      waiting
      bowling
      finished
      paid
    }
    class PaymentMethod {
      <<enumeration>>
      card
      cash
    }
    class Party {
      name : str?
      phone : str?
      size : int
      shoes : int
      starts_at : datetime?
      ends_at : datetime?
      ended_at : datetime?
      /status : PartyStatus
      /is_bowling : bool
      /half_hours : int
      /lane_charge : int
      /shoe_charge : int
      /amount_due : int
      assign()
      end()
      pay()
    }
    class Payment {
      amount : int
      method : PaymentMethod
      paid_at : datetime?
    }
  }
  Alley *-- "*" Lane : lanes
  Alley *-- "*" User
  User ..> StaffRole
  Alley *-- "*" Device
  Device --> "0..1" Lane : lane
  Device ..> DeviceKind
  Party *-- "*" Game : games
  Game *-- "*" Bowler : bowlers
  Bowler *-- "*" Roll : rolls
  Alley *-- "*" Party
  Party --> "0..1" Lane : lane
  Party ..> PartyStatus
  Party *-- "*" Payment : payments
  Payment ..> PaymentMethod
```
