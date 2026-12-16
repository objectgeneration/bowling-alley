"""A visit: a party checks in at the registration tablet, the desk assigns it a lane, it bowls
its games there, the desk ends the visit and takes payment. The status is computed from what
the flow has recorded, never set.

See: docs/apps.md"""
from __future__ import annotations

import enum

from domain.alley.models import Alley, Device, DeviceKind, Lane, User
from object_cases import Entity, Lifecycle, Part, Ref, Refused, Step, World, action, derive, field, guard, invariant, parent, part, ref, requires


class PartyStatus(str, enum.Enum):
    """Where a party is in its visit."""
    waiting = "waiting"    # checked in, waiting for a lane
    bowling = "bowling"    # on its lane
    finished = "finished"  # the desk has ended its visit; the lane is free; it has not paid
    paid = "paid"          # it has paid; the visit is over


class PaymentMethod(str, enum.Enum):
    """How a party paid."""
    card = "card"
    cash = "cash"


waiting, bowling, finished, paid = PartyStatus


def is_staff(user) -> bool:
    return isinstance(user, User)


class Party(Entity):
    """A group that comes to bowl together, checked in under one name."""
    alley: Ref[Alley] = parent()
    name: str | None = field(doc="The name the party checked in under, called out when its lane is ready.")
    phone: str | None = None
    size: int = field(1, doc="How many will bowl, as told at check-in.")
    lane: Ref[Lane] | None = ref(doc="The lane the desk assigned; none while waiting.")
    is_ended: bool = field(False, doc="The desk has ended the visit: the stored fact behind finished.")
    games: Part[Game] = part(by="party")
    payments: Part[Payment] = part(by="party")

    @invariant("A party has at least one bowler")
    def has_bowlers(self) -> bool:
        return self.size >= 1

    status = Lifecycle(PartyStatus, start=waiting, doc="Computed from the lane, the end and the payment.", steps=[
        Step(waiting, bowling, "the desk assigns it a lane", lambda p: p.lane is not None),
        Step(bowling, finished, "the desk ends the visit", lambda p: p.is_ended),
        Step(finished, paid, "the party pays", lambda p: len(p.payments) > 0),
    ])

    create = guard((lambda p, user: is_staff(user) or (isinstance(user, Device) and user.kind is DeviceKind.registration),
                    "A party checks in at the registration tablet or the desk"))

    @derive
    def is_bowling(self) -> bool:
        """Whether the party is on its lane now."""
        return self.status is bowling

    @derive
    def bowler_games(self) -> int:
        """What the party is charged for: one per bowler per game started."""
        return sum(len(g.bowlers) for g in self.games)

    @derive
    def amount_due(self) -> int:
        """bowler_games × the alley's price per game, in øre."""
        return self.bowler_games * (self.alley.price_per_game if self.alley is not None else 0)

    @action
    @requires(lambda p, user: is_staff(user), "Only the desk assigns a lane")
    @requires(lambda p, user: p.status is waiting, "The party already has a lane")
    def assign(self, world: World, user: User, lane: Lane) -> None:
        """The desk puts a waiting party on a free lane."""
        if not lane.is_free:
            raise Refused(f"Lane {lane.number} is taken")
        world.update(self, lane=lane)

    @action
    @requires(lambda p, user: is_staff(user), "Only the desk ends a visit")
    @requires(lambda p, user: p.status is bowling, "Only a party on a lane can finish")
    def end(self, world: World, user: User) -> None:
        """The desk ends the visit: the lane is free for the next party, and the party owes
        what it bowled."""
        world.update(self, is_ended=True)

    @action
    @requires(lambda p, user: is_staff(user), "Only the desk takes payment")
    @requires(lambda p, user: p.status is finished, "A party pays once its visit has ended")
    def pay(self, world: World, user: User, method: PaymentMethod = PaymentMethod.card) -> None:
        """The party pays what it owes, in one payment."""
        world.add(Payment(party=self, amount=self.amount_due, method=method))


class Payment(Entity):
    """What a party paid at the desk."""
    party: Ref[Party] = parent()
    amount: int = field(0, doc="In øre: the party's amount due when it paid.")
    method: PaymentMethod = PaymentMethod.card


import domain.scoring.models  # noqa: E402,F401  Game, resolved by name when wired
