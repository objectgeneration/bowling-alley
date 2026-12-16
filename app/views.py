"""What each app reads: plain dicts built from the domain's own fields and derived values. No
rule is computed here."""
from __future__ import annotations

from domain.alley.models import Alley, Device, Lane
from domain.scoring.models import Bowler, Game, pins
from domain.visits.models import Party, PartyStatus
from object_cases import World


def bowler(b: Bowler) -> dict:
    return {"id": b.id, "name": b.name, "marks": b.marks.split(" ") if b.marks else [],
            "totals": b.totals, "score": b.score, "is_done": b.is_done}


def game(g: Game | None) -> dict | None:
    if g is None:
        return None
    return {"id": g.id, "up": g.up.id if g.up is not None else None, "frame": g.frame, "ball": g.ball,
            "standing": sorted(pins(g.standing)) if g.standing is not None else None,
            "is_over": g.is_over, "bowlers": [bowler(b) for b in g.bowlers]}


def party(p: Party) -> dict:
    return {"id": p.id, "name": p.name, "phone": p.phone, "size": p.size, "shoes": p.shoes,
            "status": p.status.value, "lane": p.lane.number if p.lane is not None else None,
            "starts_at": p.starts_at.isoformat() if p.starts_at else None,
            "ends_at": p.ends_at.isoformat() if p.ends_at else None,
            "ended_at": p.ended_at.isoformat() if p.ended_at else None,
            "half_hours": p.half_hours, "lane_charge": p.lane_charge, "shoe_charge": p.shoe_charge,
            "amount_due": p.amount_due, "games": len(p.games),
            "paid": [{"amount": pay.amount, "method": pay.method.value, "paid_at": pay.paid_at.isoformat()}
                     for pay in p.payments]}


def lane(l: Lane) -> dict:
    """A lane as its screens and the desk see it: the party on it, the game being bowled and,
    between games, the last one the party finished."""
    p = l.party
    last = p.games[-1] if p is not None and p.games else None
    return {"id": l.id, "number": l.number, "is_free": l.is_free, "party": party(p) if p is not None else None,
            "game": game(l.game), "last_game": game(last) if last is not None and l.game is None else None}


def alley(world: World) -> dict:
    a = world.all(Alley)[0]
    return {"name": a.name, "price_per_hour": a.price_per_hour, "shoe_price": a.shoe_price}


def earnings(world: World) -> dict:
    a = world.all(Alley)[0]
    return {"by_day": a.earnings_by_day, "by_month": a.earnings_by_month}


def desk(world: World) -> dict:
    parties = world.all(Party)
    return {"alley": alley(world),
            "lanes": [lane(l) for l in sorted(world.all(Lane), key=lambda l: l.number)],
            "waiting": [party(p) for p in parties if p.status is PartyStatus.waiting],
            "to_pay": [party(p) for p in parties if p.status is PartyStatus.finished]}


def devices(world: World) -> list[dict]:
    return [{"id": d.id, "kind": d.kind.value, "lane": d.lane.number if d.lane is not None else None}
            for d in world.all(Device)]
