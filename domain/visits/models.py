"""A visit: a party checks in at the registration tablet, the desk assigns it a lane, it bowls
its games there, the desk ends the visit and takes payment. The status is computed from what
the flow has recorded, never set.

See: docs/apps.md"""
from __future__ import annotations

import enum
import math
from datetime import datetime, timedelta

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
    shoes: int = field(0, doc="How many pairs of rental shoes, as told at check-in.")
    lane: Ref[Lane] | None = ref(doc="The lane the desk booked; none while waiting.")
    starts_at: datetime | None = field(doc="The start of the period the lane is booked for, agreed at the desk.")
    ends_at: datetime | None = field(doc="The end of the booked period; charged however early the visit ends.")
    ended_at: datetime | None = field(doc="When the desk ended the visit; past ends_at, the extra started half hours are charged too.")
    games: Part[Game] = part(by="party")
    payments: Part[Payment] = part(by="party")

    @invariant("A party has at least one bowler")
    def has_bowlers(self) -> bool:
        return self.size >= 1

    @invariant("The booking ends after it starts", unless=lambda p: p.lane is None)
    def has_period(self) -> bool:
        return self.starts_at is not None and self.ends_at is not None and self.ends_at > self.starts_at

    status = Lifecycle(PartyStatus, start=waiting, doc="Computed from the lane, the end and the payment.", steps=[
        Step(waiting, bowling, "the desk assigns it a lane", lambda p: p.lane is not None),
        Step(bowling, finished, "the desk ends the visit", lambda p: p.ended_at is not None),
        Step(finished, paid, "the party pays", lambda p: len(p.payments) > 0),
    ])

    create = guard((lambda p, user: is_staff(user) or (isinstance(user, Device) and user.kind is DeviceKind.registration),
                    "A party checks in at the registration tablet or the desk"))

    @derive
    def is_bowling(self) -> bool:
        """Whether the party is on its lane now."""
        return self.status is bowling

    @derive
    def half_hours(self) -> int:
        """The half hours charged, a started one counted whole: the booked period, or up to when
        the desk ended the visit if that was later."""
        if self.starts_at is None or self.ends_at is None:
            return 0
        until = max(self.ends_at, self.ended_at or self.ends_at)
        return math.ceil((until - self.starts_at) / timedelta(minutes=30))

    @derive
    def lane_charge(self) -> int:
        """half_hours × half the alley's price per hour, in øre."""
        return self.half_hours * self.alley.price_per_hour // 2

    @derive
    def shoe_charge(self) -> int:
        """shoes × the alley's shoe price, in øre."""
        return self.shoes * self.alley.shoe_price

    @derive
    def amount_due(self) -> int:
        """The lane charge and the shoe charge, in øre."""
        return self.lane_charge + self.shoe_charge

    @action
    @requires(lambda p, user: is_staff(user), "Only the desk assigns a lane")
    @requires(lambda p, user: p.status is waiting, "The party already has a lane")
    def assign(self, world: World, user: User, lane: Lane, starts_at: datetime | None = None, ends_at: datetime | None = None) -> None:
        """The desk books a free lane to a waiting party for the period agreed with it."""
        if not lane.is_free:
            raise Refused(f"Lane {lane.number} is taken")
        world.update(self, lane=lane, starts_at=starts_at, ends_at=ends_at)

    @action
    @requires(lambda p, user: is_staff(user), "Only the desk ends a visit")
    @requires(lambda p, user: p.status is bowling, "Only a party on a lane can finish")
    @requires(lambda p, user: p.lane.game is None, "A game is still being bowled on the lane")
    def end(self, world: World, user: User, ended_at: datetime | None = None) -> None:
        """The desk ends the visit at the time given: the lane is free for the next party, and
        the party owes its booked period (more if it stayed longer) and its shoes."""
        if ended_at is None:
            raise Refused("Say when the visit ended")
        world.update(self, ended_at=ended_at)

    @action
    @requires(lambda p, user: is_staff(user), "Only the desk takes payment")
    @requires(lambda p, user: p.status is finished, "A party pays once its visit has ended")
    def pay(self, world: World, user: User, method: PaymentMethod = PaymentMethod.card, paid_at: datetime | None = None) -> None:
        """The party pays what it owes, in one payment, at the time given."""
        if paid_at is None:
            raise Refused("Say when the party paid")
        world.add(Payment(party=self, amount=self.amount_due, method=method, paid_at=paid_at))


class Payment(Entity):
    """What a party paid at the desk."""
    party: Ref[Party] = parent()
    amount: int = field(0, doc="In øre: the party's amount due when it paid.")
    method: PaymentMethod = PaymentMethod.card
    paid_at: datetime | None = field(doc="When the party paid; the day it counts on in the alley's earnings.")


import domain.scoring.models  # noqa: E402,F401  Game, resolved by name when wired
